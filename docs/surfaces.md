# Roofs and floors: the venue's 3D surfaces (#269)

A venue's roofs and floors are **surfaces**: flat regions given by a polygon on the venue grid and
one height per corner. This is the 3D data model the section editor, the acoustics and the 3D
viewer build on. All four phases are done: the model and the API (this section), editing them
(phase 2), acoustics (phase 3) and placement in 3D with the 3D view (phase 4), each below.

Code: `api/app/domains/audio/surfaces.py`. Tests: `api/tests/test_surfaces.py`.

## The model

```jsonc
{
  "id": "balcony",
  "kind": "floor",              // "floor" or "roof" (walls are derived from the outline, view only)
  "name": "Balcony",
  "polygon": [[0, 2000], [2000, 2000], [2000, 3000], [0, 3000]],   // venue cm
  "heights_cm": [350, 350, 350, 350],                             // one per corner
  "material": "carpet",         // a preset key, or "custom"
  "absorption": 0.3,            // filled from the material when left out
  "solid_below": false
}
```

- **Coordinates** are venue cm with the origin at the venue's top-left corner, like
  `audience_polygon`. Gear on the plot is stage-relative, so add `stage_x_cm` / `stage_y_cm`
  before you ask a height question about it.
- **Planar:** the corners must fit one plane (within 1 cm). A surface can slope, as a raked floor or
  a roof pitch does, but it can't twist. A gable roof is two roof surfaces.
- **Floors are levels.** A floor's id is its level id; the ground floor is `ground`.
  `solid_below` marks a floor whose underside can't be reached, such as an installed stage deck.
  A balcony leaves it off, so the floor below stays usable.
