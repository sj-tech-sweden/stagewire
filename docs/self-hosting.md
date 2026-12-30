# Self-hosting Stagewire

How to run your own Stagewire for your company or crew. One instance is one organisation: everyone
with an account sees every job and venue on it, and roles (admin, manager, viewer) apply to the
whole instance.

The files referred to here are in [`deploy/`](../deploy): a Docker Compose file, a Caddyfile, an
`.env` template and a backup script.

## What you need

- A Linux machine with Docker and Docker Compose v2 (`docker compose`). 2 CPU cores and 4 GB of
  memory are plenty for a crew; the images are built for amd64 and arm64.
- A domain name (for example `stagewire.example.com`) whose DNS points at that machine, and ports
  80 and 443 open to it. Caddy fetches a Let's Encrypt certificate by itself.
- Somewhere off the machine to copy backups to.

## Install

```bash
sudo mkdir -p /opt/stagewire && cd /opt/stagewire
# copy deploy/docker-compose.yml, deploy/Caddyfile, deploy/.env.example and deploy/backup.sh here
cp .env.example .env
```

Fill in `.env`:

| Setting | What it is |
|---|---|
| `STAGEWIRE_DOMAIN` | The domain, without `https://`. |
| `STAGEWIRE_VERSION` | The release to run, for example `stagewire-v1.27.0` ([releases](https://github.com/sj-tech-sweden/stagewire/releases)). Pin one, so updates happen when you choose. |
| `POSTGRES_PASSWORD` | Database password. |
| `JWT_SECRET_KEY` | Signs logins and share links and encrypts stored integration secrets. |
| `PASSWORD_PEPPER`, `API_KEY_PEPPER` | Mixed into password and API key hashes. |

Generate each secret with `openssl rand -base64 48`. The API refuses to start in production
without them (or with the development `JWT_SECRET_KEY`). Set the peppers once: changing one later
makes every password (or API key) invalid. Changing `JWT_SECRET_KEY` signs everyone out and means
re-entering the Stockwire, NetBox and Link secrets in the app.

Then start it:

```bash
docker compose up -d
docker compose ps          # all services "healthy" after a minute
```

Open `https://<your domain>`. The first visit shows **First-time setup**, where you create the
admin account.

## Adding people

Stagewire sends no email. Under **Admin Settings → Users**:

- **Invite user** makes a one-time link for an email address and a role, valid for 7 days. Send it
  to the person yourself; they choose their name and password and are signed in.
- When someone forgets their password, the key button on their row makes a one-time reset link,
  valid for 1 day. Using it signs them out everywhere else.
- Links not used yet are listed below the users and can be revoked.

Roles: **admin** manages users and settings, **manager** edits jobs, **viewer** can only look.
Passwords need at least 8 characters.

With an identity provider (Microsoft Entra ID, Google Workspace, Keycloak, Authentik and so on), you
can instead set up single sign-on under **Admin Settings → Single sign-on** (OIDC or SAML). Map an
IdP group to `manager` for people who should edit.

## Updating

1. Read the release notes for anything to do before or after.
2. Take a backup: `./backup.sh /var/backups/stagewire`.
3. Set the new `STAGEWIRE_VERSION` in `.env`.
4. `docker compose pull && docker compose up -d`

The API applies database migrations as it starts. Several API containers starting at once take
turns (an advisory lock), so scaling out is safe. There is no automatic way back to an older
version once a newer one has migrated the database: to go back, restore the backup from step 2
with the old version.

After an update that needs a newer Stagewire Link, the Link utilities page marks old Links as
**outdated**, and each old Link says so itself: "Update available" in its tray and a download link
on its settings page. Install the new Link from the same release. The download link points at the
GitHub releases page; set `LINK_DOWNLOAD_URL` on the API to send your crew somewhere else (for
example a file share with the Link builds you have tested).

### Notes per release

**1.27.0**

- **Stagewire Link:** install the Link from this release (protocol 41). An older Link keeps
  working, with less: live light in the 3D view watches at most 4 universes at 10 updates a second,
  and the lighting checks need protocol 34 (network check), 35 (RDM check), 36 (set a DMX address),
  37 (identify), 38 (lamp hours) and 39 (live DMX).
- **New, all optional:** `LOGIN_LIMIT_PER_ADDRESS` with `FORWARDED_ALLOW_IPS` (on in the bundled
  compose file, see [Other settings](#other-settings)), `CSP_REPORT_ONLY`, `CSP_FRAME_ANCESTORS` and
  `CSP_EXTRA_CONNECT` on the web container ([Content-Security-Policy](#content-security-policy)),
  `LINK_DOWNLOAD_URL` on the API, and an organisation login for GDTF Share in Settings (to fill
  fixture types from gdtf-share.com).
- **Migrations:** new tables for 3D looks, DMX recordings and fixture models, and a layout per
  fixture mode. They run as the API starts; take the backup first, as always.
- **Headers:** the web container now sends a strict Content-Security-Policy. If you embed Stagewire
  in another page or the browser calls another origin directly, set the CSP settings above.

## Backups

Everything worth keeping is in two places: the PostgreSQL database and the `uploads` volume (stage
plot images, report letterheads). `backup.sh` saves both:

```bash
./backup.sh /var/backups/stagewire      # writes stagewire-db-<time>.dump and stagewire-uploads-<time>.tar.gz
```

Run it nightly from cron and keep copies off the machine:

```cron
0 3 * * * cd /opt/stagewire && ./backup.sh /var/backups/stagewire >> /var/log/stagewire-backup.log 2>&1
```

It deletes its own backups older than 14 days (`KEEP_DAYS=30 ./backup.sh …` to keep more). Keep
your `.env` safe as well: without the same secrets, a restored database cannot decrypt the stored
integration secrets, and the peppers are needed for every password.

### Restoring

Restore into the same Stagewire version that made the backup (or a newer one, which migrates it on
start):

```bash
docker compose stop api
docker compose exec -T db pg_restore -U stagewire -d stagewire --clean --if-exists < stagewire-db-<time>.dump
docker compose run --rm --no-deps -T --entrypoint sh api -c 'rm -rf /app/uploads/* && tar -C /app/uploads -xzf -' < stagewire-uploads-<time>.tar.gz
docker compose start api
```

Try a restore once on a spare machine, so you know it works before you need it.

## Using your own reverse proxy

If the machine already runs a reverse proxy (nginx, Traefik, HAProxy), drop the `caddy` service and
publish `api` (port 8010) and `web` (port 80) to it. On one domain it must:

- send `/api/*` and `/static/*` to the API, and everything else to the web app;
- pass WebSocket upgrades (`/api/v1/ws/...`, used for live updates, Link and displays);
- allow request bodies of at least 600 MB (MVR fixture imports carry their GDTF files);
- allow long-lived connections (WebSockets stay open for hours);
- serve HTTPS. Sign-in cookies are `Secure` in production, so plain HTTP will not keep you signed in.

The app and API can also live on two subdomains of one parent domain (for example
`app.example.com` and `api.example.com`): set the web app's `API_BASE_URL` to the API's URL and the
API's `CORS_ORIGINS` and `EFFECTIVE_FRONTEND_BASE_URL` to the app's URL. Separate parent domains do
not work, because browsers then block the sign-in cookie.

## Checking on it

- `https://<domain>/api/v1/health/ready` answers 200 when the API reaches the database and Valkey,
  and 503 (with which one failed) when it does not.
- `docker compose logs -f api` shows the API's log.

## Other settings

All API settings are environment variables, listed with their defaults in
[`api/.env.example`](../api/.env.example) and `api/app/core/config.py`. Add them to the `api`
service's `environment` in `docker-compose.yml`. The ones self-hosters most often change:

- `MAX_UPLOAD_BYTES` (images, default 5 MB) and `MAX_FIXTURE_IMPORT_BYTES` (MVR/CSV, default 512 MB);
- `MAX_REQUEST_BYTES` (any other request, default 8 MB; the API refuses a bigger body with 413 before reading it);
- `JWT_ACCESS_EXPIRE_MINUTES` and `JWT_REFRESH_EXPIRE_DAYS` (how long people stay signed in);
- `SHARE_TOKEN_TTL_MINUTES` (default lifetime of a crew share link);
- `LOGIN_LIMIT_PER_ADDRESS` and `LOGIN_ADDRESS_MAX_FAILURES` (default 30): failed sign-ins are
  always limited per account (10 in 15 minutes); with this on they are also limited per client
  address, which stops one address trying a password on every account. The bundled compose file
  turns it on and sets `FORWARDED_ALLOW_IPS` so the API sees real client addresses through Caddy.
  Behind another proxy, turn it on only if that proxy sets `X-Forwarded-For` and the API trusts it;
  otherwise everyone shares the proxy's address. A whole crew behind one venue NAT shares one
  address too, so keep the limit well above what a crew mistypes in 15 minutes.

### Content-Security-Policy

The web container sends a strict Content-Security-Policy: scripts only from the app itself, and
network calls only to the app and the API in `API_BASE_URL`. It is written when the container starts
(`web/docker-entrypoint.d/41-security-headers.sh`). Settings for the `web` service:

- `CSP_REPORT_ONLY=true` reports violations in the browser console instead of blocking them. Use it
  to try a new setup first.
- `CSP_FRAME_ANCESTORS` says who may show Stagewire inside a frame, for example `'self'`. If you
  leave it unset, there is no rule.
- `CSP_EXTRA_CONNECT` adds more origins the browser may call directly, separated by spaces.
