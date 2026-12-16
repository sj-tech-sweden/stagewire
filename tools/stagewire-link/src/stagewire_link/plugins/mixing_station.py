"""Mixing Station integration plugin for Stagewire Link.

This plugin owns the console-side behaviour: names, colours, phantom power,
DCA membership, input routing, bus/DCA/FX strips, send taps and stale-label
cleanup. Other integrations (Shure RF, Blackmagic ATEM, HyperDeck, ...) can be
added beside it without touching the WebSocket/session engine.
"""

from __future__ import annotations

import logging

from .base import PluginContext, UtilityPlugin

logger = logging.getLogger(__name__)


# Which strip types a Stagewire bus role may be written to, in order of preference. Names come from
# Mixing Station's ``channelTypes`` and differ per console (A&H: "Mix" / "St Mix", "St Matrix", ...).
# "aux" is a monitor mix in Stagewire; on a console that has no separate aux bus type it is simply
# a mix, hence the Mix fallbacks at the end of its list.
_ROLE_TYPES = {
    "aux": ["St Aux", "Stereo Aux", "Aux", "St Mix", "Stereo Mix", "Mix"],
    "group": ["St Group", "Stereo Group", "Group"],
    "matrix": ["St Matrix", "Stereo Matrix", "Matrix"],
    "main": ["St Main", "Stereo Main", "Main"],
    "fx_send": ["St FX send", "Stereo FX send", "FX Send"],
}
_MIX_TYPES = (["Mix", "St Mix", "Stereo Mix"], ["St Mix", "Stereo Mix", "Mix"])  # (mono, stereo)


def _is_input_family(item: dict) -> bool:
    """True for the input strips and the stereo *input* types that hang off them.

    Mixing Station calls a GLD's two native stereo inputs "Aux" (type 1, ``monoParent`` = Input),
    which has nothing to do with a monitor aux. Such a type must never receive a bus name, or a
    stereo aux bus is written onto the stereo inputs (strips 45-46 and 47-48 on a GLD-80, the
    reported mix-up in #299 / #312). They are recognised by their numeric type or their mono parent
    being the Input type rather than by name, because the name is exactly what misleads.
    """
    parent = item.get("monoParent") or {}
    return int(item.get("type", -1)) == 0 or int(parent.get("type", -1)) == 0


class StripAllocator:
    """Hands out console strip indexes for Stagewire's buses, DCAs and FX, from the console layout.

    The layout is a list of strip types (``offset``, ``count``, ``stereo``) laid end to end, and
    how many of each exist is a per-console setting (a GLD's mono/stereo mixes, matrixes, ...), so
    nothing here is assumed: only what the layout lists can be written to.

    - Entries are kept as a list and chosen by name *and* stereo flag. A dict keyed by name would
      let two types sharing a name (mono and stereo) overwrite each other.
    - Each type keeps its own cursor, so two types sharing a name do not share one.
    - Input-family types (see ``_is_input_family``) are never a bus target.
    - A bus is only ever placed on a type that fits its role, never by position.
    """

    def __init__(self, layout: list[dict]) -> None:
        self.entries = [
            {
                "name": str(item["name"]),
                "offset": int(item["offset"]),
                "count": int(item.get("count", 0)),
                "stereo": bool(item.get("stereo")),
                "input": _is_input_family(item),
            }
            for item in layout
            if "offset" in item and "name" in item
        ]
        self._used: dict[int, int] = {}

    def single(self, type_name: str) -> dict | None:
        """The one strip type called ``type_name`` (DCA, FX Return); first match if repeated."""
        wanted = type_name.lower()
        return next((e for e in self.entries if e["name"].lower() == wanted), None)

    def total(self) -> int:
        return sum(entry["count"] for entry in self.entries)

    def allocate_bus(self, bus: dict) -> int | None:
        """Next free strip index for ``bus`` (a ``{role, mode}`` dict), or None if none fits."""
        stereo = str(bus.get("mode") or "").lower() in ("stereo", "lcr")
        names = _ROLE_TYPES.get(str(bus.get("role") or "")) or _MIX_TYPES[1 if stereo else 0]
        for name in names:
            for entry in self.entries:
                if entry["input"] or entry["name"].lower() != name.lower():
                    continue
                if entry["stereo"] != stereo:
                    continue
                slot = self._used.get(entry["offset"], 0)
                if slot >= entry["count"]:
                    continue
                self._used[entry["offset"]] = slot + 1
                return entry["offset"] + slot
        return None


