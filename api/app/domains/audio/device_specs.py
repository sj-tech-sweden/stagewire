"""Device input and output counts, taken from a device's Stockwire product.

Field contract (Stockwire product ``specs`` object, all optional):
- ``inputs``: number of inputs.
- ``outputs``: number of outputs.
- ``connectors``: the connectors of the product. Either a list of names, for example
  ``["sdi", "hdmi"]`` (each counts as one bidirectional connector), or a list of groups
  ``{"connector": "xlr3", "direction": "in" | "out" | "both", "count": 8, "signal": "audio"}``
  (``count`` defaults to 1, ``signal`` is optional). Names are the Stagewire connector kinds
  (xlr3, xlr5, trs, speakon, dante, dsnake, aes50, madi, avb, ethernet, ethercon, fiber, sdi, hdmi,
  displayport, bnc, usb, dmx, powercon, schuko, cee16) or any text; an unknown name is kept as
  typed and joins the shared connector list when imported.

  In addition to the explicit ``connectors`` list, ``specs.mixer.expansion_ports`` and
  ``specs.stagebox.digital_io`` describe structured digital links (dSnake / Dante / AES50 /
  AVB / MADI) carrying separate input/output channel counts; each link is expanded into an
  ``in`` and/or ``out`` connector group whose ``connector`` is the protocol, so an imported
  mixer or stagebox actually gains those sockets.
- ``power_inlet``: how the product takes mains (``iec_c13``, ``attached_schuko``, ``powercon``,
  ``cee16`` or ``other``).

A manual override on the device wins, then these values, then the patch list.
"""

import math
import re
from collections.abc import Awaitable, Callable
from typing import Any

ProductFetcher = Callable[[str], Awaitable[dict | None]]


def _count(value: Any) -> int | None:
    if value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


DIRECTIONS = {
    "in": "in",
    "input": "in",
    "out": "out",
    "output": "out",
    "both": "both",
    "io": "both",
    "bidirectional": "both",
}
SIGNALS = {"audio", "video", "dmx", "power", "data"}

# The digital transports that ride over a network fabric (as opposed to console expansion cards
# like io_card/option_card/waves/other). A stagebox/mixer link on one of these carries audio *over*
# the network, so its link signal is ``data``; console cards stay ``audio``.
DIGITAL_TRANSPORTS = frozenset({"dsnake", "dante", "aes50", "avb", "madi"})


PORT_ROLES = frozenset({"uplink", "downlink", "monitor"})
DEVICE_CLASSES = frozenset({"stagebox", "mixer", "personal_monitor"})
MAX_CABLE_M = 1000.0


def chain_capabilities(port: dict) -> dict:
    """``{"role": ..., "max_cable_m": ...}`` for a catalog digital port; only the valid keys.

    ``role`` is one of uplink / downlink / monitor (see ``dsnake.py``) and ``max_cable_m`` a length
    in metres between 0 and 1000. Anything else is left out rather than rejected.
    """
    out: dict = {}
    role = port.get("role")
    if isinstance(role, str) and role in PORT_ROLES:
        out["role"] = role
    cable = port.get("max_cable_m")
    if not isinstance(cable, bool) and isinstance(cable, (int, float)) and 0 < cable <= MAX_CABLE_M:
        out["max_cable_m"] = float(cable)
    return out


