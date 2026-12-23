# Mixing Station Integration — Implementation Plan

**Status:** Phases 1–3 (backend sync domain, web UI, local utility client) and the MS Scene
exporter with per-list base imports implemented. CI runs the utility tests; a release builds and
uploads unsigned binaries for Windows, macOS and Linux.
**Date:** 2026-11-27. Since then Link also follows the console's PAFL, reads meters for screens
and the mic plan, runs line checks, compares the console with the list (drift report), shows
instant mutes and a clip warning (issue #336, Link protocol 22 onward); these are not yet checked on a real
CQ-18T.

Implementation note: Phase 1 is in `api/app/domains/sync/` (`models.py`, `schemas.py`, `token.py`,
`service.py`, `ws.py`, `router.py`), registered in `app/main.py`, with migration
`api/migrations/versions/s1y2n3c4u5t6_sync_utilities.py` and tests in `api/tests/test_sync.py`.
The socket also accepts a logged-in user's JWT as a read-only **observer**, so the UI can show
live presence and push status (`sync.presence` / `sync.status`). Phase 2 adds
`web/src/pages/SyncUtilitiesPage.vue`, `web/src/stores/syncUtilities.js`,
`web/src/composables/useSyncUtilitiesSocket.js`, the `/sync-utilities` route, drawer link,
en/sv strings, and `web/e2e/sync-utilities.spec.ts`.

Stagewire already owns the show's channel list, patch and colour coding. Mixing Station is the
preferred mixing surface on iPad/phone. This plan covers two additions that close the gap between
them:

1. **A Mixing Station Scene exporter** in the existing console-export plugin framework — a file
   you can hand to Mixing Station manually.
2. **A sync-utility system** — small binaries running on a laptop at the venue that connect *out*
   to Stagewire over WebSocket, appear as "connected" in Stagewire, receive a channel list pushed
   from a chosen job, and keep it live via job events. Stagewire writes nothing to the console
   itself; the utility writes names and colours into Mixing Station Desktop's REST API.

Non-goals for v1: faders, gains, mutes, EQ, scene recall automation, metering, controlling the
iPad/Android app directly (its API is desktop-only), code signing/notarisation.

---

## 1. Facts established before planning

### 1.1 Mixing Station APIs

- REST (HTTP + WebSocket) and OSC are **desktop-only**. The iOS/Android apps do not expose them.
  The utility therefore requires Mixing Station **Desktop** running on the venue laptop and
  connected to the console. Without a Pro licence the REST API stops after ~15 minutes.
- REST default: `http://127.0.0.1:8080`, enabled in Global Settings → API → HTTP REST.
- Endpoints used by `dmt` (all channel indices **0-based**):
  - `GET /app/state` — connectivity / console state.
  - `POST /console/data/set/ch.{N}.cfg.name/val` — channel name.
  - `POST /console/data/set/ch.{N}.cfg.color/val` — colour (console-specific integer).
- Colour IDs are console-specific. For **GLD**, from the sample scene: `1 = Red`, `3 = Yellow`,
  `4 = Blue`, `7 = White`; `2` is the factory default on untouched channels. `0`, `5`, `6` are
  not mapped yet.

### 1.2 `.msz` scene format (from the supplied sample)

An `.msz` is a ZIP containing:

- `preset_meta_info.json` — empty in the samples; keep it as-is.
- one `<type>-<name>.json` per preset. A scene has `meta.type: "scene"`.

The scene JSON (`scene-Test-scene.json`, 254 KB in the sample) is `consoleMeta:
{model: "GLD", id: 4}`, `modelVersion: 0`, and:

- `ch[]` has 92 entries. Input channels are those with `ref.type == 0`; `ref.offset` is the
  0-based console input index (offset 0 = channel 1). Other `ref.type` values are aux (1),
  FX returns (2), groups (3), mixes (4), matrices (5), main (6), DCA (8).
- Name and colour live at `ch[i].data.name.generic.name` and `.color`. `data.name.fixed` keeps
  the factory label ("Ch 1") and must not be overwritten.
- `scope` / `conScope` and every `ch[i].scope` / `ch[i].data.scope` are `-1` in the sample — i.e.
  **all scopes recalled**. Loading such a scene unchanged would reset faders, EQ and gains.
  Mitigation: patch a **user-prepared base scene** whose Scope has been edited to Name-only and
  preserve its scope fields verbatim.

### 1.2a Live data checked on desks (issue #338)

Checked read-only through the Desktop API: an offline CQ-18 (2026-12-15) and a real **GLD-80**
(2026-12-23, ST 1 with programme on it).

- **No selected-channel path.** Selection lives only in Mixing Station's UI. Unknown routes such
  as `/app/selection` answer 200 with the HTML fallback page, so a 200 proves nothing.
- `GET /console/data/paths` returns a **tree** (`name` / `child` / `val`, where `val` lists the leaf
  fields), not flat strings. The GLD-80 has 3,795 leaf paths, the CQ-18 3,663.
- Values: subscribe on the websocket with `POST /console/data/subscribe`
  `{"path": "ch.N.solo", "format": "val"}`, one call per path (wildcards get no reply). The
  current value and every change arrive on `/console/data/get/<path>/val` as `{"value": ...}`.
  `GET /console/data/get/<path>/val` reads once.
  - `ch.N.solo`: PAFL, boolean. Pressing and releasing PAFL on the GLD-80 pushed both changes at once.
  - `ch.N.mix.on`: **true = not muted**. A desk mute and unmute arrived as one push each.
  - `ch.N.mix.lvl`: fader in dB, `-90` = fully down, `0.0` = 0 dB. A fader move sends about
    25 updates a second, so throttle anything that shows it.
  - Name is `ch.N.cfg.name`. `ch.N.info.isStereo` / `isActive` also exist.
- Mixing Station closes a websocket after 30 s without a client message (close 1001 "Connection
  Idle Timeout"). Send `GET /app/state` every 10 s.
- **Meter tap (GLD-80): pre-fader and pre-mute.** `/console/metering2` type 0 kept showing the
  programme level with the fader at -25 dB and with the channel muted. Stagewire's meters
  therefore show whether signal arrives at the strip, not what it sends on. That suits line check.
  A stereo strip sends two values (L, R). The CQ-18T's tap is still to be checked on a real desk.
- `dbfsOffset` is 18 on both desks. `/console/information` has no `model` field. It has
  `totalChannels`, `channelTypes` and `dbfsOffset`.
- GLD-80 strip layout (0-based, 89 strips): inputs 1-44 are strips 0-43 (mono). Strips 44 and 45
  are the stereo inputs (type 1, `monoParent` Input): 45/46 and 47/48. Then FX returns 46-51,
  mixes 52-61, stereo mixes 62-63, stereo FX sends 64-69, stereo matrices 70-71, main 72 and
  DCAs 73-88. So input N is strip N-1 only up to 44 (`ConsoleCaps.input_strip` handles this).

### 1.3 Stagewire hooks

- Console exporters: `api/app/domains/audio/exports/` (`base.py`, `common.py`, registry in
  `__init__.py`). `allen_heath_qu.py` is the exact precedent for "patch a user-supplied base
  scene, else return a ZIP with a patch sheet + README".
- Export endpoints: legacy `GET /api/v1/jobs/{id}/channel-lists/{list_id}/export?plugin=` and graph
  equivalent in `api/app/domains/graph/router.py`; both use the same registry.
- Realtime: `api/app/domains/audio/ws.py` (`publish_job_event`, `ConnectionManager`) and
  `api/app/core/realtime_bus.py` (Valkey pub/sub bridge for cross-worker fan-out). Job rooms are
  `/ws/jobs/{job_id}`; share tokens are already accepted there.
- Config: `api/app/core/config.py` (pydantic-settings, env-only) + `api/.env.example`.
- Web: Export dialog in `web/src/pages/JobWorkspacePage.vue`, store methods in
  `web/src/stores/graph.js`, i18n in `web/src/i18n/locales/{en,sv}.js`.
- Conventions from `AGENTS.md`: typed SQLAlchemy models, Pydantic v2 schemas, env-only config,
  domain folders (models/schemas/service/router), mandatory tests for every behaviour change,
  ruff/eslint clean, mobile-first UI, realtime is the default for shared data.

---

**Clarification:** the sync utility does **not** use a base scene. Base scenes are only for the
file export path (`.msz` / `.DAT`). The utility writes names and colours into the running Mixing
Station Desktop via its REST API. Install/register/connect instructions are in
`tools/stagewire-link/README.md`. The binary includes a local browser settings page
(`stagewire-link settings`, `http://127.0.0.1:8787`) for the WebSocket URL, token, REST URL and
REST URL, optional API write password and three sync toggles: DCA assignments, soft-patch
routing and 48V phantom power are opt-in; bus/DCA/FX name+colour sync is on by default. Console layout comes from Mixing Station's `/console/information`, routing families/enums from `/console/data/definitions2`. Stagewire can push settings (REST URL, console model,
extra JSON) to a connected utility with an ack/revision protocol; the utility also runs as a system
tray app with *Open settings* and *Quit*. Authentication follows Mixing Station's OpenAPI spec:
`POST /auth/login` returns a token which is sent verbatim in the `Authorization` header. Env vars
override individual saved fields. The utility's displayed name comes from the
Stagewire registration, not from a local setting, and `shortcut` creates a desktop launcher.
CI tests live in `.github/workflows/ci.yml`
and the unsigned binary matrix in `.github/workflows/sync-utility.yml`.

## 2. Architecture

```
Stagewire (cloud)
├── FastAPI /api/v1
│   ├── sync domain ....... utility registry, tokens, assignments, status
│   ├── WS /ws/sync-utilities .. utility connects OUT here (WSS in prod)
│   │                              same socket also joins the assigned job's room
│   ├── WS /ws/jobs/{id} ...... existing room; share tokens accepted
│   └── Valkey bridge ......... cross-worker fan-out (reuse, do not bypass)
│   └── export plugin ......... mixing_station_scene → .msz
├── PostgreSQL ................ sync_utilities, sync_assignments
└── Web UI .................... "Sync utilities" page:
                                 see connected utilities, pick job → channel list → utility,
                                 push assignment, watch live status

Venue laptop (same LAN as the console)
├── Mixing Station Desktop — REST on 127.0.0.1:8080 → console
└── stagewire-link (unsigned binary, Win/macOS/Linux)
      1. connects OUT to Stagewire WSS with a utility token
      2. receives assignment snapshot + live job events
      3. diffs, then POSTs names/colours to Mixing Station REST
```

**Why outbound:** venue LANs usually block inbound ports. The utility only needs egress to
Stagewire; no port forwarding, no inbound listener, no public endpoint on the laptop.

---

## 3. Part A — MS Scene export plugin

Implemented: `mixing_station.py` + `mixing_station_scene.py`, registered in the exporter registry,
with `api/tests/test_base_files.py` using a sanitised `.msz` fixture. The Mixing Station plugin is
now in the registry, so `test_exports.py` expects seven plugins.

Base scenes are imported **per channel list** from the workspace Import dropdown (alongside
Wireless Workbench, which was moved there for jobs; the venue base-rig editor keeps its own WWB
button). Upload/store endpoints live on the graph router
(`/jobs/{id}/graph/lists/{list_id}/base-files/{kind}`), storage is `ConsoleBaseFile` in
`audio/models.py` via `audio/base_file_store.py`, and both export endpoints attach the stored
bytes to the export view just like the `.shw` round-trip. The Qu exporter prefers the imported
base over the legacy `QU_BASE_SCENE_PATH` env var.

### 3.1 Files

- `api/app/domains/audio/exports/mixing_station.py` (new)
- `api/app/domains/audio/exports/__init__.py` (register `MixingStationSceneExporter`)
- (Base scenes are imported from the UI per channel list; no env var is required.)
- `web/src/i18n/locales/{en,sv}.js` (plugin label/description + iPad import hint)
- `api/tests/test_exports.py` (plugin set 6→7, count, endpoint)
- `api/tests/fixtures/` (sanitised copy of the sample scene as a test base)

### 3.2 Behaviour

`key = "mixing_station_scene"`, label e.g. "Mixing Station Scene (.msz)".

1. Read the `.msz` base imported for this channel list (falling back to the patch-sheet ZIP).
2. Rebuild the same ZIP entries in the same order, but in the scene JSON patch only:
   `ch[i].data.name.generic.name` and `.color` for `ref.type == 0`, where `ref.offset ==
   channel_number - 1`. Use `source_label` for the name; map `colour_code` (`#rrggbb`) to the
   nearest known GLD colour ID. Leave `colour_code` unset / unmapped colours untouched.
3. Do **not** modify `scope`, `conScope`, `ch[i].scope`, `data.scope`, `data.name.fixed`, `meta`,
   `consoleMeta` or `fx`. Keep `meta.lastModified` from the base file (deterministic output —
   required by the graph/legacy parity test).
4. Guard on `consoleMeta.model` / `modelVersion`: if the base scene is not GLD or has an unknown
   version, fall back to the patch-sheet ZIP with a README explaining the mismatch.
5. Without an imported base scene: return a ZIP with `inputs.csv` (channel number, name, hex
   colour, suggested MS colour) plus a README describing how to create a Name-only-scoped base
   scene and set the env var.

### 3.3 Frontend

The Export dialog already lists whatever `/export-plugins` returns, so no component changes are
needed beyond i18n strings. Add a short, mobile-friendly hint: on iPad, open the `.msz` in Files →
"Open in Mixing Station", or copy it into `On My iPad/Mixing Station/MixingStation/presets/`.

### 3.4 Tests

- Patch function against the fixture: correct `ref.offset`, colour mapping, all other JSON paths
  byte-identical, deterministic bytes, unknown model/version fallback.
- Registry set/count (6→7), `/export?plugin=mixing_station_scene` endpoint.
- `test_graph_exports.py` already compares every registered plugin between legacy and graph
  endpoints, so it auto-covers the new one.

---

## 4. Part B — Sync utility system

### 4.1 Backend domain `api/app/domains/sync/`

Register `sync_router` and `sync_ws_router` in `api/app/main.py` under `/api/v1`.

**Models** (`models.py`, on `Base.metadata`; new Alembic revision):

- `SyncUtility`: `id` (UUID), `name`, `token_hash` (hashed like refresh tokens), `platform`,
  `version`, `console_model`, `capabilities` (JSON), `last_seen_at`, `connected` (derived/
  cached), `created_by_user_id`, `created_at`, `revoked_at`.
- `SyncAssignment`: `id`, `utility_id` FK (`ON DELETE CASCADE`), `job_id` FK, `list_id`, `enabled`,
  `last_pushed_at`, `applied_revision`, `last_error`, `created_at`. Unique on
  `(utility_id, job_id, list_id)`.

**Auth:** a user mints a utility token in the UI (a long random value, stored hashed; the raw
value is shown once). The token identifies exactly one utility and grants **no Stagewire write
access** — it only permits that utility to receive assignments. Add revoke/regenerate endpoints.
Do not reuse the crew share token: the crew token is job-scoped, and utilities need a stable
identity plus a push target. Never log the raw token.

**REST endpoints** (all require `get_current_user`):

- `POST /sync/utilities` — register, return raw token once.
- `GET /sync/utilities` — list with live connection status, platform, console, last seen.
- `PATCH /sync/utilities/{id}` — rename / set console model.
- `DELETE /sync/utilities/{id}` — revoke token and disconnect.
- `POST /sync/utilities/{id}/token` — regenerate token.
- `POST /sync/assignments` — body `{utility_id, job_id, list_id}`; validates job + list ownership
  exactly like the export endpoint, then publishes the assignment over the bridge.
- `DELETE /sync/assignments/{id}` — unassign; sends `sync.unassign`.

**WebSocket** `WS /ws/sync-utilities?token=<utility token>`:

- Authenticate the token, reject closed connections with `1008`, one live socket per utility
  (a new connection replaces the previous one).
- `SyncUtilityManager` is an in-process registry keyed by utility id, mirroring the audio
  `ConnectionManager`. **Cross-worker delivery goes through `RealtimeBus`** on a new namespace
  `sync_utility` — do not add a second in-process mechanism. When a UI request pushes an
  assignment from worker A and the utility is connected to worker B, the bridge forwards it.
- Heartbeat `sync.ping`/`sync.pong`; update `last_seen_at` in Postgres periodically (canonical
  status for the UI across workers).
- Live job events are **not** re-encoded: on `sync.assignment`, the worker holding the utility
  socket joins that socket to the existing job room (`manager` in `audio/ws.py`). The utility then
  receives the regular `channel.upsert` / `channel.delete` / `list.upsert` / `list.delete` /
  `job.update` envelopes on the same socket. Cross-worker delivery is already handled by the
  Valkey bridge's `job` scope, so no second event vocabulary or transport is introduced.

**Snapshot payload** on assignment: `{job_id, list_id, channels: [{channel_number, name,
color}], console_model, revision}`. Build it with the existing graph readers
(`graph_readers.load_channel_list`) so the utility sees exactly what the editor sees. The utility
does not need a share token or any REST read access to job data.

**Protocol messages** (all JSON `{"type": ..., "payload": ...}`):

| Direction | Type | Payload |
|---|---|---|
| utility → server | `sync.hello` | `name, version, platform, console_model, capabilities` |
| server → utility | `sync.ready` | `utility_id, heartbeat_seconds` |
| server → utility | `sync.assignment` | assignment snapshot (above) |
| server → utility | `sync.unassign` | `{assignment_id, job_id}` |
| server → utility | `sync.revoked` | `{utility_id}` (token revoked; stop immediately) |
| server → utility | existing job events | `channel.upsert`, `channel.delete`, `list.upsert`, `list.delete`, `job.update` (delivered via the joined job room) |
| utility → server | `sync.status` | `assignment_id, applied_revision, last_error` |
| both | `sync.ping` / `sync.pong` | — |

### 4.2 Frontend

- New page `web/src/pages/SyncUtilitiesPage.vue`, reachable from the main nav/Settings.
- New store `web/src/stores/syncUtilities.js` and composable
  `web/src/composables/useSyncUtilitiesSocket.js` (app-level WS, 3 s auto-reconnect, mirroring
  `useJobSocket.js`).
- UI: list of utilities as cards/status rows (name, platform, console, "connected / last seen",
  status message), a "Register utility" dialog that shows the one-time token, and a push form:
  **job → channel list → utility → Send**. Show last push result and current applied revision.
- Mobile-first per `AGENTS.md` §10: tables become `q-list`/`q-card` below `$q.screen.lt.sm`; all
  actions reachable by tap. Add en/sv i18n strings.

### 4.3 Utility client `tools/stagewire-link/`

The client is a plugin host: `stagewire_link/plugins/base.py` defines the contract and
`mixing_station.py` is the first plugin. Additional local integrations can be added as plugins.

Standalone Python package (own `pyproject.toml`; `httpx`, `websockets`, `pydantic`; **no
dependency on `api/.venv`**).

- Commands/flags:
  - `run` — connect to Stagewire WSS, send `sync.hello`, apply assignments and live events
    continuously (the main mode).
  - `check` — verify Stagewire WSS and Mixing Station REST connectivity, print console model and
    channel count.
  - `--dry-run` — diff received assignments but make **no** POSTs.
  - `--once` — exit after the first assignment is applied (useful for scripted checks).
- Config (`sync.toml` next to the binary, or env): `STAGEWIRE_WS_URL`, `STAGEWIRE_UTILITY_TOKEN`,
  `MS_BASE_URL` (default `http://127.0.0.1:8080`), `MS_CONSOLE` (GLD colour map),
  `UTILITY_NAME`. Token written with `0600` permissions and never logged.
- Writer: on assignment/event, diff desired vs current console state, then POST only changed
  `cfg.name` / `cfg.color` values. **Never write faders, gains or mutes.** Snapshot current names
  and colours to a local JSON before the first write; log every POST; idempotent.
- Reconnect: exponential backoff with jitter; on reconnect re-send `sync.hello` and re-request the
  current assignment status. Debounce bursts of job events (e.g. 300 ms) before re-diffing.
- Watch is inherent in the WS connection — no polling loop, no second transport.

### 4.4 Packaging (unsigned)

- PyInstaller one-file builds via GitHub Actions matrix: `windows-latest`, `macos-15-intel` (x86_64),
  `macos-latest` (arm64), `ubuntu-latest` (x64). Artifacts attached to the GitHub release; version
  from release-please tags.
- **No code signing / notarisation** (no developer account). Document the expected OS friction:
  macOS Gatekeeper (`xattr -dr com.apple.quarantine <app>`, or Right-click → Open), Windows
  SmartScreen ("More info → Run anyway"). macOS ships as a zipped `.app`, Linux as a `.tar.gz`.
- Ship the sample `sync.toml` alongside the binary; first run validates config and prints a
  friendly error if Mixing Station Desktop is not connected or the REST API is disabled.

### 4.5 Tests

- Backend: token minting/verification/revocation, one-socket-per-utility, bridge forwarding
  across two managers, assignment validation (wrong job/list/user → 404/403), event translation,
  status persistence, unassign. Use `httpx.AsyncClient` + `ASGITransport` and the existing
  `auth_headers` fixture. Alembic revision reviewed for FK/`ondelete`.
- Frontend: component test for the push form and a Playwright spec for "register → see connected
  → push list" flow.
- Utility: mock Stagewire WS and Mixing Station REST (`httpx.MockTransport` / `respx`) — colour
  mapping, diff/idempotency, dry-run makes no POSTs, debounce, reconnect, token never logged.
- CI: lint (`ruff`, `eslint`) + tests + the packaging matrix build.

---

## 5. Implementation order

1. **Backend sync domain + tests** (unblocks everything else; no dependency on the scene format).
2. **Web "Sync utilities" page + i18n + tests.**
3. **Utility client + tests.**
4. **Packaging matrix + release docs.**
5. **MS Scene exporter + tests + i18n** (independent; can be done in parallel with 1–4).

Acceptance criteria per phase: relevant tests pass locally, linters clean, and a manual check on
one job shows a connected utility receiving a pushed channel list with live name edits reflected.

---

## 6. Risks and open questions

- **Recall scope:** the Name-only bitmask is not decoded. v1 relies on the user preparing a
  Name-only-scoped base scene and preserving its scope. A future sample with an edited scope would
  let Stagewire enforce it automatically.
- **GLD colour map is partial** (`1/3/4/7` known). Unmapped Stagewire colours are left untouched;
  fill in `0/2/5/6` with a labelled sample later.
- **Mixing Station licence:** the REST API is limited to ~15 minutes without Pro; document it.
- **Token security:** utility tokens are long-lived. They must be revocable and stored hashed;
  never include them in logs or URLs that get recorded.
- **Cross-worker correctness:** assignments and job events must travel via the existing Valkey
  bridge (`realtime_bus`), never a second in-process mechanism (`AGENTS.md` §11).
- **Scene format versioning:** guard `modelVersion` / `consoleMeta.model` and fall back to the
  patch-sheet path rather than emitting a file Mixing Station cannot load.
- **One socket per utility:** decide explicitly whether a reconnect replaces an older socket
  (recommended) or whether both are kept (risky, duplicate writes).
- **Unsigned binaries:** OS warnings are expected; the README must explain them clearly.

## 7. Deferred

Bus/output names, stereo links, phantom power / Headamp scope, non-GLD colour maps, other A&H
models, and automatic MS Scene scope enforcement.
