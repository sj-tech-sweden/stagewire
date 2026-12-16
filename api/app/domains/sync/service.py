"""Persistence and snapshot building for sync utilities.

The service deliberately never writes to a console or to Mixing Station: it only
manages the registry and the assignment rows. Delivery happens in ``sync.ws`` so
that a push from any API worker reaches the worker holding the utility's socket
via the shared Valkey bridge.
"""

import hashlib
import json
import uuid
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio import dsnake
from app.domains.graph import audio_native
from app.domains.graph import readers as graph_readers
from app.domains.sync import token
from app.domains.sync.models import SyncAssignment, SyncUtility
from app.domains.sync.schemas import (
    AssignmentSnapshot,
    ChannelSnapshot,
    DcaSnapshot,
    FxSnapshot,
    SyncUtilityUpdate,
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def create_utility(
    db: AsyncSession, *, name: str, created_by_user_id: int | None
) -> tuple[SyncUtility, str]:
    raw = token.generate_utility_token()
    utility = SyncUtility(
        name=name,
        token_lookup=token.hash_for_lookup(raw),
        token_hash=token.hash_for_verification(raw),
        created_by_user_id=created_by_user_id,
        capabilities={},
    )
    db.add(utility)
    await db.commit()
    await db.refresh(utility)
    return utility, raw


async def get_utility(
    db: AsyncSession, utility_id: UUID, *, include_revoked: bool = False
) -> SyncUtility | None:
    utility = await db.get(SyncUtility, utility_id)
    if utility is None or (utility.revoked_at is not None and not include_revoked):
        return None
    return utility


async def list_utilities(db: AsyncSession) -> list[SyncUtility]:
    # Revoked utilities stay in the table for history but must not show up as
    # push targets in the UI.
    result = await db.scalars(
        select(SyncUtility).where(SyncUtility.revoked_at.is_(None)).order_by(SyncUtility.name)
    )
    return list(result.all())


async def update_utility(
    db: AsyncSession, utility: SyncUtility, data: SyncUtilityUpdate
) -> SyncUtility:
    if data.name is not None:
        utility.name = data.name
    await db.commit()
    await db.refresh(utility)
    return utility


async def update_settings(
    db: AsyncSession,
    utility: SyncUtility,
    *,
    ms_base_url: str | None = None,
    ms_api_user: str | None = None,
    ms_api_password: str | None = None,
    extra: dict | None = None,
    domains: list[str] | None = None,
    video_base_url: str | None = None,
    video_token: str | None = None,
    ontime_base_url: str | None = None,
) -> SyncUtility:
    """Store Stagewire-side settings and bump the revision the utility must ack."""
    from app.domains.sync.secrets import encrypt

    if ms_base_url is not None:
        utility.ms_base_url = ms_base_url
    if ms_api_user is not None:
        utility.ms_api_user = ms_api_user
    if ms_api_password:
        utility.ms_api_password_enc = encrypt(ms_api_password)

    merged = dict(utility.settings or {})
    if domains is not None:
        merged["domains"] = [
            value
            for value in domains
            if value in {"audio", "video", "lighting", "ontime", "freeshow", "shure"}
        ]
    if ontime_base_url is not None:
        merged["ontime_base_url"] = ontime_base_url.strip().rstrip("/")
    if video_base_url is not None:
        merged["video_base_url"] = video_base_url
    if video_token:
        merged["video_token_enc"] = encrypt(video_token)
    if extra is not None:
        # Nested domain groups are merged rather than replaced so an Audio edit
        # cannot erase the Video credentials, and vice versa.
        for key, value in extra.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = {**merged[key], **value}
            else:
                merged[key] = value
    utility.settings = merged
    utility.settings_revision += 1
    await db.commit()
    await db.refresh(utility)
    return utility


def settings_payload(utility: SyncUtility) -> dict:
    """The settings snapshot sent to (and applied by) a connected utility."""
    from app.domains.sync.secrets import decrypt

    stored = dict(utility.settings or {})
    token_enc = stored.pop("video_token_enc", "")
    settings = {
        "utility_name": utility.name,
        "ms_base_url": utility.ms_base_url,
        "ms_api_user": utility.ms_api_user,
        **stored,
    }
    password = decrypt(utility.ms_api_password_enc)
    if password:
        settings["ms_api_password"] = password
    # The token is secret: only the utility socket gets this payload (the
    # router marks sync.settings as utility_only), never a browser observer.
    token = decrypt(token_enc)
    if token:
        settings["video_token"] = token
    return {
        "utility_id": str(utility.id),
        "revision": utility.settings_revision,
        "settings": settings,
    }


async def record_settings_ack(
    db: AsyncSession, utility: SyncUtility, revision: int, log_level: str | None = None
) -> None:
    utility.settings_acked_revision = revision
    # The level Link now runs at (protocol 29). Kept in capabilities, where the hello stores it, so
    # both sides show the same current value whichever one was changed last.
    if log_level in {"DEBUG", "INFO", "WARNING", "ERROR"}:
        utility.capabilities = {**(utility.capabilities or {}), "log_level": log_level}
    await db.commit()


async def revoke_utility(db: AsyncSession, utility: SyncUtility) -> None:
    # Keep the row (and its assignments' history) but make the token unusable.
    # Keep the token columns intact: token_lookup is unique, and the revoked_at
    # flag is already enough to reject the socket in verify_utility_token.
    utility.revoked_at = _utcnow()
    await db.commit()


async def regenerate_token(db: AsyncSession, utility: SyncUtility) -> str:
    raw = token.generate_utility_token()
    utility.token_lookup = token.hash_for_lookup(raw)
    utility.token_hash = token.hash_for_verification(raw)
    await db.commit()
    return raw


async def verify_utility_token(db: AsyncSession, raw: str | None) -> SyncUtility | None:
    if not raw:
        return None
    result = await db.scalars(
        select(SyncUtility).where(
            SyncUtility.token_lookup == token.hash_for_lookup(raw),
            SyncUtility.revoked_at.is_(None),
        )
    )
    for candidate in result.all():
        if token.verify_token_hash(raw, candidate.token_hash):
            return candidate
    return None


async def touch_utility(db: AsyncSession, utility: SyncUtility) -> None:
    utility.last_seen_at = _utcnow()
    await db.commit()


async def record_hello(db: AsyncSession, utility: SyncUtility, payload: dict) -> None:
    for key in ("platform", "version", "console_model"):
        value = payload.get(key)
        if isinstance(value, str):
            setattr(utility, key, value[:64])
    capabilities = payload.get("capabilities")
    if isinstance(capabilities, dict):
        utility.capabilities = capabilities
    utility.last_seen_at = _utcnow()
    await db.commit()


async def list_assignments(
    db: AsyncSession, *, utility_id: UUID | None = None, job_id: UUID | None = None
) -> list[SyncAssignment]:
    query = select(SyncAssignment)
    if utility_id is not None:
        query = query.where(SyncAssignment.utility_id == utility_id)
    if job_id is not None:
        query = query.where(SyncAssignment.job_id == job_id)
    query = query.order_by(SyncAssignment.created_at)
    result = await db.scalars(query)
    return list(result.all())


async def get_assignment(db: AsyncSession, assignment_id: UUID) -> SyncAssignment | None:
    return await db.get(SyncAssignment, assignment_id)


async def find_assignment(
    db: AsyncSession, utility_id: UUID, job_id: UUID, list_id: UUID
) -> SyncAssignment | None:
    result = await db.scalars(
        select(SyncAssignment).where(
            SyncAssignment.utility_id == utility_id,
            SyncAssignment.job_id == job_id,
            SyncAssignment.list_id == list_id,
        )
    )
    return result.first()


async def create_assignment(
    db: AsyncSession,
    *,
    utility_id: UUID,
    job_id: UUID,
    list_id: UUID,
    scopes: dict[str, str] | None = None,
) -> SyncAssignment:
    assignment = SyncAssignment(
        utility_id=utility_id, job_id=job_id, list_id=list_id, pushed_scopes=scopes
    )
    db.add(assignment)
    await db.commit()
    await db.refresh(assignment)
    return assignment


async def mark_pushed(
    db: AsyncSession, assignment: SyncAssignment, scopes: dict[str, str] | None = None
) -> None:
    assignment.last_pushed_at = _utcnow()
    assignment.applied_revision = -1
    assignment.last_error = ""
    assignment.pushed_scopes = scopes
    await db.commit()


# --- "does the utility need a new send?" ------------------------------------------------------
#
# Stagewire never pushes on its own: the user presses Send. To tell them when that is needed, each
# push stores one fingerprint per *scope* (a kind of data the utility writes to the console) and
# later edits are compared against it. Only scopes the utility is set up to write are fingerprinted,
# mirroring the sync_* gates in Link's mixing_station plugin, so a patch change never nags a utility
# that has soft patch switched off. Keep SCOPE_FIELDS in step with that plugin.

# Channel fields behind each scope. Names and colours are always written; the rest follow a setting.
SCOPE_FIELDS: dict[str, tuple[str, ...]] = {
    "names": ("name",),
    "colors": ("color",),
    "phantom": ("phantom_power",),
    "patch": ("patch", "patch_label", "patch_device", "patch_family", "patch_base"),
    "dca": ("dca",),
    "sends": ("tap_point",),
    "stereo": ("stereo_role", "stereo_partner"),
}
# Setting that switches each optional scope on, with the default Link uses when it is unset.
SCOPE_SETTING: dict[str, tuple[str, bool]] = {
    "phantom": ("sync_48v", False),
    "patch": ("sync_patch", False),
    "dca": ("sync_dca", False),
    "sends": ("sync_sends", False),
    "stereo": ("sync_stereo", False),
    "buses": ("sync_buses", True),
}


def mixing_station_active(utility: SyncUtility) -> bool:
    """True when the utility serves audio, so console changes are worth telling the user about.

    A utility whose settings never listed domains runs Link's default plugin (Mixing Station).
    """
    domains = (utility.settings or {}).get("domains")
    return domains is None or "audio" in domains


def _digest(value) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def scope_digests(snapshot: AssignmentSnapshot, settings: dict | None) -> dict[str, str]:
    """One fingerprint per scope the utility writes, from the snapshot Link would receive."""
    settings = settings or {}
    channels = snapshot.model_dump(mode="json")["channels"]

    def enabled(scope: str) -> bool:
        key, default = SCOPE_SETTING.get(scope, ("", True))
        return bool(settings.get(key, default)) if key else True

    digests: dict[str, str] = {}
    for scope, fields in SCOPE_FIELDS.items():
        if enabled(scope):
            # the channel number is part of every row, so adding or removing a strip changes all
            digests[scope] = _digest(
                [[c["channel_number"], *(c[f] for f in fields)] for c in channels]
            )
    if enabled("buses"):
        digests["buses"] = _digest(
            [snapshot.model_dump(mode="json")[k] for k in ("outputs", "dcas", "fx")]
        )
    return digests


def changed_scopes(pushed: dict | None, current: dict[str, str]) -> list[str]:
    """Scopes whose data differs from the last push. ``[]`` when the last push is unknown."""
    if not pushed:
        return []
    return [scope for scope, digest in current.items() if pushed.get(scope) != digest]


async def record_status(
    db: AsyncSession, assignment: SyncAssignment, *, applied_revision: int, last_error: str
) -> None:
    assignment.applied_revision = applied_revision
    assignment.last_error = last_error[:1024]
    await db.commit()


async def delete_assignment(db: AsyncSession, assignment: SyncAssignment) -> None:
    await db.delete(assignment)
    await db.commit()


def input_capacity(device) -> int:
    """Audio input channels a stagebox occupies on the dSnake bus."""
    if device is None:
        return 0
    ports = (getattr(device, "attributes", None) or {}).get("ports") or []
    counts = [
        int(port.get("channels") or 0)
        for port in ports
        if str(port.get("direction")) == "in" and str(port.get("signal")) == "audio"
    ]
    return max(counts, default=0)


async def build_snapshot(
    db: AsyncSession, *, job_id: UUID, list_id: UUID, revision: int
) -> AssignmentSnapshot | None:
    """Build the compact list the utility needs, via the same reader the exports use."""
    container = await audio_native.find_node(db, audio_native.LIST, list_id, job_id)
    if container is None:
        return None
    view = await graph_readers.load_channel_list(db, job_id, container.id)
    if view is None:
        return None
    channel_list, channels, outputs = view
    ordered = sorted(channels, key=lambda x: x.channel_number or 0)

    # DCA members are stored as channel strip ids on the list node; map them to
    # indices so the utility can write ch.N.grp.dca.<i> directly.
    from sqlalchemy import select

    from app.domains.graph.models import ConnectionEdge, GraphDevice

    nodes: dict[str, GraphDevice | None] = {
        str(c.id): await db.get(GraphDevice, c.id) for c in ordered
    }
    output_nodes: dict[str, GraphDevice | None] = {
        str(o.id): await db.get(GraphDevice, o.id) for o in outputs
    }

    # Resolve which dSnake family each stagebox uses from the graph cabling:
    # first dSnake socket on the console is the main bus, the second one (or a
    # stagebox chained off another) is the expansion bus.
    family_by_device: dict[str, str] = {}
    edge_scope = ConnectionEdge.job_id == job_id
    for edge in (await db.scalars(select(ConnectionEdge).where(edge_scope))).all():
        if "dsnake" not in f"{edge.src_port} {edge.dst_port}".lower():
            continue
        destination = await db.get(GraphDevice, edge.dst_device_id)
        if destination is None:
            continue
        if "mixer" in str(destination.kind):
            family = (
                "dSnakeExp" if "2" in edge.dst_port or "exp" in edge.dst_port.lower() else "dSnake"
            )
        else:
            family = "dSnakeExp"
        family_by_device[str(edge.src_device_id)] = family
    member_dcas: dict[str, list[int]] = {}
    for number, config in (channel_list.dca_config or {}).items():
        try:
            index = int(number)
        except (TypeError, ValueError):
            continue
        for member in (config or {}).get("members") or []:
            member_dcas.setdefault(str(member), []).append(index)

    # Walk the dSnake chain to give every stagebox its own channel range.
    base_by_device: dict[str, int] = {}
    main_id = next(
        (
            str(edge.src_device_id)
            for edge in (await db.scalars(select(ConnectionEdge).where(edge_scope))).all()
            if "dsnake" in edge.dst_port.lower()
            and "2" not in edge.dst_port
            and "exp" not in edge.dst_port.lower()
        ),
        None,
    )
    if main_id is not None:
        base_by_device[main_id] = 0
        cursor = input_capacity(await db.get(GraphDevice, uuid.UUID(main_id)))
        edges = (await db.scalars(select(ConnectionEdge).where(edge_scope))).all()
        expansions = [
            str(edge.src_device_id)
            for edge in edges
            if "dsnake" in f"{edge.src_port} {edge.dst_port}".lower()
            and str(edge.src_device_id) != main_id
            and str(edge.src_device_id) not in base_by_device
        ]
        for device_id in expansions:
            base_by_device[device_id] = cursor
            cursor += input_capacity(await db.get(GraphDevice, uuid.UUID(device_id)))

    # The chain resolver (audio/dsnake.py) knows the true cable order, so a box behind another
    # box's expander port continues after it; where it resolves a box it wins over the flat
    # estimate above.
    all_devices = (await db.scalars(select(GraphDevice).where(GraphDevice.job_id == job_id))).all()
    all_edges = (await db.scalars(select(ConnectionEdge).where(edge_scope))).all()
    for chain in dsnake.resolve_chains(all_devices, all_edges):
        for hop in chain.hops:
            base_by_device[hop.device_id] = hop.in_offset

    def channel_keys(channel) -> list[str]:
        node = nodes.get(str(channel.id))
        keys = [str(channel.id)]
        if node is not None:
            legacy = (node.attributes or {}).get("legacy_id")
            if legacy is not None:
                keys.append(str(legacy))
        return keys

    def first_patch(channel) -> str:
        node = nodes.get(str(channel.id))
        if node is None:
            return ""
        points = (node.attributes or {}).get("points") or []
        if not points:
            return ""
        point = sorted(points, key=lambda p: p.get("position") or 0)[0]
        return str(point.get("connector") or point.get("patch_label") or "")

    async def patch_device(channel) -> tuple[str, str, int]:
        node = nodes.get(str(channel.id))
        if node is None:
            return "", "", 0
        points = (node.attributes or {}).get("points") or []
        if not points:
            return "", "", 0
        point = sorted(points, key=lambda p: p.get("position") or 0)[0]
        device_id = point.get("device_id")
        if not device_id:
            return "", "", 0
        device = await db.get(GraphDevice, uuid.UUID(str(device_id)))
        return (
            (device.name if device is not None else "") or "",
            family_by_device.get(str(device_id), ""),
            base_by_device.get(str(device_id), 0),
        )

    def first_patch_label(channel) -> str:
        node = nodes.get(str(channel.id))
        if node is None:
            return ""
        points = (node.attributes or {}).get("points") or []
        if not points:
            return ""
        point = sorted(points, key=lambda p: p.get("position") or 0)[0]
        return str(point.get("patch_label") or "")

    # A stereo link names its partner by id; Link needs the partner's channel number.
    number_by_id = {str(c.id): c.channel_number or 0 for c in ordered}

    return AssignmentSnapshot(
        job_id=job_id,
        list_id=list_id,
        list_name=channel_list.name or "",
        console_model=channel_list.mixer_product_name or "",
        channels=[
            ChannelSnapshot(
                channel_number=c.channel_number or 0,
                name=c.source_label or "",
                color=c.color_code or "",
                phantom_power=bool(getattr(c, "phantom_power", False)),
                dca=sorted(
                    {index for key in channel_keys(c) for index in member_dcas.get(key, [])}
                ),
                patch=first_patch(c),
                patch_label=first_patch_label(c),
                patch_device=(await patch_device(c))[0],
                patch_family=(await patch_device(c))[1],
                patch_base=(await patch_device(c))[2],
                tap_point=getattr(c, "tap_point", None) or "",
                stereo_role=(
                    (getattr(c, "stereo_link_role", None) or "")
                    if getattr(c, "is_stereo_linked", False)
                    else ""
                ),
                stereo_partner=(
                    number_by_id.get(str(getattr(c, "stereo_partner_id", None) or ""), 0)
                    if getattr(c, "is_stereo_linked", False)
                    else 0
                ),
            )
            for c in ordered
        ],
        outputs=[
            {
                "position": o.position or 0,
                "name": o.name or "",
                "color": getattr(o, "color_code", None) or "",
                # output_view defaults a missing role to "aux"; read the raw
                # node so a plain mix stays a mix on the console side.
                "role": (
                    (output_nodes.get(str(o.id)).attributes or {}).get("role")
                    if output_nodes.get(str(o.id)) is not None
                    else None
                )
                or "",
                "mode": getattr(o, "mode", None) or "mono",
            }
            for o in sorted(outputs, key=lambda x: x.position or 0)
        ],
        dcas=[
            DcaSnapshot(
                index=int(number),
                name=str((config or {}).get("name") or ""),
                color=str((config or {}).get("color") or ""),
            )
            for number, config in sorted(
                (channel_list.dca_config or {}).items(),
                key=lambda item: int(item[0]) if str(item[0]).isdigit() else 0,
            )
            if str(number).isdigit()
        ],
        fx=[
            FxSnapshot(index=index, name=str((engine or {}).get("name") or ""))
            for index, engine in enumerate(channel_list.fx_config or [])
            if isinstance(engine, dict)
        ],
        revision=revision,
    )
