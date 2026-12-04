"""Prototype: fade channel presets parameter-by-parameter on a live Mixing Station.

Run against the local offline editor to answer the feasibility question for issue
#207's "fade between person presets": can we step individual parameters via
``set_value`` smoothly, and at what request cost?

    PYTHONPATH=src .venv/bin/python scripts/proto_fade.py [channel] [duration_ms] [step_ms]

It discovers the fadeable numeric parameters the console actually exposes for the
channel, captures the current values as "person A", builds a "person B" by moving
each parameter ~30% of its range, then:

  1. ramps A->B and B->A, measuring ``set_value`` call count and wall time;
  2. verifies the final read-back matches the target;
  3. interrupts an in-flight A->B ramp with a B->A ramp (simulating a cue change);
  4. ramps several channels at once to gauge aggregate load at a cue change.

Nothing here is production code; it exercises the pure helpers in ``fade.py``
against the real API so the timing is honest. Original values are restored at the
end so the offline editor is left unchanged.
"""

from __future__ import annotations

import asyncio
import sys
import time

sys.path.insert(
    0, "/Users/samsjo02/Documents/script/stagewire/tools/stagewire-link/src"
)
from stagewire_link.fade import frames, quantize, split_fadeable
from stagewire_link.ms_client import MixingStationClient

BASE = "http://127.0.0.1:8080"
# First group segment after ``ch.N.`` that we treat as fadeable processing sections.
# Console naming differs: a Qu exposes EQ only as a whole preset (so "eq" yields
# nothing live) and calls the fader group "mix"; GLD exposes EQ per-band as "peq" and
# also uses "mix" for the fader. Both spellings are tried so the same script runs on
# either offline model. "sends" is omitted to keep the prototype small.
GROUP_SEGS = ("eq", "peq", "dyn", "gate", "headamp", "delay", "mix", "main")


class Counter:
    def __init__(self):
        self.calls = 0

    async def set(self, c, path, value, fmt):
        self.calls += 1
        await c.set_value(path, value, fmt)


async def discover(c, idx):
    """Return {path: (min, max, is_int)} for the console's fadeable numeric leaves.

    Walks every leaf group under the channel (EQ bands are nested under
    ``ch.N.peq.bands.M`` on GLD, not a flat ``ch.N.peq``), keeping only leaves whose
    first group segment is a processing section we fade.
    """
    tree = await c.parameter_tree()
    out = {}
    prefix = f"ch.{idx}."
    for group_key in tree:
        if not group_key.startswith(prefix):
            continue
        seg = group_key[len(prefix) :].split(".")[0]
        if seg not in GROUP_SEGS:
            continue
        for leaf in tree[group_key]:
            path = f"{group_key}.{leaf}"
            d = await c.parameter_definition(path)
            if not d:
                continue
            typ = d.get("type")
            if typ in ("float", "int"):
                out[path] = (d.get("min"), d.get("max"), typ == "int")
    return out


def target_for(cur, spec):
    """Move a value ~30% of its range toward the farther end, clamped to range."""
    lo, hi, _ = spec
    if lo is None or hi is None or hi <= lo:
        return cur
    mid = (lo + hi) / 2.0
    span = hi - lo
    sign = -1.0 if cur > mid else 1.0
    return max(lo, min(hi, cur + sign * 0.3 * span))


async def read_vals(c, paths):
    return {p: await c.get_value(p) for p in paths}


async def write_frame(c, counter, frame, is_int):
    # Send every parameter of a frame at once: on a real console the per-frame write must
    # complete well inside the step interval, so the writes are gathered rather than issued
    # one at a time (which is what makes the fade lag its intended timeline when there are
    # many parameters).
    await asyncio.gather(
        *(
            counter.set(
                c,
                path,
                quantize(v, is_int=is_int.get(path, False)),
                "int" if is_int.get(path) else "float",
            )
            for path, v in frame.items()
        )
    )


async def run_ramp(
    c, counter, paths, from_vals, to_vals, *, duration_ms, step_ms, is_int
):
    fade, snap = split_fadeable(from_vals, to_vals)
    for path, b in snap:
        fmt = "int" if is_int.get(path) else "float"
        await counter.set(c, path, quantize(b, is_int=is_int.get(path, False)), fmt)
    for frame in frames(fade, duration_ms=duration_ms, step_ms=step_ms):
        await write_frame(c, counter, frame, is_int)
        await asyncio.sleep(step_ms / 1000.0)


