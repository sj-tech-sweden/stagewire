"""Job websocket user-token path.

The job room also admits a view-scoped crew share token (covered in
test_crew_websocket.py). This file pins down the *user* path: a token must resolve
to an existing, active account (mirroring get_current_user) before the room is
joined; a deactivated or unknown account is rejected even with a valid JWT."""

from sqlalchemy import delete

from app.core import db as db_mod
from app.domains.audio.ws import job_ws
from app.domains.auth.models import User
from app.domains.auth.security import create_access_token, hash_password
from tests.live_socket import LiveSocket

JOB_ID = "11111111-1111-1111-1111-111111111111"


async def _user_token(*, active: bool) -> str:
    async with db_mod.SessionLocal() as session:
        await session.execute(delete(User))
        user = User(
            email="job@test.local",
            password_hash=hash_password("jobpass"),
            full_name="Job User",
            role="manager",
            is_active=active,
            is_admin=False,
            auth_source="local",
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return create_access_token(user.id, "job@test.local", "manager")


async def test_job_websocket_accepts_active_user_token():
    socket = LiveSocket(token=await _user_token(active=True))
    socket.start(job_ws, JOB_ID)
    await socket.send("ping")
    await socket.finish()
    assert socket.closed_code is None


async def test_job_websocket_rejects_inactive_user_token():
    socket = LiveSocket(token=await _user_token(active=False))
    socket.start(job_ws, JOB_ID)
    await socket.connection_refused()
    assert socket.closed_code == 1008


async def test_job_websocket_rejects_unknown_user_token():
    unknown = create_access_token(999999, "ghost@test.local", "manager")
    socket = LiveSocket(token=unknown)
    socket.start(job_ws, JOB_ID)
    await socket.connection_refused()
    assert socket.closed_code == 1008
