// Many items that look exactly alike (a rig of the same pars, a row of the same speakers) are drawn
// as one InstancedMesh per part instead of one mesh per part per item (Samuel, 2026-12-25: big rigs
// on small machines). Each item's body must be built from shared pieces (the model library's base
// shapes and loaded files: `userData.shared`), and items that share a `key` must be the same shape
// and size, so every one has the same parts in the same order.
//
// `items`: [{ id, key, object }], each `object` already placed under `parent` (in its item's group).
// Items whose key has at least `least` members are taken out of their groups and drawn by
// instanced meshes added to `parent`; the rest are left as they are. Returns `hide(id, hidden)`,
// which takes one item out of the picture (looking through a projector hides its own body) and
// puts it back, and how many items are now instanced.
export function instanceAlike(THREE, parent, items, { least = 3 } = {}) {
  const byKey = new Map();
  for (const item of items) {
    if (!item.key || !item.object) continue;
    if (!byKey.has(item.key)) byKey.set(item.key, []);
    byKey.get(item.key).push(item);
  }
  parent.updateMatrixWorld(true);
  const toParent = new THREE.Matrix4().copy(parent.matrixWorld).invert();
  const slots = new Map(); // id -> [{ mesh, index, matrix }]
  let instanced = 0;
  for (const alike of byKey.values()) {
    if (alike.length < least) continue;
    const partsOf = (object) => {
      const parts = [];
      object.traverse((o) => o.isMesh && parts.push(o));
      return parts;
    };
    const first = partsOf(alike[0].object);
    const same = (parts) =>
      parts.length === first.length &&
      parts.every((p, i) => p.userData.shared && p.geometry === first[i].geometry && p.material === first[i].material);
    const all = alike.map((item) => ({ item, parts: partsOf(item.object) }));
    if (!first.length || !all.every(({ parts }) => same(parts))) continue;
    first.forEach((template, j) => {
      const mesh = new THREE.InstancedMesh(template.geometry, template.material, all.length);
      mesh.castShadow = template.castShadow;
      mesh.receiveShadow = template.receiveShadow;
      // the geometry and material stay the library's: only the instance buffers are this mesh's
      mesh.userData.shared = true;
      mesh.userData.instanced = true;
      all.forEach(({ item, parts }, k) => {
        const matrix = new THREE.Matrix4().multiplyMatrices(toParent, parts[j].matrixWorld);
        mesh.setMatrixAt(k, matrix);
        if (!slots.has(item.id)) slots.set(item.id, []);
        slots.get(item.id).push({ mesh, index: k, matrix });
      });
      mesh.instanceMatrix.needsUpdate = true;
      mesh.computeBoundingSphere();
      parent.add(mesh);
    });
    for (const { item } of all) item.object.removeFromParent();
    instanced += all.length;
  }
  const gone = new THREE.Matrix4().makeScale(0, 0, 0);
  function hide(id, hidden) {
    for (const { mesh, index, matrix } of slots.get(id) || []) {
      mesh.setMatrixAt(index, hidden ? gone : matrix);
      mesh.instanceMatrix.needsUpdate = true;
    }
  }
  return { hide, instanced };
}
