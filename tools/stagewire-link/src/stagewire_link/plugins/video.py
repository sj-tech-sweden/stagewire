"""Video integration plugin for Stagewire Link.

Where the Mixing Station plugin pushes audio channel labels into a console, this
one pushes a job's video snapshot into hyperdeck-tools' Stagewire REST surface:
streaming destinations (with their one-time secret keys) and source/MultiView
labels. Telemetry flows back on a poll from the engine so Stagewire can offer
operator-made device changes as approval-gated proposals.

The hyperdeck API stores streaming profiles in one global positional list, while
Stagewire addresses them by string slot ("primary", "backup", ...). Positional
order is the only bridge between the two, so both apply and telemetry derive the
same int-index -> original-string-slot map from the snapshot. Reporting the
original names is essential: the backend compares telemetry against the exact
snapshot it pushed and a renumbered slot would look like a device-side change.

Nothing in this plugin wipes operator configuration. ``clear_stale`` is a
deliberate no-op and non-secret fields are only written when they actually
differ from what hyperdeck-tools reports.
"""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import UTC, datetime

from ..video_client import VideoClient
from .base import PluginContext, UtilityPlugin

logger = logging.getLogger(__name__)

# Fields hyperdeck-tools can actually observe and that exist on both sides.
# Stagewire's "active" flag is deliberately absent: hyperdeck's active_slot
# selects a primary/backup ingest URL, which is a different concept.
_STREAM_FIELDS = ("platform", "protocol", "quality", "primary_url", "backup_url")
_LABEL_PATH = re.compile(r"mv/([^/]+)/(\d+)\Z")


def encoder_device(snapshot: dict) -> dict | None:
    """Return the one snapshot device that owns the destination list.

    Streaming profiles are global on the hyperdeck side, so only one Stagewire
    device may represent them. Prefer the device that actually has profiles;
    fall back to the device explicitly marked as an encoder.
    """
    devices = snapshot.get("devices") or []
    for device in devices:
        if device.get("streaming"):
            return device
    for device in devices:
        role = str((device.get("config") or {}).get("role") or "").lower()
        if role == "encoder":
            return device
    return None


def slot_mapping(snapshot: dict) -> dict[int, str]:
    """Map hyperdeck's positional profile index to Stagewire's string slot."""
    device = encoder_device(snapshot)
    if device is None:
        return {}
    return {
        index: str(profile.get("slot") or index)
        for index, profile in enumerate(device.get("streaming") or [])
    }


def _fingerprint(secret: str) -> str:
    """A non-reversible marker for "this key was already sent" tracking."""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _as_int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _text(value) -> str | None:
    return None if value is None or value == "" else str(value)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _label_metadata(path: str) -> dict | None:
    """Turn "mv/<view>/<window>" into optional MultiView placement metadata."""
    match = _LABEL_PATH.match(path)
    if match is None:
        return None
    return {"id": match.group(1), "window": int(match.group(2))}


def _identity_keys(device: dict) -> set[str]:
    """All the names a device may answer to, normalised for cross-side matching."""
    keys: set[str] = set()
    values: list = [device.get(field) for field in ("id", "ip", "name", "identifier")]
    identifiers = device.get("identifiers")
    if isinstance(identifiers, dict):
        values.extend(identifiers.values())
    for value in values:
        if value:
            keys.add(str(value).casefold())
    # hyperdeck-tools prefixes ids with "hyperdeck:" / "webpresenter:".
    device_id = str(device.get("id") or "")
    if ":" in device_id:
        keys.add(device_id.split(":", 1)[1].casefold())
    return keys


