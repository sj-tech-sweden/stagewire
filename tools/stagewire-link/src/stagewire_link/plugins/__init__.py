"""Registry of local integrations. Add new plugins here."""

from .base import PluginContext, UtilityPlugin
from .mixing_station import MixingStationPlugin
from .ontime import OntimePlugin
from .video import VideoPlugin

PLUGINS: dict[str, UtilityPlugin] = {
    plugin.key: plugin for plugin in (MixingStationPlugin(), VideoPlugin(), OntimePlugin())
}


def get_plugin(key: str) -> UtilityPlugin | None:
    return PLUGINS.get(key)


def available_plugins() -> list[UtilityPlugin]:
    return list(PLUGINS.values())


__all__ = [
    "PLUGINS",
    "MixingStationPlugin",
    "OntimePlugin",
    "PluginContext",
    "UtilityPlugin",
    "VideoPlugin",
    "available_plugins",
    "get_plugin",
]
