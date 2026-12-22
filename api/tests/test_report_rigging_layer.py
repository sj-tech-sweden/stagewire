"""Rigging on the stage plot (#383): the shape attribute and the report's rigging layer.

A truss (a rigging point with a line shape) rated 100 kg carries three 40 kg loads: two on the plot
(one as its own box, one through its plot element) and one not placed. A hang point without a
capacity carries nothing, and a third rigging point has no shape at all. With ``show_rigging`` the
printed plot draws the truss red with its name, trim and "120 / 100 kg", the hang point grey, and a
tie from each placed load to the truss; the point without a shape and the unplaced load are not
drawn. Without the option nothing of it is printed.
"""

import uuid
from io import BytesIO

import pytest
from httpx import ASGITransport, AsyncClient
from pypdf import PdfReader
from reportlab.graphics.shapes import Circle, PolyLine

from app.core import db as db_mod
from app.domains.reports.registry import _stage_plot_context
from app.domains.reports.render import _stage_plot_drawing
from app.domains.reports.rigging_layer import (
    STATUS_COLOR,
    attach,
    load_text,
    nearest_on_segment,
    shape_of,
    status_of,
)
from app.main import app

BASE = "/api/v1"


async def _seed(client, h) -> tuple[str, dict]:
    job = (await client.post(f"{BASE}/jobs", json={"title": "Rigging plot"}, headers=h)).json()
    g = f"{BASE}/jobs/{job['id']}/graph"

    async def post(path, body):
        res = await client.post(f"{g}{path}", json=body, headers=h)
        assert res.status_code < 300, res.text
        return res.json()

    truss = await post(
        "/rigging-points",
        {"name": "Front truss", "weight_capacity_kg": 100, "trim_height_cm": 650},
    )
    motor = await post("/rigging-points", {"name": "Motor A"})
    await post("/rigging-points", {"name": "Spare point", "weight_capacity_kg": 500})
    for name in ("Spot 1", "Spot 2", "Spot 3"):
        await post("/audio-devices", {"name": name, "device_type": "other", "weight_kg": 40})
    graph = (await client.get(g, headers=h)).json()
    by_name = {d["name"]: d for d in graph["devices"]}
    for name in ("Spot 1", "Spot 2", "Spot 3"):
        res = await client.put(
            f"{g}/loads/{by_name[name]['id']}",
            json={"rigging_point_id": truss["id"]},
            headers=h,
        )
        assert res.status_code < 300, res.text
    # Spot 2 is on the plot as a plot element only; Spot 3 is not on the plot
    res = await client.post(
        f"{BASE}/jobs/{job['id']}/plot-elements",
        json={
            "element_type": "light",
            "position_x": 400,
            "position_y": 260,
            "width_cm": 40,
            "height_cm": 40,
            "linked_device_id": by_name["Spot 2"]["id"],
        },
        headers=h,
    )
    assert res.status_code < 300, res.text
    # the element now carries Spot 2's load (the engine counts a device shown through an element
    # once, as the element), so the element is what hangs on the truss
    element = next(
        d for d in (await client.get(g, headers=h)).json()["devices"] if d["kind"] == "plot_element"
    )
    res = await client.put(
        f"{g}/loads/{element['id']}", json={"rigging_point_id": truss["id"]}, headers=h
    )
    assert res.status_code < 300, res.text
    spot = next(
        d for d in (await client.get(g, headers=h)).json()["devices"] if d["name"] == "Spot 1"
    )
    res = await client.patch(
        f"{g}/devices/{spot['id']}",
        json={"canvas_x_cm": 170, "canvas_y_cm": 260, "expected_revision": spot["revision"]},
        headers=h,
    )
    assert res.status_code < 300, res.text
    # the shapes are plain attributes, merged like any other (the trim and capacity stay)
    for point, shape in (
        (truss, {"kind": "line", "points": [[100, 200], [600, 200]]}),
        (motor, {"kind": "point", "points": [[300, 100]]}),
    ):
        res = await client.patch(
            f"{g}/devices/{point['id']}",
            json={"attributes": {"plot_shape": shape}, "expected_revision": point["revision"]},
            headers=h,
        )
        assert res.status_code == 200, res.text
        attrs = res.json()["attributes"]
        assert attrs["plot_shape"] == shape
        assert attrs.get("weight_capacity_kg") == point["attributes"].get("weight_capacity_kg")
    # still the same rigging point to the Rigging & power tab
    legacy = (await client.get(f"{BASE}/jobs/{job['id']}/rigging-points", headers=h)).json()
    front = next(p for p in legacy if p["name"] == "Front truss")
    assert (front["weight_capacity_kg"], front["trim_height_cm"]) == (100, 650)
    return job["id"], {"truss": truss["id"], "motor": motor["id"]}


