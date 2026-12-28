# Stagewire ⇄ Stockwire-Rental Integration — Implementation Spec (stockwire-rental side)

This document specifies what the **stockwire-rental** backend must expose/implement so that
**Stagewire** (the stage-plot / patch-sheet tool) can integrate with it: browse its product
catalog, push gear "requirements" onto a rental job, and create/link jobs in both directions
(deeplinking). It is written to be handed to an LLM implementing the stockwire-rental side.

## 1. Goals

1. **Catalog browsing** — Stagewire lists stockwire-rental products (mics, DIs, stands, mixers,
   …) and their accessories/components, and adds them to a Stagewire job as gear items.
2. **Gear push-back** — Stagewire turns its local gear list into **job requirements** on the
   stockwire-rental job (the "request to add" flow).
3. **Mixer suggestion** — Stagewire can suggest a mixer model given a channel list's input/output
   counts. Requires mixer I/O counts to be queryable from the catalog.
4. **Two-way job creation / deeplink** — creating a job in one app can create the matching job in
   the other, and a link/button opens the linked job in the other app.

## 2. Auth model (shared API keys)

- Each side stores the **other side's API base URL + API key** in its own settings.
- On **Stagewire**, the user pastes a stockwire-rental API key (UI at
  `Settings → Stockwire integration`). The key is encrypted at rest.
- **"Stagewire provisions"**: with that key, Stagewire calls stockwire-rental to **register
  itself** as an integration instance (see §3.2). This lets stockwire-rental store Stagewire's
  base URL + a key it can use to call back into Stagewire.
