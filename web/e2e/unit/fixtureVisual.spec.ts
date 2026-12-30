import { test, expect } from '@playwright/test';
import * as THREE from 'three';
import {
  STALE_MS,
  VISUAL_PRESETS,
  aimFixed,
  aimFixedFrom,
  aimHead,
  applyPreset,
  beamDirection,
  darkFixtures,
  fixtureShapeOf,
  fixtureState,
  freshLevels,
  hasLayout,
  kelvinRgb,
  layoutChannels,
  liveFixtures,
  presetFootprint,
  shutterAt,
} from '../../src/utils/fixtureVisual';
import { createLiveLight, strobeGate } from '../../src/utils/liveLight3d';
import { cellOrigins, fixtureBody, turnHead } from '../../src/utils/liveShapes';
import { gdtfBody, turnGdtf } from '../../src/utils/gdtfModel';
import { createPlayer, encodeSamples } from '../../src/utils/dmxRecording';
import { PERFORMER_ROLES, armJoints, lookOf, performerFigure, roleOf } from '../../src/utils/performerFigure';
import { CAMERA_PRESETS, cameraPreset, fitWidth, snapshotName, stageBox, standInSpots } from '../../src/utils/cameraPresets';

// Live light in the 3D view: what a fixture shows from its mode's layout and the levels Link heard,
// which way its beam leaves, and the beam layer easing towards that and landing on a surface.

const universe = (set: Record<number, number>) => {
  const levels = new Array(512).fill(0);
  for (const [channel, value] of Object.entries(set)) levels[Number(channel) - 1] = value;
  return levels;
};
const layout = (...attributes: string[]) => ({ channels: attributes.map((attribute, i) => ({ offset: i + 1, attribute })) });

test('no layout is dark, and nothing heard is dark', () => {
  expect(fixtureState(null, universe({ 1: 255 }), 1)).toMatchObject({ known: false, intensity: 0 });
  expect(fixtureState({ channels: [] }, universe({ 1: 255 }), 1)).toMatchObject({ known: false, intensity: 0 });
  expect(fixtureState(layout('dimmer'), null, 1)).toMatchObject({ known: true, heard: false, intensity: 0 });
});

test('dimmer, colour mix and 16-bit channels at the fixture address', () => {
  // a dimmer-only fixture is white at its level
  const dim = fixtureState(layout('dimmer'), universe({ 10: 128 }), 10);
  expect(dim.intensity).toBeCloseTo(128 / 255);
  expect(dim.colour).toEqual([1, 1, 1]);
  // an RGB par has no dimmer: the mix is the output
  const rgb = fixtureState(layout('red', 'green', 'blue'), universe({ 21: 255, 22: 128 }), 21);
  expect(rgb.intensity).toBeCloseTo(1);
  expect(rgb.colour[0]).toBeCloseTo(1);
  expect(rgb.colour[1]).toBeCloseTo(128 / 255);
  expect(rgb.colour[2]).toBe(0);
  // with a dimmer, colour channels all at zero are dark
  expect(fixtureState(layout('dimmer', 'red', 'green', 'blue'), universe({ 1: 255 }), 1).intensity).toBe(0);
  // 16-bit dimmer: coarse and fine
  const fine = fixtureState(layout('dimmer', 'dimmer_fine'), universe({ 1: 128, 2: 0 }), 1);
  expect(fine.intensity).toBeCloseTo((128 * 256) / 65535);
  // CMY takes its part out of white: full cyan leaves green and blue
  const cmy = fixtureState(layout('dimmer', 'cyan', 'magenta', 'yellow'), universe({ 1: 255, 2: 255 }), 1);
  expect(cmy.colour).toEqual([0, 1, 1]);
});

test('pan, tilt and zoom over their travel', () => {
  const visual = { ...layout('pan', 'tilt', 'zoom', 'dimmer'), pan_deg: 540, tilt_deg: 270, beam_deg: 40, beam_full_deg: 8 };
  const centre = fixtureState(visual, universe({ 1: 127.5, 2: 127.5, 4: 255 }), 1);
  expect(centre.moving).toBe(true);
  expect(centre.pan).toBeCloseTo(0);
  expect(centre.tilt).toBeCloseTo(0);
  expect(centre.beamDeg).toBe(40);
  const end = fixtureState(visual, universe({ 1: 255, 2: 0, 3: 255, 4: 255 }), 1);
  expect(end.pan).toBeCloseTo(270);
  expect(end.tilt).toBeCloseTo(-135);
  expect(end.beamDeg).toBeCloseTo(8);
});

