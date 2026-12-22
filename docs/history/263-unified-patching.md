# Issue #263: one patching model (exact sockets, one write path, same everywhere)

> **History.** Done: issue #263 was merged as PR #265 (2026-12-09). The current patch model is in [../patching.md](../patching.md).

Branch: `feat/263-unified-patching` from `origin/main`. One PR.

## Step 0: plan in the repo, so work can continue on another computer (done)
1. Create the branch from `origin/main`.
2. Add this plan as `docs/plans/263-unified-patching.md`, with a **Progress** checklist at the end. There is one
   box per numbered section below, plus "Handover notes" (what is done, what is next, any decisions made while
   working, and the commands to resume).
3. Commit it (`docs: plan for #263 unified patching`) and push with upstream, then open a **draft PR** that links
   #263.
4. After each section is finished: tick its box, update the handover notes, commit the work and the plan
   together, and push. A second computer can then `git fetch && git switch feat/263-unified-patching` and pick
   up from the notes.

## Context
Patching works well in the soft patch grid and soft-patch auto patch, but not in the device inspector or the
chain/flow editor:
- **Inspector is output-only.** The inspected device is hard-wired as the source (`DeviceInspector.vue` `connect()`,
  `sourcePortOptions` = `direction === 'out'`). Its own inputs are never offered.
- **No exact socket.** Inspector source ports are per connector group (`out-xlr3 (xlr3)`), and nothing shows
  free/in-use. Audio chain steps (`ChainStep`, `api/app/domains/graph/lists.py:114`) have no port or socket.
  So every derived hop edge gets a port guessed by connector (`Backfill.port`, `backfill.py:121`). Only the
  soft-patched hop gets a real socket (`_soft_port`, `audio_native.py:1343`).
- **Two stores.**
  - The real source of truth is each channel/bus node's `attributes.points` (chain). `dsp_source` and the hop
    edges are derived from it by `backfill_job` → `sync_edges` / `reconcile_soft_patch` (chain wins, via
    `parse_socket` on the free-text `patch_label`).
  - A patch drawn in the inspector or drawer (`POST /graph/edges`) is a free-standing edge that never reaches
    the chain or `dsp_source`.
  - Views read different stores, and the client compensates for lost hops (`chainStepsWithLock`,
    `withLockedLast`, `lockedStepIndex`).
- **Occupancy rules differ per surface.**
  - Soft patch: output sockets are exclusive (409); input sockets may be shared (split source).
  - Edges: `topology.validate_edge` checks `dst_socket` only, and only for hand-made edges, never for
    sync-made ones.

Decisions (user):
- **Chain points stay the single source of truth.**
  - Steps gain exact in/out port + socket.
  - `dsp_source` becomes a pure projection.
  - Inspector/drawer audio patches for a channel or bus are written into its chain.
- **Split source stays:** several strips may read one input socket.
- **Occupied socket → structured 409 + "move it here?"** in every surface.
- **One PR.**

## Rules (enforced in one place)
- **Socket key** = `(device_id, port_id, socket)`. A port without `channels` counts as one socket (`socket = null`).
- **Output socket:** at most one patch.
- **Input socket:** at most one *physical source*. Several strips whose hops into it come from the same upstream
  (same source device/port/socket, or no source set) are a split source and allowed (labelled as now). A
  different upstream is a conflict.
- **Splits are device outputs.** A step's out socket must be free; branching (bus / video "From step") draws
  each branch from a distinct output socket of the parent device when one is picked. The existing
  shared-parent-port data stays readable and is reported, not broken.
- **Out of scope for the rule:** link/data/network/dSnake/power/DMX edges keep their current validation
  (dSnake already point-to-point).

## Backend

### 1. Socket fields on chain points
- **Points** gain optional `in_port`, `in_socket`, `out_port`, `out_socket`.
  - Read/written by `new_point` / `create_point` / `update_point` / `_store_points` (`audio_native.py:794-900`).
  - Allowed in `ChainStep` (`lists.py:114`), and in the legacy patch-point schemas in `audio/schemas.py`.
- **Video steps** already have `source_port` / `input_port`; add `source_socket` / `input_socket`
  (`lists.py:419`, `video_native.py`).
- **`sync_edges` uses them** when set (`audio_native.py:1125-1255`):
  - the edge `src_port` = previous step's `out_port`, with `src_socket`;
  - `dst_port` = this step's `in_port`, with `dst_socket`;
  - the `channel_sources:` edge from the mic lands on the first hop's `in_port` / `in_socket`;
  - unset fields fall back to `builder.port(...)` exactly as today (old data renders unchanged).
- **`video_native.rebuild`** does the same for `source_socket` / `input_socket`.
- **Remove `_soft_port`:** the soft-patched hop is just a point whose `in_port` / `in_socket` are set.

### 2. `dsp_source` as a projection
- **`console_service.sync_to_chain`** (`console_service.py:434`) writes `in_port` / `in_socket` on the console-domain
  hop (keeping `patch_label="In N"` for display and old readers) instead of relying on `patch_label`.