async def clear_stale(engine, console) -> int:
    """Clear names on strips the current Stagewire plan does not own.

    A native stereo input strip (GLD ST 1 / ST 2) is never cleared: the engineer often names it on
    the desk (a playback, a laptop) without it being in the channel list. Its name only changes
    when the list names that input, and then ``apply`` writes it.
    """
    from ..console_caps import ConsoleCaps, _parse_inputs

    layout = await console.console_layout()
    alloc = StripAllocator(layout)
    # Read from the layout itself when the caps have no stereo inputs: clear_stale can run before
    # any apply has probed the console, and a name must not be judged by the plain N-1 mapping.
    caps = engine.caps
    if not caps.stereo_inputs and (parsed := _parse_inputs(layout)):
        caps = ConsoleCaps(**parsed)
    keep: set[int] = set(caps.stereo_inputs)
    owned: set[int] = {
        index
        for index in (caps.strip_index(int(number)) for number in engine.desired)
        if index is not None
    }
    for bus in engine.buses:
        index = alloc.allocate_bus(bus)
        if index is not None:
            owned.add(index)
    for entry_name, strips in (("dca", engine.dcas), ("fx return", engine.fx)):
        entry = alloc.single(entry_name)
        if entry is None:
            continue
        for strip in strips:
            number = int(strip.get("index") or 0)
            if 1 <= number <= entry["count"]:
                owned.add(entry["offset"] + number - 1)

    cleared = 0
    for index in range(alloc.total()):
        if index in owned or index in keep:
            continue
        path = f"ch.{index}.cfg.name"
        before = await console.get_value(path)
        if before:
            await console.set_value(path, "", "string")
            cleared += 1
    return cleared


# The parts of a channel copied from the primary onto the secondary of a pair that is being
# unlinked: the processing that decides how the leg sounds. A linked secondary follows its
# primary, so without the copy it would fall back to its own, older settings the moment the link
# is removed and the sound would jump. Matched against the console's own preset-scope names.
# Left out on purpose: Headamp (gain / 48V belong to each leg's own socket), Routing, Config (on a
# Qu it also holds the input source and trim) and Name. Sends and Main (fader, pan, mute) are
# left out too: the pair's pan and send levels are already per leg, and a copy could move a
# monitor mix. Verified on an offline Qu16: a copy with these scopes changed only the target
# channel (0 of 3229 parameters elsewhere).
_COPY_SCOPES = {"eq", "dyn", "dynamics", "gate", "delay"}


async def _copy_processing(console, source: int, target: int, errors: list) -> bool:
    """Copy EQ / dynamics / gate / delay from strip ``source`` onto ``target`` (both 0-based).

    Returns whether the copy was made; the reason is added to ``errors`` when it was not.
    """
    from ..presets import retarget

    mask = sum(
        scope["bit"]
        for scope in await console.preset_scopes()
        if str(scope.get("name", "")).strip().lower() in _COPY_SCOPES
    )
    if not mask:
        errors.append(f"ch {source + 1}+{target + 1}: this console cannot copy channel settings")
        return False
    try:
        blob = await console.create_channel_preset(source, mask)
        await console.apply_channel_preset(retarget(blob, target))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"ch {target + 1} copy from ch {source + 1}: {exc}")
        return False
    return True