- All inter-service calls use `Authorization: Bearer <key>` (HTTPBearer, already the scheme in
  stockwire-rental's OpenAPI `securitySchemes`).

## 3. Endpoints stockwire-rental must expose

> Verify names against the live OpenAPI (`/openapi.json`). Some already exist; align to them.

### 3.1 Already available (use as-is)

- `GET /api/v1/health/ready`, `GET /api/v1/health/live` — connectivity check (public).
- `GET /api/v1/inventory/products`, `GET /api/v1/public/products`, `GET /api/v1/inventory/products/{product_id}`
  plus `.../{product_id}/accessories` and `.../{product_id}/components` — catalog.
- `GET/POST /api/v1/auth/api-keys`, `DELETE /api/v1/auth/api-keys/{key_id}` — key management
  (use to mint a scoped key for the Stagewire instance if needed).
- `GET /api/v1/jobs`, `POST /api/v1/jobs`, `GET/PUT/DELETE /api/v1/jobs/{job_id}`.

### 3.2 Implement / confirm: integration registration ("Stagewire provisions")

- `PUT /api/v1/settings/integrations` (already exists) must accept an integration object, e.g.:
  ```json
  { "plugin": "stagewire", "enabled": true,
    "base_url": "https://stagewire.example.com", "api_key": "<stagewire_key>" }
  ```
  and persist it (note: do **not** reuse any existing "stockwire" integration namespace — that is
  a different feature; name this one `stagewire`).
- Return the stored instance id so Stagewire can reference it.
- `GET /api/v1/settings/integrations/stockwire/{instance_id}/customers` — extend/replace to return
  the customers available to the linked Stagewire workspace (used by Stagewire to tag a job's
  customer). If a different endpoint is cleaner, expose `GET .../stagewire/{instance_id}/customers`.
- `POST /api/v1/settings/integrations/{plugin}/test` — validate the stored `base_url`/`api_key`
  by calling Stagewire's `GET /api/v1/health/ready` (and ideally an authenticated probe).

### 3.3 Job requirements (the gear push-back)

- Stagewire maps its gear list → **job requirements**. Use stockwire-rental's
  `POST /api/v1/jobs/{job_id}/requirements` (or `/api/v1/jobs/requirements`) rather than any
  `/requests` path (that path does not exist in stockwire-rental).
- Confirm the requirement schema carries at least: product reference (id or SKU), quantity,
  label/notes. Align with Stagewire's `StockwireAdditionItem { asset_type, label, quantity, notes }`.

### 3.4 Mixer I/O data

- Expose, per mixer product, its **input count** and **bus/output count** (and aux/matrix counts
  if available) so Stagewire can suggest a model from a channel list's totals.
- Preferred: a structured field on the product (e.g. `specs.inputs`, `specs.outputs`) returned by
  `GET /inventory/products/{id}` and filterable in the products list. If not present today, add it
  as a product custom field / search facet.

### 3.5 Speaker coverage data

- Stagewire reads optional speaker fields from a product's `specs` object, for the product
  linked to the speaker's output device (`GET /inventory/products/{id}`):
  - `specs.dispersion_h_deg`: horizontal coverage angle, degrees.
  - `specs.throw_m`: throw distance, metres.
- When a product provides either field it overrides the manual value on the speaker.
  Missing fields or an unreachable product fall back to the manual values.

### 3.6 Camera and lens data

- Stagewire reads optional fields from a product's `specs` object, for the product linked to a
  camera device and to a lens device (`GET /inventory/products/{id}`). A camera with an integrated
  lens has both sets of fields on one product.
  - `specs.cam_sensor_width_mm`: sensor width, millimetres (camera products).
  - `specs.cam_max_distance_m`: recommended maximum distance, metres (optional; camera products). Stagewire draws the view to the venue wall and marks this distance as a dotted outline.
  - `specs.lens_focal_length_min_mm`: shortest focal length, millimetres (lens, or camera with integrated lens).
  - `specs.lens_focal_length_max_mm`: longest focal length, millimetres. Equal to the minimum for a fixed lens.
- Values are numbers, not strings. Omit a field or send `null` when it is unknown.
- When a product provides a field it overrides the value entered in Stagewire. Missing fields or an
  unreachable product fall back to the manual values.

### 3.7 Projector data (proposed, not yet read by Stagewire)

Stagewire will read these from `specs` on the product linked to a projector device, with the same
precedence rules as §3.6. The names are proposed and can change to match your conventions.

- `specs.proj_throw_ratio_min`: shortest throw ratio, as distance ÷ image width (for example `1.2`).
- `specs.proj_throw_ratio_max`: longest throw ratio. Equal to the minimum for a fixed lens.
- `specs.proj_aspect_ratio`: native image aspect ratio as width ÷ height, as a number (for example `1.78` for 16:9, `1.6` for 16:10). Omit it to assume 16:9.

Throw ratio is distance ÷ image width, as usually given in projector specifications. Some specifications instead give a throw distance table for a screen size; tell us if that is what you have. Lens shift is not used yet, so it is not requested.

### 3.8 Device weight and power (read by Stagewire)

Stagewire reads these top-level fields on the product linked to any device (sound, video, lighting
or other), `GET /inventory/products/{id}`. They are already on products, so no `specs` entry is
needed and nothing is duplicated. They are used for rigging and power planning.

- `weight_kg`: weight of one unit, kilograms. A decimal string such as `"5.550"` or a number is
  accepted; `null` means unknown.
- `power_consumption_watts`: power draw of one unit, watts, as a number. `null` means unknown.

A Stockwire value overrides the value entered on the Stagewire device, and the device shows which
source is in use. Each field falls back on its own: a product with a weight but no power still
uses the power entered on the device. An unreachable product falls back to the manual values.

The same product also carries `height_cm`, `width_cm` and `depth_cm`. Stagewire does not read them
yet; they are the natural source for fixture and truss footprints when the rigging plot is built.

### 3.9 Fixture products (read by Stagewire)

Stagewire adds a fixture type from a fixture product, `GET /inventory/products/{id}`. It reads:

- `name`, `manufacturer` (top level): the fixture type's name and maker.
- `specs.lt_fixture_type`: the fixture category, for example `PAR`.
- `specs.channel_modes`: one entry per DMX mode, `{"name": "1", "footprint": 1}`. Footprint is the
  number of DMX channels that mode uses. All modes are imported.
- `weight_kg` and `power_consumption_watts` (top level), as in §3.8.

Fields that duplicate these (for example `specs.lt_power_w`, `specs.lt_dmx_channels`) are ignored.
A later import of the same product updates its modes and values rather than adding a second type.

### 3.10 Connector specs (read by Stagewire)

Stagewire builds a device's connectors from the product it is imported from (the catalog drag and
drop, and "From Stockwire" in the device dialog). The fields live in the product's `specs` object,
`GET /inventory/products/{id}`; all are optional.