- **`reconcile_soft_patch` / `console.derive_from_chain`** (`console.py:1066-1150`) derive `dsp_source` from the
  last console-domain hop's `in_port` / `in_socket`. They fall back to `parse_socket(patch_label)` only for points
  without them.
- **The same for `direct_out`:** the first hop after the console with `out_port` / `out_socket` on the console
  step. Bus `out_endpoints` already derive from points (`derive_out_endpoints`); add the port/socket fields there.

### 3. One patch operation: `app/domains/graph/patching.py` (new) + router
- **`socket_occupancy(nodes, edges) -> dict[key, Occupant]`.** Built from all audio/video edges (which now carry
  real sockets) plus `dsp_source` / `direct_out` / `out_endpoints`. An occupant says who it is
  (`{kind: channel|bus|edge, id, label "Ch 5" / "Mix 2" / "Stagebox → GLD"}`), its upstream key, and its
  direction. Used by every check below and by the read endpoint.
- **`patch(db, job_id, PatchRequest)`**: `src {device_id, port_id, socket?}`, `dst {...}`,
  `owner? {kind: channel|output|video_input|video_output, id}`, `move: bool`, `connector?`, `patch_label?`.
  - **With an owner:** inserts or updates the hop in that chain's points:
    - finds the step for `src.device` and the next step for `dst.device`;
    - inserts the missing step(s) in order (before the console for an input chain);
    - sets `out_*` / `in_*`;
    - runs `backfill_job`.
  - **Without an owner:** a device-to-device cable (amp → speaker, multicore). It goes through the existing
    `create_edge` path with `src_socket` / `dst_socket`.
  - **Conflicts:** checks both sockets against occupancy using the rules above.
    - On conflict: **409** `{"code": "socket_in_use", "socket": {...}, "occupant": {...}}`.
    - With `move=true`: frees the occupant in the same transaction. A chain hop gets its `in_*` / `out_*`
      cleared (or `dsp_source` re-derived); a free edge is deleted. Then it patches.
