"""Live lighting in the 3D view: the channel layout per fixture mode (from GDTF or an editor) and
the monitor's universe cap per Link protocol."""

import base64
import io
import json
import zipfile
from uuid import UUID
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
    <Models>
      <Model Name="Base" File="base" Length="0.3" Width="0.25" Height="0.12"/>
      <Model Name="Yoke" File="yoke" Length="0.3" Width="0.2" Height="0.3"/>
      <Model Name="Head" File="head" Length="0.2" Width="0.2" Height="0.25"/>
      <Model Name="Pigtail" File="pigtail" Length="0.05" Width="0.05" Height="0.1"/>
    </Models>
    <Geometries>
      <Geometry Name="Base" Model="Base"><Axis Name="Yoke" Model="Yoke"
        Position="{1,0,0,0}{0,1,0,0}{0,0,1,-0.12}{0,0,0,1}"><Axis Name="Head" Model="Head"
        Position="{1,0,0,0}{0,1,0,0}{0,0,1,-0.2}">
        <Beam Name="Beam" BeamAngle="18"/>
      </Axis></Axis><Geometry Name="Cable" Model="Pigtail"/></Geometry>
    </Geometries>
    <DMXModes>
      <DMXMode Name="Standard">
        <DMXChannels>
          <DMXChannel DMXBreak="1" Offset="1,2" Geometry="Yoke"><LogicalChannel Attribute="Pan">
            <ChannelFunction Attribute="Pan" PhysicalFrom="-270" PhysicalTo="270"/>
          </LogicalChannel></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="3,4" Geometry="Head"><LogicalChannel Attribute="Tilt">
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
        # the meshes (the server doesn't read them; the web view does); pigtail is a 3ds only
        for part in ("base", "yoke", "head"):
            archive.writestr(f"models/gltf/{part}.glb", f"glTF-{part}")
        archive.writestr("models/3ds/pigtail.3ds", "3ds")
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


def test_a_gdtf_s_3d_model_keeps_its_parts_and_which_axis_pans_and_tilts() -> None:
    model = importers.parse_gdtf(zipfile.ZipFile(io.BytesIO(_mvr())).read("Maker@Spot.gdtf"))[
        "model"
    ]
    assert set(model["files"]) == {"base", "yoke", "head"}
    assert model["files"]["head"] == b"glTF-head"
    by_name = {p["name"]: p for p in model["parts"]}
    assert [p["name"] for p in model["parts"]] == ["Base", "Yoke", "Head", "Beam", "Cable"]
    assert (by_name["Yoke"]["axis"], by_name["Head"]["axis"], by_name["Base"]["axis"]) == (
        "pan",
        "tilt",
        None,
    )
    assert by_name["Head"]["parent"] == 1 and by_name["Yoke"]["parent"] == 0
    # the translation is the 4th column; a matrix with no last row gets one
    assert by_name["Yoke"]["matrix"][11] == -0.12
    assert by_name["Head"]["matrix"][12:] == [0, 0, 0, 1]
    assert by_name["Head"]["size"] == [0.2, 0.2, 0.25]
    # a part whose mesh is only a .3ds keeps its place but has no file
    assert by_name["Cable"]["file"] is None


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
        # the GDTF's 3D model came with it, for the fixture's body in the 3D view
        assert spot["has_model"] is True
        body = (await api.get(f"{BASE}/jobs/{job_id}/fixture-types/{spot['id']}/model")).json()
        assert sorted(body["files"]) == ["base", "head", "yoke"]
        assert base64.b64decode(body["files"]["yoke"]) == b"glTF-yoke"
        assert [p["axis"] for p in body["parts"][:3]] == [None, "pan", "tilt"]
        plain = (await api.post(f"{BASE}/jobs/{job_id}/fixture-types", json={"name": "P"})).json()
        assert plain["has_model"] is False
        missing = await api.get(f"{BASE}/jobs/{job_id}/fixture-types/{plain['id']}/model")
        assert missing.status_code == 404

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

        # a head's direction and centre, and colour temperature, set by hand
        head = [
            {"offset": 1, "attribute": "pan"},
            {"offset": 2, "attribute": "tilt"},
            {"offset": 3, "attribute": "color_temp"},
            {"offset": 4, "attribute": "shutter"},
        ]
        hand = {
            "channels": head,
            "pan_invert": True,
            "pan_offset_deg": 90,
            "tilt_offset_deg": -15,
            "white_k": 5600,
            "ctc_from_k": 6500,
            "ctc_to_k": 3200,
            "ranges": {"shutter": [{"from": 0, "to": 9, "kind": "closed"}]},
        }
        saved = await api.patch(url, json={"visual": hand})
        assert saved.status_code == 200, saved.text
        visual = saved.json()["visual"]
        assert (visual["pan_invert"], visual["tilt_invert"]) == (True, False)
        assert (visual["pan_offset_deg"], visual["ctc_to_k"]) == (90, 3200)
        assert visual["ranges"]["shutter"] == [
            {"from": 0, "to": 9, "kind": "closed", "hz_from": None, "hz_to": None}
        ]
        for bad in ({"pan_offset_deg": 400}, {"white_k": 500}, {"ctc_to_k": 25000}):
            res = await api.patch(url, json={"visual": {**hand, **bad}})
            assert res.status_code == 422, bad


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


