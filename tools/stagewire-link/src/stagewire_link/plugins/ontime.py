"""Ontime (show rundown) integration for the mic plan.

Link is deliberately dumb here: it reads the rundown and, once Stagewire says the user *accepted*
a plan, writes one custom field. All planning stays in Stagewire. Nothing in this module changes
Ontime unless ``write`` is called with an explicit list of writes.
"""

from __future__ import annotations

from typing import Any

from ..ontime_client import OntimeClient, OntimeClientError
from .base import PluginContext, UtilityPlugin

# Only these event keys leave the venue LAN: enough to plan, nothing else (no timing, notes).
_KEEP = ("id", "type", "title", "cue", "skip", "custom", "parent")


def slim_rundown(rundown: dict) -> dict:
    """Reduce a rundown to what the planner reads, to keep the websocket message small."""
    entries = {
        entry_id: {key: entry[key] for key in _KEEP if key in entry}
        for entry_id, entry in (rundown.get("entries") or {}).items()
        if isinstance(entry, dict)
    }
    return {
        "id": rundown.get("id"),
        "title": rundown.get("title"),
        "revision": rundown.get("revision"),
        "order": rundown.get("order") or [],
        "flatOrder": rundown.get("flatOrder") or [],
        "entries": entries,
    }


class OntimePlugin(UtilityPlugin):
    key = "ontime"
    label = "Ontime rundown"
    capabilities = ("rundown", "custom-field-write")
    drives_console = False  # request-driven (fetch/write), nothing to apply to the console

    async def apply(self, context: PluginContext) -> bool:
        """Ontime is request-driven (fetch/write), so there is no snapshot to apply."""
        return False

    async def fetch(self, client: OntimeClient, request: dict) -> dict:
        """Build the ``ontime.rundown`` payload for one fetch request or watch tick."""
        listing = await client.rundowns()
        loaded = str(listing.get("loaded") or "")
        wanted = str(request.get("rundown_id") or loaded)
        available = [
            {"id": item.get("id"), "title": item.get("title")}
            for item in listing.get("rundowns") or []
            if isinstance(item, dict)
        ]
        if wanted and available and wanted not in {str(item["id"]) for item in available}:
            # The saved id is not in Ontime any more (the project was reloaded, the rundown
            # deleted or recreated under a new id). Asking Ontime for it would only 404, and a
            # bare error leaves Stagewire's rundown picker empty so the user cannot pick another.
            # So answer with Ontime's real list and let Stagewire offer it.
            return {
                "ok": False,
                "code": "rundown_missing",
                "error": f"Rundown {wanted} is not in Ontime",
                "rundown_id": wanted,
                "loaded_id": loaded,
                "rundowns": available,
            }
        rundown = await client.rundown(wanted or None)
        return {
            "ok": True,
            "rundown_id": rundown.get("id") or wanted,
            # Ontime only applies /api/change to the *loaded* rundown, so the UI needs to know.
            "loaded": (rundown.get("id") or wanted) == loaded,
            "rundowns": available,
            "custom_fields": await client.custom_fields(),
            "rundown": slim_rundown(rundown),
        }

    async def revision(self, client: OntimeClient, rundown_id: str | None) -> tuple[str, Any]:
        """Cheap change check for the watch loop: ``(rundown id, revision)`` from the listing."""
        listing = await client.rundowns()
        wanted = rundown_id or str(listing.get("loaded") or "")
        for item in listing.get("rundowns") or []:
            if isinstance(item, dict) and item.get("id") == wanted:
                return wanted, item.get("revision")
        return wanted, None

    async def write(self, client: OntimeClient, request: dict) -> list[dict]:
        """Write accepted values, skipping anything that changed since the preview.

        Each write is ``{event_id, expected, value, key?}``; ``key`` names the custom field and
        falls back to the request's ``write_key`` (Stagewire fills a second field this way). The
        event is re-read first; if its field is no longer exactly ``expected`` someone edited it,
        so it is reported ``stale`` and left alone. Results never include field text, only ids,
        the field key and a status.
        """
        default_key = str(request.get("write_key") or "")
        writes = [w for w in request.get("writes") or [] if isinstance(w, dict)]
        if not default_key and not all(w.get("key") for w in writes):
            return [
                _result(w, "error", "no write field configured", key=_key(w, default_key))
                for w in writes
            ]
        try:
            listing = await client.rundowns()
            rundown_id = str(request.get("rundown_id") or listing.get("loaded") or "")
            if rundown_id != str(listing.get("loaded") or ""):
                # /api/change targets the loaded rundown only; writing would hit the wrong one.
                return [_result(w, "not_loaded", key=_key(w, default_key)) for w in writes]
            entries = (await client.rundown(rundown_id)).get("entries") or {}
        except OntimeClientError as exc:
            return [_result(w, "error", str(exc), key=_key(w, default_key)) for w in writes]

        results: list[dict] = []
        for item in writes:
            key = str(item.get("key") or default_key)
            entry = entries.get(str(item.get("event_id")))
            if not isinstance(entry, dict):
                results.append(_result(item, "missing", key=key))
                continue
            actual = str((entry.get("custom") or {}).get(key) or "")
            if actual.strip() != str(item.get("expected") or "").strip():
                results.append(_result(item, "stale", key=key))
                continue
            try:
                await client.set_custom(str(item["event_id"]), key, str(item.get("value") or ""))
            except OntimeClientError as exc:
                results.append(_result(item, "error", str(exc), key=key))
            else:
                results.append(_result(item, "written", key=key))
        return results


def _key(write: dict, default: str) -> str:
    return str(write.get("key") or default)


def _result(write: dict, status: str, message: str = "", *, key: str = "") -> dict:
    out = {"event_id": str(write.get("event_id") or ""), "status": status}
    if key:
        out["key"] = key
    if message:
        out["message"] = message
    return out