test('beam directions: fixed out of the front, heads away from their base', () => {
  expect(beamDirection({ moving: false }, true)).toEqual([0, 0, -1]);
  const down = beamDirection({ moving: true, pan: 0, tilt: 0 }, true);
  expect(down[1]).toBeCloseTo(-1);
  const up = beamDirection({ moving: true, pan: 0, tilt: 0 }, false);
  expect(up[1]).toBeCloseTo(1);
  // tilt 90 tips a hung head to its front (-z), pan 90 then turns it to the left (-x)
  const front = beamDirection({ moving: true, pan: 0, tilt: 90 }, true);
  expect(front[2]).toBeCloseTo(-1);
  const left = beamDirection({ moving: true, pan: 90, tilt: 90 }, true);
  expect(left[0]).toBeCloseTo(-1);
});

test('presets fill from channel 1 and keep the mode numbers', () => {
  const head = VISUAL_PRESETS.find((p) => p.id === 'head16')!;
  expect(presetFootprint(head)).toBe(9);
  const applied = applyPreset(head, { beam_deg: 14, pan_deg: 630 });
  expect(applied.channels[0]).toEqual({ offset: 1, attribute: 'pan' });
  expect(applied.beam_deg).toBe(14);
  expect(applied.pan_deg).toBe(630);
  expect(applied.tilt_deg).toBe(270);
  for (const p of VISUAL_PRESETS) {
    const names = p.channels.map((c) => c.attribute);
    expect(new Set(names).size, p.id).toBe(names.length);
  }
});

test('only patched fixtures are drawn live, with their mode layout', () => {
  const modes = { m1: { id: 'm1', visual: layout('dimmer') } };
  const fixtures = liveFixtures(
    [
      { id: 'a', attributes: { fixture_id: 'f1', universe: 1, dmx_address: 5, fixture_mode_id: 'm1' } },
      { id: 'b', attributes: { fixture_id: 'f2', universe: 1 } },
      { id: 'c', attributes: { universe: 1, dmx_address: 1 } },
    ],
    modes,
  );
  expect(fixtures.map((f) => [f.device.id, f.address, !!f.visual])).toEqual([['a', 5, true]]);

  // the ones that stay dark are named by type and mode, apart from those with no mode at all
  const patched = (id: string, more: object) => ({ id, name: id, attributes: { fixture_id: id, universe: 1, dmx_address: 1, ...more } });
  const bar = { fixture_type: 'Bar', channel_mode: '8ch', fixture_mode_id: 'm2' };
  const all = liveFixtures([patched('a', { fixture_mode_id: 'm1' }), patched('b', bar), patched('c', bar), patched('d', { fixture_type: 'Blinder' }), patched('e', {})], modes);
  expect(darkFixtures(all)).toEqual({
    noLayout: [{ name: 'Bar (8ch)', count: 2 }],
    noMode: [{ name: 'Blinder', count: 1 }, { name: 'e', count: 1 }],
  });
});

test('the beam layer eases to its target and lands on the floor', () => {
  const layer = createLiveLight(THREE);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(20, 20).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial());
  floor.updateMatrixWorld(true);
  layer.setTargets([{ id: 'x', origin: [0, 5, 0], dir: [0, -1, 0], intensity: 0, colour: [1, 0, 0], beamDeg: 20 }]);
  expect(layer.count()).toBe(1);
  layer.step(0.016, [floor]);
  layer.setTargets([{ id: 'x', origin: [0, 5, 0], dir: [0, -1, 0], intensity: 1, colour: [1, 0, 0], beamDeg: 20 }]);
  // part way after one short frame, there after a long one
  expect(layer.step(0.016, [floor])).toBe(true);
  for (let i = 0; i < 30; i += 1) layer.step(0.05, [floor]);
  const [cone, spot] = layer.group.children.filter((c) => (c as THREE.Mesh).isMesh) as THREE.Mesh[];
  expect(cone.visible).toBe(true);
  // 5 m down to the floor; radius from the 20 deg beam
  expect(cone.scale.z).toBeCloseTo(5, 2);
  expect(cone.scale.x).toBeCloseTo(5 * Math.tan((10 * Math.PI) / 180), 2);
  expect(spot.visible).toBe(true);
  expect(spot.position.y).toBeCloseTo(0.01, 3);
  // the brightest beam gets a real light, aimed down the beam to the floor
  expect(layer.litCount()).toBe(1);
  const light = layer.group.children.find((c) => (c as THREE.SpotLight).isSpotLight && (c as THREE.SpotLight).intensity > 0) as THREE.SpotLight;
  expect(light.position.y).toBeCloseTo(5, 2);
  expect(light.target.position.y).toBeCloseTo(0, 2);
  // in haze the cone drifts, so the view keeps drawing frames
  expect(layer.step(0.05, [floor])).toBe(true);
  // clean air: the cone fades out, the spot stays, and once settled nothing needs a new frame
  layer.setHaze(0);
  layer.step(0.05, [floor]);
  expect((cone.material as THREE.ShaderMaterial).uniforms.uIntensity.value).toBe(0);
  expect(spot.visible).toBe(true);
  expect(layer.step(0.05, [floor])).toBe(false);
  // gear in the way stops the beam (a 1 m box standing on the floor); the fixture's own box doesn't
  const gear = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshBasicMaterial());
  gear.position.set(0, 0.5, 0);
  gear.userData = { deviceId: 'speaker' };
  const own = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.4, 0.4), new THREE.MeshBasicMaterial());
  own.position.set(0, 5, 0);
  own.userData = { deviceId: 'x' };
  for (const m of [gear, own]) m.updateMatrixWorld(true);
  layer.setTargets([{ id: 'x', origin: [0, 5, 0], dir: [0, -1, 0], intensity: 1, colour: [1, 0, 0], beamDeg: 20 }]);
  layer.invalidate();
  layer.step(0.05, [floor, gear, own]);
  expect(cone.scale.z).toBeCloseTo(4, 2);
  expect(spot.position.y).toBeCloseTo(1.01, 3);
  layer.setShadows(true);
  expect(layer.group.children.filter((c) => (c as THREE.SpotLight).isSpotLight && c.castShadow)).toHaveLength(8);
  layer.setTargets([]);
  expect(layer.count()).toBe(0);
  expect(layer.litCount()).toBe(0);
  layer.dispose();
});

