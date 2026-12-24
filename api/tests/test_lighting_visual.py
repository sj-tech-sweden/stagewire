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


# A QLC+ moving head: dimmer, shutter with open/strobe/closed, a colour wheel, a gobo wheel with a
# shake slot of the same image, 16-bit pan, and a two-head pixel mode with one RGB cell per head.
QXF = b"""<?xml version="1.0" encoding="UTF-8"?>
<FixtureDefinition xmlns="http://www.qlcplus.org/FixtureDefinition">
 <Manufacturer>Maker</Manufacturer>
 <Model>Spot 9</Model>
 <Type>Moving Head</Type>
 <Channel Name="Dimmer" Preset="IntensityMasterDimmer"/>
 <Channel Name="Shutter"><Group Byte="0">Shutter</Group>
  <Capability Min="0" Max="9" Preset="ShutterClose">Closed</Capability>
  <Capability Min="10" Max="19" Preset="ShutterOpen">Open</Capability>
  <Capability Min="20" Max="255" Preset="StrobeSlowToFast">Strobe</Capability>
 </Channel>
 <Channel Name="Colour"><Group Byte="0">Colour</Group>
  <Capability Min="0" Max="9" Preset="ColorMacro" Res1="#ffffff">White</Capability>
  <Capability Min="10" Max="19" Preset="ColorMacro" Res1="#FF0000">Red</Capability>
  <Capability Min="20" Max="29" Preset="ColorDoubleMacro" Res1="#ff0000"
   Res2="#0000ff">Red/Blue</Capability>
 </Channel>
 <Channel Name="Gobo"><Group Byte="0">Gobo</Group>
  <Capability Min="0" Max="9" Preset="GoboMacro" Res1="Others/open.png">Open</Capability>
  <Capability Min="10" Max="19" Preset="GoboMacro" Res1="Others/gobo00001.svg">Dots</Capability>
  <Capability Min="20" Max="29" Preset="GoboShakeMacro"
   Res1="Others/gobo00001.svg">Dots shake</Capability>
  <Capability Min="30" Max="39" Preset="GoboMacro" Res1="Others/gobo00002.svg">Star</Capability>
 </Channel>
 <Channel Name="Pan" Preset="PositionPan"/>
 <Channel Name="Pan fine" Preset="PositionPanFine"/>
 <Channel Name="Red 1" Preset="IntensityRed"/>
 <Channel Name="Green 1" Preset="IntensityGreen"/>
 <Channel Name="Blue 1" Preset="IntensityBlue"/>
 <Channel Name="Red 2" Preset="IntensityRed"/>
 <Channel Name="Green 2" Preset="IntensityGreen"/>
 <Channel Name="Blue 2" Preset="IntensityBlue"/>
 <Mode Name="Standard">
  <Physical><Dimensions Weight="10" Width="300" Height="500" Depth="200"/>
   <Lens Name="Other" DegreesMin="14" DegreesMax="14"/>
   <Focus Type="Head" PanMax="540" TiltMax="270"/></Physical>
  <Channel Number="0">Dimmer</Channel><Channel Number="1">Shutter</Channel>
  <Channel Number="2">Colour</Channel><Channel Number="3">Gobo</Channel>
  <Channel Number="4">Pan</Channel><Channel Number="5">Pan fine</Channel>
 </Mode>
 <Mode Name="Pixels">
  <Channel Number="0">Dimmer</Channel>
  <Channel Number="1">Red 1</Channel><Channel Number="2">Green 1</Channel>
  <Channel Number="3">Blue 1</Channel>
  <Channel Number="4">Red 2</Channel><Channel Number="5">Green 2</Channel>
  <Channel Number="6">Blue 2</Channel>
  <Head><Channel>1</Channel><Channel>2</Channel><Channel>3</Channel></Head>
  <Head><Channel>4</Channel><Channel>5</Channel><Channel>6</Channel></Head>
 </Mode>
</FixtureDefinition>"""


