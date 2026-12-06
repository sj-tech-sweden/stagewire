# FreeShow bridge (issue #195)

Vertical slice connecting Stagewire's video device graph to the local `link`
utility's FreeShow plugin. Stagewire stays a planning tool; `link` stays the only
process that talks to FreeShow on the venue LAN. No slide authoring and no offline
project/media sync (non-goals).

## Data flow

```
Stagewire graph (planned FreeShow bindings)
        │  freeshow.assignment  (sync socket, utility_only, on connect / hello /
        │                        sync.refresh / video-assignment push)
        ▼
link FreeShow plugin ──── REST localhost:5505 ────▶ FreeShow
   │  health probe (get_variables), shows (get_shows),
   │  planned output probe (get_output {id}), Ontime cue -> change_variable / actions
   │  freeshow.status (reachable, shows, warnings)
        ▼
Stagewire sync/ws.py
   ├──▶ job room:  freeshow.readiness  (Video tab readiness card)
   └──▶ utility observer: freeshow.status (utilities page badge)
```

Realtime only: the readiness payload is a live status, not persisted state. A page
opened before the first report shows "waiting for Link"; `link` reports on connect
and every poll interval, so it fills in within one interval. No DB migration.

## Part 1 — video I/O modelling (Stagewire)

Decisions (confirmed): extend the graph `Port` schema only; store FreeShow bindings
in `GraphDevice.attributes` (free-form JSON, no migration); templates are frontend
constants. The compound `VideoPort` / `integration.save_config` path is left alone
(it overwrites `device.ports` wholesale and speaks a different shape) — do not route
template devices through it.

### `api/app/domains/graph/schemas.py::Port`

- `direction` becomes `Literal["in", "out", "both"]`. `topology.validate_edge`
  already accepts `both`; the schema was the odd one out.
- New optional fields, all omitted from stored JSON when unset (extend the existing
  `_omit_unset_optionals` serializer so old port shapes gain no `null` keys):
  - `protocol: str | None` — SDI / HDMI / NDI / USB-C / SRT / optical_fiber
  - `resolution: str | None`, `frame_rate: str | None` — hint, e.g. `1080p` / `50`
  - `video_role: Literal["pgm","aux","confidence","camera","playback"] | None`
  - `freeshow_output_id: str | None`, `stage_layout: str | None` — per-connector
    FreeShow target binding (criterion 2).
- `api/app/domains/graph/topology.py::CONNECTOR_COMPAT` gains `ndi`, `usb-c`, `srt`,
  `displayport`, `fiber`.

### `GraphDevice.attributes.freeshow`

Optional device-level binding, surfaced on `GraphDeviceRead` by `_device_payload`
(next to `video_list_id`):

```json
{ "output_id": "out-1", "stage_layout": "Stage", "show_name": "Sunday" }
```

`_device_payload` copies `attributes.freeshow` to the read payload as `freeshow`.
A device with this binding (or a port with `freeshow_output_id`) is a "planned
FreeShow endpoint".

### Templates (frontend, `web/src/utils/videoDeviceTemplates.js`)

Six quick-add templates with pre-populated typed ports. Each returns a
`GraphDeviceCreate`-shaped payload (`domain: "video"`, `ports: [...]`,
`attributes.freeshow` for the playback machine) posted via
`POST /jobs/{id}/graph/devices/batch` (already publishes `graph.device.upsert`):
FreeShow Playback Machine, Video Switcher, Stage Confidence Display, FOH Display,
Camera, Presenter Laptop.

The `portGroups`/`portsFromGroups` round-trip in `web/src/utils/workspace.js` must
preserve the new port fields so editing a template device in `DeviceDialog` does not
silently drop them.

### I/O summary (frontend-derived, bonus)

A per-device video I/O summary derived from `graph.devices` + `graph.edges`
(`signal === "video"`): protocol, role, direction, connection counts. Rendered as
cards on `$q.screen.lt.sm`. No new backend endpoint; the graph store is already live.

## Part 2 — FreeShow plugin (`link`)

Isolated in `tools/stagewire-link/src/stagewire_link/plugins/freeshow.py` +
`freeshow_client.py`, registered in `plugins/__init__.py`, driven by its own engine
loop (copy `plugins/video.py` + `_video_telemetry_loop`). `drives_console = False`.

### FreeShow public API facts (researched, `freeshow.app/api` + public source)

- REST: `POST http://localhost:5505/` (also `:5506`), `Content-Type: application/json`,
  body `{"action": ACTION_ID, ...data}` — action id and data are **flat**, no nested
  `data`. Optional `Authorization: Bearer <KEY>`.
- Getters start with `get_`; reply is the request echoed plus a `data` field — read
  `resp.json()["data"]`. Non-get actions return `204 No Content`. Unknown ids also 204.
- **5505 is Socket.IO/Engine.IO, not a raw WebSocket.** Use `httpx` REST only (no new
  dependency — `httpx` is already bundled).
- Health probe: `get_variables` (side-effect-free JSON reply) or bare `GET /` -> 204.
- `get_shows` -> `{ [showId]: { name, ... } }`. `get_variables` -> array of
  `{ id, name, ... }`. `get_output {"id"}` -> one output's `out` object or null; there
  is **no getter listing outputs or stage layouts**. No version/hello/ping endpoint,
  no stage-notes action.
- Writes used: `change_variable {"name","key":"value","value"}`,
  `name_select_show {"value"}`, `name_run_action {"value"}`,
  `id_select_stage_layout {"id"}`, `set_plain_text {"id","value"}`. `index` fields
  are 1-based on the wire.

