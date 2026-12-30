"""The API reads no request body past its limit (core/body_limit.py, review 2026-12-30): JSON up
to MAX_REQUEST_BYTES, also on the routes that need no sign-in; uploads and the routes that stream
their own body up to MAX_FIXTURE_IMPORT_BYTES."""

from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.main import app

BASE = "/api/v1"


async def test_bodies_past_the_limit_are_refused(auth_headers) -> None:
    limit = get_settings().max_request_bytes
    big = b"x" * (limit + 1)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:
        # no sign-in needed, and it is refused all the same, also when sent as a form
        login = await api.post(
            f"{BASE}/auth/login", content=big, headers={"content-type": "application/json"}
        )
        assert login.status_code == 413, login.text
        assert login.json() == {"detail": "The request is too large"}
        form = await api.post(f"{BASE}/auth/login", files={"file": ("a.bin", big)})
        assert form.status_code == 413

        # a body sent in parts, with no length declared up front
        async def parts():
            for _ in range(limit // 65536 + 2):
                yield b"x" * 65536

        streamed = await api.post(
            f"{BASE}/auth/login", content=parts(), headers={"content-type": "application/json"}
        )
        assert streamed.status_code == 413
        # an ordinary sign-in still works
        ok = await api.post(f"{BASE}/auth/login", json={"email": "a@b.c", "password": "nope"})
        assert ok.status_code == 401

        job_id = (
            await api.post(f"{BASE}/jobs", json={"title": "Body limit"}, headers=auth_headers)
        ).json()["id"]
        # An upload may be bigger: the fixture import reads it (and finds a cell longer than any
        # CSV reader takes, which is a 422 now and was a 500)
        upload = await api.post(
            f"{BASE}/jobs/{job_id}/fixtures/import",
            files={"file": ("rig.csv", b"name\n" + big)},
            headers=auth_headers,
        )
        assert upload.status_code == 422, upload.text
        # and so may a lighting recording, which streams and checks its own body
        recording = await api.post(
            f"{BASE}/jobs/{job_id}/lighting/recordings",
            content=b'{"name": "' + big + b'"}',
            headers={**auth_headers, "content-type": "application/json"},
        )
        assert recording.status_code == 422, recording.text
