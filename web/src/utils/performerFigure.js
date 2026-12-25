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

// The figure as a THREE.Group. `name` (optional) floats over the head as a label.
export function performerFigure(THREE, role = DEFAULT_ROLE, { name = '' } = {}) {
  const pose = POSES[role] || POSES[DEFAULT_ROLE];
  const { Group, Mesh, MeshStandardMaterial, SphereGeometry, CylinderGeometry, CapsuleGeometry, BoxGeometry, TorusGeometry } = THREE;
  const mat = (color, roughness = 0.85, metalness = 0) => new MeshStandardMaterial({ color, roughness, metalness });
  const skin = mat(0xd2b49c, 0.7);
  const shirt = mat(SHIRTS[role] ?? SHIRTS.standing);
  const trousers = mat(0x3c4450);
  const shoes = mat(0x1e1e22, 0.6);
  const hair = mat(0x3b2a20, 0.9);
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
  torso.scale.z = 0.62;
  const chest = add(upper, new SphereGeometry(0.2, 16, 10), shirt, [0, 1.41, 0]);
  chest.scale.set(1, 0.45, 0.62);
  add(upper, new CylinderGeometry(0.048, 0.055, 0.09, 10), skin, [0, 1.5, 0]);

  // --- head and face
  const head = new Group();
  head.position.set(0, 1.62, 0);
  upper.add(head);
  const skull = add(head, new SphereGeometry(0.105, 20, 16), skin);
  skull.scale.set(1, 1.18, 1.02);
  // hair: a cap over the top and the back
  const cap = add(head, new SphereGeometry(0.112, 20, 12, 0, Math.PI * 2, 0, Math.PI * 0.55), hair, [0, 0.02, -0.008]);
  cap.scale.set(1, 1.15, 1.05);
  cap.rotation.x = -0.35;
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
  const mouth = add(head, new BoxGeometry(0.042, 0.009, 0.01), lips, [0, -0.052, 0.1]);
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
  if (name && typeof document !== 'undefined') {
    const label = nameLabel(THREE, name);
    if (label) {
      label.position.set(0, 1.98 - drop, 0);
      root.add(label);
    }
  }
  root.traverse((o) => {
    if (!o.isMesh) return;
    o.castShadow = true;
    o.receiveShadow = true;
  });
  return root;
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
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, depthWrite: false, transparent: true }));
  const h = 0.13;
  sprite.scale.set((h * width) / 72, h, 1);
  sprite.userData.label = text;
  // a label doesn't stop light or throw a shadow
  sprite.raycast = () => {};
  return sprite;
}
