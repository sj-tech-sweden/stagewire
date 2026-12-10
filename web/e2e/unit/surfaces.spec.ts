import { test, expect } from '@playwright/test';
import {
  cutSpans,
  derivedSurfaces,
  effectiveSurfaces,
  forSave,
  hasRoof,
  headroomAt,
  heightOn,
  itemLevel,
  levelAfterMove,
  levelChoices,
  levelsAt,
  moveCorner,
  placeable,
  planeOf,
  presetBalcony,
  presetDeck,
  presetGable,
  presetRake,
  raise,
  roofHeightAt,
  sectionProfile,
  sourceOf,
  storedFromDerived,
  tiltAlongCut,
} from '../../src/utils/surfaces';

const rect = (x: number, y: number, w: number, h: number) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
const surf = (id: string, kind: string, polygon: number[][], z: number | number[], extra = {}) => ({
  id,
  kind,
  name: id,
  polygon,
  heights_cm: Array.isArray(z) ? z : polygon.map(() => z),
  material: 'concrete',
  solid_below: false,
  ...extra,
});
const venue = (fields = {}) => ({
  surfaces: [],
  footprint_shape: 'rectangular',
  footprint_polygon: [],
  venue_width_cm: 2000,
  venue_height_cm: 3000,
  stage_shape: 'proscenium',
  stage_polygon: [],
  stage_x_cm: 500,
  stage_y_cm: 100,
  stage_width_cm: 1000,
  stage_height_cm: 600,
  stage_deck_height_cm: 0,
  ceiling_height_cm: 0,
  stage_stairs: [],
  ...fields,
});

const ground = surf('ground', 'floor', rect(0, 0, 2000, 3000), 0);
const deck = surf('deck', 'floor', rect(500, 100, 1000, 600), 100, { solid_below: true });
const balcony = surf('balcony', 'floor', rect(0, 2000, 2000, 1000), 350);

test('a plane is fitted through the corners and gives the height anywhere on it', () => {
  const rake = surf('rake', 'floor', rect(0, 0, 1000, 1000), [0, 0, 100, 100]);
  const p = planeOf(rake.polygon, rake.heights_cm);
  expect(p.a).toBeCloseTo(0);
  expect(p.b).toBeCloseTo(0.1);
  expect(heightOn(rake, 500, 500)).toBeCloseTo(50);
});

test('gear can stand under a balcony but not under the deck, as in the API', () => {
  const all = [ground, deck, balcony];
  expect(levelsAt(all, 800, 300).map((l) => l.id)).toEqual(['deck']);
  expect(levelsAt(all, 800, 2500).map((l) => l.id)).toEqual(['ground', 'balcony']);
  expect(placeable(all, 800, 300, 'ground')).toBe(false);
  expect(placeable(all, 800, 2500, 'ground')).toBe(true);
  // the deck edge counts as on the deck
  expect(placeable(all, 500, 300, 'deck')).toBe(true);
});

test('an item on auto stands on the lowest standable floor, and a move off its floor resets it', () => {
  const all = [ground, deck, balcony];
  expect(itemLevel(all, 800, 300, null)).toBe('deck');
  expect(itemLevel(all, 800, 2500, null)).toBe('ground');
  expect(itemLevel(all, 800, 2500, 'balcony')).toBe('balcony');
  // a stored level that is not at the spot reads as auto
  expect(itemLevel(all, 800, 1500, 'balcony')).toBe('ground');
  expect(levelAfterMove(all, 800, 2600, 'balcony')).toBeUndefined(); // still on the balcony
  expect(levelAfterMove(all, 800, 1500, 'balcony')).toBeNull(); // off it: auto
  expect(levelAfterMove(all, 800, 300, 'ground')).toBeNull(); // shut under the deck
  expect(levelAfterMove(all, 800, 300, null)).toBeUndefined();
  // the selector lists levels lowest first and leaves the stairs out
  const stair = surf('stair:1', 'floor', rect(900, 700, 200, 150), [100, 100, 0, 0], { solid_below: true });
  expect(levelChoices([balcony, deck, ground, stair]).map((l) => l.id)).toEqual(['ground', 'deck', 'balcony']);
});

