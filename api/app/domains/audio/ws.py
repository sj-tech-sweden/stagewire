import json
import logging
import time
import uuid

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from jwt import PyJWTError as JWTError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db
from app.core.realtime_bus import RealtimeBus
from app.domains.auth.deps import can_edit
from app.domains.auth.models import User
from app.domains.auth.security import decode_token, verify_share_token
from app.domains.auth.sessions import is_revoked

logger = logging.getLogger(__name__)

router = APIRouter()

# Per-process identity stamped on every pub/sub envelope so a worker ignores the
# messages it published itself (it already delivered those locally).
SENDER_ID = uuid.uuid4().hex

# Cross-worker fan-out bridge. Disabled in the test environment (no Valkey, and the
# pytest suite exercises the in-process path only) so it never touches the network
# during tests. In every other environment it publishes to, and subscribes from, the
# shared Valkey channel; if Valkey is unreachable it degrades to in-process only.
realtime_bus = RealtimeBus(
    get_settings().redis_url,
    SENDER_ID,
    enabled=get_settings().app_env != "test",
)


# What a crew socket (a share link, no account) is sent. The crew view refetches its own
# token-scoped endpoints when it hears these, and draws device and edge payloads directly; it never
# needs anything else in the job room (job notes, customer, Stockwire ids, Link and readiness
# events). Job-level events are cut down to the id, so the crew learns "the job changed" only.
CREW_EVENT_PREFIXES = ("list.", "channel.", "lighting.", "graph.device.", "graph.edge.", "device.")
CREW_EVENT_TYPES = frozenset({"mixer.levels", "job.delete", "history.restore", "micplan.upsert"})
CREW_ID_ONLY_TYPES = frozenset({"job.update", "stockwire.job.upsert"})
# Account names on an event (lighting looks and recordings) that a crew socket is not sent.
CREW_HIDDEN_KEYS = frozenset({"updated_by", "created_by"})


def crew_message(message: dict) -> dict | None:
    """The form of a job-room message a crew socket gets, or None when it gets none."""
    kind = str(message.get("type") or "")
    if kind in CREW_ID_ONLY_TYPES:
        payload = message.get("payload")
        job_id = payload.get("id") if isinstance(payload, dict) else None
        return {"type": kind, "payload": {"id": job_id}}
    if kind in CREW_EVENT_TYPES or kind.startswith(CREW_EVENT_PREFIXES):
        payload = message.get("payload")
        if isinstance(payload, dict) and CREW_HIDDEN_KEYS & payload.keys():
            # who saved a look or recording is the team's business, not a share link's
            payload = {k: v for k, v in payload.items() if k not in CREW_HIDDEN_KEYS}
            return {**message, "payload": payload}
        return message
    return None


class ConnectionManager:
    def __init__(self) -> None:
        self.rooms: dict[str, set[WebSocket]] = {}
        # sockets opened with a crew share link: they get ``crew_message`` forms only
        self.crew: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket, job_id: str) -> None:
        self.rooms.setdefault(job_id, set()).add(websocket)

    def disconnect(self, websocket: WebSocket, job_id: str) -> None:
        room = self.rooms.get(job_id)
        if room:
            room.discard(websocket)
            if not room:
                self.rooms.pop(job_id, None)

    def forget(self, websocket: WebSocket) -> None:
        self.crew.discard(websocket)

    async def broadcast(self, job_id: str, message: dict) -> None:
        room = self.rooms.get(job_id)
        if not room:
            return
        # The publish path is best-effort (AGENTS.md §11, realtime_bus): a mutation
        # must never 500 because its realtime event failed to serialize. Guard the
        # serialization so a non-JSON-serializable payload is skipped (with a warning)
        # instead of propagating and aborting the originating write.
        try:
            data = json.dumps(message)
        except (TypeError, ValueError):
            logger.warning("realtime message for %s is not JSON serializable; skipping", job_id)
            return
        crew_data: str | None = None
        if self.crew & room:
            crew = crew_message(message)
            crew_data = json.dumps(crew) if crew is not None else None
        stale: list[WebSocket] = []
        for websocket in list(room):
            text = crew_data if websocket in self.crew else data
            if text is None:
                continue
            try:
                await websocket.send_text(text)
            except Exception:
                stale.append(websocket)
        for websocket in stale:
            self.disconnect(websocket, job_id)


