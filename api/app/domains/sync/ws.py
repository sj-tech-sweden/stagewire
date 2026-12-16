"""WebSocket surface for local sync utilities and UI observers.

A utility connects *out* to ``/ws/sync-utilities`` with its one-time-minted token,
so no inbound port is needed on the venue LAN. Assignments are delivered on that
socket; the same socket is also joined to the assigned job's existing room, so job
events (``channel.upsert`` etc.) reach the utility through the same realtime path
browsers use — including cross-worker delivery via the Valkey bridge.

Logged-in users open the same URL with their JWT as read-only *observers*: they
receive presence, assignment and status messages but cannot register as a utility
or receive any job data unless they are separately viewing that job.
"""

import asyncio
import json
import logging
import time
from uuid import UUID

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from jwt import PyJWTError as JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import db as db_mod
from app.core.db import get_db
from app.domains.audio.ws import SENDER_ID, publish_job_event, realtime_bus
from app.domains.audio.ws import manager as job_manager
from app.domains.auth.models import User
from app.domains.auth.security import decode_token
from app.domains.graph.models import GraphDevice
from app.domains.shure import service as shure_service
from app.domains.shure.schemas import (
    ShureDiscoveryProgress,
    ShureDiscoveryResult,
    ShureStatusIngest,
)
from app.domains.sync import presence, service
from app.domains.sync.schemas import (
    DriftFixResult,
    DriftResult,
    FreeShowBinding,
    FreeShowStatusIngest,
    link_can_restart,
    link_is_outdated,
)
from app.domains.video.sync_schemas import VideoTelemetryIngest

logger = logging.getLogger(__name__)

router = APIRouter()

HEARTBEAT_SECONDS = 30


class SyncUtilityManager:
    """In-process registry of utility sockets keyed by utility id, plus UI observers.

    Cross-worker delivery is handled by ``RealtimeBus``; this class only owns the
    sockets attached to *this* worker. Joining the job room here is what lets one
    socket carry both control messages and live channel events.
    """

    def __init__(self) -> None:
        self.connections: dict[str, WebSocket] = {}
        self.job_rooms: dict[str, set[str]] = {}
        self.observers: set[WebSocket] = set()

    async def connect(self, utility_id: str, websocket: WebSocket) -> None:
        previous = self.connections.get(utility_id)
        if previous is not None and previous is not websocket:
            # One live socket per utility: a reconnect replaces the old one so a
            # stale process cannot keep receiving pushes and writing to the desk.
            self._release(utility_id, previous)
        self.connections[utility_id] = websocket
        self.job_rooms.setdefault(utility_id, set())

    def _release(self, utility_id: str, websocket: WebSocket) -> None:
        for job_id in self.job_rooms.pop(utility_id, set()):
            job_manager.disconnect(websocket, job_id)
        if self.connections.get(utility_id) is websocket:
            self.connections.pop(utility_id, None)

    def disconnect(self, utility_id: str, websocket: WebSocket) -> None:
        self._release(utility_id, websocket)

    def add_observer(self, websocket: WebSocket) -> None:
        self.observers.add(websocket)

    def remove_observer(self, websocket: WebSocket) -> None:
        self.observers.discard(websocket)

    async def broadcast(self, utility_id: str, message: dict) -> None:
        websocket = self.connections.get(str(utility_id))
        if websocket is not None:
            payload = message.get("payload") or {}
            job_id = str(payload.get("job_id", ""))
            if message.get("type") == "sync.assignment" and job_id:
                await job_manager.connect(websocket, job_id)
                self.job_rooms.setdefault(str(utility_id), set()).add(job_id)
            elif message.get("type") == "sync.unassign" and job_id:
                job_manager.disconnect(websocket, job_id)
                self.job_rooms.get(str(utility_id), set()).discard(job_id)
            try:
                await websocket.send_text(json.dumps(message))
            except Exception:  # noqa: BLE001 - a dead socket must not fail the push
                self.disconnect(str(utility_id), websocket)

        # Observers are UI tabs showing the utility list. They get every control
        # message so connection status and last-applied state stay live — except
        # utility-only messages (a video assignment carries decrypted stream
        # keys), which must never reach a browser.
        if message.get("utility_only"):
            return
        data = json.dumps(message)
        stale: list[WebSocket] = []
        for observer in list(self.observers):
            try:
                await observer.send_text(data)
            except Exception:  # noqa: BLE001
                stale.append(observer)
        for observer in stale:
            self.remove_observer(observer)


manager = SyncUtilityManager()


async def publish_utility_event(utility_id: UUID | str, message: dict) -> None:
    """Deliver to the local socket/observers and fan out to other workers."""
    await manager.broadcast(str(utility_id), message)
    await realtime_bus.publish("sync_utility", str(utility_id), message)