test('the derived surfaces match the API: ground, deck, roof and a sloped stair', () => {
  const stairs = [{ id: 's1', x: 400, y: 600, w: 200, h: 150, steps: 3, dir: 'front' }];
  const src = sourceOf(venue({ ceiling_height_cm: 800, stage_deck_height_cm: 120, stage_stairs: stairs }));
  const found = Object.fromEntries(effectiveSurfaces(src).map((s) => [s.id, s]));
  expect(Object.keys(found).sort()).toEqual(['deck', 'ground', 'roof', 'stair:s1']);
  expect(found.deck.polygon).toEqual(rect(500, 100, 1000, 600));
  expect(found['stair:s1'].polygon).toEqual(rect(900, 700, 200, 150));
  expect(found['stair:s1'].heights_cm).toEqual([120, 120, 0, 0]);
  expect(roofHeightAt(Object.values(found), 100, 100)).toBe(800);
  // a job snapshot reads the venue_* fields
  const job = sourceOf({ venue_width_cm: 2000, venue_height_cm: 3000, venue_ceiling_height_cm: 500 }, true);
  expect(derivedSurfaces(job).map((s) => s.id)).toEqual(['ground', 'roof']);
  // starting to edit keeps the ids, so items on the deck keep their level
  expect(storedFromDerived(src).map((s) => s.id)).toEqual(['ground', 'deck', 'roof']);
  expect(storedFromDerived(src).every((s) => !('derived' in s))).toBe(true);
});

test('a cut through an L-shaped outline finds both spans', () => {
  const ell = [[0, 0], [2000, 0], [2000, 1000], [1000, 1000], [1000, 2000], [0, 2000]];
  expect(cutSpans(ell, 'x', 500)).toEqual([[0, 2000]]);
  expect(cutSpans(ell, 'x', 1500)).toEqual([[0, 1000]]);
  // along the depth at x = 1500 the cut only crosses the top arm
  expect(cutSpans(ell, 'y', 1500)).toEqual([[0, 1000]]);
});

test('dragging a profile end tilts the plane along the cut and keeps the slope across it', () => {
  // a roof sloping 0.1 across y (600 at y=0, 900 at y=3000), flat along x
  const roof = surf('roof', 'roof', rect(0, 0, 2000, 3000), [600, 600, 900, 900]);
  const [seg] = sectionProfile(roof, 'x', 1500);
  expect(seg).toMatchObject({ d0: 0, d1: 2000 });
  expect(seg.z0).toBeCloseTo(750);
  // raise the right end (x=2000) of the cut by 200, the left end stays
  const heights = tiltAlongCut(roof, 'x', 1500, 0, 2000, 950);
  const tilted = { ...roof, heights_cm: heights };
  expect(heightOn(tilted, 0, 1500)).toBeCloseTo(750);
  expect(heightOn(tilted, 2000, 1500)).toBeCloseTo(950);
  // the slope across the cut (along y) is unchanged
  expect(heightOn(tilted, 0, 3000) - heightOn(tilted, 0, 0)).toBeCloseTo(300);
  expect(raise(roof, 50)).toEqual([650, 650, 950, 950]);
});

test('moving a corner in plan keeps the surface on its plane', () => {
  const rake = surf('rake', 'floor', rect(0, 0, 1000, 1000), [0, 0, 100, 100]);
  const moved = moveCorner(rake, 2, 1000, 2000);
  expect(moved.heights_cm[2]).toBeCloseTo(200);
  expect(moved.heights_cm.slice(0, 2)).toEqual([0, 0]);
});

