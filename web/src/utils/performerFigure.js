// A performer in the 3D view: a simple 1.75 m figure with arms, legs, a face and hair, posed for
// what they do on stage (singing at a mic stand, playing guitar, keys, drums ...) with the gear they
// hold. Light lands on it and it throws shadows, so face light and the shadow a performer casts can
// be judged. Plain three.js shapes, no model files.
//
// The figure's own axes: y up, feet at y = 0, facing +z (towards the audience when the plot item is
// not turned). Metres.

export const PERFORMER_ROLES = ['standing', 'singer', 'singer_guitar', 'guitar', 'bass', 'keys', 'drums', 'presenter'];
export const DEFAULT_ROLE = 'standing';

// What each role holds and where the hands go. Hands are placed where the job needs them (on the
// mic, on the guitar's neck, on the keys) in the figure's axes, and the arm is solved to reach
// there (`armJoints`, two bones with the elbow bent down and out): easier to get right than angles.
// Right is -x (the figure faces +z). A seated figure's hands are given seated.
const RELAXED = { right: [-0.26, 0.86, 0.05], left: [0.26, 0.86, 0.05] };
const GUITAR_HANDS = { right: [-0.04, 1.02, 0.24], left: [0.4, 1.18, 0.2] };
const POSES = {
  standing: { hands: RELAXED },
  // the right hand on the mic in its stand
  singer: { hands: { right: [-0.035, 1.43, 0.27], left: [0.27, 0.9, 0.08] }, props: ['micStand'] },
  singer_guitar: { hands: GUITAR_HANDS, props: ['micStand', 'guitar'] },
  guitar: { hands: GUITAR_HANDS, props: ['guitar'] },
  bass: { hands: { right: [-0.04, 1.02, 0.24], left: [0.49, 1.22, 0.2] }, props: ['bass'] },
  keys: { hands: { right: [-0.2, 1.0, 0.42], left: [0.2, 1.0, 0.42] }, props: ['keys'] },
  // sticks over the toms and the snare
  drums: { seated: true, hands: { right: [-0.08, 0.86, 0.42], left: [0.2, 0.82, 0.38] }, props: ['drums'] },
  // a handheld mic at the mouth
  presenter: { hands: { right: [-0.04, 1.47, 0.17], left: [0.25, 0.9, 0.06] }, props: ['handMic'] },
};

export function roleOf(device) {
  const role = device?.attributes?.performer_role;
  return PERFORMER_ROLES.includes(role) ? role : DEFAULT_ROLE;
}

// Body sizes (metres)
const SHOULDER_Y = 1.43;
const SHOULDER_X = 0.2;
const UPPER_ARM = 0.29;
const FOREARM = 0.27;
const HIP_Y = 0.92;
const SEAT_Y = 0.5;
// how far a seated figure's upper body is lowered onto the stool
const SEATED_DROP = HIP_Y - SEAT_Y - 0.08;

const sub = (a, b) => a.map((v, i) => v - b[i]);
const addv = (a, b) => a.map((v, i) => v + b[i]);
const scale = (a, k) => a.map((v) => v * k);
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const norm = (a) => scale(a, 1 / (Math.hypot(...a) || 1));

// The shoulder, elbow and hand of one arm reaching for `target` (pure, unit tested). side: -1
// right, +1 left. A hand out of reach stops at the end of the straight arm, towards the target.
export function armJoints(side, target, seated = false) {
  const shoulder = [side * SHOULDER_X, SHOULDER_Y - (seated ? SEATED_DROP : 0), 0];
  const reach = UPPER_ARM + FOREARM;
  const to = sub(target, shoulder);
  const d = Math.min(reach * 0.999, Math.max(Math.abs(UPPER_ARM - FOREARM) + 0.01, Math.hypot(...to)));
  const dir = norm(to);
  const hand = addv(shoulder, scale(dir, d));
  // the elbow: on the circle where the two bones meet, on the side the pole points to (down,
  // a little out and back, as elbows rest)
  const a = (UPPER_ARM ** 2 - FOREARM ** 2 + d * d) / (2 * d);
  const h = Math.sqrt(Math.max(0, UPPER_ARM ** 2 - a * a));
  const pole = [side * 0.55, -1, -0.35];
  const across = norm(sub(pole, scale(dir, dot(pole, dir))));
  const elbow = addv(addv(shoulder, scale(dir, a)), scale(across, h));
  return { shoulder, elbow, hand };
}

