"""Thin client for Ontime's (v4) HTTP API.

Verified against Ontime 4.16.0: ``GET /data/rundowns`` lists rundowns and which one is loaded,
``GET /data/rundowns/<id>`` returns one rundown (``current`` also works),
``GET /data/custom-fields`` returns ``{key: {label, type, colour}}`` and
``GET /api/change/<eventId>?custom:<key>=<value>`` patches one custom field. Ontime has no API
auth, so there is no token. Errors carry only method, path and status, never a response body.
"""

from __future__ import annotations

import httpx

# A show's running order sent to the screens; longer shows are cut to this many events.
SCHEDULE_EVENTS = 120

# Ontime's timer.playback values (runtime data). Anything else is read as stopped.
PLAYBACK_STATES = ("play", "pause", "armed", "stop", "roll")


def _ms_or_none(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


class OntimeClientError(RuntimeError):
    """An Ontime request failed (unreachable, HTTP error or non-JSON reply)."""


class OntimeClient:
    def __init__(self, base_url: str, client: httpx.AsyncClient | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        # A caller-supplied client is used by tests (MockTransport) and is closed here too,
        # matching the other clients' contract.
        self._client = client or httpx.AsyncClient(timeout=5.0)

    async def __aenter__(self) -> "OntimeClient":
        return self

    async def __aexit__(self, *args) -> None:
        await self._client.aclose()

    async def _get(self, path: str, params: dict | None = None):
        try:
            response = await self._client.get(f"{self.base_url}{path}", params=params)
        except httpx.HTTPError as exc:
            raise OntimeClientError(f"GET {path}: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise OntimeClientError(f"GET {path}: HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise OntimeClientError(f"GET {path}: invalid JSON response") from exc

    async def version(self) -> str:
        data = await self._get("/api/version")
        return str((data or {}).get("payload") or "") if isinstance(data, dict) else ""

    async def poll(self) -> dict:
        """The running event and timer, from one ``GET /api/poll``.

        ``event_id`` is ``eventNow.id`` (verified on 4.16.0): null while stopped, and still set when
        paused, so a pause keeps its names. The timer fields follow Ontime's documented runtime
        ``timer`` object (``playback``, ``current``, ``duration``, in ms). Only the documented names
        are read, and anything missing reads as ``None`` / ``stop``, so an unexpected shape costs the
        clock and never the live names.
        """
        data = await self._get("/api/poll")
        payload = data.get("payload") if isinstance(data, dict) else None
        if not isinstance(payload, dict):
            payload = {}
        event = payload.get("eventNow")
        timer = payload.get("timer") if isinstance(payload.get("timer"), dict) else {}
        playback = str(timer.get("playback") or "")
        return {
            "event_id": str(event["id"]) if isinstance(event, dict) and event.get("id") else None,
            "event_title": str(event.get("title") or "") if isinstance(event, dict) else "",
            "playback": playback if playback in PLAYBACK_STATES else "stop",
            "current_ms": _ms_or_none(timer.get("current")),
            "duration_ms": _ms_or_none(timer.get("duration")),
        }

    async def schedule(self) -> dict:
        """The running order and the custom field labels, for the display screens (issue #199).

        ``GET /data/rundowns/current`` lists the events in running order (``flatOrder``). Only real,
        non-skipped events are kept, each with its title, cue and custom columns as text, capped so
        a long show stays a small message. ``GET /data/custom-fields`` gives each key's label. A
        failed label read leaves the keys as their own labels rather than failing the schedule.
        """
        data = await self._get("/data/rundowns/current")
        events: list[dict] = []
        if isinstance(data, dict):
            entries = data.get("entries") if isinstance(data.get("entries"), dict) else {}
            order = data.get("flatOrder") or data.get("order") or list(entries)
            for entry_id in order:
                entry = entries.get(entry_id)
                if not isinstance(entry, dict) or entry.get("type") != "event" or entry.get("skip"):
                    continue
                custom = entry.get("custom") if isinstance(entry.get("custom"), dict) else {}
                events.append(
                    {
                        "id": str(entry.get("id") or entry_id),
                        "title": str(entry.get("title") or "")[:200],
                        "cue": str(entry.get("cue") or "")[:40],
                        "custom": {
                            str(key): str(value)[:300]
                            for key, value in list(custom.items())[:20]
                            if value not in (None, "")
                        },
                    }
                )
                if len(events) >= SCHEDULE_EVENTS:
                    break
        labels: dict[str, str] = {}
        try:
            definitions = await self._get("/data/custom-fields")
        except OntimeClientError:
            definitions = None
        if isinstance(definitions, dict):
            for key, definition in definitions.items():
                label = definition.get("label") if isinstance(definition, dict) else None
                labels[str(key)] = str(label or key)[:120]
        return {"events": events, "custom_labels": labels}

    async def running_event(self) -> str | None:
        """Id of the event Ontime is running right now, or ``None`` when nothing is."""
        return (await self.poll())["event_id"]

    async def rundowns(self) -> dict:
        """``{"loaded": id, "rundowns": [{id, title, numEntries, revision}, ...]}``."""
        data = await self._get("/data/rundowns")
        if not isinstance(data, dict):
            raise OntimeClientError("GET /data/rundowns: unexpected response")
        return data

    async def rundown(self, rundown_id: str | None = None) -> dict:
        """One rundown; the currently loaded one when ``rundown_id`` is empty."""
        # An id is path-segment data from the network: refuse anything that could change the path.
        if rundown_id and not rundown_id.replace("-", "").replace("_", "").isalnum():
            raise OntimeClientError("invalid rundown id")
        data = await self._get(f"/data/rundowns/{rundown_id or 'current'}")
        if not isinstance(data, dict):
            raise OntimeClientError("rundown: unexpected response")
        return data

    async def custom_fields(self) -> dict:
        data = await self._get("/data/custom-fields")
        return data if isinstance(data, dict) else {}

    async def set_custom(self, event_id: str, key: str, value: str) -> None:
        """Patch one custom field of one event; other fields are left alone."""
        # httpx percent-encodes the query, so spaces, '&', '#' and non-ASCII are safe.
        await self._get(f"/api/change/{event_id}", params={f"custom:{key}": value})