async def main():
    idx = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    duration = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
    step = int(sys.argv[3]) if len(sys.argv) > 3 else 50

    async with MixingStationClient(BASE) as c:
        spec = await discover(c, idx)
        paths = list(spec)
        print(f"Discovered {len(paths)} fadeable parameters on ch.{idx}:")
        for p in paths:
            print(f"  {p}  range={spec[p][0]}..{spec[p][1]}")
        if not paths:
            print("No fadeable parameters exposed by this console - cannot prototype.")
            return

        original = await read_vals(c, paths)
        # Some consoles report an "off" value outside the writable range (e.g. GLD's
        # compressor gain reads -90 while the API min is 0). Clamp to the range the
        # console will actually accept so fades and the restore stay within bounds.
        for p in paths:
            lo, hi, _ = spec[p]
            v = original[p]
            if isinstance(v, (int, float)) and lo is not None and hi is not None:
                original[p] = max(lo, min(hi, v))
        print(
            f"\nPerson A (current): { {k: round(v, 2) if isinstance(v, (int, float)) else v for k, v in original.items()} }"
        )

        person_b = {p: target_for(original[p], spec[p]) for p in paths}
        print(
            f"Person B (target):  { {k: round(v, 2) if isinstance(v, (int, float)) else v for k, v in person_b.items()} }"
        )

        # 1. A -> B -> A
        counter = Counter()
        t0 = time.monotonic()
        await run_ramp(
            c,
            counter,
            paths,
            original,
            person_b,
            duration_ms=duration,
            step_ms=step,
            is_int={p: spec[p][2] for p in paths},
        )
        t1 = time.monotonic()
        await run_ramp(
            c,
            counter,
            paths,
            person_b,
            original,
            duration_ms=duration,
            step_ms=step,
            is_int={p: spec[p][2] for p in paths},
        )
        t2 = time.monotonic()
        after = await read_vals(c, paths)
        ok = all(
            abs((after[p] or 0) - original[p]) < 0.5
            for p in paths
            if isinstance(original[p], (int, float))
        )
        print(
            f"\n[1] A->B->A: {counter.calls} set_value calls in {(t2 - t0) * 1000:.0f} ms wall "
            f"(~{counter.calls / (t2 - t0):.0f} calls/s); final matches A: {ok}"
        )

        # 2. Interruption: start A->B, cancel mid-way, then B->A from live state
        counter = Counter()
        task = asyncio.create_task(
            run_ramp(
                c,
                counter,
                paths,
                original,
                person_b,
                duration_ms=duration,
                step_ms=step,
                is_int={p: spec[p][2] for p in paths},
            )
        )
        await asyncio.sleep(0.3)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        live = await read_vals(c, paths)
        print(
            f"[2] Interrupted A->B after 300 ms; channel now ~{ {k: round(v, 1) for k, v in live.items()} }"
        )
        await run_ramp(
            c,
            counter,
            paths,
            live,
            original,
            duration_ms=duration,
            step_ms=step,
            is_int={p: spec[p][2] for p in paths},
        )
        restored = await read_vals(c, paths)
        ok2 = all(
            abs((restored[p] or 0) - original[p]) < 0.5
            for p in paths
            if isinstance(original[p], (int, float))
        )
        print(
            f"    then B->A from live state: {counter.calls} calls; restored to A: {ok2}"
        )

        # 3. Concurrency: ramp 4 channels at once
        counter = Counter()
        chans = range(4)
        specs = {ch: await discover(c, ch) for ch in chans}
        originals = {ch: await read_vals(c, list(specs[ch])) for ch in chans}
        # Clamp "off" values outside the writable range (see discover note).
        for ch in chans:
            for p in specs[ch]:
                lo, hi, _ = specs[ch][p]
                v = originals[ch][p]
                if isinstance(v, (int, float)) and lo is not None and hi is not None:
                    originals[ch][p] = max(lo, min(hi, v))
        targets = {
            ch: {p: target_for(originals[ch][p], specs[ch][p]) for p in specs[ch]}
            for ch in chans
        }
        t0 = time.monotonic()
        await asyncio.gather(
            *[
                run_ramp(
                    c,
                    counter,
                    list(specs[ch]),
                    originals[ch],
                    targets[ch],
                    duration_ms=duration,
                    step_ms=step,
                    is_int={p: specs[ch][p][2] for p in specs[ch]},
                )
                for ch in chans
            ]
        )
        t1 = time.monotonic()
        print(
            f"[3] 4 channels ramped together: {counter.calls} calls in {(t1 - t0) * 1000:.0f} ms wall "
            f"(~{counter.calls / (t1 - t0):.0f} calls/s)"
        )

        # Restore original values so the offline editor is left untouched.
        for ch in chans:
            cnt = Counter()
            await run_ramp(
                c,
                cnt,
                list(specs[ch]),
                await read_vals(c, list(specs[ch])),
                originals[ch],
                duration_ms=100,
                step_ms=50,
                is_int={p: specs[ch][p][2] for p in specs[ch]},
            )
        single = await discover(c, idx) and (await read_vals(c, paths))
        ok3 = all(
            abs((single[p] or 0) - original[p]) < 0.5
            for p in paths
            if isinstance(original[p], (int, float))
        )
        print(f"\nRestored original values: {ok3}")


if __name__ == "__main__":
    asyncio.run(main())
