// A fixture's body from the 3D model in its GDTF (api/app/domains/lighting/gdtf_models.py): the
// geometry tree of parts, each placed by its matrix relative to its parent, with its glb mesh scaled
// to the part's size; the part that pans and the one that tilts turn with the beam (turnGdtf).
//
// Axes. GDTF: X right, Y into the screen, Z up, drawn hanging with its front towards the viewer
// (-Y). A glb is glTF's own Y up, so a mesh is first stood on Z (glTF y -> GDTF z, glTF z -> GDTF
// -y). The view's axes (utils/liveShapes.js): x right, y up, front -z; so GDTF (X, Y, Z) -> view
// (-X, Z, Y), a half turn about the vertical that puts the GDTF front (-Y) on the view's front (-z).
// The whole body is then fitted inside the plot item's box (one scale, centred), and a standing
// fixture (not hung) is turned upside down, half about the front axis, as utils/liveShapes.js does.

const GDTF_TO_VIEW = [-1, 0, 0, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0, 0, 1];

// `model` is { parts, files } as the API gives it, `meshes` file name -> a three Object3D (the glb's
// scene; cloned here), `size` the plot item's [w, h, d] in metres. Returns parts as fixtureBody does
// ({ root, hung, lenses, yoke, head }) plus `gdtf: true`; yoke/head are the turn groups.
export function gdtfBody(THREE, model, meshes, size, { hung = false } = {}) {
  const { Box3, Group, Matrix4, Vector3 } = THREE;
  const inner = new Group(); // GDTF axes
  const groups = [];
  let yoke = null;
  let head = null;
  for (const part of model.parts || []) {
    const placed = new Group();
    placed.name = part.name || '';
    if (Array.isArray(part.matrix) && part.matrix.length === 16) {
      placed.applyMatrix4(new Matrix4().set(...part.matrix));
    }
    // pan and tilt turn about the part's own axes, under its placement
    const turn = new Group();
    placed.add(turn);
    if (part.axis === 'pan' && !yoke) yoke = turn;
    if (part.axis === 'tilt' && !head) head = turn;
    const source = part.file ? meshes[part.file] : null;
    if (source) turn.add(standMesh(THREE, source.clone(true), part.size));
    const parent = Number.isInteger(part.parent) ? groups[part.parent] : null;
    (parent || inner).add(placed);
    groups.push(turn);
  }
  const view = new Group();
  view.applyMatrix4(new Matrix4().set(...GDTF_TO_VIEW));
  view.add(inner);
  const body = new Group();
  body.add(view);
  // fit the drawn body inside the plot item's box, centred, as the box it replaces
  body.updateMatrixWorld(true);
  const box = new Box3().setFromObject(body);
  const have = box.getSize(new Vector3());
  const k = Math.min(...[0, 1, 2].map((i) => (have.getComponent(i) > 1e-6 ? size[i] / have.getComponent(i) : Infinity)));
  const scale = Number.isFinite(k) && k > 0 ? k : 1;
  const centre = box.getCenter(new Vector3());
  view.position.sub(centre.multiplyScalar(scale));
  view.scale.setScalar(scale);
  if (!hung) body.rotation.z = Math.PI;
  const root = new Group();
  root.add(body);
  return { root, hung, lenses: [], yoke, head, gdtf: true };
}

// A glb scene stood on GDTF's Z up and scaled to the part's [length X, width Y, height Z] around
// its own origin (GDTF draws a mesh around its suspension point, so it is not re-centred).
function standMesh(THREE, scene, size) {
  const { Box3, Group, Vector3 } = THREE;
  const holder = new Group();
  scene.rotation.x = Math.PI / 2; // glTF y up -> z up
  holder.add(scene);
  holder.updateMatrixWorld(true);
  const box = new Box3().setFromObject(holder);
  const have = box.getSize(new Vector3());
  const want = Array.isArray(size) ? size : [];
  holder.scale.set(
    ...[0, 1, 2].map((i) => (Number(want[i]) > 0 && have.getComponent(i) > 1e-6 ? want[i] / have.getComponent(i) : 1)),
  );
  // the meshes' geometry and materials belong to the loaded glb, shared by every fixture of the
  // type and freed with the view's model cache (the scene's rebuild must not dispose them)
  holder.traverse((o) => {
    if (o.isMesh) o.userData.shared = true;
  });
  return holder;
}

// Turn a GDTF body's pan and tilt parts (degrees from the centre), so it points where
// utils/fixtureVisual.js beamDirection sends the beam: the GDTF pan part turns about its Z, the tilt
// part about its X. A standing body is turned upside down (half about the front axis), which
// mirrors pan but not tilt (the unit test checks both against beamDirection).
export function turnGdtf(parts, pan, tilt) {
  const p = (pan * Math.PI) / 180;
  const t = (tilt * Math.PI) / 180;
  const flip = parts.hung ? 1 : -1;
  if (parts.yoke) parts.yoke.rotation.z = PAN_SIGN * flip * p;
  if (parts.head) parts.head.rotation.x = TILT_SIGN * t;
}
export const PAN_SIGN = 1;
export const TILT_SIGN = -1;
