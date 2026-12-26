"""Stagebox labels for QL label printers and the box QR code (issue #335)."""

import base64
from io import BytesIO
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image
from pypdf import PdfReader
from reportlab.lib.units import mm

from app.domains.graph.models import GraphDevice
from app.domains.reports import label_items, labels
from app.main import app
from tests.test_channel_templates import _viewer_headers
from tests.test_patching import Job


def test_text_shrinks_to_fit_and_is_cut_below_the_smallest_size():
    assert labels.fit("Kick", "Helvetica", 10, 200) == ("Kick", 10)
    text, size = labels.fit("Kick drum in", "Helvetica", 10, 40)
    assert text == "Kick drum in" and 5 <= size < 10
    text, size = labels.fit("A very long channel name indeed", "Helvetica", 10, 30)
    assert text.endswith("…") and size == 5
    # two lines at most; a single long word stays on one line for fit() to handle
    assert labels.two_lines("Ch 3 Snare top", "Helvetica", 9, 50) == ["Ch 3 Snare", "top"]
    assert labels.two_lines("Supercalifragilistic", "Helvetica", 9, 20) == ["Supercalifragilistic"]


@pytest.mark.asyncio
async def test_labels_list_the_boxes_and_print_one_label_per_page_with_a_box_qr(
    auth_headers, monkeypatch
):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = await Job(client, auth_headers).setup()
        job_id = job.api.rsplit("/", 1)[1]
        kick, _ = await job.channel(1, "Kick")
        snare, _ = await job.channel(2, "Snare")
        for ch, socket in ((kick, 1), (snare, 3)):
            assert (await job.soft(ch, job.ref(socket))).status_code == 200
        url = f"/api/v1/reports/jobs/{job_id}/labels"

        # the boxes: every device with an audio socket, with what is used on it
        boxes = {b["name"]: b for b in (await client.get(url, headers=auth_headers)).json()}
        box = boxes["AR2412"]
        assert (box["id"], box["used"], box["sockets"]) == (job.box["id"], 2, 48)
        assert {p["id"]: p["used"] for p in box["ports"]} == {"in-xlr3": 2, "out-xlr3": 0}
        assert boxes["AB168"]["used"] == 0

        # the QR's link, as drawn
        drawn = []
        monkeypatch.setattr(labels, "_qr", lambda c, link, *a: drawn.append(link))
        res = await client.post(
            f"{url}/pdf",
            json={"device_ids": [job.box["id"]], "cables": True, "ttl_minutes": 60},
            headers=auth_headers,
        )
        assert res.status_code == 200, res.text
        assert res.headers["content-type"] == "application/pdf"
        pdf = PdfReader(BytesIO(res.content))
        # box label, the strip of the one port in use (the outputs are free), two cable labels
        assert len(pdf.pages) == 4
        assert {round(float(p.mediabox.width) / mm) for p in pdf.pages} == {62}
        strip = pdf.pages[1].extract_text()
        # every socket of the port gets a cell, so the strip lines up with the box
        assert "Ch 1 Kick" in strip and "Ch 2 Snare" in strip and "24" in strip
        assert "Ch 2 Snare" in pdf.pages[3].extract_text()
        assert "AR2412" in pdf.pages[3].extract_text()

        # the QR opens the crew view on this box, with a view-only token
        [link] = drawn
        query = parse_qs(urlparse(link).query)
        assert urlparse(link).path == f"/jobs/{job_id}/view"
        assert query["device"] == [job.box["id"]]
        view = await client.get(
            f"/api/v1/jobs/{job_id}/mobile-view", params={"token": query["token"][0]}
        )
        assert view.status_code == 200, view.text
        assert view.json()["can_bind_assets"] is False
        assert job.box["id"] in {d["id"] for d in view.json()["graph"]["devices"]}
        # it is an ordinary share link: listed with the job's links and revocable there
        listed = (
            await client.get(f"/api/v1/jobs/{job_id}/share-links", headers=auth_headers)
        ).json()["items"]
        assert len(listed) == 1 and listed[0]["can_bind_assets"] is False
        revoked = await client.delete(
            f"/api/v1/jobs/{job_id}/share-links/{listed[0]['id']}", headers=auth_headers
        )
        assert revoked.status_code == 204
        view = await client.get(
            f"/api/v1/jobs/{job_id}/mobile-view", params={"token": query["token"][0]}
        )
        assert view.status_code == 401

        # 29 mm, strips only: no token is minted, the page is the narrow roll
        drawn.clear()
        res = await client.post(
            f"{url}/pdf",
            json={"device_ids": [job.box["id"]], "roll_mm": 29, "box_label": False},
            headers=auth_headers,
        )
        assert res.status_code == 200, res.text
        pages = PdfReader(BytesIO(res.content)).pages
        assert len(pages) == 1 and round(float(pages[0].mediabox.width) / mm) == 29
        # the strip is as long as its cells at the chosen pitch
        assert float(pages[0].mediabox.height) > 24 * 20 * mm
        assert drawn == []
        # a strip longer than a QL prints in one go (1 m) comes in pieces, each with its header
        res = await client.post(
            f"{url}/pdf",
            json={"device_ids": [job.box["id"]], "box_label": False, "pitch_mm": 60},
            headers=auth_headers,
        )
        pages = PdfReader(BytesIO(res.content)).pages
        assert len(pages) == 2
        assert all(float(p.mediabox.height) <= labels.MAX_LABEL_MM * mm for p in pages)
        assert "AR2412" in pages[1].extract_text() and "24" in pages[1].extract_text()

        # the same labels as 300 dpi bitmaps, for printing straight to a QL over WebUSB: one per
        # page, as wide as the roll, the strip true to its length
        res = await client.post(
            f"{url}/pdf",
            json={
                "device_ids": [job.box["id"]],
                "roll_mm": 29,
                "box_label": False,
                "format": "png",
            },
            headers=auth_headers,
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert (body["dpi"], body["roll_mm"], len(body["labels"])) == (300, 29, 1)
        bitmap = body["labels"][0]
        assert bitmap["width"] == round(29 / 25.4 * 300)
        assert bitmap["height"] > 24 * 20 / 25.4 * 300
        image = Image.open(BytesIO(base64.b64decode(bitmap["png"])))
        assert (image.mode, image.size) == ("1", (bitmap["width"], bitmap["height"]))

        # refusals: a device without audio sockets here, nothing to print, an unknown roll
        for bad, code in (
            ({"device_ids": [job.lst["id"]]}, 404),
            (
                {
                    "device_ids": [job.box["id"]],
                    "box_label": False,
                    "strips": False,
                    "cables": False,
                },
                422,
            ),
            ({"device_ids": [job.box["id"]], "roll_mm": 50}, 422),
        ):
            res = await client.post(f"{url}/pdf", json=bad, headers=auth_headers)
            assert res.status_code == code, (bad, res.text)


@pytest.mark.asyncio
async def test_label_items_hold_the_job_its_devices_and_both_ends_of_every_cable(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = await Job(client, auth_headers).setup()
        job_id = job.api.rsplit("/", 1)[1]
        kick, _ = await job.channel(1, "Kick")
        assert (await job.soft(kick, job.ref(3))).status_code == 200
        ends = []
        for name, direction in (("Distro", "out"), ("Dimmer", "in")):
            port = {"id": "mains", "label": "Mains", "direction": direction, "signal": "power"}
            body = {"domain": "power", "kind": "distro", "name": name, "ports": [port]}
            ends.append((await job.post("graph/devices", body))["id"])
        edge = {"signal": "power", "src_device_id": ends[0], "src_port": "mains"}
        edge |= {"dst_device_id": ends[1], "dst_port": "mains", "cable_label": "P1"}
        await job.post("graph/edges", edge)
        res = await client.get(f"/api/v1/reports/jobs/{job_id}/labels/items", headers=auth_headers)
        assert res.status_code == 200, res.text
        items = res.json()
        assert items["job"]["title"] == "Patching"
        assert items["job"]["start_date"] is None

        # gear only: no channels or lists, and the sockets with the channel on each
        devices = {d["name"]: d for d in items["devices"]}
        assert list(devices) == ["AB168", "AR2412", "Dimmer", "Distro", "Mic Kick"]
        sockets = {(s["port"], s["number"]): s["channel"] for s in devices["AR2412"]["sockets"]}
        assert len(sockets) == 48
        assert [text for text in sockets.values() if text] == ["Ch 1 Kick"]

        # the microphone's cable, the one between the boxes and the power, each once
        cables = {c["from"]["device"]: c for c in items["cables"] if c["signal"] == "audio"}
        assert set(cables) == {"AR2412", "Mic Kick"}
        mic = cables["Mic Kick"]
        assert (mic["to"]["device"], mic["to"]["socket"]) == ("AR2412", 3)
        assert mic["to"]["text"] == f"AR2412 · {mic['to']['port']} 3"
        assert mic["carries"] == "Ch 1 Kick"
        assert mic["from"]["socket"] is None  # a microphone has one: no number needed
        assert cables["AR2412"]["to"]["device"] == "AB168"
        [power] = [c for c in items["cables"] if c["signal"] == "power"]
        assert (power["name"], power["from"]["text"]) == ("P1", "Distro · Mains")
        assert power["to"]["text"] == "Dimmer · Mains"

        # the channel with its microphone and where it is plugged in, and what the box is
        [channel] = items["channels"]
        assert (channel["kind"], channel["number"], channel["text"]) == ("channel", 1, "Ch 1 Kick")
        assert channel["mic"] == "Mic Kick"
        assert channel["socket"] == "AR2412 In 3"
        assert channel["path"].startswith("Mic Kick → AR2412")
        assert devices["AR2412"]["type"] == "analog_stagebox"
        assert devices["AR2412"]["light"]["patch"] == ""

        # one share link for all the QR codes, only for devices of this job
        url = f"/api/v1/reports/jobs/{job_id}/labels/links"
        ids = [job.box["id"], job.box2["id"]]
        res = await client.post(url, json={"device_ids": ids}, headers=auth_headers)
        assert res.status_code == 200, res.text
        links = {i: parse_qs(urlparse(link).query) for i, link in res.json().items()}
        assert {i: query["device"] for i, query in links.items()} == {i: [i] for i in ids}
        assert links[ids[0]]["token"] == links[ids[1]]["token"]
        res = await client.post(url, json={"device_ids": [job_id]}, headers=auth_headers)
        assert res.status_code == 404
        # a viewer may print, but not make a link that never expires
        viewer = await _viewer_headers()
        for minutes, status in ((60, 200), (0, 403)):
            body = {"device_ids": ids, "ttl_minutes": minutes}
            assert (await client.post(url, json=body, headers=viewer)).status_code == status
        res = await client.post(url, json={"device_ids": []}, headers=auth_headers)
        assert res.status_code == 422


def test_a_label_item_shows_the_light_the_network_and_the_case_of_a_device():
    point = GraphDevice(id=uuid4(), domain="rigging", kind="rigging_point", name="P1")
    point.attributes = {"trim_height_cm": 600}
    case = GraphDevice(id=uuid4(), domain="lighting", kind="case", name="Case", attributes={})
    lamp = GraphDevice(id=uuid4(), domain="lighting", kind="fixture", name="Spot 1", size_z_cm=60)
    lamp.case_parent_id = case.id
    lamp.attributes = {
        **{"universe": 1, "dmx_address": 7, "channel_mode": "24 ch", "width_cm": 40},
        **{"depth_cm": 30.5, "rigging_point_id": str(point.id), "network_ip": "192.168.1.20"},
        "stockwire_asset_tag": "LGT-0042",
    }
    items = {item["name"]: item for item in label_items.device_items([point, case, lamp], [])}
    assert list(items) == ["Case", "Spot 1"]
    assert items["Case"]["inside"] == [{"name": "Spot 1", "product": ""}]
    spot = items["Spot 1"]
    assert (spot["light"]["patch"], spot["light"]["mode"]) == ("1.007", "24 ch")
    assert (spot["size"], spot["case"]) == ("40 × 30.5 × 60 cm", "Case")
    assert (spot["rigging"]["point"], spot["rigging"]["trim_cm"]) == ("P1", 600)
    assert (spot["network"]["ip"], spot["asset"]["tag"]) == ("192.168.1.20", "LGT-0042")


@pytest.mark.asyncio
async def test_saved_label_designs_are_shared_live_and_only_editors_change_them(
    auth_headers, monkeypatch
):
    events = []

    async def spy(kind, payload):
        events.append((kind, payload))

    monkeypatch.setattr("app.domains.audio.ws.publish_instance_event", spy)
    viewer = await _viewer_headers()
    url = "/api/v1/label-designs"
    part = {"id": "a", "kind": "text", "text": "{from.text}", "x": 3, "y": 3, "w": 50, "h": 6}
    repeat = {
        **{"id": "r", "kind": "repeat", "source": "sockets", "x": 0, "y": 0, "w": 20, "h": 20},
        "elements": [{**part, "id": "b"}],
    }
    body = {
        "kind": "cable",
        "name": "Ours",
        "design": {"version": 2, "widthMm": 62, "heightMm": 29, "elements": [part, repeat]},
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        made = await client.post(url, json=body, headers=auth_headers)
        assert made.status_code == 201, made.text
        design = made.json()
        assert design["design"]["elements"][0]["text"] == "{from.text}"
        assert design["design"]["elements"][1]["elements"][0]["id"] == "b"
        row = f"{url}/{design['id']}"
        try:
            listed = (await client.get(url, headers=viewer)).json()
            assert design["id"] in {d["id"] for d in listed}
            for request in (
                client.post(url, json=body, headers=viewer),
                client.put(row, json=body, headers=viewer),
                client.delete(row, headers=viewer),
            ):
                assert (await request).status_code == 403
            res = await client.put(row, json={**body, "name": "Ours 2"}, headers=auth_headers)
            assert res.json()["name"] == "Ours 2"
            # A picture is a part of the design. An address would be loaded from somewhere else.
            picture = {
                "id": "p",
                "kind": "picture",
                "w": 9,
                "h": 9,
                "src": "data:image/png;base64,AA==",
            }
            box = {
                "id": "f",
                "kind": "box",
                "w": 9,
                "h": 9,
                "stroke": 0.5,
                "radius": 1,
                "fill": True,
            }
            drawn = {**body["design"], "elements": [box, {**part, "invert": True}, picture]}
            res = await client.put(row, json={**body, "design": drawn}, headers=auth_headers)
            assert res.status_code == 200, res.text
            saved = res.json()["design"]["elements"]
            assert (saved[0]["fill"], saved[1]["invert"], saved[2]["src"]) == (
                True,
                True,
                picture["src"],
            )
            for src in ("https://example.com/a.png", "data:image/svg+xml;base64,AAAA"):
                linked = {**body["design"], "elements": [{**picture, "src": src}]}
                res = await client.put(row, json={**body, "design": linked}, headers=auth_headers)
                assert res.status_code == 422
            bad = {**body, "design": {**body["design"], "widthMm": 0}}
            assert (await client.put(row, json=bad, headers=auth_headers)).status_code == 422
        finally:
            assert (await client.delete(row, headers=auth_headers)).status_code == 204
        assert (await client.delete(row, headers=auth_headers)).status_code == 404
    assert [kind for kind, _ in events] == ["label_designs.update"] * 4
    # Without the designs, which can hold pictures. The page gets the list again.
    assert [payload for _, payload in events] == [{}] * 4