- **`unpatch(db, job_id, key | edge_id)`**: the inverse.
- **Router.**
  - `POST /jobs/{job}/graph/patch` and `DELETE /jobs/{job}/graph/patch`.
  - `GET /jobs/{job}/graph/sockets?device_id=` returns each port's sockets with
    `{port_id, label, connector, direction, socket, occupant | null, shared_with}`. Venue variant only if the
    base rig needs it (it doesn't patch channels; skip unless trivial).
  - Realtime: the backfill's `publish_changes` plus `graph.device.upsert`, and `channel.upsert` / `list.upsert`
    through the existing `mirror._publish_owner`. No new event types.
- **Every write path routes its occupancy check through `patching`:**
  - soft patch `assign_socket` / `assign_many` / auto plan `taken` set (`console_service.py:350-760`,
    `console.soft_patch_plan`);
  - channel/output/video chain PUTs (`lists.py:356,373,605,631`), which now validate the step sockets;
  - `create_edge` for audio/video sockets (`router.py:627`; `topology.validate_edge` keeps its other checks).

  They all return the same 409 shape and all accept `move`. The soft patch keeps its existing strings in
  `detail.message` for the toast.
- **Also fix:** the video chain PUTs and `fill-from-switcher` currently publish no realtime events (rule 11);
  have them publish like the audio chain PUTs.

### 4. Existing data
- **Alembic data migration** (`api/migrations/versions/zz_*_patch_sockets.py`):
  - copies `dsp_source` → `in_port` / `in_socket` on the matching hop point, and `direct_out` likewise;
  - does not touch anything else;
  - logs a per-job count of conflicts.
- **Report:** `GET /graph/validate` (`router.py:1083`) adds `socket_conflict` issues (two different upstreams on
  one input socket, two patches on one output socket). These show in the existing issues UI, so legacy
  violations are reported, never dropped.

## Frontend

### 5. Shared socket picker
- **`web/src/utils/patching.js` (new):**
  - `socketRows(sockets, deviceId, direction)` groups the `GET /graph/sockets` answer for the picker, reusing
    `portLabelOf` / `groupPortsByDevice` / `socketRunText` naming. Label: `AR2412 · In 3 (XLR3)`.
  - `occupantLabel`.
  - `patchConflict(err)` parses the 409.
- **`web/src/components/SocketPicker.vue` (new):** device select → port list with `used/n` badges → socket grid.
  - Free sockets are outlined, taken ones show their owner, a split-source badge appears where shared.
  - Search/paging via `pageOf` for big stageboxes.
  - Direction prop; `v-model {device_id, port_id, socket}`.
  - It visually reuses the ConsolePanel socket grid; that grid is not rewritten.
  - Phone: the grid wraps; the port list becomes a select on `$q.screen.lt.sm`.
- **`web/src/composables/usePatch.js` (new):**
  - `patch(payload)` calls `POST /graph/patch`;
  - on a `socket_in_use` 409 it shows one shared dialog ("Socket In 3 on AR2412 is used by Ch 5 — move it
    here?") and retries with `move: true`;
  - used by every surface below, so conflicts look the same everywhere.

### 6. Surfaces
- **Inspector (`DeviceInspector.vue`):** replace the connect form with a "Patch" section.
  - **Direction toggle:** *From this device* / *Into this device*.
  - **This device's side:** a SocketPicker filtered to its outs or ins.
  - **Other side:** SocketPicker (device + socket).
  - **"For" (owner) select:** channels/buses whose chain passes through either device, pre-filled when
    unambiguous, with "None (plain cable)" as an option.
  - The connection list shows sockets (`portLabelOf(dev, port, socket)` on both ends).
  - `PortUsage` reads socket occupancy.
  - Remove calls `unpatch`.
- **Chain editor (`ChainDialog.vue`):**
  - Each step gets an *In* socket picker (into this device). A step that feeds a branch, or the source, gets an
    *Out* picker.
  - Steps send `in_port`, `in_socket`, `out_port`, `out_socket`.
  - The soft-patched hop is no longer a locked synthetic step. It is a normal step whose In socket is the soft
    patch, editable here or in the grid, with the badge kept.
  - Remove `chainStepsWithLock`, `withLockedLast`, `lockedStepIndex` and their call sites
    (`ChannelListEditor.vue:842,1718`, `channelFlowTree` `workspace.js:786+`). `busChainEditorSteps` keeps
    `hidden`, but no longer synthesises locks.
  - The video editor's free-text `source_port` / `input_port` fields become pickers.
- **Soft patch grid (`ConsolePanel.vue`):** keeps its UI, but `clickSocket` / `assignSocket` use `usePatch` for
  the conflict/move dialog. The server enforces the same rule.
- **Mic source picker (`ChannelListEditor.setSource`):** unchanged. The server lands the mic on the first hop's
  real socket.

### 7. Views (read-back, same data everywhere)
- **Edges now carry the real sockets:**
  - `channelFlowTree` / `chainForm` read `dst_socket` / `src_socket` from edges, plus the `in_socket` /
    `out_socket` fields;
  - `patchSummary`, the drawer (`edgeRows` shows both sockets), crew sheets (via the projected `dsp_source`),
    PDF patch sheet (`graph_context._chain_points`), stage patch (`console_context.stage_patch_rows`), console
    sheet `_signal_path` (points, now with sockets) and cable list all show the same hop and socket.
- **Small reader updates** where a socket label is printed: `graph_context.py`, `console_context.py`,
  `crewSheets.js`, `edgeRows`.

### 8. Signal order and labels (audit, added 2026-12-08 at the user's request)
Every place that lists hops, sockets or connections must read **in the direction the signal travels**, with the
right word on each end. Look for inconsistencies and fix them (each fix gets a test):
- **Order: source → destination, everywhere.**
  - **Audio input chains:** mic/DI → stagebox → … → console strip.
  - **Bus output chains:** console → branch devices → amp/speaker/recorder. Parallel branches are listed under
    their parent, not mixed in by position.
  - **Video:**
    - input chains run source → switcher input;
    - output chains run switcher/router → processors → display/projector.
  - **Where to check:**
    - the chain editors (`ChainDialog`, video editor step lists);
    - the signal flow tree (`channelFlowTree`);
    - the inspector connection list (inputs before outputs, or grouped by direction, never interleaved);
    - the patch drawer `edgeRows`;
    - the crew sheets / share view;
    - PDF patch sheet, stage patch, console sheet `_signal_path`, and the cable list.
- **Labels: each end says which way it faces.**
  - A hop is written "`<from device> <out socket>` → `<to device> <in socket>`", for example
    "AR2412 Out 5 → AB168 In 9". An *In* label is never on the sending side, and an *Out* label never on the
    receiving one.
  - Check the `patch_label` defaults ("In N" for an arrival, "Out N" for a departure), `portLabelOf`, the
    picker's `socketText`, and the 409 / validate messages.
- **Mixed-direction places:** in the inspector, "From this device" and "Into this device" use the device as
  source and destination respectively, so the other device is shown on the correct side of the arrow.
- **Report first, then fix:** list each inconsistency found in the handover notes before fixing it, so the user
  can see what changed and why.

## Docs
- **New `docs/patching.md`:** the model (points → edges + `dsp_source`), socket fields, the occupancy rules, the
  patch API and the 409/move contract, which surfaces call it, and how conflicts are reported.
- Link from `docs/digital-stagebox-softpatch-plan.md`.
- No Link protocol bump: the Link sync payload doesn't change.

## Tests (rule 6a)
- **Backend pytest (`api/tests/test_patching.py`):**
  - Make the same patch (mic → AR2412 In 3 → GLD) via the soft patch PUT, auto patch, channel chain PUT with
    sockets, `POST /graph/patch` with an owner, and the legacy patch-point POST.
  - For each, read back:
    - the hop edge `dst_socket` and the mic edge;
    - `dsp_source`;
    - `GET soft-patch` occupancy;
    - `GET /graph/sockets`;
    - `patch_sheets` and `stage_patch_rows` report contexts;
    - the crew-sheets endpoint.
  - The "same patch from every surface" cases share one fixture.
- **Rules:**
  - output socket double-use → 409;
  - input socket with a different upstream → 409;
  - same upstream (split source) → OK;
  - `move=true` frees the old one;
  - plain cable without an owner;
  - unpatch.
- **Migration:** the copy is idempotent, and `validate` reports a seeded conflict.
- **Regression:** existing soft patch, dSnake, video split and #163/#164 tests stay green.
- **Frontend unit** (`e2e/unit/patching.spec.ts`): `socketRows`, `occupantLabel`, `patchConflict`; update the
  workspace unit tests that covered the removed lock helpers.
- **Playwright:**
  - inspector patches a source *into* a stagebox input socket and an output *from* it, and the soft patch grid +
    signal flow show the same socket;
  - the chain editor In-socket pick shows in the grid;
  - patching an occupied socket shows the move dialog in the inspector and the grid, and moving works;
  - phone viewport for the inspector picker;
  - update the existing specs that relied on locked steps (`console.spec.ts:632,677`, `workspace.spec.ts:2171`).

## Verification
- `cd api && ./.venv/bin/ruff check app tests && ./.venv/bin/ruff format --check app tests && ./.venv/bin/pytest`
- Alembic: `upgrade head` on a copy of dev data, then `downgrade -1` / `upgrade head` again.
- `cd web && ./node_modules/.bin/eslint .`, plus a Quasar build with Node ≥ 22.22.
- Rebuild the Docker stack. Run the Playwright console, workspace, share-view and new patching specs.
- Manually on a phone viewport: patch from the inspector both ways, and see the socket in the grid, flow, patch
  sheet PDF and crew view.

## Progress
Update this after every section: tick the box, add a line to the handover notes, then commit and push.

- [x] 0. Plan in the repo, branch pushed, draft PR open
- [x] 1. Socket fields on chain points (backend)
- [x] 2. `dsp_source` as a projection
- [x] 3. One patch operation (`graph/patching.py`, routes, all write paths through it)
- [x] 4. Existing data (migration + `socket_conflict` in validate)
- [x] 5. Shared socket picker (`patching.js`, `SocketPicker.vue`, `usePatch.js`)
- [x] 6. Surfaces (inspector, chain editor, soft patch grid)
- [x] 7. Views read back the same sockets
- [x] 8. Signal order and labels audit (source → destination everywhere, In/Out on the right end)
- [x] Docs (`docs/patching.md`)
- [x] Tests (backend, unit, Playwright) green; lint/format/build clean
- [x] PR marked ready for review

## Handover notes
- **Done: section 1 (socket fields on chain points).**
  - **Point fields:** chain points take `in_port`, `in_socket`, `out_port` and `out_socket`
    (`audio_native.SOCKET_KEYS` / `socket_fields`). They are left out of the point, not stored as null, when
    unset.
  - **Writing them:** `ChainStep` (`StepSockets`) and the legacy point schemas (`PointSockets`) accept them. On
    a point PATCH, an explicit null clears a socket, and a field that isn't sent is kept.
  - **The sync uses them** (`audio_native._arrival` / `_departure`): first the step's chosen port and socket
    (if the device has that port), otherwise the connector guess. Edges get `dst_socket` / `src_socket`.
  - **Video:** steps take `source_socket` / `input_socket`. Tests: `api/tests/test_patch_sockets.py`.
- **Done: section 2 (`dsp_source` as a projection).**
  - **Writing:** `console_service.sync_to_chain` writes `in_port` / `in_socket` on the soft-patched hop. On a
    clear or move, the old hop drops that socket.
  - **Reading:** `console.derive_from_chain` reads the hop's `in_port` / `in_socket` first. The "In N" label
    is a fallback for older hops.
  - **Stamping:** `console.stamp_soft_hop` (called in `audio_native.reconcile_soft_patch` on every sync)
    writes the derived soft patch back onto the hop. So old jobs heal on their next sync, before the
    section 4 migration.
  - **`_soft_port` removed:** edges into the soft-patched socket now come only from the hop's fields.
  - **Label edits move the socket:** `audio_native._label_moves_socket` handles a surface that edits only the
    label ("In 9"). A label that keeps the number ("In 9 (kick)") stays as typed.
  - **Buses:**
    - `sync_output_to_chain` puts `out_port` / `out_socket` (the endpoint's first socket) on the endpoint
      hop.
    - `derive_out_endpoints` reads a hop's `out_port` / `out_socket` before its label, so a bus out socket
      picked on a chain step becomes the bus endpoint.
  - **Rule to know:** on the strip-side hop (the last hop on a console-domain device), the socket belongs to
    the soft patch. A chain save that keeps that device but sends no socket keeps the soft patch (the old
    "kept" rule), so the socket is stamped back. A null on that hop's socket does not unpatch the strip;
    clearing the soft patch (or, after section 3, `unpatch`) does.
  - **Tests:** `api/tests/test_soft_patch_projection.py`. Full backend suite green (923 passed).
- **Deviation from the plan:** `direct_out` is **not** made a chain projection. Direct outs have no chain steps
  today (the chain is input-side only) and are already stored in one place, so there is no second store to
  remove. Section 3 must still count `direct_out` in socket occupancy.
- **Watch out (for section 6):** the frontend chain editor (`ChainDialog` → `graph.replaceChain`) does not send
  socket fields yet.
  - **The soft-patched hop is safe:** its socket survives through the soft patch, which is "kept" and stamped
    back.
  - **Other hops lose theirs:** a socket chosen on any other hop is dropped by a UI chain save.
  - **The fix:** section 6 must round-trip `in_port`, `in_socket`, `out_port` and `out_socket` in
    `chainForm` / `cleaned()`.
- **Done: section 3 (one patch operation).** `api/app/domains/graph/patching.py`.
  - **Occupancy is built from the sources of truth, not from edges:**
    - chain points with exact sockets (audio `in_*` / `out_*`, video `input_*` / `source_*`);
    - `dsp_source`, `direct_out` and bus `out_endpoints`;
    - hand-made audio/video cables (no `legacy_ref` / `chain`), on a side with a socket or a single-socket
      port.

    The sync commits by itself, so occupancy can't come from derived edges. Building it from the nodes lets a
    write be checked *before* commit (`snapshot` → write → `guard` → commit), and a refusal rolls back. A
    point without an exact socket occupies nothing (its port is only a connector guess).
  - **Two slots per socket:**
    - `cable` (partner = the other end; a clash is a different owner plus a different known partner, so a
      split source or an unknown upstream is fine);
    - `route` (`dsp_source` shares; `direct_out` / endpoints are exclusive).
  - **Only new clashes are refused:** clashes already there before a write are not blamed on it. Section 4
    reports them.
  - **409 shape:** `{code: "socket_in_use", message, sockets: [{socket, label, occupant}]}`. The key is
    `sockets`, not `conflicts`, because `web/src/utils/history.js` treats a 409 with `detail.conflicts` as a
    history conflict. The soft patch keeps its old wording in `message`, and `assign_many` keeps the detail
    structured.
  - **`move`** (body field on `/graph/patch`, query param elsewhere) frees the occupant instead (`free`):
    - deletes a cable;
    - drops a hop's socket fields (and its "In N" label);
    - clears the soft patch when it is the strip's own socket;
    - removes a direct out or bus endpoint.
  - **Routes:**
    - `POST /graph/patch`: with an `owner` (`channel` | `output`), the hop is written into that chain, and
      missing hops are inserted next to their partner. Patching from the channel's own mic lands on the first
      hop. A new last hop becomes the soft patch. Without an owner, a plain cable is made (still checked for
      direction, connector and loops; 422 as before).
    - `DELETE /graph/patch?device_id&port_id&socket` frees a socket.
    - `GET /graph/sockets?device_id=` lists sockets with their occupants and `shared`.
  - **Through the same check:**
    - soft patch PUT, direct out, bulk, auto and the bus endpoints (all accept `?move=`);
    - the 4 chain PUTs (`?move=`);
    - `POST /graph/edges` (a 409 for a socket held by a chain or soft patch).

    `create_edge` keeps its own 422 `invalid_connection` / `socket_in_use` for a duplicate hand-drawn cable,
    which `test_audio_native.py:271` pins.
  - **Realtime:** `patching.publish` sends `graph.device.upsert`, `graph.edge.delete` and the legacy
    `channel.upsert` / `list.upsert` for everything a move changed. The video chain PUTs now publish their
    node and edges (they published nothing before; rule 11).
  - **Deviations:**
    - video owners are not accepted on `/graph/patch` (422): video chains are patched in the video editor's
      PUT, which uses the same rule;
    - auto patch's `taken` planning set is unchanged (it plans around the route slot; the write is then
      checked like any other);
    - venue chains are not checked (there are no channels there).
  - **Tests:** `api/tests/test_patching.py`:
    - the same patch from the soft patch, the chain PUT, `/graph/patch` and auto reads back identically;
    - split source vs. a second mic; output exclusivity and move; a plain cable, move and unpatch; chain
      insert and unpatch; a chain save refused, then moved; bad sockets; video chains and publishing.

    Full suite: 935 passed.
- **Done: section 4 (existing data).**
  - **Migration** `api/migrations/versions/zz_p2a3t4c5h6s7_patch_sockets.py` (data only, revises
    `f1g2h3i4j5k6`). It calls `patching.sockets_from_soft_patch`:
    - a channel's `dsp_source` goes onto its strip-side hop as `in_port` / `in_socket`;
    - a bus endpoint's first socket goes onto its endpoint hop as `out_port` / `out_socket`.

    It only fills missing fields, so it is idempotent. Direct outs have no hop, so there is nothing to copy.
    It logs how many chains it changed, plus a warning per job that has socket conflicts.
  - **Tried on a copy of the dev DB:** 531 chains copied, `downgrade -1` / `upgrade head` copied 0 the
    second time, and no conflicts were logged. The copy was dropped afterwards.
  - **`GET /graph/validate`** adds `socket_conflict` issues (`patching.conflict_issues`). Each is attached
    to every edge landing on that side of the socket, because the patch drawer lists issues per edge. A clash
    with no edge (a direct out against a bus endpoint) gets `edge_id: null` and the device.
  - **Tests:** the copy (filled / kept / idempotent, channel and bus), and validate on seeded old data.
    Full suite: 937 passed.
- **Done: section 5 (shared socket picker).**
  - **`web/src/utils/patching.js` (pure, unit-tested):**
    - `socketDevices`, `socketRows` (ports with ordered sockets and a `used` count), `occupantLabel`,
      `occupantsText`, `socketText`, `refOf`, `sameSocket`;
    - `ownedBy`: the thing being patched isn't shown its own socket as taken;
    - `filterSockets`, `patchConflict` (only `socket_in_use` 409s), and `retryWithMove(run, confirm)`, which
      resolves to `{ cancelled: true }` when the user says no (`isCancelled`).
  - **`web/src/composables/usePatch.js`:** `patch(jobId, body)`, `unpatch`, `loadSockets(jobId, deviceId?)`,
    `withMove(run)` for any write that takes `move`, and `confirmMove`. That is the one Quasar dialog, with
    test ids `patch-move-ok` / `patch-move-cancel`.
  - **`web/src/components/SocketPicker.vue`:**
    - device select → ports → socket grid, styled like the ConsolePanel grid;
    - port chips with a `used/n` badge, or a select on a phone or for more than 8 ports;
    - a search box and pager above 16 / 64 sockets;
    - a split badge, and taken sockets show their holder;
    - props: `modelValue`, `sockets` (the parent loads them once), `direction`, `fixedDevice`, `deviceIds`,
      `ownerId`, `label`. A taken socket can still be picked; the write then asks to move it.
    - Test ids: `socket-picker`, `-device`, `-port[-<id>]`, `-socket-<n>` (with `data-taken`), `-holder`,
      `-shared`, `-search`, `-pager`, `-grid`.
  - **i18n:** a `patching.*` block in en and sv.
  - **Backend:** the `/graph/sockets` rows also carry `device_name`.
  - **Tests:** `web/e2e/unit/patching.spec.ts` (7). The picker isn't mounted anywhere yet, so it was compiled
    with `@vue/compiler-sfc` to check the template. Its Playwright coverage comes with section 6.
  - **Unit specs:** run them with Node 24 (`PATH=~/.nvm/versions/node/v24.18.1/bin:$PATH`), e.g.
    `./node_modules/.bin/playwright test --project=chromium e2e/unit/patching.spec.ts`. The default Node
    fails on the ESM `require`.
- **Done: section 6 (surfaces).**
  - **Inspector (`DeviceInspector.vue`):** a Patch section (`inspector-patch-section`).
    - A direction toggle (`patch-direction`: from / into this device), this device's socket
      (`patch-this-side`) and the other side (`patch-other-side`), both `SocketPicker`s.
    - A "For" select (`patch-owner`): a plain cable, or a channel / bus whose chain passes through either
      device. It is pre-filled when obvious (`patching.obviousOwner`; the mic's own channel first).
    - Submit goes through `usePatch.patch`, so a taken socket asks to move it.
    - The old connect form stays as "Other cable (power, data, DMX…)", collapsed when the patch section
      applies.
    - Connection rows show in before out, with the socket on both ends and a direction icon
      (`inspector-connection`, `data-direction`). Remove unpatches a derived edge that has a socket and
      deletes any other edge. `PortUsage` takes the socket occupancy.
  - **Chain editor (`ChainDialog.vue`):**
    - The lock UI is gone. The strip-side hop is a normal step with a `chain-soft-patch-badge` and a
      `chain-change-soft-patch` action.
    - Each step has a `chain-sockets` expansion with In / Out `SocketPicker`s (`chain-in-socket`,
      `chain-out-socket`). Props: `socketMode` (`audio` | `video`), `sockets`, `ownerId`.
    - The socket summary reads in signal order: audio "In → Out", video "Out → In" (the step lists the
      upstream output first). This is a section 8 fix done early.
    - `chainForm` / `videoChainForm` read the socket fields from the points, and `cleaned()` sends them back,
      so a UI save no longer drops a socket (the section 2 "watch out" is closed).
    - Saves go through `withMove` (`graph.replaceChain(..., { move })`) in `ChannelListEditor`,
      `ConsolePanel` (bus chain) and `VideoEditor`.
  - **Video editor:** socket pickers in the job. The venue base rig keeps its free-text port fields (no
    `/graph/sockets` for a venue).
  - **Soft patch grid (`ConsolePanel.vue`):** `assignSocket`, "patch selected from here" and auto (non dry
    run) use `withMove` with `?move=true`. The grid UI is unchanged. Its own click rules (select the owner,
    split source) still apply first, so the move dialog only shows for a hold the grid doesn't show (a chain
    hop or a cable).
  - **Lock helpers left for section 7:** `busChainEditorSteps` now marks the step `softPatched` instead of
    `locked`. `chainStepsWithLock` / `withLockedLast` / `lockedStepIndex` are still used by
    `channelFlowTree`; section 7 removes them.
  - **Tests:**
    - `web/e2e/patching.spec.ts`: the inspector patch, the move dialog (cancel, then ok), the phone, and the
      chain editor (exact sockets on two hops, read back from the points and `dsp_source`);
    - `console.spec.ts`: the soft-patch badge replaces the lock badge. The bus parent test waits for menus
      to close between option clicks (it raced before);
    - `e2e/unit/workspace.spec.ts`: `softPatched` instead of `locked`.

    Patching + console e2e: 43 passed. Video / workspace / share view: 93 passed. Three video specs
    (multiview, video setup, video sync) failed once and passed on a rerun; they look flaky, not related.
- **Done: section 7 (views read back the same sockets).**
  - **Signal flow (`workspace.js`):**
    - `chainStepsWithLock`, `withLockedLast` and `lockedStepIndex` are gone. `channelFlowTree` uses two
      private helpers: `softStepIndex` (which hop carries the soft patch badge) and `withSoftHop`.
    - `withSoftHop` still adds the soft-patched hop *for display* when the chain has none on that
      device. The server stamps the socket onto an existing hop but does not create a missing one, and
      the regression test for that production case stays.
    - Every hop prints its socket on both ends: the edge's `dst_socket` / `src_socket` (the source's out
      too), else the step's own `in_*` / `out_*`. `flowTree` (buses, video) reads `in_socket` /
      `out_socket` and the video `input_socket` / `source_socket`. An older free-text port is shown as
      typed (`stepPortLabel`).
  - **Already right, unchanged:** the patch drawer (`edgeRows` prints both sockets), crew sheets (read the
    projected `dsp_source` / `direct_out` and the soft patch socket list) and `patchSummary` (device names
    only).
  - **Reports (backend):**
    - `graph_context._chain_points` reads the node's own `points` (the source of truth) when it has
      them; derived edge attributes don't carry `in_socket` / `out_socket`. Old nodes without points
      still read the edges.
    - `patching.hop_label(point)` prints a hop in signal order, `"In 7 → Out 2"`. The point's label stays
      first when set; the exact sockets fill in what it doesn't say. Used by the PDF patch sheet
      (`patch_label` column) and the console sheet's `_signal_path`. The stage patch already read
      `dsp_source`.
  - **Tests:**
    - unit: the lock helper test is replaced by a socket read-back test (`channelFlowTree` with and
      without edges, `flowTree` for audio, video and old text);
    - pytest: `test_reports_print_the_same_hop_sockets_as_the_chain`, `test_hop_label_...`;
    - Playwright: the chain editor test now reopens the flow and finds `XLR3 in 7`, `out 2` and `in 4`.

    Backend 937 + 2 passed. Unit 266 passed. E2E: patching, console, workspace, share view, reports (133)
    and shure receivers passed.
- **Section 8 rule (from the user, 2026-12-09):** inside a device the signal goes from an **In to an
  Out**; a cable between devices goes from an **Out to an In**. Audio inputs start at the microphone and
  end at the mixer; audio outputs start at the mixer and end at the speaker. Video goes camera / computer
  → switcher, then switcher → screen / projector / recorder.
- **Section 8 findings (audit, 2026-12-09), before fixing:**
  1. **Chain dialog, video rows:** the folded line reads "Out 2 → In 7", but the Out is on the
     previous device. It looks like Out → In inside one device. Fix: name the device the cable leaves
     ("ATEM Out 2 → In 7").
  2. **Video flow (`flowTree`):** a video step's `source_port` / `source_socket` belong to the parent
     device, yet they were drawn as the step's own out (and section 7 even resolved them against the
     step's ports). Fix: the parent node shows the outputs its children leave by.
  3. **Video output flow reversed:** the graph draws switcher → … → output node (the destination), but
     the flow put the output name first, so it read "Program → ATEM → LED wall". Fix: the output is the
     end of each branch.
  4. **Flow diagram labels (`DmxFlowDiagram`):** a node printed "in XLR3 in 7 · out XLR3 out 2" (the
     word twice), and the cable label repeated only the destination's In. Fix: print the port label
     once (In before Out) and keep the cable label to its connector / patch label; the Out and In sit at
     the cable's two ends.
  5. **Auto patch preview (`planRowText`):** inputs read "Ch 5 → 12", the wrong way round and without
     In / Out. Fix: "In 12 → Ch 5" for inputs, "Ch 5 → Out 12" / "Mix 2 → Out 3–4" for direct outs and
     buses.
  6. **Crew sheet input list:** the socket reads "Rio · 5" and the direct out "→ Rio · 3", with no In /
     Out. Fix: "Rio · In 5" and "→ Rio · Out 3". The socket list's comment ("Rio · Out 5 → Kick")
     described an arrow it doesn't draw; fixed to match.
  7. **PDF patch sheet "Stagebox / console" column:** always stagebox first, also on Out rows where the
     signal goes console → stagebox. First left as is; the user asked for it to be fixed too
     (2026-12-09), header included, with the soft patch kept as a separate step.

  Checked and already right: the inspector patch section (Out above, arrow, In below) and its
  connection list; the patch drawer and share view (`from fromPort → to toPort`); the channel flow
  (mic → hops → strip); the bus flow (bus → outputs → speakers); the console sheet signal path and
  `hop_label`; the stage patch; the video input chain (input → … → switcher); power and network lists.
- **Done: section 8 (fixes for findings 1–6).**
  - **1:** `ChainDialog.socketSummary` names the device a video cable leaves ("ATEM Out 2 → In 7").
  - **2 + 3:** `flowTree` puts a video step's `source_*` on the parent's box. A video output's flow
    (`VideoEditor.openFlow`, `sinkLabel`) starts at the switcher and ends every branch at the output
    row (kind `destination`, i18n `workspace.flowDestination`).
  - **4:** `DmxFlowDiagram` prints a port label once (`withWord`), In before Out. The cable label is
    its connector and patch label only.
  - **5:** `planRowText(row, prefix, { input, inWord, outWord })`: "In 12 → Ch 5", "Ch 5 → Out 12",
    "Mix 2 → Out 3–4". ConsolePanel passes `planWords(...)`.
  - **6:** `crewInputRows(entry, { inWord, outWord })`: "Rio · In 5", "→ Rio · Out 3".
  - **7:** the PDF patch sheet column is now "From → to" ("Från → till"). Each row is the **cable into
    that hop**, Out → In: an input starts at its microphone ("SM58 → AR2412 In 4"), a later hop at the
    previous hop's Out ("AR2412 Out 2 → AB168 In 9"); an output starts at the bus ("Mix 1 → AR2412
    Out 3"), then "AR2412 Out 3 → Amp In A".
    - **The soft patch is a separate step (user, 2026-12-09).** The soft-patched socket is where an
      input's path ends and counts as the console, even when the stagebox then reaches the desk over
      dSnake, Dante or another protocol; hops after it in an older chain are not printed. Outputs
      start at their soft-patched output socket the same way.
    - Code: `graph_context.patch_sheets` (`input_path`, `output_path`, `up_to_soft_patch`) and
      `patching.hop_in` / `hop_out`. Headers come from `registry._PATCH_SHEET_COLUMNS[_SV]`, so saved
      templates pick them up. PDF text checks compare without whitespace (the column wraps mid-word).
      Tests: `test_graph_reports.py`, `test_patching.py`, `test_reports.py`.
  - **Tests:** unit specs for the video flow (parent out, branches end at the destination), the plan
    row and the crew row (268 passed). `console.spec.ts` now expects "In 17 → Ch 1". E2E: patching,
    console, console dialogs, workspace, share view, shure receivers, all video specs (154) and mic
    plan (51) passed.
- **Done: docs and final run (2026-12-09).**
  - `docs/patching.md`: the model, socket rules, API and 409 / move contract, surfaces, read-back,
    conflict reporting, and the signal direction rule. Linked from
    `docs/digital-stagebox-softpatch-plan.md`.
  - The user confirmed the signal flow diagram keeps the console strip after the stagebox.
  - Final run: backend 939 passed; ruff and ESLint clean; Quasar build OK; Playwright 617 passed
    locally.
  - Local-only failures:
    - `gear-kinds`, `wwb` and `outlet-preset` passed on a rerun (flaky).
    - `reports.spec.ts:69` (a fully mocked patchpoint picker) times out locally only. It passed in
      CI on this branch, and nothing here touches the reports page.
  - PR #265 marked ready for review.
- **Decisions (from the user, 2026-12-08):**
  - chain points stay the source of truth;
  - split source stays allowed;
  - an occupied socket gets a structured 409 plus a "move it here?" offer;
  - one PR.
- **Resume on another computer:**
  - `git fetch && git switch feat/263-unified-patching`.
  - Backend: `cd api && ./.venv/bin/pytest`.
  - Frontend: `cd web && ./node_modules/.bin/eslint .`.
  - E2E: `docker compose up -d --build api web`, then
    `E2E_BASE_URL=http://localhost:9010 ./node_modules/.bin/playwright test --project=chromium`.
  - The Quasar build needs Node ≥ 22.22.
