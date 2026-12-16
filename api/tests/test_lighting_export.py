"""Console patch export: MVR for grandMA3 and a QLC+ 5 workspace (.qxw).

The QLC+ rule under test: a fixture becomes the real QLC+ fixture only on an exact maker, model
and mode match with the same channel count; anything else is a Generic dimmer and is reported.
"""

import io
import zipfile
from xml.etree import ElementTree

from httpx import ASGITransport, AsyncClient

from app.domains.lighting import console_export
from app.domains.lighting.console_export import ExportRow
from app.main import app

BASE = "/api/v1"


def _row(**kw) -> ExportRow:
    base = {
        "id": "f1",
        "label": "Par",
        "maker": "Stairville",
        "type_name": "LED Par56 MKII RGBA",
        "mode": "Full",
        "footprint": 8,
        "universe": 1,
        "address": 1,
        "location": "",
        "purpose": "",
    }
    base.update(kw)
    return ExportRow(**base)


def test_qlcplus_match_is_exact_only() -> None:
    """Exact (case and spacing aside) matches; a wrong channel count, unknown mode, near-miss
    model, no maker with an ambiguous name, or no footprint does not."""
    assert console_export.qlcplus_match(_row()) == ("Stairville", "LED Par56 MKII RGBA", "Full")
    assert console_export.qlcplus_match(_row(maker="stairville", type_name="led  par56 mkii rgba"))
    assert console_export.qlcplus_match(_row(footprint=7)) is None
    assert console_export.qlcplus_match(_row(mode="Mode 9")) is None
    assert console_export.qlcplus_match(_row(type_name="LED Par56 MKII")) is None
    assert console_export.qlcplus_match(_row(footprint=None)) is None
    # No maker on the type: "Maker Model" in the type name must name one entry
    assert console_export.qlcplus_match(
        _row(maker="", type_name="Stairville LED Par56 MKII RGBA")
    ) == ("Stairville", "LED Par56 MKII RGBA", "Full")


def test_qlcplus_workspace_numbers_from_zero_and_reports_generics() -> None:
    rows = [
        _row(id="a", label="Par 1", universe=2, address=17),
        _row(id="b", label="Mystery", maker="Acme", type_name="Blinder", mode="2ch", footprint=2),
        _row(id="c", label="Unpatched", universe=None, address=None),
        _row(id="d", label="Edge", universe=1, address=510, footprint=8),
    ]
    result = console_export.build_qlcplus(rows, "Gig / Main")
    assert result.filename == "Gig__Main.qxw"
    text = result.content.decode()
    assert "<!DOCTYPE Workspace>" in text
    root = ElementTree.fromstring(result.content)
    ns = "{http://www.qlcplus.org/Workspace}"
    fixtures = root.find(f"{ns}Engine").findall(f"{ns}Fixture")
    assert len(fixtures) == 3  # the unpatched one is left out
    first = {c.tag.removeprefix(ns): c.text for c in fixtures[0]}
    assert first == {
        "Manufacturer": "Stairville",
        "Model": "LED Par56 MKII RGBA",
        "Mode": "Full",
        "ID": "0",
        "Name": "Par 1",
        "Universe": "1",
        "Address": "16",
        "Channels": "8",
    }
    second = {c.tag.removeprefix(ns): c.text for c in fixtures[1]}
    assert (second["Manufacturer"], second["Model"], second["Mode"]) == ("Generic",) * 3
    assert second["Channels"] == "2"
    assert result.matched == 2 and result.total == 4
    assert {(n["id"], n["issue"]) for n in result.notes} == {
        ("b", "generic"),
        ("c", "unpatched"),
        ("d", "past_512"),
    }


def test_mvr_holds_ids_addresses_modes_and_positions() -> None:
    rows = [
        _row(id="a", label="Par 1", location="Truss 1", purpose="Front wash"),
        _row(id="b", label="Par 2", location="Truss 1", universe=3, address=200),
        _row(id="c", label="Loose", universe=None, address=None, mode=""),
    ]
    result = console_export.build_mvr(rows, "Gig", first_id=101)
    assert result.filename == "Gig.mvr"
    with zipfile.ZipFile(io.BytesIO(result.content)) as archive:
        assert archive.namelist() == ["GeneralSceneDescription.xml"]
        root = ElementTree.fromstring(archive.read("GeneralSceneDescription.xml"))
    assert root.get("verMajor") == "1" and root.get("provider") == "Stagewire"
    positions = root.findall(".//AUXData/Position")
    assert [p.get("name") for p in positions] == ["Truss 1"]
    fixtures = root.findall(".//Layer/ChildList/Fixture")
    assert [f.findtext("FixtureID") for f in fixtures] == ["101", "102", "103"]
    assert fixtures[0].findtext("GDTFSpec") == "Stairville@LED Par56 MKII RGBA.gdtf"
    assert fixtures[0].findtext("GDTFMode") == "Full"
    assert fixtures[0].findtext("Function") == "Front wash"
    assert fixtures[0].findtext("Position") == positions[0].get("uuid")
    assert fixtures[1].findtext("Addresses/Address") == "3.200"
    assert fixtures[2].find("Addresses") is None
    assert {(n["id"], n["issue"]) for n in result.notes} == {
        ("c", "unpatched"),
        ("c", "no_mode"),
    }
    # The same fixture keeps its uuid between exports, so a re-import updates it
    again = console_export.build_mvr(rows, "Gig", first_id=101)
    assert again.content == result.content

    # Stagewire's own MVR import reads it back
    from app.domains.lighting.importers import parse_mvr

    imported, _ = parse_mvr(result.content)
    assert imported[1]["universe"] == 3 and imported[1]["dmx_address"] == 200


async def test_export_endpoints(auth_headers) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        job_id = (
            await client.post(f"{BASE}/jobs", json={"title": "Export"}, headers=auth_headers)
        ).json()["id"]
        fixture_type = (
            await client.post(
                f"{BASE}/jobs/{job_id}/fixture-types",
                json={"name": "LED Par56 MKII RGBA", "manufacturer": "Stairville"},
                headers=auth_headers,
            )
        ).json()
        for address in (1, 9):
            created = await client.post(
                f"{BASE}/jobs/{job_id}/fixtures",
                json={
                    "fixture_type_id": fixture_type["id"],
                    "fixture_type": "LED Par56 MKII RGBA",
                    "channel_mode": "Full",
                    "footprint": 8,
                    "universe": 1,
                    "dmx_address": address,
                },
                headers=auth_headers,
            )
            assert created.status_code == 201

        summary = await client.get(
            f"{BASE}/jobs/{job_id}/lighting/export/qlcplus/summary", headers=auth_headers
        )
        assert summary.status_code == 200
        assert summary.json() | {"notes": None} == {
            "format": "qlcplus",
            "filename": "Export.qxw",
            "total": 2,
            "matched": 2,
            "notes": None,
        }
        assert summary.json()["notes"] == []

        file = await client.get(
            f"{BASE}/jobs/{job_id}/lighting/export/mvr?first_id=11", headers=auth_headers
        )
        assert file.status_code == 200
        assert 'filename="Export.mvr"' in file.headers["content-disposition"]
        with zipfile.ZipFile(io.BytesIO(file.content)) as archive:
            root = ElementTree.fromstring(archive.read("GeneralSceneDescription.xml"))
        assert [f.findtext("FixtureID") for f in root.iter("Fixture")] == ["11", "12"]

        unknown = await client.get(
            f"{BASE}/jobs/{job_id}/lighting/export/ma2", headers=auth_headers
        )
        assert unknown.status_code == 404
