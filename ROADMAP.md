# Features

- [x] Add outputs to channellists
- [x] Stage plot finished (device-driven): mandatory device linking on patch points & outputs, device-level Stockwire products, cables routed on the plot with cableways + length list (CSV export), uploaded element images shown on both the main and mini plot, patch-sheet rendering.
- [x] Add wiremaps with easy ways to follow a wire
- [x] Add a way to export console patch and naming and such to a console using different kinds of plugins for each mixer and a additional csv/excel default plugin.
  - We want to start with files for Allen & Heath QU, CQ and GLD after the generic.
- [x] Add generic PDF reports with registry-seeded English and Swedish templates for the audio job summary, channel list, and stage plot. Admins can edit/duplicate templates in a freeform drag-and-resize WYSIWYG editor, insert registered data fields/tables, preview PDFs, and upload/calibrate PDF letterheads. Future report definitions must provide complete English and Swedish names, descriptions, fields, tables, and default content in `api/app/domains/reports/registry.py`; both language defaults are seeded at startup.
- [x] Truncate notes with a readmore toggle if more than two rows
- [x] Stockwire integration both for adding products to a job from selecting a microphone with/without stand, DI and so on. But also to select the mixer and get the correct number of inputs and busses, it should also be possible to suggest a mixer based on a channellist with a certain number of inputs and outputs.
  - The stockwire integration should also make it possible to deeplink both from stagewire to stockwire and stockwire to stagewire and create a job in the other platfrom after it is created in one.
