"""Live lighting in the 3D view: the channel layout per fixture mode (from GDTF or an editor) and
the monitor's universe cap per Link protocol."""

import io
import zipfile
from xml.etree import ElementTree

from httpx import ASGITransport, AsyncClient

from app.domains.audio import router as audio_router
from app.domains.lighting import importers
from app.main import app

BASE = "/api/v1"

# A moving head: 16-bit pan and tilt, a dimmer, RGB, a zoom from 8 to 40 degrees, a virtual
# channel with no offset, and a second DMX break that is not part of the first footprint.
SPOT_GDTF = """<GDTF DataVersion="1.1">
  <FixtureType Name="Spot 1">
    <Geometries>
      <Geometry Name="Base"><Axis Name="Yoke"><Axis Name="Head">
        <Beam Name="Beam" BeamAngle="18"/>
      </Axis></Axis></Geometry>
    </Geometries>
    <DMXModes>
      <DMXMode Name="Standard">
        <DMXChannels>
          <DMXChannel DMXBreak="1" Offset="1,2"><LogicalChannel Attribute="Pan">
            <ChannelFunction Attribute="Pan" PhysicalFrom="-270" PhysicalTo="270"/>
          </LogicalChannel></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="3,4"><LogicalChannel Attribute="Tilt">
            <ChannelFunction Attribute="Tilt" PhysicalFrom="-135" PhysicalTo="135"/>
          </LogicalChannel></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="5"><LogicalChannel Attribute="ColorAdd_R"/></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="6"><LogicalChannel Attribute="ColorAdd_G"/></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="7"><LogicalChannel Attribute="ColorAdd_B"/></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="8"><LogicalChannel Attribute="Zoom">
            <ChannelFunction Attribute="Zoom" PhysicalFrom="40" PhysicalTo="8"/>
          </LogicalChannel></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="9"><LogicalChannel Attribute="Gobo1"/></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="10,11"><LogicalChannel Attribute="Dimmer">
            <ChannelFunction Attribute="Dimmer" PhysicalFrom="0" PhysicalTo="1"/>
          </LogicalChannel></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="None"><LogicalChannel Attribute="Dimmer"/></DMXChannel>
          <DMXChannel DMXBreak="2" Offset="1"><LogicalChannel Attribute="Dimmer"/></DMXChannel>
        </DMXChannels>
      </DMXMode>
      <DMXMode Name="Gobo only">
        <DMXChannels>
          <DMXChannel Offset="1"><LogicalChannel Attribute="Gobo1"/></DMXChannel>
        </DMXChannels>
      </DMXMode>
    </DMXModes>
  </FixtureType>
</GDTF>"""

SCENE_XML = """<GeneralSceneDescription verMajor="1" verMinor="5">
  <Scene><Layers><Layer name="Lights" uuid="L1"><ChildList>
    <Fixture name="Spot A" uuid="F1">
      <GDTFSpec>Maker@Spot</GDTFSpec>
      <GDTFMode>Standard</GDTFMode>
      <Addresses><Address break="0">1.1</Address></Addresses>
    </Fixture>
  </ChildList></Layer></Layers></Scene>
</GeneralSceneDescription>"""


def _mvr() -> bytes:
    gdtf = io.BytesIO()
    with zipfile.ZipFile(gdtf, "w") as archive:
        archive.writestr("description.xml", SPOT_GDTF)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("GeneralSceneDescription.xml", SCENE_XML)
        archive.writestr("Maker@Spot.gdtf", gdtf.getvalue())
    return out.getvalue()


def test_gdtf_modes_read_the_layout_and_the_real_footprint() -> None:
    modes, visuals = importers.gdtf_modes(ElementTree.fromstring(SPOT_GDTF))
    # 16-bit channels take two slots: 11, not the 9 DMXChannel elements of break 1
    assert modes == {"Standard": 11, "Gobo only": 1}
    spot = visuals["Standard"]
    by_attribute = {c["attribute"]: c["offset"] for c in spot["channels"]}
    assert by_attribute == {
        "pan": 1,
        "pan_fine": 2,
        "tilt": 3,
        "tilt_fine": 4,
        "red": 5,
        "green": 6,
        "blue": 7,
        "zoom": 8,
        "dimmer": 10,
        "dimmer_fine": 11,
    }
    assert [c["offset"] for c in spot["channels"]] == sorted(by_attribute.values())
    assert (spot["pan_deg"], spot["tilt_deg"]) == (540, 270)
    # zoom from its physical range (wide at 0, narrow at full); the beam geometry is not needed
    assert (spot["beam_deg"], spot["beam_full_deg"]) == (40, 8)
    assert visuals["Gobo only"] == {}


