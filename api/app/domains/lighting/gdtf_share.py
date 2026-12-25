"""GDTF Share (gdtf-share.com) with the organisation's own account.

GDTF Share's terms forbid redistributing its files, so Stagewire never ships them: an admin enters
the organisation's own GDTF Share login (Settings), and this API signs in with it to list and
download fixtures when an editor fills a fixture type's modes from one. Only what the fixture
library keeps (mode names, channel counts and the 3D view layout) is stored; the .gdtf file is read
and dropped.

Following GDTF Share's API rules (https://github.com/mvrdevelopment/tools, GDTF Share API.md):
- the session cookie lasts two hours of inactivity, so it is kept (shared by every worker, in
  Valkey) for a little less than that and a 401 signs in again;
- the fixture list is cached for 120 minutes, their recommended refresh (never more than 24 h);
- every listed file is labelled with its ``uploader`` (manufacturer or user), and a search matches
  the fixture name as well as the maker;
- "Powered by GDTF" is shown wherever its files are used (the web app's library search, the docs).
"""

from __future__ import annotations

import json
import logging

import httpx
from sqlalchemy import select

from app.domains.auth.models import AppSetting
from app.domains.stockwire.config import _decrypt, _encrypt

logger = logging.getLogger("stagewire.gdtf_share")

BASE_URL = "https://gdtf-share.com/apis/public"
SETTINGS_KEY = "gdtf_share_integration"
SESSION_KEY = "stagewire:gdtf-share:session"
LIST_KEY = "stagewire:gdtf-share:list"
REFUSED_KEY = "stagewire:gdtf-share:refused"
# After GDTF Share refuses the login, it is not tried again for this long: every search (viewers'
# too) would otherwise send the wrong password again, which could get the account locked.
REFUSED_TTL_S = 10 * 60
SESSION_TTL_S = 100 * 60  # the cookie lives 2 h after the last use
LIST_TTL_S = 120 * 60
MAX_DOWNLOAD_BYTES = 200 * 1024 * 1024
TIMEOUT = httpx.Timeout(30.0, connect=10.0)


class GdtfShareError(Exception):
    """GDTF Share said no or could not be reached; the message is safe to show an editor."""

    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


# --- settings ----------------------------------------------------------------------------------


async def _raw(db) -> dict:
    row = (
        await db.execute(select(AppSetting).where(AppSetting.key == SETTINGS_KEY))
    ).scalar_one_or_none()
    if row is None or not row.value:
        return {}
    try:
        value = json.loads(row.value)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


async def load_config(db) -> dict:
    stored = await _raw(db)
    enc = stored.get("password_enc")
    return {
        "enabled": bool(stored.get("enabled")),
        "user": stored.get("user") or "",
        "password": _decrypt(enc) if enc else None,
    }


async def save_config(db, *, enabled: bool, user: str, password: str | None) -> dict:
    existing = await load_config(db)
    secret = password if password not in (None, "") else existing["password"]
    payload = {
        "enabled": bool(enabled),
        "user": (user or "").strip(),
        "password_enc": _encrypt(secret) if secret else "",
    }
    row = (
        await db.execute(select(AppSetting).where(AppSetting.key == SETTINGS_KEY))
    ).scalar_one_or_none()
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=json.dumps(payload)))
    else:
        row.value = json.dumps(payload)
    await db.commit()
    # a new login or a switched-off integration must not reuse the old session or list
    await _cache().cache_delete(SESSION_KEY)
    await _cache().cache_delete(LIST_KEY)
    await _cache().cache_delete(REFUSED_KEY)
    return await load_config(db)


# --- client ------------------------------------------------------------------------------------


def _cache():
    from app.domains.audio.ws import realtime_bus

    return realtime_bus


def _client(**kwargs) -> httpx.AsyncClient:
    """The HTTP client (tests replace it with one on a MockTransport)."""
    return httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True, **kwargs)


async def _login(config: dict) -> str:
    if not config["user"] or not config["password"]:
        raise GdtfShareError("Enter the organisation's GDTF Share login in Settings first", 409)
    if await _cache().cache_get(REFUSED_KEY):
        raise GdtfShareError(
            "GDTF Share refused the login a moment ago: "
            "check the user name and password in Settings",
            502,
        )
    try:
        async with _client() as client:
            response = await client.post(
                f"{BASE_URL}/login.php",
                json={"user": config["user"], "password": config["password"]},
            )
    except httpx.HTTPError as exc:
        raise GdtfShareError("GDTF Share could not be reached") from exc
    body = _json(response)
    if response.status_code in (400, 401, 403) or (
        response.status_code == 200 and not body.get("result")
    ):
        await _cache().cache_set(REFUSED_KEY, "1", REFUSED_TTL_S)
    if response.status_code != 200 or not body.get("result"):
        raise GdtfShareError(
            "GDTF Share refused the login: check the user name and password in Settings", 502
        )
    cookie = "; ".join(f"{k}={v}" for k, v in response.cookies.items())
    if not cookie:
        raise GdtfShareError("GDTF Share gave no session")
    await _cache().cache_set(SESSION_KEY, cookie, SESSION_TTL_S)
    return cookie