# A GDTF with a shutter (closed, open, strobe in Hz), colour and gobo wheels, and a two-cell pixel
# mode with a master dimmer, the way GDTF Share serves fixtures.
WHEEL_GDTF = """<GDTF DataVersion="1.2">
  <FixtureType Name="Bar 2" LongName="Bar Two" Manufacturer="Maker">
    <Wheels>
      <Wheel Name="Colours"><Slot Name="Open" Color="0.3127,0.3290,100"/>
        <Slot Name="Red" Color="0.64,0.33,21.3"/></Wheel>
      <Wheel Name="Gobos"><Slot Name="Open"/><Slot Name="Dots" MediaFileName="dots"/>
        <Slot Name="Star" MediaFileName="star"/></Wheel>
    </Wheels>
    <DMXModes>
      <DMXMode Name="Spot">
        <DMXChannels>
          <DMXChannel DMXBreak="1" Offset="1"><LogicalChannel Attribute="Dimmer"/></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="2"><LogicalChannel Attribute="Shutter1">
            <ChannelFunction Attribute="Shutter1" DMXFrom="0/1">
              <ChannelSet Name="Closed" DMXFrom="0/1"/><ChannelSet Name="Open" DMXFrom="10/1"/>
            </ChannelFunction>
            <ChannelFunction Attribute="Shutter1Strobe" DMXFrom="20/1" PhysicalFrom="1"
              PhysicalTo="25"/>
          </LogicalChannel></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="3"><LogicalChannel Attribute="Color1">
            <ChannelFunction Attribute="Color1" Wheel="Colours" DMXFrom="0/1">
              <ChannelSet Name="Open" DMXFrom="0/1" WheelSlotIndex="1"/>
              <ChannelSet Name="Red" DMXFrom="10/1" WheelSlotIndex="2"/>
            </ChannelFunction>
            <ChannelFunction Attribute="Color1WheelSpin" DMXFrom="128/1"/>
          </LogicalChannel></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="4"><LogicalChannel Attribute="Gobo1">
            <ChannelFunction Attribute="Gobo1" Wheel="Gobos" DMXFrom="0/1">
              <ChannelSet DMXFrom="0/1" WheelSlotIndex="1"/>
              <ChannelSet DMXFrom="10/1" WheelSlotIndex="2"/>
              <ChannelSet DMXFrom="20/1" WheelSlotIndex="3"/>
            </ChannelFunction>
          </LogicalChannel></DMXChannel>
        </DMXChannels>
      </DMXMode>
      <DMXMode Name="Pixels">
        <DMXChannels>
          <DMXChannel DMXBreak="1" Offset="1" Geometry="Body"><LogicalChannel Attribute="Dimmer"/>
          </DMXChannel>
          <DMXChannel DMXBreak="1" Offset="2" Geometry="Pixel1"><LogicalChannel
            Attribute="ColorAdd_R"/></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="3" Geometry="Pixel1"><LogicalChannel
            Attribute="ColorAdd_G"/></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="4" Geometry="Pixel2"><LogicalChannel
            Attribute="ColorAdd_R"/></DMXChannel>
          <DMXChannel DMXBreak="1" Offset="5" Geometry="Pixel2"><LogicalChannel
            Attribute="ColorAdd_G"/></DMXChannel>
        </DMXChannels>
      </DMXMode>
    </DMXModes>
  </FixtureType>
</GDTF>"""


