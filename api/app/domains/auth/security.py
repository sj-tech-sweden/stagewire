import base64
import hashlib
import os
import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.core.config import get_settings

settings = get_settings()


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def compute_refresh_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _get_password_pepper_bytes() -> bytes:
    pepper = os.getenv("PASSWORD_PEPPER")
    if pepper:
        return pepper.encode("utf-8")
    if settings.app_env.lower() in {"development", "test"}:
        return b"stagewire-default-password-pepper"
    raise RuntimeError("PASSWORD_PEPPER must be set outside development/test environments")


def _long_password_key(pw: bytes) -> bytes:
    """bcrypt reads at most 72 bytes (bcrypt 5 refuses more), so a longer password is first
    stretched to 32 bytes with PBKDF2 and the pepper. The key is base64-encoded because bcrypt stops
    at a NUL byte, which a raw key can contain."""
    return base64.b64encode(
        hashlib.pbkdf2_hmac("sha256", pw, _get_password_pepper_bytes(), 310_000, dklen=32)
    )


def hash_password(password: str) -> str:
    pw = password.encode("utf-8")
    if len(pw) > 72:
        pw = _long_password_key(pw)
    return bcrypt.hashpw(pw, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """Check ``plain`` the same way ``hash_password`` stored it.

    A password over 72 bytes must go through the same PBKDF2 step as when it was hashed: before
    2026-12-23 only the hashing did that, so such a password could be set but never signed in with.
    Hashes from then (the raw, un-encoded key) are still accepted, so nobody is locked out.
    """
    pw = plain.encode("utf-8")
    stored = hashed.encode("utf-8")
    candidates = [pw]
    if len(pw) > 72:
        key = _long_password_key(pw)
        candidates = [key, base64.b64decode(key)]
    for candidate in candidates:
        try:
            if bcrypt.checkpw(candidate, stored):
                return True
        except Exception:  # noqa: BLE001 - a malformed hash or input is simply "no match"
            continue
    return False


def create_access_token(user_id: int, email: str, role: str, sid: str | None = None) -> str:
    """``sid``: the refresh session family it was made for, so signing that device out refuses
    this token too (auth/sessions.py)."""
    expire = datetime.now(UTC) + timedelta(minutes=settings.jwt_access_expire_minutes)
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "exp": expire,
        "iat": datetime.now(UTC),
    }
    if sid:
        payload["sid"] = sid
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])


def create_share_token(
    job_id: str | int,
    *,
    ttl_minutes: int | None = None,
    locale: str | None = None,
    can_bind_assets: bool = False,
    jti: str | None = None,
) -> str:
    """Mint a job-scoped, login-free share token for the day-of-show crew view.

    The token carries the job id and a ``view`` scope. Asset assignment is an explicit,
    optional capability; when present it still permits writes only to that job's asset links.
    A logged-in user mints it; a crew member then opens the mobile view with it and no session.

    ``locale`` (e.g. ``"en"`` / ``"sv"``) is embedded so the crew link itself carries
    the language the creator was using — a crew member opening the link sees the UI in
    that language even on a phone whose browser defaults to something else. Unknown or
    missing locales are dropped so the view falls back to its own default.

    ``jti`` names the ``share_links`` row that makes the link revocable (``share.service``).
    """
    if ttl_minutes is None:
        ttl_minutes = settings.share_token_ttl_minutes
    payload: dict = {
        "job_id": str(job_id),
        "scope": "view",
        "iat": datetime.now(UTC),
    }
    if jti:
        payload["jti"] = jti
    if can_bind_assets:
        payload["can_bind_assets"] = True
    normalized_locale = _normalize_share_locale(locale)
    if normalized_locale:
        payload["locale"] = normalized_locale
    if ttl_minutes and ttl_minutes > 0:
        payload["exp"] = datetime.now(UTC) + timedelta(minutes=ttl_minutes)
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def _normalize_share_locale(locale: str | None) -> str | None:
    """Accept only the app's supported display locales ('en', 'sv'); ignore the rest."""
    if not locale:
        return None
    base = str(locale).strip().lower().split("-")[0].split("_")[0]
    return base if base in {"en", "sv"} else None


def verify_share_token(token: str) -> dict:
    """Validate a share token; returns its claims or raises ``ValueError``."""
    try:
        claims = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as exc:  # expired / tampered / malformed
        raise ValueError("Invalid or expired share token") from exc
    if claims.get("scope") != "view":
        raise ValueError("Share token is not view-scoped")
    if "job_id" not in claims:
        raise ValueError("Share token is missing its job id")
    return claims


def _get_api_key_pepper() -> str:
    pepper = os.getenv("API_KEY_PEPPER")
    if pepper:
        return pepper
    if settings.app_env.lower() in {"development", "test"}:
        return "stagewire-default-api-key-pepper"
    raise RuntimeError("API_KEY_PEPPER must be set outside development/test environments")


def hash_api_key(raw: str) -> str:
    pepper = _get_api_key_pepper()
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", f"{raw}{pepper}".encode(), salt, 310_000)
    return f"pbkdf2_sha256$310000${salt.hex()}${dk.hex()}"


def hash_api_key_lookup(raw: str) -> str:
    pepper = _get_api_key_pepper()
    dk = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), pepper.encode("utf-8"), 1)
    return dk.hex()


def verify_api_key_hash(raw: str, stored_hash: str) -> bool:
    try:
        parts = stored_hash.split("$")
        if len(parts) != 4:
            return False
        algorithm, iterations_raw, salt_hex, expected_hex = parts
        if algorithm != "pbkdf2_sha256":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
        dk = hashlib.pbkdf2_hmac(
            "sha256", f"{raw}{_get_api_key_pepper()}".encode(), salt, int(iterations_raw)
        )
        return secrets.compare_digest(dk, expected)
    except (TypeError, ValueError):
        return False
