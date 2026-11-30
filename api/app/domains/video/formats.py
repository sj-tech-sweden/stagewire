"""Video signal-format parsing and graph-path validation.

Stagewire stores formats as compact strings (``1080p50``, ``1080i50``,
``2160p59.94``). A switcher with ``per_input_scalers = false`` is format-locked:
a source whose format differs from the switcher's system standard needs an
inline scaler/converter node on the path. With per-input scalers, mixed formats
are legal but still surfaced as informational issues.
"""

import re
from dataclasses import dataclass

_FORMAT_RE = re.compile(r"^(?P<width>\d{3,4})(?P<scan>[pi])(?P<rate>\d{2}(?:\.\d+)?)$")


@dataclass(frozen=True)
class VideoFormat:
    width: int
    height: int
    scan: str
    rate: float
    label: str

    @property
    def key(self) -> tuple[int, int, str, float]:
        return (self.width, self.height, self.scan, round(self.rate, 2))


def parse_format(value: str | None) -> VideoFormat | None:
    """Parse a format string; return None for unknown/free-text values."""
    if not value:
        return None
    text = str(value).strip().lower().replace(" ", "")
    match = _FORMAT_RE.match(text)
    if match is None:
        return None
    width = int(match.group("width"))
    height_options = {
        2160: 2160,
        1080: 1080,
        720: 720,
        480: 480,
        576: 576,
    }
    # 2160p50 is shorthand for 3840x2160; 1080p for 1920x1080.
    height = height_options.get(width, width)
    if width in (2160, 1080, 720):
        width = 3840 if width == 2160 else (1920 if width == 1080 else 1280)
    return VideoFormat(
        width=width,
        height=height,
        scan=match.group("scan"),
        rate=float(match.group("rate")),
        label=text,
    )


def formats_match(left: str | None, right: str | None) -> bool | None:
    """True/False when both parse, None when either is unknown."""
    first, second = parse_format(left), parse_format(right)
    if first is None or second is None:
        return None
    return first.key == second.key


CONVERTER_WORDS = ("scaler", "converter", "converts", "upscale", "downscale", "format convert")


def is_converter(name: str, kind: str, attributes: dict | None = None) -> bool:
    """A node that legitimately bridges incompatible formats."""
    attrs = attributes or {}
    if attrs.get("video_role") == "converter" or kind == "converter":
        return True
    text = f"{name or ''} {attrs.get('device_type') or ''} {attrs.get('role') or ''}".lower()
    return any(word in text for word in CONVERTER_WORDS)


def standards_of(attributes: dict | None) -> list[str]:
    attrs = attributes or {}
    values = attrs.get("system_standards") or []
    if isinstance(values, str):
        values = [values]
    standard = attrs.get("system_standard")
    if standard and standard not in values:
        values = [*values, standard]
    return [str(value) for value in values]


def port_formats(ports: list | None, port_id: str) -> list[str]:
    for port in ports or []:
        if str(port.get("id")) != str(port_id):
            continue
        values = port.get("formats") or []
        return [str(value) for value in values]
    return []