def _gdtf(xml: str = WHEEL_GDTF) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("description.xml", xml)
    return buffer.getvalue()


def test_gdtf_wheels_shutter_and_cells() -> None:
    from app.domains.lighting.schemas import FixtureVisual

    parsed = importers.parse_gdtf(_gdtf())
    assert parsed["name"] == "Bar Two" and parsed["manufacturer"] == "Maker"
    spot = parsed["visuals"]["Spot"]
    assert [c["attribute"] for c in spot["channels"]] == [
        "dimmer",
        "shutter",
        "color_wheel",
        "gobo_wheel",
    ]
    shutter = spot["ranges"]["shutter"]
    assert [(r["from"], r["to"], r["kind"]) for r in shutter] == [
        (0, 9, "closed"),
        (10, 19, "open"),
        (20, 255, "strobe"),
    ]
    assert shutter[2]["hz_to"] == 25
    colours = spot["ranges"]["color_wheel"]
    # the spin's range (128 up) is not a colour, so the red slot ends below it
    assert [(r["from"], r["to"]) for r in colours] == [(0, 9), (10, 127)]
    assert colours[1]["colour"].startswith("#ff")
    assert [g["gobo"] for g in spot["ranges"]["gobo_wheel"]] == [0, 1, 2]
    pixels = parsed["visuals"]["Pixels"]
    assert pixels["channels"] == [{"offset": 1, "attribute": "dimmer"}]
    assert [[c["offset"] for c in cell] for cell in pixels["cells"]] == [[2, 3], [4, 5]]
    for visual in parsed["visuals"].values():
        FixtureVisual.model_validate(visual)
    try:
        importers.parse_gdtf(b"not a zip")
    except ValueError:
        pass
    else:
        raise AssertionError("a broken file must be refused")


