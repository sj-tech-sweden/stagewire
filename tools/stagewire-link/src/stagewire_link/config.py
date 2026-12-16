"""Environment-only configuration, mirroring the 12-factor rule used by the API."""

import json
import logging
import os
from dataclasses import dataclass, field

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")


def resolve_log_level(settings: dict | None = None) -> str:
    """The level Link logs at: ``STAGEWIRE_LOG_LEVEL``, then the saved ``log_level``, then INFO.

    The environment wins so a developer can force DEBUG on one machine even when Stagewire pushes
    a different level. An unknown name is skipped, not an error: a typo must not stop Link.
    """
    for raw in (os.getenv("STAGEWIRE_LOG_LEVEL"), (settings or {}).get("log_level")):
        name = str(raw or "").strip().upper()
        if name in LOG_LEVELS:
            return name
    return "INFO"


def log_level_locked() -> bool:
    """True when ``STAGEWIRE_LOG_LEVEL`` names a valid level: then no saved or pushed level applies."""
    return str(os.getenv("STAGEWIRE_LOG_LEVEL") or "").strip().upper() in LOG_LEVELS


def running_log_level() -> str:
    """The level the root logger is at right now: what Link reports to Stagewire.

    Read from the logger, not the settings file, because a saved change only takes effect on the
    next start (or when Stagewire pushes one); reporting the file would show a level Link is not using.
    """
    name = logging.getLevelName(logging.getLogger().level)
    return name if name in LOG_LEVELS else "INFO"


