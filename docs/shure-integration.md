# Shure wireless integration — foundation (issue #198)

Status: **foundation slice implemented**. Live mic-check / path-activity correlation, canvas
highlighting and the pre-show verification UI are a **later milestone** (see "Deferred").

This is a planning-first integration: it wires Shure receivers into the existing graph model and
lets Stagewire Link talk to them over Shure's TCP port `2202` ASCII protocol. No showday telemetry
dashboard is built; only lightweight status/discovery events are emitted.

## Why it is shaped this way

- The graph already owns physical signal paths (`GraphDevice` + `ConnectionEdge`). Wireless data
  is stored as **attributes on graph nodes**, so no new SQL table / Alembic migration is needed
  (matches the graph-native direction in `PROGRESS.md`). A receiver is a real device with output
  ports; the wired leg starts at the receiver, not at the RF-linked transmitter.
- The transmitter chosen on a channel stays the existing `channel.attributes.source_device_id`;
  the receiver is a separate `wireless_receiver` device linked by `receiver_id` + `receiver_channel`.
- `audio_native.sync_edges()` derives the source edge from the **receiver's output port** for a
  wireless channel that has a receiver (the RF transmitter is not a cable source). That derived
  `channel_sources:<channel id>` edge IS the graph-resolved link
  `Receiver out N -> Stagebox in -> Mixer channel` (patch-chain hops included).

## Data model (graph-native, JSON attributes)

### Receiver device — `kind="wireless_receiver"`, `domain="audio"`
- `ports`: one `out{n}` per channel:
  `{"id":"out1","direction":"out","signal":"audio","connector":"xlr3","channels":1,"label":"Ch 1"}`
- `attributes.shure`: `{model, ip, port (default 2202), rf_band, channel_count, dante, encryption}`
- `attributes.stockwire_product_id` / `stockwire_product_name`: provenance when the receiver was
  prefilled from a Stockwire product (phase 2). Kept next to the other graph attributes, matching
  the channel/device convention rather than living inside the Shure protocol bag.
- `attributes.shure.observed`: a saved `shure.status` snapshot (phase 4), written only by
  `POST .../shure-observed`. The live status itself stays transient over the wire.

### Wireless channel — `kind="channel"`, `attributes.input_type="wireless"`
New attributes (added to `CHANNEL_ATTRS` / `CHANNEL_DEFAULTS` / `AudioChannelPatchBase`):
- `receiver_id: str` — UUID of the `wireless_receiver` device.
- `receiver_channel: int` — 1-based slot on the receiver.
- `shure_name_mode: "disabled" | "static_patch" | "dynamic_performer"` — default `"disabled"`.
- `shure_static_label: str` — the static connector/channel label, e.g. `HH 1` / `BP 2`.

The Mixing Station name sync keeps its existing **per-list** `MicPlan.config.live_names` toggle.
The Shure `CHAN_NAME` policy is a fully independent **per-channel** mode: turning one off/on never
requires or changes the other.

## Name modes (Link)

| mode | what Link writes to `< SET x CHAN_NAME {...} >` |
|---|---|
| `disabled` | nothing — receiver `CHAN_NAME` untouched |
| `static_patch` | the channel's `shure_static_label` (or its patch/source label) |
| `dynamic_performer` | the current Ontime performer/live name for that mixer strip (from the cached `ontime.live` table), fitting the same names Mixing Station gets |

Before sending, `fit_chan_name(name, model)` transliterates to safe ASCII and truncates to the
model-appropriate limit (`MODEL_NAME_LIMITS`, default 8). Receiver displays (not the handheld /
bodypack screens) are what `CHAN_NAME` updates — see the issue's "transmitter vs receiver label
drift" note; `dynamic_performer` is intended for ShowLink-capable setups.

## REST (tag `shure`, prefix `/api/v1`)

- `GET  /jobs/{job_id}/graph/lists/{list_id}/shure-routing` → `ShureRoutingRead`
  (`{job_id, list_id, receivers[], channels[]}`). Each channel carries `mixer_strip` (0-based
  `channel_number - 1`), `receiver_id`, `receiver_channel`, `name_mode`, `static_label`,
  `path_edge_ids` (the graph-resolved edges from the receiver output to the channel) and `resolved`.
- `POST /jobs/{job_id}/graph/lists/{list_id}/shure/receivers` → creates a `wireless_receiver`.
- `POST /jobs/{job_id}/graph/lists/{list_id}/shure/connect` → binds a channel to a receiver slot,
  runs `backfill_job` so the derived edge exists, re-pushes `shure.assignment` to assigned Links.