// A spot as the QLC+ library gives it: dimmer, shutter, colour wheel, gobo wheel.
const spot = {
  channels: layout('dimmer', 'shutter', 'color_wheel', 'gobo_wheel').channels,
  ranges: {
    shutter: [
      { from: 0, to: 9, kind: 'closed' },
      { from: 10, to: 19, kind: 'open' },
      { from: 20, to: 255, kind: 'strobe', hz_from: 1, hz_to: 20 },
    ],
    color_wheel: [
      { from: 0, to: 9, colour: '#ffffff' },
      { from: 10, to: 19, colour: '#ff0000' },
    ],
    gobo_wheel: [
      { from: 0, to: 9, gobo: 0 },
      { from: 10, to: 19, gobo: 1 },
      { from: 20, to: 29, gobo: 2 },
    ],
  },
};

test('shutter, colour wheel and gobo wheel from their DMX ranges', () => {
  const open = fixtureState(spot, universe({ 1: 255, 2: 15, 3: 15, 4: 25 }), 1);
  expect(open.intensity).toBe(1);
  expect(open.colour).toEqual([1, 0, 0]);
  expect(open.gobo).toBe(2);
  expect(open.strobeHz).toBe(0);
  expect(fixtureState(spot, universe({ 1: 255, 2: 5 }), 1).intensity).toBe(0);
  const strobe = fixtureState(spot, universe({ 1: 255, 2: 255 }), 1);
  expect(strobe.intensity).toBe(1);
  expect(strobe.strobeHz).toBeCloseTo(20, 5);
  expect(shutterAt(spot.ranges.shutter, 20).strobeHz).toBeCloseTo(1, 5);
  // a value no range names, or a shutter with no ranges, is open: never hide light that is there
  expect(shutterAt([], 100)).toEqual({ open: true, strobeHz: 0 });
  expect(fixtureState(layout('dimmer', 'shutter'), universe({ 1: 255 }), 1).intensity).toBe(1);
});

test('pixel cells each show their own colour, under the master dimmer and shutter', () => {
  const bar = {
    channels: layout('dimmer', 'shutter').channels,
    ranges: { shutter: spot.ranges.shutter },
    cells: [
      [{ offset: 3, attribute: 'red' }, { offset: 4, attribute: 'green' }, { offset: 5, attribute: 'blue' }],
      [{ offset: 6, attribute: 'red' }, { offset: 7, attribute: 'green' }, { offset: 8, attribute: 'blue' }],
    ],
  };
  expect(hasLayout({ channels: [], cells: bar.cells })).toBe(true);
  expect(layoutChannels(bar)).toBe(8);
  const lit = fixtureState(bar, universe({ 1: 128, 2: 15, 3: 255, 8: 255 }), 1);
  expect(lit.cells.map((c) => c.colour)).toEqual([[1, 0, 0], [0, 0, 1]]);
  expect(lit.cells[0].intensity).toBeCloseTo(128 / 255, 5);
  const closed = fixtureState(bar, universe({ 1: 255, 2: 0, 3: 255 }), 1);
  expect(closed.cells.every((c) => c.intensity === 0)).toBe(true);
  expect(fixtureShapeOf(bar)).toBe('bar');
  expect(fixtureShapeOf(layout('pan', 'tilt'))).toBe('moving_head');
  expect(fixtureShapeOf({ ...layout('dimmer'), shape: 'strobe' })).toBe('strobe');
  expect(fixtureShapeOf(layout('dimmer'))).toBe('par');
  // a bar's cells sit evenly along its front
  expect(cellOrigins([1, 0.1, 0.1], 4).map((p) => p[0])).toEqual([-0.375, -0.125, 0.125, 0.375]);
});