async def apply_stereo(engine, console, errors) -> bool:
    """Link or unlink the console's stereo pairs to match Stagewire. True if writes must stop.

    A console pairs fixed neighbouring strips (A&H: 1+2, 3+4, ...): writing ``link.linked`` on
    either leg flips both. So the pair is decided from its odd (first) leg, and a Stagewire pair
    that does not fit that (2+3, or a primary on an even channel) is reported and left alone
    instead of linking the wrong strips. After every write both legs are read back; a console that
    paired differently than assumed gets the write undone.

    Unlinking keeps the sound (``sync_stereo_copy``): while a pair is linked the secondary follows
    its primary, so removing the link would drop it back to its own older settings. The primary's
    EQ / dynamics / gate / delay are therefore copied onto the secondary *before* the link is
    removed, and the pair is left linked (and the problem reported) if that copy cannot be made,
    since unlinking anyway would change the sound. The primary is the lower (odd) leg, as in
    Stagewire. Linking never copies: the console links the pair itself.
    """
    desired = engine.desired
    for number in sorted(desired):
        if number % 2 == 0:  # the second leg of a pair is handled with its first
            continue
        if engine.caps.strip_index(number) != number - 1:
            continue  # a native stereo input is stereo on its own: there is no link to set
        first, second = desired[number], desired.get(number + 1)
        index = number - 1
        path = f"ch.{index}.link.linked"
        before = await console.get_value(path)
        if before is None:
            continue  # beyond the console's inputs, or no link switch on this strip
        wants = first.get("stereo_role") == "primary"
        if wants and int(first.get("stereo_partner") or 0) != number + 1:
            errors.append(f"ch {number}: cannot link to ch {first.get('stereo_partner')} here")
            continue
        if second is not None and second.get("stereo_role") == "primary":
            # ch N+1 claims to be a primary: it would pair with N+2, which this console never does
            errors.append(
                f"ch {number + 1}+{second.get('stereo_partner')}: "
                f"this console links {number}+{number + 1}, not {number + 1}+{number + 2}"
            )
            continue
        if bool(before) == wants:
            continue
        if not wants and engine.config.sync_stereo_copy:
            # Keep the secondary sounding as it does now: give it the primary's processing while
            # the pair is still linked, then remove the link.
            if not await _copy_processing(console, index, index + 1, errors):
                errors.append(f"ch {number}+{number + 1}: left linked, unlinking would change the sound")
                continue
        if await engine._set(console, path, wants, "bool", f"ch {number} stereo link", errors):
            return True
        partner = await console.get_value(f"ch.{index + 1}.link.linked")
        if partner is None or bool(partner) != wants:
            await console.set_value(path, bool(before), "bool")  # not paired as assumed: undo
            verb = "link" if wants else "unlink"
            errors.append(f"ch {number}: the console did not {verb} ch {number}+{number + 1}")
            continue
        # Linking can change the shared fields (name, colour): re-read both legs so the name and
        # colour step that follows compares against what the console holds now.
        for offset in (0, 1):
            if number + offset in engine.current:
                engine.current[number + offset] = await console.get_channel(index + offset)
    return False


def _strip_name(engine, number: int, wanted: dict) -> str:
    """The name a channel strip should carry.

    A console that cannot link strips through Mixing Station (a GLD only *gangs* them, and exposes
    no switch for it) never shares a name between the two legs of a Stagewire stereo pair, so the
    second leg would stay blank or keep an old name. There the secondary borrows its primary's
    name, so whichever strip the engineer gangs shows it. A name Stagewire gave the secondary
    itself always wins, and a console that does link keeps its own sharing (nothing is borrowed).
    """
    name = str(wanted.get("name") or "")
    if name or engine.caps.stereo_link or wanted.get("stereo_role") != "secondary":
        return name
    partner = engine.desired.get(int(wanted.get("stereo_partner") or 0)) or {}
    return str(partner.get("name") or "")


def _drift(number: int, field: str, stagewire, console) -> dict:
    return {"number": number, "field": field, "stagewire": stagewire, "console": console}


def _unchecked(unchecked: list[dict] | None, number: int, field: str) -> None:
    if unchecked is not None:
        unchecked.append({"number": number, "field": field})


