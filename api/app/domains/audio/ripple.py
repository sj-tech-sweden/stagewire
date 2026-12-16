"""Ripple patch (issue #331): step a hand-patched chain onto the rows after it, one socket per row.

The engineer patches the first row's chain by hand (Kick -> SB1 In 1 -> split A 1 -> console 1),
selects the rows after it, and every hop of every row steps forward: Snare gets SB1 In 2 -> split
A 2 -> console 2, and so on. This module is the rule set, kept pure (plain dicts in, plain dicts
out) so every rule has a unit test. The route in ``console_router`` loads the rows, writes the plan
and checks it against the one socket rule (``patching.Occupancy``).

A wrong automatic patch is worse than patching by hand, so the planner refuses rather than guesses
(``Refused``, with every reason):

1. **The template is fully explicit.** Every socket the chain needs is set on the template:
   - a channel: every hop's input, and every hop's output except the last (the last hop feeds the
     strip; its output is stepped only when it is set, e.g. a split's thru);
   - a bus: every hop below the console's own (root) point. A hop fed by the console itself may
     leave its input unset (the bus arrives over the console's own link); a hop that feeds another
     hop needs its output; a leaf's output is stepped when set (where the bus leaves the system).
   The bus root point is never stepped.
2. **Every stepped socket can step.** The port exists on the hop's device and has more than one
   socket. A one-socket port (a DI box, a wedge) would need another device per row, so it is a
   refusal, not an overflow: sockets are never added to a device. Two stepped sides may not share
   one port (they would step onto each other).
3. **Rows have the same shape.** A row with no chain gets a copy of the template's. A row with a
   chain must run through the same devices in the same order (and, for a bus, branch the same
   way); anything else, a partial chain included, is refused with the row named: the user
   finishes or clears it by hand (a partial chain is never completed from the template).
4. **Forward only, one socket per row.** Rows are taken in channel (bus) order and must come after
   the template. Each stepped side has a cursor that starts right after the template's sockets.
5. **Stereo.** A native stereo channel (one strip, ``stereo`` without a partner) or a stereo bus
   takes two sockets on every stepped side, L on an odd socket: an even cursor skips one socket
   (reported as a gap). An LCR bus takes three, with no alignment. A linked stereo pair is two
   rows and steps normally. The template's own stereo L must be odd.
6. **Out of sockets.** A row fits when every stepped side has its sockets. Rows fit as a prefix: the
   first row that does not fit ends the plan. The plan names each port that runs out, how far it
   would need to go and how many sockets are missing; the caller then patches the rows that fit or
   nothing.
7. **The soft patch follows the chain.** A channel whose template ``dsp_source`` is the input of one
   of its hops gets the same hop's new input as its ``dsp_source``. A template soft patch off its
   own chain is refused. A bus's output endpoints follow the hops they sit on, each the row's width.
   A row with a soft patch (channel) or outputs (bus) of its own when the template has none is
   refused: they would stay on the row's old sockets or be dropped.
8. **Labels.** A hop's ``patch_label`` that is empty or names another socket ("In 4" for In 3) is
   rewritten to "In N" for a channel (as ``patching.patch`` does), cleared for a bus; a typed
   label without a number is kept.

9. **A similar device (#332).** When the caller adds a device like one that runs out (``twins``:
   the original's id -> the new device's id, same model, same ports, wired like it), the first row
   that would not fit on the original moves *all* of the original's stepped sides onto the new
   device, from its first socket (odd, so a stereo pair stays aligned), and every later row
   follows there. Sides on other devices keep stepping as before, so a console that runs out
   still overflows. A row's chain then runs through the new device in the original's place.

What the planner does not decide: whether a socket is taken (the route checks the occupancy, with
``move``; it holds a wide row's R (and C) sockets too, see ``patching.Occupancy._add``), and
whether to patch the rows that fit (the caller's ``fit_only``).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

from app.domains.audio import console

CHANNEL = "channel"
BUS = "bus"


class Refused(ValueError):
    """The plan is ambiguous or impossible: every reason, for the user to fix by hand first."""

    def __init__(self, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


@dataclass
class Row:
    """A channel or bus as the planner sees it."""

    id: str
    label: str
    number: int  # channel number, or the bus's position in the list
    width: int  # sockets per stepped side: 1, 2 (native stereo / stereo bus), 3 (LCR)
    points: list[dict]  # attributes.points
    dsp_source: dict | None = None  # channels
    out_endpoints: list[dict] = field(default_factory=list)  # buses


@dataclass
class Port:
    """What the planner needs of a port: its socket count and names for messages."""

    sockets: int
    device_name: str
    label: str


# (device id, port id) -> Port, or None when the device or port does not exist / is not gear
PortLookup = Callable[[str, str], "Port | None"]
# device id -> its name, for a message about a hop that names no port
NameLookup = Callable[[str], str]


@dataclass(frozen=True)
class Side:
    """One stepped socket of the template: hop ``index``'s input or output."""

    index: int
    direction: str  # in | out
    device_id: str
    port_id: str
    socket: int  # the template's socket

    @property
    def port_key(self) -> str:
        return "in_port" if self.direction == "in" else "out_port"

    @property
    def socket_key(self) -> str:
        return "in_socket" if self.direction == "in" else "out_socket"