test('a frame older than the stale limit is not drawn', () => {
  const frame = { at: 1000, levels: universe({ 1: 255 }) };
  expect(freshLevels(frame, 1000 + STALE_MS - 1)).toBe(frame.levels);
  expect(freshLevels(frame, 1000 + STALE_MS)).toBeNull();
  expect(freshLevels(undefined, 0)).toBeNull();
  // longer than Link's 5 s keyframe, so a look that holds still stays lit
  expect(STALE_MS).toBeGreaterThan(5000);
});

test('the drawn moving head points where its beam goes, standing and hung', () => {
  for (const hung of [false, true]) {
    const parts = fixtureBody(THREE, 'moving_head', [0.35, 0.55, 0.3], { hung });
    for (const [pan, tilt] of [[0, 0], [90, 45], [-120, -60], [200, 100]]) {
      turnHead(parts, pan, tilt);
      parts.root.updateMatrixWorld(true);
      // the head's own axis is +y (the lens end)
      const axis = new THREE.Vector3(0, 1, 0).transformDirection(parts.head.matrixWorld);
      const beam = beamDirection({ moving: true, pan, tilt }, hung);
      expect(axis.x).toBeCloseTo(beam[0], 5);
      expect(axis.y).toBeCloseTo(beam[1], 5);
      expect(axis.z).toBeCloseTo(beam[2], 5);
    }
  }
});

test('strobes flash in the layer and heads ease as angles', () => {
  expect(strobeGate(0, 0)).toBe(1);
  expect(strobeGate(0.01, 10)).toBe(1);
  expect(strobeGate(0.05, 10)).toBe(0);
  const layer = createLiveLight(THREE);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(20, 20).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial());
  floor.updateMatrixWorld(true);
  const aim = (pan: number, tilt: number) => beamDirection({ moving: true, pan, tilt }, true);
  layer.setTargets([
    { id: 's', origin: [0, 5, 0], dir: [0, -1, 0], intensity: 1, colour: [1, 1, 1], beamDeg: 10, strobeHz: 5, gobo: 3 },
    { id: 'h', origin: [2, 5, 0], intensity: 1, colour: [1, 1, 1], beamDeg: 10, pan: 90, tilt: 30, aim },
  ]);
  const seen = new Set();
  for (let i = 0; i < 30; i += 1) {
    layer.step(1 / 60, [floor]);
    seen.add(layer.shown('s') > 0.5 ? 'on' : 'off');
  }
  expect([...seen].sort()).toEqual(['off', 'on']);
  const pose = layer.pose('h');
  expect(pose.pan).toBeCloseTo(90, 1);
  expect(pose.tilt).toBeCloseTo(30, 1);
  const spotMesh = layer.group.children.filter((c) => (c as THREE.Mesh).isMesh)[1] as THREE.Mesh;
  expect((spotMesh.material as THREE.ShaderMaterial).uniforms.uGobo.value).toBe(3);
  layer.dispose();
});

test('simple looks: colour, chase, rainbow cells and head positions', async () => {
  const { BUILTIN_LOOKS, lookState } = await import('../../src/utils/simpleLooks');
  const warm = BUILTIN_LOOKS.find((l) => l.id === 'warm');
  const par = lookState(warm, 'par', 0, 4);
  expect(par.intensity).toBeCloseTo(0.9, 5);
  expect(Math.max(...par.colour)).toBe(1);
  // a kind the look leaves out is dark
  expect(lookState(warm, 'strobe', 0, 1).intensity).toBe(0);
  const party = BUILTIN_LOOKS.find((l) => l.id === 'party');
  expect(lookState(party, 'strobe', 0, 1).strobeHz).toBeGreaterThan(0);
  // a chase is brightest at a different fixture as time goes on
  const levels = (t: number) => [0, 1, 2, 3].map((i) => lookState(party, 'par', i, 4, { timeS: t }).intensity);
  expect(levels(0).indexOf(Math.max(...levels(0)))).not.toBe(levels(0.5).indexOf(Math.max(...levels(0.5))));
  // a rainbow bar's cells differ from each other
  const bar = lookState(party, 'bar', 0, 1, { cells: 4 });
  expect(bar.cells).toHaveLength(4);
  expect(bar.cells[0].colour).not.toEqual(bar.cells[2].colour);
  const blueAmber = BUILTIN_LOOKS.find((l) => l.id === 'blueAmber');
  const [a, b] = [0, 1].map((i) => lookState(blueAmber, 'moving_head', i, 2));
  expect(a.moving).toBe(true);
  expect(a.pan).toBe(-b.pan); // crossed
  expect(a.tilt).toBeGreaterThan(0);
  expect(a.gobo).toBe(2);
});

