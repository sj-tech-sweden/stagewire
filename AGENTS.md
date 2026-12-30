# AGENTS.md — Contributor & LLM Agent Guidelines

These guidelines apply to **all** contributors, including LLM coding agents working in
this repository. Follow them without exception.

## 0. When in doubt, ask

> **If anything in a task, spec, or existing code is unclear, ambiguous, or
> under-specified, STOP and ask the user for clarification before writing code or
> making changes.** Do not guess at intent, invent requirements, or silently pick a
> design decision that affects behaviour or data models. A short clarifying question
> is always cheaper than a wrong implementation.

## 1. Repository shape

Monorepo with two deployable units:

- `api/` — FastAPI backend (Python 3.12+, Pydantic v2, SQLAlchemy 2.0 async, Alembic).
- `web/` — Quasar (Vue 3) PWA frontend (Pinia, Konva.js for the stage-plot canvas).

Keep backend and frontend concerns separate. The frontend never talks to the database
directly; it goes through the REST/WebSocket API.

## 2. Architecture & 12-factor rules

- **Config is environment-only.** Read all configuration from env vars via
  `app/core/config.py` (pydantic-settings). Never hardcode hosts, ports, secrets, or
  URLs. Add new settings there and document them in `api/.env.example`.
- **Stateless processes.** Backend containers hold no local state. Sessions/cache live
  in Valkey; durable data lives in PostgreSQL.
- **Backing services**: PostgreSQL (async via `psycopg` v3) and Valkey
  (`redis://...` from `REDIS_URL`).
- **Health checks**: expose `/api/v1/health/live` and `/api/v1/health/ready`
  (mirrors stockwire-rental). `ready` must reflect DB/Valkey connectivity.
- **API versioning**: all routes live under `/api/v1/...`.
- **Several workers.** Production runs one API worker today but must work with several: no
  state in process memory that another worker needs. Realtime goes through Valkey
  (section 11), short-lived shared state lives in Valkey keys, and cross-worker locks are
  Postgres advisory locks.
- **Viewers are read-only across the whole app.** The API refuses a viewer's writes in
  `get_current_user` (an endpoint a viewer may call is marked `@viewer_allowed`), and the UI
  shows edit controls disabled (`data-edit` on edit buttons, `data-view-ok` on view-only
  controls, the `sw-view-only` body class). Give every new edit control `data-edit`.

## 3. Conventions to mirror (from stockwire-rental)

This project is the sibling of `stockwire-rental`. Reuse its patterns:

- FastAPI + pydantic-settings config objects.
- Domain-driven folders under `app/domains/<domain>/` with
  `models.py` (SQLAlchemy), `schemas.py` (Pydantic), `router.py`, `service.py`.
- Models use SQLAlchemy 2.0 typed `Mapped`/`mapped_column`.
- Schemas use Pydantic v2 with `model_config = ConfigDict(from_attributes=True)`.
- Images publish to `ghcr.io/sj-tech-sweden/stagewire-{backend,frontend}`.
- Renovate config groups stagewire images into a single PR (see `.github/renovate.json`).

## 4. Dev ports (do NOT reuse stockwire-rental defaults)

| Service  | Port |
|----------|------|
| API      | 8010 |
| Web dev  | 9010 |
| Postgres | 5433 |
| Valkey   | 6380 |

If you add a new local service, pick a port that does not collide with these or with
stockwire-rental (8000 / 9000 / 5432 / 6379).

## 5. Code style

- Python: `ruff` (lint + format). Type-hint everything.
- **Comment the why and the how.** Write comments and docstrings that explain how a piece
  works and why it is shaped that way (invariants, ordering constraints, sync/mirror rules,
  non-obvious edge cases, what a legacy field maps to). They are for the next developer or
  LLM agent who has to change the code without the history. Do not narrate what a line
  obviously does, and keep comments true: update them in the same change as the code.
- Frontend: ESLint + Prettier as configured by Quasar; `<script setup>` SFCs.
- Commits: conventional commits (`feat:`, `fix:`, `chore:`, …) — release-please derives
  versions and changelogs from them.
- Do not commit secrets, `.env`, or generated lockfile diffs that leak credentials.

### 5a. Always run the linters before finishing