def width_of_channel(attrs: dict) -> int:
    """A native stereo strip takes two sockets; a leg of a linked pair is its own mono row."""
    return 2 if attrs.get("stereo") and not attrs.get("stereo_channel") else 1


def width_of_bus(attrs: dict) -> int:
    return console.bus_width(attrs.get("mode"))


def sorted_points(points: list[dict] | None) -> list[dict]:
    return sorted(points or [], key=lambda p: p.get("position") or 0)


def parents(points: list[dict], kind: str) -> list[int | None]:
    """Each point's parent index: the previous hop in a channel, the branch parent in a bus."""
    if kind == CHANNEL:
        return [None, *range(len(points) - 1)] if points else []
    index = {p.get("point_id"): i for i, p in enumerate(points)}
    out: list[int | None] = []
    for i, point in enumerate(points):
        if i == 0:
            out.append(None)
            continue
        parent = index.get(point.get("parent_id")) if point.get("parent_id") else 0
        # an unknown parent reads as the hop before it, as ``patching.Occupancy._bus`` does
        out.append(parent if parent is not None and parent < i else i - 1)
    return out


def stepped_sides(template: Row, kind: str, ports: PortLookup, names: NameLookup) -> list[Side]:
    """Rules 1 and 2: the template's sockets that step, or ``Refused`` with every gap."""
    points = sorted_points(template.points)
    if not points:
        raise Refused([f"Patch {template.label}'s chain by hand first: it has no hops"])
    reasons: list[str] = []
    up = parents(points, kind)
    has_child = {p for p in up if p is not None}
    last = len(points) - 1
    sides: list[Side] = []
    for i, point in enumerate(points):
        if kind == BUS and i == 0:
            continue  # the console's own point: where the bus starts, never stepped
        name = names(str(point.get("device_id")))
        for direction in ("in", "out"):
            port_id = point.get(f"{direction}_port")
            if kind == CHANNEL:
                required = direction == "in" or i < last
            else:
                required = up[i] != 0 if direction == "in" else i in has_child
            if not port_id:
                if required:
                    reasons.append(
                        f"{name} has no exact {direction}put socket in {template.label}'s chain"
                    )
                continue
            port = ports(str(point["device_id"]), str(port_id))
            if port is None:
                reasons.append(f"{name} has no port {port_id!r}")
                continue
            socket = int(point.get(f"{direction}_socket") or 1)
            if port.sockets < 2:
                reasons.append(
                    f"{port.device_name} {port.label} has one socket: every row would need "
                    "its own device there, so patch it by hand"
                )
                continue
            if template.width == 2 and socket % 2 == 0:
                reasons.append(
                    f"{template.label} is stereo but starts on {port.device_name} {port.label} "
                    f"{socket}: a stereo pair starts on an odd socket"
                )
                continue
            sides.append(Side(i, direction, str(point["device_id"]), str(port_id), socket))
    seen: dict[tuple[str, str], Side] = {}
    for side in sides:
        key = (side.device_id, side.port_id)
        if key in seen:
            port = ports(*key)
            reasons.append(
                f"{port.device_name if port else 'A device'} {port.label if port else key[1]} is "
                f"used twice in {template.label}'s chain, so the rows would step onto each other"
            )
        seen[key] = side
    if reasons:
        raise Refused(reasons)
    return sides