- [x] Make it mobilefriendly with cards instead of table rows on phones and moving the list of channellists and such so that it also works on phones.
- [x] Video suite: inputs and outputs with patch chains, ports per step, splits and passthroughs, per-device patch sheets and signal flow.
- [x] Cameras and lenses: sensor width from aspect ratio and diagonal (with presets), focal range, camera coverage with range or chosen focal length, recommended maximum distance.
- [x] Projectors and screens: throw ratio and aspect, projector cone with screen fit or wall projection, projectors fed from output chains.
- [x] Stage plot reports and the report layout preview draw cables, cableways, audience, speaker, camera and projector coverage the same way as the plot.
- [ ] Pixel map and LED wall for the video suite.
- [ ] Stockwire fields for projectors (`proj_throw_ratio_min/max`, `proj_aspect_ratio`), pending agreement in `docs/stockwire-integration-spec.md` §3.7.
- [x] Lighting fixture patch: universe, address, fixture type, mode, footprint, location, gel, purpose; DMX overlap and channel 512 checks; CSV and MVR import; device weight and power, with Stockwire values.
- [x] Lighting fixtures on the stage plot and in a registry-seeded fixture patch PDF (EN/SV).
- [x] Rigging and power (Phase 3b), shared with sound and video: trusses with weight capacity, a power tree (source, distros, breakouts) with connector checks, phase balance and status, on a Rigging & power tab.
- [x] Venue power outlets saved on the venue; a power source can be tied to one.
- [x] DMX cables drawn on the stage plot, following their fixtures; venue power outlets drawn as draggable points.
- [x] The power tree drawn on the stage plot.
- [x] Rigging drawn on the stage plot itself (truss positions and hung loads).
- [x] Stockwire fixture products: name, maker, channel modes and weight become a fixture type (spec §3.9).
- [x] DMX chains per universe: a signal-flow editor on the Lights tab builds each universe's tree of steps (source → fixtures/devices, with branching) on top of the existing API.
- [x] Lighting network check through Link (read-only): Art-Net nodes, and per universe who sends it, slot count and conflicts, compared with the patch.
- [x] RDM patch check through Link (read-only): fixture address, mode and footprint read by RDM, compared with the patch by exact address.
- [x] Set one RDM device's DMX address to its fixture's patch address (picked and confirmed per device, read back).
- [x] Identify a fixture through Link: flash its mode's identify channel over sACN at priority 200 while repeating the console (editors only, on/off switch, auto stop).
- [x] Lamp check: mark each fixture OK or faulty with a note, live for the whole job; send faulty units to Stockwire as defect reports (#398). Lamp/device hours and status messages from RDM (Link protocol 38).
- [x] Live DMX monitor through Link: up to 4 universes, changed channels only, fixtures outlined, sources and fights shown; stops when nobody watches (Link protocol 39, #399).
- [x] Patch export for the lighting console: MVR for grandMA3, and a QLC+ 5 workspace (small and medium gigs). See [docs/lighting-console-export.md](docs/lighting-console-export.md).

# Test suite: merge candidates (2026-12-11)

Found by comparing the code of every e2e test (4-token shingles; flagged when one test's code is
mostly contained in another's, in the same file). Unit tests under `e2e/unit/` are left alone: they
run in milliseconds.

Merged (each now one test that walks through the variations, with a comment listing them):
bus-notes toolbar (3 → 1), power inlet passive/powered (2 → 1), Wireless Workbench name match /
manual map (2 → 1), video bulk add inputs/outputs (2 → 1) and the switcher dialog check folded into
"setting a manual switcher", console manual form short window / phone (2 → 1), FreeShow binding from
a template / a new device (2 → 1), share link / token rejection (2 → 1), phone device-list buttons
(3 → 1), event date picker (2 → 1, also fixing its timezone check), audience corners typed /
calculated (2 → 1), canvas rulers folded into the hand-tool test (2 → 1), talkback presets (3 → 1),
console bus budget / roles / bulk add / overflow (3 → 1), mixer device / mixer ports (2 → 1).

Looked at and kept apart on purpose:
- `mic-plan.spec.ts`: most flagged pairs only share the seed and FakeLink setup, not behaviour. The
  "Link without Ontime support" / "fetch never answered" pair needs two Links with different
  capabilities, so a merged test would be harder to read than the two.
- `outlet-preset.spec.ts`: venue base rig vs job workspace are different pages and code paths.
- `console.spec.ts` stereo / LCR bus patching: different bus modes with their own rules.

# Stability and usability backlog (app review, 2026-12-11)

To do after the show-day fixes (live-sync resync and offline badge, crew view in light mode, safe job creation). Items marked *seen* were reproduced in a running app; the others come from reading the code.

## Stability

- [x] Actions that fail silently show an error instead (the graph store does not report errors itself):
  - network patch: connect, join a Dante network, remove a link (`NetworkPatchPanel.vue` `addToNetwork`, `connectDirect`, `removeLink`);
  - adding catalog items and presets on the venue base rig (`VenueBaseRigPage.vue` `venueAddCatalog`, `venueAddPreset`);
  - loading the base-rig page: a missing or deleted venue gives a blank page with no message (`VenueBaseRigPage.vue` `load`);
  - deleting a user in Settings (`SettingsPage.vue` `deleteUser`), which also uses the browser's own `confirm()` instead of a Quasar dialog.
- [x] A global error handler (`app.config.errorHandler` and `unhandledrejection`) that shows a message for anything that slips through.
- [x] Dialog save/create buttons get a busy state and ignore a second press, as the new-job dialog now does (59 create/save/add buttons have no `:loading`/`:disable`; many "add another" buttons are fine as they are).
- [x] Realtime gaps (AGENTS.md rule 11):
  - venue power groups publish nothing on create, update or delete (Power panel, rigging editor and jobs all read them);
  - saving a video streaming profile publishes nothing;
  - deleting a job or a venue publishes nothing, so someone with it open keeps editing until their writes fail with 404.
- [x] Rapid edits of one field lose all but the first: two quick taps on rotate-left sent both PATCHes with the same `expected_revision`, and the second was taken for another editor's change. The graph store now queues writes per entity (`queueWrite` in `stores/graph.js`).
- [x] Deleting a video streaming profile left the profile in place (only its key was removed); fixed with the realtime work.

## Phone usability

- [x] The venue base-rig page is 808 px wide on a 390 px phone (*seen*): the header pushes Redo off screen and the toolbar rows (Gear search, Standing waves, Duplicate) are cut off instead of wrapping. Cause: Quasar's `.column` wraps, so the page column grew to the header's one-line width; the page is now `column no-wrap`.
- [x] On the job stage plot, the ~20 tool buttons wrap into seven rows on a phone (*seen*), leaving the plot about a third of the screen; a "Tools" menu on phones would win most of it back. Done as a "More tools" toggle on the job and the venue base rig.
- [x] The workspace header is titled "Workspace" with the job name as the subtitle; the job name would be the more useful title.

## Minor

- [x] Translation keys used in the code but missing: `workspace.notes`, `common.close`, `reports.letterheadDeleted` (the UI shows the raw key). Swedish strings missing: `jobs.venueHint`, `stockwire.notConfigured`, `venues.createNew`. `e2e/unit/i18nKeys.spec.ts` now checks every literal key in both languages.
- [x] The 404 page logs "QPage needs to be a deep child of QLayout" and its text is hard-coded English.
- [x] `POST /jobs` silently ignores `venue_id` (the app links the venue in a second request); accept it or reject unknown fields. Accepted: the job is created already linked (and seeded from the base rig) in one request.
- [x] `/env-config.js` returns 404 in dev (only generated in the Docker image): console noise only.
- [x] `e2e/jobs.spec.ts` "the event date and time are chosen together in one picker popup" expects `14:30` in the stored UTC time, so it only passes on a machine in UTC (it fails locally in Sweden, passes in CI); compare in local time instead.