Before declaring any backend change done (and before committing), an LLM agent MUST
run the linters and fix every issue it reports — do not leave the tree red:

- Backend: `cd api && ./.venv/bin/ruff check app tests scripts` and
  `./.venv/bin/ruff format --check app tests scripts` (auto-fix with
  `./.venv/bin/ruff format app tests scripts` and
  `./.venv/bin/ruff check --fix app tests scripts`). Leave `migrations/` alone: old revisions
  are not reformatted.
- Frontend: `cd web && ./node_modules/.bin/eslint .` (and the Quasar build for
  type/template errors).
- Treat `ruff format --check` failures as errors: a file "would be reformatted" means
  you must reformat it. CI fails on any lint/format error, so a clean local run is the
  bar for "done".

## 6. Testing

- Backend: `pytest` under `api/tests/`. Each domain router gets at least one happy-path
  test using `httpx.AsyncClient` + the FastAPI `app` (or `ASGITransport`).
- Frontend: component tests where practical.
- CI runs lint + tests + image build on every PR (see `.github/workflows/ci.yml`).

### 6a. Tests are mandatory for every edit

An LLM agent MUST update or create a test for every behaviour-changing edit it makes —
this is not optional. The tests are the regression guard for the agentic workflow
itself: if a later change breaks something, the suite is what catches it.

- If a test already covers the changed code path, extend it (add an assertion, a new
  case) so the new behaviour is actually pinned down.
- If no test exists for the area you touched, create one: a `pytest` case for backend
  router/service changes, or a Playwright spec under `web/e2e/` for frontend flows.
- For bug fixes, add a test that fails before the fix and passes after (a regression
  test), so the bug cannot silently return.
- Do not mark a task done until the relevant test exists and passes locally. If the
  full e2e/Docker stack cannot run in the current environment, say so explicitly and
  still land the test so CI exercises it.

### 6a-i. Extend a test before adding one; keep the suite lean

The e2e suite runs on every PR and is the slowest CI job (700+ tests). Every new
Playwright test costs a login, a fresh job and a page load, so tests that repeat the
same setup to check one more detail add minutes without adding coverage.

- **Look first.** Before writing a test, search the specs for the feature
  (`grep -rn "<testid or endpoint>" web/e2e api/tests`). If a test already sets up
  the same page or data, add your steps and assertions to it instead of copying its
  setup into a new test.
- **One flow, several checks.** Variations of one behaviour (bold on/off, H1/H2,
  a passive vs. a powered device) belong in one test that walks through them, with
  a comment listing what it covers. Split only when the setups really differ or one
  test would get too long to read.
- **Pick the cheapest level that proves it.** Pure logic (formatting, sorting,
  calculations in `src/utils`) gets a unit test under `web/e2e/unit/` (milliseconds),
  not a browser test. Backend rules get a `pytest` case. Use a browser test for what
  only the browser shows: layout, interaction, realtime updates.
- **Remove what a change made redundant.** If your change makes an older test a
  subset of another, merge or delete it in the same PR and say so in the PR body.
- **Tests must stand alone.** Tests in a file run in parallel (`fullyParallel` in
  `web/playwright.config.ts`). Each test creates its own job/venue with a unique
  name, never relies on another test having run first, and cleans up any
  app-wide state it changes (settings, Link utilities).
- **No fixed sleeps.** Wait for a visible state (`expect(...).toBeVisible()`,
  `expect.poll`) rather than `waitForTimeout`; sleeps slow every run and still flake.
- Bug fixes still need their regression test (rule 6a); put it in the closest
  existing test when the setup matches.

## 6b. Database migrations (Alembic)

Schema is defined in SQLAlchemy `Mapped` models under `app/domains/<domain>/models.py`
(collected on `app.core.db.Base.metadata`). Alembic is the **source of truth for
production schema**; the `init_db()` startup hook still calls `Base.metadata.create_all`
as a no-op-safe fallback for local dev and the sqlite test suite (which never runs
migrations).

Workflow:

- Generate a new revision after changing models:
  `cd api && DATABASE_URL=<your-db-url> ./.venv/bin/alembic revision --autogenerate -m "describe change"`
  (point `DATABASE_URL` at an **empty** database so the diff is complete; the
  `migrations/env.py` already registers the audio + auth models and reads
  `DATABASE_URL` from settings).