// Colours: a shirt per role so a band reads as a band; all mid tones, so coloured light shows.
const SHIRTS = {
  standing: 0x8d9aa6,
  singer: 0xa88fb4,
  singer_guitar: 0x9aa98a,
  guitar: 0x8fa3b8,
  bass: 0xb49a84,
  keys: 0x8bb0aa,
  drums: 0xa6a089,
  presenter: 0xb8a28c,
};

// How a performer looks, so the crew can tell who is who: set per Performer in the inspector
// (`attributes.performer_look`, every key optional) over these defaults, which are the look every
// performer had before. Colours of clothes are #rrggbb; skin and hair pick from named shades.
export const SKIN_TONES = { light: 0xf1d3bf, medium_light: 0xd2b49c, medium: 0xb48a6a, medium_dark: 0x8d5f43, dark: 0x5c3d2e };
export const HAIR_COLOURS = {
  black: 0x1c1714,
  dark_brown: 0x3b2a20,
  brown: 0x6b4a2e,
  blonde: 0xcfb17a,
  red: 0x9a4a24,
  grey: 0x9a9a9a,
  white: 0xe0ddd6,
};
export const HAIR_STYLES = ['short', 'long', 'ponytail', 'bun', 'bald'];
export const BUILDS = { slim: 0.86, average: 1, broad: 1.18 };
const DEFAULT_TROUSERS = '#3c4450';
const hex = (n) => `#${n.toString(16).padStart(6, '0')}`;
const isHex = (v) => typeof v === 'string' && /^#[0-9a-f]{6}$/i.test(v);

// The whole look of a performer item: what it set, the defaults for the rest (pure).
export function lookOf(device, role = roleOf(device)) {
  const look = device?.attributes?.performer_look || {};
  const pick = (value, allowed, fallback) => (allowed.includes(value) ? value : fallback);
  return {
    shirt: isHex(look.shirt) ? look.shirt.toLowerCase() : hex(SHIRTS[role] ?? SHIRTS.standing),
    trousers: isHex(look.trousers) ? look.trousers.toLowerCase() : DEFAULT_TROUSERS,
    skin: pick(look.skin, Object.keys(SKIN_TONES), 'medium_light'),
    hair_style: pick(look.hair_style, HAIR_STYLES, 'short'),
    hair_colour: pick(look.hair_colour, Object.keys(HAIR_COLOURS), 'dark_brown'),
    build: pick(look.build, Object.keys(BUILDS), 'average'),
    beard: look.beard === true,
    glasses: look.glasses === true,
  };
}

// The figure as a THREE.Group. `name` (optional) floats over the head as a label; `look` is
// lookOf()'s shape (defaults when left out).
// `detail: 'simple'` (a lower detail level, utils/frameRate.js DETAIL) draws the same person with
// about half the segments round every part; mergeByMaterial's minSize then leaves the small parts out.
const half = (n, least) => Math.max(least, Math.round(n / 2));
const SIMPLE = {
  SphereGeometry: (r, w = 32, h = 16, ...rest) => [r, half(w, 6), half(h, 4), ...rest],
  CylinderGeometry: (a, b, h, radial = 32, ...rest) => [a, b, h, half(radial, 6), ...rest],
  CapsuleGeometry: (r, l, cap = 4, radial = 8, ...rest) => [r, l, half(cap, 2), half(radial, 6), ...rest],
  TorusGeometry: (r, tube, radial = 12, tubular = 48, ...rest) => [r, tube, half(radial, 4), half(tubular, 8), ...rest],
};
function geometries(THREE, detail) {
  const out = {};
  for (const [name, args] of Object.entries(SIMPLE)) {
    const G = THREE[name];
    out[name] = detail === 'simple' ? class extends G { constructor(...a) { super(...args(...a)); } } : G;
  }
  return out;
}

