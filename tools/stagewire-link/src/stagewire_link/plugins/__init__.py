"""Registry of local integrations. Add new plugins here."""

from .base import PluginContext, UtilityPlugin
from .mixing_station import MixingStationPlugin

PLUGINS: dict[str, UtilityPlugin] = {plugin.key: plugin for plugin in (MixingStationPlugin(),)}


def get_plugin(key: str) -> UtilityPlugin | None:
    return PLUGINS.get(key)


def available_plugins() -> list[UtilityPlugin]:
    return list(PLUGINS.values())


__all__ = ["PLUGINS", "PluginContext", "UtilityPlugin", "available_plugins", "get_plugin"]
