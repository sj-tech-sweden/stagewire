"""FreeShow (presentation) integration for Stagewire Link (issue #195).

Like Ontime, this plugin is request/loop-driven, not snapshot-driven: it is not
handed the mixing console (``drives_console = False``) and ``apply`` /
``clear_stale`` are deliberate no-ops. The engine owns a poll loop that calls
``collect_status`` for each job's planned bindings, and a cue hook in
``_live_tick`` that calls ``apply_cue`` when Ontime starts a new event.

Readiness is computed here because Link is the only process that has both the
*planned* bindings (from ``freeshow.assignment``) and the *live* FreeShow state
(over REST). Stagewire just echoes the resulting warnings.
"""

from __future__ import annotations

from typing import Any

from ..freeshow_client import FreeShowClient
from .base import PluginContext, UtilityPlugin


def _matches_show(binding_show: str, shows: list[dict]) -> bool:
    """Match a binding's ``show_name`` against ``get_shows`` by id or (fuzzy) name."""
    needle = str(binding_show).strip().casefold()
    if not needle:
        return False
    for show in shows:
        for candidate in (str(show.get("id") or ""), str(show.get("name") or "")):
            if candidate.strip().casefold() == needle:
                return True
    # A planned name may be a shorthand of the real show name ("Sunday" vs
    # "Sunday Service"). Accept a case-insensitive substring either way.
    for show in shows:
        name = str(show.get("name") or "").strip().casefold()
        if name and (needle in name or name in needle):
            return True
    return False


def _warning(code: str, message: str, device_id: str) -> dict:
    out: dict[str, Any] = {"code": code, "message": message}
    if device_id:
        out["device_id"] = device_id
    return out


def _offline_payload(job_id: str, error: str) -> dict:
    """The exact ``freeshow.status`` shape emitted when FreeShow is unreachable."""
    return {
        "job_id": job_id,
        "reachable": False,
        "transport": "http",
        "shows": [],
        "outputs": [],
        "variables": 0,
        "warnings": [
            {
                "code": "plugin_offline",
                "message": "FreeShow is not reachable over HTTP",
            }
        ],
        "error": error,
    }


class FreeShowPlugin(UtilityPlugin):
    key = "freeshow"
    label = "FreeShow"
    capabilities = ("status", "variables", "shows", "readiness")
    drives_console = False  # request/loop-driven; never handed the mixing console

    async def apply(self, context: PluginContext) -> bool:
        """No snapshot to apply; the poll loop and cue hook drive this plugin."""
        return False

    async def clear_stale(self, context: PluginContext) -> int:
        """Nothing is owned on the FreeShow side that could go stale."""
        return 0

    async def collect_status(
        self,
        client: FreeShowClient,
        job_id: str,
        bindings: list[dict],
        config,
        errors: list[str],
    ) -> dict:
        """Build the ``freeshow.status`` payload from live FreeShow state.

        Reachability comes from the side-effect-free ``get_variables`` probe.
        Every planned ``output_id`` is verified with ``get_output`` (there is no
        output-list getter), and every planned ``show_name`` is checked against
        ``get_shows``. All client failures are recorded in ``errors`` and surface
        as a ``plugin_offline`` warning rather than escaping the poll loop.
        """
        warnings: list[dict] = []
        shows: list[dict] = []
        outputs: list[dict] = []
        variables_count = 0
        error = ""
        reachable = False

        try:
            await client.health()  # side-effect-free reachability probe
            variables = await client.variables()
            shows = await client.shows()
            reachable = True
            variables_count = len(variables)
        except Exception as exc:  # noqa: BLE001 - offline is a status, not a crash
            error = str(exc) if str(exc) else type(exc).__name__
            errors.append(f"freeshow status: {error}")
            warnings.append(
                {
                    "code": "plugin_offline",
                    "message": "FreeShow is not reachable over HTTP",
                }
            )
            return _offline_payload(job_id, error)

        for binding in bindings:
            device_id = str(binding.get("device_id") or "")

            output_id = str(binding.get("output_id") or "")
            if output_id:
                try:
                    present = await client.output_present(output_id)
                except Exception as exc:  # noqa: BLE001 - one bad probe != offline
                    present = False
                    errors.append(f"freeshow output {output_id}: {type(exc).__name__}")
                outputs.append({"id": output_id, "present": bool(present)})
                if not present:
                    warnings.append(
                        _warning(
                            "missing_output",
                            f"Planned output {output_id} is not present in FreeShow",
                            device_id,
                        )
                    )

            show_name = str(binding.get("show_name") or "")
            if show_name and not _matches_show(show_name, shows):
                warnings.append(
                    _warning(
                        "missing_show",
                        f"Planned show {show_name} was not found in FreeShow",
                        device_id,
                    )
                )

            # FreeShow has NO getter that lists stage layouts (they are only
            # settable), so a binding carrying ONLY a ``stage_layout`` must NEVER
            # produce a false ``missing_stage_layout`` warning. Such a binding is
            # "configured, unverifiable" per docs/freeshow-bridge.md; emit none.

        if not bindings:
            warnings.append(
                _warning(
                    "no_binding",
                    "No FreeShow bindings are planned for this job",
                    "",
                )
            )

        return {
            "job_id": job_id,
            "reachable": reachable,
            "transport": "http",
            "shows": shows,
            "outputs": outputs,
            "variables": variables_count,
            "warnings": warnings,
            "error": error,
        }

    async def apply_cue(
        self,
        client: FreeShowClient,
        custom: dict,
        config,
        errors: list[str],
    ) -> int:
        """Mirror a new Ontime cue's ``custom`` dict into FreeShow (criterion 4).

        Zero-config convention: with ``freeshow_mirror_variables`` on, every
        custom field is written to a same-named FreeShow variable, with
        ``freeshow_field_map`` overriding the target name. Writes are serialised
        (sequential awaits) to keep ordering deterministic and throttled to one
        pass per cue. Per-field failures are swallowed into ``errors`` as short,
        key-free messages so one bad field cannot stop the rest.
        """
        written = 0
        if not isinstance(custom, dict):
            return 0

        field_map = dict(getattr(config, "freeshow_field_map", None) or {})
        mirror = bool(getattr(config, "freeshow_mirror_variables", False))
        show_field = str(getattr(config, "freeshow_show_field", "") or "")
        layout_field = str(getattr(config, "freeshow_layout_field", "") or "")
        action_field = str(getattr(config, "freeshow_action_field", "") or "")

        # Lambdas with bound defaults freeze the loop value; the coroutine is
        # created *inside* the try so a connection error is caught per field.
        writes: list[tuple[str, Any]] = []
        if mirror:
            for field, value in custom.items():
                target = str(field_map.get(field, field) or "")
                if target:
                    writes.append(
                        (
                            f"variable {field}",
                            lambda t=target, v=value: client.set_variable(
                                t, str(v)
                            ),
                        )
                    )
        if show_field and show_field in custom:
            value = str(custom[show_field])
            writes.append(
                ("select_show", lambda v=value: client.select_show(v))
            )
        if layout_field and layout_field in custom:
            value = str(custom[layout_field])
            writes.append(
                (
                    "select_stage_layout",
                    lambda v=value: client.select_stage_layout(v),
                )
            )
        if action_field and action_field in custom:
            value = str(custom[action_field])
            writes.append(("run_action", lambda v=value: client.run_action(v)))

        for label, factory in writes:
            try:
                await factory()
            except Exception as exc:  # noqa: BLE001 - keep the other writes going
                errors.append(f"freeshow {label}: {type(exc).__name__}")
            else:
                written += 1
        return written