async def _job(client, headers, title):
    return (await client.post(f"{BASE}/jobs", json={"title": title}, headers=headers)).json()["id"]


async def test_mvr_import_fills_the_layout_but_never_replaces_an_editors(auth_headers, monkeypatch):
    async def no_integration(db):
        return None

    monkeypatch.setattr(audio_router, "stockwire_product_fetcher", no_integration)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        job_id = await _job(api, auth_headers, "Visual")
        files = {"file": ("show.mvr", _mvr(), "application/octet-stream")}
        assert (await api.post(f"{BASE}/jobs/{job_id}/fixtures/import", files=files)).json()[
            "created"
        ] == 1
        types = (await api.get(f"{BASE}/jobs/{job_id}/fixture-types")).json()
        spot = next(t for t in types if t["name"] == "Spot 1")
        modes = {m["name"]: m for m in spot["modes"]}
        standard = modes["Standard"]
        assert standard["footprint"] == 11
        assert {"offset": 10, "attribute": "dimmer"} in standard["visual"]["channels"]
        assert modes["Gobo only"]["visual"]["channels"] == []

        url = f"{BASE}/jobs/{job_id}/fixture-types/{spot['id']}/modes/{standard['id']}"
        mine = {"channels": [{"offset": 1, "attribute": "dimmer"}], "beam_deg": 30}
        saved = await api.patch(url, json={"visual": mine})
        assert saved.status_code == 200, saved.text
        assert saved.json()["visual"]["channels"] == mine["channels"]

        files = {"file": ("show.mvr", _mvr(), "application/octet-stream")}
        await api.post(f"{BASE}/jobs/{job_id}/fixtures/import", files=files)
        types = (await api.get(f"{BASE}/jobs/{job_id}/fixture-types")).json()
        again = next(m for t in types for m in t["modes"] if m["id"] == standard["id"])
        assert again["visual"]["channels"] == mine["channels"]


async def test_layout_edits_are_checked(auth_headers):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        job_id = await _job(api, auth_headers, "Visual edit")
        ftype = (await api.post(f"{BASE}/jobs/{job_id}/fixture-types", json={"name": "Par"})).json()
        mode = (
            await api.post(
                f"{BASE}/jobs/{job_id}/fixture-types/{ftype['id']}/modes",
                json={"name": "4ch", "footprint": 4},
            )
        ).json()
        assert mode["visual"]["channels"] == []
        url = f"{BASE}/jobs/{job_id}/fixture-types/{ftype['id']}/modes/{mode['id']}"
        twice = [{"offset": 1, "attribute": "red"}, {"offset": 2, "attribute": "red"}]
        assert (await api.patch(url, json={"visual": {"channels": twice}})).status_code == 422
        past = [{"offset": 5, "attribute": "dimmer"}]
        assert (await api.patch(url, json={"visual": {"channels": past}})).status_code == 422
        unknown = [{"offset": 1, "attribute": "gobo"}]
        assert (await api.patch(url, json={"visual": {"channels": unknown}})).status_code == 422
        rgbw = [
            {"offset": i + 1, "attribute": a}
            for i, a in enumerate(["red", "green", "blue", "white"])
        ]
        ok = await api.patch(url, json={"visual": {"channels": rgbw, "beam_deg": 40}})
        assert ok.status_code == 200
        assert ok.json()["visual"]["beam_deg"] == 40
        cleared = await api.patch(url, json={"visual": None})
        assert cleared.json()["visual"]["channels"] == []
        # a smaller footprint must not leave a layout channel past it
        assert (await api.patch(url, json={"visual": {"channels": rgbw}})).status_code == 200
        assert (await api.patch(url, json={"footprint": 3})).status_code == 422
