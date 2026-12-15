"""Stagebox labels for Brother QL label printers and similar (issue #335).

A PDF with one label per page at the roll's width (62 mm or 29 mm continuous DK rolls), so it
prints from the printer's normal driver: the page is the roll width across and as long as the
label needs. The text runs along the tape, which is how a strip is stuck under a row of sockets.

What a label shows comes from the patching occupancy (``patching.socket_rows``), the same data the
socket picker and the 409 checks read, so a label never disagrees with the patch: a socket used
through a chain point, the soft patch (``dsp_source`` / ``direct_out``), a bus endpoint or a
hand-drawn cable all count, and so does the R socket of a wide strip.

Three kinds of label, each optional:

- **box label**: the box's name, the job, and a QR code that opens the crew share view filtered
  to that box (``?device=<id>``);
- **port strip**: one strip per port that has a used socket, one cell per socket (socket number
  and what is plugged in), ``pitch`` mm apart so it can line up with the box's sockets;
- **cable labels**: one per used socket, the channel (or bus) and where it plugs in.

**Two ways to print**, as in stockwire-rental: the PDF for the system printer (any printer, its
normal driver), or straight to a Brother QL over WebUSB from the browser. For the second the
browser needs the labels as bitmaps at the print head's 300 dpi; ``rasterize`` renders them from
the same PDF, so both ways print the very same labels.
"""

from __future__ import annotations

import base64
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from io import BytesIO

import pypdfium2 as pdfium
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from app.domains.graph import patching
from app.domains.graph.models import GraphDevice

ROLLS_MM = (62, 29)
MARGIN_MM = 2.5
# The longest label a QL prints in one go (Brother: 1 m on continuous rolls). A longer port strip
# is cut into pieces at a cell boundary, each with its own header; it also keeps a direct print's
# canvas well inside the browser's limit.
MAX_LABEL_MM = 1000
FONT = "Helvetica"
BOLD = "Helvetica-Bold"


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


# --- drawing ----------------------------------------------------------------------------------


def fit(text: str, font: str, size: float, width: float, smallest: float = 5) -> tuple[str, float]:
    """``text`` at the largest size up to ``size`` that fits ``width`` points; below ``smallest``
    it is cut with an ellipsis at that size instead."""
    if not text:
        return "", size
    natural = stringWidth(text, font, size)
    if natural <= width:
        return text, size
    scaled = size * width / natural
    if scaled >= smallest:
        return text, scaled
    cut = text
    while cut and stringWidth(cut + "…", font, smallest) > width:
        cut = cut[:-1]
    return (cut.rstrip() + "…") if cut else "", smallest


def two_lines(text: str, font: str, size: float, width: float) -> list[str]:
    """Wrap ``text`` onto at most two lines of ``width`` points at ``size`` (the rest of the words
    go on the second line, which ``fit`` then shrinks or cuts)."""
    words = text.split()
    first = ""
    while words and stringWidth(f"{first} {words[0]}".strip(), font, size) <= width:
        first = f"{first} {words.pop(0)}".strip()
    if not first:  # one long word: let fit() handle it on one line
        return [text]
    return [first, " ".join(words)] if words else [first]


def _qr(c: canvas.Canvas, url: str, x: float, y: float, side: float) -> None:
    widget = QrCodeWidget(url, barLevel="M")
    x0, y0, x1, y1 = widget.getBounds()
    drawing = Drawing(side, side, transform=[side / (x1 - x0), 0, 0, side / (y1 - y0), 0, 0])
    drawing.add(widget)
    renderPDF.draw(drawing, c, x, y)


class _Labels:
    """One page per label, ``roll`` mm across; ``page(length)`` starts one rotated so x runs
    along the tape (0..length) and y across it (0..roll)."""

    def __init__(self, roll_mm: int):
        self.buffer = BytesIO()
        self.c = canvas.Canvas(self.buffer)
        self.across = roll_mm * mm
        self.margin = MARGIN_MM * mm
        self.started = False

    def page(self, length: float) -> canvas.Canvas:
        c = self.c
        if self.started:
            c.showPage()
        self.started = True
        c.setPageSize((self.across, length))
        c.translate(self.across, 0)
        c.rotate(90)
        return c

    def finish(self) -> bytes:
        if not self.started:
            self.page(20 * mm)
        self.c.save()
        return self.buffer.getvalue()


def _box_label(out: _Labels, box: Box, job_title: str, qr_url: str | None) -> None:
    across, m = out.across, out.margin
    inner = across - 2 * m
    qr_side = inner if qr_url else 0
    name_size = inner * 0.32
    sub_size = inner * 0.14
    text_width = max(
        stringWidth(box.name, BOLD, name_size),
        stringWidth(job_title, FONT, sub_size),
        40 * mm,
    )
    text_width = min(text_width, 160 * mm)
    gap = 3 * mm if qr_url else 0
    c = out.page(2 * m + qr_side + gap + text_width)
    if qr_url:
        _qr(c, qr_url, m, m, qr_side)
    x = m + qr_side + gap
    name, size = fit(box.name, BOLD, name_size, text_width)
    c.setFont(BOLD, size)
    c.drawString(x, across - m - size * 0.85, name)
    title, tsize = fit(job_title, FONT, sub_size, text_width)
    c.setFont(FONT, tsize)
    c.drawString(x, m + tsize * 0.3, title)