def _freeshow_bindings(devices: list[GraphDevice]) -> list[dict]:
    """Planned FreeShow endpoints for one job, from the graph's device bindings.

    A binding is the device-level ``attributes.freeshow`` dict (output id, stage layout, show
    name). A connector-level ``freeshow_output_id`` without a device-level binding is promoted to
    one, so a template that binds only a specific port is still checked by Link. The binding is
    pure planning data — it names a target, not a live connection — so this is a read-only
    projection of the graph, with no new table or column.
    """
    bindings: list[dict] = []
    for device in devices:
        attrs = device.attributes or {}
        raw = attrs.get("freeshow")
        port_target = next(
            (
                str(p.get("freeshow_output_id"))
                for p in (device.ports or [])
                if isinstance(p, dict) and p.get("freeshow_output_id")
            ),
            "",
        )
        if not isinstance(raw, dict) and not port_target:
            continue
        raw = raw if isinstance(raw, dict) else {}
        bindings.append(
            FreeShowBinding(
                device_id=device.id,
                name=str(device.name or ""),
                output_id=str(raw.get("output_id") or port_target or ""),
                stage_layout=str(raw.get("stage_layout") or ""),
                show_name=str(raw.get("show_name") or ""),
            ).model_dump(mode="json")
        )
    return bindings


async def _freeshow_assignment_payloads(db: AsyncSession, utility_id: UUID) -> list[dict]:
    """One ``freeshow.assignment`` payload per job this utility serves that has planned endpoints.

    The scope is the union of the utility's audio and video assignment jobs: an assignment is the
    existing "this Link serves this job" relationship, so a Link at one venue never reports
    readiness for a job it was never pushed. Jobs with FreeShow bindings but no assignment stay in
    the honest "waiting for Link" state in the UI.
    """
    from app.domains.video import sync_service as video_sync

    job_ids = {a.job_id for a in await service.list_assignments(db, utility_id=utility_id)} | {
        a.job_id for a in await video_sync.list_assignments(db, utility_id=utility_id)
    }
    payloads = []
    for job_id in sorted(job_ids, key=str):
        devices = list(
            (
                await db.scalars(
                    select(GraphDevice).where(
                        GraphDevice.job_id == job_id, GraphDevice.domain == "video"
                    )
                )
            ).all()
        )
        bindings = _freeshow_bindings(devices)
        if bindings:
            payloads.append({"job_id": str(job_id), "bindings": bindings})
    return payloads


async def _send_freeshow_assignments(
    websocket: WebSocket, db: AsyncSession, utility_id: UUID
) -> None:
    """Push planned FreeShow bindings to a (re)connecting Link, on the utility socket only."""
    for payload in await _freeshow_assignment_payloads(db, utility_id):
        await websocket.send_text(
            json.dumps({"type": "freeshow.assignment", "utility_only": True, "payload": payload})
        )


async def _shure_assignment_payloads(db: AsyncSession, utility_id: UUID) -> list[dict]:
    """One ``shure.assignment`` payload per job this utility serves that has linked receivers.

    Like FreeShow, the scope is the union of the utility's audio and video assignment jobs:
    an assignment is the "this Link serves this job" relationship. A job with no linked
    wireless channels yields no payload, so a Link with nothing Shure-planned is not spammed.
    """
    from app.domains.video import sync_service as video_sync

    job_ids = {a.job_id for a in await service.list_assignments(db, utility_id=utility_id)} | {
        a.job_id for a in await video_sync.list_assignments(db, utility_id=utility_id)
    }
    payloads = []
    for job_id in sorted(job_ids, key=str):
        payload = await shure_service.build_assignment(db, job_id)
        if payload is not None:
            payloads.append(payload)
    return payloads


async def _send_shure_assignments(websocket: WebSocket, db: AsyncSession, utility_id: UUID) -> None:
    """Replay Shure receiver/channel bindings to a (re)connecting Link (utility socket only)."""
    for payload in await _shure_assignment_payloads(db, utility_id):
        await websocket.send_text(
            json.dumps({"type": "shure.assignment", "utility_only": True, "payload": payload})
        )


async def broadcast_shure_assignments(db: AsyncSession, job_id: UUID) -> None:
    """Re-push shure.assignment after a Shure graph/config edit (AGENTS.md section 11).

    Called from the shure router's mutations. Only utilities actually assigned to this job
    are addressed, so one venue's Link never learns about another venue's receivers.
    """
    payload = await shure_service.build_assignment(db, job_id)
    if payload is None:
        return
    utility_ids = {str(a.utility_id) for a in await service.list_assignments(db, job_id=job_id)}
    for utility_id in utility_ids:
        await publish_utility_event(
            utility_id,
            {"type": "shure.assignment", "utility_only": True, "payload": payload},
        )


async def broadcast_shure_discover(
    request_id: str, utility_id: UUID | str, ranges: str = ""
) -> None:
    """Ask ONE Link (addressed by id) to scan its LAN for Shure receivers.

    The id comes from the DB-validated request, never from ``manager.connections``: that registry
    only holds sockets local to this worker. ``publish_utility_event`` emits a Valkey
    ``sync_utility`` envelope for the id even when the Link is connected to another worker, so
    discovery reaches it (AGENTS.md section 11). Scoping to one utility also stops an arbitrary
    user from triggering a UDP scan on every venue laptop. ``ranges`` (protocol 27+) is the
    operator's IP range text; an older Link ignores it and only broadcasts.
    """
    await publish_utility_event(
        str(utility_id),
        {
            "type": "shure.discover",
            "utility_only": True,
            "payload": {"request_id": request_id, "kind": "shure", "ranges": ranges},
        },
    )


