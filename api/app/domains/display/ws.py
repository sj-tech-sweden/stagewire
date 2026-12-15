"""Realtime channel for display screens (issue #199).

Two socket kinds, both keyed by the screen's device token (the only credential a display has):

* ``/ws/display/pending?token=`` waits for a claim. It receives the pairing code, then a
  ``display.claimed`` message when an operator binds the screen to a job.
* ``/ws/display?token=`` is the paired screen. It receives ``display.config`` (its whole view,
  sent again on every change), ``display.banner`` and ``display.unpaired``, and it reports
  ``display.hello`` (viewport) and ``display.heartbeat`` back.

Operators follow screens through the job room's ``display.upsert`` / ``display.removed`` events.
Delivery to a screen goes through ``publish_display_event``: it reaches this worker's sockets and
fans out over Valkey, the same way the utility and job rooms do (AGENTS.md section 11).
"""

import json
import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import SessionLocal, get_db
from app.domains.audio.ws import publish_job_event, realtime_bus
from app.domains.display import live, service

logger = logging.getLogger(__name__)

router = APIRouter()


class DisplayManager:
    """Sockets attached to this worker, grouped by screen id."""

    def __init__(self) -> None:
        self.paired: dict[str, set[WebSocket]] = {}
        self.pending: dict[str, set[WebSocket]] = {}

    def connected(self, screen_id: str) -> bool:
        return bool(self.paired.get(screen_id))

    def add_paired(self, screen_id: str, websocket: WebSocket) -> None:
        self.paired.setdefault(screen_id, set()).add(websocket)

    def remove_paired(self, screen_id: str, websocket: WebSocket) -> None:
        self._discard(self.paired, screen_id, websocket)

    def add_pending(self, screen_id: str, websocket: WebSocket) -> None:
        self.pending.setdefault(screen_id, set()).add(websocket)

    def remove_pending(self, screen_id: str, websocket: WebSocket) -> None:
        self._discard(self.pending, screen_id, websocket)

    @staticmethod
    def _discard(table: dict[str, set[WebSocket]], screen_id: str, websocket: WebSocket) -> None:
        sockets = table.get(screen_id)
        if sockets is None:
            return
        sockets.discard(websocket)
        if not sockets:
            table.pop(screen_id, None)

    async def deliver(self, screen_id: str, message: dict[str, Any]) -> None:
        data = json.dumps(message)
        # Copy first: a send can await, and the endpoints add and remove sockets meanwhile.
        sockets = [*self.paired.get(screen_id, ()), *self.pending.get(screen_id, ())]
        for websocket in sockets:
            try:
                await websocket.send_text(data)
            except Exception:  # noqa: BLE001 - a dead socket must not fail the operator's action
                self.remove_paired(screen_id, websocket)
                self.remove_pending(screen_id, websocket)


manager = DisplayManager()


async def publish_display_event(screen_id: Any, message: dict[str, Any]) -> None:
    """Deliver to a screen wherever it is connected."""
    sid = str(screen_id)
    await manager.deliver(sid, message)
    await realtime_bus.publish("display", sid, message)


async def deliver_cross_worker(scope_id: str, message: dict[str, Any]) -> None:
    await manager.deliver(scope_id, message)


async def announce(screen: Any) -> None:
    """Tell the job's operators how a screen now looks (online, offline, renamed, switched)."""
    if screen.job_id is None:
        return
    await publish_job_event(
        screen.job_id,
        "display.upsert",
        service.screen_read(screen, connected=manager.connected(str(screen.id))),
    )


async def _mark_offline(screen_id: str) -> None:
    # Runs after the socket is gone, on a fresh session: the endpoint's own session may be unusable
    # once its socket has dropped.
    async with SessionLocal() as db:
        screen = await service.get_screen(db, uuid.UUID(screen_id))
        if screen is None or screen.job_id is None:
            return
        if not manager.connected(screen_id):
            screen.last_seen_at = None
            await db.commit()
        await announce(screen)


@router.websocket("/ws/display/pending")
async def display_pending_ws(websocket: WebSocket, db: AsyncSession = Depends(get_db)) -> None:
    screen = await service.screen_for_token(db, websocket.query_params.get("token"))
    if screen is None:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    screen_id = str(screen.id)
    if screen.job_id is not None:
        # Claimed while the display was offline: tell it so it can open the paired socket.
        await websocket.send_text(
            json.dumps(
                {
                    "type": "display.claimed",
                    "payload": {"screen_id": screen_id, "job_id": str(screen.job_id)},
                }
            )
        )
        await websocket.close()
        return
    manager.add_pending(screen_id, websocket)
    try:
        await websocket.send_text(
            json.dumps(
                {
                    "type": "display.pending",
                    "payload": {
                        "screen_id": screen_id,
                        "pairing_code": screen.pairing_code or "",
                        "expires_at": screen.pairing_expires_at.isoformat()
                        if screen.pairing_expires_at
                        else None,
                    },
                }
            )
        )
        # End the read transaction before the long idle wait, as the utility socket does.
        await db.commit()
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.remove_pending(screen_id, websocket)


@router.websocket("/ws/display")
async def display_ws(websocket: WebSocket, db: AsyncSession = Depends(get_db)) -> None:
    screen = await service.screen_for_token(db, websocket.query_params.get("token"))
    if screen is None or screen.job_id is None:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    screen_id = str(screen.id)
    await service.record_seen(db, screen)
    manager.add_paired(screen_id, websocket)
    try:
        await announce(screen)
        await websocket.send_text(
            json.dumps(
                {"type": "display.config", "payload": await service.build_config(db, screen)}
            )
        )
        while True:
            # End the transaction before waiting, so an idle screen holds no pooled connection.
            await db.commit()
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(message, dict):
                continue
            kind = message.get("type")
            payload = message.get("payload") or {}
            if kind == "display.hello":
                await service.record_seen(db, screen, payload.get("viewport"))
                await announce(screen)
                await live.demand_mixer(db, screen)
            elif kind == "display.heartbeat":
                await service.record_seen(db, screen)
                # renews the mixer data for lists without a mic plan (issue #343)
                await live.demand_mixer(db, screen)
    except WebSocketDisconnect:
        pass
    finally:
        manager.remove_paired(screen_id, websocket)
        await _mark_offline(screen_id)