def _expansion_connector_groups(ports: Any, in_key: str, out_key: str) -> list[dict]:
    """Turn structured digital links into connector groups.

    Both a mixer's ``expansion_ports`` (keys ``max_channels_in`` / ``max_channels_out``) and a
    stagebox's ``digital_io`` (keys ``channels_in`` / ``channels_out``) describe a digital
    transport (dSnake / Dante / AES50 / AVB / MADI) carrying separate input and output channel
    counts. Each becomes an ``in`` group and/or an ``out`` group whose ``connector`` is the
    protocol, so an imported device actually gains those sockets (and the soft patch surfaces
    them). The link carries audio *over* the network fabric, so its link ``signal`` is ``data``
    (not ``audio``): that is what lets Phase E route Dante/network flows as ``data`` edges and is
    still treated as a feed signal by the stagebox walk. Ports without a protocol, or with no
    channel count on a side, are skipped.
    """
    if not isinstance(ports, list):
        return []
    groups: list[dict] = []
    for port in ports:
        if not isinstance(port, dict):
            continue
        protocol = str(port.get("protocol") or "").strip().lower()
        if not protocol:
            continue
        ch_in = _count(port.get(in_key))
        ch_out = _count(port.get(out_key))
        # A console expansion card (io_card/option_card/waves/other) is a local audio link; only a
        # network transport (dSnake/Dante/AES50/AVB/MADI) is a data-over-network link.
        signal = "data" if protocol in DIGITAL_TRANSPORTS else "audio"
        # Carry an optional interface name (e.g. "dSnake", "dSnake Expander") so an imported product
        # surfaces its channels under that label instead of a bare connector in the soft patch.
        name = str(port.get("name") or "").strip() or None
        # Chain capabilities from the catalog (stockwire-rental): what the link does in a dSnake
        # chain and the longest cable allowed on it. Both sides of one link share them. Unknown
        # values are dropped, so a typo in the catalog never produces a port the chain model
        # rejects.
        extra = chain_capabilities(port)
        if ch_in:
            groups.append(
                {
                    "connector": protocol,
                    "direction": "in",
                    "count": ch_in,
                    "signal": signal,
                    "name": name,
                    **extra,
                }
            )
        if ch_out:
            groups.append(
                {
                    "connector": protocol,
                    "direction": "out",
                    "count": ch_out,
                    "signal": signal,
                    "name": name,
                    **extra,
                }
            )
    return groups


def _mixer_expansion_connector_groups(specs: dict) -> list[dict]:
    mixer = specs.get("mixer")
    if not isinstance(mixer, dict):
        return []
    return _expansion_connector_groups(
        mixer.get("expansion_ports"), "max_channels_in", "max_channels_out"
    )


def _stagebox_digital_connector_groups(specs: dict) -> list[dict]:
    stagebox = specs.get("stagebox")
    if not isinstance(stagebox, dict):
        return []
    return _expansion_connector_groups(stagebox.get("digital_io"), "channels_in", "channels_out")


def product_connector_groups(product: dict | None) -> list[dict]:
    """The product's connectors as ``{connector, direction, count, signal}`` groups.

    Reads both forms of ``specs.connectors`` (see the module docstring). Entries that name no
    connector are dropped; an unknown direction counts as ``both`` and a bad count as 1. On top
    of the explicit ``connectors`` list, the structured ``specs.mixer.expansion_ports`` and
    ``specs.stagebox.digital_io`` digital links are expanded into real input/output sockets.
    """
    specs = (product or {}).get("specs") or {}
    groups: list[dict] = []
    raw = specs.get("connectors")
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, str):
                entry = {"connector": entry}
            if not isinstance(entry, dict):
                continue
            name = str(
                entry.get("connector") or entry.get("type") or entry.get("name") or ""
            ).strip()
            if not name:
                continue
            signal = str(entry.get("signal") or "").lower()
            label = str(entry.get("name") or "").strip() or None
            groups.append(
                {
                    "connector": name.lower(),
                    "direction": DIRECTIONS.get(str(entry.get("direction") or "").lower(), "both"),
                    "count": _count(entry.get("count")) or 1,
                    "signal": signal if signal in SIGNALS else None,
                    "name": label,
                }
            )
    # Structured digital links become real sockets on import.
    groups.extend(_mixer_expansion_connector_groups(specs))
    groups.extend(_stagebox_digital_connector_groups(specs))
    return groups


def device_class_of(specs: Any) -> str | None:
    """``specs.device_class`` when it is a known class (stagebox / mixer / personal_monitor)."""
    value = specs.get("device_class") if isinstance(specs, dict) else None
    return value if isinstance(value, str) and value in DEVICE_CLASSES else None


def product_io_specs(product: dict | None) -> dict:
    specs = (product or {}).get("specs") or {}
    groups = product_connector_groups(product)
    return {
        "inputs": _count(specs.get("inputs")),
        "outputs": _count(specs.get("outputs")),
        "connectors": [g["connector"] for g in groups],
        "connector_groups": groups,
        "power_inlet": str(specs.get("power_inlet") or "").strip().lower() or None,
        # what kind of device the catalog says this is, so the import need not guess from the name
        "device_class": device_class_of(specs),
    }


