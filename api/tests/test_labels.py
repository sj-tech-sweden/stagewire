"""Stagebox labels for QL label printers and the box QR code (issue #335)."""

import base64
from io import BytesIO
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image
from pypdf import PdfReader
from reportlab.lib.units import mm

from app.domains.reports import labels
from app.main import app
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