test('the presets build valid starting shapes', () => {
  const src = sourceOf(venue({ ceiling_height_cm: 800, stage_deck_height_cm: 120 }));
  const base = storedFromDerived(src);

  const gable = presetGable(base, src, 600, 1000);
  const roofs = gable.filter((s) => s.kind === 'roof');
  expect(roofs.map((s) => s.id)).toEqual(['roof-left', 'roof-right']); // the flat roof is replaced
  expect(heightOn(roofs[0], 1000, 10)).toBeCloseTo(1000); // ridge in the middle
  expect(heightOn(roofs[1], 2000, 10)).toBeCloseTo(600); // eaves at the walls

  const raked = presetRake(base, src, 150, 1500);
  const g = raked.find((s) => s.id === 'ground')!;
  const rake = raked.find((s) => s.id === 'rake')!;
  expect(g.polygon).toEqual(rect(0, 0, 2000, 1500)); // the ground floor is cut where the rake starts
  expect(heightOn(rake, 100, 1500)).toBeCloseTo(0);
  expect(heightOn(rake, 100, 3000)).toBeCloseTo(150);

  const withBalcony = presetBalcony(base, src, 350, 750);
  // the same outline, whichever corner the clip starts at
  const sorted = (poly: number[][]) => [...poly].map((p) => p.join(',')).sort();
  expect(withBalcony.at(-1)).toMatchObject({ id: 'balcony', solid_below: false });
  expect(sorted(withBalcony.at(-1)!.polygon)).toEqual(sorted(rect(0, 2250, 2000, 750)));
  // a second balcony gets its own id
  expect(presetBalcony(withBalcony, src).at(-1)!.id).toBe('balcony-2');

  const decked = presetDeck(base.filter((s) => s.id !== 'deck'), src, 80);
  expect(decked.at(-1)).toMatchObject({ id: 'deck', solid_below: true, heights_cm: [80, 80, 80, 80] });

  // what is saved: no `derived`, absorption only for a custom material
  const saved = forSave([{ ...rake, derived: true, absorption: 0.5 }, { ...rake, id: 'x', material: 'custom', absorption: 0.4 }]);
  expect(saved[0]).not.toHaveProperty('derived');
  expect(saved[0].absorption).toBeNull();
  expect(saved[1].absorption).toBe(0.4);
});

test('a corner snaps to outline corners, onto edges, and in line with its neighbours', async () => {
  const { snapPoint, setPolygon } = await import('../../src/utils/surfaces');
  const venueRect = rect(0, 0, 2000, 3000);
  const opts = { polygons: [venueRect], tol: 15 };
  // near the venue's outer corner: exactly on it
  expect(snapPoint([1991, 2993], opts)).toEqual([2000, 3000]);
  // near the back wall: on its line, the other coordinate on the 10 cm grid
  expect(snapPoint([733, 2990], opts)).toEqual([730, 3000]);
  // in the open: rounded to the grid
  expect(snapPoint([733, 1504], opts)).toEqual([730, 1500]);
  // lined up with the previous corner (x) for a straight wall
  expect(snapPoint([406, 1804], { ...opts, align: [[400, 1200]] })).toEqual([400, 1800]);

  // typed-in corners keep the surface's plane
  const rake = { ...surf('rake', 'floor', rect(0, 0, 1000, 1000), [0, 0, 100, 100]) };
  expect(setPolygon(rake, rect(0, 0, 1000, 2000)).heights_cm).toEqual([0, 0, 200, 200]);
  // one still being drawn takes its draft height
  const drawn = { ...surf('f', 'floor', [], []), draft_z: 300 };
  expect(setPolygon(drawn, rect(0, 0, 100, 100)).heights_cm).toEqual([300, 300, 300, 300]);
});

test('a locked length places the next corner that far away, turned towards the pointer', async () => {
  const { angleOf, snapAngle, pointAt, lockedCorner } = await import('../../src/utils/surfaces');
  expect(angleOf([0, 0], [100, 0])).toBe(0);
  expect(angleOf([0, 0], [0, 100])).toBe(90); // down the plan
  expect(angleOf([0, 0], [-100, 0])).toBe(180);
  expect(snapAngle(92)).toBe(90);
  expect(snapAngle(37)).toBe(37); // not near a 15° step
  expect(snapAngle(358)).toBe(0);
  expect(pointAt([100, 100], 200, 90)).toEqual([100, 300]);
  // pointing roughly down-right at 47°: snapped to 45°, exactly 200 cm away
  const [x, y] = lockedCorner([0, 0], [100, 107], 200)!;
  expect(Math.hypot(x, y)).toBeCloseTo(200, 0);
  expect(x).toBeCloseTo(y, 0);
  // pointing the other way rotates the same wall about the corner
  expect(lockedCorner([0, 0], [-50, 1], 200)).toEqual([-200, 0]);
  expect(lockedCorner([0, 0], [0, 0], 200)).toBeNull();
});