async def deliver_cross_worker(envelope: dict) -> None:
    """Forward a pub/sub envelope from another worker into our local sockets."""
    if envelope.get("sender_id") == SENDER_ID:
        return
    scope = envelope.get("scope")
    scope_id = envelope.get("scope_id")
    message = envelope.get("message")
    if scope != "sync_utility" or not scope_id or not isinstance(message, dict):
        return
    await manager.broadcast(str(scope_id), message)


async def _authenticate(websocket: WebSocket, db: AsyncSession):
    """Return (utility, is_observer); ``None, False`` means reject the socket."""
    token = websocket.query_params.get("token")
    utility = await service.verify_utility_token(db, token)
    if utility is not None:
        return utility, False
    # Observer path mirrors get_current_user: a JWT is only accepted if the
    # account still exists and is active.
    if token:
        try:
            payload = decode_token(token)
            user = await db.get(User, int(payload["sub"]))
            if user is not None and user.is_active:
                return None, True
        except (JWTError, KeyError, ValueError):
            pass
    return None, False


async def _send_presets(websocket: WebSocket, db, utility_id) -> None:
    """Send this utility its ``ontime.presets`` tables (blobs: only ever on its own socket)."""
    from app.domains.micplan import service as micplan_service

    for table in await micplan_service.presets_payloads(db, utility_id):
        await websocket.send_text(
            json.dumps({"type": "ontime.presets", "utility_only": True, "payload": table})
        )


