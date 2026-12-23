"""sync.ready tells Link the newest protocol and where to download it, so Link itself can say
"a newer Link is out" (release review: no update prompt)."""

import pytest
from sqlalchemy import delete

from app.core import db as db_mod
from app.core.config import get_settings
from app.domains.sync.models import SyncAssignment, SyncUtility
from app.domains.sync.schemas import LATEST_LINK_PROTOCOL
from app.domains.sync.ws import manager as utility_manager
from app.domains.sync.ws import sync_utility_ws
from tests.live_socket import LiveSocket
from tests.test_sync import _seed_token


@pytest.fixture(autouse=True)
async def _clean_sync_rows():
    async with db_mod.SessionLocal() as db:
        await db.execute(delete(SyncAssignment))
        await db.execute(delete(SyncUtility))
        await db.commit()
    yield
    utility_manager.connections.clear()
    utility_manager.job_rooms.clear()


async def test_sync_ready_names_the_latest_protocol_and_the_download_page():
    raw, _headers = await _seed_token()
    link = LiveSocket(token=raw)
    link.start(sync_utility_ws)
    await link.wait_for("sync.settings")
    await link.send("sync.hello", {"capabilities": {"protocol": LATEST_LINK_PROTOCOL - 1}})
    ready = (await link.wait_for("sync.ready"))["payload"]
    assert ready["latest_protocol"] == LATEST_LINK_PROTOCOL
    assert ready["download_url"] == get_settings().link_download_url
    assert ready["download_url"].startswith("https://")
    await link.finish()
