import { test, expect } from '@playwright/test';
import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { acrossAndDeep, createModelLibrary, fitScale } from '../../src/utils/modelLibrary';
import { BASE_MODELS, baseModelShapes } from '../../src/utils/baseModels';

// #418: Stockwire product models in the 3D view. Covers the fit maths, a built-in model built at
// the item's size and turned to Stagewire's front, an uploaded .glb (contain and stretch, drawn as
// its fallback until it has loaded) and that a box stays a box.

// A .glb holding one mesh whose bounds are x -1..1, y 0..1, z -0.5..0.5 (2 x 1 x 1 units).
function boxGlb(): ArrayBuffer {
  const positions = new Float32Array([-1, 0, -0.5, 1, 0, -0.5, 1, 1, 0.5, -1, 1, 0.5]);
  const indices = new Uint16Array([0, 1, 2, 0, 2, 3]);
  const bin = new Uint8Array(positions.byteLength + indices.byteLength);
  bin.set(new Uint8Array(positions.buffer), 0);
  bin.set(new Uint8Array(indices.buffer), positions.byteLength);
  const json = {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 }, indices: 1 }] }],
    buffers: [{ byteLength: bin.byteLength }],
    bufferViews: [
      { buffer: 0, byteOffset: 0, byteLength: positions.byteLength },
      { buffer: 0, byteOffset: positions.byteLength, byteLength: indices.byteLength },
    ],
    accessors: [
      { bufferView: 0, componentType: 5126, count: 4, type: 'VEC3', min: [-1, 0, -0.5], max: [1, 1, 0.5] },
      { bufferView: 1, componentType: 5123, count: 6, type: 'SCALAR' },
    ],
  };
  const pad = (bytes: Uint8Array, fill: number) => {
    const out = new Uint8Array(Math.ceil(bytes.length / 4) * 4).fill(fill);
    out.set(bytes);
    return out;
  };
  const jsonBytes = pad(new TextEncoder().encode(JSON.stringify(json)), 0x20);
  const binBytes = pad(bin, 0);
  const total = 12 + 8 + jsonBytes.length + 8 + binBytes.length;
  const out = new DataView(new ArrayBuffer(total));
  out.setUint32(0, 0x46546c67, true); // glTF
  out.setUint32(4, 2, true);
  out.setUint32(8, total, true);
  out.setUint32(12, jsonBytes.length, true);
  out.setUint32(16, 0x4e4f534a, true); // JSON
  new Uint8Array(out.buffer, 20).set(jsonBytes);
  out.setUint32(20 + jsonBytes.length, binBytes.length, true);
  out.setUint32(24 + jsonBytes.length, 0x004e4942, true); // BIN
  new Uint8Array(out.buffer, 28 + jsonBytes.length).set(binBytes);
  return out.buffer;
}

const boundsOf = (object: THREE.Object3D) => {
  object.updateMatrixWorld(true);
  return new THREE.Box3().setFromObject(object);
};

test('fit and turn maths match Stockwire', () => {
  // a 2 x 1 x 1 model in a 100 x 100 x 100 room: contain keeps its shape, stretch fills the room
  expect(fitScale([2, 1, 1], [100, 100, 100], 'contain')).toEqual([50, 50, 50]);
  expect(fitScale([2, 1, 1], [100, 100, 100], 'stretch')).toEqual([50, 100, 100]);
  // a flat model has no height to scale: it takes the uniform factor
  expect(fitScale([2, 0, 1], [100, 100, 100], 'stretch')).toEqual([50, 50, 100]);
  expect(fitScale([0, 0, 0], [1, 1, 1], 'contain')).toEqual([1, 1, 1]);
  // a quarter turn puts the model's width along the item's depth
  expect(acrossAndDeep(0, 120, 60)).toEqual([120, 60]);
  expect(acrossAndDeep(90, 120, 60)).toEqual([60, 120]);
  expect(acrossAndDeep(180, 120, 60)).toEqual([120, 60]);
  // every built-in model but the plain box builds shapes
  for (const key of BASE_MODELS.filter((k) => k !== 'box')) {
    expect(baseModelShapes(key, { w: 60, d: 50, h: 100 }).length, key).toBeGreaterThan(0);
  }
});

