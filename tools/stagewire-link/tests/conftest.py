"""Keep the live-names cache out of the working directory in every test."""

import pytest


@pytest.fixture(autouse=True)
def _isolated_link_state(tmp_path, monkeypatch):
    monkeypatch.setenv("STAGEWIRE_LINK_STATE", str(tmp_path / "link-state.json"))
