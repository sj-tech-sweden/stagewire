"""What the connected mixer can do, read from Mixing Station instead of assumed (GLD) per model.

Link used to hardcode GLD facts: its colour ids, ``ch.N.headamp.+48v``, 16 DCAs, 18 sends, and
"dSnake n" / "Lcl n+40" socket names. A CQ (or any other mixer Mixing Station supports) broke each
one silently. ``probe`` asks Mixing Station once per connected mixer (model + firmware) and the
engine then uses the answers; whatever cannot be read falls back to the old GLD behaviour, so an
older Mixing Station or a console that hides a definition behaves exactly as before.

Everything here is read-only. ``summary()`` is what Link reports in ``sync.hello`` so Stagewire can
show what works on the connected mixer.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from .colors import map_gld_colour, map_palette_colour, palette_is_named

logger = logging.getLogger(__name__)

# A label an import gives a row before anyone names it (see placeholder_on_stereo_input).
_PLACEHOLDER = re.compile(r"^(?:ch|in|input|st)\s*\d+(?:\s*[lr])?$", re.IGNORECASE)

# Mixing Station's own tap ids on the consoles seen so far (GLD and CQ both use 4 = pre fader,
# 5 = post fader). Only used when the console's tap definition cannot be read.
_DEFAULT_TAPS = {"pre": 4, "post": 5}
# A routing label such as "dSnake 12", "Lcl 41" or "dSnakeExp 3": family text, then a number.
_SOCKET = re.compile(r"^(?P<family>.*?)[\s_-]*(?P<number>\d+)$")
_LOCAL_FAMILIES = {"local", "lcl"}


def _alnum(text: str) -> str:
    return "".join(ch for ch in str(text).lower() if ch.isalnum())


@dataclass(frozen=True)
class ConsoleCaps:
    """Capabilities of one connected mixer. Defaults describe the legacy GLD assumptions."""

    model: str = ""
    # ``(name, id)`` from the cfg.color definition. Empty = unknown: colours use the GLD table.
    palette: tuple[tuple[str, int], ...] = ()
    # Where 48V lives: "ch" = ch.N.headamp.+48v (GLD), "headamp" = headamp.N.+48v (CQ), None = no
    # remote phantom control. Channel N uses preamp N on every mixer seen (1:1), but only the
    # indexes in ``headamps`` have a preamp (a stereo aux strip does not).
    phantom: str | None = "ch"
    headamps: frozenset[int] = frozenset()
    dca_count: int = 16
    send_count: int = 18
    tap_ids: dict[str, int] = field(default_factory=lambda: dict(_DEFAULT_TAPS))
    # "matrix": every input can pick any socket (GLD); "source": only a fixed switch such as
    # Analog / SD-USB (CQ), so Stagewire's patch cannot be expressed; "none": no routing at all.
    patch: str = "matrix"
    # family (alphanumerics, lower case) -> {number: enum id}, parsed from the routing labels.
    sockets: dict[str, dict[int, int]] = field(default_factory=dict)
    # For a source-switch console: ``(group, option, enum id)`` per choice, e.g. the Qu's
    # ("Local", "Local", 0), ("dSnake", "dSnake", 1), ("USB", "USB", 2) or the CQ's
    # ("Local", "Analog", 0), ("Local", "SD/USB", 1).
    sources: tuple[tuple[str, str, int], ...] = ()
    # Whether strips have a stereo-link switch (``ch.N.link.linked``: CQ, Qu; not the GLD, whose
    # inputs are all mono and whose stereo strips are separate types).
    stereo_link: bool = False
    # Native stereo inputs (GLD ST 1 / ST 2, a CQ's ST strips) from the console layout. Stagewire
    # numbers each one as *two* channels after the mono strips (GLD-80: ST 1 = 45/46, ST 2 = 47/48),
    # as the desk itself labels them, but Mixing Station exposes each as a single strip (GLD-80:
    # indexes 44 and 45). ``mono_inputs`` is the mono Input count, ``stereo_inputs`` the strip index
    # of each stereo input in order. Empty = none found: channel N is strip N-1 as before.
    mono_inputs: int = 0
    stereo_inputs: tuple[int, ...] = ()
    # Whether this came from the console (True) or is the legacy fallback (False).
    # The console's full scale on Mixing Station's meter scale (``dbfsOffset`` from
    # /console/information: +18 on A&H GLD and CQ). None = not reported: no clip warning (#347).
    dbfs_offset: float | None = None
    probed: bool = False

    # -- input strips ------------------------------------------------------------------------
    def strip_index(self, number: int) -> int | None:
        """Console strip index of Stagewire input channel ``number``, or None when it has none.

        Mono channels are strip ``number - 1``. Past the mono strips each native stereo input
        takes two channel numbers: the first (45, 47 on a GLD-80) is its strip, the second (46,
        48) is the right leg of the same strip and has no strip of its own, so None (nothing is
        written there). A number past the last stereo input has no strip either: on a GLD index
        46 is already an FX return, which a channel name must never land on.
        """
        if not self.stereo_inputs or number <= self.mono_inputs:
            return number - 1
        offset = number - self.mono_inputs - 1
        if offset % 2 or offset // 2 >= len(self.stereo_inputs):
            return None
        return self.stereo_inputs[offset // 2]

    def placeholder_on_stereo_input(self, index: int, name: str | None) -> bool:
        """Whether ``name`` is only an import placeholder ("ST 1", "Ch 45") on a native stereo input.

        The engineer usually names ST 1 / ST 2 on the desk (a playback, a laptop). A row Stagewire
        made for that input carries the placeholder until someone names it in the list, and writing
        it would wipe the desk's name, so it is not written (issue #312). Same pattern as the
        server's ``place_service.IMPORT_LABEL``.
        """
        return index in self.stereo_inputs and bool(_PLACEHOLDER.match(str(name or "").strip()))

    def input_strip(self, number: int) -> int | None:
        """The strip whose meter and mute belong to input channel ``number``, or None.

        Unlike ``strip_index`` (which says where a *name* is written), both legs of a native stereo
        input answer with the stereo strip: on a GLD-80, 45 and 46 are strip 44, 47 and 48 strip 45.
        Reading is safe on both legs; writing is not, which is why the two are separate. A number
        past the last stereo input still has no strip (index 46 is an FX return there).
        """
        if not self.stereo_inputs or number <= self.mono_inputs:
            return number - 1
        offset = number - self.mono_inputs - 1
        if offset // 2 >= len(self.stereo_inputs):
            return None
        return self.stereo_inputs[offset // 2]

    # -- colours ----------------------------------------------------------------------------
    def color_id(self, value: str | None) -> int | None:
        """Console colour id for a Stagewire colour, or None to leave the strip alone."""
        palette = list(self.palette)
        if palette_is_named(palette):
            return map_palette_colour(value, palette)
        return map_gld_colour(value)

    # -- 48V --------------------------------------------------------------------------------
    def phantom_path(self, index: int) -> str | None:
        """Parameter path of channel ``index``'s 48V switch, or None when it has none."""
        if self.phantom == "ch":
            return f"ch.{index}.headamp.%2B48v"
        if self.phantom == "headamp" and index in self.headamps:
            return f"headamp.{index}.%2B48v"
        return None

    # -- patch ------------------------------------------------------------------------------
    def resolve_socket(self, prefix: str, number: int) -> int | None:
        """Enum id for Stagewire's "``prefix`` ``number``" on this console, or None.

        ``prefix`` is Stagewire's connector family (dSnake, dSnakeExp, Local...). Console local
        sockets are numbered after the other sockets (GLD: Lcl 41 is the first local input), so the
        offset is *detected* as "first number in the family - 1" rather than configured.
        """
        wanted = _alnum(prefix)
        families = _LOCAL_FAMILIES if wanted in _LOCAL_FAMILIES else {wanted}
        for family, numbers in self.sockets.items():
            if family not in families:
                continue
            shift = (min(numbers) - 1) if family in _LOCAL_FAMILIES else 0
            found = numbers.get(number + shift)
            if found is not None:
                return found
        return None

    def resolve_source(self, family: str) -> int | None:
        """Enum id of the source-switch choice that carries Stagewire's connector ``family``.

        ``dsnake`` / ``dsnakeexp`` pick the choice in the dSnake group; ``local`` picks the console's
        own preamps (Qu "Local", CQ "Analog"). USB / SD playback is never chosen from a patch: it is
        a recording source, not a cable Stagewire draws. None when the console has no such choice.
        """
        wanted = _alnum(family)
        for group, option, ident in self.sources:
            group_key, option_key = _alnum(group), _alnum(option)
            if wanted.startswith("dsnake") and group_key.startswith("dsnake"):
                return ident
            if wanted in _LOCAL_FAMILIES and group_key in _LOCAL_FAMILIES and option_key in {"local", "analog"}:
                return ident
        return None

    def summary(self) -> dict:
        """The JSON Link reports in ``sync.hello`` (``capabilities.console``)."""
        return {
            "model": self.model,
            "probed": self.probed,
            "colors": [name for name, _ in self.palette],
            "phantom": self.phantom is not None,
            "dca": self.dca_count,
            "sends": self.send_count,
            "patch": self.patch,
            "stereo": self.stereo_link,
            # the choices of a source switch, for the utilities page ("Local, dSnake, USB")
            "sources": [option for _, option, _ in self.sources],
        }