manager = ConnectionManager()

# Venue base-rig editing reuses the same realtime shape as jobs. A venue rig is
# edited by admins in the venue workspace, so it gets its own room keyed by venue id
# (no share-token fallback — venues are not shared with the crew mobile view).
venue_manager = ConnectionManager()

# Company-wide data (issue #323: the channel templates in Settings) is shared by every user, not
# by a job or venue, so it has one room every logged-in client joins (``/ws/instance``). Same
# auth as the venue room (an existing, active account; no share tokens) and the same Valkey
# bridge (scope ``instance``) so it reaches clients on every worker.
instance_manager = ConnectionManager()
INSTANCE_ROOM = "all"


# Event types are documented where they are sent. Lifecycle and venue power, for orientation:
# ``job.delete`` / ``venue.delete`` ({"id"}) when the open job or venue is deleted (the page leads
# back to its list); ``power_group.upsert`` (row) / ``power_group.delete`` ({"id"}) next to
# ``outlet.upsert`` / ``outlet.delete``, sent to the venue room and every job in the venue
# (venues/router.py ``_publish_power``).
async def publish_job_event(job_id, event_type: str, payload) -> None:
    """Broadcast a realtime event to all clients viewing the given job.

    Delivered locally (in-process) and, when a Valkey bridge is active, published to
    the shared channel so other API workers forward it to their own connected clients.
    """
    if hasattr(payload, "model_dump"):
        payload = payload.model_dump(mode="json")
    message = {"type": event_type, "payload": payload}
    await manager.broadcast(str(job_id), message)
    await realtime_bus.publish("job", str(job_id), message)


# Live meter levels for the mic plan views (issue #342). They move five times a second, so they go
# only to the job sockets that asked for them (``mixer.watch``), never to the whole job room, which
# also holds Link itself and every editor. The meters room is an ordinary room of the same manager
# under its own key, so cross-worker delivery is the usual "job" scope on the realtime bus.
METER_WATCH_SECONDS = 20
# A socket renews the watched mark at most this often, however often it sends ``mixer.watch``, so a
# misbehaving tab cannot turn its socket into a stream of cache writes.
METER_WATCH_RENEW_SECONDS = 5


def meters_room(job_id) -> str:
    return f"meters:{job_id}"


def meters_watch_key(job_id) -> str:
    # Read by the worker that holds the Link socket when it decides whether Link sends levels.
    return f"stagewire:meters:watch:{job_id}"


async def publish_meter_levels(job_id, payload: dict) -> None:
    message = {"type": "mixer.levels", "payload": payload}
    await manager.broadcast(meters_room(job_id), message)
    await realtime_bus.publish("job", meters_room(job_id), message)


# Live DMX from the Link's monitor (``lighting.monitor.frame``): up to 16 universes, up to 30
# times a second each. Like meters it goes only to the sockets of views that show it (the DMX
# monitor table and the 3D view's live light send ``lighting.monitor.follow`` while open), never to
# the whole job room with every tab and crew phone in it. Membership lasts until
# ``lighting.monitor.unfollow`` or the socket closes; Link's own watch (the REST call) times out.
def dmx_room(job_id) -> str:
    return f"dmx:{job_id}"


async def publish_monitor_frame(job_id, payload: dict) -> None:
    message = {"type": "lighting.monitor.frame", "payload": payload}
    await manager.broadcast(dmx_room(job_id), message)
    await realtime_bus.publish("job", dmx_room(job_id), message)