async def test_fill_a_type_from_gdtf_share_with_the_organisations_login(auth_headers, monkeypatch):
    import httpx

    from app.domains.lighting import gdtf_share

    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.rsplit("/", 1)[-1]
        calls.append(path)
        if path == "login.php":
            body = json.loads(request.content)
            if body != {"user": "acme", "password": "s3cret"}:
                return httpx.Response(401, json={"result": False, "error": "No"})
            return httpx.Response(
                200, json={"result": True}, headers={"Set-Cookie": "PHPSESSID=abc"}
            )
        if request.headers.get("cookie") != "PHPSESSID=abc":
            return httpx.Response(401, json={"result": False, "error": "Unauthorized."})
        if path == "getList.php":
            rows = [
                {
                    "rid": 7,
                    "fixture": "Bar 2",
                    "manufacturer": "Maker",
                    "revision": "v1",
                    "uploader": "Manuf.",
                    "lastModified": 1,
                    "modes": [{"name": "Spot", "dmxfootprint": 4}],
                },
                {"rid": 8, "fixture": "Other", "manufacturer": "Else", "uploader": "User"},
            ]
            return httpx.Response(200, json={"result": True, "list": rows})
        if path == "downloadFile.php" and request.url.params.get("rid") == "7":
            return httpx.Response(
                200, content=_gdtf(), headers={"content-type": "application/octet-stream"}
            )
        return httpx.Response(404, json={"result": False})

    def client(**kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(gdtf_share, "_client", client)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        assert (await api.get(f"{BASE}/lighting/gdtf-share?q=bar")).status_code == 409
        saved = await api.put(
            f"{BASE}/settings/gdtf-share",
            json={"enabled": True, "user": "acme", "password": "s3cret"},
        )
        assert saved.json() == {"enabled": True, "user": "acme", "has_password": True}
        assert (await api.get(f"{BASE}/settings/integrations")).json()["gdtf_share"] is True
        # a save with no password keeps the stored one
        await api.put(f"{BASE}/settings/gdtf-share", json={"enabled": True, "user": "acme"})
        assert (await api.post(f"{BASE}/settings/gdtf-share/test")).json() == {
            "ok": True,
            "fixtures": 2,
            "detail": "",
        }
        hits = (await api.get(f"{BASE}/lighting/gdtf-share?q=maker bar")).json()
        assert [(h["rid"], h["uploader"]) for h in hits] == [(7, "manufacturer")]
        job_id = await _job(api, auth_headers, "GDTF fill")
        ftype = (await api.post(f"{BASE}/jobs/{job_id}/fixture-types", json={"name": "Bar"})).json()
        url = f"{BASE}/jobs/{job_id}/fixture-types/{ftype['id']}/from-gdtf-share"
        assert (await api.post(url, json={"rid": 9})).status_code == 404
        filled = await api.post(url, json={"rid": 7})
        assert filled.status_code == 200, filled.text
        modes = {m["name"]: m for m in filled.json()["modes"]}
        assert modes["Spot"]["footprint"] == 4
        assert modes["Spot"]["visual"]["ranges"]["gobo_wheel"][2]["gobo"] == 2
        assert len(modes["Pixels"]["visual"]["cells"]) == 2
        assert filled.json()["manufacturer"] == "Maker"
        # one login for everything: the session is reused while it lasts
        assert calls.count("login.php") == 1
        # a wrong login is reported, not a crash
        await api.put(
            f"{BASE}/settings/gdtf-share", json={"enabled": True, "user": "acme", "password": "bad"}
        )
        test = (await api.post(f"{BASE}/settings/gdtf-share/test")).json()
        assert test["ok"] is False and "refused the login" in test["detail"]
        # and is not sent again on every search (that could get the account locked)
        logins = calls.count("login.php")
        assert (await api.get(f"{BASE}/lighting/gdtf-share?q=bar")).status_code == 502
        assert calls.count("login.php") == logins
        # a new password in Settings may be tried at once
        await api.put(
            f"{BASE}/settings/gdtf-share",
            json={"enabled": True, "user": "acme", "password": "s3cret"},
        )
        assert (await api.post(f"{BASE}/settings/gdtf-share/test")).json()["ok"] is True


async def test_looks_are_shared_on_the_job(auth_headers, monkeypatch):
    """Looks belong to the job: editors save (same name replaces), everyone sees, viewers can't."""
    import uuid

    from test_viewer_read_only import _user

    from app.domains.lighting import looks

    published: list[tuple[str, dict]] = []

    async def capture(job_id, kind, payload):
        published.append((kind, payload))

    monkeypatch.setattr(looks, "publish_job_event", capture)
    viewer = await _user("looks-viewer@test.local", "viewer")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        job_id = await _job(api, auth_headers, "Looks")
        url = f"{BASE}/jobs/{job_id}/lighting/looks"
        first = str(uuid.uuid4())
        body = {
            "name": "Warm",
            "data": {
                "groups": {
                    "par": {"colour": "#ffaa55", "level": 0.8},
                    "moving_head": {"position": "point", "point": [1, 2, 3], "gobo": 2},
                    "strobe": None,
                },
                "focus": {},
            },
        }
        saved = await api.put(f"{url}/{first}", json=body)
        assert saved.status_code == 200, saved.text
        assert saved.json()["data"]["groups"]["par"]["level"] == 0.8
        assert published[-1][0] == "lighting.look.upsert"
        # a viewer sees it but can't save or delete
        listed = await api.get(url, headers=viewer)
        assert [lk["name"] for lk in listed.json()] == ["Warm"]
        assert (
            await api.put(f"{url}/{uuid.uuid4()}", json=body, headers=viewer)
        ).status_code == 403
        assert (await api.delete(f"{url}/{first}", headers=viewer)).status_code == 403
        # saving another look under the same name replaces it
        second = str(uuid.uuid4())
        assert (await api.put(f"{url}/{second}", json=body)).status_code == 200
        assert [lk["id"] for lk in (await api.get(url)).json()] == [second]
        assert ("lighting.look.delete", {"id": first}) in published
        # nonsense is refused
        bad = {"name": "X", "data": {"groups": {"par": {"colour": "red"}}}}
        assert (await api.put(f"{url}/{uuid.uuid4()}", json=bad)).status_code == 422
        bad = {"name": "X", "data": {"groups": {"par": {"level": 2}}}}
        assert (await api.put(f"{url}/{uuid.uuid4()}", json=bad)).status_code == 422
        # a look of another job can't be saved over through this one
        other = await _job(api, auth_headers, "Other")
        res = await api.put(f"{BASE}/jobs/{other}/lighting/looks/{second}", json=body)
        assert res.status_code == 404
        assert (await api.delete(f"{url}/{second}")).status_code == 204
        assert (await api.get(url)).json() == []
        assert published[-1] == ("lighting.look.delete", {"id": second})


async def test_dmx_recordings_save_list_play_and_delete(auth_headers, monkeypatch):
    from test_viewer_read_only import _user

    from app.domains.lighting import recordings

    published: list[tuple[str, dict]] = []

    async def capture(job_id, kind, payload):
        published.append((kind, payload))

    monkeypatch.setattr(recordings, "publish_job_event", capture)
    viewer = await _user("rec-viewer@test.local", "viewer")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        job_id = await _job(api, auth_headers, "Recording")
        url = f"{BASE}/jobs/{job_id}/lighting/recordings"
        levels = [0] * 512
        levels[0] = 255
        frames = [[0, 1, levels], [0, 2, [0] * 512], [100, 1, [[1, 128], [2, 40]]], [2500, 2, []]]
        refused = await api.post(url, json={"name": "Show", "frames": frames}, headers=viewer)
        assert refused.status_code == 403
        saved = await api.post(url, json={"name": "Show", "frames": frames})
        assert saved.status_code == 201, saved.text
        meta = saved.json()
        assert (meta["duration_ms"], meta["universes"], meta["frame_count"]) == (2500, [1, 2], 4)
        assert "frames" not in meta
        assert published[-1] == ("lighting.recording.upsert", meta)
        listed = (await api.get(url, headers=viewer)).json()
        assert [r["id"] for r in listed] == [meta["id"]]
        played = (await api.get(f"{url}/{meta['id']}", headers=viewer)).json()
        assert played["frames"] == frames
        # frames must be in order, in range and the right shape
        for bad in (
            [[100, 1, []], [50, 1, []]],
            [[0, 0, []]],
            [[0, 1, [300]]],
            [[0, 1, [[513, 1]]]],
            [[0, 1]],
        ):
            assert (await api.post(url, json={"name": "Bad", "frames": bad})).status_code == 422
        # the body is capped before it is parsed (the proxy allows far more on /api)
        monkeypatch.setattr(recordings, "MAX_BODY_BYTES", 200)
        big = await api.post(url, json={"name": "Big", "frames": frames})
        assert big.status_code == 413
        monkeypatch.setattr(recordings, "MAX_BODY_BYTES", 64 * 1024 * 1024)
        other = await _job(api, auth_headers, "Other rec")
        assert (
            await api.get(f"{BASE}/jobs/{other}/lighting/recordings/{meta['id']}")
        ).status_code == 404
        assert (await api.delete(f"{url}/{meta['id']}", headers=viewer)).status_code == 403
        assert (await api.delete(f"{url}/{meta['id']}")).status_code == 204
        assert (await api.get(url)).json() == []
        assert published[-1] == ("lighting.recording.delete", {"id": meta["id"]})


FAST_STROBE_GDTF = """<GDTF DataVersion="1.1"><FixtureType Name="Spot 1"><DMXModes>
  <DMXMode Name="Standard"><DMXChannels>
    <DMXChannel Offset="1"><LogicalChannel Attribute="Dimmer">
      <ChannelFunction Attribute="Dimmer" PhysicalFrom="0" PhysicalTo="1"/>
    </LogicalChannel></DMXChannel>
    <DMXChannel Offset="2"><LogicalChannel Attribute="Shutter1">
      <ChannelFunction Name="Open" Attribute="Shutter1" DMXFrom="0/1"/>
      <ChannelFunction Name="Strobe" Attribute="Shutter1Strobe" DMXFrom="10/1"
        PhysicalFrom="1" PhysicalTo="80"/>
    </LogicalChannel></DMXChannel>
  </DMXChannels></DMXMode>
</DMXModes></FixtureType></GDTF>"""


def _fast_strobe_mvr() -> bytes:
    gdtf = io.BytesIO()
    with zipfile.ZipFile(gdtf, "w") as archive:
        archive.writestr("description.xml", FAST_STROBE_GDTF)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("GeneralSceneDescription.xml", SCENE_XML)
        archive.writestr("Maker@Spot.gdtf", gdtf.getvalue())
    return out.getvalue()


async def test_a_strobe_faster_than_the_view_draws_never_breaks_the_fixture_list(
    auth_headers, monkeypatch
):
    """A GDTF strobe past 60 Hz is drawn at 60, and a layout that fails its check (one an older
    import kept) reads as none, rather than failing the job's whole fixture list."""
    from sqlalchemy import select

    from app.core.db import SessionLocal
    from app.domains.lighting.models import FixtureMode

    async def no_integration(db):
        return None

    monkeypatch.setattr(audio_router, "stockwire_product_fetcher", no_integration)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        job_id = await _job(api, auth_headers, "Fast strobe")
        files = {"file": ("show.mvr", _fast_strobe_mvr(), "application/octet-stream")}
        assert (await api.post(f"{BASE}/jobs/{job_id}/fixtures/import", files=files)).json()[
            "created"
        ] == 1
        listed = await api.get(f"{BASE}/jobs/{job_id}/fixture-types")
        assert listed.status_code == 200, listed.text
        mode = next(m for t in listed.json() for m in t["modes"] if m["name"] == "Standard")
        strobe = next(r for r in mode["visual"]["ranges"]["shutter"] if r["kind"] == "strobe")
        assert strobe["hz_to"] == 60

        async with SessionLocal() as db:
            row = await db.scalar(select(FixtureMode).where(FixtureMode.id == UUID(mode["id"])))
            row.visual = {"channels": [{"offset": 1, "attribute": "no such thing"}]}
            await db.commit()
        listed = await api.get(f"{BASE}/jobs/{job_id}/fixture-types")
        assert listed.status_code == 200, listed.text
        again = next(m for t in listed.json() for m in t["modes"] if m["id"] == mode["id"])
        assert again["visual"]["channels"] == []


async def test_own_fixtures_are_shared_by_every_job(auth_headers, monkeypatch):
    """Stagewire Console sends a fixture once; jobs and venues take a copy with its 3D layouts."""
    from test_viewer_read_only import _user

    from app.domains.lighting import own_fixtures

    published: list[tuple[str, dict]] = []

    async def capture(kind, payload):
        published.append((kind, payload))

    monkeypatch.setattr(own_fixtures, "publish_instance_event", capture)
    viewer = await _user("own-fixtures-viewer@test.local", "viewer")
    url = f"{BASE}/lighting/own-fixtures"

    def mode(name, footprint, red):
        return {
            "name": name,
            "footprint": footprint,
            "visual": {"channels": [{"offset": red, "attribute": "red"}], "shape": "bar"},
        }

    body = {
        "manufacturer": "  Home  Made ",
        "name": "Pixel Bar",
        "power_watts": 90,
        "modes": [mode("Long", 15, 1), mode("Short", 3, 2)],
        "console": [{"mode": "Long", "channels": [["Red 1", "r"]]}],
    }
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        assert (await api.put(url, json=body, headers=viewer)).status_code == 403
        saved = await api.put(url, json=body)
        assert saved.status_code == 200, saved.text
        own = saved.json()
        assert (own["manufacturer"], own["name"]) == ("Home Made", "Pixel Bar")
        assert "console" not in own
        assert published[-1][0] == "lighting.own_fixture.upsert"
        listed = (await api.get(url, headers=viewer)).json()
        assert [f["id"] for f in listed] == [own["id"]]
        assert (await api.get(f"{url}/console")).json()[0]["console"] == body["console"]

        # a job takes it: an ordinary type, with its modes, layouts and power
        job_id = await _job(api, auth_headers, "Own fixtures")
        types = f"{BASE}/jobs/{job_id}/fixture-types"
        used = await api.post(f"{types}/from-own", json={"id": own["id"]})
        assert used.status_code == 201, used.text
        assert (used.json()["source"], used.json()["power_watts"]) == ("own", 90)
        assert [(m["name"], m["footprint"]) for m in used.json()["modes"]] == [
            ("Long", 15),
            ("Short", 3),
        ]
        assert used.json()["modes"][0]["visual"]["channels"][0]["attribute"] == "red"

        # the same fixture again is only replaced when asked, whatever its capitals
        again = {**body, "name": "pixel bar", "power_watts": None, "modes": [mode("long", 16, 4)]}
        assert (await api.put(url, json=again)).status_code == 409
        replaced = await api.put(url, json={**again, "replace": True})
        assert replaced.json()["id"] == own["id"]
        assert replaced.json()["power_watts"] == 90
        # the job has its own copy until it takes the fixture again
        assert (await api.get(types)).json()[0]["modes"][0]["footprint"] == 15
        used = (await api.post(f"{types}/from-own", json={"id": own["id"]})).json()
        assert [(m["name"], m["footprint"]) for m in used["modes"]] == [("Long", 16), ("Short", 3)]
        assert used["modes"][0]["visual"]["channels"][0]["offset"] == 4
        assert len((await api.get(types)).json()) == 1
        # a corrected weight and power come along too, and what it doesn't say stays
        heavier = {**again, "replace": True, "weight_kg": 7.5, "power_watts": 120}
        assert (await api.put(url, json=heavier)).status_code == 200
        used = (await api.post(f"{types}/from-own", json={"id": own["id"]})).json()
        assert (used["weight_kg"], used["power_watts"]) == (7.5, 120)

        # A corrected channel count reaches what is patched with the mode (review 2026-12-30):
        # the fixture takes the new count and keeps its address, and an identify channel past the
        # count is dropped (it would flash the next fixture's channel on a real rig).
        long_mode = used["modes"][0]
        fixtures = f"{BASE}/jobs/{job_id}/fixtures"
        patched = await api.post(
            fixtures,
            json={
                "fixture_type_id": used["id"],
                "fixture_mode_id": long_mode["id"],
                "universe": 1,
                "dmx_address": 1,
            },
        )
        assert patched.status_code == 201, patched.text
        assert patched.json()["footprint"] == 16
        identify = [{"offset": 2, "value": 255}, {"offset": 16, "value": 255}]
        mode_url = f"{types}/{used['id']}/modes/{long_mode['id']}"
        assert (await api.patch(mode_url, json={"identify_channels": identify})).status_code == 200
        shorter = {**heavier, "modes": [mode("long", 12, 4)]}
        assert (await api.put(url, json=shorter)).status_code == 200
        used = (await api.post(f"{types}/from-own", json={"id": own["id"]})).json()
        assert used["modes"][0]["footprint"] == 12
        assert used["modes"][0]["identify_channels"] == [{"offset": 2, "value": 255}]
        fixture = (await api.get(fixtures)).json()[0]
        assert (fixture["footprint"], fixture["dmx_address"]) == (12, 1)
        # and so does a count changed by hand in the library
        assert (await api.patch(mode_url, json={"footprint": 10})).status_code == 200
        assert (await api.get(fixtures)).json()[0]["footprint"] == 10

        # nonsense is refused
        for bad in (
            {**body, "name": " "},
            {**body, "modes": []},
            {**body, "modes": [mode("A", 3, 9)]},
            {**body, "modes": [mode("A", 3, 1), mode("a", 4, 1)]},
        ):
            assert (await api.put(url, json=bad)).status_code == 422, bad

        venue = await api.post(f"{BASE}/venues", json={"name": "Own fixtures venue"})
        in_venue = await api.post(
            f"{BASE}/venues/{venue.json()['id']}/fixture-types/from-own", json={"id": own["id"]}
        )
        assert in_venue.status_code == 201, in_venue.text
        assert (await api.delete(f"{url}/{own['id']}", headers=viewer)).status_code == 403
        assert (await api.delete(f"{url}/{own['id']}")).status_code == 204
        assert published[-1] == ("lighting.own_fixture.delete", {"id": own["id"]})
        assert (await api.get(url)).json() == []
        assert len((await api.get(types)).json()) == 1
        gone = await api.post(f"{types}/from-own", json={"id": own["id"]})
        assert gone.status_code == 404


async def test_known_layouts_fill_modes_that_never_had_one(auth_headers, monkeypatch):
    """The 3D view asks for this when live light starts: a fixture that Stagewire knows by maker,
    model and mode needs no layout set by hand. Anything uncertain is left alone."""
    from sqlalchemy import select
    from test_viewer_read_only import _user

    from app.core import db as db_mod
    from app.domains.lighting import router as lighting_router
    from app.domains.lighting.models import FixtureMode
    from app.domains.lighting.service import checked_visual

    published: list[str] = []

    async def capture(_job_id, kind, payload):
        published.append(f"{kind} {payload.name}")

    viewer = await _user("known-layouts-viewer@test.local", "viewer")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        job_id = await _job(api, auth_headers, "Known layouts")
        types = f"{BASE}/jobs/{job_id}/fixture-types"
        own = {
            "name": "Home Bar",
            "modes": [
                {
                    "name": "Basic",
                    "footprint": 3,
                    "visual": {"channels": [{"offset": 2, "attribute": "red"}]},
                }
            ],
        }
        assert (await api.put(f"{BASE}/lighting/own-fixtures", json=own)).status_code == 200

        async def add(name, maker, *modes):
            made = await api.post(types, json={"name": name, "manufacturer": maker})
            url = f"{types}/{made.json()['id']}/modes"
            for mode, footprint in modes:
                r = await api.post(url, json={"name": mode, "footprint": footprint})
                assert r.status_code == 201, r.text
            return url

        async def filled():
            return {
                (t["name"], m["name"]): bool(m["visual"]["channels"] or m["visual"]["cells"])
                for t in (await api.get(types)).json()
                for m in t["modes"]
            }

        # The library has the Boomtone Sky bar with modes of 3 and 24 channels, among others
        sky = await add("SKY-BAR 288 led", "boomtonedj", ("24 Channels", 24), ("mine", 100))
        await add("BoomToneDJ Sky bar 288 LED", "", ("24 channels", 24))
        await add("Sky bar 288 LED", "Another maker", ("24 channels", 24))
        await add("Home bar", "", ("other name", 3))
        await add("Nobody's lamp", "", ("4ch", 4))

        # what a console that does not know a fixture's channels leaves (console_sync)
        async with db_mod.SessionLocal() as db:
            for mode in await db.scalars(select(FixtureMode).where(FixtureMode.footprint == 3)):
                mode.visual = checked_visual({"shape": "par"})
            await db.commit()

        monkeypatch.setattr(lighting_router, "publish_job_event", capture)
        fill = f"{types}/fill-known-layouts"
        assert (await api.post(fill, headers=viewer)).status_code == 403
        done = await api.post(fill)
        assert done.status_code == 200, done.text
        expected = {
            ("SKY-BAR 288 led", "24 Channels"): True,
            ("SKY-BAR 288 led", "mine"): False,
            ("BoomToneDJ Sky bar 288 LED", "24 channels"): True,
            ("Sky bar 288 LED", "24 channels"): False,
            ("Home bar", "other name"): True,
            ("Nobody's lamp", "4ch"): False,
        }
        assert await filled() == expected
        assert len(done.json()) == len(published) == 3
        # nothing left that it knows
        assert (await api.post(fill)).json() == []

        # a layout that an editor cleared stays cleared
        mode = next(t for t in done.json() if t["name"].startswith("SKY"))["modes"][0]
        await api.patch(f"{sky}/{mode['id']}", json={"visual": None})
        assert (await api.post(fill)).json() == []
        assert (await filled())[("SKY-BAR 288 led", "24 Channels")] is False


def test_known_layouts_are_never_a_guess():
    from app.domains.lighting.known_layouts import Known, _qlcplus, layout_for

    red, blue = ({"channels": [{"offset": 1, "attribute": a}]} for a in ("red", "blue"))
    known = Known()
    known.add("One", "Par", [("A", 4, red), ("B", 4, blue), ("C", 5, red), ("D", 5, red)])
    known.add("Two", "Par", [("A", 4, blue)])
    modes = known.modes_of("One", "par")
    assert layout_for(modes, "b", 4)["channels"][0]["attribute"] == "blue"
    assert layout_for(modes, "other", 4) == {}  # two of that length that differ
    assert layout_for(modes, "other", 5)["channels"][0]["attribute"] == "red"  # the same layout
    assert layout_for(modes, "A", 9) == {}
    assert known.modes_of("", "Par") == []  # two makers have one
    assert known.modes_of("", "Two Par") and not known.modes_of("One", "Two Par")
    # ADJ is what American DJ calls itself now
    adj = _qlcplus().modes_of("ADJ", "Mega Tri Bar")
    assert adj and adj == _qlcplus().modes_of("", "ADJ Mega Tri Bar")
