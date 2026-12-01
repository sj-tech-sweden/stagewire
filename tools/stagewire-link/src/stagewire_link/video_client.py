"""Thin, authenticated client for hyperdeck-tools' Stagewire integration API.

The API is read-mostly: discovery/state/streaming-profiles/labels are GETs, and
only streaming profiles and the passive label hand-off are written. Every call
uses the locally configured bearer token; that token and any stream key in a
request body are never logged or included in an exception message.
"""

from __future__ import annotations

import httpx

API_PREFIX = "/api/integration/stagewire"


class VideoClientError(RuntimeError):
    """A hyperdeck-tools request failed.

    The message deliberately carries only the method, path and status code: a
    response body can echo a stream key, and the caller must never log it.
    """


class VideoClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/") + API_PREFIX
        self._headers = {"Authorization": f"Bearer {token}"}
        # A caller-supplied client is used for tests (MockTransport) and is
        # closed here as well, matching MixingStationClient's contract.
        self._client = client or httpx.AsyncClient(timeout=5.0)

    async def __aenter__(self) -> "VideoClient":
        return self

    async def __aexit__(self, *args) -> None:
        await self._client.aclose()

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    async def _request(
        self, method: str, path: str, *, body: dict | None = None, missing_ok: bool = False
    ) -> dict | None:
        try:
            response = await self._client.request(
                method, self._url(path), headers=self._headers, json=body
            )
        except httpx.HTTPError as exc:
            # No request content here: it can contain a plaintext stream key.
            raise VideoClientError(f"{method} {path}: {type(exc).__name__}") from exc
        if missing_ok and response.status_code == 404:
            # Older hyperdeck-tools builds do not expose GET /sync/labels.
            return None
        if response.status_code >= 400:
            raise VideoClientError(f"{method} {path}: HTTP {response.status_code}")
        try:
            data = response.json()
        except ValueError as exc:
            raise VideoClientError(f"{method} {path}: invalid JSON response") from exc
        return data if isinstance(data, dict) else {"data": data}

    async def discovery(self) -> list[dict]:
        data = await self._request("GET", "/discovery")
        return list((data or {}).get("devices") or [])

    async def state(self) -> list[dict]:
        data = await self._request("GET", "/state")
        return list((data or {}).get("devices") or [])

    async def streaming_profiles(self) -> list[dict]:
        """Return redacted profiles: secrets are booleans, never raw keys."""
        data = await self._request("GET", "/streaming-profiles")
        return list((data or {}).get("profiles") or [])

    async def put_streaming_profile(self, slot: int, body: dict) -> dict:
        """Create/partially update the profile at a zero-based positional index."""
        # The slot is a positional index, not a profile name: reject anything
        # else before it can become part of the URL.
        if isinstance(slot, bool) or not isinstance(slot, int) or slot < 0:
            raise ValueError("streaming profile slot must be a non-negative integer")
        data = await self._request("PUT", f"/streaming-profiles/{slot}", body=body)
        return data or {}

    async def sync_labels(self, labels: list[dict]) -> dict:
        return await self._request("POST", "/sync/labels", body={"labels": labels}) or {}

    async def labels(self) -> list[dict]:
        """Read back observed labels; a 404 means 'no labels yet'."""
        data = await self._request("GET", "/sync/labels", missing_ok=True)
        return list((data or {}).get("labels") or [])