test('aiming at a spot: a fixed fixture turns its front there, a head gets pan and tilt', () => {
  for (const dir of [[0, -1, -1], [1, -0.5, 0.2], [-0.3, -1, 0.8], [0.5, 0.2, -1]]) {
    const { yaw, pitch } = aimFixed(dir);
    // the same turn the 3D view gives a plot item (utils/scene3d.js objectPose)
    const euler = new THREE.Euler((-pitch * Math.PI) / 180, (-yaw * Math.PI) / 180, 0, 'YXZ');
    const front = new THREE.Vector3(0, 0, -1).applyEuler(euler);
    const want = new THREE.Vector3(...dir).normalize();
    expect(front.distanceTo(want)).toBeLessThan(1e-6);
    expect(yaw).toBeGreaterThanOrEqual(0);
    expect(yaw).toBeLessThan(360);
  }
  for (const hung of [true, false]) {
    for (const [pan, tilt] of [[0, 0], [30, 40], [-100, 60], [170, -80]]) {
      const local = beamDirection({ moving: true, pan, tilt }, hung);
      const aimed = aimHead(local, hung, { pan_deg: 540, tilt_deg: 270 });
      expect(aimed.reachable).toBe(true);
      const back = beamDirection({ moving: true, pan: aimed.pan, tilt: aimed.tilt }, hung);
      back.forEach((v, i) => expect(v).toBeCloseTo(local[i], 6));
      // the smaller pan of the two ways there
      expect(Math.abs(aimed.pan)).toBeLessThanOrEqual(Math.abs(pan) + 1e-6);
    }
  }
  // centre is DMX half: 32768 -> 128/0
  expect(aimHead([0, -1, 0], true, { pan_deg: 540, tilt_deg: 270 }).panDmx).toEqual({ coarse: 128, fine: 0 });
  // a head with only 90 degrees of tilt can't reach straight sideways
  expect(aimHead([1, 0, 0], true, { pan_deg: 540, tilt_deg: 90 }).reachable).toBe(false);
});

test('pan/tilt invert and offset: the drawn head turns like the real one, and aiming gives its DMX', () => {
  const plain = { ...layout('pan', 'tilt', 'dimmer'), pan_deg: 540, tilt_deg: 270 };
  const flipped = { ...plain, pan_invert: true, tilt_invert: true, pan_offset_deg: 90, tilt_offset_deg: -10 };
  const levels = new Array(512).fill(0);
  levels[0] = 255; // pan full
  levels[1] = 0; // tilt zero
  levels[2] = 255;
  const a = fixtureState(plain, levels, 1);
  const b = fixtureState(flipped, levels, 1);
  expect(a.pan).toBeCloseTo(270);
  expect(b.pan).toBeCloseTo(-270 + 90);
  expect(a.tilt).toBeCloseTo(-135);
  expect(b.tilt).toBeCloseTo(135 - 10);
  // aiming the flipped head where it now points gives back the same DMX
  for (const hung of [true, false]) {
    const local = beamDirection({ moving: true, pan: b.pan, tilt: b.tilt }, hung);
    const aimed = aimHead(local, hung, flipped);
    expect(aimed.reachable).toBe(true);
    const back = beamDirection({ moving: true, pan: aimed.pan, tilt: aimed.tilt }, hung);
    back.forEach((v, i) => expect(v).toBeCloseTo(local[i], 6));
    // DMX centre points 90 degrees round: aiming there is DMX half
  }
  const centre = beamDirection({ moving: true, pan: 90, tilt: -10 }, true);
  const atCentre = aimHead(centre, true, flipped);
  const value16 = ({ coarse, fine }: { coarse: number; fine: number }) => coarse * 256 + fine;
  expect(Math.abs(value16(atCentre.panDmx) - 32768)).toBeLessThanOrEqual(1);
  expect(Math.abs(value16(atCentre.tiltDmx) - 32768)).toBeLessThanOrEqual(1);
});

