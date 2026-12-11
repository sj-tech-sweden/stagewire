"""Video integration foundations: specs, formats, secrets, discovery, validation."""

from uuid import UUID

from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.core import db as db_mod
from app.domains.graph.models import ConnectionEdge, GraphDevice
from app.domains.video import capabilities, formats, integration
from app.domains.video.models import VideoStreamSecret
from app.main import app

BASE = "/api/v1"

SPEC = {
    "video": {
        "role": "switcher",
        "system_standards": ["1080p50", "2160p50"],
        "per_input_scalers": False,
        "me_count": 2,
        "usk_per_me": 2,
        "dsk_count": 1,
        "media_players": 2,
        "aux_count": 6,
        "multiviews": [
            {
                "id": 1,
                "name": "MultiView 1",
                "windows": 16,
                "supported_layouts": ["1+15", "2x2"],
                "configurable_layout": True,
            }
        ],
        "tally_protocol": "blackmagic_sdi_and_ip",
        "sync_driver": "atem_ip",
    }
}


def test_rental_spec_parser_and_fallbacks() -> None:
    config = capabilities.from_rental(SPEC)
    assert config is not None
    assert config.role == "switcher"
    assert config.system_standard == "1080p50"
    assert len([bus for bus in config.buses if bus.kind == "me"]) == 2
    assert len([bus for bus in config.buses if bus.kind == "usk"]) == 4
    assert len([bus for bus in config.buses if bus.kind == "aux"]) == 6
    assert config.multiviews[0].layout == "2x2"
    assert len(config.multiviews[0].windows) == 16
    assert capabilities.from_rental({"video": {"role": "nonsense"}}) is not None
    assert capabilities.from_rental(None) is None


def test_format_parsing_and_mismatch() -> None:
    assert formats.parse_format("1080p50") is not None
    assert formats.parse_format("2160p59.94").rate == 59.94
    assert formats.parse_format("not-a-format") is None
    assert formats.formats_match("1080p50", "1080p50") is True
    assert formats.formats_match("1080p50", "1080p60") is False
    assert formats.formats_match("1080p50", "unknown") is None
    assert formats.is_converter("AJA Hi5", "converter")
    assert not formats.is_converter("ATEM", "switcher")