async def drift(engine, console, unchecked: list[dict] | None = None) -> list[dict]:
    """Where the console differs from Stagewire's list, for names, 48V and patch (issue #345).

    Read only: nothing is written, and fixing stays the explicit "Send to utility". Every field is
    compared whatever the utility's sync switches say (a 48V mismatch matters most exactly when 48V
    is not synced: a ribbon mic or a DI box). Each value is compared the way ``apply`` would write
    it (a name as the console would hold it, a patch resolved to the console's own socket), so a
    channel ``apply`` would leave alone is never reported. A channel Stagewire says nothing about
    (no name, no patch) is not reported for that field. A value the console does not answer is
    not guessed: it is listed in ``unchecked`` instead, so the page can say it was not checked
    rather than report the console as matching.
    """
    items: list[dict] = []
    routing = names = None
    if engine.caps.patch == "matrix":
        try:
            routing = await console.routing_enums()
            names = await console.routing_names()
        except Exception as exc:  # noqa: BLE001 - names and 48V are still worth reporting
            logger.debug("drift: routing definitions unavailable: %s", exc)
    sources = {option_id: option for _group, option, option_id in engine.caps.sources}
    for number in sorted(engine.desired):
        wanted = engine.desired[number]
        index = engine.caps.strip_index(number)
        if index is None:
            continue  # the right leg of a native stereo input: its strip is the left leg's
        raw_name = _strip_name(engine, number, wanted)
        if engine.caps.placeholder_on_stereo_input(index, raw_name):
            raw_name = ""  # "ST 1" never replaces the desk's own name (as in apply): not drift
        if raw_name:
            path = f"ch.{index}.cfg.name"
            fitted = await engine._fit_name(console, path, raw_name)
            current = await console.get_value(path)
            logger.info("console check ch %s name: list %r, console %r", number, fitted, current)
            if current is None:
                _unchecked(unchecked, number, "name")
            elif str(current) != fitted:
                items.append(_drift(number, "name", fitted, str(current)))
        path = engine.caps.phantom_path(index)
        if path:
            current = await console.get_value(path)
            if current is None:
                _unchecked(unchecked, number, "phantom")
            elif bool(current) != bool(wanted.get("phantom_power")):
                items.append(_drift(number, "phantom", bool(wanted.get("phantom_power")), bool(current)))
        if wanted.get("patch") or wanted.get("patch_label"):
            if engine.caps.patch == "source":
                enum_id, labels = engine._source_id(wanted), sources
            elif routing is not None:
                enum_id, labels = engine._route_id(console, routing, wanted), names or {}
            else:
                enum_id, labels = None, {}
            if enum_id is not None:
                current = await console.get_value(f"ch.{index}.routing.srcCfg.0")
                if current is None:
                    _unchecked(unchecked, number, "patch")
                elif int(float(current)) != enum_id:
                    items.append(
                        _drift(
                            number,
                            "patch",
                            labels.get(enum_id) or str(wanted.get("patch_label") or wanted.get("patch")),
                            labels.get(int(float(current))) or str(int(float(current))),
                        )
                    )
    return items


