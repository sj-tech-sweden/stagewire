"""OIDC sign-in end to end against a fake IdP: state cookie, nonce and PKCE (release review)."""

import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlparse

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from jwt.algorithms import RSAAlgorithm

from app.domains.auth import router as auth_router
from app.domains.auth import sso
from app.domains.auth.sso import SSORuntimeConfig
from app.main import app

BASE = "/api/v1"
ISSUER = "https://idp.example.test"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
JWK = {**json.loads(RSAAlgorithm.to_jwk(KEY.public_key())), "kid": "k1"}


def _config() -> SSORuntimeConfig:
    return SSORuntimeConfig(
        enabled=True,
        auto_create_users=True,
        sync_roles_on_login=False,
        default_role="viewer",
        group_role_map={},
        oidc_providers={
            "idp": {
                "issuer": ISSUER,
                "client_id": "stagewire",
                "client_secret": "s3cret",
                "authorization_endpoint": f"{ISSUER}/authorize",
                "token_endpoint": f"{ISSUER}/token",
                "jwks_uri": f"{ISSUER}/jwks",
                "allow_auto_create": True,
            }
        },
        saml_providers={},
    )


class _FakeIdP:
    """Stands in for httpx.AsyncClient inside sso.exchange_oidc_code."""

    token_posts: list[dict] = []
    nonce: str | None = None

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, url, data=None, headers=None):
        _FakeIdP.token_posts.append(dict(data))
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": "stagewire",
            "sub": "idp-user-1",
            "email": "oidc-person@test.local",
            "name": "OIDC Person",
            "iat": now,
            "exp": now + 300,
        }
        if _FakeIdP.nonce is not None:
            claims["nonce"] = _FakeIdP.nonce
        token = jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": "k1"})
        return _Resp({"id_token": token, "access_token": "x", "token_type": "Bearer"})

    async def get(self, url, headers=None):
        return _Resp({"keys": [JWK]})


class _Resp:
    def __init__(self, body):
        self._body = body

    def raise_for_status(self):
        return None

    def json(self):
        return self._body


async def _authorize(client):
    res = await client.get(
        f"{BASE}/auth/sso/oidc/authorize/idp",
        params={"redirect_uri": "https://app.test/login"},
        follow_redirects=False,
    )
    assert res.status_code == 303, res.text
    return res, parse_qs(urlparse(res.headers["location"]).query)


async def test_oidc_login_binds_state_to_the_browser_and_checks_nonce_and_pkce(monkeypatch):
    async def fake_config(db):
        return _config()

    monkeypatch.setattr(auth_router, "load_sso_config", fake_config)
    monkeypatch.setattr(sso.httpx, "AsyncClient", _FakeIdP)
    _FakeIdP.token_posts = []

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res, params = await _authorize(client)
        # The state cookie is really set now (it was dropped before), plus nonce and PKCE S256.
        assert "oidc_state=" in res.headers.get("set-cookie", "")
        state = params["state"][0]
        nonce = params["nonce"][0]
        challenge = params["code_challenge"][0]
        assert params["code_challenge_method"] == ["S256"]

        _FakeIdP.nonce = nonce
        body = {
            "provider": "idp",
            "code": "abc",
            "state": state,
            "redirect_uri": "https://app.test/login",
        }
        ok = await client.post(f"{BASE}/auth/sso/oidc/exchange", json=body)
        assert ok.status_code == 200, ok.text
        assert ok.json()["access_token"]
        verifier = _FakeIdP.token_posts[-1]["code_verifier"]
        digest = hashlib.sha256(verifier.encode()).digest()
        assert base64.urlsafe_b64encode(digest).decode().rstrip("=") == challenge

    # Another browser (no state cookie) cannot finish a login it did not start.
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as other:
        refused = await other.post(f"{BASE}/auth/sso/oidc/exchange", json=body)
        assert refused.status_code == 403

    # An id_token without this login's nonce is refused.
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        _res, params = await _authorize(client)
        _FakeIdP.nonce = "someone-elses-nonce"
        body["state"] = params["state"][0]
        replay = await client.post(f"{BASE}/auth/sso/oidc/exchange", json=body)
        assert replay.status_code == 401
        assert "nonce" in replay.json()["detail"]
        _FakeIdP.nonce = None
        _res, params = await _authorize(client)
        body["state"] = params["state"][0]
        missing = await client.post(f"{BASE}/auth/sso/oidc/exchange", json=body)
        assert missing.status_code == 401