@pytest.mark.asyncio
async def test_the_stage_plot_report_prints_the_rigging_when_asked(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id, ids = await _seed(client, auth_headers)
        summary = (
            await client.get(f"{BASE}/jobs/{job_id}/graph/rigging/summary", headers=auth_headers)
        ).json()
        front = next(p for p in summary["points"] if p["id"] == ids["truss"])
        assert front["load_kg"] == 120 and front["over"]
        for flag, printed in (("true", True), ("false", False)):
            pdf = await client.get(
                f"{BASE}/reports/jobs/{job_id}/audio/stage-plot/preview",
                params={"show_rigging": flag},
                headers=auth_headers,
            )
            assert pdf.status_code == 200, pdf.text
            text = "\n".join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages)
            assert ("120 / 100 kg" in text) is printed
    async with db_mod.SessionLocal() as db:
        context = await _stage_plot_context(db, uuid.UUID(job_id))
        # evaluated only for a plot drawn with show_rigging (render_report_pdf)
        assert "rigging" not in context
        await attach(db, context)
    layer = context["rigging"]
    assert sorted((s["name"], s["kind"], s["status"]) for s in layer["shapes"]) == [
        ("Front truss", "line", "over"),
        ("Motor A", "point", "unrated"),
    ]
    truss = next(s for s in layer["shapes"] if s["name"] == "Front truss")
    assert truss["label"] == "Front truss · trim 650 cm" and truss["text"] == "120 / 100 kg"
    # Spot 1 by its own box, Spot 2 by its element; each tie ends on the truss, straight above
    assert len(layer["ties"]) == 2
    assert all(t["color"] == STATUS_COLOR["over"] for t in layer["ties"])
    assert sorted(t["points"][1] for t in layer["ties"]) == [(200.0, 200.0), (420.0, 200.0)]

    plain = _stage_plot_drawing(context, 400, 250)
    drawn = _stage_plot_drawing(context, 400, 250, options={"show_rigging": True})
    texts = [s.text for s in drawn.contents if hasattr(s, "text")]
    assert "Front truss · trim 650 cm · 120 / 100 kg" in texts
    assert "Motor A · 0 kg" in texts
    assert (
        sum(isinstance(s, PolyLine) for s in drawn.contents)
        == sum(isinstance(s, PolyLine) for s in plain.contents) + 3
    )
    assert (
        sum(isinstance(s, Circle) for s in drawn.contents)
        == sum(isinstance(s, Circle) for s in plain.contents) + 1
    )
    assert not any("Front truss" in getattr(s, "text", "") for s in plain.contents)


def test_rigging_rules_match_the_web_layer():
    # the same thresholds as web/src/utils/plotRigging.js
    assert status_of(79, 100) == "under"
    assert status_of(80, 100) == "near"
    assert status_of(100, 100) == "near"
    assert status_of(101, 100) == "over"
    assert status_of(50, None) == "unrated"
    assert load_text(12.34, 250) == "12.3 / 250 kg"
    assert load_text(0, None) == "0 kg"
    assert nearest_on_segment((5, 5), (0, 0), (10, 0)) == (5, 0)
    assert nearest_on_segment((-5, 5), (0, 0), (10, 0)) == (0, 0)

    class Node:
        def __init__(self, shape):
            self.attributes = {"plot_shape": shape}

    assert shape_of(Node({"kind": "line", "points": [[0, 0], [1, 1]]}))["kind"] == "line"
    assert shape_of(Node({"kind": "line", "points": [[0, 0]]})) is None
    assert shape_of(Node({"kind": "point", "points": [["x", 1]]})) is None
    assert shape_of(Node(None)) is None
