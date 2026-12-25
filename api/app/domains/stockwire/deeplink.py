"""Signed deeplink tokens for the Stagewire ⇄ stockwire-rental job linking.

This mirrors stockwire-rental's ``integrations/deeplink.py`` HMAC-SHA256 scheme
so tokens validate on both sides with the shared integration API key. The token
is ``<base64url(payload)>.<base64url(hmac)>`` where ``payload`` is a compact JSON
object and the HMAC is computed over the raw payload bytes.

    { "src": "stagewire"|"stockwire", "job_id": <str>, "instance_id": <str>,
      "ts": <unix seconds>, "nonce": <random>, "ttl": <seconds> }

A token with a ``"scope"`` instead of a ``job_id`` is not a link a person opens: stockwire-rental's
server signs it to ask for something (``VENUE_LINKS_SCOPE``: the linked venues). The two kinds
must not stand in for each other, because job links travel through browsers and chats.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
import uuid

DEFAULT_TTL_SECONDS = 900

# Lets stockwire-rental read which rental venues are linked (GET /stockwire/deeplink/venues).
VENUE_LINKS_SCOPE = "venue-links"


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded)


def _normalize_secret(secret: str) -> bytes:
    return secret.encode("utf-8")


def sign_deeplink(
    secret: str,
    *,
    src: str,
    job_id: int | str,
    instance_id: str,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
) -> str:
    """Create a signed deeplink token for a job."""
    payload = {
        "src": src,
        "job_id": str(job_id),
        "instance_id": str(instance_id),
        "ts": int(time.time()),
        "nonce": uuid.uuid4().hex,
        "ttl": int(ttl_seconds),
    }
    payload_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    signature = hmac.new(_normalize_secret(secret), payload_bytes, hashlib.sha256).digest()
    return f"{_b64url_encode(payload_bytes)}.{_b64url_encode(signature)}"


def verify_deeplink(secret: str, token: str, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> dict:
    """Verify a deeplink token and return its payload.

    Raises ``ValueError`` on a malformed, tampered, or expired token.
    """
    if not token or "." not in token:
        raise ValueError("Malformed deeplink token")
    payload_b64, sig_b64 = token.split(".", 1)
    try:
        payload_bytes = _b64url_decode(payload_b64)
        provided_sig = _b64url_decode(sig_b64)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Malformed deeplink token") from exc

    expected_sig = hmac.new(_normalize_secret(secret), payload_bytes, hashlib.sha256).digest()
    if not hmac.compare_digest(expected_sig, provided_sig):
        raise ValueError("Deeplink token signature is invalid")

    try:
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Deeplink token payload is invalid") from exc

    ts = int(payload.get("ts", 0))
    ttl = int(payload.get("ttl", ttl_seconds))
    if ts <= 0 or (time.time() - ts) > ttl:
        raise ValueError("Deeplink token has expired")

    return payload


def generate_link_secret() -> str:
    """Generate a fresh random secret for a new integration instance."""
    return os.urandom(32).hex()


def peek_deeplink_instance_id(token: str) -> str | None:
    """Read ``instance_id`` from an unverified token (to locate the secret)."""
    if not token or "." not in token:
        return None
    payload_b64 = token.split(".", 1)[0]
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None
    value = payload.get("instance_id")
    return str(value).strip() if value is not None else None
