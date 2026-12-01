"""Plugin contract for Stagewire Link integrations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class PluginContext:
    """Everything a plugin needs to apply a snapshot to its device."""

    engine: Any
    console: Any
    errors: list[str] = field(default_factory=list)


class UtilityPlugin:
    """Base class for local integrations driven by Stagewire assignments.

    Plugins must be safe to call repeatedly: Stagewire may replay the same
    snapshot after a reconnect, so writes should be diffed against the device.
    """

    key: str = ""
    label: str = ""
    capabilities: tuple[str, ...] = ()
    # True when ``apply`` drives the *mixing console* through ``context.console``. The audio
    # apply loop hands every plugin that client, so a plugin for another device (video, Ontime)
    # must set this False and is run only by its own code path with its own client.
    drives_console: bool = True

    async def apply(self, context: PluginContext) -> bool:
        """Apply the current snapshot. Return True to stop other plugins."""
        return False

    async def clear_stale(self, context: PluginContext) -> int:
        """Remove labels the snapshot does not own; return the number cleared."""
        return 0