def _profile_body(
    profile: dict, index: int, current: dict | None, applied_keys: dict[int, str]
) -> dict:
    """Build the minimal partial update for one profile slot.

    Secrets are included only when this process has not already applied the
    same key (fingerprint) to that slot. A replay after a reconnect therefore
    cannot leak the key a second time, but a rotated key is still written.
    """
    body: dict = {}
    slot = str(profile.get("slot") or index)
    if current is None:
        # Name a newly created slot; never rename an operator's existing one.
        body["name"] = f"Stagewire {slot}"
    for field in _STREAM_FIELDS:
        wanted = str(profile.get(field) or "")
        if wanted and (current is None or str(current.get(field) or "") != wanted):
            body[field] = wanted
    bitrate = _as_int(profile.get("bitrate_kbps"))
    if bitrate is not None and (current is None or _as_int(current.get("bitrate")) != bitrate):
        body["bitrate"] = bitrate

    secret = str(profile.get("secret") or "")
    if secret and applied_keys.get(index) != _fingerprint(secret):
        # Stagewire has one key per destination; use it for both ingest URLs so
        # a primary/backup switch does not strand the stream.
        protocol = str(profile.get("protocol") or (current or {}).get("protocol") or "rtmp").lower()
        if protocol == "srt":
            body["srt_passphrase"] = secret
            body["srt_backup_passphrase"] = secret
        else:
            body["primary_key"] = secret
            body["backup_key"] = secret
    return body