test('a fixed fixture is aimed from its lens, not its centre', () => {
  // a 60 cm deep fixture 1 m from a spot to its side: aiming from the centre would miss it
  const centre = [0, 3, 0];
  const point = [1, 2.5, 0.4];
  const { yaw, pitch } = aimFixedFrom(THREE, centre, 0.6, point, 15);
  const euler = new THREE.Euler((-pitch * Math.PI) / 180, (-yaw * Math.PI) / 180, (-15 * Math.PI) / 180, 'YXZ');
  const lens = new THREE.Vector3(0, 0, -0.3).applyEuler(euler).add(new THREE.Vector3(...centre));
  const front = new THREE.Vector3(0, 0, -1).applyEuler(euler);
  // the beam from the lens passes within 2 cm of the spot
  const toPoint = new THREE.Vector3(...point).sub(lens);
  const miss = toPoint.clone().sub(front.clone().multiplyScalar(toPoint.dot(front))).length();
  expect(miss).toBeLessThan(0.02);
});

test('a performer is a posed person: the arms reach where the role needs the hands', () => {
  const dist = (a: number[], b: number[]) => Math.hypot(...a.map((v, i) => v - b[i]));
  // a hand within reach lands on its target, and the bones keep their lengths
  for (const side of [-1, 1]) {
    const target = [side * 0.25, 1.2, 0.3];
    const { shoulder, elbow, hand } = armJoints(side, target);
    expect(dist(hand, target)).toBeLessThan(1e-6);
    expect(dist(shoulder, elbow)).toBeCloseTo(0.29, 5);
    expect(dist(elbow, hand)).toBeCloseTo(0.27, 5);
    // the elbow bends down and out, not up or across the body
    expect(elbow[1]).toBeLessThan((shoulder[1] + hand[1]) / 2 + 0.01);
    expect(Math.sign(elbow[0] - (shoulder[0] + hand[0]) / 2)).toBe(side);
  }
  // out of reach: the arm points straight at it
  const far = armJoints(-1, [-0.2, 1.43, 2]);
  expect(dist(far.shoulder, far.hand)).toBeCloseTo(0.56 * 0.999, 4);
  // a seated player's shoulders are lower
  expect(armJoints(1, [0.2, 0.8, 0.4], true).shoulder[1]).toBeLessThan(armJoints(1, [0.2, 0.8, 0.4]).shoulder[1]);

  expect(roleOf({ attributes: { performer_role: 'drums' } })).toBe('drums');
  expect(roleOf({ attributes: { performer_role: 'tuba' } })).toBe('standing');
  expect(roleOf({})).toBe('standing');
  const box = new THREE.Box3();
  for (const role of PERFORMER_ROLES) {
    const figure = performerFigure(THREE, role);
    box.setFromObject(figure);
    // feet on the floor, a person's height (a seated drummer's cymbals reach about as high)
    expect(box.min.y).toBeGreaterThanOrEqual(-0.01);
    expect(box.max.y).toBeGreaterThan(1.3);
    expect(box.max.y).toBeLessThan(1.9);
    let meshes = 0;
    figure.traverse((o) => {
      if ((o as THREE.Mesh).isMesh) {
        meshes += 1;
        expect(o.castShadow).toBe(true);
      }
    });
    expect(meshes, role).toBeGreaterThan(25); // body, arms, legs and a face
  }
  // the look: what an item set over the defaults (the look every performer had before); junk
  // values fall back
  expect(lookOf({ attributes: { performer_role: 'singer' } })).toEqual({
    shirt: '#a88fb4', trousers: '#3c4450', skin: 'medium_light', hair_style: 'short', hair_colour: 'dark_brown', build: 'average', beard: false, glasses: false,
  });
  const set = lookOf({ attributes: { performer_look: { shirt: '#C0392B', skin: 'dark', hair_style: 'bald', hair_colour: 'green', build: 'broad', beard: true, glasses: 'yes' } } });
  expect(set).toMatchObject({ shirt: '#c0392b', skin: 'dark', hair_style: 'bald', hair_colour: 'dark_brown', build: 'broad', beard: true, glasses: false });
  const count = (o: THREE.Object3D) => {
    let n = 0;
    o.traverse((x) => (n += (x as THREE.Mesh).isMesh ? 1 : 0));
    return n;
  };
  const plain = performerFigure(THREE, 'standing');
  // bald drops the hair cap; a beard and glasses (two lenses, two arms, a bridge) add theirs
  expect(count(performerFigure(THREE, 'standing', { look: { ...lookOf(null, 'standing'), hair_style: 'bald' } }))).toBe(count(plain) - 1);
  expect(count(performerFigure(THREE, 'standing', { look: { ...lookOf(null, 'standing'), beard: true, glasses: true } }))).toBe(count(plain) + 6);
  // the shirt's colour is the one set
  const red = performerFigure(THREE, 'standing', { look: { ...lookOf(null, 'standing'), shirt: '#ff0000' } });
  const colours = new Set<string>();
  red.traverse((x) => {
    const m = (x as THREE.Mesh).material as THREE.MeshStandardMaterial | undefined;
    if (m?.color) colours.add(m.color.getHexString());
  });
  expect(colours.has('ff0000')).toBe(true);
  // the singer's hand is on the mic, at the mouth's height, in front of the face
  const singer = armJoints(-1, [-0.035, 1.43, 0.27]).hand;
  expect(singer[1]).toBeGreaterThan(1.35);
  expect(singer[2]).toBeGreaterThan(0.2);
});

