// Fixture bodies for live light in the 3D view, built to the plot item's size (metres, centred on
// the origin, three axes: x right, y up, front -z), for the shapes the par can of @sj-tech-sweden/3d-models
// does not cover:
// - a moving head in three parts, base, yoke and head, so the drawn head turns with pan and tilt
//   (`turnHead`) the same way the beam does (utils/fixtureVisual.js beamDirection);
// - a bar with one lens per pixel cell along its length (`cellOrigins` gives the beams' origins);
// - a strobe: a box with a wide flat lens.
// The lenses are their own materials so the view can light them in the fixture's colour.

import { turnGdtf } from './gdtfModel';

const CABINET = 0x2f3236;
const HEAD = 0x3b3e44;
const LENS = 0x9fc4e8;

// Where a moving head's head sits: a quarter of its height from the middle, away from the base.
export const headCentre = (h, hung) => (hung ? -h : h) / 4;

// The axis a bar's cells run along: its longest side across the front (x, or y when it stands up).
const barAxis = (size) => (size[1] > size[0] ? 1 : 0);

// The cells' lens centres on a bar's front face, in its own axes.
export function cellOrigins(size, n) {
  const axis = barAxis(size);
  const length = size[axis];
  return Array.from({ length: n }, (_, i) => {
    const p = [0, 0, -size[2] / 2];
    p[axis] = -length / 2 + ((i + 0.5) * length) / n;
    return p;
  });
}

// Turn a moving head's yoke and head (built by fixtureBody) to pan and tilt (degrees from the
// centre). A hung head is drawn upside down (turned half about z), which mirrors pan.
export function turnHead(parts, pan, tilt) {
  if (parts?.gdtf) return turnGdtf(parts, pan, tilt);
  if (!parts?.yoke) return;
  const p = (pan * Math.PI) / 180;
  parts.yoke.rotation.y = parts.hung ? -p : p;
  parts.head.rotation.x = (-tilt * Math.PI) / 180;
}

export function fixtureBody(THREE, kind, size, { hung = false, cells = 0 } = {}) {
  const { BoxGeometry, CylinderGeometry, Group, Mesh, MeshStandardMaterial } = THREE;
  const [w, h, d] = size;
  const mat = (color, extra = {}) => new MeshStandardMaterial({ color, roughness: 0.7, metalness: 0.2, ...extra });
  const box = (sx, sy, sz, color, at = [0, 0, 0]) => {
    const m = new Mesh(new BoxGeometry(sx, sy, sz), mat(color));
    m.position.set(...at);
    return m;
  };
  const root = new Group();
  const parts = { root, hung, lenses: [] };
  const lensMaterial = () => mat(LENS, { emissive: 0x000000, roughness: 0.3 });

  if (kind === 'moving_head') {
    const body = new Group();
    const baseH = h * 0.22;
    body.add(box(w * 0.9, baseH, d * 0.8, CABINET, [0, -h / 2 + baseH / 2, 0]));
    const yoke = new Group();
    yoke.position.set(0, -h / 2 + baseH, 0);
    const lift = headCentre(h, false) - yoke.position.y;
    const arm = w * 0.14;
    yoke.add(box(w, h * 0.04, d * 0.36, CABINET, [0, h * 0.02, 0]));
    for (const side of [-1, 1]) {
      yoke.add(box(arm, lift + h * 0.1, d * 0.34, 0x34373c, [(side * (w - arm)) / 2, (lift + h * 0.1) / 2, 0]));
    }
    const head = new Group();
    head.position.set(0, lift, 0);
    const radius = Math.min((w - 2 * arm) * 0.48, d * 0.45);
    const length = Math.min(h * 0.42, radius * 2.4);
    const can = new Mesh(new CylinderGeometry(radius, radius * 0.85, length, 24), mat(HEAD));
    head.add(can);
    const lens = new Mesh(new CylinderGeometry(radius * 0.8, radius * 0.8, length * 0.04, 24), lensMaterial());
    lens.position.y = length / 2;
    head.add(lens);
    parts.lenses.push(lens);
    yoke.add(head);
    body.add(yoke);
    if (hung) body.rotation.z = Math.PI;
    root.add(body);
    Object.assign(parts, { yoke, head });
    return parts;
  }

  if (kind === 'bar') {
    root.add(box(w, h, d, CABINET));
    const n = Math.max(1, cells);
    const axis = barAxis(size);
    const across = axis === 0 ? h : w;
    const step = size[axis] / n;
    for (const p of cellOrigins(size, n)) {
      const sx = axis === 0 ? step * 0.8 : across * 0.7;
      const sy = axis === 0 ? across * 0.7 : step * 0.8;
      const lens = new Mesh(new BoxGeometry(sx, sy, Math.max(0.004, d * 0.04)), lensMaterial());
      lens.position.set(p[0], p[1], p[2] - d * 0.01);
      root.add(lens);
      parts.lenses.push(lens);
    }
    return parts;
  }

  // a strobe: a box with a wide flat lens across most of its front
  root.add(box(w, h, d, CABINET));
  const lens = new Mesh(new BoxGeometry(w * 0.86, h * 0.7, Math.max(0.004, d * 0.04)), lensMaterial());
  lens.position.set(0, 0, -d / 2 - d * 0.01);
  root.add(lens);
  parts.lenses.push(lens);
  return parts;
}

// Light a body's lenses: one colour for all, or one per lens (a bar's cells). `shown` 0..1.
export function lightLenses(parts, states) {
  if (!parts?.lenses?.length) return;
  parts.lenses.forEach((lens, i) => {
    const s = states[Math.min(i, states.length - 1)];
    if (!s) return;
    const k = Math.min(1, s.shown * 1.4);
    lens.material.emissive.setRGB(s.colour[0] * k, s.colour[1] * k, s.colour[2] * k);
  });
}