export function performerFigure(THREE, role = DEFAULT_ROLE, { name = '', look = null, detail = 'full' } = {}) {
  const pose = POSES[role] || POSES[DEFAULT_ROLE];
  const l = look || lookOf(null, role);
  const { Group, Mesh, MeshStandardMaterial, BoxGeometry } = THREE;
  const { SphereGeometry, CylinderGeometry, CapsuleGeometry, TorusGeometry } = geometries(THREE, detail);
  const mat = (color, roughness = 0.85, metalness = 0) => new MeshStandardMaterial({ color, roughness, metalness });
  const skin = mat(SKIN_TONES[l.skin] ?? SKIN_TONES.medium_light, 0.7);
  const shirt = mat(new THREE.Color(l.shirt));
  const trousers = mat(new THREE.Color(l.trousers));
  const shoes = mat(0x1e1e22, 0.6);
  const hair = mat(HAIR_COLOURS[l.hair_colour] ?? HAIR_COLOURS.dark_brown, 0.9);
  const build = BUILDS[l.build] ?? 1;
  const dark = mat(0x1b1410, 0.5);
  const white = mat(0xf2efe9, 0.4);
  const lips = mat(0x9c5a52, 0.6);
  const metal = mat(0x9ea4aa, 0.35, 0.6);
  const black = mat(0x18181b, 0.5);

  const root = new Group();
  root.userData.performer = role;
  const add = (parent, geometry, material, [x, y, z] = [0, 0, 0]) => {
    const m = new Mesh(geometry, material);
    m.position.set(x, y, z);
    parent.add(m);
    return m;
  };
  // the body above the hips moves down onto the stool for a seated player
  const upper = new Group();
  const drop = pose.seated ? SEATED_DROP : 0;
  upper.position.y = -drop;
  root.add(upper);

  // --- legs and feet
  for (const side of [-1, 1]) {
    const x = side * 0.1;
    if (pose.seated) {
      // thigh forward on the stool, shin down to the floor, foot flat (on a pedal)
      const thigh = add(root, new CapsuleGeometry(0.075, 0.34, 4, 10), trousers, [x, SEAT_Y + 0.03, 0.2]);
      thigh.rotation.x = Math.PI / 2;
      add(root, new CapsuleGeometry(0.06, 0.38, 4, 10), trousers, [x, 0.3, 0.4]);
      add(root, new BoxGeometry(0.1, 0.07, 0.26), shoes, [x, 0.035, 0.46]);
    } else {
      add(root, new CapsuleGeometry(0.075, 0.36, 4, 10), trousers, [x, 0.73, 0]);
      add(root, new CapsuleGeometry(0.06, 0.36, 4, 10), trousers, [x, 0.3, 0]);
      add(root, new BoxGeometry(0.1, 0.07, 0.26), shoes, [x, 0.035, 0.05]);
    }
  }
  // --- hips, torso, neck
  add(upper, new BoxGeometry(0.34, 0.18, 0.2), trousers, [0, HIP_Y + 0.03, 0]);
  const torso = add(upper, new CylinderGeometry(0.2, 0.16, 0.5, 16), shirt, [0, 1.22, 0]);
  torso.scale.set(build, 1, 0.62 * build);
  const chest = add(upper, new SphereGeometry(0.2, 16, 10), shirt, [0, 1.41, 0]);
  chest.scale.set(build, 0.45, 0.62 * build);
  add(upper, new CylinderGeometry(0.048, 0.055, 0.09, 10), skin, [0, 1.5, 0]);

  // --- head and face
  const head = new Group();
  head.position.set(0, 1.62, 0);
  upper.add(head);
  const skull = add(head, new SphereGeometry(0.105, 20, 16), skin);
  skull.scale.set(1, 1.18, 1.02);
  // hair: a cap over the top and the back (none when bald), and what the style adds behind
  if (l.hair_style !== 'bald') {
    const cap = add(head, new SphereGeometry(0.112, 20, 12, 0, Math.PI * 2, 0, Math.PI * 0.55), hair, [0, 0.02, -0.008]);
    cap.scale.set(1, 1.15, 1.05);
    cap.rotation.x = -0.35;
  }
  if (l.hair_style === 'long') {
    // down the back to the shoulders, and over the ears
    const back = add(head, new CapsuleGeometry(0.1, 0.16, 4, 12), hair, [0, -0.08, -0.045]);
    back.scale.set(1.08, 1, 0.55);
    for (const side of [-1, 1]) add(head, new CapsuleGeometry(0.03, 0.12, 4, 8), hair, [side * 0.095, -0.05, -0.005]);
  }
  if (l.hair_style === 'ponytail') {
    const tail = add(head, new CapsuleGeometry(0.03, 0.17, 4, 8), hair, [0, -0.06, -0.13]);
    tail.rotation.x = -0.35;
  }
  if (l.hair_style === 'bun') add(head, new SphereGeometry(0.05, 12, 10), hair, [0, 0.1, -0.08]);
  if (l.beard) {
    // round the jaw and chin, under the mouth
    const beard = add(head, new SphereGeometry(0.1, 16, 10, 0, Math.PI * 2, Math.PI * 0.55, Math.PI * 0.45), hair, [0, -0.01, 0.012]);
    beard.scale.set(1.02, 1.25, 1.05);
  }
  if (l.glasses) {
    const frame = black;
    for (const side of [-1, 1]) {
      add(head, new TorusGeometry(0.023, 0.0035, 6, 18), frame, [side * 0.039, 0.02, 0.113]);
      const arm = add(head, new BoxGeometry(0.004, 0.004, 0.1), frame, [side * 0.06, 0.022, 0.065]);
      arm.rotation.y = side * 0.25;
    }
    add(head, new BoxGeometry(0.03, 0.004, 0.004), frame, [0, 0.025, 0.114]);
  }
  for (const side of [-1, 1]) {
    // eyes: white with a dark iris, under a brow
    add(head, new SphereGeometry(0.017, 10, 8), white, [side * 0.038, 0.02, 0.092]);
    add(head, new SphereGeometry(0.009, 8, 6), dark, [side * 0.038, 0.02, 0.107]);
    const brow = add(head, new BoxGeometry(0.035, 0.007, 0.01), hair, [side * 0.04, 0.047, 0.1]);
    brow.rotation.z = side * -0.12;
    // ears
    const ear = add(head, new SphereGeometry(0.022, 8, 8), skin, [side * 0.104, 0.0, 0]);
    ear.scale.set(0.45, 1, 0.8);
  }
  const nose = add(head, new CylinderGeometry(0.004, 0.017, 0.045, 8), skin, [0, -0.008, 0.112]);
  nose.rotation.x = 0.35;
  // in front of a beard, so it still shows
  const mouth = add(head, new BoxGeometry(0.042, 0.009, 0.01), lips, [0, -0.052, l.beard ? 0.124 : 0.1]);
  // a singer sings: the mouth is open
  if (role === 'singer' || role === 'singer_guitar' || role === 'presenter') mouth.scale.set(0.8, 2.6, 1);

  // --- arms: two capsules between the solved joints, and a hand
  const { Vector3, Quaternion } = THREE;
  const DOWN = new Vector3(0, 1, 0);
  const bone = (from, to, radius, material) => {
    const v = new Vector3(...sub(to, from));
    const length = v.length();
    const m = add(root, new CapsuleGeometry(radius, Math.max(0.01, length - radius * 2), 4, 10), material, scale(addv(from, to), 0.5));
    m.quaternion.copy(new Quaternion().setFromUnitVectors(DOWN, v.normalize()));
    return m;
  };
  for (const side of [-1, 1]) {
    const { shoulder, elbow, hand } = armJoints(side, pose.hands[side < 0 ? 'right' : 'left'], !!pose.seated);
    add(root, new SphereGeometry(0.062, 12, 10), shirt, shoulder);
    bone(shoulder, elbow, 0.05, shirt);
    bone(elbow, hand, 0.043, skin);
    const palm = add(root, new SphereGeometry(0.045, 10, 8), skin, hand);
    palm.scale.set(0.8, 1.1, 0.6);
    if (role === 'drums') {
      // a stick from each hand, ahead and down towards the drums
      const tip = addv(hand, [side * -0.08, -0.08, 0.36]);
      const stick = bone(hand, tip, 0.008, mat(0xd9c79e, 0.7));
      stick.userData.stick = true;
    }
  }

  // --- what they play or hold
  for (const p of pose.props || []) {
    if (p === 'micStand') {
      const stand = new Group();
      stand.position.set(0, 0, 0.36);
      root.add(stand);
      for (let i = 0; i < 3; i += 1) {
        const leg = add(stand, new CylinderGeometry(0.008, 0.008, 0.3, 6), black, [0, 0.06, 0]);
        leg.rotation.set(0, (i * Math.PI * 2) / 3, 1.25);
        leg.position.set(Math.cos((i * Math.PI * 2) / 3) * 0.13, 0.06, -Math.sin((i * Math.PI * 2) / 3) * 0.13);
      }
      add(stand, new CylinderGeometry(0.011, 0.011, 1.38, 8), black, [0, 0.69, 0]);
      // the mic, tipped towards the mouth
      const mic = new Group();
      mic.position.set(0, 1.47 - drop, -0.12);
      mic.rotation.x = -0.9;
      stand.add(mic);
      add(mic, new CylinderGeometry(0.016, 0.011, 0.15, 10), black, [0, -0.04, 0]);
      add(mic, new SphereGeometry(0.026, 12, 10), metal, [0, 0.05, 0]);
    }
    if (p === 'handMic') {
      const mic = new Group();
      const [hx, hy, hz] = armJoints(-1, pose.hands.right).hand;
      mic.position.set(hx, hy + 0.05, hz + 0.01);
      mic.rotation.x = -0.6;
      root.add(mic);
      add(mic, new CylinderGeometry(0.017, 0.012, 0.17, 10), black);
      add(mic, new SphereGeometry(0.027, 12, 10), metal, [0, 0.1, 0]);
    }
    if (p === 'guitar' || p === 'bass') {
      const bass = p === 'bass';
      const guitar = new Group();
      guitar.position.set(-0.02, 1.0, 0.15);
      // neck up to the player's left, the body at the right hip
      guitar.rotation.set(0.1, 0, 0.42);
      upper.add(guitar);
      const body = add(guitar, new CylinderGeometry(bass ? 0.2 : 0.18, bass ? 0.2 : 0.18, 0.06, 20), mat(bass ? 0x2c3e66 : 0xa3311f, 0.4), [-0.04, 0, 0]);
      body.rotation.x = Math.PI / 2;
      body.scale.set(1, 1, 1.25);
      const neckLength = bass ? 0.7 : 0.55;
      const neck = add(guitar, new BoxGeometry(neckLength, 0.05, 0.025), mat(0x6b4a2b, 0.6), [0.1 + neckLength / 2, 0, 0.01]);
      neck.userData.neck = true;
      add(guitar, new BoxGeometry(0.12, 0.07, 0.03), dark, [0.12 + neckLength, 0, 0.01]);
      // the strap across the chest
      const strap = add(upper, new BoxGeometry(0.05, 0.6, 0.012), black, [0.02, 1.28, 0.105]);
      strap.rotation.z = -0.75;
    }
    if (p === 'keys') {
      const keys = new Group();
      keys.position.set(0, 0, 0.42);
      root.add(keys);
      add(keys, new BoxGeometry(1.0, 0.09, 0.3), black, [0, 0.93, 0]);
      add(keys, new BoxGeometry(0.92, 0.015, 0.14), white, [0, 0.98, 0.06]);
      for (const side of [-1, 1]) {
        const leg = add(keys, new CylinderGeometry(0.012, 0.012, 0.95, 6), metal, [side * 0.35, 0.44, 0]);
        leg.rotation.x = side * 0.45;
      }
    }
    if (p === 'drums') {
      const kit = new Group();
      root.add(kit);
      add(kit, new CylinderGeometry(0.17, 0.15, 0.5, 14), black, [0, 0.25, 0]); // the stool
      const shell = mat(0x7a1f26, 0.45, 0.1);
      const kick = add(kit, new CylinderGeometry(0.28, 0.28, 0.4, 22), shell, [0, 0.28, 0.78]);
      kick.rotation.x = Math.PI / 2;
      add(kit, new CylinderGeometry(0.27, 0.27, 0.01, 22), white, [0, 0.28, 0.57]).rotation.x = Math.PI / 2;
      add(kit, new CylinderGeometry(0.18, 0.18, 0.14, 18), metal, [0.18, 0.66, 0.5]); // snare
      add(kit, new CylinderGeometry(0.14, 0.14, 0.18, 18), shell, [0.12, 0.74, 0.78]); // rack toms
      add(kit, new CylinderGeometry(0.15, 0.15, 0.2, 18), shell, [-0.15, 0.76, 0.78]);
      add(kit, new CylinderGeometry(0.2, 0.2, 0.42, 18), shell, [-0.45, 0.4, 0.5]); // floor tom
      const brass = mat(0xc9a64a, 0.3, 0.8);
      for (const [x, y, z, r] of [[0.48, 0.9, 0.45, 0.17], [0.4, 1.35, 0.95, 0.22], [-0.45, 1.3, 0.95, 0.25]]) {
        add(kit, new CylinderGeometry(r, r, 0.006, 22), brass, [x, y, z]);
        add(kit, new CylinderGeometry(0.008, 0.008, y, 6), metal, [x, y / 2, z]);
      }
      // the hi-hat's second cymbal
      add(kit, new CylinderGeometry(0.17, 0.17, 0.006, 22), brass, [0.48, 0.93, 0.45]);
    }
  }

  // --- the name over the head
  root.userData.labelY = 1.98 - drop;
  setFigureName(THREE, root, name);
  root.traverse((o) => {
    if (!o.isMesh) return;
    o.castShadow = true;
    o.receiveShadow = true;
  });
  return root;
}

