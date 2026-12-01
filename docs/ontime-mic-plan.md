# Ontime mic plan

Suggests which singer uses which microphone from an [Ontime](https://github.com/cpvalente/ontime)
rundown, and — only after the user accepts — writes the names into the channel list and a tagged
block into Ontime. Verified against Ontime **4.16.0**.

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
  accepted mic, fewer mics. Past a node budget the result is "best found" (`exact: false`).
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

## Protocol (utility ↔ Stagewire, on `/ws/sync-utilities`)

| Direction | Type | Payload |
|---|---|---|
| server → utility | `ontime.watch` | `{watches: [{job_id, list_id, rundown_id}]}` — sent on connect and when a plan is configured; empty list stops polling |
| server → utility | `ontime.fetch` | `{request_id, job_id, list_id, rundown_id}` |
| utility → server | `ontime.rundown` | `{request_id, job_id, list_id, ok, error?, rundown_id, loaded, rundowns, custom_fields, rundown}` — sent for a fetch, on the first watch pass and whenever the rundown revision changes |
| server → utility | `ontime.write` | `{request_id, job_id, list_id, rundown_id, write_key, writes: [{event_id, expected, value}]}` |
| utility → server | `ontime.write.result` | `{request_id, job_id, list_id, ok, error?, results: [{event_id, status}]}`; status is `written`, `stale`, `missing`, `not_loaded` or `error` |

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
