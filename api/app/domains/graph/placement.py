"""Where an object on the plot sits in 3D: elevation, vertical size, pitch, roll (#269, 4e).

The plan already holds x / y (``canvas_x_cm`` / ``canvas_y_cm``), the yaw (``canvas_rotation``,
clockwise in the plan, 0 = facing up the plan) and the floor it stands on (``canvas_level``). Four
columns add the rest, for every graph device (gear, plot elements, fixtures alike):

- ``canvas_elevation_cm``: the height of the object's **bottom** above the floor of its level, so
  0 is standing on it. NULL = not set: the type's default (``default_elevation``), which for a main
  speaker is the old default mount height and is flagged as assumed by the acoustics.
- ``size_z_cm``: the object's own vertical size (the plan's ``width_cm`` / ``depth_cm``
  attributes are its footprint). NULL = the type's default (``DEFAULT_SIZE_Z_CM``). For a
  projection screen it is the picture height, which the throw check uses only when it is set.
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

The footprint's front-to-back size was the attribute ``height_cm``, a name that reads like the
vertical height. It is ``depth_cm`` now; ``lift_legacy`` moves an incoming ``height_cm`` into it
(any write: older clients, old snapshots, the plot-element and device APIs' old field). A
projection screen is the exception: the plan draws it as a thin strip and its ``height_cm`` was the
picture height, so for a screen it moves into ``size_z_cm``. ``legacy_view`` reports
``height_cm`` back for older readers.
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
    # a performer on the plot is drawn as a 1.75 m person in 3D
    "performer": 175.0,
    # a choir is drawn as rows of 1.75 m singers
    "choir": 175.0,
    # a projection screen's picture, for the 3D view only (the throw check needs a stored height)
    "screen": 200.0,
    # what the 3D view draws with a built-in model (web utils/plotModels.js): its usual height
    "table": 74.0,
    "chair": 85.0,
    "bench": 46.0,
    "microphone": 150.0,
    "mic_condenser": 150.0,
    "mic_lavalier": 10.0,
    "mic_boundary": 3.0,
    "mic_clip": 5.0,
    "stagebox": 14.0,
    "stagebox_digital": 14.0,
    "split": 14.0,
    "di": 5.0,
    "multicore": 10.0,
    "wireless_receiver": 14.0,
    "iem_transmitter": 14.0,
    "amp_rack": 70.0,
    "power_distro": 45.0,
    "network_switch": 5.0,
    "mixer": 20.0,
    "switcher": 16.0,
    "drum_kit": 120.0,
    "drum_riser": 40.0,
    "electric_guitar": 105.0,
    "acoustic_guitar": 110.0,
    "bass_guitar": 120.0,
    "upright_bass": 182.0,
    "guitar_amp": 50.0,
    "keyboard": 12.0,
    "grand_piano": 102.0,
    "dj_rig": 10.0,
    "laptop_tracks": 25.0,
    "vocal_mic_stand": 150.0,
    "wireless_handheld": 5.0,
    "lectern": 118.0,
    "horn_brass": 50.0,
    "bowed_string": 120.0,
    "floor_wedge": 35.0,
    "iem_station": 14.0,
    "stagebox_drop": 14.0,
    "pa_speaker": 60.0,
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
LEGACY_KEYS = ("tilt_deg", "mount_height_cm", "height_cm")
DEFAULT_DEPTH_CM = 60.0  # a plot element's footprint depth when none is stored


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


def is_screen(device: Any) -> bool:
    """A projection screen on the plot (not video gear of kind ``screen``, whose box is plain)."""
    attrs = getattr(device, "attributes", None) or {}
    return getattr(device, "kind", "") == "plot_element" and attrs.get("element_type") == "screen"


def lift_legacy(device: GraphDevice) -> None:
    """Move the old attributes into their new homes: ``height_cm`` into ``depth_cm`` (a screen's
    into ``size_z_cm``), ``tilt_deg`` / ``mount_height_cm`` into the placement columns. An
    incoming old name is always a fresh write, so it wins over what is stored. A mount height of 0
    meant "not set" and leaves the elevation as it is. The size goes first: the mount height is
    turned into a bottom with it."""
    attrs = device.attributes or {}
    if not any(key in attrs for key in LEGACY_KEYS):
        return
    attrs = dict(attrs)
    if "height_cm" in attrs:
        old = _number(attrs.pop("height_cm"))
        if old is not None and old > 0:
            if is_screen(device):
                device.size_z_cm = old
            else:
                attrs["depth_cm"] = old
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


def depth_of(device: Any) -> float:
    attrs = getattr(device, "attributes", None) or {}
    stored = _number(attrs.get("depth_cm"))
    return stored if stored is not None and stored > 0 else DEFAULT_DEPTH_CM


def legacy_view(device: Any) -> dict:
    """The old names as the plot-element read model, the acoustics and older clients have always
    read them: ``tilt_deg`` and ``mount_height_cm`` (centre, 0 = not set) from the columns, and
    ``height_cm`` = the footprint depth (a screen's picture height when one is set)."""
    elevation = getattr(device, "canvas_elevation_cm", None)
    stored_z = getattr(device, "size_z_cm", None)
    return {
        "tilt_deg": float(getattr(device, "canvas_pitch", 0.0) or 0.0),
        "mount_height_cm": 0.0 if elevation is None else elevation + size_z_of(device) / 2,
        "height_cm": float(stored_z) if is_screen(device) and stored_z else depth_of(device),
    }
