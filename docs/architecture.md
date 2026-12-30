# Architecture: how Stagewire stores and syncs a job

Read this with [`AGENTS.md`](../AGENTS.md) before changing a model, an editor or a realtime
event. It describes the code as it is. How it got here (the graph migration, phases 1-7 and
M3-M9) is in [`history/graph-migration.md`](history/graph-migration.md), kept for context only.

## 1. Graph data and reference data

**Everything a job plans is in one graph**: two tables, `graph_devices` (nodes) and
`graph_connection_edges` (edges), both in `api/app/domains/graph/models.py`. A row belongs to a
job (`job_id`) or to a venue's Standard Base Rig (`venue_id`, job_id NULL). Assigning a venue to
a job clones its rig into the job (`venues/base_rig.py`). The same API serves both scopes
(`/jobs/{id}/graph/...` and `/venues/{id}/graph/...`; `graph/scope.py`).

**Reference data is not in the graph.** It is shared by jobs and lives in its own tables:

| What | Where |
|---|---|
| Jobs (title, dates, stage and venue geometry, cable plan, audience area, acoustic settings) | `audio/models.py` `production_jobs` |
| Venues (geometry, surfaces, power groups and outlets) | `venues/models.py` |
| Connector kinds, fixture types and modes, the company's own fixtures, Shure receiver models | `connectors/`, `lighting/`, `shure/` |
| Report templates and letterheads, channel templates, app settings | `reports/`, `auth/` (`app_settings`) |
| Users, roles, sessions, API keys | `auth/` |
| Link utilities and what each is assigned to | `sync/`, `lighting/` (`lighting_sync_assignments`), `video/` |
| Mic plans, readiness acknowledgements, lamp checks, displays | `micplan/`, `readiness/`, `lighting/`, `display/` |
| Undo history | `history/` (one `history_entries` row per write request) |

Stockwire products are not copied: a node keeps `stockwire_product_id` and the specs are read
from Stockwire when needed (`graph/stockwire_specs.py`).

## 2. Nodes