def _shape(points: list[dict], kind: str) -> list[tuple[str, int | None]]:
    return list(zip([str(p.get("device_id")) for p in points], parents(points, kind), strict=True))


def check_rows(template: Row, rows: list[Row], kind: str) -> None:
    """Rules 3, 4 and 7: same shape (or no chain yet), after the template, each row once, and no
    soft patch or bus output of its own that the template has no counterpart for (it would be
    left on the row's old socket, or dropped: neither is the template's patch)."""
    reasons: list[str] = []
    shape = _shape(sorted_points(template.points), kind)
    seen: set[str] = set()
    for row in rows:
        if row.id == template.id:
            reasons.append(f"{row.label} is the row being copied")
            continue
        if row.id in seen:
            reasons.append(f"{row.label} is chosen twice")
            continue
        seen.add(row.id)
        if row.number <= template.number:
            reasons.append(
                f"{row.label} comes before {template.label}: ripple patch steps forward only"
            )
        if kind == CHANNEL and not template.dsp_source and row.dsp_source:
            reasons.append(
                f"{row.label} has a soft patch and {template.label} has none: "
                f"soft patch {template.label} first"
            )
        if kind == BUS and not template.out_endpoints and row.out_endpoints:
            reasons.append(
                f"{row.label} has outputs and {template.label} has none: "
                f"patch {template.label}'s output first"
            )
        points = sorted_points(row.points)
        if points and _shape(points, kind) != shape:
            reasons.append(
                f"{row.label}'s chain runs through other devices than {template.label}'s: "
                "clear it or patch it by hand"
            )
    if reasons:
        raise Refused(reasons)


def _soft_hop(template: Row, sides: list[Side]) -> int | None:
    """Rule 7: the hop whose input is the template's soft patch (None: no soft patch)."""
    ref = template.dsp_source
    if not isinstance(ref, dict) or not ref.get("device_id"):
        return None
    for side in sides:
        if (
            side.direction == "in"
            and side.device_id == str(ref.get("device_id"))
            and side.port_id == str(ref.get("port_id"))
            and side.socket == int(ref.get("socket") or 1)
        ):
            return side.index
    raise Refused(
        [f"{template.label}'s soft patch is not on its chain: patch it on its last hop first"]
    )


def _endpoint_hops(template: Row, sides: list[Side]) -> list[int]:
    """Rule 7 for a bus: the hop each output endpoint sits on, or ``Refused``."""
    hops: list[int] = []
    for endpoint in template.out_endpoints or []:
        refs = endpoint.get("refs") or []
        first = refs[0] if refs else {}
        side = next(
            (
                s
                for s in sides
                if s.direction == "out"
                and s.device_id == str(first.get("device_id"))
                and s.port_id == str(first.get("port_id"))
                and s.socket == int(first.get("socket") or 1)
            ),
            None,
        )
        if side is None or endpoint.get("side") or len(refs) != template.width:
            raise Refused(
                [
                    f"{template.label}'s output is not on its chain as a whole: "
                    "patch it on its last hop first"
                ]
            )
        hops.append(side.index)
    return hops


