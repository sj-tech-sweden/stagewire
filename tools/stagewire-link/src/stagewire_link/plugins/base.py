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

    async def apply(self, context: PluginContext) -> bool:
        """Apply the current snapshot. Return True to stop other plugins."""
        return False

    async def clear_stale(self, context: PluginContext) -> int:
        """Remove labels the snapshot does not own; return the number cleared."""
        return 0
