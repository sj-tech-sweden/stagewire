"""Utility-token helpers.

A sync utility authenticates with a long random value, never a user JWT: it has no
Stagewire write access and cannot read jobs on its own. It only receives what a
logged-in user explicitly pushes to it. We reuse the API-key hashing primitives
(peppered PBKDF2) so no new environment variable is needed; the lookup hash allows
an indexed query while the verification hash is compared in constant time.
"""

from app.domains.auth.security import (
    generate_refresh_token,
    hash_api_key,
    hash_api_key_lookup,
    verify_api_key_hash,
)


def generate_utility_token() -> str:
    return generate_refresh_token()


def hash_for_lookup(raw: str) -> str:
    return hash_api_key_lookup(raw)


def hash_for_verification(raw: str) -> str:
    return hash_api_key(raw)


def verify_token_hash(raw: str, stored_hash: str) -> bool:
    return verify_api_key_hash(raw, stored_hash)