def _int_or_none(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


async def _refresh_link_health(utility_id: UUID) -> None:
    """Best-effort: the screens' Link health follows the connection (issue #199)."""
    from app.domains.display import live as display_live

    try:
        async with db_mod.SessionLocal() as fresh:
            await display_live.refresh_link_health(fresh, utility_id)
    except Exception:  # noqa: BLE001 - a screen's health badge must never break the Link socket
        logger.warning("could not refresh display link health", exc_info=True)


@router.websocket("/ws/sync-utilities")
async def sync_utility_ws(websocket: WebSocket, db: AsyncSession = Depends(get_db)) -> None:
    utility, is_observer = await _authenticate(websocket, db)
    # Authenticating began a transaction. An observer never uses the session again, so end it now.
    # (A utility keeps using it; it ends its transaction before every idle wait, below.)
    # ``commit`` rather than ``rollback``/``close``: with expire_on_commit off the ``utility`` row
    # stays readable, which the loop relies on, while the connection goes back to the pool.
    await db.commit()
    if utility is None and not is_observer:
        await websocket.close(code=1008)
        return

    await websocket.accept()

    if is_observer:
        manager.add_observer(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            manager.remove_observer(websocket)
        return

    utility_id = str(utility.id)
    await manager.connect(utility_id, websocket)
    await presence.mark(utility_id)  # seen as connected by every API worker
    try:
        # Push stored settings on every connect: a restarted utility must not keep
        # stale local configuration after someone changed it in Stagewire.
        await websocket.send_text(
            json.dumps({"type": "sync.settings", "payload": service.settings_payload(utility)})
        )
        # A reconnecting utility must also get its current channel lists: assignments
        # are only broadcast at push time, so without this replay a client that was
        # offline when the user pushed stays stale forever. They are marked "replay": the
        # utility adopts them for the console check but writes nothing until the next Send
        # (protocol 33), so a reconnect never overwrites a change made on the console.
        for assignment in await service.list_assignments(db, utility_id=utility.id):
            snapshot = await service.build_snapshot(
                db,
                job_id=assignment.job_id,
                list_id=assignment.list_id,
                revision=time.time_ns(),
            )
            if snapshot is None:
                continue
            await websocket.send_text(
                json.dumps(
                    {
                        "type": "sync.assignment",
                        "payload": {
                            "replay": True,
                            "assignment_id": str(assignment.id),
                            "job_id": str(assignment.job_id),
                            "list_id": str(assignment.list_id),
                            "snapshot": snapshot.model_dump(mode="json"),
                        },
                    }
                )
            )
        # Same replay for video: a Link process restarted after the push must get
        # its compound devices (and their stream keys) again, not sit idle forever.
        # Sent directly to this socket — the snapshot's keys must never be broadcast
        # to the sync page's UI observers.
        from app.domains.video import sync_service as video_sync

        for video_assignment in await video_sync.list_assignments(db, utility_id=utility.id):
            video_snapshot = await video_sync.build_snapshot(
                db,
                job_id=video_assignment.job_id,
                assignment_id=video_assignment.id,
                revision=video_assignment.applied_revision
                if video_assignment.applied_revision >= 0
                else time.time_ns(),
            )
            await websocket.send_text(
                json.dumps(
                    {
                        "type": "video.assignment",
                        "utility_only": True,
                        "payload": {
                            "assignment_id": str(video_assignment.id),
                            "job_id": str(video_assignment.job_id),
                            "snapshot": video_snapshot.model_dump(mode="json"),
                        },
                    }
                )
            )
        # Tell a (re)connecting Link which Ontime rundowns to watch. Sent straight to this socket:
        # watches name jobs and lists, which UI observers have no business seeing.
        from app.domains.micplan import service as micplan_service

        await websocket.send_text(
            json.dumps(
                {
                    "type": "ontime.watch",
                    "utility_only": True,
                    "payload": await micplan_service.watch_payload(db, utility.id),
                }
            )
        )
        # And the live-name tables it follows while Ontime plays. Link caches them on disk, so a
        # show survives the venue losing internet; this replay only refreshes that cache.
        for live in await micplan_service.live_payloads(db, utility.id):
            await websocket.send_text(
                json.dumps({"type": "ontime.live", "utility_only": True, "payload": live})
            )
        # ...and the person presets / baselines it applies and restores with (also cached on disk).
        await _send_presets(websocket, db, utility.id)
        # Planned FreeShow endpoints (issue #195): a restarted Link must re-learn which outputs /
        # shows this job expects, so its readiness report can be checked on this same socket.
        await _send_freeshow_assignments(websocket, db, utility.id)
        # Shure receiver/channel bindings (issue #198): a restarted Link must re-learn its
        # planned receivers so it can name them and report status without a re-push.
        await _send_shure_assignments(websocket, db, utility.id)
        await publish_utility_event(
            utility_id,
            {"type": "sync.presence", "payload": {"utility_id": utility_id, "connected": True}},
        )
        await _refresh_link_health(utility.id)
    except BaseException:
        # The greeting sends can fail if the utility closes during the handshake (or the task is
        # cancelled). This runs before the receive loop's own try/finally, so without this the
        # connection would stay registered and the utility would look connected until it
        # reconnects and replaces the stale entry.
        manager.disconnect(utility_id, websocket)
        await presence.clear(utility_id)
        raise
    try:
        while True:
            # A Link stays connected for the whole show. Whatever this iteration read left a
            # transaction open on the long-lived session, and with it a pooled connection held
            # idle until the next message (about fifteen connected Links would exhaust the pool).
            # Ending it here releases the connection for the wait; the next query starts a new one.
            await db.commit()
            raw = await websocket.receive_text()
            await presence.refresh(utility_id)
            try:
                message = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(message, dict):
                continue
            event_type = message.get("type")
            payload = message.get("payload") or {}
            if event_type == "sync.hello":
                await service.record_hello(db, utility, payload)
                await _refresh_link_health(utility.id)
                # A hello can be re-sent after the operator enables the FreeShow / Shure plugin
                # locally: replay the planned endpoints and receivers so the (now capable) Link
                # starts reporting on them.
                await _send_freeshow_assignments(websocket, db, utility.id)
                await _send_shure_assignments(websocket, db, utility.id)
                await websocket.send_text(
                    json.dumps(
                        {
                            "type": "sync.ready",
                            "payload": {
                                "utility_id": utility_id,
                                "heartbeat_seconds": HEARTBEAT_SECONDS,
                            },
                        }
                    )
                )
                await publish_utility_event(
                    utility_id,
                    {
                        "type": "sync.presence",
                        "payload": {
                            "utility_id": utility_id,
                            "connected": True,
                            "platform": utility.platform,
                            "version": utility.version,
                            "console_model": utility.console_model,
                            # So the registry page can flag an old Link the moment it connects.
                            "outdated": link_is_outdated(utility.capabilities),
                            # ...and enable its Restart item without a page reload.
                            "can_restart": link_can_restart(utility.capabilities),
                            # What the connected mixer supports (Link re-sends hello when the user
                            # switches mixers), so the utilities page updates without a reload.
                            "console": (utility.capabilities or {}).get("console"),
                            # Carried whole so the preset UI can read the Link's protocol (fade
                            # gating) without a second registry fetch and without a page reload.
                            "capabilities": utility.capabilities or {},
                        },
                    },
                )
            elif event_type == "sync.status":
                assignment_id = payload.get("assignment_id")
                try:
                    assignment = await service.get_assignment(db, UUID(str(assignment_id)))
                except (TypeError, ValueError):
                    assignment = None
                # A utility may only report on an assignment that actually belongs to it.
                if assignment is not None and str(assignment.utility_id) == utility_id:
                    try:
                        revision = int(payload.get("applied_revision", -1))
                    except (TypeError, ValueError):
                        revision = -1
                    await service.record_status(
                        db,
                        assignment,
                        applied_revision=revision,
                        last_error=str(payload.get("last_error") or "")[:1024],
                    )
                    await publish_utility_event(
                        utility_id,
                        {
                            "type": "sync.status",
                            "payload": {
                                "utility_id": utility_id,
                                "assignment_id": str(assignment.id),
                                "applied_revision": revision,
                                "last_error": str(payload.get("last_error") or "")[:1024],
                            },
                        },
                    )
            elif event_type == "sync.refresh":
                # A job edit asks for fresh snapshots. Re-send both audio and
                # video assignments so either side of a shared job stays live.
                from app.domains.video import sync_service as video_sync

                for video_assignment in await video_sync.list_assignments(
                    db, utility_id=utility.id
                ):
                    video_snapshot = await video_sync.build_snapshot(
                        db,
                        job_id=video_assignment.job_id,
                        assignment_id=video_assignment.id,
                        revision=time.time_ns(),
                    )
                    await websocket.send_text(
                        json.dumps(
                            {
                                "type": "video.assignment",
                                "utility_only": True,
                                "payload": {
                                    "assignment_id": str(video_assignment.id),
                                    "job_id": str(video_assignment.job_id),
                                    "snapshot": video_snapshot.model_dump(mode="json"),
                                },
                            }
                        )
                    )
                for current in await service.list_assignments(db, utility_id=utility.id):
                    snapshot = await service.build_snapshot(
                        db,
                        job_id=current.job_id,
                        list_id=current.list_id,
                        revision=time.time_ns(),
                    )
                    if snapshot is None:
                        continue
                    await websocket.send_text(
                        json.dumps(
                            {
                                "type": "sync.assignment",
                                "payload": {
                                    "replay": True,
                                    "assignment_id": str(current.id),
                                    "job_id": str(current.job_id),
                                    "list_id": str(current.list_id),
                                    "snapshot": snapshot.model_dump(mode="json"),
                                },
                            }
                        )
                    )
                # A channel edit can move a mic or rename a pin, which changes the live names.
                from app.domains.micplan import service as micplan_refresh

                async with db_mod.SessionLocal() as fresh:
                    live_tables = await micplan_refresh.live_payloads(fresh, utility.id)
                for live in live_tables:
                    await websocket.send_text(
                        json.dumps({"type": "ontime.live", "utility_only": True, "payload": live})
                    )
                async with db_mod.SessionLocal() as fresh:
                    await _send_presets(websocket, fresh, utility.id)
                # A job edit may have changed planned FreeShow endpoints or Shure bindings:
                # re-send both so Link's next report reflects the current graph.
                async with db_mod.SessionLocal() as fresh:
                    await _send_freeshow_assignments(websocket, fresh, utility.id)
                async with db_mod.SessionLocal() as fresh:
                    await _send_shure_assignments(websocket, fresh, utility.id)
            elif event_type == "sync.settings.ack":
                try:
                    revision = int(payload.get("revision", -1))
                except (TypeError, ValueError):
                    revision = -1
                log_level = payload.get("log_level")
                await service.record_settings_ack(
                    db,
                    utility,
                    revision,
                    log_level=log_level if isinstance(log_level, str) else None,
                )
                await publish_utility_event(
                    utility_id,
                    {
                        "type": "sync.settings.status",
                        "payload": {"utility_id": utility_id, "revision": revision},
                    },
                )
                if isinstance(log_level, str) and utility.capabilities is not None:
                    # presence carries the whole capabilities dict: an open dialog takes it in
                    await publish_utility_event(
                        utility_id,
                        {
                            "type": "sync.presence",
                            "payload": {
                                "utility_id": utility_id,
                                "connected": True,
                                "capabilities": utility.capabilities,
                            },
                        },
                    )
            elif event_type == "video.status":
                # Mirrors sync.status but for the video assignment: a utility may
                # only report on an assignment that belongs to it.
                from app.domains.video import sync_service as video_sync

                try:
                    video_assignment = await video_sync.get_assignment(
                        db, UUID(str(payload.get("assignment_id")))
                    )
                except (TypeError, ValueError):
                    video_assignment = None
                if video_assignment is not None and str(video_assignment.utility_id) == utility_id:
                    try:
                        revision = int(payload.get("applied_revision", -1))
                    except (TypeError, ValueError):
                        revision = -1
                    await video_sync.record_status(
                        db,
                        video_assignment,
                        applied_revision=revision,
                        last_error=str(payload.get("last_error") or "")[:1024],
                    )
                    await publish_utility_event(
                        utility_id,
                        {
                            "type": "video.status",
                            "payload": {
                                "utility_id": utility_id,
                                "assignment_id": str(video_assignment.id),
                                "applied_revision": revision,
                                "last_error": str(payload.get("last_error") or "")[:1024],
                            },
                        },
                    )
            elif event_type == "freeshow.status":
                # Link's FreeShow plugin health + showday readiness report (issue #195). Validation
                # is deliberately best-effort: a malformed/partial report must not kill the socket,
                # and any fields a newer Link adds are carried through by extra="allow".
                try:
                    ingest = FreeShowStatusIngest.model_validate(payload)
                except (ValueError, TypeError) as exc:
                    logger.warning("invalid freeshow status from %s: %s", utility_id, exc)
                else:
                    readiness = ingest.model_dump(mode="json")
                    updated_at = time.time_ns() // 1_000_000
                    readiness["utility_id"] = utility_id
                    readiness["updated_at"] = updated_at
                    # Only report on jobs this utility was actually pushed (an assignment is the
                    # "this Link serves this job" relationship); otherwise one venue's Link could
                    # mark another venue's job ready.
                    from app.domains.video import sync_service as video_sync

                    served = {
                        a.job_id for a in await service.list_assignments(db, utility_id=utility.id)
                    } | {
                        a.job_id
                        for a in await video_sync.list_assignments(db, utility_id=utility.id)
                    }
                    if ingest.job_id in served:
                        # Realtime only: the readiness card is a live view, not persisted state, so
                        # a page opened before this report simply shows "waiting for Link".
                        await publish_job_event(ingest.job_id, "freeshow.readiness", readiness)
                    # Compact health for the utilities-page badge; observers never see job data.
                    await publish_utility_event(
                        utility_id,
                        {
                            "type": "freeshow.status",
                            "payload": {
                                "utility_id": utility_id,
                                "job_id": str(ingest.job_id),
                                "reachable": ingest.reachable,
                                "warning_count": len(ingest.warnings),
                                "updated_at": updated_at,
                            },
                        },
                    )
            elif event_type == "shure.status":
                # Lightweight Shure receiver/metering report (issue #198). No dashboard and no
                # DB write: this is a transient job-room event, deliberately kept separate from
                # the deferred showday telemetry layer. Validation is best-effort so a malformed
                # report from an older/newer Link never kills the socket.
                try:
                    ingest = ShureStatusIngest.model_validate(payload)
                except (ValueError, TypeError) as exc:
                    logger.warning("invalid shure status from %s: %s", utility_id, exc)
                else:
                    from app.domains.video import sync_service as video_sync

                    served = {
                        a.job_id for a in await service.list_assignments(db, utility_id=utility.id)
                    } | {
                        a.job_id
                        for a in await video_sync.list_assignments(db, utility_id=utility.id)
                    }
                    if ingest.job_id in served:
                        report = ingest.model_dump(mode="json")
                        report["utility_id"] = utility_id
                        await publish_job_event(ingest.job_id, "shure.status", report)
                        # The same report feeds the display screens' Shure widget (issue #199).
                        from app.domains.display import live as display_live

                        async with db_mod.SessionLocal() as fresh:
                            await display_live.push(
                                fresh,
                                ingest.job_id,
                                "shure",
                                display_live.shure_section(report),
                            )
                    # Compact health for the utilities page; observers never see job telemetry.
                    await publish_utility_event(
                        utility_id,
                        {
                            "type": "shure.status",
                            "payload": {
                                "utility_id": utility_id,
                                "job_id": str(ingest.job_id),
                                "receiver_count": len(ingest.receivers),
                                "reachable": any(r.reachable for r in ingest.receivers),
                            },
                        },
                    )
            elif event_type == "sync.drift.result":
                # Console drift report (issue #345): names, 48V and patch that differ. Shown on the
                # Sync utilities page (observer sockets of this utility); never stored.
                try:
                    drift = DriftResult.model_validate(payload)
                except (ValueError, TypeError) as exc:
                    logger.warning("invalid drift report from %s: %s", utility_id, exc)
                else:
                    await publish_utility_event(
                        utility_id,
                        {
                            "type": "sync.drift.report",
                            "payload": {"utility_id": utility_id, **drift.model_dump(mode="json")},
                        },
                    )
            elif event_type == "sync.drift.fixed":
                # One drift row written to the console (or why not): back to the observers.
                try:
                    fixed = DriftFixResult.model_validate(payload)
                except (ValueError, TypeError) as exc:
                    logger.warning("invalid drift fix result from %s: %s", utility_id, exc)
                else:
                    await publish_utility_event(
                        utility_id,
                        {
                            "type": "sync.drift.fixed",
                            "payload": {"utility_id": utility_id, **fixed.model_dump(mode="json")},
                        },
                    )
            elif event_type == "shure.discover.progress":
                # How far Link's scan has come (protocol 27+). Cosmetic, so an invalid frame is
                # dropped quietly; the result that follows is what matters.
                try:
                    progress = ShureDiscoveryProgress.model_validate(payload)
                except (ValueError, TypeError):
                    continue
                await publish_utility_event(
                    utility_id,
                    {
                        "type": "shure.discovery.progress",
                        "payload": progress.model_dump(mode="json"),
                    },
                )
            elif event_type == "shure.discover.result":
                # Plain LAN metadata from Link's UDP discovery. Safe for the setup UI observer.
                try:
                    result = ShureDiscoveryResult.model_validate(payload)
                except (ValueError, TypeError) as exc:
                    logger.warning("invalid shure discovery from %s: %s", utility_id, exc)
                else:
                    await publish_utility_event(
                        utility_id,
                        {
                            "type": "shure.discovery.result",
                            "payload": result.model_dump(mode="json"),
                        },
                    )
            elif event_type == "lighting.scan.result":
                # The Lights tab's network check (protocol 34). The job comes from the context this
                # server signed for this Link, never from the Link's own word, so a Link cannot
                # post a report into a job nobody asked it about. The plan is read again now, so
                # the report matches the universes as they are when the answer lands.
                from app.domains.lighting import network as lighting_network

                try:
                    scan = lighting_network.ScanResult.model_validate(payload)
                except (ValueError, TypeError) as exc:
                    logger.warning("invalid lighting scan from %s: %s", utility_id, exc)
                    continue
                verified = lighting_network.verified_context(scan, utility_id)
                if verified is None:
                    logger.warning("unsigned lighting scan result from %s dropped", utility_id)
                    continue
                job_id, artnet_base = verified
                report = await lighting_network.report(db, job_id, scan, artnet_base)
                await publish_job_event(
                    job_id,
                    "lighting.network.result",
                    {
                        "request_id": scan.request_id,
                        "utility_id": utility_id,
                        "utility_name": utility.name,
                        "checked_at": time.time(),
                        **report,
                    },
                )
            elif event_type in ("lighting.rdm.progress", "lighting.rdm.result"):
                # The RDM patch check (protocol 35). Same trust rule as the network check: the job
                # comes from the context this server signed for this Link.
                from app.domains.lighting import network as lighting_network

                try:
                    rdm = lighting_network.RdmResult.model_validate(payload)
                except (ValueError, TypeError) as exc:
                    logger.warning("invalid RDM message from %s: %s", utility_id, exc)
                    continue
                verified = lighting_network.verified_context(rdm, utility_id)
                if verified is None:
                    logger.warning("unsigned RDM message from %s dropped", utility_id)
                    continue
                job_id, artnet_base = verified
                if event_type == "lighting.rdm.progress":
                    await publish_job_event(
                        job_id,
                        "lighting.rdm.progress",
                        {
                            "request_id": rdm.request_id,
                            "read": int(payload.get("read") or 0),
                            "total": int(payload.get("total") or 0),
                        },
                    )
                    continue
                report = await lighting_network.rdm_report(db, job_id, rdm, artnet_base)
                await publish_job_event(
                    job_id,
                    "lighting.rdm.result",
                    {
                        "request_id": rdm.request_id,
                        "utility_id": utility_id,
                        "utility_name": utility.name,
                        "checked_at": time.time(),
                        **report,
                    },
                )
            elif event_type == "video.telemetry":
                # Read-only device state. Proposals are surfaced to the job room
                # so browser clients see a "sync back?" prompt without polling.
                from app.domains.video import sync_service as video_sync

                try:
                    ingest = VideoTelemetryIngest.model_validate(payload)
                    proposals = await video_sync.ingest_telemetry(db, utility_id, ingest)
                except (ValueError, TypeError) as exc:
                    logger.warning("invalid video telemetry from %s: %s", utility_id, exc)
                    proposals = []
                except LookupError as exc:
                    logger.warning("unauthorised video telemetry from %s: %s", utility_id, exc)
                    proposals = []
                for proposal in proposals:
                    event = {
                        "type": "video.sync.proposal",
                        "payload": video_sync.proposal_fingerprint(proposal),
                    }
                    await publish_job_event(proposal.job_id, event["type"], event["payload"])
                    # Same event on the utility socket: the sync-utilities page
                    # is an observer there and must not need to poll.
                    await publish_utility_event(utility_id, event)
            elif event_type == "video.discover.result":
                # Link performed discovery directly against the ATEM on its LAN.
                # Results are plain metadata, safe for the setup UI observer.
                from app.domains.video.sync_schemas import DiscoveryResult
                from app.domains.video.sync_service import save_discovery_results

                try:
                    result = DiscoveryResult.model_validate(payload)
                except (ValueError, TypeError):
                    pass
                else:
                    await save_discovery_results(
                        db, UUID(utility_id), result.request_id, result.kind, result.devices
                    )
                    await publish_utility_event(
                        utility_id,
                        {
                            "type": "video.discovery.result",
                            "payload": result.model_dump(mode="json"),
                        },
                    )
            elif event_type == "ontime.rundown":
                # A rundown (or an error) Link read from Ontime: store it and recompute the
                # pending proposal. Nothing is written to the channel list or back to Ontime.
                # A fresh session per message, not this socket's long-lived ``db``: that session
                # keeps every row it ever loaded in its identity map, so after the user edits
                # the plan or a channel over REST it would still see the old values (a write
                # result would not match its request, a recompute would use stale names).
                async with db_mod.SessionLocal() as fresh:
                    changed = await micplan_service.ingest_rundown(fresh, UUID(utility_id), payload)
                if changed is not None:
                    await micplan_service.publish_changed(changed)
                    # The songs may have changed under an accepted plan: refresh Link's table.
                    async with db_mod.SessionLocal() as fresh:
                        live_tables = await micplan_service.live_payloads(fresh, UUID(utility_id))
                    for live in live_tables:
                        await websocket.send_text(
                            json.dumps(
                                {"type": "ontime.live", "utility_only": True, "payload": live}
                            )
                        )
            elif event_type == "preset.captured":
                # The settings Link read from the console for a pending capture request.
                async with db_mod.SessionLocal() as fresh:
                    changed = await micplan_service.ingest_captured(
                        fresh, UUID(utility_id), payload
                    )
                    request = None
                    if changed is not None:
                        # Link caches presets, so hand it the new table at once.
                        await _send_presets(websocket, fresh, UUID(utility_id))
                        # First capture and the console's ranges are unknown: read them now.
                        request = await micplan_service.auto_describe(fresh, changed)
                if request is not None:
                    await websocket.send_text(
                        json.dumps(
                            {"type": "preset.describe", "utility_only": True, "payload": request}
                        )
                    )
                if changed is not None:
                    await micplan_service.publish_changed(changed)
            elif event_type == "preset.described":
                # The console's description of the editable parameters, for the preset editor.
                async with db_mod.SessionLocal() as fresh:
                    changed = await micplan_service.ingest_described(
                        fresh, UUID(utility_id), payload
                    )
                if changed is not None:
                    await micplan_service.publish_changed(changed)
            elif event_type == "preset.learned":
                # A person's settings as the show changed them (persons only, learning switched on).
                async with db_mod.SessionLocal() as fresh:
                    changed = await micplan_service.ingest_learned(fresh, UUID(utility_id), payload)
                    if changed is not None:
                        await _send_presets(websocket, fresh, UUID(utility_id))
                if changed is not None:
                    await micplan_service.publish_changed(changed)
            elif event_type == "preset.report":
                # What Link applied / restored on the last cue: display only, like ontime.now.
                async with db_mod.SessionLocal() as fresh:
                    changed = await micplan_service.ingest_preset_report(
                        fresh, UUID(utility_id), payload
                    )
                if changed is not None:
                    await micplan_service.publish_changed(changed)
            elif event_type == "ontime.now":
                # Link's best-effort report of the running song (display only; Link has already
                # applied the names locally).
                async with db_mod.SessionLocal() as fresh:
                    changed = await micplan_service.ingest_now(fresh, UUID(utility_id), payload)
                if changed is not None:
                    await micplan_service.publish_changed(changed)
            elif event_type == "freeshow.live":
                # What FreeShow's output shows now (issue #199). Only for a job this utility serves.
                from app.domains.display import live as display_live
                from app.domains.video import sync_service as video_sync

                try:
                    live_job = UUID(str(payload.get("job_id")))
                except ValueError:
                    live_job = None
                served = {
                    a.job_id for a in await video_sync.list_assignments(db, utility_id=utility.id)
                }
                if live_job is not None and live_job in served:
                    await display_live.push(
                        db,
                        live_job,
                        "freeshow",
                        {
                            "cleared": payload.get("cleared") is True,
                            "slide_text": str(payload.get("slide_text") or "")[:500],
                            "group": str(payload.get("group") or "")[:120],
                            "show_name": str(payload.get("show_name") or "")[:120],
                            "slide_index": _int_or_none(payload.get("slide_index")),
                        },
                    )
            elif event_type == "mixer.status":
                # Mute state of the strips a channel list uses (issue #199): shown on the screens.
                from app.domains.display import live as display_live

                async with db_mod.SessionLocal() as fresh:
                    lease = await display_live.ingest_mixer(fresh, UUID(utility_id), payload)
                if lease is not None:
                    # Renewed on every report, so Link stops sending levels by itself if these
                    # stop (issue #341). Only for this Link: no browser needs it.
                    await websocket.send_text(
                        json.dumps({"type": "mixer.meters", "utility_only": True, "payload": lease})
                    )
            elif event_type == "mixer.levels":
                # Live meter levels (issue #341), up to five a second: no database read here.
                from app.domains.display import live as display_live

                await display_live.ingest_levels(UUID(utility_id), payload)
            elif event_type == "mixer.selection":
                # The input in PAFL on the console (issue #339): passed to the job's open tabs,
                # whose channel list follows it when "Follow console" is on. Never stored.
                from app.domains.display import live as display_live

                async with db_mod.SessionLocal() as fresh:
                    await display_live.ingest_selection(fresh, UUID(utility_id), payload)
            elif event_type == "ontime.playback":
                # Link's timer for a channel list (issue #199): cached for new screens and pushed to
                # the job's display screens. Ignored unless this utility serves the list.
                from app.domains.display import live as display_live

                async with db_mod.SessionLocal() as fresh:
                    await display_live.ingest_ontime(fresh, UUID(utility_id), payload)
            elif event_type == "ontime.write.result":
                async with db_mod.SessionLocal() as fresh:
                    changed = await micplan_service.ingest_write_result(
                        fresh, UUID(utility_id), payload
                    )
                if changed is not None:
                    await micplan_service.publish_changed(changed)
            elif event_type == "sync.pong":
                await service.touch_utility(db, utility)
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(utility_id, websocket)
        await presence.clear(utility_id)
        await _refresh_link_health(UUID(utility_id))
        # Publish the disconnect presence on THIS handler's loop. A detached
        # asyncio.create_task() outlives the handler and, on Python 3.15, keeps
        # Starlette's TestClient anyio portal alive at shutdown: asyncio.Runner.close()
        # gathers every remaining task, so thread.join() hangs until pytest-timeout
        # kills the test (a CI flake). Await it here instead, bounded so a slow or
        # stale observer cannot hold the handler open either. Presence is best-effort:
        # swallow cancellation during a genuine shutdown rather than re-raising.
        try:
            await asyncio.wait_for(
                publish_utility_event(
                    utility_id,
                    {
                        "type": "sync.presence",
                        "payload": {"utility_id": utility_id, "connected": False},
                    },
                ),
                timeout=2.0,
            )
        except (TimeoutError, asyncio.CancelledError):
            pass
        except Exception:  # noqa: BLE001 - presence is best effort
            logger.warning("could not publish utility disconnect presence")
