"""Keep Link's reported protocol and Stagewire's "latest" in step (see AGENTS.md section 12).

If you bumped one and not the other, an up-to-date Link would be flagged "outdated" (server ahead)
or an old Link would pass as current (Link ahead). Both live in different packages, so the Link
side is read from its source rather than imported.
"""

import re
from pathlib import Path

import pytest

from app.domains.sync.schemas import LATEST_LINK_PROTOCOL, link_is_outdated

ENGINE = Path(__file__).resolve().parents[2] / "tools/stagewire-link/src/stagewire_link/engine.py"


@pytest.mark.skipif(not ENGINE.exists(), reason="Link sources are not part of this checkout")
def test_link_and_stagewire_agree_on_the_latest_protocol():
    match = re.search(r"^LINK_PROTOCOL\s*=\s*(\d+)", ENGINE.read_text(), re.MULTILINE)
    assert match, "LINK_PROTOCOL not found in Link's engine.py"
    assert int(match.group(1)) == LATEST_LINK_PROTOCOL, (
        "LINK_PROTOCOL (tools/stagewire-link/.../engine.py) and LATEST_LINK_PROTOCOL "
        "(api/app/domains/sync/schemas.py) must be bumped together"
    )


def test_outdated_means_reported_older_or_missing_and_never_unknown():
    assert link_is_outdated(None) is False and link_is_outdated({}) is False  # never connected
    assert link_is_outdated({"ontime": True}) is True  # connected, but too old to say
    assert link_is_outdated({"kind": "hyperdeck-tools"}) is False  # not a Link
    assert link_is_outdated({"protocol": LATEST_LINK_PROTOCOL - 1}) is True
    assert link_is_outdated({"protocol": LATEST_LINK_PROTOCOL}) is False
    assert link_is_outdated({"protocol": LATEST_LINK_PROTOCOL + 1}) is False  # Link ahead of server


def test_only_a_link_that_reached_the_restart_protocol_can_be_restarted():
    from app.domains.sync.schemas import RESTART_MIN_PROTOCOL, link_can_restart

    assert link_can_restart(None) is False and link_can_restart({"ontime": True}) is False
    assert link_can_restart({"protocol": RESTART_MIN_PROTOCOL - 1}) is False
    assert link_can_restart({"protocol": RESTART_MIN_PROTOCOL}) is True
    # restart stays possible after later bumps, even when such a Link reads as "outdated"
    assert link_can_restart({"protocol": LATEST_LINK_PROTOCOL + 5}) is True


async def _presence_after_hello(capabilities: dict, want: str) -> dict:
    """Connect an observer and a Link, send the Link's hello, and return the matching presence."""
    from app.domains.sync.ws import manager as utility_manager
    from app.domains.sync.ws import sync_utility_ws
    from tests.live_socket import LiveSocket
    from tests.test_sync import _eventually, _seed_token

    raw, headers = await _seed_token()
    jwt = headers["Authorization"].split(" ", 1)[1]
    observer = LiveSocket(token=jwt)
    observer.start(sync_utility_ws)
    await _eventually(lambda: observer in utility_manager.observers)
    link = LiveSocket(token=raw)
    link.start(sync_utility_ws)
    await link.send("sync.hello", {"capabilities": capabilities})
    found: dict | None = None
    for _ in range(5):
        event = await observer.wait_for("sync.presence")
        if want in event["payload"]:
            found = event
            break
    await link.finish()
    await observer.finish()
    if found is None:
        raise AssertionError(f"no presence event with {want} after hello")
    return found["payload"]


async def test_the_presence_event_after_hello_carries_can_restart() -> None:
    payload = await _presence_after_hello({"protocol": LATEST_LINK_PROTOCOL}, want="can_restart")
    assert payload["can_restart"] is True


async def test_the_presence_event_carries_capabilities_for_fade_gating() -> None:
    payload = await _presence_after_hello(
        {"protocol": LATEST_LINK_PROTOCOL, "console": {"model": "GLD"}}, want="capabilities"
    )
    assert payload["capabilities"]["protocol"] == LATEST_LINK_PROTOCOL