def _enums(definition: dict | None) -> list[dict]:
    items = (definition or {}).get("enums")
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def _parse_sockets(enums: list[dict]) -> tuple[str, dict[str, dict[int, int]]]:
    """``(patch kind, sockets)`` from the routing-source enum list."""
    labels = [(str(item.get("name") or ""), item.get("id")) for item in enums]
    labels = [(name, int(ident)) for name, ident in labels if ident is not None and name]
    if not labels:
        return "none", {}
    sockets: dict[str, dict[int, int]] = {}
    for name, ident in labels:
        match = _SOCKET.match(name.split(" - ", 1)[-1].strip())
        if match and match.group("family"):
            sockets.setdefault(_alnum(match.group("family")), {})[int(match.group("number"))] = ident
    # A patch matrix is a console that lists numbered sockets to pick from (GLD: "dSnake 01",
    # "Lcl 41"). Anything else is a per-channel source switch (CQ: Analog / SD-USB, Qu: Local /
    # dSnake / USB), which Stagewire's per-socket patch cannot be expressed in, so patching is
    # skipped. Judged by structure, not label text, so it holds for mixers not seen yet.
    if any(len(numbers) > 1 for numbers in sockets.values()):
        return "matrix", sockets
    return "source", {}


def _parse_sources(enums: list[dict]) -> tuple[tuple[str, str, int], ...]:
    """``(group, option, id)`` per choice of a source switch ("dSnake - dSnake" -> dSnake, dSnake)."""
    out = []
    for item in enums:
        name, ident = str(item.get("name") or ""), item.get("id")
        if ident is None or not name or name.strip().lower() == "none - none":
            continue
        group, _, option = name.partition(" - ")
        out.append((group.strip(), (option or group).strip(), int(ident)))
    return tuple(out)


