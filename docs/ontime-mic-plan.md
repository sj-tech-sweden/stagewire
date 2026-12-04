# Ontime mic plan

Suggests which singer uses which microphone from an [Ontime](https://github.com/cpvalente/ontime)
rundown, and — only after the user accepts — writes the names into the channel list and a tagged
block into Ontime. Verified against Ontime **4.16.0**. Ontime **4.7.0** was tried and fails with `HTTP 404` on
`/data/rundowns/...`; use 4.16 or newer.

## The one rule

**Nothing is written to the channel list or to Ontime until the user accepts a proposal.**
Fetching the rundown and recomputing only write the `mic_plans` row. `accept` is the only step that
edits channels and the only step that asks Link to write to Ontime.

## How it fits together

```
Ontime (venue LAN) ──HTTP──▶ Link "ontime" plugin ──sync socket──▶ Stagewire API
                                                                    │ parse + solve
                          Sound list ▸ "Mic plan" tab ◀─ REST/WS ───┘
                                │ user reviews, then Accept
                Stagewire ──ontime.write──▶ Link ──HTTP──▶ Ontime (Ljud block)
```

- **Link** is deliberately dumb: it reads the rundown and, on an explicit `ontime.write`, patches
  one custom field. All planning is in the API (`app/domains/micplan/`).
- The Ontime URL is set per Link utility in its settings dialog (**Ontime** tab, domain `ontime`).
  Ontime has no API auth, so there is no token. `ontime_poll_seconds` stays operator-local.
- One plan per `(job, channel list)`; the rundown (`rundown_id`) is chosen per list.

## Data model

Table `mic_plans` (JSON columns, so a new role or warning needs no migration):

| Column | Meaning |
|---|---|
| `config` | field names (`solist_field`, `write_field`), role → channel mappings, ignored names |
| `snapshot` | last rundown, already parsed into songs |
| `accepted` | the last accepted assignment (kept where still valid on recompute) |
| `proposal` | the pending suggestion, or `null` |
| `last_fetch` / `last_write` | outcomes shown in the tab |

Two channel attributes (plain JSON attributes, no schema change):

- `mic_plan_applicable` — the user ticked this channel as a usable shared mic.
- `mic_plan_names` — the names **the plan** wrote. `performer_name` is written as
  *manual names + plan names*, so a hand-typed instrument player is never lost and a recompute only
  replaces the plan's share.

## Rules the solver follows (`solver.py`)

- Everyone keeps **one shared mic for the whole show**; a mic may serve several people if they never
  sing in the same song (a graph colouring — hard constraint).
- **Permanent pin**: a name typed on a channel (`performer_name`) is that person's own mic. It is
  exclusive and counts even when the channel is not ticked.
- **Role mic** (e.g. `Pianist` → the piano channel): in a song, a soloist who is also that song's
  player sings on the role mic and needs no shared mic *for that song*; in other songs they use
  their normal one. More roles are just more config rows. Everyone the role field names (the
  pianists) is also written as a performer of that instrument's mic, whether or not they sing solo;
  they are not added to the `Ljud` block, which lists only who sings in the song.
- Soft preferences, in order: a gap between different people on one mic, keep the previously
  accepted mic, fewer mics, and the **mic preferences** below. Past a node budget the result is
  "best found" (`exact: false`).
- **Mic preferences** (config `mic_preferences`, mic channel id → `{person_key, priority}`, set from
  the small control under each ticked mic tile). Two kinds: with a person, "this person should get
  this mic if possible" (priority 1-5, a 0 counts as 1); without one, a rank, "this is one of the
  best mics, use it first" (only the difference between mics matters, so ranking every mic the same
  changes nothing). They are *costs*, never rules: they cannot make a plan infeasible, lend a
  pinned mic, or put two co-singers on one mic. A priority-1 wish (cost 5) is not worth moving
  someone off their accepted mic (20), a priority-5 wish (25) is. They are costs on purpose: the
  search prunes on "cost so far >= best", which stays exact only while no step can lower the total.
  Saving the connection form or the live-names switch leaves the stored map alone; only a save that
  sends `mic_preferences` replaces it.
- If the ticked mics are not enough the proposal reports `needed_mics`, assigns whom it can and
  **cannot be accepted**.

## Parsing (`parsing.py`)

- Names are split on `,` `&` `/` `;` `+` `och` `and`; matching is exact after trim + case-fold
  (so *Mikael* and *Mikaela* stay different people). Ignored names (placeholders like `X`) get no mic.
- Field keys keep their capitals in Ontime (`Solist`, `Ljud`), so configured names are resolved
  case-insensitively against `GET /data/custom-fields` and the **stored key** is what is written.