def _json(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


async def _get(config: dict, path: str, params: dict | None = None) -> httpx.Response:
    """GET with the shared session, signing in (again) when there is none or it ran out."""
    cookie = await _cache().cache_get(SESSION_KEY) or await _login(config)
    for attempt in range(2):
        try:
            async with _client(headers={"Cookie": cookie}) as client:
                response = await client.get(f"{BASE_URL}/{path}", params=params)
        except httpx.HTTPError as exc:
            raise GdtfShareError("GDTF Share could not be reached") from exc
        if response.status_code != 401 or attempt:
            break
        cookie = await _login(config)
    if response.status_code == 401:
        raise GdtfShareError("GDTF Share refused the session", 502)
    await _cache().cache_set(SESSION_KEY, cookie, SESSION_TTL_S)
    return response


async def fixture_list(config: dict) -> list[dict]:
    """Every revision GDTF Share lists, cached for LIST_TTL_S (shared by every worker)."""
    cached = await _cache().cache_get(LIST_KEY)
    if cached:
        try:
            return json.loads(cached)
        except ValueError:
            pass
    response = await _get(config, "getList.php")
    body = _json(response)
    if (
        response.status_code != 200
        or not body.get("result")
        or not isinstance(body.get("list"), list)
    ):
        raise GdtfShareError("GDTF Share did not send its fixture list")
    keep = (
        "rid",
        "fixture",
        "manufacturer",
        "revision",
        "uploader",
        "lastModified",
        "modes",
        "version",
    )
    rows = [
        {k: item.get(k) for k in keep}
        for item in body["list"]
        if isinstance(item, dict) and item.get("rid")
    ]
    await _cache().cache_set(LIST_KEY, json.dumps(rows), LIST_TTL_S)
    return rows


def search(rows: list[dict], query: str, limit: int = 30) -> list[dict]:
    """Rows whose maker or fixture name contain every word of ``query``; newest revision first."""
    words = [w for w in query.lower().split() if w]
    hits = [
        r
        for r in rows
        if all(
            w in f"{r.get('manufacturer') or ''} {r.get('fixture') or ''}".lower() for w in words
        )
    ]
    hits.sort(
        key=lambda r: (
            str(r.get("manufacturer") or "").lower(),
            str(r.get("fixture") or "").lower(),
            -int(r.get("lastModified") or 0),
        )
    )
    out = []
    for r in hits[:limit]:
        out.append(
            {
                "rid": int(r["rid"]),
                "manufacturer": r.get("manufacturer") or "",
                "fixture": r.get("fixture") or "",
                "revision": r.get("revision") or "",
                # GDTF Share's rule: say who uploaded it (a maker's own file, or a user's)
                "uploader": "manufacturer"
                if str(r.get("uploader") or "").lower().startswith("manuf")
                else "user",
                "modes": [
                    {"name": m.get("name"), "footprint": m.get("dmxfootprint")}
                    for m in (r.get("modes") or [])
                    if isinstance(m, dict)
                ],
            }
        )
    return out


async def download(config: dict, rid: int) -> bytes:
    """One revision's .gdtf, streamed so a file past MAX_DOWNLOAD_BYTES is dropped, not held."""
    cookie = await _cache().cache_get(SESSION_KEY) or await _login(config)
    for attempt in range(2):
        try:
            async with _client(headers={"Cookie": cookie}) as client:
                async with client.stream(
                    "GET", f"{BASE_URL}/downloadFile.php", params={"rid": rid}
                ) as response:
                    if response.status_code == 401 and not attempt:
                        cookie = await _login(config)
                        continue
                    kind = response.headers.get("content-type", "")
                    if response.status_code != 200 or kind.startswith("application/json"):
                        raise GdtfShareError(
                            "GDTF Share did not send that fixture",
                            404 if response.status_code in (400, 404) else 502,
                        )
                    chunks, size = [], 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > MAX_DOWNLOAD_BYTES:
                            raise GdtfShareError("That GDTF file is too large to read", 413)
                        chunks.append(chunk)
        except httpx.HTTPError as exc:
            raise GdtfShareError("GDTF Share could not be reached") from exc
        await _cache().cache_set(SESSION_KEY, cookie, SESSION_TTL_S)
        return b"".join(chunks)
    raise GdtfShareError("GDTF Share refused the session")
