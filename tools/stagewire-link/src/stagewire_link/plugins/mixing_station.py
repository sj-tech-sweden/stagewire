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


async def clear_stale(engine, console) -> int:
        """Clear names on strips the current Stagewire plan does not own."""
        layout = await console.console_layout()
        types = {
            str(item["name"]).lower(): {
                "offset": int(item["offset"]),
                "count": int(item.get("count", 0)),
                "stereo": bool(item.get("stereo")),
            }
            for item in layout
            if "offset" in item and "name" in item
        }
        owned: set[int] = {int(number) - 1 for number in engine.desired}
        used: dict[str, int] = {}

        def allocate(type_name: str, want_stereo: bool) -> int | None:
            entry = types.get(type_name.lower())
            if entry is None or entry["stereo"] != want_stereo:
                return None
            key = type_name.lower()
            index = used.get(key, 0)
            if index >= entry["count"]:
                return None
            used[key] = index + 1
            return entry["offset"] + index

        role_types = {
            "aux": ["Aux"],
            "group": ["St Group", "Group"],
            "matrix": ["St Matrix", "Matrix"],
            "main": ["St Main", "Main"],
            "fx_send": ["St FX send", "FX Send"],
        }
        for bus in engine.buses:
            is_stereo = str(bus.get("mode") or "").lower() in ("stereo", "lcr")
            candidates = role_types.get(str(bus.get("role") or ""))
            if candidates is None:
                candidates = ["St Mix", "Mix"] if is_stereo else ["Mix", "St Mix"]
            for name in candidates:
                index = allocate(name, is_stereo)
                if index is not None:
                    owned.add(index)
                    break
        dca = types.get("dca")
        if dca is not None:
            for strip in engine.dcas:
                number = int(strip.get("index") or 0)
                if 1 <= number <= dca["count"]:
                    owned.add(dca["offset"] + number - 1)
        fx_return = types.get("fx return")
        if fx_return is not None:
            for strip in engine.fx:
                number = int(strip.get("index") or 0)
                if 1 <= number <= fx_return["count"]:
                    owned.add(fx_return["offset"] + number - 1)

        total = sum(entry["count"] for entry in types.values())
        cleared = 0
        for index in range(total):
            if index in owned:
                continue
            path = f"ch.{index}.cfg.name"
            before = await console.get_value(path)
            if before:
                await console.set_value(path, "", "string")
                cleared += 1
        return cleared


async def apply(engine, console, errors) -> bool:
    """Write the snapshot to Mixing Station. Return True if writes must stop."""
    for number, wanted in engine.desired.items():
        index = number - 1
        before = engine.current.get(number, {}) if hasattr(engine, "current") else {}
        # Compare the name as the console will hold it (ASCII, max length), or one it truncates
        # would look different and be rewritten on every apply.
        wanted_name = (
            await engine._fit_name(console, f"ch.{index}.cfg.name", wanted["name"])
            if wanted.get("name")
            else ""
        )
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
        index = number - 1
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
            layout = await console.console_layout()
            types = {
                str(item["name"]).lower(): {
                    "offset": int(item["offset"]),
                    "count": int(item.get("count", 0)),
                    "stereo": bool(item.get("stereo")),
                }
                for item in layout
                if "offset" in item and "name" in item
            }
            used: dict[str, int] = {}

            def allocate(type_name: str, want_stereo: bool) -> int | None:
                entry = types.get(type_name.lower())
                if entry is None or entry["stereo"] != want_stereo:
                    return None
                key = type_name.lower()
                slot = used.get(key, 0)
                if slot >= entry["count"]:
                    return None
                used[key] = slot + 1
                return entry["offset"] + slot

            role_types = {
                "aux": ["Aux"],
                "group": ["St Group", "Group"],
                "matrix": ["St Matrix", "Matrix"],
                "main": ["St Main", "Main"],
                "fx_send": ["St FX send", "FX Send"],
            }
            skipped: list[str] = []
            for bus in engine.buses:
                stereo = str(bus.get("mode") or "").lower() in ("stereo", "lcr")
                candidates = role_types.get(str(bus.get("role") or ""))
                if candidates is None:
                    candidates = ["St Mix", "Mix"] if stereo else ["Mix", "St Mix"]
                strip = None
                for name in candidates:
                    strip = allocate(name, stereo)
                    if strip is not None:
                        break
                if strip is None:
                    skipped.append(str(bus.get("name") or "unnamed"))
                    continue
                if await engine._write_strip(console, strip, str(bus.get("name") or ""), str(bus.get("color") or ""), f"bus {bus.get('name')}", errors):
                    return True
            if skipped:
                logger.warning("%s bus strips have no free console slot: %s", len(skipped), ", ".join(skipped[:10]))
            dca = types.get("dca")
            if dca is not None:
                for strip_cfg in engine.dcas:
                    number = int(strip_cfg.get("index") or 0)
                    if 1 <= number <= dca["count"]:
                        if await engine._write_strip(console, dca["offset"] + number - 1, str(strip_cfg.get("name") or ""), str(strip_cfg.get("color") or ""), f"DCA {number}", errors):
                            return True
            fx_return = types.get("fx return")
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
            for send in range(engine.caps.send_count):
                path = f"ch.{number - 1}.mix.sends.{send}.tap"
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
