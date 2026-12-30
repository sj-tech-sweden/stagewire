"""Where an account is signed in, and signing those places out (auth/sessions.py; review of
2026-12-30).

One test walks the whole way, since every step needs the sign-ins before it: two browsers and a
program sign in, each is one line however often it refreshes, one is signed out (its refresh and its
access token stop at once, the others go on), sign out everywhere else keeps this one, and sign-out
ends the device's access token too. A second test covers the per-address cap on device codes."""

from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.main import app

BASE = "/api/v1/auth"
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0"
SAFARI = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
)
LOGIN = {"email": "admin@test.local", "password": "adminpass"}


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _bearer(token: dict) -> dict:
    return {"Authorization": f"Bearer {token['access_token']}"}


async def _sign_in(client: AsyncClient, agent: str) -> dict:
    answer = await client.post(f"{BASE}/login", json=LOGIN, headers={"user-agent": agent})
    assert answer.status_code == 200, answer.text
    return answer.json()


async def test_signed_in_devices_can_be_seen_and_signed_out(auth_headers) -> None:
    async with _client() as laptop, _client() as phone, _client() as console:
        mine = await _sign_in(laptop, FIREFOX)
        theirs = await _sign_in(phone, SAFARI)
        # a program connects with a code (auth/devices.py) and is listed by the name it asked with
        asked = await console.post(f"{BASE}/devices/start", json={"name": "Stagewire Console"})
        code = asked.json()
        allowed = await laptop.post(
            f"{BASE}/devices/{code['user_code']}/allow", headers=_bearer(mine)
        )
        assert allowed.status_code == 204
        program = await console.post(
            f"{BASE}/devices/collect", json={"device_code": code["device_code"]}
        )
        program = program.json()

        # refreshing replaces the token but stays the same device
        refreshed = await phone.post(f"{BASE}/refresh")
        assert refreshed.status_code == 200, refreshed.text
        theirs = refreshed.json()

        listed = (await laptop.get(f"{BASE}/sessions", headers=_bearer(mine))).json()
        names = sorted(row["name"] for row in listed)
        assert names == ["Firefox on Windows", "Safari on iPhone", "Stagewire Console"]
        assert [row["name"] for row in listed if row["current"]] == ["Firefox on Windows"]
        phone_row = next(row for row in listed if row["name"] == "Safari on iPhone")

        # Sign the phone out: it can't refresh, and its access token is refused now rather than
        # when it runs out. Everything else goes on.
        gone = await laptop.delete(f"{BASE}/sessions/{phone_row['id']}", headers=_bearer(mine))
        assert gone.status_code == 204
        refused = await phone.get(f"{BASE}/me", headers=_bearer(theirs))
        assert refused.status_code == 401
        assert refused.json()["detail"] == "This device was signed out"
        assert (await phone.post(f"{BASE}/refresh")).status_code == 401
        assert (await laptop.get(f"{BASE}/me", headers=_bearer(mine))).status_code == 200
        assert (await console.get(f"{BASE}/me", headers=_bearer(program))).status_code == 200
        # only one's own devices
        again = await laptop.delete(f"{BASE}/sessions/{phone_row['id']}", headers=_bearer(mine))
        assert again.status_code == 404

        # everywhere else: the program goes, this browser stays
        others = await laptop.post(f"{BASE}/sessions/sign-out-others", headers=_bearer(mine))
        assert others.status_code == 204
        assert (await console.get(f"{BASE}/me", headers=_bearer(program))).status_code == 401
        left = (await laptop.get(f"{BASE}/sessions", headers=_bearer(mine))).json()
        assert [row["name"] for row in left] == ["Firefox on Windows"]

        # signing out ends this device's access token too
        assert (await laptop.post(f"{BASE}/logout")).status_code == 204
        assert (await laptop.get(f"{BASE}/me", headers=_bearer(mine))).status_code == 401


async def test_one_address_can_ask_only_for_so_many_codes(auth_headers, monkeypatch) -> None:
    from app.domains.auth import devices

    monkeypatch.setattr(get_settings(), "login_limit_per_address", True)
    monkeypatch.setattr(devices, "MAX_PER_ADDRESS", 3)
    async with _client() as client:
        for _ in range(3):
            ok = await client.post(f"{BASE}/devices/start", json={"name": "Console"})
            assert ok.status_code == 200, ok.text
        refused = await client.post(f"{BASE}/devices/start", json={"name": "Console"})
        assert refused.status_code == 429
        assert refused.headers["retry-after"] == str(devices.VALID_SECONDS)
