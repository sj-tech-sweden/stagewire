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
