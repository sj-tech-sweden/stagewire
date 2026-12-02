# Person presets

Settings that follow a person: when a singer takes a mic, Link recalls **their** EQ / compressor on
that channel, and when they leave it puts the mic back to its neutral **baseline**. Builds on the
live mic names ([ontime-mic-plan.md](ontime-mic-plan.md)): same trigger (Ontime's running song
changes), same local-first rule (Link does it with what it has cached, no internet needed).

**Off by default** and meant to be tested a lot before a real show.

> **Verification status, read this first.** Everything here has been run against **Mixing Station
> Desktop in offline mode with a GLD model**, and against fakes in the test suites. It has **not** been
> run against a physical console of any kind. See "Not yet verified on hardware" below.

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

## What Mixing Station does (observed against its offline GLD model, 2026-12-01)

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
5. **Preset editor** (EQ, compressor and gate; other sections later), see below. *(next)*

## Learning from the show

An option (off by default, per list: `config.presets.learn`) lets tweaks made on the console **during
the show** follow the person, for the case where there was no time to perfect every channel.

- **Persons only.** Baselines (the common one and a mic's own) are never changed by the show: they stay
  exactly what the user captured or edited.
- **What is watched**: each mic that currently carries a person's preset (Link recalled it and read
  the settings back, so it knows what the console holds), and each mic whose single person has **no
  preset yet** but which has a baseline (so it can be put back), watched from the state it is in.
- **When a tweak counts**: it must stay put for `LEARN_SETTLE_SECONDS` (3 s), so a fader move in
  progress is not captured halfway; checked every `LEARN_POLL_SECONDS` (2 s). At the **cue change**
  any pending tweak is taken at once, before a replace or a restore would overwrite it. Link's own
  recalls are never mistaken for tweaks (it compares with what it read back).
- **Where it goes**: Link updates its own table and cache immediately (so it works offline and the
  next cue already uses it), marks the mic as carrying that person's settings (so the end of their
  song restores the baseline), and sends `preset.learned {job_id, list_id, key, channel_number,
  blob}`. Until Stagewire's own table carries the same settings the learned preset is kept in the
  cache and wins over an older table (a reconnect must not undo it); a table that says learning is off
  drops it.
- **Stagewire** accepts it only while presets and learning are on, for a person the rundown names,
  under the list's current scope. It keeps the version from **before the show's first change**
  (`previous`), so the person's card offers **Undo** (`POST .../presets/people/{key}/revert`); a person
  who had no preset gets one that cannot be undone (delete it instead). A re-sent identical report does
  not push the undo copy out.
- Link protocol **5** (`preset.learned`, `learn` in `ontime.presets`).
- Link protocol **6** (`names` in `ontime.live`): presets are **independent of live names**. The accepted
  plan's per-song table is sent whenever the plan is accepted (`enabled`); `names` says only whether Link
  should rename strips. Switching live names off leaves presets running, and an older Link (protocol 5)
  keeps treating `enabled` as "names on", so it needs the update to run presets with names off.
- A mic whose person left but whose baseline could not be restored (a failed write) stays pending: Link
  retries the restore every 5 s, also after a restart, and does not run the normal preset pass over it.
- Known limit: a scene recall or another source changing the mic during a song also looks like a
  tweak. That is why the option is off by default and the undo exists.

## Preset editor

Edit a captured preset (a person's, the common baseline, a mic's own) instead of re-capturing it.

Layout: the dialog is 780 px wide, except on the **Sends** tab where it uses up to 96% of the screen
(max 1800 px) and the strips sit in an auto-fill grid, so all 18 sends fit in one row on a wide screen
and wrap (never scroll sideways) on a laptop or phone.

**Observed against Mixing Station's offline GLD model (2026-12-02, spare channel 35, restored exactly afterwards):**

- A blob carries `eq.generic`, `dyn.generic` and `gate.generic` (scalars like `thr`, `ratio`,
  `bands.1.gain`, `on`). Gate, compressor and EQ edits recall **together in one blob**.
- The console **quantises** some values to its own grid: `thr`, `gain`, `ratio`, `range` and
  switches land exactly; `attack`, `hold`, `release`, `Q` and `freq` come back 0-2% off (hold 50 ->
  50.319, Q 2.0 -> 1.83). So an edited value may read back slightly different; Link classes that
  `adjusted`, which is fine, and the editor says so.
