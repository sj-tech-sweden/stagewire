"""The sockets of every box, by port, with what uses each (issue #335).

What a label shows comes from the patching occupancy (``patching.socket_rows``), the same data the
socket picker and the 409 checks read, so a label never disagrees with the patch: a socket used
through a chain point, the soft patch (``dsp_source`` / ``direct_out``), a bus endpoint or a
hand-drawn cable all count, and so does the R socket of a wide strip.

This is only the data. The labels are designs that the browser draws and prints (the label editor
of @sj-tech-sweden/ui and @sj-tech-sweden/label-printing); ``label_items`` hands them what they
show, and a design's repeated part ``sockets`` is made from the strips here.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domains.graph import patching
from app.domains.graph.models import GraphDevice


@dataclass
class Cell:
    socket: int
    text: str  # what uses the socket ("Ch 3 Kick"); "" when free


@dataclass
class Strip:
    port_id: str
    label: str  # the port's name ("XLR in", "Inputs")
    direction: str  # in | out
    cells: list[Cell] = field(default_factory=list)

    @property
    def used(self) -> int:
        return sum(1 for c in self.cells if c.text)


@dataclass
class Box:
    id: str  # the graph node id (the share view's device id)
    name: str
    strips: list[Strip] = field(default_factory=list)

    @property
    def used(self) -> int:
        return sum(s.used for s in self.strips)

    @property
    def sockets(self) -> int:
        return sum(len(s.cells) for s in self.strips)


def _cell_text(row: dict) -> str:
    """The socket's users, once each ("Ch 3 Kick"; a split source "Ch 3 Kick / Ch 40 Kick")."""
    seen: list[str] = []
    for occupant in row["occupants"]:
        label = (occupant.get("label") or "").strip()
        if label and label not in seen:
            seen.append(label)
    return " / ".join(seen)


def boxes(occupancy: patching.Occupancy, devices: list[GraphDevice]) -> list[Box]:
    """Every gear device with an audio socket, its ports as strips, sorted by name."""
    out = []
    for device in devices:
        if not patching._is_gear(device):
            continue
        strips: dict[str, Strip] = {}
        for row in patching.socket_rows(occupancy, device):
            if row["signal"] not in (None, "audio"):
                continue
            strip = strips.setdefault(
                row["port_id"], Strip(row["port_id"], row["label"], row["direction"])
            )
            strip.cells.append(Cell(row["socket"], _cell_text(row)))
        if strips:
            out.append(Box(str(device.id), device.name or "", list(strips.values())))
    out.sort(key=lambda b: (b.name.lower(), b.id))
    return out