class VideoPlugin(UtilityPlugin):
    key = "video"
    label = "Video devices (hyperdeck-tools)"
    capabilities = ("streaming", "labels", "telemetry")
    # Applied by ``SyncEngine._apply_video`` with a VideoClient. Run from the audio loop it would
    # receive the Mixing Station client and fail with "no attribute 'labels'".
    drives_console = False

    async def apply(self, context: PluginContext) -> bool:
        """Apply the engine's current video snapshot. Never blocks other plugins."""
        snapshot = getattr(context.engine, "video_snapshot", None) or {}
        applied_keys = getattr(context.engine, "video_applied_keys", None)
        if applied_keys is None:
            applied_keys = {}
            context.engine.video_applied_keys = applied_keys
        await self.apply_snapshot(context.console, snapshot, applied_keys, context.errors)
        return False

    async def apply_snapshot(
        self,
        client: VideoClient,
        snapshot: dict,
        applied_keys: dict[int, str],
        errors: list[str],
    ) -> None:
        """Diff and push streaming profiles and labels to hyperdeck-tools."""
        device = encoder_device(snapshot)
        profiles = list((device or {}).get("streaming") or [])
        if profiles:
            try:
                current = await client.streaming_profiles()
            except Exception as exc:  # noqa: BLE001 - keep the other writes going
                errors.append(f"video streaming profiles: {exc}")
                current = []
            by_slot = {
                item["slot"]: item
                for item in current
                if isinstance(item.get("slot"), int) and not isinstance(item.get("slot"), bool)
            }
            for index, profile in enumerate(profiles):
                body = _profile_body(profile, index, by_slot.get(index), applied_keys)
                if not body:
                    continue
                try:
                    await client.put_streaming_profile(index, body)
                except Exception as exc:  # noqa: BLE001 - one bad slot must not stop the rest
                    errors.append(f"video profile {index}: {exc}")
                    continue
                secret = str(profile.get("secret") or "")
                if secret:
                    applied_keys[index] = _fingerprint(secret)

        wanted: dict[str, str] = {}
        for item in snapshot.get("devices") or []:
            wanted.update(
                {str(path): str(label) for path, label in (item.get("labels") or {}).items()}
            )
        if not wanted:
            return
        try:
            observed = {
                str(item["source"]): str(item.get("label") or "")
                for item in await client.labels()
                if item.get("source")
            }
        except Exception as exc:  # noqa: BLE001 - do not overwrite labels we cannot read
            errors.append(f"video labels: {exc}")
            return
        changed = [
            {
                "source": source,
                "label": label,
                "multiview": _label_metadata(source),
            }
            for source, label in wanted.items()
            if observed.get(source) != label
        ]
        if changed:
            try:
                await client.sync_labels(changed)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"video labels: {exc}")

    async def clear_stale(self, context: PluginContext) -> int:
        """Never clear video config: operator changes are detected as proposals."""
        return 0

    async def collect_telemetry(
        self, client: VideoClient, snapshot: dict, errors: list[str] | None = None
    ) -> list[dict]:
        """Merge hyperdeck discovery/state/profiles/labels into a telemetry list.

        One entry per snapshot device (plus any extra discovered devices) so
        Stagewire can match a device_id. Streaming and labels appear only on the
        encoder device: duplicating them on several devices would raise the same
        proposal more than once.
        """
        errors = errors if errors is not None else []

        async def read(name: str, call):
            try:
                return await call()
            except Exception as exc:  # noqa: BLE001 - partial telemetry beats none
                errors.append(f"video {name}: {exc}")
                return []

        discovered = await read("discovery", client.discovery)
        states = await read("state", client.state)
        profiles = await read("streaming profiles", client.streaming_profiles)
        label_rows = await read("labels", client.labels)

        # State is the live source of truth; discovery adds model/identifiers.
        observed: list[dict] = []
        for item in states:
            keys = _identity_keys(item)
            match = next((d for d in discovered if keys & _identity_keys(d)), None)
            observed.append({**(match or {}), **item})
        for item in discovered:
            if not any(_identity_keys(item) & _identity_keys(other) for other in observed):
                observed.append(dict(item))
        by_key: dict[str, dict] = {}
        for item in observed:
            for key in _identity_keys(item):
                by_key.setdefault(key, item)

        encoder = encoder_device(snapshot)
        mapping = slot_mapping(snapshot)
        observed_streaming: list[dict] = []
        for profile in profiles:
            index = _as_int(profile.get("slot"))
            if index is None:
                continue
            observed_streaming.append(
                {
                    "slot": mapping.get(index, str(profile.get("slot"))),
                    "platform": str(profile.get("platform") or ""),
                    "protocol": str(profile.get("protocol") or ""),
                    "primary_url": str(profile.get("primary_url") or ""),
                    "backup_url": str(profile.get("backup_url") or ""),
                    "bitrate_kbps": _as_int(profile.get("bitrate")),
                    "quality": str(profile.get("quality") or ""),
                }
            )
        observed_labels = {
            str(row["source"]): str(row.get("label") or "")
            for row in label_rows
            if row.get("source")
        }
        encoder_labels = set((encoder or {}).get("labels") or {})

        def entry(identifier: str, device_id, item: dict) -> dict:
            return {
                "identifier": identifier,
                "device_id": device_id,
                "transport": _text(item.get("transport_state") or item.get("transport")),
                "stream_status": _text(item.get("stream_status")),
                "bitrate_kbps": _as_int(
                    item.get("bitrate_kbps", item.get("bitrate"))
                ),
                "dropped_frames": _as_int(item.get("dropped_frames")),
                "remaining_seconds": _as_int(
                    item.get("remaining_recording_seconds", item.get("remaining_seconds"))
                ),
                "config": {},
                "streaming": [],
                "labels": {},
                "observed_at": _utc_now(),
            }

        entries: list[dict] = []
        matched: set[int] = set()
        for index, device in enumerate(snapshot.get("devices") or []):
            keys = _identity_keys(device)
            found = next((by_key[key] for key in keys if key in by_key), None)
            if found is not None:
                matched.add(id(found))
            identifier = str(
                device.get("identifier")
                or (found or {}).get("ip")
                or (found or {}).get("id")
                or device.get("name")
                or "unknown"
            )
            row = entry(identifier, device.get("device_id"), found or {})
            if device is encoder:
                row["streaming"] = observed_streaming
                row["labels"] = {
                    path: label
                    for path, label in observed_labels.items()
                    if path in encoder_labels
                }
            entries.append(row)

        # A discovered device not yet on the job is still useful to report, but
        # it has no Stagewire baseline and therefore gets no proposals.
        for item in observed:
            if id(item) in matched:
                continue
            identifier = str(item.get("ip") or item.get("id") or item.get("name") or "")
            if identifier:
                entries.append(entry(identifier, None, item))
        logger.debug("video telemetry: %s device(s)", len(entries))
        return entries
