"""The read-only crew (share) view holds only a view-scoped share token, never a user session,
so the job websocket must admit that token read-only and reject anything else."""

import asyncio

from app.domains.audio.ws import job_ws
from app.domains.auth.security import create_share_token
from tests.live_socket import LiveSocket


async def test_crew_websocket_accepts_view_token_and_rejects_garbage():
    job_id = "11111111-1111-1111-1111-111111111111"
    token = create_share_token(job_id)

    # A valid, view-scoped share token for this job is admitted and stays open.
    admitted = LiveSocket(token=token)
    admitted.start(job_ws, job_id)
    await admitted.send("ping")
    await admitted.finish()
    assert admitted.closed_code is None

    # A token that isn't a valid JWT is closed.
    garbage = LiveSocket(token="not-a-real-token")
    garbage.start(job_ws, job_id)
    await garbage.connection_refused()
    assert garbage.closed_code == 1008

    # A token minted for a *different* job is rejected even if otherwise valid.
    other = create_share_token("22222222-2222-2222-2222-222222222222")
    wrong_job = LiveSocket(token=other)
    wrong_job.start(job_ws, job_id)
    await wrong_job.connection_refused()
    assert wrong_job.closed_code == 1008


async def test_a_crew_socket_may_ask_for_meters_and_cannot_flood_the_cache(monkeypatch):
    """Issue #342: ``mixer.watch`` is the one message a job socket sends. A read-only crew socket
    may send it (it changes no shared data). It joins the meters room and marks the job watched,
    but renews that mark at most every few seconds however often it is sent."""
    from app.domains.audio import ws as job_socket

    job_id = "33333333-3333-3333-3333-333333333333"
    writes: list[str] = []

    async def cache_set(key: str, value: str, ttl: int) -> None:
        writes.append(key)

    monkeypatch.setattr(job_socket.realtime_bus, "cache_set", cache_set)
    crew = LiveSocket(token=create_share_token(job_id))
    crew.start(job_ws, job_id)
    for _ in range(3):
        await crew.send("mixer.watch")
    await crew.send("not json at all")
    while crew not in job_socket.manager.rooms.get(job_socket.meters_room(job_id), set()):
        await asyncio.sleep(0.01)
    await crew.send("mixer.watch")
    await crew.finish()
    assert writes == [job_socket.meters_watch_key(job_id)]
    # leaving the socket leaves the meters room too
    assert job_socket.meters_room(job_id) not in job_socket.manager.rooms


async def test_a_revoked_share_link_gets_no_job_room():
    """A token whose share_links row is gone or revoked is refused like a bad token."""
    import uuid

    job_id = "44444444-4444-4444-4444-444444444444"
    revoked = LiveSocket(token=create_share_token(job_id, jti=str(uuid.uuid4())))
    revoked.start(job_ws, job_id)
    await revoked.connection_refused()
    assert revoked.closed_code == 1008


async def test_crew_sockets_get_only_what_the_crew_view_uses():
    """Review 2026-12-23 (S4): the job room's events carry the whole job (notes, customer,
    Stockwire ids). A crew socket hears only "the job changed" and the events its view uses."""
    import json

    from app.domains.audio.ws import ConnectionManager

    class Fake:
        def __init__(self) -> None:
            self.sent: list[dict] = []

        async def send_text(self, text: str) -> None:
            self.sent.append(json.loads(text))

    room = ConnectionManager()
    editor, crew = Fake(), Fake()
    await room.connect(editor, "job")
    await room.connect(crew, "job")
    room.crew.add(crew)

    job = {"id": "job", "title": "Gig", "notes": "door code 1234", "company_name": "Client AB"}
    await room.broadcast("job", {"type": "job.update", "payload": job})
    await room.broadcast("job", {"type": "readiness.ack", "payload": {"key": "x"}})
    await room.broadcast("job", {"type": "graph.device.upsert", "payload": {"id": "d1"}})
    look = {"id": "l1", "name": "Warm", "updated_by": "Anna Editor"}
    await room.broadcast("job", {"type": "lighting.look.upsert", "payload": look})

    assert [m["type"] for m in editor.sent] == [
        "job.update",
        "readiness.ack",
        "graph.device.upsert",
        "lighting.look.upsert",
    ]
    assert editor.sent[0]["payload"]["notes"] == "door code 1234"
    assert editor.sent[3]["payload"]["updated_by"] == "Anna Editor"
    # the crew sees the look, not who saved it
    assert crew.sent == [
        {"type": "job.update", "payload": {"id": "job"}},
        {"type": "graph.device.upsert", "payload": {"id": "d1"}},
        {"type": "lighting.look.upsert", "payload": {"id": "l1", "name": "Warm"}},
    ]
    room.forget(crew)
    assert not room.crew


async def test_live_dmx_reaches_only_the_sockets_that_follow_it():
    """``lighting.monitor.frame`` (up to 16 universes, 30 a second) goes to the job's DMX room,
    which a socket joins with ``lighting.monitor.follow`` while it shows live DMX, never to every
    socket in the job room."""
    from app.domains.audio import ws as job_socket

    job_id = "44444444-4444-4444-4444-444444444444"
    room = job_socket.dmx_room(job_id)
    follower = LiveSocket(token=create_share_token(job_id))
    follower.start(job_ws, job_id)
    await follower.send("lighting.monitor.follow")
    while follower not in job_socket.manager.rooms.get(room, set()):
        await asyncio.sleep(0.01)
    assert len(job_socket.manager.rooms[room]) == 1
    await follower.send("lighting.monitor.unfollow")
    while room in job_socket.manager.rooms:
        await asyncio.sleep(0.01)
    await follower.send("lighting.monitor.follow")
    while follower not in job_socket.manager.rooms.get(room, set()):
        await asyncio.sleep(0.01)
    await follower.finish()
    # closing the socket leaves the DMX room too
    assert room not in job_socket.manager.rooms
