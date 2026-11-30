"""Per-channel-list base scenes imported from the UI and used by exporters."""

import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

from httpx import ASGITransport, AsyncClient

from app.domains.audio.exports.mixing_station_scene import (
    map_gld_colour,
    patch_mixing_station_scene,
)
from app.main import app

BASE = "/api/v1"
FIXTURE = Path(__file__).parent / "fixtures" / "mixing_station_base.msz"


def _scene_from_msz(content: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        for name in archive.namelist():
            if name.endswith(".json"):
                try:
                    data = json.loads(archive.read(name))
                except ValueError:
                    continue  # preset_meta_info.json is empty in real exports
                if (data.get("meta") or {}).get("type") == "scene":
                    return data
    raise AssertionError("no scene in the exported .msz")


def test_map_gld_colour_uses_confirmed_ids() -> None:
    assert map_gld_colour("#e53935") == 1  # red
    assert map_gld_colour("#f9a825") == 3  # yellow
    assert map_gld_colour("#039be5") == 4  # blue
    assert map_gld_colour("#ffffff") == 7  # white
    assert map_gld_colour("#42a45c") is None  # unmapped green is left alone
    assert map_gld_colour(None) is None


def test_patch_scene_writes_inputs_only_and_is_deterministic() -> None:
    channels = [
        SimpleNamespace(channel_number=1, source_label="Kick", color_code="#e53935"),
        SimpleNamespace(channel_number=2, source_label="Snare", color_code="#039be5"),
    ]
    patched = patch_mixing_station_scene(FIXTURE.read_bytes(), channels)
    assert patched == patch_mixing_station_scene(FIXTURE.read_bytes(), channels)

    scene = _scene_from_msz(patched)
    inputs = [c for c in scene["ch"] if c["ref"]["type"] == 0]
    assert inputs[0]["data"]["name"]["generic"]["name"] == "Kick"
    assert inputs[0]["data"]["name"]["generic"]["color"] == 1
    assert inputs[1]["data"]["name"]["generic"]["name"] == "Snare"
    assert inputs[1]["data"]["name"]["generic"]["color"] == 4
    assert inputs[2]["data"]["name"]["generic"]["name"] == ""
    assert scene["scope"] == 0 and scene["conScope"] == -2
    assert scene["consoleMeta"]["model"] == "GLD"


async def test_base_file_upload_is_per_list_and_drives_export(auth_headers: dict) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers=auth_headers
    ) as client:
        job = await client.post(f"{BASE}/jobs", json={"title": "Base", "venue_name": "V"})
        job_id = job.json()["id"]
        lists = []
        for name in ("FOH", "Monitors"):
            created = await client.post(
                f"{BASE}/jobs/{job_id}/channel-lists", json={"name": name, "position": 0}
            )
            lists.append(created.json()["id"])
        list_id, other_list_id = lists

        await client.post(
            f"{BASE}/jobs/{job_id}/channel-lists/{list_id}/channels",
            json={"channel_number": 1, "source_label": "Lead vocal", "color_code": "#e53935"},
        )

        root = f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/base-files"
        bad = await client.post(f"{root}/unknown", files={"file": ("x.bin", b"123")})
        assert bad.status_code == 400

        uploaded = await client.post(
            f"{root}/mixing_station",
            files={"file": ("base.msz", FIXTURE.read_bytes(), "application/zip")},
        )
        assert uploaded.status_code == 200, uploaded.text
        assert uploaded.json()["filename"] == "base.msz"

        listed = await client.get(root)
        assert [item["kind"] for item in listed.json()] == ["mixing_station"]
        other = await client.get(f"{BASE}/jobs/{job_id}/graph/lists/{other_list_id}/base-files")
        assert other.json() == []

        exported = await client.get(
            f"{BASE}/jobs/{job_id}/channel-lists/{list_id}/export",
            params={"plugin": "mixing_station_scene"},
        )
        assert exported.status_code == 200
        assert exported.headers["content-type"].startswith("application/zip")
        assert _scene_from_msz(exported.content)["ch"][0]["data"]["name"]["generic"]["name"] == (
            "Lead vocal"
        )

        removed = await client.delete(f"{root}/mixing_station")
        assert removed.status_code == 200
        assert (await client.get(root)).json() == []


async def test_mixing_station_export_without_base_returns_patch_sheet(auth_headers: dict) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers=auth_headers
    ) as client:
        job = await client.post(f"{BASE}/jobs", json={"title": "No base"})
        job_id = job.json()["id"]
        cl = await client.post(
            f"{BASE}/jobs/{job_id}/channel-lists", json={"name": "FOH", "position": 0}
        )
        list_id = cl.json()["id"]
        resp = await client.get(
            f"{BASE}/jobs/{job_id}/channel-lists/{list_id}/export",
            params={"plugin": "mixing_station_scene"},
        )
        assert resp.status_code == 200
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            assert "inputs.csv" in zf.namelist()
            assert b"README.txt" in [name.encode() for name in zf.namelist()]