- **Materials:** `GET /api/v1/surface-materials` lists the presets (key, mid-band absorption
  coefficient, and the kinds they're offered for). Picking one sets the coefficient; a coefficient
  that differs from the material's turns the material into `custom`.

## Where they're stored

- `venues.surfaces` and the job's snapshot `production_jobs.venue_surfaces`, both JSON with a
  default of `[]`. The job copies the venue's on assign and on "Update jobs". A job may then edit
  its own copy (`PATCH /jobs/{id}` with `venue_surfaces`), as with its other `venue_*` fields.
- Edits reach other clients through the existing `venue.update` / `job.update` events, which carry
  the whole read model.

## Derived until drawn

An empty list means nothing has been drawn yet. The surfaces are then **derived** from the flat
fields today's UI edits, so old venues read as before:

| Derived surface | From |
|---|---|
| `ground` floor, height 0 | the custom footprint polygon, else the frame's rectangle |
| `roof` (flat) | `ceiling_height_cm`; none while that is 0 (unknown) |
| `deck` floor, `solid_below` | the stage outline at `stage_deck_height_cm`; none while that is 0 |

Arena and amphitheatre footprints, and non-custom stage shapes, use their bounding rectangle.

Once surfaces are stored they're the source, and the flat fields are left untouched. Sending
`"surfaces": null` (or `[]`) goes back to derived.

**Stairs are never stored as surfaces.** Each `stage_stairs` entry always becomes a sloped floor
(`stair:<id>`, `solid_below`). It slopes from the floor at its bottom edge up to the deck it leads
onto, falling back to `stage_deck_height_cm`.

The read models (`VenueRead`, `ProductionJobRead`) carry `effective_surfaces`: the stored or
derived surfaces plus the stairs, each with `derived: true|false`. Read this field; `surfaces` is
only what's stored.

## Rules on write (422 otherwise)

- Each polygon has 3 to 100 corners, one height per corner, a real area, and no crossing edges.
- A venue has at most 30 surfaces. Ids are unique and may not start with `stair:`.
- Roofs never overlap each other. Touching along an edge is fine.
- Floors may overlap only when one is above the other by at least 1 cm across the whole overlap
  (a deck or balcony over the ground). Floors that cross each other are refused.
- A floor is below every roof it overlaps, by at least 1 cm.

The overlap test splits each outline into convex pieces and clips them pairwise (Sutherland-Hodgman).
A height difference between two planes is affine, so it only needs checking at the corners of the
overlap pieces. The limits keep the worst case to a few seconds per request.

## Height queries

These are pure functions, used by the editor, the acoustics and the 3D view:

- `levels_at(surfaces, x, y)`: the floors you can stand on there, lowest first. A floor under a
  `solid_below` floor is left out.
- `floor_height_at(surfaces, x, y, level=None)`: that level's height there, or the lowest standable
  floor's when no level is given.
- `roof_height_at(surfaces, x, y)`: the lowest roof over the point, or `None` when none is known.
- `placeable_at(surfaces, x, y, level)`: gear can stand on that level there. It can go under a
  balcony, but not under an installed deck.

## Editing them (phase 2)

The surfaces are edited in the venue dialog (Venues page). A job has no geometry editor of its own; it gets the venue's surfaces through the snapshot.

- **Roofs and floors panel** (`web/src/components/VenueSurfacesPanel.vue`). While nothing is stored, the panel shows the derived surfaces as chips. **Edit roofs and floors** turns them into a stored list. The ids stay `ground`, `deck` and `roof`, so items already on the deck keep their level.
  - Each row has a name, a height (the height at the middle for a sloped surface, which moves the whole plane), a material, an absorption value when the material is custom, and "Nothing under it" (`solid_below`) for floors.
  - **Back to automatic** clears the list, and the venue is derived again.
- **Presets** (`web/src/utils/surfaces.js`):
  - single slope roof;
  - gable roof (two pitches meeting at the middle);
  - raked seating (cuts the ground floor where the rake starts, because floors may not cross);
  - balcony along the back wall;
  - installed stage deck.

  Roof presets replace the roofs already there, since roofs may not overlap.
- **Plan view** (`VenueGeometryCanvas`): every surface is outlined.
  - **Zoom and pan.** The mouse wheel or a two-finger pinch zooms about the pointer. Dragging empty space pans; a tap still places a corner. The + / − / fit buttons are in the corner, and fit shows the whole venue again.
  - **Editing an existing outline.** Tap a roof or floor's edge to select it. While the venue is still automatic, this first turns its derived surfaces into stored ones, with the same ids. Its corners drag, a double-click removes one, and the "+" in the middle of each edge drags out a new corner. The same "+" handles appear on a drawn footprint or stage.
  - **Draw footprint / Draw stage** start from an empty outline, so your first click is the first corner. Click Draw again to finish; with fewer than 3 corners the previous shape comes back.
  - The selected stored surface gets corner handles. Dragging a corner moves it, and its height follows the surface's plane. A double-click removes the corner.
  - **Draw a floor / roof** adds corners one click at a time. The dialog won't save an outline with fewer than 3 corners.
- **Corners by number:** the pin button on a surface row opens the corner dialog the footprint and stage use (venue cm, each edge's length shown). The surface keeps its plane, so the heights follow.
- **Drawing aids** (footprint, stage and surfaces alike; `VenueGeometryCanvas`, `utils/surfaces.js`):
  - **Snapping.** A corner drawn or dragged within about 12 px of another outline's corner lands exactly on it; near an edge it lands on the edge. It also lines up with the neighbouring corners' x or y, so walls come out straight. Anything else rounds to 10 cm.
  - **Length and angle.** While drawing, a dashed preview shows the next wall with its length and angle. With a **wall length** set, the next corner lands exactly that far from the last one, turned towards the pointer (snapping to 15° steps when within 4°). With an **angle** too (0° right, 90° down, clockwise), **Add corner** places it from the numbers alone.
  - While drawing, the resize and corner handles of the other shapes let clicks through, so a venue's outer corners can be clicked.
- **Section view** (`SurfaceSectionCanvas`): a cut across the width or along the depth, set by the slider. Every surface is drawn as its profile, at the same scale both ways.
  - The selected surface has three handles. An end handle tilts the plane along the cut (the other end stays put, and the slope across the cut is kept). The middle handle raises or lowers the whole surface.
  - Heights are always recomputed from a plane, so an edit can't make a surface non-planar.

The web module re-implements the API's derivation and height queries so the dialog updates live while the fields change. `e2e/unit/surfaces.spec.ts` checks the shared cases against the same numbers as `api/tests/test_surfaces.py`.

## Levels on the plot

Each item on the plot (a graph device) has `canvas_level`: the id of the floor it stands on.
- `NULL` means auto: the lowest floor that can be stood on at the item's spot. That is the deck on stage and the ground elsewhere.
- A stored level that isn't at the spot also reads as auto.
- The spot is the centre of the item's box (`venueSpotOf` in `web/src/utils/workspace/core.js`).
- The level is copied with the canvas position when a venue's base rig is cloned onto a job.

How the plot uses it:
- **Level picker:** shown in the canvas tools of the job workspace and the venue base rig when there is more than one level. It has **All levels** plus each floor (stairs aren't levels). Items on other levels are ghosted: they can be tapped, but not dragged. With a level picked, its floor is outlined, and the parts of it under a solid floor are shaded.
- **Dropping an item:** if the drop takes an item off its explicit level, it goes back to auto. That covers a balcony speaker dragged past the balcony edge, and ground gear dragged under the deck (which auto puts on the deck). Gear can be placed under a balcony, but never under an installed deck.
- **Inspector:** a **Level** picker lists the floors that can be stood on at the item's spot, plus Auto. It shows when there is more than one (for example under a balcony).

## Acoustics (phase 3)

- **Heights.** A speaker stands `mount_height_cm` above the floor of its own level (its `canvas_level`, or the lowest floor at its spot). A listener stands `ear_cm` above the floor of the level the map is drawn for.
- **Level map per level.** `GET …/coverage-level?level=<floor id>` draws the map on that floor only: cells off it are `null` and left out of the statistics. Without `level`, each cell uses the lowest floor one can stand on there, so the deck on stage and the ground elsewhere. The web follows the canvas level picker.
- **Reflections.** With `&reflections=true`, the map adds first-order image sources off every roof and floor. Each one is lowered by the surface's absorption and counts only where the reflection point lies inside the surface's outline. Higher orders and blocked paths are not modelled. It's a per-browser toggle in the acoustics dialog. See `api/app/domains/audio/acoustic_field.py`.
- **Walls.**
  - The walls stand on the footprint's outline (the same outline the derived ground floor and the 3D view use), from the lowest floor up to the roof over each point, so a gable wall is taller in the middle. They are not drawn.
  - A venue stores whether it has walls at all (`has_walls`; false = open air) and one material per side (`wall_sides`, an entry per outline edge in outline order, with the same presets as roofs and floors plus brick and heavy curtain; a missing entry is plaster). A job keeps a snapshot of both (`venue_has_walls`, `venue_wall_sides`), like its surfaces. They are edited in the venue dialog under "Walls", where each side is named by where it stands on the plan.
  - Editing the outline keeps the entries by position: a side whose edge moved keeps its material, a removed corner drops the last one.
  - With reflections on, each wall mirrors every speaker in its vertical plane, lowered by its absorption. The reflection counts only where the reflection point is on that edge and between the wall's bottom and top there. The map's `walls` says how many walls took part.
  - The room modes already treat the outline as a rigid wall, and absorption does not move a mode, so they are unchanged (also for an open-air venue).
  - The 3D view starts with its walls toggle off for an open-air venue.
- **Room modes.**
  - A box room uses the exact formula. That means nothing drawn with a rectangular footprint (as before), or one flat floor under one flat roof over the same rectangle.
  - Any other room is solved numerically on a voxel grid of its air (rigid walls). This runs in a child process of the API, one at a time, and is cached in Valkey by its geometry. Absorption is not part of the key, so a new material reuses the result.
  - While it runs, the answer is `status: computing`. Afterwards, every job or venue that asked gets an `acoustics.ready` event and reloads.
  - Numerical modes have ids `n1`, `n2`, … and no index or kind. The solve finds the 150 lowest; the list says how far up it is complete.
  - Without Valkey, or when it doesn't answer, the room falls back to the box approximation.
  - See `api/app/domains/audio/mode_solver.py` and `mode_cache.py`.
- **Limits against the roof.**
  - The inspector warns when a speaker's mount height reaches above the roof over it.
  - The rigging summary adds `warnings` for a point trimmed above the roof over the items hung on it. Trim is measured from the floor there, and each point gets a `headroom_cm`. See `api/app/domains/rigging/headroom.py`.

## Placement in 3D and the 3D view (phase 4)

Every object on the plan (gear and plot elements) now has a full place in 3D. The yaw is the
existing `canvas_rotation` and the floor is `canvas_level`. Four columns on `graph_devices` add the
rest (see `api/app/domains/graph/placement.py` and its web twin `web/src/utils/placement.js`):

| column | meaning | empty / default |
|---|---|---|
| `canvas_elevation_cm` | the object's **bottom** above the floor of its level | the type's default: a speaker at the old 2 m centre height, everything else on the floor |
| `size_z_cm` | its own vertical size | per type (main 60 cm, column 150 cm, person 175 cm, ...; 50 cm otherwise) |
| `canvas_pitch` | degrees, + tips the front down, ±90 | 0 |
| `canvas_roll` | degrees, + turns the right side down, ±180 (90 = on its side) | 0 |

The angles apply after the yaw, in yaw → pitch → roll order.

- The speakers' old `tilt_deg` / `mount_height_cm` attributes moved into these columns (migration
  `p1l2a3c4e5d6`, and on every write through a `before_flush` hook, so an older client still
  works). The plot-element API keeps both names: `tilt_deg` is the pitch, `mount_height_cm` the
  cabinet's centre (bottom + half its height, 0 when the elevation is unset).
- Acoustics: roll turns a speaker's dispersion, so a 90 × 40° cabinet on its side covers 40°
  across and 90° up and down. A speaker on its side, pitched up, makes a monitor.
- The inspector's placement fields edit all four. The roof warning now applies to any object whose
  top (elevation + own height) is above the roof over it.
- The **3D view** (toolbar "3D view" on the workspace plot and the venue base rig) is read only. It
  shows floors, translucent roofs (can be toggled off), and each object as a box of its real size,
  turned by yaw / pitch / roll, with an arrow out of its front and a line down to its floor when it
  is raised. It follows realtime edits. three.js is loaded only when the view is opened.

### Footprint depth and Stockwire heights

- The plan footprint's front-to-back size was the attribute `height_cm`, which read like the
  vertical height. It is `depth_cm` now (migration `d1e2p3t4h5c6`). An incoming `height_cm` is
  still accepted everywhere (graph attributes, the plot-element and audio-device APIs) and moved
  into `depth_cm` on save. The plot-element API reports both names.
- A projection screen is the exception: the plan draws it as a thin strip, and its `height_cm` was
  the picture height. That moves to `size_z_cm`, and the projector throw check reads the picture
  height from there (unset = limited by the screen's width).
- Stockwire's product height fills a device's `size_z_cm` (own height) by the same rule as width,
  depth, weight and power: product import sets it, and "Update from Stockwire" fills it only
  where it is empty. The device dialog shows it next to width and depth.

### Walls, camera views and projector throws in 3D

- **Walls** are derived, never stored: the venue's outline (its custom footprint, else the venue
  rectangle) is extruded from the lowest floor up to the roof above each 1 m piece, so a gable
  wall follows a sloped roof (`wallQuads` in `web/src/utils/scene3d.js`). They face inwards and
  only their front is drawn, so the near walls drop away as you orbit. A "Walls" toggle hides
  them, and hidden walls are not hit by cameras or projectors (an open-air site has none).
- **Cameras and projectors** on the plot get their frustum cast at the scene from the middle of the
  box's front face. The outline is drawn where the picture lands on floors, walls, roofs and
  other objects. A side list (under the scene on a phone) gives the distance, what the centre lands on,
  the frame or image size there, and warnings: a camera further than its lens's `max_distance_m`,
  or a projector on a screen that its throw range cannot fill or fit (`fitStatus`). Each can be
  **looked through**: the scene from its lens, letterboxed at its own aspect (16:9 for a camera,
  `image_aspect_ratio` for a projector).
- A camera's numbers are the job's `/camera-specs` (camera, linked lens and their Stockwire
  products merged); a projector's are its linked device's `throw_ratio_min` / `_max` /
  `image_aspect_ratio`. When something is missing, the 3D list and the inspector say what (or that
  no device is linked) instead of drawing nothing. Venues have no camera specs, so the base rig's
  3D view has walls but no views.
- **Aiming in 3D**: "Aim" on a view (or a tap on the camera / projector in the scene) opens a compact
  panel with yaw, pitch, roll, height above the floor and the lens: a camera's focal length (the
  element's `focal_mm`), a projector's zoom (the element's `throw_ratio`, within the device's
  range; unset = the widest) and lens shift (the element's `lens_shift_v_pct` / `lens_shift_h_pct`,
  % of the image height / width, within the device's range). Sliders preview live and save on
  release through the graph store, so co-editors see the change like any plan edit.
- **Spill**: a projector whose image edge lands on more than one thing (the screen and the wall
  behind it, a wall and the roof) or partly on nothing within 100 m gets a warning naming them.
- **Lens shift and keystone**: what the lens can do is on the projector device
  (`lens_shift_v_max_pct`, `lens_shift_h_max_pct`, `keystone_v_max_deg`, `keystone_h_max_deg`;
  0 = none); how this one is set is on the plot item. Shift slides the image without tilting it.
  Keystone is not set by hand: when the image lands on one flat face, `web/src/utils/keystone.js`
  works out the correction needed (the angle between the lens and the face, vertical and
  horizontal), draws the corrected image (the largest upright rectangle of its shape inside the
  keystone, in yellow) and says what share of the pixels is left. Needing more than the projector
  can correct is a warning.
- The image shape (`image_aspect_ratio`, width ÷ height) is entered as 16:9, 16:10, 4:3, ... or
  typed as W:H; it is not the throw ratio (throw distance ÷ image width).
- **Presets** (`web/src/utils/opticsPresets.js`): typical PTZ, broadcast, camcorder, cinema and
  full-frame cameras, and projector throw classes from ultra short to very long (with typical
  shift and keystone ranges). They can be
  loaded in the device dialog and in the inspector's optics section of a plot camera / projector,
  which writes to the linked device. They are typical values; the product's own specs are better
  when known.