// Put `text` over a figure's head, replacing the tag it had (none for an empty text). The 3D view
// calls it again when the running song moves a tied performer to another mic ("Anna · Mic 3").
export function setFigureName(THREE, figure, text) {
  const old = figure.children.find((o) => o.userData?.nameTag);
  if (old && old.userData.label === text) return;
  if (old) {
    figure.remove(old);
    old.material.map?.dispose();
    old.material.dispose();
  }
  if (!text || typeof document === 'undefined') return;
  const label = nameLabel(THREE, text);
  if (!label) return;
  label.userData.nameTag = true;
  label.position.set(0, figure.userData.labelY ?? 1.98, 0);
  figure.add(label);
}

// A name tag as a sprite (always facing the camera), white text on a dark rounded box.
function nameLabel(THREE, text) {
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  const font = '600 44px system-ui, sans-serif';
  ctx.font = font;
  const width = Math.min(1024, Math.ceil(ctx.measureText(text).width) + 40);
  canvas.width = width;
  canvas.height = 72;
  ctx.font = font;
  ctx.fillStyle = 'rgba(16, 22, 27, 0.72)';
  const r = 18;
  ctx.beginPath();
  ctx.roundRect?.(0, 0, width, 72, r);
  if (!ctx.roundRect) ctx.rect(0, 0, width, 72);
  ctx.fill();
  ctx.fillStyle = '#ffffff';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, 20, 38);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  // The same size on screen however far the camera is (sizeAttenuation off): at 0.13 m in the
  // world a tag was unreadable from the audience camera, which is where names matter most.
  const sprite = new THREE.Sprite(
    new THREE.SpriteMaterial({ map: texture, depthWrite: false, transparent: true, sizeAttenuation: false }),
  );
  const h = 0.032;
  sprite.scale.set((h * width) / 72, h, 1);
  sprite.userData.label = text;
  // a label doesn't stop light or throw a shadow
  sprite.raycast = () => {};
  return sprite;
}

