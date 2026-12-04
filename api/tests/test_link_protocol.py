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


def test_the_presence_event_after_hello_carries_can_restart():
    """The Sync utilities page enables Restart from this event, with no reload."""
    from starlette.testclient import TestClient

    from app.main import app
    from tests.test_sync import BASE, _seed_token

    raw, headers = _seed_token()
    jwt = headers["Authorization"].split(" ", 1)[1]
    with TestClient(app) as client:
        with client.websocket_connect(f"{BASE}/ws/sync-utilities?token={jwt}") as observer:
            with client.websocket_connect(f"{BASE}/ws/sync-utilities?token={raw}") as link:
                link.send_json(
                    {
                        "type": "sync.hello",
                        "payload": {"capabilities": {"protocol": LATEST_LINK_PROTOCOL}},
                    }
                )
                for _ in range(5):
                    event = observer.receive_json()
                    if event["type"] == "sync.presence" and "can_restart" in event["payload"]:
                        assert event["payload"]["can_restart"] is True
                        return
                raise AssertionError("no presence event with can_restart after hello")


def test_the_presence_event_carries_capabilities_for_fade_gating():
    """The presets UI reads the Link's protocol from this event to enable fading without a reload."""
    from starlette.testclient import TestClient

    from app.main import app
    from tests.test_sync import BASE, _seed_token

    raw, headers = _seed_token()
    jwt = headers["Authorization"].split(" ", 1)[1]
    with TestClient(app) as client:
        with client.websocket_connect(f"{BASE}/ws/sync-utilities?token={jwt}") as observer:
            with client.websocket_connect(f"{BASE}/ws/sync-utilities?token={raw}") as link:
                link.send_json(
                    {
                        "type": "sync.hello",
                        "payload": {
                            "capabilities": {
                                "protocol": LATEST_LINK_PROTOCOL,
                                "console": {"model": "GLD"},
                            }
                        },
                    }
                )
                for _ in range(5):
                    event = observer.receive_json()
                    if event["type"] == "sync.presence" and "capabilities" in event["payload"]:
                        assert event["payload"]["capabilities"]["protocol"] == LATEST_LINK_PROTOCOL
                        return
                raise AssertionError("no presence event with capabilities after hello")
