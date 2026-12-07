"""Thin REST client for FreeShow's public API (issue #195).

FreeShow exposes a flat, POST-based API on ``localhost:5505`` (also :5506).
That port speaks Socket.IO/Engine.IO, so a raw ``websockets`` client cannot be
used -- every call here is an ``httpx`` POST of a JSON body shaped
``{"action": ACTION_ID, ...data}`` (the action and its data share the TOP level,
there is no nested ``data`` envelope).

Getters (action ids starting with ``get_``) echo the request and add a ``data``
field, so the useful payload is ``resp.json().get("data")``. Writes -- and
unknown action ids -- answer ``204 No Content`` with no body to read.

The optional bearer key is sent in the Authorization header and is NEVER echoed
in an exception message: a 401 body, a URL or an httpx error could otherwise
carry it into Link's logs or a ``freeshow.status`` payload.
"""

from __future__ import annotations

from typing import Any

import httpx


class FreeShowError(RuntimeError):
    """A FreeShow request failed (unreachable, HTTP error or bad JSON reply).

    Messages carry only the action and a status/exception type. The API key and
    any response body are deliberately omitted so a secret can never leak.
    """


class FreeShowClient:
    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._headers = {"Content-Type": "application/json"}
        if api_key:
            self._headers["Authorization"] = f"Bearer {api_key}"
        # A caller-supplied client is used by tests (MockTransport); it is closed
        # here too, matching VideoClient/OntimeClient's async-context contract.
        self._client = client or httpx.AsyncClient(timeout=5.0)

    async def __aenter__(self) -> "FreeShowClient":
        return self

    async def __aexit__(self, *args) -> None:
        await self._client.aclose()

    async def call(self, action: str, **data: Any) -> Any:
        """POST one action and return the getter's ``data`` (or ``None``).

        ``**data`` is spread next to ``action`` (flat body). Non-2xx replies --
        notably ``401`` when the key is wrong -- and transport/JSON failures raise
        :class:`FreeShowError` whose message never contains the key.
        """
        body: dict[str, Any] = {"action": action, **data}
        try:
            response = await self._client.post(
                f"{self.base_url}/", headers=self._headers, json=body
            )
        except httpx.HTTPError as exc:
            # Only the exception type: httpx messages can include request URLs,
            # and we never want to risk carrying the configured key along.
            raise FreeShowError(f"POST {action}: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise FreeShowError(f"POST {action}: HTTP {response.status_code}")
        if not action.startswith("get_"):
            # Writes, unknown ids and a missing action all answer 204 with no
            # body; there is intentionally nothing to read back.
            return None
        if response.status_code == 204 or not response.content:
            return None
        try:
            payload = response.json()
        except ValueError as exc:
            raise FreeShowError(f"POST {action}: invalid JSON response") from exc
        if not isinstance(payload, dict):
            return None
        return payload.get("data")

    # --- getters -----------------------------------------------------------------------------

    async def health(self) -> list:
        """Side-effect-free reachability probe: ``get_variables`` returns an array."""
        data = await self.call("get_variables")
        return data if isinstance(data, list) else []

    async def variables(self) -> list:
        """The variables array from ``get_variables``."""
        data = await self.call("get_variables")
        return data if isinstance(data, list) else []

    async def shows(self) -> list[dict]:
        """``[{"id", "name"}]`` derived from ``get_shows`` (a dict keyed by show id)."""
        data = await self.call("get_shows")
        if not isinstance(data, dict):
            return []
        return [
            {"id": str(show_id), "name": str((show or {}).get("name") or "")}
            for show_id, show in data.items()
            if isinstance(show, dict)
        ]

    async def output_present(self, output_id: str) -> bool:
        """Whether a planned output exists (``get_output {"id"}`` -> non-null ``out``).

        FreeShow has NO getter that lists outputs, so readiness verifies each
        planned id one at a time. A missing id yields ``null`` data; some builds
        wrap the output as ``{"out": {...}}`` while others return the ``out``
        object directly, so both shapes are accepted.
        """
        data = await self.call("get_output", id=str(output_id))
        if isinstance(data, dict) and "out" in data:
            return data.get("out") is not None
        return bool(data)

    # --- writes ------------------------------------------------------------------------------

    async def set_variable(self, name: str, value: str) -> None:
        """``change_variable``: ``key`` is the literal FreeShow field name."""
        await self.call(
            "change_variable", name=str(name), key="value", value=str(value)
        )

    async def select_show(self, name: str) -> None:
        await self.call("name_select_show", value=str(name))

    async def run_action(self, name: str) -> None:
        await self.call("name_run_action", value=str(name))

    async def select_stage_layout(self, layout_id: str) -> None:
        await self.call("id_select_stage_layout", id=str(layout_id))

    async def set_plain_text(self, show_id: str, value: str) -> None:
        await self.call("set_plain_text", id=str(show_id), value=str(value))
