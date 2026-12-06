"""Registry of local integrations. Add new plugins here."""

from .base import PluginContext, UtilityPlugin
from .freeshow import FreeShowPlugin
from .mixing_station import MixingStationPlugin
from .ontime import OntimePlugin
from .shure import ShurePlugin
from .video import VideoPlugin

PLUGINS: dict[str, UtilityPlugin] = {
    plugin.key: plugin
    for plugin in (
        MixingStationPlugin(),
        VideoPlugin(),
        OntimePlugin(),
        FreeShowPlugin(),
        ShurePlugin(),
    )
}


def get_plugin(key: str) -> UtilityPlugin | None:
    return PLUGINS.get(key)


def available_plugins() -> list[UtilityPlugin]:
    return list(PLUGINS.values())


__all__ = [
    "PLUGINS",
    "FreeShowPlugin",
    "MixingStationPlugin",
    "OntimePlugin",
    "PluginContext",
    "ShurePlugin",
    "UtilityPlugin",
    "VideoPlugin",
    "available_plugins",
    "get_plugin",
]