@dataclass(frozen=True)
class Config:
    stagewire_ws_url: str
    utility_token: str
    ms_base_url: str = "http://127.0.0.1:8080"
    # Optional API write password from Mixing Station -> Global Settings -> Permissions.
    ms_api_password: str = ""
    ms_api_user: str = "admin"
    # Optional syncs. 48V is off until explicitly enabled for this utility.
    sync_48v: bool = False
    sync_dca: bool = False
    sync_patch: bool = False
    sync_buses: bool = True
    sync_sends: bool = False
    # Stereo linking: link / unlink the console's stereo pairs to match Stagewire's. The copy option
    # (needs sync_stereo) first copies the primary's EQ, dynamics, gate and delay onto the secondary
    # when a pair is unlinked, so the secondary keeps its sound. Both are off until enabled.
    sync_stereo: bool = False
    sync_stereo_copy: bool = False
    # Preferred socket family when Stagewire connectors are generic (xlr3 etc.).
    plugins: list[str] = field(default_factory=lambda: ["mixing_station"])
    routing_prefix: str = "dSnake"
    # GLD local sockets are numbered from 41 in Mixing Station (Lcl 41...).
    routing_local_offset: int = 40
    # hyperdeck-tools integration. These are operator-local settings: Stagewire
    # must never push or overwrite them via sync.settings (see engine.py).
    video_base_url: str = ""
    video_token: str = ""
    video_poll_seconds: int = 10
    # Ontime (show rundown) integration. The base URL is pushed from the Stagewire settings
    # dialog like the other plugins; the poll interval stays operator-local (engine.py).
    ontime_base_url: str = ""
    ontime_poll_seconds: int = 10
    # How often the running song is read from Ontime (live mic names). Local network only, so it
    # can be quick; operator-local like the other poll intervals.
    ontime_now_poll_seconds: int = 1
    # FreeShow (presentation) bridge, issue #195. ALL of these are operator-local:
    # a Stagewire ``sync.settings`` push must never overwrite or read them back.
    # The engine protects them via its ``local_keys`` allowlist.
    freeshow_base_url: str = "http://localhost:5505"
    freeshow_api_key: str = ""
    freeshow_enabled: bool = False
    freeshow_poll_seconds: int = 10
    # Zero-config convention: mirror every Ontime custom field to a same-named
    # FreeShow variable (``freeshow_field_map`` overrides the target name).
    freeshow_mirror_variables: bool = True
    freeshow_show_field: str = ""
    freeshow_layout_field: str = ""
    freeshow_action_field: str = ""
    freeshow_field_map: dict = field(default_factory=dict)
    # Shure wireless integration (issue #198). ALL of these are operator-local: a Stagewire
    # ``sync.settings`` push must never overwrite or read them back (engine.py's local_keys
    # allowlist). Kept separate from the per-job ``shure.assignment``.
    shure_enabled: bool = False
    shure_poll_seconds: int = 5
    shure_discovery_timeout: float = 2.0
    shure_meter_rate_ms: int = 100

    @staticmethod
    def _coerce_float(value, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _coerce_int(value, default: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _poll_seconds(value) -> int:
        try:
            return max(1, int(value))
        except (TypeError, ValueError):
            return 10

    @staticmethod
    def _field_map(raw) -> dict:
        """FREESHOW_FIELD_MAP arrives as JSON (env) or a dict (settings file)."""
        if isinstance(raw, dict):
            return dict(raw)
        try:
            parsed = json.loads(raw or "{}")
        except (TypeError, ValueError):
            return {}
        return dict(parsed) if isinstance(parsed, dict) else {}

    @classmethod
    def load(cls) -> "Config":
        """Settings file first; environment variables override individual fields."""
        from .settings_ui import load_settings

        values = load_settings()
        overrides = {
            "stagewire_ws_url": "STAGEWIRE_WS_URL",
            "utility_token": "STAGEWIRE_UTILITY_TOKEN",
            "ms_base_url": "MS_BASE_URL",
            "ms_api_password": "MS_API_PASSWORD",
            "ms_api_user": "MS_API_USER",
            "sync_48v": "SYNC_48V",
            "sync_dca": "SYNC_DCA",
            "sync_patch": "SYNC_PATCH",
            "sync_buses": "SYNC_BUSES",
            "sync_sends": "SYNC_SENDS",
            "sync_stereo": "SYNC_STEREO",
            "sync_stereo_copy": "SYNC_STEREO_COPY",
            "plugins": "PLUGINS",
            "routing_prefix": "ROUTING_PREFIX",
            "routing_local_offset": "ROUTING_LOCAL_OFFSET",
            "video_base_url": "VIDEO_BASE_URL",
            "video_token": "VIDEO_TOKEN",
            "video_poll_seconds": "VIDEO_POLL_SECONDS",
            "ontime_base_url": "ONTIME_BASE_URL",
            "ontime_poll_seconds": "ONTIME_POLL_SECONDS",
            "ontime_now_poll_seconds": "ONTIME_NOW_POLL_SECONDS",
            "freeshow_base_url": "FREESHOW_BASE_URL",
            "freeshow_api_key": "FREESHOW_API_KEY",
            "freeshow_enabled": "FREESHOW_ENABLED",
            "freeshow_poll_seconds": "FREESHOW_POLL_SECONDS",
            "freeshow_mirror_variables": "FREESHOW_MIRROR_VARIABLES",
            "freeshow_show_field": "FREESHOW_SHOW_FIELD",
            "freeshow_layout_field": "FREESHOW_LAYOUT_FIELD",
            "freeshow_action_field": "FREESHOW_ACTION_FIELD",
            "freeshow_field_map": "FREESHOW_FIELD_MAP",
            "shure_enabled": "SHURE_ENABLED",
            "shure_poll_seconds": "SHURE_POLL_SECONDS",
            "shure_discovery_timeout": "SHURE_DISCOVERY_TIMEOUT",
            "shure_meter_rate_ms": "SHURE_METER_RATE_MS",
        }
        for field, variable in overrides.items():
            env_value = os.getenv(variable)
            if env_value:
                values[field] = env_value
        if isinstance(values.get("plugins"), str):
            values["plugins"] = [p.strip() for p in values["plugins"].split(",") if p.strip()]
        for field in (
            "sync_48v",
            "sync_dca",
            "sync_patch",
            "sync_buses",
            "sync_sends",
            "sync_stereo",
            "sync_stereo_copy",
            "freeshow_enabled",
            "freeshow_mirror_variables",
            "shure_enabled",
        ):
            value = values.get(field, False)
            values[field] = str(value).lower() in ("1", "true", "yes", "on")
        # Settings files and env vars both arrive as strings; keep a stable int.
        values["video_poll_seconds"] = cls._poll_seconds(values.get("video_poll_seconds"))
        values["ms_base_url"] = cls._ms_url(values.get("ms_base_url"))
        values["video_base_url"] = str(values.get("video_base_url") or "").rstrip("/")
        values["ontime_poll_seconds"] = cls._poll_seconds(values.get("ontime_poll_seconds"))
        values["ontime_now_poll_seconds"] = cls._poll_seconds(
            values.get("ontime_now_poll_seconds") or 1
        )
        values["ontime_base_url"] = str(values.get("ontime_base_url") or "").rstrip("/")
        # FreeShow settings: keep a usable URL, an int interval, plain strings
        # and a parsed dict for the field map regardless of source (file/env).
        values["freeshow_base_url"] = (
            str(values.get("freeshow_base_url") or "http://localhost:5505").rstrip("/")
            or "http://localhost:5505"
        )
        values["freeshow_api_key"] = str(values.get("freeshow_api_key") or "")
        values["freeshow_poll_seconds"] = cls._poll_seconds(
            values.get("freeshow_poll_seconds")
        )
        for field in (
            "freeshow_show_field",
            "freeshow_layout_field",
            "freeshow_action_field",
        ):
            values[field] = str(values.get(field) or "")
        values["freeshow_field_map"] = cls._field_map(values.get("freeshow_field_map"))
        # Shure settings may be missing from older settings files. Seed every dataclass field
        # here so the final cls(**{...}) never KeyErrors on an absent shure_* key.
        values["shure_poll_seconds"] = cls._poll_seconds(values.get("shure_poll_seconds", 5))
        values["shure_discovery_timeout"] = cls._coerce_float(
            values.get("shure_discovery_timeout", 2.0), 2.0
        )
        values["shure_meter_rate_ms"] = cls._coerce_int(values.get("shure_meter_rate_ms", 100), 100)
        missing = [
            name
            for name, value in (
                ("STAGEWIRE_WS_URL", values["stagewire_ws_url"]),
                ("STAGEWIRE_UTILITY_TOKEN", values["utility_token"]),
            )
            if not value or value.startswith("wss://your-stagewire-host")
        ]
        if missing:
            raise ValueError(f"Missing settings: {', '.join(missing)} (run `settings`)")
        return cls(**{key: values[key] for key in cls.__dataclass_fields__})

    @staticmethod
    def _ms_url(raw) -> str:
        """The Mixing Station REST URL, tolerant of what ends up in the settings.

        A Stagewire settings push can carry an empty value, which would otherwise override the
        default and make every request fail with "missing protocol"; and people type
        ``127.0.0.1:8080`` without a scheme. Both resolve to a usable URL.
        """
        url = str(raw or "").strip().rstrip("/") or "http://127.0.0.1:8080"
        return url if "://" in url else f"http://{url}"

    @classmethod
    def from_env(cls) -> "Config":
        ws_url = os.getenv("STAGEWIRE_WS_URL", "")
        token = os.getenv("STAGEWIRE_UTILITY_TOKEN", "")
        missing = [
            name
            for name, value in (("STAGEWIRE_WS_URL", ws_url), ("STAGEWIRE_UTILITY_TOKEN", token))
            if not value
        ]
        if missing:
            raise ValueError(f"Missing configuration: {', '.join(missing)}")
        return cls(
            stagewire_ws_url=ws_url,
            utility_token=token,
            ms_base_url=cls._ms_url(os.getenv("MS_BASE_URL")),
            ms_api_password=os.getenv("MS_API_PASSWORD", ""),
            ms_api_user=os.getenv("MS_API_USER", "admin"),
            sync_48v=os.getenv("SYNC_48V", "").lower() in ("1", "true", "yes", "on"),
            sync_dca=os.getenv("SYNC_DCA", "false").lower() in ("1", "true", "yes", "on"),
            sync_patch=os.getenv("SYNC_PATCH", "false").lower() in ("1", "true", "yes", "on"),
            sync_buses=os.getenv("SYNC_BUSES", "true").lower() in ("1", "true", "yes", "on"),
            sync_sends=os.getenv("SYNC_SENDS", "false").lower() in ("1", "true", "yes", "on"),
            sync_stereo=os.getenv("SYNC_STEREO", "false").lower() in ("1", "true", "yes", "on"),
            sync_stereo_copy=os.getenv("SYNC_STEREO_COPY", "false").lower()
            in ("1", "true", "yes", "on"),
            plugins=[p.strip() for p in os.getenv("PLUGINS", "mixing_station").split(",") if p.strip()],
            routing_prefix=os.getenv("ROUTING_PREFIX", "dSnake"),
            routing_local_offset=int(os.getenv("ROUTING_LOCAL_OFFSET", "40") or 40),
            video_base_url=os.getenv("VIDEO_BASE_URL", "").rstrip("/"),
            video_token=os.getenv("VIDEO_TOKEN", ""),
            video_poll_seconds=cls._poll_seconds(os.getenv("VIDEO_POLL_SECONDS", "10")),
            ontime_base_url=os.getenv("ONTIME_BASE_URL", "").rstrip("/"),
            ontime_poll_seconds=cls._poll_seconds(os.getenv("ONTIME_POLL_SECONDS", "10")),
            ontime_now_poll_seconds=cls._poll_seconds(os.getenv("ONTIME_NOW_POLL_SECONDS", "1")),
            freeshow_base_url=(
                os.getenv("FREESHOW_BASE_URL", "http://localhost:5505").rstrip("/")
                or "http://localhost:5505"
            ),
            freeshow_api_key=os.getenv("FREESHOW_API_KEY", ""),
            freeshow_enabled=os.getenv("FREESHOW_ENABLED", "false").lower()
            in ("1", "true", "yes", "on"),
            freeshow_poll_seconds=cls._poll_seconds(
                os.getenv("FREESHOW_POLL_SECONDS", "10")
            ),
            freeshow_mirror_variables=os.getenv(
                "FREESHOW_MIRROR_VARIABLES", "true"
            ).lower()
            in ("1", "true", "yes", "on"),
            freeshow_show_field=os.getenv("FREESHOW_SHOW_FIELD", ""),
            freeshow_layout_field=os.getenv("FREESHOW_LAYOUT_FIELD", ""),
            freeshow_action_field=os.getenv("FREESHOW_ACTION_FIELD", ""),
            freeshow_field_map=cls._field_map(os.getenv("FREESHOW_FIELD_MAP", "")),
            shure_enabled=os.getenv("SHURE_ENABLED", "false").lower()
            in ("1", "true", "yes", "on"),
            shure_poll_seconds=cls._poll_seconds(os.getenv("SHURE_POLL_SECONDS", "5")),
            shure_discovery_timeout=cls._coerce_float(
                os.getenv("SHURE_DISCOVERY_TIMEOUT", "2.0"), 2.0
            ),
            shure_meter_rate_ms=cls._coerce_int(os.getenv("SHURE_METER_RATE_MS", "100"), 100),
        )
