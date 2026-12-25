# Developing Stagewire

How to run Stagewire on your own machine, test it and find your way around the code. To run it
in production, see [self-hosting](self-hosting.md). Read [`AGENTS.md`](../AGENTS.md) before
changing anything; it holds the rules every change follows.

This is a monorepo:

```text
.
├── api/   FastAPI backend (Python 3.12+, SQLAlchemy 2 async, Alembic)
├── web/   Quasar / Vue 3 PWA frontend (Pinia, Konva.js stage-plot canvas)
├── tools/stagewire-link/  Stagewire Link, the venue-laptop app (Python)
├── deploy/  production Docker Compose, Caddyfile and backup script
├── docs/  user and developer documentation
└── .github/  CI/CD, release-please, Renovate
```

## Architecture at a glance

- **12-factor**: all configuration via environment variables (pydantic-settings).
  Nothing is hardcoded.
- **Backend**: stateless FastAPI processes; PostgreSQL + Valkey (cache / WebSocket
  sessions) as backing services.
- **Frontend**: Quasar PWA, talks to the backend over REST + async WebSockets.
- **Releases**: `release-please` semantic versioning → GitHub Container Registry
  (`ghcr.io/sj-tech-sweden/stagewire-*`) via GitHub Actions.
- **Dependencies**: bundled & kept current with Renovate.


How the data is stored (the graph of devices and connections, derived edges, realtime events and
revision conflicts) is in [`architecture.md`](architecture.md).

## Default dev ports (non-conflicting with stockwire-rental)

| Service   | Stagewire dev | Stockwire-rental (avoid) |
|-----------|---------------|--------------------------|
| API       | `8010`        | `8000`                   |
| Web dev   | `9010`        | `9000`                   |
| Postgres  | `5433`        | `5432`                   |
| Valkey    | `6380`        | `6379`                   |

## Quick start

```bash
# 1. Start backing services
docker compose up -d db valkey

# 2. Backend
cd api
uv sync                 # or: pip install -e .
cp .env.example .env
uv run uvicorn app.main:app --reload --port 8010

# 3. Frontend (separate terminal)
cd web
npm install
npx quasar dev -p 9010
```

Or run the whole stack (api + web + db + valkey) with:

```bash
docker compose up --build
```

## First-time setup & admin account

Stagewire has **no hardcoded credentials**. The first time the API boots against an
empty database it is in *setup mode*; you create the initial admin account via the
`/setup` page in the UI, or by calling the setup endpoint:

```bash
curl -X POST http://localhost:8010/api/v1/auth/setup \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@stagewire.test","password":"Test1234!","first_name":"Admin","last_name":"User"}'
```

For local development the convention is to use `admin@stagewire.test` /
`Test1234!` (this is the account the E2E suite provisions). **Change this password
as soon as you log in.**

After logging in as an admin:

- Change your password or manage users under **Admin Settings → Users**.
- **Invite people by link.** Stagewire sends no email. **Invite user** makes a one-time link
  (valid 7 days) for an email address and a role; send it to the person yourself and they choose
  their own name and password. When someone forgets their password, the key button on their row
  makes a one-time **password reset link** (valid 1 day) that also signs out their other devices.
  Unused links are listed under the users and can be revoked. SSO accounts get no reset link.
- Passwords must be at least 8 characters (checked by the API wherever a password is set).
- Configure single sign-on (OIDC / SAML) under **Admin Settings → SSO**. SSO
  providers are stored in the database (`AppSetting` key `sso_config`) and only
  appear on the login page when **SSO is enabled** and the individual provider is
  **enabled**. Re-run `/auth/sso/config` (PUT) after editing to persist changes.

The database schema is owned by **Alembic**. On every API container start the
entrypoint runs `alembic upgrade head`, so migrations are applied automatically
when you redeploy. `Base.metadata.create_all` is only used as a fallback by the
SQLite test suite.

## Uploaded images & data persistence

- **Stage plot element images** are uploaded through `POST /api/v1/uploads` (auth
  required, image types only, max `MAX_UPLOAD_BYTES` which defaults to 5 MB). The
  API writes each file to `UPLOAD_DIR` and serves it from `/static/...`; the
  `image_url` column on stage plot elements stores only that URL.
- In the bundled `docker-compose.yml`, `UPLOAD_DIR` is `/app/uploads` and that path
  is a **persistent volume** (`stagewire-uploads`), so uploaded images survive
  container rebuilds and restarts.
- For local (non-Docker) development, set `UPLOAD_DIR` to a writable directory; the
  API auto-creates it and mounts `/static` over it. If the directory is not writable,
  the upload endpoint still validates input and reports the failure when used.
- Uploaded files live on the API's local filesystem (not in the database). For
  multi-node deployments you would swap this for object storage (S3-compatible) and
  serve via its URL; nothing else in the data model would change.
- Application data (**PostgreSQL**) and cache/sessions (**Valkey**) are likewise
  persisted through the `stagewire-db-data` and `stagewire-valkey-data` volumes.

## Testing and linting

```bash
# Backend (from api/)
./.venv/bin/ruff check app tests && ./.venv/bin/ruff format --check app tests
./.venv/bin/pytest -q

# Frontend (from web/)
./node_modules/.bin/eslint .
./node_modules/.bin/quasar build
./node_modules/.bin/playwright test e2e/unit        # geometry and parsing unit specs
./node_modules/.bin/playwright test                 # full e2e suite (needs the stack running)
```

Migrations are reviewed before commit; see [`AGENTS.md`](../AGENTS.md) for the Alembic workflow.


## Reports and the stage plot in PDF

- Stage plot reports route cables and draw coverage with the same rules as the plot:
  the routing runs on the server (`api/app/domains/reports/cable_routing.py`) and the
  view geometry in `plot_geometry.py`, mirroring `web/src/utils/cables.js`,
  `camera.js` and `projection.js`.
- The report options include speaker, camera and projector coverage (camera view
  range or chosen focal length), cables, cableways, and the venue or stage view.
- The template editor's layout preview draws the same coverage and cables, using the
  job's audience area and video lists.

## Screenshots in the docs

The screenshots in [`images/`](images) are taken in dark mode from a local stack with a demo job,
at 2× and scaled to 1440 px wide (390 px for the phone). Retake one when its screen changes
noticeably; keep the dark theme so they match.

## Feature phases

- **Phase 1**: Audio engine: input list / patch sheet, stage-plot designer, mic and wireless
  plotter, console exports and Mixing Station sync; Stockwire Rental integration (job and gear
  linking, "request to add", deeplinks).
- **Phase 2**: Video suite: video inputs, outputs, patch chains with ports and splits, signal
  flow, cameras, lenses, projectors and screens. The pixel map / LED wall is on hold.
- **Phase 3**: Lighting and rigging: the fixture patch, fixtures on the stage plot, the fixture
  patch PDF, lighting console exports, Link network / RDM checks, and the Rigging & power tab
  (shared with sound and video) with the power tree and rigging drawn on the stage plot.

Open, on-hold and won't-do items are in [`ROADMAP.md`](../ROADMAP.md).