test('a corner inserted on an edge splits it and stays on the plane', async () => {
  const { insertCorner } = await import('../../src/utils/surfaces');
  const rake = surf('rake', 'floor', rect(0, 0, 1000, 1000), [0, 0, 100, 100]);
  const next = insertCorner(rake, 1, 1200, 500); // between (1000,0) and (1000,1000), pulled out
  expect(next.polygon).toEqual([[0, 0], [1000, 0], [1200, 500], [1000, 1000], [0, 1000]]);
  expect(next.heights_cm).toEqual([0, 0, 50, 100, 100]);
});

// #269 phase 3: the limits the inspector warns about, and whether room modes can be asked for
test('headroom is the roof minus the floor an item stands on, and hasRoof follows what is drawn', () => {
  const rect = (x: number, y: number, w: number, h: number) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
  const surfaces = [
    { id: 'ground', kind: 'floor', polygon: rect(0, 0, 2000, 2000), heights_cm: [0, 0, 0, 0] },
    { id: 'balcony', kind: 'floor', polygon: rect(0, 1500, 2000, 500), heights_cm: [400, 400, 400, 400] },
    // a single-slope roof: 600 at y = 0, 1000 at y = 2000
    { id: 'roof', kind: 'roof', polygon: rect(0, 0, 2000, 2000), heights_cm: [600, 600, 1000, 1000] },
  ];
  expect(headroomAt(surfaces, 1000, 0, null)).toBeCloseTo(600);
  expect(headroomAt(surfaces, 1000, 1750, null)).toBeCloseTo(950); // auto: the ground under it
  expect(headroomAt(surfaces, 1000, 1750, 'balcony')).toBeCloseTo(550);
  expect(headroomAt(surfaces.slice(0, 2), 1000, 1000, null)).toBeNull(); // no roof known

  expect(hasRoof({ venue_surfaces: surfaces })).toBe(true);
  expect(hasRoof({ venue_surfaces: surfaces.slice(0, 2), venue_ceiling_height_cm: 500 })).toBe(false);
  expect(hasRoof({ venue_surfaces: [], venue_ceiling_height_cm: 500 })).toBe(true);
  expect(hasRoof({ surfaces: [], ceiling_height_cm: 0 }, false)).toBe(false);
});

import { sourceOf as wallSource, wallList } from '../../src/utils/surfaces';

test('the walls are the outline sides, numbered as the API stores their materials', () => {
  const venue = { venue_width_cm: 2000, venue_height_cm: 1000, wall_sides: [{ material: 'curtain', absorption: 0.5 }] };
  const walls = wallList(wallSource(venue));
  expect(walls.map((w) => [w.index, w.side, Math.round(w.lengthCm)])).toEqual([
    [0, 'top', 2000],
    [1, 'right', 1000],
    [2, 'bottom', 2000],
    [3, 'left', 1000],
  ]);
  expect(walls[0].stored).toEqual({ material: 'curtain', absorption: 0.5 });
  expect(walls[1].stored).toBeNull();
  expect(wallSource(venue).hasWalls).toBe(true);
  // a job reads its snapshot; open air is a stored false
  expect(wallSource({ venue_has_walls: false }, true).hasWalls).toBe(false);
  // a drawn outline the other way round still names the sides by where they stand
  const clockwise = { footprint_shape: 'custom_polygon', footprint_polygon: [[0, 0], [0, 1000], [2000, 1000], [2000, 0]] };
  expect(wallList(wallSource(clockwise)).map((w) => w.side)).toEqual(['left', 'bottom', 'right', 'top']);
});