- `PATCH /jobs/{job_id}/graph/channels/{channel_id}/shure-name` → sets `shure_name_mode` /
  `shure_static_label`.
- `POST /sync/shure/discover` body `{utility_id}` → asks **one** DB-validated Link to run LAN
  discovery. The id is validated from the database, not the in-process socket registry, so the
  `publish_utility_event` Valkey envelope reaches a Link connected to any worker (§11) and an
  unknown/revoked id is rejected. Scoping to one utility also prevents an arbitrary user from
  triggering a UDP scan on every venue laptop.

- `GET    /shure/receiver-models` → operator-added MODEL presets (name + channel count +
  Dante/encryption defaults).
- `POST   /shure/receiver-models` → add a missing model, idempotent on the name case-insensitively.
  Optional `?job_id=` selects the room that gets the realtime event.
- `DELETE /shure/receiver-models/{id}` → remove one.
- `GET    /shure/rf-bands` → operator-added RF BAND presets (just the code).
- `POST   /shure/rf-bands` → add a missing band, idempotent on the code case-insensitively.
- `DELETE /shure/rf-bands/{id}` → remove one.

Every mutation publishes the existing `graph.*` realtime events and re-pushes `shure.assignment`
(AGENTS.md §11).

## Receiver presets and Stockwire provenance (phase 2, split into two catalogs in phase 7)

Adding a receiver offers two starting points; both only **prefill** the form, so every field stays
editable:

- **Two SEPARATE pickers.** A **model** picker and an **RF band** picker. Model presets carry
  `model` + `channel_count` / `dante` / `encryption` defaults; band presets carry only the code.
  Built-ins ship as static lists in `web/src/utils/shureReceiverPresets.js`. The model built-ins
  include the ULX-D / QLX-D / Axient Digital families and the full SLX-D / SLX-D+ 1/2/4-channel
  set: `SLXD4` (1), `SLXD4D` (2), `SLXD4+` (1), `SLXD4D+` (2), `SLXD4Q+` (4). There is no
  `SLXD4Q` (the 4-channel receiver exists only in SLX-D+). Common RF bands (G50, H50, J50, L50,
  G57, H57, K59, G59) are offered for every model.
  Missing values are added by hand into two independent global DB tables
  (`shure_receiver_models`, `shure_rf_bands`), so both catalogs are shared by every job and venue —
  the same "built-ins + user-added global DB rows" shape as connector kinds. The old combined
  `(model, rf_band)` catalog was introduced on this same unmerged branch, so no production rows
  needed migrating.
- **From Stockwire.** `StockwireProductPicker` supplies the product, then
  `GET /stockwire/products/{id}` supplies its free-form `specs`. The canonical wireless shape is
  `specs.shure_receiver = {model, rf_band, channel_count, dante, encryption}`; flat `specs.shure_*`
  keys are a tolerant fallback. The product id and name are saved on the receiver for provenance.

A preset create/delete publishes `shure.preset.upsert` / `shure.preset.delete` into the **job room**
that triggered it, with a `kind` discriminator (`model` / `band`) so two people editing the same
job stay live. There is no global room in this repo (§11), so other jobs pick up the change when
their Add-receiver dialog opens — the store re-fetches on open, like the report templates. These
are server↔browser catalog events, not Link wire messages, so `LINK_PROTOCOL` is unchanged.

## Receiver discovery (phase 3)

`POST /sync/shure/discover` body `{utility_id}` asks **one** DB-validated Link to run its UDP
broadcast probe (`< GET 0 MODEL >`, port 2202) — the same scoping as `video.discover`, so a
revoked/unknown id is rejected and one user cannot trigger a UDP scan on every venue laptop.
Link replies with `shure.discover.result` carrying
`{request_id, kind:"shure", devices:[{identifier, ip, model, rf_band, channel_count, firmware}]}`;
`sync/ws.py` forwards it to UI observers as `shure.discovery.result` (top-level device fields,
not a `.payload` wrapper).

Unlike video/ATEM there is **no stored results table or GET**: `ShureDiscoveryPanel` subscribes
to the observer socket and correlates by `request_id` (with a 12 s "no answer" timeout). That
keeps discovery a pure realtime path (§11) rather than a polling fallback. The shared
`shureDiscovery` store means a scan started in the settings is still visible in the Add-receiver
dialog later in the same browser session.