// One mesh per material instead of one per body part, for drawing: a figure is ~40 small meshes
// and a choir of 30 is over a thousand, each drawn again for every light that casts shadows, which
// is what made a big scene slow on a phone. Figures never move once built, so their parts can be
// baked into a few meshes (one per colour and finish) under `root`'s own frame. Sprites (the name
// tag) and anything that is not a mesh are kept as they are. `mergeGeometries` is three's
// BufferGeometryUtils one (passed in, so this file has no examples/jsm import for the unit tests).
// `minSize` (metres, in root's frame) leaves out parts smaller than that across (eyes, brows,
// fingers, buttons): the 'simple' people of a lower detail level (utils/frameRate.js DETAIL).
export const SIMPLE_PART_M = 0.06;
export function mergeByMaterial(THREE, root, mergeGeometries, { minSize = 0 } = {}) {
  root.updateMatrixWorld(true);
  const toRoot = new THREE.Matrix4().copy(root.matrixWorld).invert();
  const groups = new Map();
  const keep = [];
  root.traverse((o) => {
    if (o === root) return;
    if (o.isMesh) {
      const m = o.material;
      const key = `${m.color.getHexString()}/${m.roughness}/${m.metalness}`;
      const g = o.geometry.clone();
      g.applyMatrix4(new THREE.Matrix4().multiplyMatrices(toRoot, o.matrixWorld));
      if (minSize > 0) {
        g.computeBoundingSphere();
        if (g.boundingSphere.radius * 2 < minSize) {
          g.dispose();
          o.geometry.dispose();
          return;
        }
      }
      // only what every part has, so they can be merged
      for (const name of Object.keys(g.attributes)) if (!['position', 'normal'].includes(name)) g.deleteAttribute(name);
      if (!groups.has(key)) groups.set(key, { material: m, parts: [] });
      groups.get(key).parts.push(g.index ? g.toNonIndexed() : g);
      o.geometry.dispose();
    } else if (o.isSprite && o.parent === root) keep.push(o);
  });
  const out = new THREE.Group();
  out.userData = { ...root.userData };
  for (const { material, parts } of groups.values()) {
    const merged = mergeGeometries(parts, false);
    for (const p of parts) p.dispose();
    if (!merged) continue;
    const mesh = new THREE.Mesh(merged, material);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    out.add(mesh);
  }
  for (const o of keep) out.add(o);
  return out;
}