A node has a `domain` (audio, lighting, video, power, rigging, other), a `kind`, a `name`,
`attributes` (JSON, the domain's fields), `ports` (JSON, its sockets), a place on the plot
(`canvas_x_cm`/`canvas_y_cm` in stage-relative cm, rotation, level, elevation, pitch, roll) and a
`revision` (see section 5).

Kinds that matter to the code:

- **Gear**: any device a crew carries (a mixer, a stagebox, a speaker, a fixture, a projector, a
  power distro). Drawn on the plot when it has a position.
- **Plot elements** (`plot_element`): what is drawn on the plot (an instrument, a riser, a
  speaker icon). An element can stand for gear through a `link` edge (role `device`), and the gear
  is then drawn where the element is.
- **Virtual kinds**: not physical, never drawn as a box. `channel`, `channel_list`, `output`,
  `video_input`, `video_destination`, `video_list`, `rigging_point` and `dmx_universe`
  (`VIRTUAL_KINDS` in `web/src/utils/workspace/core.js`). A channel or a bus keeps its signal
  chain in `attributes.points`, the source of truth for the patch
  ([`patching.md`](patching.md)). A rigging point keeps its trim and capacity, and optionally
  its shape on the plot (`attributes.plot_shape`).
- **Power nodes**: gear with `attributes.power_id` (source, distro, breakout). The power tree is
  evaluated by `rigging/power_tree.py`.

Each domain has a `*_native.py` module in `graph/` that creates and edits its nodes with the
domain's rules.

## 3. Edges, and which ones are derived

An edge connects two nodes (optionally exact ports) with a `signal` (audio, data, dmx, video,
power, link, ...), channels, a cable label, a `phase` for power, and attributes.

Some edges are **drawn by hand** (a cable from the connect tool, a network flow). Others are
**derived** from node data, and must always match it:

- the audio patch edges, from the `points` of channels and outputs (`audio_native.sync_edges`);
- the plot element links, from each element's link attributes (`plot_native.sync_links`);
- the power edge of a plugged device, from its `power_node_id` / `power_connector`, and the feeds
  of the power tree (`power_native.rebuild_feeds`).

`graph/backfill.derive_job_edges` draws all of them for a job. It runs **inside the save that
changed the nodes** (`graph/derive.py`): the routers use `DeriveEdgesRoute`, and the request's
session (`DerivingSession` in `core/db.py`) derives right before it commits, so a failure rolls
the write back and nobody reads nodes without their edges. It derives the whole job every time
(it is fast enough, and a parity test, `tests/test_derive_parity.py`, guards it). A derived edge
carries a `legacy_ref` naming what it came from, so ids stay stable between runs.

A graph-API write of a node or of a derived edge goes through `graph/write_rules.py`: it changes
the node data the edge comes from, with the same services the editors use, so every editor gets
the same 409 / 422 rules.

**Concurrency**: a job write holds the job's lock in the process and a Postgres advisory lock
(for other workers) for its transactions, so two writes to one job queue up instead of
deadlocking.

## 4. Realtime

Every write publishes an event, and every open page applies it (AGENTS.md rule 11). Events go
through `publish_job_event` / `publish_venue_event` / `publish_instance_event`
(`audio/ws.py`). They reach other API workers through Valkey (`core/realtime_bus.py`).

- Graph rows: `graph.device.upsert` (full row), `graph.device.delete` (`{id, edge_ids}`),
  `graph.edge.upsert`, `graph.edge.delete`. The web graph store (`stores/graph.js`
  `applyRealtimeEvent`) applies them, so every view built on the graph (plot, lists, inspector,
  rigging and power layers, 3D) follows live.
- Other scopes have their own `<entity>.<verb>` events, for example `list.upsert`,
  `channel.upsert`, `job.update`, `lighting.check.upsert`, `readiness.ack` and `line_check.update`.
  Company-wide data (the job list, channel templates) goes to the instance room.
- Data only some may see (a mic plan) is announced by id only, and clients read it again
  through the authenticated API.

## 5. Revisions and conflicts

Every graph row (and the other editable rows) has an integer `revision`, the SQLAlchemy
`version_id_col`. Each PATCH and DELETE sends `expected_revision`. A stale one is refused with
`409 {code: "revision_conflict", current: <row>}` (`core/versioning.py`).

The web side has two parts:

- **A merge**: it does a field-level three-way merge (`utils/graph.js` `threeWayMerge`) and asks
  the user only about fields both sides changed (`ConflictDialog.vue`).
- **A write queue**: writes to one row are queued (`queueWrite` in `stores/graph.js`), so two
  quick edits do not race each other.

**Stagewire Console** has its own rig, and asks about conflicts itself. It sends its changes in one
request, `POST /jobs/{id}/lighting/console-sync` (`lighting/console_sync.py`), with the revision of
every row it read. If one is stale nothing is written (409 `console_outdated`), and it reads the job
again.

PATCH merges `attributes` with what is stored (`write_rules.merged_attributes`). Send only the
keys you change.

## 6. Who may write

- **Viewers are read-only across the whole app.** The API refuses their writes in
  `get_current_user`, apart from endpoints marked `@viewer_allowed` (`auth/deps.py`). The UI
  shows edit controls disabled: buttons carry `data-edit`, and the page body gets `sw-view-only`
  (`utils/viewOnly.js`).
- **The crew share link** (`share/`) is read-only and scoped to its job.
- **A program signs in with a code** (Stagewire Console, `auth/devices.py`): it asks for a code, a
  person who is signed in opens `/connect?code=`, compares the code and allows it, and the program
  collects a normal session of that person. It works the same with single sign-on, and the program
  never sees a password. Codes live in Valkey for 10 minutes and work once; API keys can't allow one.
- **Link actions** (push a list, restart, set an address, identify) need an editor.

## 7. Workers

Stagewire runs one API worker today, but every feature must work with several. Keep no state in
process memory that another worker needs. Realtime goes through Valkey, short-lived state (Link
presence, line checks, console checks) lives in Valkey keys, and locks that matter across workers
are Postgres advisory locks.