- Only `type: "event"`, non-skipped entries count; `cue` is not unique so songs are keyed by event id.

## The `Ljud` block

`[Mic: Anna:Mic 3, Kalle:Mic 1]` (that song's soloists, the channel's source label — `Mic <n>` if
empty) is **appended** to the existing text; later runs replace only the block. Before writing, Link
re-reads the event and skips it (`stale`) if its field is no longer what the preview saw. It also
refuses (`not_loaded`) when the plan's rundown is not the one Ontime has loaded, because
`/api/change` only targets the loaded rundown.

## The `Mikbyten` field (mic changes)

`Ljud` keeps the **full** lineup for the sound technician. A second, separate Ontime custom field
(default name `Mikbyten`, configurable per list, empty = off) holds only what **changes hands**
compared with the previous song, so the crew sees the handovers on Ontime's own screens:

```
song 1  Mic 1: Anna; Mic 2: Bo           (first song: everything is new)
song 2  Mic 1: Anna → Cia                (Bo keeps mic 2, so it is not listed)
song 3  Mic 1: Cia → Dan
```

- Built by `live.song_changes` / `format_changes` from the *proposal's own* assignment (the one
  `accept` stores), so it is exactly what the live names and the crew link's "next mic switch" will
  show. A mic that merely goes idle is not listed; only singers appear.
- The field must exist in Ontime (the API reads custom fields but this code never creates one).
  A configured name that Ontime does not have is listed in `missing_fields`; `Ljud` still works.
- The field is **plan-owned**: its whole text is replaced, and a song with no changes gets an empty
  value so a stale line is cleared (an already-empty field is not touched). Like `Ljud`, every write
  is guarded by the text the preview saw and skipped (`stale`) if it changed since.
- The changes field must differ from the soloist, sound-notes and role fields (rejected with 422,
  and refused again if Ontime resolves two names to one field).
- It travels in the same `ontime.write`: each write carries `key` (the custom field) and falls back
  to the request's `write_key`. Link protocol **3** understands `key`. A Link that is older would
  ignore it and write every value into `Ljud`, so Stagewire sends such a Link only the `Ljud` writes
  and records `last_write.skipped_for_old_link`; the tab asks the user to update Link and accept
  again. A Link that never reported a protocol is treated as old.
- Results are matched by `(event_id, key)`, because one song now has two writes.

## Mics needed (`micneed.py`)

The tab also answers "how many shared mics does this show need?", straight from who sings in
which song. It is a pure calculation (never touches channels or the stored plan), recalculated on
every `read_state` and run off the event loop.

Rules, stored per channel list in `config.need` (defaults in `DEFAULT_CONFIG`):

- `gap_songs` (default 1): songs that must lie between two different people on one mic. Measured
  in songs, not minutes: Ontime timing stays on the LAN. Songs without soloists still count.
- `max_people_per_mic` (`null` = no limit, 1 = a mic per person).
- `allow_change`: off = everyone keeps one mic all show (exact graph colouring, with a node budget);
  on = people may move between mics song by song (greedy; exact only when it reaches the lower bound).
- `spare_mics` (fixed) and `spare_percent` (of the need, per type, rounded up).

`config.person_types` maps a person key to `handheld|headset|lavalier|instrument` (handheld is the
default and is not stored). A mic is only shared inside one type, so each type is counted apart.
Ignored people need none, pinned people and role-instrument mics are counted as "own" mics.

Both blocks are optional in `PUT .../config`: an omitted block keeps the stored value. The read
model's `need` holds `needed`, `spares`, `total`, `own_mics`, `one_per_person`, `pool` (ticked
shared-pool mics), `missing` (`max(0, total - pool)`), `exact` and a per-type breakdown. The
suggestion is only "tick or add N more"; it does not create channels. Saving rules publishes the
usual `micplan.upsert`, so other clients update live.

## Protocol (utility ↔ Stagewire, on `/ws/sync-utilities`)

| Direction | Type | Payload |
|---|---|---|
| server → utility | `ontime.watch` | `{watches: [{job_id, list_id, rundown_id}]}` — sent on connect and when a plan is configured; empty list stops polling |
| server → utility | `ontime.fetch` | `{request_id, job_id, list_id, rundown_id}` |
| utility → server | `ontime.rundown` | `{request_id, job_id, list_id, ok, error?, rundown_id, loaded, rundowns, custom_fields, rundown}` — sent for a fetch, on the first watch pass and whenever the rundown revision changes |
| server → utility | `ontime.write` | `{request_id, job_id, list_id, rundown_id, write_key, writes: [{event_id, expected, value, key?}]}` (`key` needs protocol ≥ 3) |
| utility → server | `ontime.write.result` | `{request_id, job_id, list_id, ok, error?, results: [{event_id, key?, status}]}`; status is `written`, `stale`, `missing`, `not_loaded` or `error` |