def parse_decimal(value: Any) -> float | None:
    """A number that arrived as text, with a decimal point (``"45.5"``) or comma (``"45,5"``).

    Same rule as the frontend's ``utils/decimal.js``: when both separators appear, the last is the
    decimal mark and the other groups thousands (``"1.234,5"`` and ``"1,234.5"`` are 1234.5); one
    kind repeated is thousands grouping (``"1.234.567"``); a lone comma or point is a decimal mark.
    Spaces (also non-breaking and thin ones) and a trailing unit are ignored. Not a finite number
    gives ``None``. ``float("45,5")`` raises, which used to make such a size or weight vanish.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    if value is None:
        return None
    text = re.sub(r"[\s\u00a0\u202f]", "", str(value))
    match = re.match(r"[-+]?[\d.,]*\d[\d.,]*", text)
    if not match:
        return None
    text = match.group(0)
    sign = "-" if text.startswith("-") else ""
    body = text.lstrip("+-")
    last_point, last_comma = body.rfind("."), body.rfind(",")
    if last_point >= 0 and last_comma >= 0:
        decimal_at = max(last_point, last_comma)
    elif last_point >= 0 and body.find(".") == last_point:
        decimal_at = last_point
    elif last_comma >= 0 and body.find(",") == last_comma:
        decimal_at = last_comma
    else:
        decimal_at = -1

    def digits(part: str) -> str:
        return part.replace(".", "").replace(",", "")

    try:
        if decimal_at < 0:
            return float(sign + digits(body))
        return float(f"{sign}{digits(body[:decimal_at])}.{digits(body[decimal_at + 1 :])}")
    except ValueError:
        return None


def _positive(value: Any) -> float | None:
    number = parse_decimal(value)
    return number if number is not None and number > 0 else None


def product_physical_specs(product: dict | None) -> dict:
    """Weight, power and footprint are top-level product fields in Stockwire, not under ``specs``.

    Stockwire sends the numbers as strings (``"5.550"``) and uses ``0`` / null for "unknown", which
    ``_positive`` turns into ``None`` so a manual value on the device is not shadowed by a zero.
    Power has a fallback: when the top-level ``power_consumption_watts`` is empty, the product's
    own ``specs`` may still carry it (lighting fixtures use ``specs.lt_power_w``;
    ``specs.power_watts`` is accepted too). The top-level value always wins when it is set.
    """
    product = product or {}
    specs = product.get("specs") or {}
    power = _positive(product.get("power_consumption_watts"))
    if power is None:
        power = _positive(specs.get("power_watts")) or _positive(specs.get("lt_power_w"))
    return {
        "weight_kg": _positive(product.get("weight_kg")),
        "power_watts": power,
        # The top-down footprint for the stage plot is width x depth; Stockwire's ``height_cm`` is
        # the vertical height, the device's own height in 3D (``size_z_cm``, #269 phase 4).
        "width_cm": _positive(product.get("width_cm")),
        "depth_cm": _positive(product.get("depth_cm")),
        "height_cm": _positive(product.get("height_cm")),
    }


def effective_value(
    stockwire: float | None, manual: float | None
) -> tuple[float | None, str | None]:
    """Stockwire wins over the value entered on the device; the source says which."""
    if stockwire is not None:
        return stockwire, "stockwire"
    if manual is not None:
        return manual, "manual"
    return None, None


async def resolve_device_physical(
    device_product: dict[str, str],
    fetch_product: ProductFetcher | None,
) -> dict[str, dict]:
    """Stockwire weight and power for each device that has a product, keyed by device id."""
    if fetch_product is None:
        return {}
    cache: dict[str, dict] = {}
    result: dict[str, dict] = {}
    for device_id, product_id in device_product.items():
        if product_id not in cache:
            try:
                product = await fetch_product(product_id)
            except Exception:
                product = None
            cache[product_id] = product_physical_specs(product)
        result[device_id] = cache[product_id]
    return result


async def resolve_device_io(
    device_product: dict[str, str],
    fetch_product: ProductFetcher | None,
) -> dict[str, dict]:
    """Stockwire I/O data for each device that has a product, keyed by device id."""
    if fetch_product is None:
        return {}
    cache: dict[str, dict] = {}
    result: dict[str, dict] = {}
    for device_id, product_id in device_product.items():
        if product_id not in cache:
            try:
                product = await fetch_product(product_id)
            except Exception:
                product = None
            cache[product_id] = product_io_specs(product)
        result[device_id] = cache[product_id]
    return result
