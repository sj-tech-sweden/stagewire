// Turns Stockwire product models (#418) into three.js objects for the 3D view: the models that come
// with Stockwire (built from simple shapes, utils/baseModels.js) and uploaded .glb files. A port of
// stockwire-rental's warehouse-models.js, without its instancing and textures (a plot has tens of
// items, not thousands).
//
// Axes: Stockwire builds a model with x to the right, y to the front, z up, from the middle of its
// floor, and draws it with the front towards three's +z. Stagewire's front is three's -z (the plan's
// "up" at yaw 0), so each model is turned half a turn about the vertical: that keeps left and right
// as seen from the front (a mirror would swap them). A model's own `turn` (0/90/180/270) turns it
// further, the same way Stockwire does.
//
// Everything built here is cached in the library and shared between items and rebuilds, so the
// meshes carry userData.shared: the viewer must not dispose them when it clears the scene; the
// library's dispose() does that when the viewer closes.
import { baseModelShapes, hasBaseModel } from './baseModels';

const FINISH = {
  plain: { roughness: 0.75, metalness: 0.05 },
  laminate: { roughness: 0.7, metalness: 0.05 },
  metal: { roughness: 0.4, metalness: 0.45 },
  grille: { roughness: 0.6, metalness: 0.2 },
  screen: { roughness: 0.2, metalness: 0.1 },
};
// Shiny metal only mirrors its surroundings, and there are none here: past this it turns black.
const MAX_METALNESS = 0.45;
const FLAT = 1e-6;

// How big an uploaded model is drawn: `size` is the model's own bounding box and `room` the
// item's (both [across, up, deep]). Contain keeps the model's shape and fits it inside; stretch
// fills the room. (Same as Stockwire's fitScale.)
export function fitScale(size, room, fit) {
  const each = size.map((length, i) => (length > FLAT ? room[i] / length : null));
  const known = each.filter((value) => value != null);
  if (!known.length) return [1, 1, 1];
  const uniform = Math.min(...known);
  return each.map((value) => (fit === 'stretch' ? (value ?? uniform) : uniform));
}

// A model turned a quarter has its width along the item's depth.
export const acrossAndDeep = (turn, w, d) => (Math.round((turn || 0) / 90) % 2 ? [d, w] : [w, d]);