def _label(point: dict, socket: int, kind: str) -> str:
    label = point.get("patch_label") or ""
    number = console.parse_socket(label)
    if kind == CHANNEL:
        return f"In {socket}" if not label or number not in (None, socket) else label
    return "" if number not in (None, socket) else label


def _copy(template_points: list[dict]) -> list[dict]:
    """The template's chain for a row that has none: fresh ids, no notes, branches kept."""
    ids = {p.get("point_id"): str(uuid.uuid4()) for p in template_points}
    copies = []
    for point in template_points:
        copy = {
            k: v
            for k, v in point.items()
            if k not in ("point_id", "notes", "revision", "parent_id")
        }
        copy.update(point_id=ids[point.get("point_id")], notes="", revision=1, patch_label="")
        if point.get("parent_id"):
            copy["parent_id"] = ids.get(point["parent_id"])
        elif "parent_id" in point:
            copy["parent_id"] = None
        copies.append(copy)
    return copies


def plan(
    template: Row,
    rows: list[Row],
    kind: str,
    ports: PortLookup,
    names: NameLookup,
    twins: dict[str, str] | None = None,
) -> dict:
    """The ripple plan, or ``Refused``. Nothing here reads or writes the database.

    Returns ``{rows, overflow, fits}``: ``rows`` in stepping order, each with ``fits``, its new
    ``points`` (and ``dsp_source`` / ``out_endpoints`` when they follow), the sockets each stepped
    side takes (``hops``) and the sockets skipped to keep a stereo pair odd (``gaps``);
    ``overflow`` names each port that runs out; ``fits`` counts the rows that fit (a prefix).
    ``twins`` (rule 9) names a new device per original that the rows may continue on; ``ports``
    must know the new devices' ports.
    """
    if kind not in (CHANNEL, BUS):
        raise ValueError(kind)
    if not rows:
        raise Refused(["Choose the rows to patch after the first one"])
    sides = stepped_sides(template, kind, ports, names)
    rows = sorted(rows, key=lambda r: r.number)
    check_rows(template, rows, kind)
    soft = _soft_hop(template, sides) if kind == CHANNEL else None
    endpoint_hops = _endpoint_hops(template, sides) if kind == BUS else []
    template_points = sorted_points(template.points)

    twins = twins or {}
    cursor = {s: s.socket + template.width for s in sides}
    needed = {s: s.socket + template.width - 1 for s in sides}
    # rule 9: the device each side is on now (the original, or its new twin once it ran out)
    device_of = {s: s.device_id for s in sides}
    out_rows: list[dict] = []
    fitting = True
    moved_sides: list[str] = []  # rule 9: a row's own socket that would silently change device

    def place(side: Side, width: int) -> tuple[int, int, bool]:
        """Where the row lands on ``side`` from its cursor: (start, end, skipped a socket)."""
        start = cursor[side]
        skipped = width == 2 and start % 2 == 0
        start += 1 if skipped else 0
        return start, start + width - 1, skipped

    for row in rows:
        width = max(row.width, 1)
        for original, twin in twins.items():
            on_original = [s for s in sides if device_of[s] == original]
            if any(place(s, width)[1] > ports(s.device_id, s.port_id).sockets for s in on_original):
                for side in on_original:  # the whole device moves on, from its first socket
                    device_of[side] = twin
                    cursor[side] = 1
                    needed[side] = 0
        hops = []
        gaps = []
        fits = True
        for side in sides:
            device_id = device_of[side]
            start, end, skipped = place(side, width)
            if skipped:
                gaps.append({"device_id": device_id, "port_id": side.port_id, "socket": start - 1})
            cursor[side] = end + 1
            needed[side] = max(needed[side], end)
            port = ports(device_id, side.port_id)
            if end > port.sockets:
                fits = False
            hops.append(
                {
                    "index": side.index,
                    "direction": side.direction,
                    "device_id": device_id,
                    "port_id": side.port_id,
                    "device": port.device_name,
                    "port": port.label,
                    "socket": start,
                    "sockets": list(range(start, end + 1)),
                }
            )
        moved_sides.extend(_unstepped_on_twin(row, hops))
        fitting = fitting and fits
        out_rows.append(
            {
                "id": row.id,
                "label": row.label,
                "number": row.number,
                "width": width,
                "fits": fitting,
                "hops": hops,
                "gaps": gaps,
                **(_row_write(row, template_points, hops, soft, endpoint_hops, kind)),
            }
        )
    if moved_sides:
        raise Refused(moved_sides)
    overflow = []
    for side in sides:
        port = ports(device_of[side], side.port_id)
        if needed[side] > port.sockets:
            overflow.append(
                {
                    "device_id": device_of[side],
                    "port_id": side.port_id,
                    "direction": side.direction,
                    "device": port.device_name,
                    "label": f"{port.device_name} {port.label}",
                    "sockets": port.sockets,
                    "needed": needed[side],
                    "missing": needed[side] - port.sockets,
                }
            )
    return {
        "rows": out_rows,
        "overflow": overflow,
        "fits": sum(1 for r in out_rows if r["fits"]),
    }