- Apply migrations: `DATABASE_URL=<db-url> ./.venv/bin/alembic upgrade head`.
- Record an existing database's schema without running DDL (e.g. a DB already
  built by `create_all`): `DATABASE_URL=<db-url> ./.venv/bin/alembic stamp head`.
- Always review the autogenerated `upgrade()/down_revision` before committing; the
  autogenerate comment reminds you to adjust. Keep FK/`ondelete` and `server_default`
  behaviour explicit.
- Never hand-edit a committed migration's `down_revision` chain; add a new revision
  instead.

## 7. Domains and the graph

Every domain is built: **audio** (channel lists, patch, consoles, mic plan), **video** (inputs,
outputs, chains, cameras, projectors), **lighting** (fixture patch, DMX, Link checks), **rigging
and power** (the power tree, rigging points), plus the stage plot, venues, reports, displays,
Stockwire, NetBox and Link (`sync`). What a job plans is stored in one graph of nodes and edges
(`app/domains/graph/`); jobs, venues and shared catalogues are reference data in their own tables.
Read [`docs/architecture.md`](docs/architecture.md) before changing a model: which edges are
derived and when, the realtime events, revision conflicts, and who may write.

A new domain still gets its own `app/domains/<domain>/` folder (`models.py`/`schemas.py`/
`router.py`/`service.py`). Put what a job plans on graph nodes (a `*_native.py` module in
`graph/`) rather than in a new table, unless it is reference data shared across jobs.

What is still open, on hold or decided against is in [`ROADMAP.md`](ROADMAP.md).

## 8. LLM agent workflow

1. Read this file and the relevant domain before changing anything.
2. If scope/behaviour is ambiguous → ask (see rule 0).
3. Make the minimal change that satisfies the request; match existing patterns.
4. Update or create a test for the change (see rule 6a) — tests are mandatory, not optional.
5. Run the project's lint/test commands before declaring done.
6. Never expand scope beyond what was asked without checking first.

## 9. Shared design system (with stockwire-rental)