The panel is used in two places (hyperdeck-tools' "Scan Network → results list → Already added
→ Add to System" UX):

- **Audio > Shure in the Link utility settings** — the utility id is known. When the dialog is
  opened from a job workspace, `LinkPanel` also forwards `jobId`/`listId`, so a discovered unit
  can be added in one tap; existing receivers from `/shure-routing` drive the "Already added"
  marker.
- **The Add-receiver dialog in a channel list** — `jobId`/`listId` are present, so one-click add
  creates the receiver in that list. The panel resolves which Link utility to scan through from
  `/sync/utilities`.

No new Link wire message or capability was introduced (both `shure.discover` and
`shure.discover.result` already existed), so `LINK_PROTOCOL` stays at 13.

## WebSocket messages (envelope `{"type", "payload"}`, `utility_only` where noted)

Server → Link:
- `shure.assignment` (`utility_only: True`), one per served job:
  `{job_id, receivers:[{device_id,name,model,ip,port,rf_band,channel_count,dante}],
   channels:[{channel_number,mixer_strip,receiver_id,receiver_channel,name_mode,static_label,
              source_label,path_edge_ids}], live_names:bool}`
- `shure.discover` (`utility_only: True`): `{request_id, kind:"shure"}`

Link → Server:
- `shure.status`: `{job_id, receivers:[{device_id,ip,reachable,model,rf_band,firmware,
   channels:[{channel,frequency_mhz,group_channel,audio_lvl,rf_lvl,chan_name,encryption,dante}],
   error}], names:[{channel_number,receiver_id,receiver_channel,name,status}]}`
   → published to the **job room** as a lightweight, **transient** `shure.status` event (no DB
   write, no dashboard). A compact health copy goes to the sync-utilities observers.
- `shure.discover.result`: `{request_id, kind:"shure", devices:[{identifier,ip,model,rf_band,
   channel_count,firmware}]}` → a `shure.discovery.result` event on the utility socket.

Link→server status is deliberately **read-only** over the wire: persisting observed hardware
into the planned graph nodes, and the whole verification UI, are part of the deferred milestone.
This keeps the foundation's live telemetry lightweight and cleanly separated.

`sync.hello` gains `capabilities.shure = True` (and `shure_name_modes`). `LINK_PROTOCOL` /
`LATEST_LINK_PROTOCOL` are bumped **12 → 13** together (AGENTS.md §12); the two "current" e2e
fake Links and the Link test assertions are updated, the deliberately-old `protocol: 2` test stays.

## Link internals

- `shure_client.py`: the first persistent TCP client in Link. `ShureReceiverClient` opens
  `host:2202`, sends `< GET/SET … >` and parses `< REP … >`; `SAMPLE` metering subscription;
  `fit_chan_name`; UDP broadcast `discover_receivers()` (mirrors `atem_discovery.py`).
- `plugins/shure.py`: `ShurePlugin` (`drives_console=False`) — idempotent name sync, status
  collection, discovery. Registered in `plugins/__init__.py`.
- `engine.py`: `shure.assignment` / `shure.unassign` / `shure.discover` handlers, a cancellable
  `_shure_telemetry_loop` poll (names + status), `capabilities.shure` in hello, `shure` in the
  `domains`→plugins map and the `local_keys` allowlist. The poll passes the operator-local
  `shure_meter_rate_ms` into `collect_status` so the receiver's `METER_RATE` subscription is
  enabled before `SAMPLE` lines are read; `shure_discovery_timeout` widens the UDP scan.
- A generic `PATCH /graph/devices/{id}` that carries any Shure channel attribute also re-pushes
  `shure.assignment` (§11), so a Link never keeps a stale binding.

**Known limitation:** one `shure.assignment` is built **per job**, aggregating linked wireless
channels from every channel list in that job. A utility is normally pushed one list per job; if
two lists in the same job are served by utilities, both channel 1s resolve to `mixer_strip=0`.
`live_names` is likewise an informational aggregate over the job's MicPlan rows. Scoping the
assignment to the served `list_id` is part of the follow-up milestone.

## Receiver status workspace (phase 4)

`shure.status` is published **transiently** to the job room by `sync/ws.py` (no DB write). The
**Receivers** workspace tab (`?view=receivers`, `ShureReceiversPanel.vue`) is its first consumer:
a read-only store (`stores/shureStatus.js`) applies the event, and `utils/shureStatus.js` splits
Link's combined `GROUP_CHAN` ("G:12") into Group `G` / Channel `12` for display. It shows
model, RF band, firmware, IP, reachability and per-channel frequency, group/channel, RF/audio
levels, `CHAN_NAME`, Dante and encryption. On phones the dense table becomes stacked cards (§10).

An explicit **Save reading** button calls
`POST /jobs/{job_id}/graph/devices/{device_id}/shure-observed`, which merges a snapshot into
`attributes.shure.observed` (with `observed_at`) and publishes `graph.device.upsert`. The
merge is deliberately deep on the `shure` bag — the generic graph PATCH shallow-merges and
would clobber `model`/`ip`/`port`/`rf_band`/`channel_count`. The manually entered `wireless_*`
planning fields on channels are never touched, so WWB-imported frequency/group/channel data
survives. `ShureReceiverRead.observed` already exposes the snapshot through `/shure-routing`.

This is a **read-only verification view, not a showday dashboard**: no continuous battery /
diversity / transmitter-health history, and no RF coordination. It lives in the **Receivers tab
of the Sound console** (`ConsolePanel.vue`), next to Link and Mic plan — not as a standalone
workspace mode — so it only appears under Sound, never for video/lights/power or venue rigs.

## Sound-workspace integration (phase 7)

Six follow-ups, still all UI/graph-native (no new Link wire message, so `LINK_PROTOCOL` stays 13):

- **Receivers under Sound**: the standalone `receivers` workspace mode was removed; the panel
  is now a `ConsolePanel` tab. `modeReceivers` / `setMode('receivers')` are gone.
- **Slot buttons**: `shure-routing` gained `receiver_slots`, a **job-wide** occupancy list
  (receivers are shared across all channel lists). `ChannelEditDialog` renders one button per
  receiver channel; occupied slots show who is on them and are disabled, and a new binding
  defaults to the **first free slot**.
- **Per-list default CHAN_NAME mode**: `shure_default_name_mode` on the `channel_list` node
  (`LIST_ATTRS`), editable in the Receivers tab. A channel stores `shure_name_mode: "inherit"`
  by default and resolves to that list value; setting an explicit mode overrides it. Both
  `shure-routing` and `shure.assignment` see the resolved mode (`name_mode_inherited` on the
  mapping tells the UI to show "Use list default"). The key is in `_SHURE_PATCH_KEYS` so a
  change re-pushes `shure.assignment` (§11).
- **Receiver in the signal flow**: `sync_edges` emits a real derived `audio` edge
  `channel_receiver_in:{channel.id}` into `receiver.rf{slot}`. When the channel has no linked
  gear, backfill auto-creates one stable `wireless_transmitter` GraphDevice owned by that
  channel (pruned on unbind). `channel_sources` still leaves `receiver.out{slot}` → stagebox →
  mixer, so `_resolve_path`/`path_edge_ids` are unchanged. `channelFlowTree` wraps the receiver
  in as a device hop between the transmitter and the wired chain.
- **First-class device type**: `wireless_receiver` is in `DEVICE_TYPES`,
  `POWERED_AUDIO_TYPES` and the backend `KNOWN_DEVICE_TYPES`. `DeviceDialog` edits model / IP /
  RF band / channel count / TCP port / Dante / encryption; `deviceForm`/`devicePatch` round-trip
  `attributes.shure` and generate `out{n}` + `rf{n}` ports, and `DeviceEditor` writes the config
  with a follow-up PATCH on create so the row is a **valid** Shure receiver. `DeviceInspector`
  shows the configured unit, the live `shure.status` report and the saved `observed` snapshot.
- **Input-editor spacing**: the wireless planning fields now carry the same explicit margins as
  the Shure block instead of being bare `q-gutter-sm` children.

## Deferred (later milestone)

- Shure `AUDIO_LVL`/`SAMPLE` ↔ Mixing Station input signal/mute correlation and
  `shure.path_activity` events + `WorkspaceCanvas` highlight ("minimal canvas highlight").
- Full showday telemetry dashboarding (battery, RF diversity, transmitter health history).
- Automated IR / frequency coordination (Shure Wireless Workbench remains authoritative).

## Testing

- `api/tests/test_shure.py`: resolver, receiver/connect/name endpoints, presets, discovery,
  `shure-observed` snapshot, `receiver_slots`, list-default name modes, the derived
  transmitter→receiver edge + unbind cleanup, `sync/ws.py` dispatch, realtime publish, protocol.
- `tools/stagewire-link/tests/test_shure.py`: `fit_chan_name`, TCP fake-server round trips,
  plugin name modes / status / discovery.
- `web/e2e/shure-receivers.spec.ts`: receiver + name-mode editing, presets, Stockwire
  provenance, LAN discovery, Device Editor creation, slot buttons, list defaults and the live
  `shure.status` panel with a saved reading.
- `web/e2e/unit/shureReceiverPresets.spec.ts` / `shureStatus.spec.ts` / `shureFlow.spec.ts` /
  `shureDeviceType.spec.ts`: preset, status, flow and device-form helpers.
- CI linters: `ruff check` + `ruff format --check` (api), `eslint` (web).

Remember: rebuild and restart Link (`python build.py` in `tools/stagewire-link/`) after the bump —
an old binary keeps running until restarted.