async def test_config_streaming_secret_and_discovery(auth_headers: dict, monkeypatch) -> None:
    # Config and streaming writes are published as the device row (graph.device.upsert), so a second
    # client's video editor follows (AGENTS.md rule 11); the stream key never goes out in it.
    published: list[tuple[str, str, dict]] = []

    async def spy(job_id, event_type, payload):
        published.append((str(job_id), event_type, payload))

    monkeypatch.setattr("app.domains.audio.ws.publish_job_event", spy)
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers=auth_headers
    ) as client:
        job = await client.post(f"{BASE}/jobs", json={"title": "Video integration"})
        job_id = job.json()["id"]
        batch = await client.post(
            f"{BASE}/jobs/{job_id}/graph/devices/batch",
            json=[{"domain": "video", "kind": "switcher", "name": "ATEM"}],
        )
        device_id = batch.json()[0]["id"]

        response = await client.patch(
            f"{BASE}/jobs/{job_id}/video/devices/{device_id}/config",
            json={
                "role": "switcher",
                "system_standard": "1080p50",
                "ports": [
                    {"id": "in1", "connector": "sdi", "direction": "in", "formats": ["1080p50"]}
                ],
                "multiviews": [
                    {
                        "id": "1",
                        "layout": "2x2",
                        "windows": [{"index": 0, "source": "Ch 1", "label": "Cam 1"}],
                    }
                ],
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["multiviews"][0]["windows"][0]["source"] == "Ch 1"

        profile = await client.put(
            f"{BASE}/jobs/{job_id}/video/devices/{device_id}/streaming/primary",
            json={"platform": "youtube", "protocol": "rtmp", "secret": "super-secret-key"},
        )
        assert profile.status_code == 200
        assert profile.json()["has_secret"] is True
        assert "secret" not in profile.json()

        listed = await client.get(f"{BASE}/jobs/{job_id}/video/devices/{device_id}/streaming")
        assert listed.status_code == 200
        assert all("secret" not in item and item["has_secret"] for item in listed.json())
        # Raw secret is stored encrypted, never in the device JSON.
        async with db_mod.SessionLocal() as db:
            rows = (await db.scalars(select(VideoStreamSecret))).all()
            assert rows and rows[-1].secret_enc != "super-secret-key"
            assert integration.decrypt_secret(rows[-1].secret_enc) == "super-secret-key"
        removed = await client.delete(
            f"{BASE}/jobs/{job_id}/video/devices/{device_id}/streaming/primary"
        )
        assert removed.status_code == 204
        # regression: the delete went through save_config, which has no `streaming` field, so the
        # profile stayed (only its key was removed)
        after = await client.get(f"{BASE}/jobs/{job_id}/video/devices/{device_id}/streaming")
        assert after.json() == []
        device_events = [p for j, e, p in published if j == job_id and e == "graph.device.upsert"]
        # the config save, the profile save and the profile delete
        assert len(device_events) == 3
        assert all(p["id"] == device_id for p in device_events)
        assert device_events[1]["attributes"]["video"]["streaming"][0]["slot"] == "primary"
        assert device_events[2]["attributes"]["video"]["streaming"] == []
        assert "super-secret-key" not in str(device_events)

        discovered = await client.post(
            f"{BASE}/jobs/{job_id}/video/discovery",
            json={
                "identifier": "192.168.1.10",
                "kind": "atem",
                "name": "ATEM",
                "ip": "192.168.1.10",
            },
        )
        assert discovered.status_code == 200
        assert discovered.json()["status"] == "unassigned"
        assigned = await client.post(
            f"{BASE}/jobs/{job_id}/video/discovered/{discovered.json()['id']}/assign",
            params={"device_id": device_id},
        )
        assert assigned.status_code == 200, assigned.text
        assert assigned.json()["status"] == "assigned"
        assert assigned.json()["device_id"] == device_id

        validation = await client.get(f"{BASE}/jobs/{job_id}/video/validate")
        assert validation.status_code == 200
        assert validation.json()["standard"] == "1080p50"

        await client.delete(f"{BASE}/jobs/{job_id}")

    async with db_mod.SessionLocal() as db:
        await db.execute(delete(VideoStreamSecret))
        await db.commit()


async def test_format_validation_flags_mismatch_without_converter(auth_headers: dict) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers=auth_headers
    ) as client:
        job = await client.post(f"{BASE}/jobs", json={"title": "Video formats"})
        job_id = job.json()["id"]
        batch = await client.post(
            f"{BASE}/jobs/{job_id}/graph/devices/batch",
            json=[
                {"domain": "video", "kind": "camera", "name": "Camera"},
                {"domain": "video", "kind": "switcher", "name": "ATEM"},
            ],
        )
        camera_id, switcher_id = [item["id"] for item in batch.json()]
        await client.patch(
            f"{BASE}/jobs/{job_id}/video/devices/{switcher_id}/config",
            json={"role": "switcher", "system_standard": "1080p50"},
        )
        await client.patch(
            f"{BASE}/jobs/{job_id}/video/devices/{camera_id}/config",
            json={
                "role": "camera",
                "ports": [
                    {"id": "out", "connector": "sdi", "direction": "out", "formats": ["1080p60"]}
                ],
            },
        )
        async with db_mod.SessionLocal() as db:
            camera = await db.get(GraphDevice, UUID(camera_id))
            switcher = await db.get(GraphDevice, UUID(switcher_id))
            db.add(
                ConnectionEdge(
                    job_id=camera.job_id,
                    signal="video",
                    src_device_id=camera.id,
                    src_port="out",
                    dst_device_id=switcher.id,
                    dst_port="in",
                    attributes={},
                )
            )
            await db.commit()

        result = await client.get(f"{BASE}/jobs/{job_id}/video/validate")
        assert result.status_code == 200
        assert result.json()["issues"]
        assert result.json()["issues"][0]["severity"] == "warning"
        await client.delete(f"{BASE}/jobs/{job_id}")


def test_atem_multiview_presets_from_rental_specs() -> None:
    """Rental shorthand is normalised onto real ATEM hardware presets."""
    payload = {
        "video": {
            "multiviews": [
                {"id": 1, "windows": 0, "supported_layouts": ["2x2"]},
                {"id": 2, "windows": 0, "supported_layouts": ["1+6"]},
                {"id": 3, "windows": 0, "supported_layouts": ["1+9"]},
                {"id": 4, "windows": 7, "supported_layouts": ["1+12"]},
                {"id": 5, "windows": 0, "supported_layouts": ["4x4"]},
            ]
        }
    }
    config = capabilities.from_rental(payload)
    assert config is not None
    assert [(view.layout, len(view.windows)) for view in config.multiviews] == [
        ("atem-4", 4),
        ("atem-7", 7),
        ("atem-10", 10),
        ("1+12", 7),  # an explicit window count wins over the layout default
        ("atem-16", 16),
    ]


def test_multiview_window_label_follow_flag_roundtrips() -> None:
    from app.domains.video.schemas import DeviceVideoConfig

    config = DeviceVideoConfig.model_validate(
        {
            "multiviews": [
                {
                    "id": "1",
                    "windows": [
                        {"index": 0, "source": "cam1", "label": "Cam 1", "label_follow": True},
                        {
                            "index": 1,
                            "source": "cam2",
                            "label": "Operator label",
                            "label_follow": False,
                        },
                    ],
                }
            ]
        }
    )
    dumped = config.model_dump(mode="json")
    windows = dumped["multiviews"][0]["windows"]
    assert windows[0]["label_follow"] is True
    assert windows[1]["label_follow"] is False
