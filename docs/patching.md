# Patching: one model, exact sockets

How Stagewire stores a patch, which sockets are free, and how every surface writes and reads the
same patch (issue #263). Read this before changing the soft patch, the chain editors, the device
inspector, the patch drawer or any report that prints a patch.

## 1. The model

**Chain points are the source of truth.** A channel (input chain) or a bus (output chain) keeps
its hops in `attributes.points` on its graph node. Each point names a device and, optionally, the
exact sockets on it:

| Field        | Meaning                                                    |
|--------------|------------------------------------------------------------|
| `in_port`    | the port where the signal arrives at this device           |
| `in_socket`  | the socket on that port (a port with several channels)     |
| `out_port`   | the port where the signal leaves this device               |
| `out_socket` | the socket on that port                                    |

The four keys are optional and are left out of the point when unset. A point without them still
works: the graph sync guesses a port by connector, as it always did.

Video steps carry the **cable into** the step instead: `source_port` / `source_socket` are the
output of the parent device the cable leaves, and `input_port` / `input_socket` are the input of
the step's own device.

Everything else is derived from the points:

- **Edges.** `audio_native.sync_edges` (audio) and `video_native.rebuild` (video) draw one edge
  per hop, with `src_socket` / `dst_socket` taken from the points. The mic's edge lands on the
  first hop's `in_port` / `in_socket`.
- **`dsp_source` (the soft patch).** The socket that feeds a DSP strip is a projection of the
  strip-side hop: the last point on a console-domain device. `console_service.sync_to_chain` writes
  `in_port` / `in_socket` onto that hop when the soft patch changes. `console.derive_from_chain`
  reads it back. `console.stamp_soft_hop` heals older hops on every sync. The hop's
  `patch_label` ("In 5") is kept for display and older readers. It is only rewritten when it is
  empty or names another number; typed text ("Kick split", "In 5 (kick)") is left alone.
- **Bus endpoints.** `derive_out_endpoints` reads a hop's `out_port` / `out_socket`, so an output
  socket picked on a bus chain step becomes the bus endpoint, and the reverse.
  `console_service.sync_output_to_chain` keeps **one hop per device**: two endpoints on one
  stagebox (Out 9-10 and Out 11-12) are one hop labelled "Out 9-10, Out 11-12". A hop the user
  already has on that device is reused and given the socket, and a root hop that *is* the output
  (a chain starting at a stagebox, or the console's own outputs with nothing hanging off it) gets
  its out socket too. The chain editor fills a soft-patched step's Out from the endpoint when the
  stored hop has none.
- **`direct_out`** has no chain steps; it is stored on the channel and counted in occupancy.

The strip-side hop is kept last (`console.pin_soft_patch_last`).

## 2. Socket rules

A **socket key** is `(device_id, port_id, socket)`. A port without `channels` counts as one
socket (`socket = null`).

- **An output socket** carries one patch: one direct out, one bus endpoint, or one cable.
- **An input socket** hears one physical source. Several strips whose hops into it come from the
  same upstream (or from no known upstream) are a **split source**, which is allowed and labelled
  as such. A different upstream is a conflict.
- **Splits are device outputs.** A branch leaves its parent from its own output socket.
- **Not covered by the rule:** link, data, network, dSnake, power and DMX edges keep their own
  validation.

### Occupancy (`api/app/domains/graph/patching.py`)

`Occupancy` is built from the sources of truth, not from edges:

- chain points with exact sockets (audio `in_*` / `out_*`, video `input_*` / `source_*`);
- `dsp_source`, `direct_out` and bus `out_endpoints`;
- hand-made audio and video cables (no `legacy_ref` / `chain`).

Each socket has two slots:

- **`cable`**: what is plugged in. A clash is a different owner with a different known partner,
  so a split source or an unknown upstream is fine.
- **`route`**: what the console routes there. `dsp_source` is shared (split source);
  `direct_out` and bus endpoints are exclusive.

A point without an exact socket occupies nothing (its port is only a connector guess).

A write follows `snapshot` → write → `guard` → commit. `guard` refuses only **new** clashes, so a
conflict that was already in the data is never blamed on an unrelated write; `GET /graph/validate`
reports those instead (section 5).

## 3. The API

All routes are under `/api/v1/jobs/{job_id}`; a venue rig has the same ones under
`/api/v1/venues/{venue_id}` (section 7).

### `POST /graph/patch`

```json
{
  "src": {"device_id": "…", "port_id": "out-xlr3", "socket": 2},
  "dst": {"device_id": "…", "port_id": "in-xlr3", "socket": 9},
  "signal": "audio",
  "owner": {"kind": "channel", "id": "…"},
  "move": false
}
```

- **With an `owner`** (`channel` | `output`), the hop is written into that chain. Missing hops are
  inserted next to their partner, and patching from the channel's own mic lands on the first hop. A
  new last hop becomes the soft patch.
- **Without an owner**, a plain cable is made (amp → speaker, multicore). It is still checked for
  direction, connector and loops (422 as before).
- Video owners are not accepted here (422). Video chains are patched with the video chain PUTs,
  which use the same rule.
- The answer is `{owner, edge_id, moved}`. `moved` lists the channels and buses a move took the
  socket from.

### `DELETE /graph/patch?device_id&port_id&socket&owner_id`

Frees a socket: a cable is deleted, a hop drops its socket fields (and its "In N" label), a strip's
own socket clears its soft patch (the soft-patched hop goes, as clearing it in the grid does). Every
holder lets go, however many strips share a split input. With `owner_id` (a channel / bus / video
node, the `chain` of the connection being removed) only that owner lets go, which is what the
inspector's "remove" sends. The answer is `{"freed": [ids]}`.

A **move** frees differently from an unpatch: the strip that loses its soft patch keeps its hop
(connector, notes, position) and only loses the socket fields and an "In N" label naming it
(`patching._release_soft_patch`). A hop the soft patch itself appended (`soft_patch: true`) goes.

### `GET /graph/sockets?device_id=`

Every socket with its occupants: `{device_id, device_name, port_id, label, connector, direction,
signal, sockets, socket, occupants, shared}`. The pickers load it once and filter on the client.
`label` is the port's label, else "XLR3 in" from its connector and direction (`patching.port_label`).
Each occupant carries `id` (the public id) and `node_id` (the graph node id): the web's chain
editors know a node by `node_id`, which differs from `id` for an imported node.

### The 409 and `move`

Every write that can take a socket answers a conflict with the same shape:

```json
{"detail": {
  "code": "socket_in_use",
  "message": "That socket is already used by Kick (Ch 1)",
  "sockets": [{"socket": {…}, "label": "AR2412 In 4", "occupant": {"kind": "channel", "id": "…", "label": "Ch 1 Kick"}}]
}}
```

- The key is `sockets`, not `conflicts`: `web/src/utils/history.js` treats a 409 with
  `detail.conflicts` as a history conflict.
- **`move`** (a body field on `/graph/patch`, a `?move=true` query param elsewhere) frees the
  occupant in the same transaction, then patches.
- The soft patch keeps its old wording in `message` for its toast.

These writes all go through the same check and all accept `move`:

- `POST /graph/patch`, and `POST /graph/edges` for audio / video sockets (with `move`, its own
  `socket_in_use` / `port_in_use` findings are left to the guard, which frees the holder);
- the channel and bus patch-point create / update endpoints (`.../patch-points`, `.../points`);
- the soft patch PUT, direct out, bulk, auto patch and bus endpoints;
- the channel, bus, video input and video output chain PUTs.

### Realtime

`patching.publish` sends `graph.device.upsert`, `graph.edge.delete` and the legacy
`channel.upsert` / `list.upsert` for everything a write or a move changed. The video chain PUTs
publish their node and edges too. No new event types.

## 4. Surfaces (frontend)

- **`web/src/utils/patching.js`** (pure, unit-tested): socket rows for the pickers, occupant
  labels, `patchConflict(err)`, `retryWithMove(run, confirm)`, and the owner and connection helpers
  the inspector uses.
- **`web/src/composables/usePatch.js`**: `patch`, `unpatch`, `loadSockets` and `withMove(run)`.
  `withMove` runs a write, shows the one shared "move it here?" dialog on a `socket_in_use` 409
  (test ids `patch-move-ok` / `patch-move-cancel`) and retries with `move`. It resolves
  `{cancelled: true}` when the user says no (`isCancelled`).
- **`web/src/components/SocketPicker.vue`**: device → port → socket grid, with free and taken
  sockets, holders, a split badge, search and paging. A taken socket can still be picked; the write
  then asks to move it.

The surfaces that use them:

- **Device inspector:** the Patch section. Pick *From this device* or *Into this device*, this
  device's socket, the other side, and "For" (a channel or bus, or a plain cable; filled in when
  obvious). Connections list in before out, with the socket on both ends.
- **Chain editors** (channel, bus, video input / output): In and Out socket pickers per step. The
  strip-side hop is a normal step with a soft-patch badge. Saves round-trip the socket fields.
  - On a device with a socket list the pickers **replace** the free-text port field, and the label
    is made from the chosen socket ("In 7", a bus hop "Out 3"; typed text is kept,
    `utils/patching.socketLabel`). The free-text field stays only where there is no socket list
    (a device typed in but not created yet).
  - Picking an In proposes the **matching Out** on the same device (In 7 → Out 7, same connector
    first; `utils/patching.matchingOutput`). It follows later In changes until an Out is picked by
    hand.
  - A step added to a channel chain goes **before the soft-patched hop**, between the mic and it.
  - A soft-patched **bus** step stands for one endpoint (`endpoint_id`, filled by
    `busChainEditorSteps`). A stereo / LCR endpoint is picked as **one pair** ("Out 9-10 as a pair:
    L 9, R 10"): a tap moves the whole run, and the label follows ("Out 11-12"). The step's L / R
    (/ C) toggle moves one side on its own (`endpoint_side`), splitting the pair into one-sided
    endpoints, like the soft patch grid's Left / Right. The save moves the bus's `out_endpoints`
    with the step (`patching.move_endpoints_to_hops`): sockets past the end of the port are a 422,
    taken ones the usual 409 / `move`.
- **Device inspector connect form and the canvas connect:** a taken socket asks the same "move it
  here?" question (`withMove` around `graph.createEdge(..., { move })`).
- **Soft patch grid:** unchanged UI. Its writes go through `withMove`.

## 5. Reading it back and reporting conflicts

Every view prints the same hop and socket:

- the signal flow (`channelFlowTree` / `flowTree`);
- the patch drawer (`edgeRows`);
- the crew sheets (the projected `dsp_source` / `direct_out`);
- the PDF patch sheet (`graph_context.patch_sheets`, which reads the points);
- the stage patch and the console sheet (`console_context`).

`GET /graph/validate` adds `socket_conflict` issues for data that breaks the rules: two upstreams
on one input socket, or two patches on one output socket. Each issue is attached to the edges on
that socket so the drawer shows it, or has `edge_id: null` when no edge is involved.

The data migration `zz_p2a3t4c5h6s7_patch_sockets.py` copied existing soft patches and bus
endpoints onto their hops (only filling missing fields, so it is idempotent) and logs jobs with
conflicts.

## 6. Signal direction and labels

Everything reads in the direction the signal travels:

- **Inside a device** the signal goes from an **In to an Out**: "AR2412 In 7 → Out 2".
- **A cable** goes from an **Out to an In**: "AR2412 Out 2 → AB168 In 9".
- **Audio inputs** start at the microphone and end at the mixer. **Audio outputs** start at the
  mixer and end at the speaker.
- **Video** goes camera / computer → switcher, then switcher → screen / projector / recorder. A
  video output row is named after its destination, so its flow ends there.
- **The soft patch is its own step, not a cable.** In a patch list, the soft-patched socket is the
  end of an input path and counts as the console, even when the stagebox then reaches the desk over
  dSnake, Dante or another protocol. An output path starts at its soft-patched output socket. The
  signal flow diagram still draws the console strip after the stagebox, which is intended.

Where this shows:

- the flow diagram (In before Out on each box; each cable names **both of its ends** above the
  line, "Out 9 → In 2", because a box can have many sockets, and its connector and patch label
  under it. The builders set `from_port` on each child: the output that cable leaves its parent
  by, kept per hop even when a bus's hops on one device are merged into one box). The link from a soft-patched device to the console strip, and from a bus to the device
  it is soft-patched out of, is the console's own transport (a dSnake, Dante): it carries no label
  or connector. A bus leaving one device by several sockets is one box naming them all
  ("Out 9–10, Out 11–12");
- the chain editor's folded line (audio "In 7 → Out 2", video "ATEM Out 2 → In 7");
- the inspector (Out above the arrow, In below);
- the auto patch preview ("In 12 → Ch 5", "Ch 5 → Out 12", "Mix 2 → Out 3–4");
- the crew input list ("Rio · In 5", "→ Rio · Out 3");
- the PDF patch sheet: "From → to" is the cable into each hop ("SM58 → AR2412 In 4"), and "Patch"
  is the hop's own sockets (`patching.hop_label`, "In 7 → Out 2").

Check new views against this list.

## 7. The venue base rig (#267)

A venue's Standard Base Rig patches exactly like a job: the same sockets, occupancy, 409 / `move`,
pickers and realtime.

- **One code path, two scopes.** Everything in `patching.py`, the chain writers in `lists.py`
  (`write_channel_chain` / `write_output_chain`) and `console_service.py` takes a *context*
  (`graph/scope.py`, `Ctx`): a job id, or a `VenueScope(venue_id)`. `scope.where` filters rows,
  `scope.row_scope` stamps new ones, `scope.publish` sends to the job or the venue room. A
  `VenueScope` is never a valid path param: route handlers keep `job_id: UUID`.
- **Routes.** `/api/v1/venues/{venue_id}/graph/patch` (POST / DELETE), `/graph/sockets`,
  `/graph/edges` (with `move`), the chain PUTs, `/graph/connect-stagebox` and `/graph/dsnake`.
  The console tab is served by `audio/venue_console.py`: every `console_router` handler and the
  list / bus / channel handlers the tab needs (`TWINNED_AUDIO`), registered again under
  `/venues/{venue_id}/...` with `job_id=VenueScope(venue_id)`. A handler added to that set must
  reach its job only through the context-aware helpers (`scope.require`, scoped lookups). After a
  write, `VenueSyncRoute` redraws the venue's patch cables (`backfill_venue`), like
  `MirrorToGraphRoute` does for a job. Venue syncs queue on the same per-id lock and advisory
  lock as a job's, so two writes at once never draw a cable twice.
- **Old rigs.** Whole-rig saves before #267 put a `device:` ref on venue list nodes, which hides
  them from the list reader; migration `v1e2n3u4e5r6` clears it (`base_rig.stale_native_refs`).
- **Web.** `ConsolePanel` and `DsnakeChains` take `venueId` instead of `jobId` and swap their URL
  root; the Link, mic plan and receivers tabs are hidden on a venue. `usePatch` and the graph
  store take a `scope` (`utils/patching.graphBase`).
- **Inheritance into a job** (`venues/base_rig.clone_base_rig_to_job`, on assign and "Update
  jobs"). The venue's lists become real job lists, matched by name so a second push updates them
  instead of adding copies, with their exact sockets. Derived cables are not copied: the job's
  backfill redraws them. When a venue hop wants a socket the job already uses, **the job wins**:
  the copied hop is kept without that socket, and the push reports the clash
  (`VenuePropagateResult.conflicts`, shown on the Venues page).
- **Inspector.** The venue page uses the job's `DeviceInspector` (`venueId` instead of `jobId`),
  so its Patch section, connections and trace are the job's. Job-only parts (stage-plot links,
  Shure live status, Stockwire booking and asset binding, speaker conversion) are hidden; the
  venue's outlet / group power picker goes in the inspector's `extra` slot.

## 8. Tests

- **Backend:**
  - `api/tests/test_patching.py`: the same patch from every surface reads back the same; the rules;
    move; unpatch; reports; the migration; validate.
  - `test_patch_sockets.py` and `test_soft_patch_projection.py`: the point fields and the
    projection.
- **Frontend unit:** `web/e2e/unit/patching.spec.ts`, and the flow / label cases in
  `web/e2e/unit/workspace.spec.ts`.
- **Playwright:** `web/e2e/patching.spec.ts` covers the inspector, the move dialog, the phone
  layout, and the chain editor read back in the flow.
- **Venue:** `api/tests/test_venue_patching.py` (socket rules, isolation, inheritance and the
  reported clash, the console routes), and the console tab case in `web/e2e/venue-base-rig.spec.ts`.