Because outputs/layouts cannot be enumerated, readiness verifies each *planned*
`freeshow_output_id` with `get_output {"id": ...}` (present => `out` non-null) and
each planned `show_name` against `get_shows`. Stage layouts are reported as
"configured, unverifiable" — never as a false mismatch. This limitation is stated
in the UI and PR.

### Link config (`config.py`, `settings_ui.py`, operator-local)

All FreeShow settings are local to `link` (never pushed from Stagewire) and protected
by the `sync.settings` `local_keys` allowlist:

```
freeshow_base_url       = "http://localhost:5505"
freeshow_api_key        = ""
freeshow_enabled        = False
freeshow_poll_seconds   = 10
freeshow_mirror_variables = True   # convention: mirror every Ontime custom field
                                   # to a same-named FreeShow variable (zero-config)
freeshow_show_field     = ""       # Ontime custom field -> name_select_show
freeshow_layout_field   = ""       # Ontime custom field -> id_select_stage_layout
freeshow_action_field   = ""       # Ontime custom field -> name_run_action
freeshow_field_map      = {}       # {ontime_field: freeshow_variable_name} overrides
```

### Ontime -> FreeShow (criterion 4)

Hook the existing active-block-change trigger (`engine.py::_live_tick`, the same
`event_id != self.live_event_id` point used by live mic names). On a new cue, read
that rundown entry's `custom` dict and, for the configured/convention fields, send
the mapped `change_variable` / `name_select_show` / `id_select_stage_layout` /
`name_run_action` writes to FreeShow. Serialise writes, throttle to one pass per
cue, and never throw on a FreeShow error (record it in status). Mirror convention
means a field named `Solist` updates the FreeShow variable `Solist` with no config.

## Messages (Link protocol 12)

### Stagewire -> Link: `freeshow.assignment` (utility_only)

Sent for each job the utility serves (union of audio + video assignment job ids) on
connect (greeting replay), `sync.hello`, `sync.refresh` and a video-assignment push.
Duplicate deliveries are harmless: Link stores `job_id -> bindings` and only starts one
poll task.

```json
{ "type": "freeshow.assignment", "utility_only": true,
  "payload": { "job_id": "...", "bindings": [
    { "device_id": "...", "name": "Freeshow Machine",
      "output_id": "out-1", "stage_layout": "Stage", "show_name": "" } ] } }
```

### Link -> Stagewire: `freeshow.status`

```json
{ "type": "freeshow.status",
  "payload": { "job_id": "...", "reachable": true, "transport": "http",
    "shows": [{"id":"...","name":"..."}],
    "outputs": [{"id":"out-1","present":true}],
    "variables": 12,
    "warnings": [ {"code":"missing_output","message":"...","device_id":"..."} ],
    "error": "" } }
```

Warning codes: `plugin_offline`, `missing_output`, `missing_show`, `no_binding`.
`warnings` is computed in `link` (it has both the planned bindings and the live
FreeShow state) and echoed by Stagewire unchanged.

### Stagewire -> browsers

- `publish_job_event(job_id, "freeshow.readiness", payload)` — same payload plus
  `utility_id`, `updated_at`. Consumed by the Video tab readiness card. Guarded to
  jobs the reporting utility actually serves (union of its audio + video assignment
  job ids), so one venue's Link cannot mark another venue's job ready.
- `publish_utility_event(utility_id, {"type":"freeshow.status", ...})` — compact
  health (`reachable`, `warning_count`) for the utilities page badge. The full report
  (shows / planned devices) never reaches a browser observer.

`sync.hello` `capabilities` gains `"freeshow": true` when the plugin is enabled, so
only FreeShow-capable utilities are offered readiness UI.

### Protocol bump

`LINK_PROTOCOL` (`engine.py`) and `LATEST_LINK_PROTOCOL` (`sync/schemas.py`) -> **12**
with a comment: "FreeShow bridge: `freeshow.*` messages + plugin capability".
Update fake Links in `web/e2e/mic-plan.spec.ts` and `web/e2e/sync-utilities.spec.ts`
to protocol 12 (leave deliberately-old ones). Rebuild/restart Link afterwards.

## Acceptance criteria -> implementation

| # | Criterion | Where |
|---|---|---|
| 1 | Typed connector templates | `graph/schemas.py`, `videoDeviceTemplates.js`, Device tab picker |
| 2 | FreeShow target binding | `attributes.freeshow` + port fields + `DeviceDialog` editor |
| 3 | Isolated plugin reporting status | `plugins/freeshow.py`, `freeshow_client.py`, `freeshow.status` |
| 4 | Ontime -> FreeShow | `config.py` mapping + `_live_tick` cue hook |
| 5 | Readiness warnings in Stagewire | `sync/ws.py` ingest + Video tab card + utilities badge |

## Tests

- `api/tests/test_freeshow_bridge.py` — Port `both`/protocol/binding round-trip,
  `_device_payload.freeshow`, `sync.hello` -> `freeshow.assignment`,
  `freeshow.status` -> `freeshow.readiness` + utility `freeshow.status`, topology
  `ndi`/`usb-c` compat. `api/tests/test_link_protocol.py` guards the 11->12 bump.
- `tools/stagewire-link/tests/test_freeshow_plugin.py` — client (MockTransport),
  health/getters/writes, cue mapping, engine loop + cancel, readiness warnings.
- `web/e2e/` — template quick-add + binding editor + readiness card; fake protocol
  bumps. Unit test for the template catalogue.