def test_qlcplus_definitions_give_ranges_cells_and_shape() -> None:
    from app.domains.lighting import qlcplus
    from app.domains.lighting.schemas import FixtureVisual

    parsed = qlcplus.parse_qxf(QXF)
    assert parsed["manufacturer"] == "Maker" and parsed["type"] == "Moving Head"
    std = parsed["modes"]["Standard"]
    assert std["footprint"] == 6
    assert std["shape"] == "moving_head"
    assert std["size_mm"] == [300, 500, 200]
    assert std["beam_deg"] == 14 and "beam_full_deg" not in std
    assert std["pan_deg"] == 540 and "tilt_deg" not in std  # no tilt channel in this mode
    assert [c["attribute"] for c in std["channels"]] == [
        "dimmer",
        "shutter",
        "color_wheel",
        "gobo_wheel",
        "pan",
        "pan_fine",
    ]
    shutter = std["ranges"]["shutter"]
    assert [r["kind"] for r in shutter] == ["closed", "open", "strobe"]
    assert shutter[2]["hz_from"] < shutter[2]["hz_to"]
    wheel = std["ranges"]["color_wheel"]
    assert wheel[1]["colour"] == "#ff0000" and wheel[2]["colour2"] == "#0000ff"
    gobos = std["ranges"]["gobo_wheel"]
    assert [g["gobo"] for g in gobos] == [0, 1, 1, 2]  # the shake slot is the same gobo

    pixels = parsed["modes"]["Pixels"]
    assert pixels["channels"] == [{"offset": 1, "attribute": "dimmer"}]
    assert [[c["offset"] for c in cell] for cell in pixels["cells"]] == [[2, 3, 4], [5, 6, 7]]
    for visual in parsed["modes"].values():
        FixtureVisual.model_validate(qlcplus.mode_visual(visual))

    assert qlcplus.parse_qxf(b"<nope/>") is None
    assert qlcplus.parse_qxf(b"not xml") is None


def test_the_bundled_qlcplus_library_is_searchable() -> None:
    from app.domains.lighting import qlcplus

    assert len(qlcplus.library()) > 1000
    hits = qlcplus.search("generic rgb", limit=5)
    assert hits and all("rgb" in (h["manufacturer"] + h["model"]).lower() for h in hits)
    first = hits[0]
    assert qlcplus.find(first["manufacturer"].upper(), first["model"]) is not None
    assert qlcplus.find("No such maker", "Nothing") is None


async def test_fill_a_type_from_the_qlcplus_library(auth_headers, monkeypatch):
    from app.domains.lighting import qlcplus

    entry = qlcplus.parse_qxf(QXF)
    monkeypatch.setattr(qlcplus, "find", lambda maker, model: entry if model == "Spot 9" else None)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        assert (await api.get(f"{BASE}/lighting/qlcplus-library?q=a")).json() == []
        assert (await api.get(f"{BASE}/lighting/qlcplus-library?q=generic")).json()
        job_id = await _job(api, auth_headers, "QLC fill")
        types_url = f"{BASE}/jobs/{job_id}/fixture-types"
        ftype = (await api.post(types_url, json={"name": "Spot"})).json()
        # the type's own "standard" mode is one channel short: what lies past it is dropped
        await api.post(
            f"{BASE}/jobs/{job_id}/fixture-types/{ftype['id']}/modes",
            json={"name": "standard", "footprint": 5},
        )
        url = f"{BASE}/jobs/{job_id}/fixture-types/{ftype['id']}/from-qlcplus"
        missing = await api.post(url, json={"manufacturer": "Maker", "model": "Nope"})
        assert missing.status_code == 404
        filled = await api.post(url, json={"manufacturer": "Maker", "model": "Spot 9"})
        assert filled.status_code == 200, filled.text
        body = filled.json()
        assert body["manufacturer"] == "Maker"
        modes = {m["name"]: m for m in body["modes"]}
        assert set(modes) == {"standard", "Pixels"}
        std = modes["standard"]
        assert std["footprint"] == 5
        assert "pan_fine" not in [c["attribute"] for c in std["visual"]["channels"]]
        assert std["visual"]["ranges"]["shutter"][1]["kind"] == "open"
        assert modes["Pixels"]["footprint"] == 7
        assert len(modes["Pixels"]["visual"]["cells"]) == 2