def _strip(out: _Labels, box: Box, strip: Strip, pitch: float) -> None:
    across, m = out.across, out.margin
    inner = across - 2 * m
    head_size = min(inner * 0.16, 10)
    head = f"{box.name} · {strip.label}"
    # the port's name is a narrow first cell, read across the tape so the cells keep their pitch
    head_cell = head_size * 2.2
    per_piece = max(1, int((MAX_LABEL_MM * mm - 2 * m - head_cell) // pitch))
    for start in range(0, len(strip.cells), per_piece):
        _strip_piece(out, head, strip.cells[start : start + per_piece], pitch, head_size, head_cell)


def _strip_piece(
    out: _Labels, head: str, cells: list[Cell], pitch: float, head_size: float, head_cell: float
) -> None:
    across, m = out.across, out.margin
    inner = across - 2 * m
    head_width = min(stringWidth(head, BOLD, head_size), 60 * mm) + 2 * mm
    c = out.page(2 * m + head_cell + pitch * len(cells))
    c.saveState()
    c.translate(m + head_cell * 0.7, m)
    c.rotate(90)
    text, size = fit(head, BOLD, head_size, min(head_width, inner))
    c.setFont(BOLD, size)
    c.drawString(0, 0, text)
    c.restoreState()
    c.setLineWidth(0.4)
    number_size = min(inner * 0.3, pitch * 0.55)
    text_size = min(inner * 0.16, 9)
    for index, cell in enumerate(cells):
        x = m + head_cell + index * pitch
        c.rect(x, m, pitch, inner)
        c.setFont(BOLD, number_size)
        c.drawCentredString(x + pitch / 2, across - m - number_size * 0.95, str(cell.socket))
        if not cell.text:
            continue
        width = pitch - 1.5 * mm
        lines = two_lines(cell.text, FONT, text_size, width)
        # centred in the space under the socket number
        free_top = across - m - number_size * 1.15
        block = text_size * 1.1 * len(lines)
        y = m + (free_top - m + block) / 2 - text_size * 0.9
        for line in lines:
            line, size = fit(line, FONT, text_size, width, smallest=4)
            c.setFont(FONT, size)
            c.drawCentredString(x + pitch / 2, y, line)
            y -= text_size * 1.1


def _cable(out: _Labels, title: str, where: str) -> None:
    across, m = out.across, out.margin
    inner = across - 2 * m
    title_size = inner * 0.36
    where_size = inner * 0.2
    width = min(
        max(stringWidth(title, BOLD, title_size), stringWidth(where, FONT, where_size), 25 * mm),
        90 * mm,
    )
    c = out.page(2 * m + width)
    text, size = fit(title, BOLD, title_size, width)
    c.setFont(BOLD, size)
    c.drawString(m, across - m - size * 0.85, text)
    text, size = fit(where, FONT, where_size, width)
    c.setFont(FONT, size)
    c.drawString(m, m + size * 0.3, text)


def render(
    chosen: list[Box],
    *,
    roll_mm: int = 62,
    pitch_mm: float = 20,
    job_title: str = "",
    box_label: bool = True,
    strips: bool = True,
    cables: bool = False,
    qr_url: Callable[[Box], str] | None = None,
) -> bytes:
    """The labels for ``chosen`` boxes, in order: per box its box label, then its port strips
    (ports with a used socket), then its cable labels (used sockets)."""
    out = _Labels(roll_mm)
    for box in chosen:
        if box_label:
            _box_label(out, box, job_title, qr_url(box) if qr_url else None)
        if strips:
            for strip in box.strips:
                if strip.used:
                    _strip(out, box, strip, pitch_mm * mm)
        if cables:
            for strip in box.strips:
                for cell in strip.cells:
                    if cell.text:
                        _cable(out, cell.text, f"{box.name} {strip.label} {cell.socket}")
    return out.finish()


PRINT_DPI = 300  # the QL print head
# pdfium is not thread-safe, and the route renders in a worker thread (it is CPU work)
_PDFIUM = threading.Lock()


def rasterize(pdf: bytes, dpi: int = PRINT_DPI) -> list[dict]:
    """Every page of a label PDF as a black-and-white PNG at the printer's resolution, in order:
    ``{"png": base64, "width": px across the roll, "height": px along it}``.

    The browser crops the width to the head's printable dots (the roll's unprintable edges fall in
    the label margin, ``MARGIN_MM``) and sends each one as a raster job; the length is kept, so a
    strip's socket pitch prints true to size. A hard threshold, not dithering: the labels are black
    text and lines, which dithering would only fray.
    """
    out = []
    with _PDFIUM:
        return _rasterize(pdf, dpi, out)


def _rasterize(pdf: bytes, dpi: int, out: list[dict]) -> list[dict]:
    document = pdfium.PdfDocument(pdf)
    try:
        for page in document:
            image = page.render(scale=dpi / 72).to_pil().convert("L")
            mono = image.point(lambda v: 255 if v >= 160 else 0).convert("1")
            buffer = BytesIO()
            mono.save(buffer, format="PNG", optimize=True)
            out.append(
                {
                    "png": base64.b64encode(buffer.getvalue()).decode("ascii"),
                    "width": mono.width,
                    "height": mono.height,
                }
            )
    finally:
        document.close()
    return out