- `specs.connectors`: a list of connector groups. Each group is
  `{"connector": "xlr3", "direction": "in", "count": 8, "signal": "audio"}`:
  - `connector` (required): the connector kind. Use one of Stagewire's kinds where it fits: `xlr3`,
    `xlr5`, `trs`, `speakon`, `dante`, `dsnake`, `aes50`, `madi`, `avb`, `ethernet`, `ethercon`,
    `fiber`, `sdi`, `hdmi`, `displayport`, `bnc`, `usb`, `dmx`, `powercon`, `schuko`, `cee16`. Any other
    text is kept as given (lower-cased) and is added to Stagewire's shared list of connector kinds.
  - `direction`: `in`, `out` or `both` (a bidirectional connector such as Dante or Ethernet).
    Missing or unknown counts as `both`.
  - `count`: how many of that connector, a whole number from 1 (default 1).
  - `signal` (optional): `audio`, `video`, `dmx`, `power` or `data`.
  The older form, a plain list of names such as `["sdi", "hdmi"]`, is still read: each name is one
  bidirectional connector.
- `specs.power_inlet`: how the product takes mains: `iec_c13`, `attached_schuko` (a fixed cable
  with a Schuko plug), `powercon`, `cee16` or `other`. Stagewire assumes `iec_c13` when it is
  missing.
- `specs.inputs` / `specs.outputs` keep their meaning from §3.1 (total counts).
- `specs.mixer.expansion_ports` and `specs.stagebox.digital_io` are structured digital links
  (protocol + separate input/output channel counts) and are **expanded into connector groups**
  on read, in addition to `specs.connectors`:
  - `specs.mixer.expansion_ports[]`: `{ "protocol": "dsnake", "max_channels_in": 48,
    "max_channels_out": 24 }` → an `in` group (`count = max_channels_in`) and/or an `out` group
    (`count = max_channels_out`), `connector = protocol`.
  - `specs.stagebox.digital_io[]`: `{ "protocol": "dante", "channels_in": 64,
    "channels_out": 64 }` → the same `in`/`out` expansion using `channels_in` / `channels_out`.
  - Only the `dsnake` / `dante` / `aes50` / `avb` / `madi` protocol vocabulary is recognised; a
    link with no protocol, or no channel count on a side, is skipped. This is how a digital
    mixer or stagebox gains its real input/output sockets on import (and how the Stagewire soft
    patch then surfaces them) — see `api/app/domains/audio/device_specs.py`.

Stagewire also exposes what it read, for checking an integration: `GET /api/v1/stockwire/products/{id}/device-specs`
returns `connector_groups`, `power_inlet`, `inputs`, `outputs`, `weight_kg` and `power_watts` for a
product exactly as an import would use them.

### 3.11 Own equipment and availability (read by Stagewire)

The stand and channel source pickers list the company's **own equipment**, not rental-in products:
`GET /inventory/products?exclude_rental=true`, keeping the products that have at least one
`GET /inventory/devices` row (`product_id`). The **quantity of a product is its number of devices**
(`device_count`; Stagewire shows it as "x12" and uses it as `available_qty`). Stagewire exposes this as
`GET /api/v1/stockwire/own-products?search=&category_id=&limit=`.

Planned (not built in stockwire-rental yet): an availability call for a date or several dates, so
the quantity can be the number free on those dates instead of the device count, for example
`GET /inventory/products/availability?product_ids=1,2,3&dates=2026-11-05,2026-11-06` returning
`{product_id: {date: free_quantity}}`. Stagewire will call it from `search_own_products` and the
catalog drawer's availability filter (`availability.date_range_supported`) once it exists.

### 3.12 3D models (read by Stagewire)

