"""Live light straight from a console on the job's socket (lighting/live_console.py): it says it is
there, sends only while a view follows, its frames reach the views that follow and nobody else, and
only an editor's socket can be a console."""

import asyncio
import uuid

from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.domains.audio.ws import job_ws, manager, realtime_bus
from app.domains.auth.models import User
from app.domains.auth.security import create_access_token
from app.domains.lighting import live_console
from app.main import app
from tests.live_socket import TIMEOUT, LiveSocket

FRAME = {"universe": 2, "levels": [9, 8], "sources": [{"kind": "console", "name": "FOH"}]}


async def _in_the_room(job_id: str, count: int) -> None:
    async with asyncio.timeout(TIMEOUT):
        while len(manager.rooms.get(job_id, ())) < count:
            await asyncio.sleep(0.01)


async def _status(job_id: str, headers: dict) -> dict:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return (await client.get(f"/api/v1/jobs/{job_id}/lighting/console", headers=headers)).json()


async def test_a_console_feeds_the_views_that_follow(auth_headers) -> None:
    token = auth_headers["Authorization"].removeprefix("Bearer ")
    job_id = str(uuid.uuid4())
    view, page, console = (LiveSocket(token=token) for _ in range(3))
    for socket in (view, page, console):
        socket.start(job_ws, job_id)
    await _in_the_room(job_id, 3)
    assert await _status(job_id, auth_headers) == {"online": False}

    # a view that is open before the console: it is asked for light as soon as it says hello
    await view.send("lighting.monitor.follow")
    await console.send("lighting.console.frame", FRAME)  # before hello: not a console yet
    await console.send("lighting.console.hello", {"name": "FOH"})
    wanted = await console.wait_for("lighting.console.wanted")
    assert wanted["payload"] == {"seconds": live_console.WANTED_SECONDS}
    assert (await page.wait_for("lighting.console.status"))["payload"] == {
        "online": True,
        "name": "FOH",
    }
    assert await _status(job_id, auth_headers) == {"online": True, "name": "FOH"}

    await console.send("lighting.console.frame", {"universe": 0, "levels": []})  # not a universe
    await console.send("lighting.console.frame", FRAME)
    frame = (await view.wait_for("lighting.monitor.frame"))["payload"]
    assert (frame["universe"], frame["levels"]) == (2, [9, 8])
    assert frame["sources"][0]["name"] == "FOH"
    assert len(view.of_type("lighting.monitor.frame")) == 1

    # saying hello again changes nothing for the others
    await console.send("lighting.console.hello", {"name": "FOH"})
    await console.finish()
    assert (await page.wait_for("lighting.console.status"))["payload"] == {"online": False}
    assert len(page.of_type("lighting.console.status")) == 2
    assert page.of_type("lighting.monitor.frame") == []
    assert await _status(job_id, auth_headers) == {"online": False}
    await view.finish()
    await page.finish()
    realtime_bus._cache.clear()


async def test_a_viewer_is_no_console_and_a_late_close_leaves_the_next_one(auth_headers) -> None:
    async with db_mod.SessionLocal() as db:
        viewer = User(email="viewer2@test.local", role="viewer", is_active=True)
        db.add(viewer)
        await db.commit()
        await db.refresh(viewer)
    job_id = str(uuid.uuid4())
    socket = LiveSocket(token=create_access_token(viewer.id, viewer.email, "viewer"))
    socket.start(job_ws, job_id)
    await socket.send("lighting.console.hello", {"name": "Not me"})
    await socket.finish()
    assert await _status(job_id, auth_headers) == {"online": False}

    # a console that reconnected: its old socket closes after the new one said hello
    token = auth_headers["Authorization"].removeprefix("Bearer ")
    old, new = LiveSocket(token=token), LiveSocket(token=token)
    for one in (old, new):
        one.start(job_ws, job_id)
        await one.send("lighting.console.hello", {"name": "FOH"})
        await one.send("lighting.monitor.follow")
        await one.wait_for("lighting.console.wanted")
    await old.finish()
    assert (await _status(job_id, auth_headers))["online"] is True
    await new.finish()
    assert (await _status(job_id, auth_headers))["online"] is False
    realtime_bus._cache.clear()