def _unstepped_on_twin(row: Row, hops: list[dict]) -> list[str]:
    """Rule 9: a hop moving to the new device takes its whole point there. A side of that point
    the ripple does not step (the row's own Out where the template has none) would then name a
    socket on the new device the row was never patched to, so the row is refused instead."""
    reasons = []
    for index, point in enumerate(sorted_points(row.points)):
        here = [h for h in hops if h["index"] == index]
        if not here or here[0]["device_id"] == str(point.get("device_id")):
            continue
        stepped = {h["direction"] for h in here}
        for direction in ("in", "out"):
            if direction not in stepped and point.get(f"{direction}_socket") is not None:
                reasons.append(
                    f"{row.label}'s {direction} on hop {index + 1} is not stepped by the ripple "
                    "and would move to the new device: clear it or patch it by hand"
                )
    return reasons


def _row_write(
    row: Row,
    template_points: list[dict],
    hops: list[dict],
    soft: int | None,
    endpoint_hops: list[int],
    kind: str,
) -> dict:
    """What is written for one row: its points with the stepped sockets, and what follows them."""
    own = sorted_points(row.points)
    points = [dict(p) for p in own] if own else _copy(template_points)
    for position, point in enumerate(points):
        point["position"] = position
    for hop in hops:
        point = points[hop["index"]]
        point["device_id"] = hop["device_id"]  # the new device in its original's place (rule 9)
        direction = hop["direction"]
        point[f"{direction}_port"] = hop["port_id"]
        point[f"{direction}_socket"] = hop["socket"]
        if direction == "in" or kind == BUS:
            point["patch_label"] = _label(point, hop["socket"], kind)
    if own:  # one write: each changed point gains one revision, however many sides stepped
        for index in {hop["index"] for hop in hops}:
            points[index]["revision"] = (points[index].get("revision") or 1) + 1
    out: dict = {"points": points}
    if kind == CHANNEL and soft is not None:
        hop = next(h for h in hops if h["index"] == soft and h["direction"] == "in")
        out["dsp_source"] = {
            "device_id": hop["device_id"],
            "port_id": hop["port_id"],
            "socket": hop["socket"],
        }
    if kind == BUS and endpoint_hops:
        old = row.out_endpoints or []
        endpoints = []
        for n, index in enumerate(endpoint_hops):
            hop = next(h for h in hops if h["index"] == index and h["direction"] == "out")
            refs = [
                {"device_id": hop["device_id"], "port_id": hop["port_id"], "socket": s}
                for s in hop["sockets"]
            ]
            endpoint_id = old[n].get("id") if n < len(old) else None
            endpoints.append({"id": endpoint_id or points[index]["point_id"], "refs": refs})
        out["out_endpoints"] = endpoints
    return out
