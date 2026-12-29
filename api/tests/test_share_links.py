"""Share links can be listed and revoked (wider-release review): each new token names a row."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.domains.auth.security import create_share_token
from app.domains.share.models import ShareLinkReset
from app.main import app

BASE = "/api/v1"


async def _job(client, headers):
    resp = await client.post(f"{BASE}/jobs", json={"title": "Links"}, headers=headers)
    assert resp.status_code < 300, resp.text
    return resp.json()["id"]


async def _view(client, job_id, token):
    return await client.get(f"{BASE}/jobs/{job_id}/mobile-view", params={"token": token})


async def test_a_revoked_link_stops_working_and_leaves_the_list(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id = await _job(client, auth_headers)
        first = (await client.post(f"{BASE}/jobs/{job_id}/share", headers=auth_headers)).json()
        second = (await client.post(f"{BASE}/jobs/{job_id}/share", headers=auth_headers)).json()

        listed = (
            await client.get(f"{BASE}/jobs/{job_id}/share-links", headers=auth_headers)
        ).json()
        assert [item["id"] for item in listed["items"]] == [second["id"], first["id"]]
        assert listed["items"][0]["created_by"] == "Admin User"
        assert listed["items"][0]["can_revoke"] is True

        res = await client.delete(
            f"{BASE}/jobs/{job_id}/share-links/{first['id']}", headers=auth_headers
        )
        assert res.status_code == 204
        assert (await _view(client, job_id, first["token"])).status_code == 401
        crew = await client.get(
            f"{BASE}/jobs/{job_id}/crew-sheets", params={"token": first["token"]}
        )
        assert crew.status_code == 401
        assert (await _view(client, job_id, second["token"])).status_code == 200

        listed = (
            await client.get(f"{BASE}/jobs/{job_id}/share-links", headers=auth_headers)
        ).json()
        assert [item["id"] for item in listed["items"]] == [second["id"]]


async def test_revoke_all_also_stops_old_links_without_a_row(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id = await _job(client, auth_headers)
        other_job = await _job(client, auth_headers)
        # A link minted before links were stored carries no jti.
        old = create_share_token(job_id, ttl_minutes=0)
        old_other = create_share_token(other_job, ttl_minutes=0)
        new = (await client.post(f"{BASE}/jobs/{job_id}/share", headers=auth_headers)).json()
        assert (await _view(client, job_id, old)).status_code == 200

        res = await client.post(
            f"{BASE}/jobs/{job_id}/share-links/revoke-all", headers=auth_headers
        )
        assert res.status_code == 200, res.text
        assert res.json() == {"revoked": 1}
        assert (await _view(client, job_id, old)).status_code == 401
        assert (await _view(client, job_id, new["token"])).status_code == 401
        # Other jobs are untouched, and links made afterwards work.
        assert (await _view(client, other_job, old_other)).status_code == 200
        fresh = (await client.post(f"{BASE}/jobs/{job_id}/share", headers=auth_headers)).json()
        assert (await _view(client, job_id, fresh["token"])).status_code == 200


async def test_old_link_issued_after_a_reset_still_works(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id = await _job(client, auth_headers)
        async with db_mod.SessionLocal() as db:
            db.add(
                ShareLinkReset(
                    job_id=UUID(job_id),
                    revoked_before=datetime.now(UTC) - timedelta(hours=1),
                )
            )
            await db.commit()
        assert (await _view(client, job_id, create_share_token(job_id))).status_code == 200


async def test_viewers_share_expiring_links_and_revoke_only_their_own(auth_headers):
    from test_viewer_read_only import _user

    viewer = await _user("links-viewer@test.local", "viewer")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id = await _job(client, auth_headers)
        never = await client.post(
            f"{BASE}/jobs/{job_id}/share", params={"ttl_minutes": 0}, headers=viewer
        )
        assert never.status_code == 403
        mine = await client.post(
            f"{BASE}/jobs/{job_id}/share", params={"ttl_minutes": 60}, headers=viewer
        )
        assert mine.status_code == 200, mine.text
        theirs = (await client.post(f"{BASE}/jobs/{job_id}/share", headers=auth_headers)).json()

        items = (await client.get(f"{BASE}/jobs/{job_id}/share-links", headers=viewer)).json()[
            "items"
        ]
        by_id = {item["id"]: item for item in items}
        assert by_id[mine.json()["id"]]["can_revoke"] is True
        assert by_id[theirs["id"]]["can_revoke"] is False

        res = await client.delete(
            f"{BASE}/jobs/{job_id}/share-links/{theirs['id']}", headers=viewer
        )
        assert res.status_code == 403
        res = await client.post(f"{BASE}/jobs/{job_id}/share-links/revoke-all", headers=viewer)
        assert res.status_code == 403
        res = await client.delete(
            f"{BASE}/jobs/{job_id}/share-links/{mine.json()['id']}", headers=viewer
        )
        assert res.status_code == 204
        assert (await _view(client, job_id, mine.json()["token"])).status_code == 401


async def test_a_viewer_cannot_print_a_never_expiring_link_on_box_labels(auth_headers):
    """The label QR is a share link like any other, so the Share dialog's viewer rule holds."""
    from test_viewer_read_only import _user

    viewer = await _user("labels-viewer@test.local", "viewer")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id = await _job(client, auth_headers)
        res = await client.post(
            f"{BASE}/reports/jobs/{job_id}/labels/links",
            json={"device_ids": [str(UUID(int=1))], "ttl_minutes": 0},
            headers=viewer,
        )
        assert res.status_code == 403
        assert "never expires" in res.json()["detail"]