test('built-in and uploaded models are drawn at the item size, centred like its box', async () => {
  let changed = 0;
  const glb = boxGlb();
  const library = createModelLibrary(THREE, {
    mergeGeometries,
    loadFile: async () => glb,
    onChange: () => (changed += 1),
  });
  const item = { w: 60, d: 50, h: 100 }; // cm

  // no model, or a plain box: the viewer keeps its box
  expect(library.objectFor(null, item)).toBeNull();
  expect(library.objectFor({ base: 'box', turn: 0 }, item)).toBeNull();

  // a built-in speaker fills the item: 0.6 x 1.0 x 0.5 m, from -h/2 to +h/2 around the middle
  const speaker = library.objectFor({ base: 'speaker', turn: 0 }, item)!;
  const b = boundsOf(speaker);
  expect(b.max.x - b.min.x).toBeCloseTo(0.6, 2);
  expect(b.max.y - b.min.y).toBeLessThanOrEqual(1.0001);
  expect(b.min.y).toBeCloseTo(-0.5, 2);
  expect(b.max.z - b.min.z).toBeLessThanOrEqual(0.5001);
  // Stockwire's front (+z) is turned to Stagewire's (-z)
  expect(speaker.children[0].rotation.y).toBeCloseTo(Math.PI);
  // a quarter-turned model is built with width and depth swapped, so it still fills the item
  const turned = boundsOf(library.objectFor({ base: 'speaker', turn: 90 }, item)!);
  expect(turned.max.x - turned.min.x).toBeCloseTo(0.6, 2);
  // the same model at the same size is built once and shared
  const again = library.objectFor({ base: 'speaker', turn: 0 }, item)!;
  const meshes = (o: THREE.Object3D) => {
    const out: THREE.Mesh[] = [];
    o.traverse((n) => (n as THREE.Mesh).isMesh && out.push(n as THREE.Mesh));
    return out;
  };
  expect(meshes(again)[0].geometry).toBe(meshes(speaker)[0].geometry);
  expect(meshes(again).every((m) => m.userData.shared)).toBe(true);

  // an uploaded file: its fallback (a flight case) while it loads, nothing for a non-case
  const caseWhileLoading = library.objectFor({ file_id: 7, fit: 'contain', turn: 0, base: 'flight_case' }, item);
  expect(caseWhileLoading).not.toBeNull();
  expect(library.objectFor({ file_id: 7, fit: 'stretch', turn: 0, base: null }, item)).toBeNull();
  expect(library.loading()).toBe(true);
  await expect.poll(() => library.loading()).toBe(false);
  expect(changed).toBe(1); // the viewer redraws once it is in

  // contain: the 2:1:1 model keeps its shape inside 60 x 100 x 50 (width limits it) -> 0.6 x 0.3 x 0.3 m
  const contained = boundsOf(library.objectFor({ file_id: 7, fit: 'contain', turn: 0 }, item)!);
  expect(contained.max.x - contained.min.x).toBeCloseTo(0.6, 3);
  expect(contained.max.y - contained.min.y).toBeCloseTo(0.3, 3);
  expect(contained.max.z - contained.min.z).toBeCloseTo(0.3, 3);
  expect(contained.min.y).toBeCloseTo(-0.5, 3); // standing on the item's floor
  expect((contained.max.x + contained.min.x) / 2).toBeCloseTo(0, 3);
  // stretch fills the item
  const stretched = boundsOf(library.objectFor({ file_id: 7, fit: 'stretch', turn: 0 }, item)!);
  expect(stretched.max.x - stretched.min.x).toBeCloseTo(0.6, 3);
  expect(stretched.max.y - stretched.min.y).toBeCloseTo(1, 3);
  expect(stretched.max.z - stretched.min.z).toBeCloseTo(0.5, 3);

  // a file that fails to load falls back for good, and doesn't throw
  const broken = createModelLibrary(THREE, { mergeGeometries, loadFile: async () => new ArrayBuffer(8) });
  broken.objectFor({ file_id: 9, fit: 'contain', turn: 0, base: null }, item);
  await expect.poll(() => broken.loading()).toBe(false);
  expect(broken.objectFor({ file_id: 9, fit: 'contain', turn: 0, base: 'flight_case' }, item)).not.toBeNull();
  library.dispose();
  broken.dispose();
});
