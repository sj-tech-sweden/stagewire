# Roofs and floors: the venue's 3D surfaces (#269)

A venue's roofs and floors are **surfaces**: flat regions given by a polygon on the venue grid and
one height per corner. This is the 3D data model the section editor, the acoustics and the later 3D
viewer build on. Phase 1 (this page) is the model and the API. The web editor, level selector and
acoustics come in later phases (see the issue).

Code: `api/app/domains/audio/surfaces.py`. Tests: `api/tests/test_surfaces.py`.

## The model

```jsonc
{
  "id": "balcony",
  "kind": "floor",              // "floor" or "roof" (walls come later)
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

These are pure functions, for the later phases:

- `levels_at(surfaces, x, y)`: the floors you can stand on there, lowest first. A floor under a
  `solid_below` floor is left out.
- `floor_height_at(surfaces, x, y, level=None)`: that level's height there, or the lowest standable
  floor's when no level is given.
- `roof_height_at(surfaces, x, y)`: the lowest roof over the point, or `None` when none is known.
- `placeable_at(surfaces, x, y, level)`: gear can stand on that level there. It can go under a
  balcony, but not under an installed deck.
