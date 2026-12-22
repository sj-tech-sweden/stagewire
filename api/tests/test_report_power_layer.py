"""The stage plot report's power layer (#382, reports/power_layer.py).

A source feeds two distros; one distro is over its rating with two amps on its L1 outputs (one amp
placed as gear, one shown through its plot element). With
``show_power`` the printed plot outlines each placed power node in its power-tree status colour
with its load, labels the feeds with connector and phase, and draws a thin line to each placed load;
without it, nothing of that is printed.
"""

import uuid
from io import BytesIO

import pytest
from httpx import ASGITransport, AsyncClient
from pypdf import PdfReader
from reportlab.graphics.shapes import PolyLine, Rect

from app.core import db as db_mod
from app.domains.reports.power_layer import STATUS_COLOR, attach, connector_short
from app.domains.reports.registry import _stage_plot_context
from app.domains.reports.render import _stage_plot_drawing
from app.main import app

BASE = "/api/v1"


async def _seed(client, h) -> str:
    job = (await client.post(f"{BASE}/jobs", json={"title": "Power plot"}, headers=h)).json()
    g = f"{BASE}/jobs/{job['id']}/graph"

    async def post(path, body):
        res = await client.post(f"{g}{path}", json=body, headers=h)
        assert res.status_code < 300, res.text
        return res.json()

    mains = await post(
        "/power-nodes",
        {
            "name": "Mains",
            "kind": "source",
            "feed_connector": "cee63_3p",
            "rating_amps": 63,
            "outputs": [{"connector": "cee16", "count": 2, "phase": "L1"}],
        },
    )
    sl = await post(
        "/power-nodes",
        {
            "name": "Distro SL",
            "parent_id": mains["id"],
            "feed_connector": "cee16",
            "phase": "L1",
            "rating_amps": 16,
            "outputs": [{"connector": "schuko", "count": 4, "phase": "L1"}],
        },
    )
    await post(
        "/power-nodes",
        {"name": "Distro SR", "parent_id": mains["id"], "feed_connector": "cee16", "phase": "L1"},
    )
    for name, watts in (("Amp 1", 4000), ("Amp 2", 2000)):
        await post("/audio-devices", {"name": name, "device_type": "other", "power_watts": watts})
    graph = (await client.get(g, headers=h)).json()
    by_name = {d["name"]: d for d in graph["devices"]}
    for name in ("Amp 1", "Amp 2"):
        res = await client.put(
            f"{g}/loads/{by_name[name]['id']}",
            json={"power_node_id": sl["id"], "power_connector": "schuko"},
            headers=h,
        )
        assert res.status_code < 300, res.text
    # Amp 2 is on the plot as a plot element only: its load line ends at the element
    res = await client.post(
        f"{BASE}/jobs/{job['id']}/plot-elements",
        json={
            "element_type": "amp",
            "position_x": 500,
            "position_y": 250,
            "width_cm": 40,
            "height_cm": 40,
            "linked_device_id": by_name["Amp 2"]["id"],
        },
        headers=h,
    )
    assert res.status_code < 300, res.text
    # on the plot: the source, the overloaded distro and one of its amps (Distro SR stays off it)
    for name, x, y in (("Mains", 100, 100), ("Distro SL", 300, 100), ("Amp 1", 300, 250)):
        node = next(
            d for d in (await client.get(g, headers=h)).json()["devices"] if d["name"] == name
        )
        res = await client.patch(
            f"{g}/devices/{node['id']}",
            json={"canvas_x_cm": x, "canvas_y_cm": y, "expected_revision": node["revision"]},
            headers=h,
        )
        assert res.status_code < 300, res.text
    return job["id"]


@pytest.mark.asyncio
async def test_the_stage_plot_report_prints_the_power_tree_when_asked(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id = await _seed(client, auth_headers)
        # the option through the report endpoint: the PDF names the power nodes only with it
        for flag, printed in (("true", True), ("false", False)):
            pdf = await client.get(
                f"{BASE}/reports/jobs/{job_id}/audio/stage-plot/preview",
                params={"show_power": flag},
                headers=auth_headers,
            )
            assert pdf.status_code == 200, pdf.text
            text = "\n".join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages)
            assert ("Distro SL" in text) is printed
    async with db_mod.SessionLocal() as db:
        context = await _stage_plot_context(db, uuid.UUID(job_id))
        # evaluated only for a plot drawn with show_power (render_report_pdf)
        assert "power" not in context
        await attach(db, context)
    layer = context["power"]
    assert sorted((n["name"], n["status"]) for n in layer["nodes"]) == [
        ("Distro SL", "over"),
        ("Mains", "ok"),
    ]
    over = next(n for n in layer["nodes"] if n["name"] == "Distro SL")
    assert over["color"] == STATUS_COLOR["over"] and over["text"].endswith("%")
    # the feed between the two placed nodes, and both amps (one as its box, one as its element)
    assert [r["label"] for r in layer["runs"]] == ["16A 1P · L1"]
    assert [load["color"] for load in layer["loads"]] == [STATUS_COLOR["over"]] * 2

    plain = _stage_plot_drawing(context, 400, 250)
    drawn = _stage_plot_drawing(context, 400, 250, options={"show_power": True})
    texts = [s.text for s in drawn.contents if hasattr(s, "text")]
    assert any(t.startswith("Distro SL · ") for t in texts)
    assert "16A 1P · L1" in texts
    assert (
        sum(isinstance(s, Rect) for s in drawn.contents)
        == sum(isinstance(s, Rect) for s in plain.contents) + 2
    )
    assert (
        sum(isinstance(s, PolyLine) for s in drawn.contents)
        == sum(isinstance(s, PolyLine) for s in plain.contents) + 3
    )
    assert not any("Distro SL" in getattr(s, "text", "") for s in plain.contents)


def test_power_connectors_read_as_amps_and_phases():
    assert connector_short("cee32_3p") == "32A 3P"
    assert connector_short("install_3p") == "Fixed installation, bare wires, 3-phase"
    assert connector_short("mystery") == "mystery"
    assert connector_short(None) == ""