async def _handle_client_message(websocket: WebSocket, job_id: str, raw: str, state: dict) -> None:
    """The only messages a job socket sends: ``mixer.watch`` / ``mixer.unwatch`` (issue #342),
    ``lighting.monitor.follow`` / ``.unfollow`` (live DMX, ``dmx_room``) and, from an editor's
    socket only, what a lighting console sends (``lighting.console.*``, lighting/live_console.py).

    A mic plan view sends ``mixer.watch`` every few seconds while it is open. That keeps its socket
    in the meters room and marks the job as watched for ``METER_WATCH_SECONDS``, which is what lets
    Link send levels. Nothing here changes shared data, so a read-only crew socket may send it.
    ``state`` is this socket's own (``watched_at``, ``can_edit``), kept by the socket's loop.
    """
    try:
        message = json.loads(raw)
    except (TypeError, ValueError):
        return
    from app.domains.lighting import live_console  # it publishes through this module

    kind = message.get("type") if isinstance(message, dict) else None
    if kind == "mixer.watch":
        await manager.connect(websocket, meters_room(job_id))
        now = time.monotonic()
        if now - state.get("watched_at", float("-inf")) >= METER_WATCH_RENEW_SECONDS:
            state["watched_at"] = now
            await realtime_bus.cache_set(meters_watch_key(job_id), "1", METER_WATCH_SECONDS)
    elif kind == "mixer.unwatch":
        manager.disconnect(websocket, meters_room(job_id))
        state.pop("watched_at", None)
    elif kind == "lighting.monitor.follow":
        await manager.connect(websocket, dmx_room(job_id))
        await live_console.want(job_id, state)
    elif kind == "lighting.monitor.unfollow":
        manager.disconnect(websocket, dmx_room(job_id))
    elif isinstance(kind, str) and kind.startswith("lighting.console.") and state.get("can_edit"):
        await live_console.receive(job_id, kind, message.get("payload"), state)


async def publish_venue_event(venue_id, event_type: str, payload) -> None:
    """Broadcast a realtime event to all clients editing the given venue base rig.

    Mirrors :func:`publish_job_event` for the venue scope (a venue base-rig device
    mirrored into NetBox carries ``stagewire_venue_id``, not ``stagewire_job_id``, so
    NetBox events resolve to this room instead of a job room).
    """
    if hasattr(payload, "model_dump"):
        payload = payload.model_dump(mode="json")
    message = {"type": event_type, "payload": payload}
    await venue_manager.broadcast(str(venue_id), message)
    await realtime_bus.publish("venue", str(venue_id), message)


# Instance events: ``channel_templates.update`` (the whole template set) when an admin saves or
# resets the channel templates (settings/channel_templates.py); ``lighting.own_fixture.upsert`` /
# ``lighting.own_fixture.delete`` for the company's own fixtures (lighting/own_fixtures.py).
async def publish_instance_event(event_type: str, payload) -> None:
    """Broadcast a realtime event to every logged-in client (company-wide data)."""
    if hasattr(payload, "model_dump"):
        payload = payload.model_dump(mode="json")
    message = {"type": event_type, "payload": payload}
    await instance_manager.broadcast(INSTANCE_ROOM, message)
    await realtime_bus.publish("instance", INSTANCE_ROOM, message)


async def deliver_cross_worker(envelope: dict) -> None:
    """Forward a pub/sub envelope (from another worker) into our local rooms.

    Ignores envelopes we published ourselves via ``sender_id`` to avoid echo, and
    routes by scope to the matching in-process room manager.
    """
    if envelope.get("sender_id") == SENDER_ID:
        return
    scope = envelope.get("scope")
    scope_id = envelope.get("scope_id")
    message = envelope.get("message")
    if not scope_id or not message:
        return
    if scope == "job":
        await manager.broadcast(str(scope_id), message)
    elif scope == "venue":
        await venue_manager.broadcast(str(scope_id), message)
    elif scope == "instance":
        await instance_manager.broadcast(INSTANCE_ROOM, message)
    elif scope == "sync_utility":
        # Imported lazily: sync.ws imports this module's managers, so a module-level
        # import here would create a cycle. The sync manager owns the utility sockets
        # attached to this worker and joins them to job rooms as needed.
        from app.domains.sync.ws import deliver_cross_worker as deliver_sync

        await deliver_sync(envelope)
    elif scope == "display":
        # Imported lazily for the same reason as the sync scope: display.ws imports this module.
        from app.domains.display.ws import deliver_cross_worker as deliver_display

        await deliver_display(str(scope_id), message)


async def start_realtime_bus() -> None:
    """Start the cross-worker subscriber. No-op in the test environment."""
    await realtime_bus.start(deliver_cross_worker)


async def stop_realtime_bus() -> None:
    """Stop the cross-worker subscriber and close the Valkey client."""
    await realtime_bus.stop()


