"""Encrypted-at-rest storage for the Mixing Station API write password.

The key is derived from the existing JWT secret, the same approach used by the
NetBox and Stockwire integration settings, so no extra environment variable is
needed. The plaintext only leaves this module when a settings snapshot is sent
to the utility over its authenticated WebSocket.
"""

import base64
import hashlib

from cryptography.fernet import Fernet

from app.core.config import get_settings


def _fernet() -> Fernet:
    secret = get_settings().jwt_secret_key.encode("utf-8")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret).digest()))


def encrypt(value: str | None) -> str:
    if not value:
        return ""
    return _fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt(token: str | None) -> str:
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except Exception:
        return ""