A utility may only report for a plan bound to it. Only ids, titles, cues, `skip` and `custom`
leave the venue LAN — no timing or notes. The socket handler processes each Ontime message in a
**fresh DB session**: the socket's own session lives as long as the connection and would otherwise
serve stale rows (a write result would not match its request).

## REST (`/api/v1/jobs/{job_id}/mic-plan/{list_id}`)

`GET` (read model) · `PUT /config` · `POST /fetch` (202) · `POST /suggest` · `POST /accept` ·
`POST /decline` · `POST /retry-write`. Accept and decline name the exact `proposal_id`; a stale id,
or a channel edited since the preview, returns 409 and changes nothing. A declined suggestion is not
offered again until it actually changes (or the user presses Suggest).

## When the rundown changes

Link polls Ontime's rundown revision and resends the rundown when it moves, and the proposal is
rebuilt. If the **songs** changed under a plan that was already accepted and the new suggestion
differs, the proposal is marked `reason: "rundown"` and people are told to look again, wherever they
are on the job:

- a toast (only when the update arrives live, never for old news on opening the page),
- a warning badge on the **Mic plan** tab, visible from every other tab of the list,
- a banner on the tab with a **Review** button.

An identical rundown (Ontime's revision also moves after our own write) raises nothing. A rebuilt
proposal that is identical to the pending one *keeps its id*, so a review dialog that is open stays
valid when Link re-sends the same rundown. Saving a config change that invalidates the parsed
rundown (field names, utility, rundown) asks Link to read again immediately, because Link only
resends on a revision change.

## Accept is checked against the whole list

`accept` compares a fingerprint of **every** channel (ticked state, label, performer, plan names)
with the one taken when the proposal was built, not just the channels the proposal changes. A mic
unticked or relabelled after the preview, or a name typed by hand on another channel (a pin the plan
never saw), returns 409 and writes nothing. The stage plot's performer labels follow the channel and
are announced to other clients as normal `graph.device.upsert` events.

A retry of an Ontime write keeps the text the user previewed as its `expected` guard, and skips a
song edited in Ontime since, so it can never overwrite a later edit.

## Realtime

`micplan.upsert` — published to the job room on every mutation, payload `{list_id, updated_at}`
**only**. The job room also reaches read-only crew sockets, so the plan itself (singers, mics, songs)
is served only by the authenticated `GET`; clients re-read on the event. Channel changes made by
accept go out as the normal `graph.device.upsert`.


## Crew link: the Mic plan tab (read-only)

The crew (share-token) view has a **Mic plan** sub-tab under **Sound** (issue #193), next to Inputs /
Buses / Patch / Console. It shows the **accepted** plan of the channel list selected there, in two views:

- **By song** (default): the cue list. One card per song in running order with only *who is on which
  mic* in that song; a song with no solo mic says so, so the list stays complete.
- **By mic**: one card per mic that carries someone, with each person and the songs they sing on it.

The running song is marked **Now** (green) and the next **Next** (amber). A **Follow** switch sits at the top next to the view toggle (a setting, set once, not always on screen). A small round **jump to now** button floats at the bottom right, always reachable while scrolling, but shows only while the running song is out of view and Follow is off. Follow keeps the running song in view as the show moves on. Without Follow the view scrolls to the running song once when opened and never by itself afterwards. View and Follow are remembered per device. It is mobile-first: one column of cards on a phone, a responsive grid on a
tablet or laptop, 16px+ text and 44px+ tap targets, no sideways scrolling.

Data: `GET /jobs/{job_id}/mic-plan?token=...` (`micplan.service.crew_plan`), built from the same
`live_payload` table Link follows, so the crew reads exactly what the console shows. Which song is
running comes from the existing `/mic-switch`. Both are re-read on `micplan.upsert`, and the plan also
on channel/list changes (the mic labels are the channels' own). Unlike `/mic-switch` (running + next
only) this serves the **whole show** to anyone holding the link, by decision: it is what the crew
needs. It never carries suggestions, presets, Ontime details or the bound utility, and a plan that was
not accepted yields nothing. It does not depend on "Show who is on each mic live".

### People on their own mic are not mic changes

A person pinned to a mic of their own, or playing a role that has one (the piano), always has that
mic, so nobody has to hand it to them. Such a mic is left out of the **mic-change lists**: the
`Mikbyten` field in Ontime and the crew link's "next mic switch" card. A role mic stays at its
instrument even when a different player sits there song by song, so that is no hand-over either. Everything else is unchanged: they are
active mics in the plan, in the crew's Mic plan tab (a player who does not sing is marked "plays only"; `Ljud` still lists singers only), and in the table Link follows, so their
strips are still named and their presets still recalled on the console.
(`live.live_tables` returns the table and, separately, the set of own mics per song.)

## Live mic names (local-first)

While Ontime runs a song, Link names each mic after the person on it and puts the channel's own
name back when the mic is idle. **Link does this on its own**: it reads the running song from
Ontime (`GET /api/poll` → `eventNow.id`, polled every `ontime_now_poll_seconds`, default 1, on the
LAN) and writes names to Mixing Station, so a show keeps working when the venue loses internet.

```
Stagewire ──ontime.live (per-song table)──▶ Link ──cache on disk──┐
                                             │  ◀── restart, no internet ──┘
Ontime /api/poll ─▶ running song id ─▶ effective names ─▶ Mixing Station (changed strips only)
                                             └─ ontime.now (best effort) ─▶ Stagewire "Now playing"
```

- **The table** (`ontime.live`, `micplan/live.py`): `{job_id, list_id, enabled, rundown_id,
  songs: {event_id: [{channel_number, name}]}}`. Built from the *accepted* assignment only, so a
  pending suggestion never renames a strip. Precedence per song mirrors the solver: pin, then role
  mic (a soloist who plays takes it; otherwise the listed player who does not sing is still named
  there, so the console and the crew know who sits at the piano), then the accepted shared mic; two people on one mic show as
  `Anna / Bo`. It is pushed on connect, on `sync.refresh` (a channel edit can move a mic), on accept,
  on a config save and when the songs change. `enabled` is false until a plan is accepted and while
  the per-list switch `config.live_names` (default on) is off.
- **Link** (`live_names.py`, `engine.py`): the channel snapshot and the tables are cached in
  `stagewire-link-state.json` (`STAGEWIRE_LINK_STATE`), so a restart without Stagewire still works.
  Only the strips the plan names (plus any it renamed before, so they can be restored) are touched,
  and only those whose console name differs, through a light writer (not a full `apply()`). Defaults
  are the channel-list names from the snapshot. A full apply keeps the live names (`desired` is
  overlaid), so a re-sync never flashes the defaults.
- **Edge cases**: Ontime unreachable keeps the current names (unreachable is not "stopped"); nothing
  running restores defaults; a song not in the plan shows defaults; a console that is off is retried
  every 5 s; a plan no longer watched is dropped and its strips restored; a read-only console
  (`write_blocked`) is not hammered.
- **What "accepted" means**: a recorded acceptance (`accepted["at"]`), not "has shared-mic
  assignments". A show where every singer is pinned or on a role mic accepts a plan with no shared
  mics and still names its mics. The per-list `live_names` switch turns off *console renaming*
  only; the crew link's next-switch card and the Mikbyten field follow the accepted plan.
- **While a show runs** (Link): a channel edit (`channel.upsert`) updates the strip's *default*
  name (and the cached snapshot) and the live name still wins until the song changes;
  `sync.unassign` first restores every strip Link renamed, then forgets the plan; once live names
  are off and the defaults are back, Link stops polling Ontime. A table or song change that arrives
  while a write is in flight is never lost (the dirty flag is cleared before the write), and one
  malformed table is logged and skipped instead of ending the loop.
- **Names the console accepts** (`console_names.py`): Mixing Station validates names per console and
  reports it in the parameter definition (Mixing Station's GLD model: `ASCII text`, `Max length 8`). Every name
  Link writes (live names, the full sync, bus/DCA/FX strips) is first transliterated (å→a, ö→o) and
  cut to that limit, so "Björn" → "Bjorn" and "Voc Drums" → "Voc Drum". A name the console still
  refuses is logged once and skipped, never retried in a loop. A name with no usable characters
  (Cyrillic on an ASCII-only desk) fits to empty and is skipped, never written blank; the full sync
  compares the fitted name, so a name the console shortens is not rewritten on every apply.
- **Out-of-date Link**: Link reports `protocol` (`LINK_PROTOCOL`) in `sync.hello`; Stagewire compares
  it with `LATEST_LINK_PROTOCOL` (`sync/schemas.py`) and marks the utility `outdated` (a badge on the
  Sync utilities page, a banner on the Mic plan tab). A utility that never connected is "unknown",
  not outdated. Bump both constants together when Link gains something Stagewire relies on.
- **Display only**: `ontime.now` → `mic_plans.live` → `GET` `live` (song title plus `mics`: who is on each mic right now, from the same
  table Link follows) and the tab's "Now playing" line and mic chips,
  refreshed through the existing `micplan.upsert` (ids only). Nothing reads it to drive the console.
- **Presets per person** (later) will reuse this loop: same "running song changed" trigger.
