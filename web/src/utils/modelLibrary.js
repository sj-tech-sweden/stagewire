// Stockwire product models (#418) as three.js objects for the 3D view. The models and the library that
// builds them are shared with Stockwire in @sj-tech-sweden/3d-models; this only fits them to the plan.
//
// The shared library works in centimetres with a model's front towards three's +z. Stagewire's
// front is three's -z (the plan's "up" at yaw 0), so each model is turned half a turn about the
// vertical: that keeps left and right as seen from the front (a mirror would swap them).
//
// The meshes are shared between items and rebuilds and carry userData.shared: the viewer must not
// dispose them when it clears the scene; the library's dispose() does that when the viewer closes.
import { createModelLibrary as createSharedLibrary } from '@sj-tech-sweden/3d-models/library';

// Shiny metal without anything to mirror turns black, so it is drawn duller.
const DULL_METAL = 0.45;

// Draw a surface without the library's own textures and reflections, which every pixel of it pays
// for. The pictures in an uploaded file are what it looks like, so those stay.
export function plainSurface(material) {
  material.envMap = null;
  if (material.metalness > DULL_METAL) material.metalness = DULL_METAL;
  if (material.map?.isCanvasTexture) {
    material.map = null;
    material.bumpMap = null;
  }
}

export function createModelLibrary(THREE, options) {
  // the library keeps a set of materials per role, so both ways of drawing can exist side by side
  const library = createSharedLibrary(THREE, { ...options, look: (material, role) => role === 'plain' && plainSurface(material) });
  let role;

  // The object to draw for `model` (from /stockwire/product-models) in an item of `sizeCm`
  // ({ w: across, d: deep, h: up }), centred on the item's middle like its box; null for a box.
  // An uploaded file draws its fallback (or nothing: null) until it has loaded.
  function objectFor(model, { w, d, h }) {
    if (!model) return null;
    const object = library.objectFor({
      base: model.base,
      paint: model.paint || undefined, // the colour of its cloth or lacquer
      fileId: model.file_id,
      fit: model.fit,
      turn: Number(model.turn) || 0,
      sx: w,
      sy: d,
      sz: h,
    }, role);
    if (!object) return null;
    object.scale.setScalar(0.01);
    object.rotation.y = Math.PI;
    return object;
  }

  return {
    objectFor,
    // 'full' or 'simple' (no textures, no reflections), for what objectFor gives from now on
    setSurfaces: (surfaces) => { role = surfaces === 'simple' ? 'plain' : undefined; },
    loading: library.loading,
    setReflections: library.setReflections,
    dispose: library.dispose,
  };
}