**Design lives in the shared repository [sj-tech-sweden/ui](https://github.com/sj-tech-sweden/ui)**, which
Stockwire Rental, Stagewire and HyperDeck Tools all use as the npm package `@sj-tech-sweden/ui`.

- **Change design there, not here.** Colours, fonts, spacing, corners, shadows, icons, logos and shared
  component styles are updated in the `ui` repository. This app then takes the new version. Never
  copy or override a shared value in this repository.
- **Move as many design components as possible to `ui`.** Before you build or restyle a component, check
  whether `ui` has it. If it could be useful in another app, add it to `ui` and use it from there. When
  you work on a design component that still lives here, move it if you can.
- **Keep here only what belongs to this app:** screens, business logic, API calls and translations.
  A shared component gets its text and data from the app.

In this app:

- `web/quasar.config.js` loads the Quasar brand palette and the design tokens (`--ec-*`) from the package.
  `web/src/css/app.css` holds only what belongs to Stagewire.
- These hold the texts of this app around a shared part. Use them, not the bare Quasar component:
  `components/AppDialog.vue` (every dialog), `composables/useConfirm.js` ("Delete this?"),
  `composables/usePrompt.js` (a question that is answered with a value),
  `components/SearchSelect.vue` (a list that is searched), `components/FileField.vue`,
  `components/PasswordField.vue` (every secret), `components/CopyField.vue` (a link or token to copy),
  `components/NumberField.vue`, `components/DateField.vue` and `components/ColourField.vue`. Messages in a page,
  empty lists, status labels and page headers use `EcBanner`, `EcEmptyState`, `EcStatusChip` and `EcPageHeader`
  straight from the package, and so does a panel at the side of the screen (`EcSidePanel`).
- The theme is Light, Dark or Auto (follow the device), Auto by default (`src/stores/theme.js`,
  `src/utils/theme.js`). The crew view always runs dark (`setForcedDark`).

### 3D models

The built-in 3D models of equipment live in [sj-tech-sweden/3d-models](https://github.com/sj-tech-sweden/3d-models),
which Stockwire Rental and Stagewire both use as the npm package `@sj-tech-sweden/3d-models`. Add and change models
there, not here. The package also says which items on the plan are drawn with which model (`src/items.js` there), so a new
version of it is all Stagewire needs: Renovate opens the pull request.

## 10. Responsiveness (mobile-first frontend)

The web app is a PWA used on phones, not only desktops. Any new frontend
functionality must remain usable on small screens:

- Use Quasar's `$q.screen` breakpoints (`xs`/`sm`/`md`/`lg`/`xl`). The phone
  boundary is `lt.sm` (below 600px). Prefer `$q.screen.lt.sm` / `gt.sm` helpers
  over fixed-pixel media queries.
- **Tables become cards on phones.** Dense `q-table` grids do not fit a phone.
  When a page shows tabular data, render a `q-list` of `q-card`s on
  `$q.screen.lt.sm` (wrap the `q-table` in `v-else` and add a
  `v-if="$q.screen.lt.sm"` card block) and reuse the same rows, handlers, and
  inline editors — never drop editing or row actions on mobile.
- **Multi-pane layouts stack on phones.** A side-by-side `q-splitter` (e.g. a
  list beside detail) must not stay side-by-side on a phone. Make it stack
  vertically (`:horizontal="$q.screen.lt.sm"`) or move the secondary pane into a
  `q-drawer` / `q-tabs` so both panes are reachable without horizontal scrolling.
- Provide touch-friendly tap targets; avoid hover-only interactions. Every action
  reachable on desktop must also be reachable by tap on mobile.
- Verify with a narrow viewport (Quasar devtools device toolbar / `lt.sm`) before
  declaring a UI task done.

## 11. Realtime sync is the default for shared data

**Any shared, user-facing, editable data must be realtime-synced across clients.**
If two people open the same job (or venue) in two browsers, every change one makes
must appear in the other's view without a manual refresh. This is not optional for
new features and must not regress for existing ones. Treat "is this data live?" as a
first-class acceptance question, on the same level as "does the test pass?".

### The mechanism (reuse it — do not invent a new one)

- **Backend publish:** call `publish_job_event(job_id, type, payload)` or
  `publish_venue_event(venue_id, type, payload)` (both in
  `api/app/domains/audio/ws.py`). `payload` is a Pydantic model or dict that
  serializes to JSON. Event `type` is a dotted string; the established convention is
  `<entity>.<verb>` (e.g. `graph.device.upsert`, `list.upsert`, `channel.delete`).
- **Backend rooms:** clients join a room keyed by job id (`/ws/jobs/{job_id}`) or
  venue id (`/ws/venues/{venue_id}`). A client in the room receives every event for
  that scope. Company-wide data that belongs to no job or venue (the channel templates,
  `channel_templates.update`; the job list, `job.create` / `job.upsert` / `job.delete`) goes to the
  instance room (`/ws/instance`, any logged-in user, no share token) via
  `publish_instance_event`; the web listens through the one shared socket in
  `web/src/utils/instanceSocket.js` (`subscribeInstance`).
- **Frontend subscribe:** open the socket with `useJobSocket(jobId, onEvent, …)`
  (`web/src/composables/useJobSocket.js`) or `useVenueSocket(venueId, onEvent, …)`
  (`web/src/composables/useVenueSocket.js`). Both auto-reconnect (3s) and accept a
  crew share-token for the read-only mobile view.
- **Frontend apply:** `graph.*` events are applied by the graph store
  (`web/src/stores/graph.js` → `applyRealtimeEvent`). Other scopes (list/channel/
  device/history) are applied in the page-level `onEvent` handler in
  `JobWorkspacePage.vue` / `JobShareViewPage.vue` / `VenueBaseRigPage.vue`.

### The rule for every change

1. **Publish on every mutation.** If a router/service writes shared data, it must
   also emit an event of the right type. A written row with no event is a latent
   bug: the other client silently goes stale. There is no shared-data mutation in
   this repo that is exempt from this.
2. **Consume what you publish.** Emitting an event is not enough — the frontend must
   apply it to the relevant view/store so the other client updates live. Do not rely
   on a polling refresh timer as the primary sync path; polling is a fallback, not
   the design. (The console panel's 300ms `load()` timer is a known exception and a
   gap to be closed, not a pattern to copy.)
3. **Keep the type vocabulary consistent.** Add a new `<entity>.<verb>` type only
   when needed; prefer reusing an existing one. Document the new type where the
   others are documented.

### Hard limits — do not reintroduce or widen these

- **Realtime fan-out across workers is via Valkey pub/sub — keep it that way.**
  The room `ConnectionManager` (`api/app/domains/audio/ws.py`) is still in-process:
  rooms live in memory on the worker that owns them. Cross-worker delivery is bridged
  by `app/core/realtime_bus.py`, which publishes every event to one shared Valkey
  channel and forwards inbound envelopes into the local rooms (a per-process
  `sender_id` prevents echo). With a single API worker/replica this is effectively
  local; with several, Valkey is what makes fan-out work. **Do not** add a second
  in-process mechanism or bypass the bridge. The bridge degrades gracefully — if
  Valkey is unreachable, `publish` becomes a no-op and the subscriber retries, so
  single-worker/local-dev behaviour is unchanged. It is also disabled entirely in the
  test environment (`APP_ENV=test`) so the suite never touches the network.
- **Job/venue WebSocket auth must match REST.** The job and venue sockets
  (`/ws/jobs/{id}`, `/ws/venues/{id}`) previously accepted *any* decodable JWT into
  *any* room without confirming the account still exists and is active — strictly
  weaker than REST's `get_current_user` (which requires an existing, active account).
  They now resolve the user from the token and reject otherwise (closed with `1008`),
  mirroring `get_current_user`. The crew **share-token** path was already correctly
  scoped to the job. If/when an application tenant/ownership model is introduced, the
  socket must additionally scope the room to that tenant — do not reopen the gap.
- **Crew (share) view is read-only by design** — it receives events but must not be
  given mutation events that bypass the share scope.

When in doubt about whether something counts as "shared, user-facing, editable
data" (rule 0), ask. The safe default is: if a human can see or change it in the UI
and someone else could be looking at the same job/venue, it gets realtime sync.

## 12. Stagewire Link compatibility (protocol bump)

Stagewire Link (`tools/stagewire-link/`) is a binary people install on a venue laptop, so it is
usually *older* than the server. Stagewire tells users when their Link is out of date, and that
only works if the version number is kept honest.

- Link reports an integer `protocol` in `sync.hello` (`LINK_PROTOCOL` in
  `tools/stagewire-link/src/stagewire_link/engine.py`). Stagewire compares it with
  `LATEST_LINK_PROTOCOL` in `api/app/domains/sync/schemas.py` and marks any utility that reported
  a lower number (or none) as `outdated`: a badge on the Link utilities page and a banner on the
  Mic plan tab. A utility that never connected is "unknown", not outdated.
- **Bump both constants together, by one, in the same change** whenever a change needs a newer
  Link than the one people already run. That means: a new or changed message on the
  `/ws/sync-utilities` socket that Stagewire now relies on, a new Link capability the UI or API
  expects (for example live mic names), or a behaviour fix a user must have to get correct results.
  A server-only change, or a Link change older Links simply ignore, does not need a bump.
- Add a short comment next to the new value saying what it introduced (see `LINK_PROTOCOL`).
- `api/tests/test_link_protocol.py` fails if the two constants differ, so the bump cannot be
  half-done. If you bump them, also check that the "outdated" wording in the UI still makes sense.
- **Update the fake Links in the Playwright specs too.** `web/e2e/mic-plan.spec.ts` (the
  `FakeLink` default) and `web/e2e/sync-utilities.spec.ts` report a hardcoded `protocol`, and
  nothing checks them against `LATEST_LINK_PROTOCOL`. Left behind, a bump makes their "current"
  Link read as outdated and the mic-plan e2e tests fail only in CI. Run
  `grep -rn "protocol: [0-9]" web/e2e` and move the ones that stand for an up-to-date Link to the
  new number (leave deliberately old ones, such as the protocol-2 test).
- Remind the user to rebuild and restart Link (`python build.py` in `tools/stagewire-link/`) when
  you bump it: an old binary keeps running until it is restarted.

