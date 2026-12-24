import { test, expect } from '@playwright/test';
import * as THREE from 'three';
import {
  VISUAL_PRESETS,
  applyPreset,
  beamDirection,
  fixtureState,
  liveFixtures,
  presetFootprint,
} from '../../src/utils/fixtureVisual';
import { createLiveLight } from '../../src/utils/liveLight3d';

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
  // settled: nothing moves, so the view needs no new frame
  expect(layer.step(0.05, [floor])).toBe(false);
  // clean air: the cone fades out, the spot stays
  layer.setHaze(0);
  layer.step(0.05, [floor]);
  expect((cone.material as THREE.ShaderMaterial).uniforms.uIntensity.value).toBe(0);
  expect(spot.visible).toBe(true);
  layer.setTargets([]);
  expect(layer.count()).toBe(0);
  expect(layer.litCount()).toBe(0);
  layer.dispose();
});