@router.websocket("/ws/jobs/{job_id}")
async def job_ws(websocket: WebSocket, job_id: str, db: AsyncSession = Depends(get_db)) -> None:
    token = websocket.query_params.get("token")
    user_id = None
    may_edit = False
    share_job_id = None
    if token:
        # Mirror get_current_user: a user JWT is only admitted if the account exists and
        # is active. Without this check a revoked/deactivated account holding a still-valid
        # JWT could open the realtime room (REST would reject it) and receive every event
        # for the job. We resolve the account here rather than trusting the token alone.
        try:
            payload = decode_token(token)
            candidate = await db.get(User, int(payload["sub"]))
            if candidate is not None and candidate.is_active and not await is_revoked(payload):
                user_id = candidate.id
                may_edit = can_edit(candidate)
        except (JWTError, KeyError, ValueError):
            user_id = None
        # A logged-in session was not found — fall back to a read-only, view-scoped share token
        # (used by the day-of-show crew mobile view, which has no user session).
        if user_id is None:
            from app.domains.share.service import check_share_link

            try:
                claims = verify_share_token(token)
                if str(claims.get("job_id")) == str(job_id):
                    await check_share_link(db, claims)  # a revoked link gets no room either
                    share_job_id = claims.get("job_id")
            except ValueError:
                share_job_id = None
    # A job in the trash has no room (like REST, which answers 404 for it).
    if user_id is not None or share_job_id is not None:
        from app.domains.audio.models import ProductionJob

        try:
            room_job = await db.get(ProductionJob, uuid.UUID(str(job_id)))
        except ValueError:
            room_job = None
        if room_job is not None and room_job.deleted_at is not None:
            user_id = share_job_id = None
    # The session was only needed to look the account up. Authenticating began a transaction on it,
    # and a socket can stay open for hours: hand the connection back now instead of holding it
    # (idle in transaction) until the tab closes. See tests/test_ws_idle_session.py.
    await db.close()
    if user_id is None and share_job_id is None:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    if user_id is None:
        manager.crew.add(websocket)
    await manager.connect(websocket, job_id)
    state: dict = {"can_edit": may_edit and user_id is not None}
    try:
        while True:
            await _handle_client_message(websocket, job_id, await websocket.receive_text(), state)
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket, job_id)
        manager.disconnect(websocket, meters_room(job_id))
        manager.disconnect(websocket, dmx_room(job_id))
        manager.forget(websocket)
        if state.get("console"):
            from app.domains.lighting import live_console

            await live_console.gone(job_id, state)


@router.websocket("/ws/venues/{venue_id}")
async def venue_ws(websocket: WebSocket, venue_id: str, db: AsyncSession = Depends(get_db)) -> None:
    # Venues are edited by authenticated users (no crew share-token fallback; the venue
    # base rig is admin workspace, not the day-of-show crew view). Admit a token only if it
    # resolves to an existing, active account — mirroring get_current_user so a revoked
    # account cannot open the room.
    token = websocket.query_params.get("token")
    user_id = None
    if token:
        try:
            payload = decode_token(token)
            candidate = await db.get(User, int(payload["sub"]))
            if candidate is not None and candidate.is_active and not await is_revoked(payload):
                user_id = candidate.id
        except (JWTError, KeyError, ValueError):
            user_id = None
    await db.close()  # authenticating is all this session was for (see job_ws)
    if user_id is None:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    await venue_manager.connect(websocket, venue_id)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        venue_manager.disconnect(websocket, venue_id)


@router.websocket("/ws/instance")
async def instance_ws(websocket: WebSocket, db: AsyncSession = Depends(get_db)) -> None:
    """The company-wide room: any active account, like the venue room (no share tokens, so the
    crew view never joins)."""
    token = websocket.query_params.get("token")
    user_id = None
    if token:
        try:
            payload = decode_token(token)
            candidate = await db.get(User, int(payload["sub"]))
            if candidate is not None and candidate.is_active and not await is_revoked(payload):
                user_id = candidate.id
        except (JWTError, KeyError, ValueError):
            user_id = None
    await db.close()  # authenticating is all this session was for (see job_ws)
    if user_id is None:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    await instance_manager.connect(websocket, INSTANCE_ROOM)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        instance_manager.disconnect(websocket, INSTANCE_ROOM)