export function createModelLibrary(THREE, { mergeGeometries, loadFile, onChange }) {
  const bases = new Map(); // `${key}|${w}|${d}|${h}` -> [mesh pieces]
  const files = new Map(); // file id -> { state: 'loading' | 'ready' | 'failed', template }
  const materials = new Map();
  let disposed = false;

  function finishMaterial(finish) {
    if (!materials.has(finish)) {
      materials.set(finish, new THREE.MeshStandardMaterial({ ...(FINISH[finish] || FINISH.plain), vertexColors: true }));
    }
    return materials.get(finish);
  }

  // One shape in centimetres, in Stockwire's three axes (front +z); the item group turns it.
  function shapeGeometry(shape) {
    let geometry;
    if (shape.form === 'box') {
      geometry = new THREE.BoxGeometry(shape.sx, shape.sz, shape.sy);
      geometry.translate(shape.x, shape.z, shape.y);
    } else if (shape.form === 'ball') {
      geometry = new THREE.SphereGeometry(0.5, 10, 6);
      geometry.scale(shape.sx, shape.sz, shape.sy);
      geometry.translate(shape.x, shape.z, shape.y);
    } else {
      const from = new THREE.Vector3(shape.from[0], shape.from[2], shape.from[1]);
      const to = new THREE.Vector3(shape.to[0], shape.to[2], shape.to[1]);
      const along = to.clone().sub(from);
      geometry = new THREE.CylinderGeometry(shape.r2, shape.r, along.length(), shape.r > 4 ? 20 : 8);
      geometry.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), along.normalize()));
      const middle = from.add(to).multiplyScalar(0.5);
      geometry.translate(middle.x, middle.y, middle.z);
    }
    // Indexed and non-indexed geometries can't be merged together.
    if (geometry.index) geometry = geometry.toNonIndexed();
    const color = new THREE.Color(shape.color);
    const colors = new Float32Array(geometry.attributes.position.count * 3);
    for (let i = 0; i < colors.length; i += 3) colors.set([color.r, color.g, color.b], i);
    geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    for (const name of Object.keys(geometry.attributes)) {
      if (!['position', 'normal', 'color'].includes(name)) geometry.deleteAttribute(name);
    }
    return geometry;
  }

  function basePieces(key, w, d, h) {
    const id = `${key}|${Math.round(w)}|${Math.round(d)}|${Math.round(h)}`;
    if (!bases.has(id)) {
      const byFinish = new Map();
      for (const shape of baseModelShapes(key, { w, d, h })) {
        if (!byFinish.has(shape.finish)) byFinish.set(shape.finish, []);
        byFinish.get(shape.finish).push(shapeGeometry(shape));
      }
      const pieces = [...byFinish].map(([finish, geometries]) => {
        const geometry = mergeGeometries(geometries);
        for (const one of geometries) one.dispose();
        return { geometry, material: finishMaterial(finish) };
      });
      bases.set(id, pieces);
    }
    return bases.get(id);
  }

  function fileTemplate(root) {
    root.updateMatrixWorld(true);
    const bounds = new THREE.Box3();
    const pieces = [];
    root.traverse((node) => {
      if (!node.isMesh || !node.geometry?.attributes?.position) return;
      node.geometry.computeBoundingBox();
      bounds.union(node.geometry.boundingBox.clone().applyMatrix4(node.matrixWorld));
      const material = node.material.clone();
      if (material.metalness > MAX_METALNESS) material.metalness = MAX_METALNESS;
      if (node.matrixWorld.determinant() < 0) material.side = THREE.DoubleSide; // inside out
      pieces.push({ geometry: node.geometry, material, matrix: node.matrixWorld.clone() });
    });
    if (!pieces.length || bounds.isEmpty()) return null;
    const size = bounds.getSize(new THREE.Vector3());
    return { pieces, size: [size.x, size.y, size.z], middle: bounds.getCenter(new THREE.Vector3()), floor: bounds.min.y };
  }

  async function load(fileId) {
    const entry = { state: 'loading', template: null };
    files.set(fileId, entry);
    try {
      const [buffer, { GLTFLoader }] = await Promise.all([loadFile(fileId), import('three/examples/jsm/loaders/GLTFLoader.js')]);
      const gltf = await new GLTFLoader().parseAsync(buffer, '');
      entry.template = fileTemplate(gltf.scene);
      entry.state = entry.template ? 'ready' : 'failed';
    } catch {
      entry.state = 'failed';
    }
    if (!disposed) onChange?.();
  }

  // The object to draw for `model` (from /stockwire/product-models) in an item of `sizeCm`
  // ({ w: across, d: deep, h: up }), centred on the item's middle like its box; null for a box.
  // An uploaded file draws its fallback (or nothing: null) until it has loaded.
  function objectFor(model, sizeCm) {
    if (!model) return null;
    const turn = Number(model.turn) || 0;
    const [w, d] = acrossAndDeep(turn, sizeCm.w, sizeCm.d);
    const h = sizeCm.h;
    const inner = new THREE.Group();
    let built = false;
    if (model.file_id) {
      if (!files.has(model.file_id)) void load(model.file_id);
      const { template } = files.get(model.file_id);
      if (template) {
        const holder = new THREE.Group();
        holder.scale.set(...fitScale(template.size, [w, h, d], model.fit));
        const shift = new THREE.Group();
        shift.position.set(-template.middle.x, -template.floor, -template.middle.z);
        for (const piece of template.pieces) {
          const mesh = new THREE.Mesh(piece.geometry, piece.material);
          mesh.matrixAutoUpdate = false;
          mesh.matrix.copy(piece.matrix);
          mesh.userData.shared = true;
          shift.add(mesh);
        }
        holder.add(shift);
        inner.add(holder);
        built = true;
      }
    }
    if (!built && hasBaseModel(model.base)) {
      for (const piece of basePieces(model.base, w, d, h)) {
        const mesh = new THREE.Mesh(piece.geometry, piece.material);
        mesh.userData.shared = true;
        inner.add(mesh);
      }
      built = true;
    }
    if (!built) return null;
    // centimetres to metres, floor to the item's middle, and Stockwire's front (+z) to ours (-z)
    const outer = new THREE.Group();
    outer.scale.setScalar(0.01);
    outer.position.y = -h / 200;
    inner.rotation.y = Math.PI - (turn * Math.PI) / 180;
    outer.add(inner);
    return outer;
  }

  return {
    objectFor,
    loading: () => [...files.values()].some((entry) => entry.state === 'loading'),
    dispose() {
      disposed = true;
      for (const pieces of bases.values()) for (const piece of pieces) piece.geometry.dispose();
      bases.clear();
      for (const { template } of files.values()) {
        for (const piece of template?.pieces || []) {
          piece.geometry.dispose();
          piece.material.dispose();
        }
      }
      files.clear();
      for (const material of materials.values()) material.dispose();
      materials.clear();
    },
  };
}
