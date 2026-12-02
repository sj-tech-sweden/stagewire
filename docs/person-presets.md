# Person presets

Settings that follow a person: when a singer takes a mic, Link recalls **their** EQ / compressor on
that channel, and when they leave it puts the mic back to its neutral **baseline**. Builds on the
live mic names ([ontime-mic-plan.md](ontime-mic-plan.md)): same trigger (Ontime's running song
changes), same local-first rule (Link does it with what it has cached, no internet needed).

**Off by default** and meant to be tested a lot before a real show.

## Decisions

- **One scope per list.** The list decides which parts of a channel presets may touch (default
  **EQ + Dyn**; never Main = faders, never Name). Every person's preset and every baseline uses it.
- **Baseline, captured explicitly.** A mic with no baseline never gets a preset, so nothing is
  applied that cannot be undone. Two kinds, so nobody has to copy a baseline onto every channel:
  a **common baseline** captured once (from any mic as a reference) that covers **all mics or a
  selection**, and an optional **per-mic baseline** that overrides it for that mic.
- **Person presets are captured from the console**: set the sound up while that person is on a mic,
  press Capture on their row.
- Apply at **cue start** (Ontime's running song changes); restore when the **next cue triggers** and
  the person is no longer on the mic (not on a timer). Option per list: re-apply even if the same
  person already had the mic in the previous song (default: skip, nothing changes).

## What Mixing Station does (verified on a GLD, 2026-12-01)

`POST /app/presets/channel/create {src:{offset,type}, scope}` returns `{data, scope, channel}` and
`POST /app/presets/channel/apply` takes that blob back.

- **Retargeting works**: change `channel` to apply mic A's settings onto mic B. **Always send
  `channel`**; without it the request hangs.
- **Scope is honoured**: EQ-only leaves Dyn alone; Dyn+EQ leaves Main (faders) and Name alone.
  Scope bits come from `GET /app/presets/scopes` (GLD: Headamp 0, Config 1, Gate 2, Dyn 3, EQ 4,
  Sends 5, Routing 6, Delay 7, Main 8, Name 9).
- **Asynchronous and silent**: HTTP 200 comes back at once (a few ms) whether or not it took;
  `GET /app/presets/lastError` stays `{}`; `GET /app/presets/state` is always `idle`. The only
  reliable check is to **read back** (`create` again) and compare.
- **The console clamps** out-of-range values (attack 0.001 became 0.03). A difference after an apply
  can therefore be "adjusted", not "failed".
- EQ applies through the flat keys (`eq.generic["bands.1.gain"]`); a nested band dict alone does
  nothing. The blob is opaque to Stagewire: other consoles produce other shapes.

## Data

`mic_plans.presets` (JSON, one column so new fields never need a migration):

```
{ "people":    { "<person key>":   {"blob": {...}, "scope": 24, "captured_at", "source": "Mic 3"} },
  "baselines": { "<channel id>":   {"blob": {...}, "scope": 24, "captured_at"} },
  "common":      {"blob": {...}, "scope": 24, "captured_at", "source": "Mic 1"},
  "pending": ..., "last_capture": ..., "report": ... }
```

`config.presets = {enabled: false, scope: 24, reapply_same: false, common_channel_ids: null}` next
to the other plan config (`common_channel_ids`: `null` = every mic in the plan, or a selection).
The blobs are **never** put in the read model or on the job room (same rule as the plan itself):
the tab gets metadata (who has a preset, which mic has a baseline, when, size); blobs go only to Link.

## Protocol (Link protocol 4)

| Direction | Type | Payload |
|---|---|---|
| Link → server | `sync.hello` | `capabilities.preset_scopes: [{name, bit}]` (`bit` is the mask value, 1 << position) read from the console, so the UI offers the right checkboxes |
| server → Link | `preset.capture` | `{request_id, job_id, list_id, kind: "person"\|"baseline"\|"common", key, channel_number, scope}` (read only) |
| Link → server | `preset.captured` | `{request_id, job_id, list_id, ok, error?, blob}` |
| server → Link | `ontime.presets` | `{job_id, list_id, enabled, scope, reapply_same, people: {key: blob}, baselines: {channel_number: blob}, common: {blob, numbers: null\|[n]}\|null}`, sent where `ontime.live` is. The common blob is sent **once** with the mics it covers, not copied per channel |
| Link → server | `preset.report` | best effort, display only: what was applied / restored / adjusted for the last song |

`ontime.live` entries gain `persons: [person keys]` (additive; an old Link ignores it). A preset is
applied only when **exactly one** person is on the mic that song; two on one mic (a double-booked
piano) gets no preset and is logged.

## Link, per running-song change (local)

For each managed mic `n` with the song's single person `p` (or none), and `applied[n]` = who is
currently applied there:

1. `p` has a preset, `n` has a baseline, presets are enabled → if `applied[n] == p` and not
   `reapply_same`: nothing; otherwise **apply** `p`'s blob retargeted to `n` with the list scope.
2. else if `applied[n]` is set → **restore** `n`'s baseline, `applied[n] = None`.
3. Restores run before applies, one mic at a time.

A mic's baseline is its own if it has one, else the common one if it covers that mic.

Every apply/restore is **verified** by reading the channel back (a few ms normally, up to ~3 s):
already matching before the write → nothing is written; matching after → `ok`; changed but not
all the way → `adjusted` (the console clamped a value); **unchanged from before** (the console
ignored it, which it does silently) or a section missing → `failed`, retried once. An ignored
recall leaves old values in place, so "numbers differ" alone cannot tell a clamp from a failure.
A failed apply is not marked applied and not retried in a loop (the next cue tries again); a failed
restore is kept and retried every few seconds, because a mic must not stay on someone's preset. `applied` is
cached on disk with the other state, so a Link that restarts mid-show can reconcile (restore mics
whose person is no longer on them). Ontime stopping restores everything. Nothing is written when
Mixing Station refuses writes (`write_blocked`) or in `dry_run` (logged only).

## UI (Mic plan tab, section "Person presets")

Master switch (off), scope checkboxes (from the Link's `preset_scopes`), "re-apply" option; a
**Capture baseline** button per mic; per person **Capture preset** (from a chosen mic) and delete,
each with when/where it was captured; the last report ("Song X: Anna applied, Bo restored").
Phones: cards, not tables (AGENTS.md §10). `micplan.upsert` carries the realtime update.

## Slices

1. API: `presets` column + migration, config, capture endpoints, `ontime.presets` push, protocol 4.
   *(done)*
2. Link: capture, the apply/restore engine with verification and the on-disk `applied` state.
   *(done)*
3. Web: the section above, en + sv.
4. Tests throughout: fakes for the console in Link, API tests, Playwright with the fake Link.
5. **Preset editor** (after the above): edit a captured preset instead of re-capturing it, at least
   **EQ, compressor and gate**, later other sections. Open points to settle first: the blob is
   opaque and console specific (a GLD's `eq.generic["bands.1.gain"]`), so the editor needs a
   per-console description of the parameters (names, ranges, units; Mixing Station serves these at
   `GET /console/data/definitions2/{path}`) rather than hard-coded fields; the console clamps
   out-of-range values, so the editor should show the clamped result; the gate section was not
   covered by the test channel (bit 2, `gate`), and must be captured and tried the same way first.

## GLD trial (2026-12-02)

Link's own engine code was run against a real GLD, on two unnamed spare channels only (Dyn+EQ scope,
never faders or names), after capturing three real blobs through Link's capture path (two person
presets and a baseline). 18/18 checks passed: apply onto a different mic than the one captured on,
swapping a mic to the next person, restoring an idle mic to the baseline, restoring everything when
the show ends or presets are switched off, `reapply_same` putting back a hand tweak (and leaving it
alone when off), a clamped value reported as `adjusted`, and faders/names untouched. A pass took
20-130 ms. It found one thing to fix: a clamped value waited out the whole 3 s verify window, which
would add 3 s per mic to a cue; a recall that has changed the channel and then stays put for 250 ms
is now done (284 ms measured).

## Risks

- A person's preset captured on one mic is applied to another: levels (gain/headamp) are outside the
  default scope for that reason; widening the scope is the user's explicit choice.
- Baseline goes stale if someone retunes a mic by hand: re-capture, and show its age.
- A Link crash mid-song: mitigated by the cached `applied` state and reconcile on start.
- Other consoles: blobs are opaque, scopes come from the console, but only a GLD has been tried.