test('camera presets look at the stage from where the audience, FOH and the stage see it', () => {
  // a 20 x 30 m room with a 10 x 6 m stage, 1 m high, at the top of the plan
  const frame = { width: 2000, height: 3000 };
  const stage = { kind: 'floor', polygon: [[500, 0], [1500, 0], [1500, 600], [500, 600]], heights_cm: [100, 100, 100, 100] };
  const foh = cameraPreset('foh', frame, [stage])!;
  expect(foh.position[0]).toBeCloseTo(10);
  expect(foh.position[2]).toBeGreaterThan(6 + 10); // well out in the room
  expect(foh.target[2]).toBeCloseTo(3); // the stage's middle
  expect(foh.target[1]).toBeCloseTo(2.5); // 1.5 m over the 1 m stage
  const fromStage = cameraPreset('stage', frame, [stage])!;
  expect(fromStage.position[2]).toBeLessThan(6);
  expect(fromStage.target[2]).toBeGreaterThan(6); // looking out at the room
  const left = cameraPreset('left', frame, [stage])!;
  const right = cameraPreset('right', frame, [stage])!;
  expect(left.position[0]).toBeLessThan(5);
  expect(right.position[0]).toBeGreaterThan(15);
  // with no raised floor the top third of the venue is the stage
  expect(stageBox(frame, []).stage).toMatchObject({ z0: 0, z1: 10, top: 0 });
  for (const name of CAMERA_PRESETS) expect(cameraPreset(name, frame, [])).not.toBeNull();
  // with a rig 8 m up the front views look up to its middle, so the lights are in the picture
  expect(cameraPreset('foh', frame, [stage], { rigTop: 8 })!.target[1]).toBeCloseTo(4.5);
  expect(cameraPreset('foh', frame, [stage], { rigTop: 2 })!.target[1]).toBeCloseTo(2.5);
  // a tall phone screen is pulled back along the same line until the width fits; a wide one not
  const near = [10, 3, 10];
  expect(fitWidth(near, [10, 3, 0], 10, 16 / 9)).toEqual(near);
  const back = fitWidth(near, [10, 3, 0], 10, 0.5);
  expect(back[0]).toBeCloseTo(10);
  expect(back[1]).toBeCloseTo(3);
  const across = 2 * Math.atan(Math.tan((25 * Math.PI) / 180) * 0.5);
  expect(back[2]).toBeCloseTo(5.5 / Math.tan(across / 2));
  // stand-in people: a row across the downstage part of the stage, on its floor
  const crowd = standInSpots(frame, [stage]);
  expect(crowd).toHaveLength(4); // 10 m wide: about 2.5 m apart
  for (const [x, y, z] of crowd) {
    expect(x).toBeGreaterThan(5);
    expect(x).toBeLessThan(15);
    expect(y).toBeCloseTo(1);
    expect(z).toBeCloseTo(4.5);
  }
  expect(standInSpots({ width: 300, height: 300 }, [])).toHaveLength(2);
  expect(snapshotName('Tour: 2027/Day 1', new Date(2026, 11, 25, 14, 5))).toBe('Tour 2027 Day 1 3D 2026-12-25 14-05.png');
});

