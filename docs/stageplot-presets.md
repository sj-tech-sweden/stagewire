# Stageplot presets

Issue #241. A built-in catalogue of instrument, furniture and technical stageplot items with
distinct line-art icons, so a crew can read a plot at a glance on a tablet, on paper and at any
zoom.

## Preset vs instance

A **preset** (`web/src/utils/stagePlotPresets.js`) is a reusable definition only:

| field | meaning |
|---|---|
| `id` | stable key, also the icon id |
| `category` | one of 6 categories + `generic`, each with an accent colour |
| `labelKey` | i18n key (`stagePlot.presets.*`, en + sv) |
| `icon` | one 24×24 SVG path string from `stagePlotIcons.js` |
| `w`, `h` | default footprint in cm (risers/grand pianos are much larger than mics) |
| `rotation`, `directional` | default facing; directional items draw a front chevron |

A **placed item** is a graph `plot_element` node (or a plain device on a venue base rig) whose
free-form `attributes` hold the *instance* fields:

| attribute | meaning |
|---|---|
| `preset_id` | which preset; absent on every plot saved before this feature |
| `label` | per-item label (existing field; `node.name` mirrors it) |
| `color` | per-item colour override, else the legacy colour, else the category colour |
| `scale` | multiplier; written as `width_cm`/`height_cm` too, because `boxFor` reads those |
| `stack_order` | visual z-order (see below) |
| `directional` | cached front indicator for the printed plan |
| `element_type` | kept for backward compatibility; a new preset item uses the preset id |

Editing an item changes only its own attributes. The catalogue is a module-level constant and is
never written to. No Alembic migration is needed: `GraphDevice.attributes` is JSON/JSONB. The new
keys do have to appear in four whitelists, or they are silently dropped:
`web/src/utils/graphLegacy.js` (`NODE_ATTRIBUTES`, `elementFromNode`),
`api/app/domains/graph/plot_native.py` (`ELEMENT_FIELDS`, `DEFAULTS`) and
`api/app/domains/audio/schemas.py` (`StagePlotElementBase`).

## Icons

`web/src/utils/stagePlotIcons.js` holds one SVG path per preset, all in a `0 0 24 24` viewBox,
stroked with `currentColor` (no fills, no external references). Local strings, not an icon CDN, so
they work offline. Three renderers consume the same string:

- `StagePlotIcon.vue` — inline `<svg>` in the picker (and anywhere else in the DOM).
- `WorkspaceCanvas.vue` — `Konva.Path` with `strokeScaleEnabled: false`, scaled into the box's
  upper 72%, leaving the bottom quarter for the label.
- `api/app/domains/reports/render.py` — cannot draw the path itself, but uses the item's category
  colour and draws the same front chevron, so the printed plan keeps the colour coding and facing.

`stagePlotIcon(id)` falls back to the neutral generic node for an unknown id.

## Backward compatibility and auto-guessing

`resolveStagePlotItem(node, legacyColor, deviceHint)` is read-only. Priority:

1. `preset_id` that names a known preset → that preset, plus the stored overrides.
2. no/unknown `preset_id` → `guessPresetId()` from the linked device's kind/name (`deviceHint`,
   built from `link` edges in each page), then `element_type`, `node.name`, `label`.
3. nothing matches → `generic_item`.

A legacy item's `element_type` is **never rewritten**, because the acoustic model, cable routing
and the PDF coverage wedges key on it. Its colour stays `objectColor(element_type)` when known, or
the domain fill it had before presets when the type is outside the old catalogue. It also never
gains a front chevron: `directional` is only inherited from an explicit preset, so the canvas and
the printed plan agree. Old plots keep their data and colours and simply gain a guessed icon.

## Stacking (visual z-order only)

The user asked to place e.g. a laptop "on" a desk without containment: items keep independent
positions, and `stack_order` decides which draws in front. `WorkspaceCanvas.orderedDevices` is a
stable sort, so all legacy items (`stack_order` 0) keep their original order. New items get
`max + 1`. `DeviceInspector` (job items) and the venue base rig's own inline inspector both offer
bring-to-front/send-to-back buttons, a numeric field and the preset/colour/scale overrides — the
venue panel needs its own editor because its items are plain device nodes, not `plot_element`s.

## Realtime

No new event type. Every item change goes through the existing `graph.device.upsert`, whose payload
is the whole device including `attributes`; `applyGraphEvent` replaces by id, so preset, colour,
scale and stack order propagate live to every client for free (AGENTS.md §11).

## Tests

- `web/e2e/unit/stagePlotPresets.spec.ts` — catalogue completeness, icon shape, guessing,
  overrides, unknown/legacy fallback.
- `web/e2e/unit/stageplot.spec.ts` — the read/write whitelists round-trip the new fields.
- `web/e2e/stageplot-presets.spec.ts` — grouped picker, placed instance, scale override, z-order
  control, legacy plot still renders.
- `api/tests/test_graph_elements.py` — create/patch/read round-trip and neutral defaults.