Stockwire's warehouse 3D view lets a product, a category or a product type have a 3D model: one
built into the app (`base_model`, a key such as `speaker` or `flight_case`, drawn from simple
shapes at the item's real size) or an uploaded `.glb` (`file_id`, with `fit` contain/stretch), plus
a `turn` of 0/90/180/270. Stagewire reads them to draw linked gear in its own 3D view (#418):

- `GET /inventory/models` — every assignment (`scope`, `ref`, `base_model`, `file_id`, `fit`, `turn`, and
  `color`: the colour of a built-in model's cloth or lacquer, from the first Stockwire version that has it).
- `GET /inventory/products/{id}` (`category_id`, `product_type`) and `GET /inventory/categories/tree`.
- `GET /storage/files/{id}/download` — the `.glb` bytes.

The closest model wins, as in stockwire-rental `frontend/src/utils/product-models.js`: the
product's own, then its category and the categories above it, then its product type; with none, a
case is a flight case and anything else a box (`box` chosen on purpose stays a box). Stagewire
resolves that in `app/domains/stockwire/models3d.py` and exposes
`GET /api/v1/stockwire/product-models?ids=1,2` (`{enabled, models: {id: model | null}}`) and
`GET /api/v1/stockwire/product-models/files/{file_id}` (only files a model points at; streamed, at
most 8 MB, cached by the browser for good since a Stockwire file id never changes its bytes).
Stockwire answers are cached in Valkey for a minute (models) to five (products, categories).

The built-in shapes come from the npm package `@sj-tech-sweden/3d-models`, which stockwire-rental uses too:
**update it in both** when it gets new ones.
A key Stagewire doesn't know yet is drawn as a box.

## 4. Endpoints Stagewire exposes (for the reverse direction)

stockwire-rental will call these (key from §3.2):

- `POST /api/v1/jobs` — create a Stagewire job (mirror of a stockwire-rental job).
- `GET /api/v1/jobs` / `GET /api/v1/jobs/{id}` — look up / verify the linked job.
- `GET /api/v1/health/ready` — liveness for the integration test.
- A deeplink resolver (§5) that, given a token, returns the in-app route to a job.
- `GET /api/v1/stockwire/deeplink/venues`: the rental venues that are linked to a Stagewire venue,
  as `[{ stockwire_venue_id, name, url }]`, so stockwire-rental can link to them. Called server to
  server with `Authorization: Bearer <link token>` (§5), where the token has
  `scope: "venue-links"` and no `job_id`. Job tokens are refused here, and these tokens there.

## 5. Deeplink / job-linking scheme

- A **link token** is an HMAC-signed payload: `{ src: "stagewire"|"stockwire", job_id, ts, nonce }`
  signed with the **shared secret** (derive from the stored API key or a dedicated integration
  secret). Both sides verify with their copy of the secret.
- Opening a deeplink: the target app validates the token, then redirects to the linked job
  (creating it on first open if "create in other platform" is enabled), and stamps
  `ProductionJob.stockwire_job_id` (Stagewire side) / the reciprocal field (stockwire-rental side).
- Never put the raw API key in the token — only the HMAC.

## 6. Data-model mapping

| Concept | Stagewire | stockwire-rental |
| --- | --- | --- |
| Job | `production_jobs` (`stockwire_job_id` FK) | `jobs` |
| Gear line | local gear list / channel patch `stockwire_asset_id` | `jobs/{id}/requirements` (+ `products`) |
| Customer | n/a (or company) | `customers` |
| Mixer | selected per channel list | `products` with `specs.inputs/outputs` |

## 7. Implementation checklist (for the LLM building stockwire-rental side)

- [ ] Add/confirm `PUT /api/v1/settings/integrations` storing a `stagewire` plugin instance
      (unique plugin name; do not collide with existing `stockwire` integration).
- [ ] Add `GET .../stagewire/{instance_id}/customers` (or extend the existing stockwire one).
- [ ] Add `POST .../{plugin}/test` that probes Stagewire `health/ready` + authenticated endpoint.
- [ ] Ensure `POST /api/v1/jobs/{job_id}/requirements` exists and matches Stagewire's addition item.
- [ ] Add mixer I/O counts to product model + list filter (inputs/outputs).
- [ ] Expose the camera, lens and projector `specs` fields in §3.6 and §3.7 on products (values as numbers).
- [x] Fixture products expose `name`, `manufacturer`, `specs.lt_fixture_type` and `specs.channel_modes` (§3.9). Nothing to add.
- [ ] Expose `specs.connectors` (groups, §3.10) and `specs.power_inlet` on products so imports bring their connectors and power inlet.
- [x] Weight and power are already top-level product fields (`weight_kg`, `power_consumption_watts`), so they are read from there (§3.8). Nothing to add.
- [ ] Document the signed deeplink token scheme (HMAC) and a resolver endpoint.
- [ ] Add an OpenAPI note + a small integration test that pings a mock Stagewire base URL.

## 8. Notes / open questions for the human

- Is there already a `stockwire` integration plugin in stockwire-rental? If so, the new Stagewire
  link must use a distinct plugin key (e.g. `stagewire`) to avoid clobbering it.
- Which stockwire-rental role/scope should the API key Stagewire receives have (so it can only
  read catalog + write requirements for its own workspace)?
- `cam_max_distance_m` is treated as a recommendation, not a hard limit. Confirm that is right for Stockwire's data.
- Confirm the projector field names in §3.7 or give the names you use, so Stagewire can read them.
- Confirm whether `jobs/{id}/requirements` is per-job and whether it auto-creates the rental
  booking or just records the need.