async def probe(console, info: dict | None = None) -> ConsoleCaps:
    """Read the connected mixer's capabilities. Never raises: unreadable parts stay legacy."""
    info = info or {}
    manufacturer = str(info.get("manufacturer") or "")
    model = str(info.get("currentModel") or info.get("name") or "")
    legacy = ConsoleCaps()
    parts: dict = {"model": f"{manufacturer} {model}".strip()}

    try:
        tree = await console.parameter_tree()
    except Exception as exc:  # noqa: BLE001 - an older Mixing Station keeps the legacy defaults
        logger.warning("could not read the console parameter list, using defaults: %s", exc)
        tree = None
    # "probed" means the parameter list was really read: without it every number below is still a
    # legacy guess, and the engine retries on the next apply instead of trusting it.
    parts["probed"] = tree is not None
    if tree is not None:
        if "+48v" in tree.get("ch.0.headamp", []):
            parts["phantom"] = "ch"
        else:
            heads = frozenset(
                int(key.split(".")[1])
                for key, values in tree.items()
                if re.fullmatch(r"headamp\.\d+", key) and "+48v" in values
            )
            parts["phantom"] = "headamp" if heads else None
            parts["headamps"] = heads
        parts["stereo_link"] = "linked" in tree.get("ch.0.link", [])
        parts["dca_count"] = len(tree.get("ch.0.grp.dca", [])) or legacy.dca_count
        sends = {key for key in tree if re.fullmatch(r"ch\.0\.mix\.sends\.\d+", key)}
        parts["send_count"] = len(sends) or legacy.send_count

    try:
        palette = tuple(
            (str(item["name"]), int(item["id"]))
            for item in _enums(await console.parameter_definition("ch.0.cfg.color"))
            if "name" in item and "id" in item
        )
        parts["palette"] = palette
    except Exception as exc:  # noqa: BLE001
        logger.warning("could not read the console colour palette: %s", exc)

    try:
        taps = {}
        for item in _enums(await console.parameter_definition("ch.0.mix.sends.0.tap")):
            name = str(item.get("name") or "").lower()
            if "pre" in name:
                taps["pre"] = int(item["id"])
            elif "post" in name:
                taps["post"] = int(item["id"])
        if taps:
            parts["tap_ids"] = {**_DEFAULT_TAPS, **taps}
    except Exception as exc:  # noqa: BLE001
        logger.warning("could not read the send tap definition: %s", exc)

    try:
        routing_enums = _enums(await console.parameter_definition("ch.0.routing.srcCfg.0"))
        kind, sockets = _parse_sockets(routing_enums)
        parts["patch"], parts["sockets"] = kind, sockets
        if kind == "source":
            parts["sources"] = _parse_sources(routing_enums)
    except Exception as exc:  # noqa: BLE001
        logger.warning("could not read the console routing sources: %s", exc)

    try:
        parts.update(_parse_inputs(await console.console_layout()))
    except Exception as exc:  # noqa: BLE001 - no layout: every channel stays strip N-1
        logger.warning("could not read the console layout: %s", exc)

    try:
        offset = (await console.console_information()).get("dbfsOffset")
        if isinstance(offset, (int, float)) and not isinstance(offset, bool):
            parts["dbfs_offset"] = float(offset)
    except Exception as exc:  # noqa: BLE001 - no full scale: no clip warning, nothing else lost
        logger.warning("could not read the console's full scale: %s", exc)

    return ConsoleCaps(**parts)


def _parse_inputs(layout: list[dict]) -> dict:
    """``mono_inputs`` / ``stereo_inputs`` from Mixing Station's ``channelTypes``.

    The mono inputs are type 0 ("Input"). Stereo inputs are the stereo types whose mono parent is
    the Input type: on a GLD that type is named "Aux", so it is found by structure, never by name.
    Empty when the layout lists no stereo input, which keeps the plain ``number - 1`` mapping.
    """
    mono = 0
    stereo: list[int] = []
    for item in sorted(layout, key=lambda entry: int(entry.get("offset", 0))):
        if "offset" not in item:
            continue
        offset, count = int(item["offset"]), int(item.get("count", 0))
        parent = item.get("monoParent") or {}
        if int(item.get("type", -1)) == 0 and not parent:
            mono += count
        elif item.get("stereo") and int(parent.get("type", -1)) == 0:
            stereo.extend(range(offset, offset + count))
    if not stereo:
        return {}
    return {"mono_inputs": mono, "stereo_inputs": tuple(stereo)}