async def fix_drift(engine, console, number: int, field: str) -> str:
    """Write one field of one channel to the console as Stagewire has it; "" or why it could not.

    The per-row "Use Stagewire" of the drift report (issue #345). It writes exactly what ``apply``
    would write for that field and nothing else, whatever the sync switches say: the user picked
    this one value by hand. A value Stagewire cannot resolve for this console is refused, never
    guessed.
    """
    wanted = engine.desired.get(number)
    if wanted is None:
        return f"channel {number} is not in the assigned list"
    index = engine.caps.strip_index(number)
    if index is None:
        return f"channel {number} has no strip of its own on this console"
    if field == "name":
        raw_name = _strip_name(engine, number, wanted)
        if not raw_name or engine.caps.placeholder_on_stereo_input(index, raw_name):
            return f"Stagewire has no name for channel {number}"
        path, value, value_format = f"ch.{index}.cfg.name", raw_name, "string"
    elif field == "phantom":
        path = engine.caps.phantom_path(index)
        if not path:
            return "this console has no 48V switch for that channel"
        value, value_format = bool(wanted.get("phantom_power")), "bool"
    elif field == "patch":
        if not (wanted.get("patch") or wanted.get("patch_label")):
            return f"Stagewire has no patch for channel {number}"
        if engine.caps.patch == "source":
            enum_id = engine._source_id(wanted)
        elif engine.caps.patch == "matrix":
            enum_id = engine._route_id(console, await console.routing_enums(), wanted)
        else:
            return "this console's patch cannot be set from Stagewire"
        if enum_id is None:
            return f"no console socket matches the patch of channel {number}"
        path, value, value_format = f"ch.{index}.routing.srcCfg.0", enum_id, "int"
    else:
        return f"unknown field {field!r}"
    errors: list[str] = []
    if await engine._set(console, path, value, value_format, f"ch {number} {field}", errors):
        return engine.write_blocked or "Mixing Station refuses writes"
    return "; ".join(errors)