- The **high-pass filter** (`eqMisc.generic["preamp.filter.0.*"]`) is **not** recalled under the EQ
  scope (it belongs to the console's Config scope, which carries other settings too). The editor
  does not offer it yet.
- Mixing Station **describes every parameter**: `GET /console/data/definitions2/ch.N.<path>` gives
  `{type, title, unit, min, max, delta, enums?}` (e.g. gate `thr`: float, dB, -72..18, step 0.1).
  Blob sections map to paths: `eq` -> `peq` (`bands.N.freq|gain|q|type`, `on`), `dyn` -> `dyn`,
  `gate` -> `gate`.

**More sections (observed against the offline GLD model, 2026-12-02):** besides `eq`, `dyn` and `gate` the editor offers
`headamp` (preamp gain, pad, +48V), `main` (level, pan, assignment: the fader), `sends` (per destination:
on, level, pan, pre/post; only the controls a destination has, 18 destinations here), `delay` and `cfg`
(polarity, trim, 16 mute groups, 16 DCAs). All of them recalled correctly on a spare channel (preamp gain
and pad, delay, main level and pan, polarity and mute group, send on/level/pan) and restored exactly.
Where a section keeps its values differs (`headamp` has no `generic` level), so the API and Link share one
table of locations. Descriptions are asked once per *kind* of setting (the 18 sends and 32 group switches
share their ranges). **Left out on purpose:** `routing` (the input's source socket: the physical patch)
and `name`. **Insert Routing and Insert (FX)** return nothing on this GLD, so there is nothing to edit;
a console that has inserts would need its own look. A list only gets these tabs if its scope includes
the parts (default is still EQ + Dyn). Phantom power and faders carry a warning in the editor, and the
editor never changes +48V unless asked.

**Design**

- The blob stays opaque to Stagewire except for a **whitelist of editable sections** (`eq`, `dyn`,
  `gate`, `headamp`, `main`, `sends`, `delay`, `cfg`): the server only ever changes an existing scalar leaf under `data.<section>.generic`, of
  the same type (bool / number), inside the console's min/max when known. It cannot add or remove
  keys, so an edit cannot produce a blob the console would reject structurally.
- **Descriptions come from the console through Link**: `preset.describe {request_id, list_id,
  channel_number, scope}` -> `preset.described {request_id, ok, sections: {section: {key: {title,
  type, unit, min, max, delta}}}}`, cached with the plan so the editor works without Link.
- `GET .../presets/{kind}/{key}/values` returns only the editable scalars (not the whole blob);
  `PUT` merges validated edits, stamps `edited_at`, and pushes the new table to Link.
- UI: an Edit button on each preset opens a dialog (maximised on phones) with EQ, Compressor and
  Gate groups built from the descriptions: switches, number inputs with min/max/step, units. A note
  says the console rounds timing and frequency values. Optional later: apply the edited preset to a
  test mic to listen before the show.
- Out of scope for now: sidechain filters, parallel compression, EQ band types as names, HPF, and
  anything outside the list's scope.

Sub-slices: **5a** API (describe, values GET/PUT, validation) + Link (`preset.describe`);
**5b** web editor dialog; **5c** tests (unit, API, Playwright with the fake Link).

## Trial against Mixing Station's offline GLD model (2026-12-02)

Link's own engine code was run against **Mixing Station Desktop in offline mode with a GLD model** (not
a physical console), on two unnamed spare channels only (Dyn+EQ scope, never faders or names), after
capturing three blobs through Link's capture path (two person presets and a baseline). 18/18 checks
passed: apply onto a different mic than the one captured on, swapping a mic to the next person,
restoring an idle mic to the baseline, restoring everything when the show ends or presets are switched
off, `reapply_same` putting back a hand tweak (and leaving it alone when off), a clamped value reported
as `adjusted`, and faders/names untouched. A pass took 20-130 ms. It found one thing to fix: a clamped
value waited out the whole 3 s verify window, which would add 3 s per mic to a cue; a recall that has
changed the channel and then stays put for 250 ms is now done (284 ms measured). Learning from the show
(9/9) and recall of the extra editor sections (preamp, delay, main, config, sends) were checked the same
way.

## Not yet verified on hardware

What an offline model may do differently from a console on the network, and what to watch for:

- **Timing**: recall over a real network and a real console may be slower or less regular than the
  few milliseconds seen offline. Link reads back and waits up to `PRESET_VERIFY_SECONDS` (3 s), but
  cue-time latency on hardware is unmeasured.
- **Values the console clamps or quantises** may differ from the offline model. The "raw never-initialised
  values" (attack 0.001, gain -90) seen on untouched channels are probably an offline-model artefact.
- **Other clients** (iPad apps, the desk itself) changing a mic during a song look like tweaks to
  *learn from the show* (off by default, with an Undo).
- **A different console model has a different shape.** Scopes, section names, parameter paths, value
  ranges and name limits all come from the console. The code takes scopes and ranges from Mixing Station
  (`/app/presets/scopes`, `definitions2`) and offers an editor section only if the captured blob
  contains it, but the *path names* it asks about (the EQ node is `peq` on a GLD) and the section
  locations are GLD-shaped. On another model a section may simply be missing or have no ranges (the
  editor then holds values to rough defaults and says so), which fails safe but is untested. A
  **CQ-18T has not been tried at all.**

How it is made to fail safe: presets, learning and live names are each **off by default**; a mic with no
baseline is never written; every recall is read back and reported `ok` / `adjusted` / `failed` (a failed
restore is retried, a failed apply is not); Link writes nothing when Mixing Station refuses writes
(`write_blocked`) and nothing in dry-run; names are fitted to the console's own rules; the editor only
changes existing values of whitelisted sections and never the patch (`routing`) or the name.

**Planned verification, in order** (the step-by-step version is in
[hardware-test-checklist.md](hardware-test-checklist.md)):

1. **CQ-18T** (before the rehearsal): live names first, then a preset on a spare channel with the
   console's own scopes: check that `preset_scopes` shows the right parts, capture, edit, recall and
   restore, and look for what differs from the GLD model (the editor tabs that appear, missing ranges).
2. **GLD** while it is being set up, if there is time: the same, more thoroughly.
3. **Rehearsals**: at least **live names**; EQ and compressor presets if there is time.

## Risks

- A person's preset captured on one mic is applied to another: levels (gain/headamp) are outside the
  default scope for that reason; widening the scope is the user's explicit choice.
- Baseline goes stale if someone retunes a mic by hand: re-capture, and show its age.
- A Link crash mid-song: mitigated by the cached `applied` state and reconcile on start.
- Other consoles: blobs are opaque, scopes come from the console, but only a GLD has been tried.
