"""Where an object on the plot sits in 3D: elevation, vertical size, pitch, roll (#269, 4e).

The plan already holds x / y (``canvas_x_cm`` / ``canvas_y_cm``), the yaw (``canvas_rotation``,
clockwise in the plan, 0 = facing up the plan) and the floor it stands on (``canvas_level``). Four
columns add the rest, for every graph device (gear, plot elements, fixtures alike):

- ``canvas_elevation_cm``: the height of the object's **bottom** above the floor of its level, so
  0 is standing on it. NULL = not set: the type's default (``default_elevation``), which for a main
  speaker is the old default mount height and is flagged as assumed by the acoustics.
- ``size_z_cm``: the object's own vertical size (the plan's ``width_cm`` / ``height_cm`` are its
  footprint). NULL = the type's default (``DEFAULT_SIZE_Z_CM``).
- ``canvas_pitch``: degrees, positive tips the front down (a flown main aimed at the audience is
  positive, a wedge monitor aimed up at a performer negative).
- ``canvas_roll``: degrees about the object's front axis, positive turns its right side down. A
  cabinet laid on its side is +-90.

Rotations apply yaw, then pitch about the object's own left-right axis, then roll about its own
front axis (the web viewer's Euler order "YXZ" is the same thing).

Speakers used to keep two of these as plot-element attributes: ``tilt_deg`` (= pitch) and
``mount_height_cm`` (the height of the cabinet's **centre** above its floor, 0 = not set). Older
clients and the plot-element API still send those, so ``lift_legacy`` (run on every flush) moves
them into the columns: pitch = tilt, elevation = mount - size_z / 2. The plot-element read model
reports them back the same way (``legacy_view``), so the acoustics and older views see what they
always did.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.domains.graph.models import GraphDevice

# Vertical size (cm) when none is set: plot elements by element_type, the rest by graph kind.
DEFAULT_SIZE_Z_CM = {
    "speaker": 60.0,
    "speaker_main": 60.0,
    "speaker_sub": 60.0,
    "speaker_delay": 50.0,
    "speaker_side": 60.0,
    "speaker_column": 150.0,
    "monitor": 35.0,
    "riser": 40.0,
    "person": 175.0,
}
FALLBACK_SIZE_Z_CM = 50.0
# The acoustic default centre heights (acoustics.DEFAULT_MOUNT_HEIGHT_CM and
# DEFAULT_SUB_MOUNT_HEIGHT_CM; tests/test_placement.py keeps them equal). An unset elevation is
# derived from them so the 3D view, the roof warning and the level map put a speaker at one height.
LEGACY_MOUNT_DEFAULT_CM = 200.0
LEGACY_SUB_MOUNT_DEFAULT_CM = 40.0
SPEAKER_TYPES = frozenset(
    {"speaker", "speaker_main", "speaker_delay", "speaker_side", "speaker_column"}
)
LEGACY_KEYS = ("tilt_deg", "mount_height_cm")


def type_of(device: Any) -> str:
    attrs = getattr(device, "attributes", None) or {}
    return str(attrs.get("element_type") or getattr(device, "kind", "") or "")


def size_z_of(device: Any) -> float:
    """The vertical size in cm: the stored one, else the type's default."""
    stored = getattr(device, "size_z_cm", None)
    if stored is not None and stored > 0:
        return float(stored)
    return DEFAULT_SIZE_Z_CM.get(type_of(device), FALLBACK_SIZE_Z_CM)


def default_elevation(device: Any) -> float:
    """Bottom above the floor when none is set: a speaker centred at the acoustics' default
    height (a sub's is low, near the floor), everything else on the floor."""
    kind = type_of(device)
    if kind == "speaker_sub":
        return max(0.0, LEGACY_SUB_MOUNT_DEFAULT_CM - size_z_of(device) / 2)
    if kind in SPEAKER_TYPES:
        return max(0.0, LEGACY_MOUNT_DEFAULT_CM - size_z_of(device) / 2)
    return 0.0


def _number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed == parsed and abs(parsed) != float("inf") else None


def lift_legacy(device: GraphDevice) -> None:
    """Move ``tilt_deg`` / ``mount_height_cm`` attributes into the placement columns. A mount
    height of 0 meant "not set" and leaves the elevation as it is."""
    attrs = device.attributes or {}
    if not any(key in attrs for key in LEGACY_KEYS):
        return
    attrs = dict(attrs)
    tilt = _number(attrs.pop("tilt_deg", None))
    mount = _number(attrs.pop("mount_height_cm", None))
    if tilt is not None:
        device.canvas_pitch = max(-90.0, min(90.0, tilt))
    if mount is not None and mount > 0:
        device.canvas_elevation_cm = max(0.0, mount - size_z_of(device) / 2)
    device.attributes = attrs


@event.listens_for(Session, "before_flush")
def _lift_on_flush(session: Session, flush_context: Any, instances: Any) -> None:
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, GraphDevice):
            lift_legacy(obj)


def legacy_view(device: Any) -> dict:
    """``tilt_deg`` and ``mount_height_cm`` (centre, 0 = not set) as the plot-element read model
    and the acoustics have always read them, from the columns."""
    elevation = getattr(device, "canvas_elevation_cm", None)
    return {
        "tilt_deg": float(getattr(device, "canvas_pitch", 0.0) or 0.0),
        "mount_height_cm": 0.0 if elevation is None else elevation + size_z_of(device) / 2,
    }