async def apply(engine, console, errors) -> bool:
    """Write the snapshot to Mixing Station. Return True if writes must stop."""
    # Stereo first: linking can change the fields the steps below compare and write.
    if engine.config.sync_stereo and engine.caps.stereo_link:
        if await apply_stereo(engine, console, errors):
            return True
    for number, wanted in engine.desired.items():
        index = engine.caps.strip_index(number)
        if index is None:
            continue  # the right leg of a native stereo input (46 / 48 on a GLD): no strip
        before = engine.current.get(number, {}) if hasattr(engine, "current") else {}
        # Compare the name as the console will hold it (ASCII, max length), or one it truncates
        # would look different and be rewritten on every apply.
        raw_name = _strip_name(engine, number, wanted)
        if engine.caps.placeholder_on_stereo_input(index, raw_name):
            raw_name = ""  # "ST 1" from the list must not replace the name typed on the desk
        wanted_name = await engine._fit_name(console, f"ch.{index}.cfg.name", raw_name) if raw_name else ""
        if wanted_name and str(before.get("name") or "") != wanted_name:
            if await engine._set(console, f"ch.{index}.cfg.name", wanted_name, "string", f"ch {number} name", errors):
                return True
        color_id = engine.caps.color_id(wanted.get("color"))
        if color_id is not None and not engine._same_color(before.get("color"), color_id):
            if await engine._set(console, f"ch.{index}.cfg.color", color_id, "int", f"ch {number} colour", errors):
                return True

    routing = None
    # Only a console with a patch matrix needs the routing enum table. A source-switch console
    # (Qu, CQ) is resolved from caps.sources instead, without warning per unmatched channel.
    if engine.config.sync_patch and engine.caps.patch == "matrix":
        try:
            routing = await console.routing_enums()
        except Exception as exc:  # noqa: BLE001
            errors.append(f"routing definitions: {exc}")
    for number, wanted in engine.desired.items():
        index = engine.caps.strip_index(number)
        if index is None:
            continue
        # Patch first. On consoles with remote preamps (GLD) the preamp belongs to the *socket* a
        # channel is patched to, so ``ch.N.headamp`` follows the routing: a 48V written before the
        # patch changes lands on the old socket and the channel then reads the new socket's state.
        enum_id = None
        if engine.config.sync_patch and (wanted.get("patch") or wanted.get("patch_label")):
            if engine.caps.patch == "source":
                # Source switch (Qu: Local / dSnake / USB): pick the cable Stagewire drew. A patch
                # of unknown origin leaves the input as it is, quietly.
                enum_id = engine._source_id(wanted)
            elif routing is not None:
                enum_id = engine._route_id(console, routing, wanted)
                if enum_id is None:
                    logger.warning("ch %s: no console socket for patch %r / %r", number, wanted.get("patch"), wanted.get("patch_label"))
        if enum_id is not None:
            path = f"ch.{index}.routing.srcCfg.0"
            before = await console.get_value(path)
            if before is not None and int(float(before)) != enum_id:
                if await engine._set(console, path, enum_id, "int", f"ch {number} routing", errors):
                    return True
        path = engine.caps.phantom_path(index) if engine.config.sync_48v else None
        if path:
            before = await console.get_value(path)
            if before is not None and bool(before) != wanted.get("phantom_power", False):
                if await engine._set(console, path, wanted.get("phantom_power", False), "bool", f"ch {number} 48V", errors):
                    return True
        if engine.config.sync_dca:
            members = set(wanted.get("dca") or [])
            for dca in range(engine.caps.dca_count):
                path = f"ch.{index}.grp.dca.{dca}"
                before = await console.get_value(path)
                if before is not None and bool(before) != (dca in members):
                    if await engine._set(console, path, dca in members, "bool", f"ch {number} DCA {dca + 1}", errors):
                        return True

    if engine.config.sync_buses and (engine.buses or engine.dcas or engine.fx):
        try:
            alloc = StripAllocator(await console.console_layout())
            skipped: list[str] = []
            for bus in engine.buses:
                strip = alloc.allocate_bus(bus)
                if strip is None:
                    skipped.append(str(bus.get("name") or "unnamed"))
                    continue
                if await engine._write_strip(console, strip, str(bus.get("name") or ""), str(bus.get("color") or ""), f"bus {bus.get('name')}", errors):
                    return True
            if skipped:
                logger.warning("%s bus strips have no free console slot: %s", len(skipped), ", ".join(skipped[:10]))
                # Also surface it in the error line (sync.status.last_error, shown on the Link
                # utilities page): a bus the console has no strip for is otherwise silently
                # unnamed on the desk, and only someone reading Link's log would ever know.
                more = f" (+{len(skipped) - 5} more)" if len(skipped) > 5 else ""
                errors.append(f"{len(skipped)} bus(es) have no free strip on this console: {', '.join(skipped[:5])}{more}")
            dca = alloc.single("dca")
            if dca is not None:
                for strip_cfg in engine.dcas:
                    number = int(strip_cfg.get("index") or 0)
                    if 1 <= number <= dca["count"]:
                        if await engine._write_strip(console, dca["offset"] + number - 1, str(strip_cfg.get("name") or ""), str(strip_cfg.get("color") or ""), f"DCA {number}", errors):
                            return True
            fx_return = alloc.single("fx return")
            if fx_return is not None:
                for strip_cfg in engine.fx:
                    number = int(strip_cfg.get("index") or 0)
                    if 1 <= number <= fx_return["count"]:
                        if await engine._write_strip(console, fx_return["offset"] + number - 1, str(strip_cfg.get("name") or ""), "", f"FX {number}", errors):
                            return True
        except Exception as exc:  # noqa: BLE001
            errors.append(f"console layout: {exc}")

    if engine.config.sync_sends:
        for number, wanted in engine.desired.items():
            tap = str(wanted.get("tap_point") or "").lower()
            if not tap:
                continue
            enum_id = engine.caps.tap_ids["post"] if tap == "post_fade" else engine.caps.tap_ids["pre"]
            index = engine.caps.strip_index(number)
            if index is None:
                continue
            for send in range(engine.caps.send_count):
                path = f"ch.{index}.mix.sends.{send}.tap"
                before = await console.get_value(path)
                if before is None:
                    continue
                if int(float(before)) != enum_id:
                    if await engine._set(console, path, enum_id, "int", f"ch {number} send {send} tap", errors):
                        return True
    return False


class MixingStationPlugin(UtilityPlugin):
    key = "mixing_station"
    label = "Mixing Station"
    capabilities = ("name", "color", "phantom", "dca", "routing", "buses", "sends")

    async def apply(self, context: PluginContext) -> bool:
        return await apply(context.engine, context.console, context.errors)

    async def clear_stale(self, context: PluginContext) -> int:
        return await clear_stale(context.engine, context.console)