test('colour temperature: a CTC channel and the white LED warm or cool the light', () => {
  const warm = kelvinRgb(2700);
  const cold = kelvinRgb(6500);
  expect(warm[0]).toBe(1);
  expect(warm[2]).toBeLessThan(0.5);
  expect(cold[2]).toBeGreaterThan(0.9);
  // a dimmer + CTC lamp: CTC at 0 is ctc_from_k, at full ctc_to_k
  const lamp = { ...layout('dimmer', 'color_temp'), ctc_from_k: 6500, ctc_to_k: 2700 };
  const levels = new Array(512).fill(0);
  levels[0] = 255;
  const atZero = fixtureState(lamp, levels, 1);
  levels[1] = 255;
  const atFull = fixtureState(lamp, levels, 1);
  expect(atFull.colour[2]).toBeLessThan(atZero.colour[2]);
  atFull.colour.forEach((c: number, i: number) => expect(c).toBeCloseTo(warm[i], 5));
  // an RGBW fixture with a warm white LED: white alone is warm
  const rgbw = { ...layout('red', 'green', 'blue', 'white'), white_k: 3200 };
  const white = new Array(512).fill(0);
  white[3] = 255;
  const shown = fixtureState(rgbw, white, 1);
  shown.colour.forEach((c: number, i: number) => expect(c).toBeCloseTo(kelvinRgb(3200)[i], 5));
  // with neither, white stays plain white as before
  expect(fixtureState(layout('dimmer'), levels, 1).colour).toEqual([1, 1, 1]);
});

test('a DMX recording keeps only changes and plays back the same levels, looping', () => {
  const a = new Array(512).fill(0);
  const b = [...a];
  b[0] = 255;
  b[9] = 40;
  const samples: [number, Record<number, number[]>][] = [
    [0, { 1: a, 2: a }],
    [50, { 1: a }], // nothing changed: no frame
    [100, { 1: b }],
    [150, { 1: a }],
  ];
  const frames = encodeSamples(samples);
  expect(frames.map((f: unknown[]) => [f[0], f[1]])).toEqual([[0, 1], [0, 2], [100, 1], [150, 1]]);
  expect(frames[2][2]).toEqual([[1, 255], [10, 40]]);
  const player = createPlayer(frames);
  expect(player.duration).toBe(150);
  expect(player.at(0)[1][0]).toBe(0);
  expect(player.at(120)[1][9]).toBe(40);
  expect(player.at(150)[1][0]).toBe(0);
  // back to the start (a loop) replays from the first frame
  expect(player.at(110)[1][0]).toBe(255);
  expect(player.at(10)[2]).toHaveLength(512);
});

test("a GDTF's own 3D model is the body: fitted to the plot box, its head turning with the beam", () => {
  const box = (w: number, h: number, d: number) => new THREE.Mesh(new THREE.BoxGeometry(w, h, d));
  // glb scenes are glTF y-up; sizes come from the GDTF, so any mesh will do here
  const meshes = { base: box(1, 1, 1), yoke: box(1, 1, 1), head: box(1, 1, 1) };
  const model = {
    parts: [
      { name: 'Base', parent: null, matrix: null, file: 'base', size: [0.3, 0.25, 0.12], axis: null },
      { name: 'Yoke', parent: 0, matrix: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, -0.12, 0, 0, 0, 1], file: 'yoke', size: [0.3, 0.2, 0.3], axis: 'pan' },
      { name: 'Head', parent: 1, matrix: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, -0.2, 0, 0, 0, 1], file: 'head', size: [0.2, 0.2, 0.25], axis: 'tilt' },
    ],
  };
  for (const hung of [true, false]) {
    const parts = gdtfBody(THREE, model, meshes, [0.4, 0.6, 0.4], { hung });
    parts.root.updateMatrixWorld(true);
    // fitted inside the 40 x 60 x 40 cm box, centred
    const fit = new THREE.Box3().setFromObject(parts.root);
    const size = fit.getSize(new THREE.Vector3());
    expect(size.x).toBeLessThanOrEqual(0.4 + 1e-6);
    expect(size.y).toBeLessThanOrEqual(0.6 + 1e-6);
    expect(Math.max(size.x / 0.4, size.y / 0.6, size.z / 0.4)).toBeCloseTo(1, 5);
    fit.getCenter(new THREE.Vector3()).toArray().forEach((v) => expect(v).toBeCloseTo(0, 5));
    // the head's beam axis (GDTF -Z of the tilt part) follows beamDirection at any pan and tilt
    for (const [pan, tilt] of [[0, 0], [90, 0], [0, 60], [45, -30], [-120, 80]]) {
      turnGdtf(parts, pan, tilt);
      parts.root.updateMatrixWorld(true);
      const q = parts.head!.getWorldQuaternion(new THREE.Quaternion());
      const drawn = new THREE.Vector3(0, 0, -1).applyQuaternion(q);
      const want = beamDirection({ moving: true, pan, tilt }, hung);
      drawn.toArray().forEach((v, i) => expect(v, `${hung ? 'hung' : 'standing'} pan ${pan} tilt ${tilt}`).toBeCloseTo(want[i], 5));
    }
  }
});
