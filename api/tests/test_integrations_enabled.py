"""Every signed-in user learns which integrations are on (review 2026-12-23, U1).

The web app hides Stockwire and NetBox controls while an integration is off. It used to read that
from the admin-only settings, so managers and viewers never saw those features at all.
"""

from httpx import ASGITransport, AsyncClient

from app.main import app

BASE = "/api/v1"


async def test_managers_and_viewers_see_which_integrations_are_on(auth_headers):
    from test_viewer_read_only import _user

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.put(
            f"{BASE}/settings/stockwire",
            json={"enabled": True, "base_url": "https://rental.example"},
            headers=auth_headers,
        )
        assert res.status_code == 200, res.text
        for role in ("manager", "viewer"):
            headers = await _user(f"integrations-{role}@test.local", role)
            res = await client.get(f"{BASE}/settings/integrations", headers=headers)
            assert res.status_code == 200, res.text
            assert res.json() == {"stockwire": True, "netbox": False, "gdtf_share": False}
            # the settings themselves stay admin-only
            assert (
                await client.get(f"{BASE}/settings/stockwire", headers=headers)
            ).status_code == 403
        assert (await client.get(f"{BASE}/settings/integrations")).status_code == 401
        await client.put(
            f"{BASE}/settings/stockwire", json={"enabled": False}, headers=auth_headers
        )
