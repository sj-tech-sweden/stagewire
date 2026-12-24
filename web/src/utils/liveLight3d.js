// Live light in the 3D view: one beam per fixture, drawn from what the fixture shows now
// (utils/fixtureVisual.js fixtureState) and eased towards it each frame.
//
// A beam is a soft additive cone from the lens to the first surface it meets (floor, wall, roof;
// not other gear, so a beam is never cut short by a box standing in for a model), a spot where it
// lands (stretched into an ellipse on a slanted surface) and a glow at the lens. The cone's
// strength follows the haze setting: in clean air you see the spots, not the beams.
//
// The brightest LIGHT_POOL beams also get a real three.js SpotLight, so gear, people and walls in
// their path are lit in their colour. The pool is fixed (lights are only re-aimed and re-coloured,
// never added or removed) because changing the number of lights recompiles every material's
// shader; a light with nothing to do is set to 0. Shadows are off: a shadow map per light would
// cost more than the rest of the scene. While live light is on the view's own lights are dimmed so
// the beams read.
//
// Values arrive about ten times a second (the monitor's tick), so each beam eases towards its
// target: fast enough that a chase still looks like a chase, slow enough that moves are smooth.

const EASE_SECONDS = 0.07;
const MAX_REACH_M = 40;
const MIN_VISIBLE = 0.004;
export const LIGHT_POOL = 8;
// SpotLight candela per square metre of throw: a beam lands about as bright at 3 m as at 15 m, the
// way a designer picks a fixture for its throw (decay 2 would otherwise make far beams vanish).
const CANDELA_PER_M2 = 1.6;
// A soft round glow (white centre to clear edge) for the lens, made once as data so it needs no
// canvas (the unit tests run without a DOM).
function glowTexture(THREE) {
  const size = 64;
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y += 1) {
    for (let x = 0; x < size; x += 1) {
      const d = Math.hypot(x - size / 2 + 0.5, y - size / 2 + 0.5) / (size / 2);
      const a = Math.max(0, 1 - d) ** 2.2;
      const i = (y * size + x) * 4;
      data[i] = data[i + 1] = data[i + 2] = 255;
      data[i + 3] = Math.round(a * 255);
    }
  }
  const texture = new THREE.DataTexture(data, size, size);
  texture.needsUpdate = true;
  return texture;
}

const BEAM_VERTEX = `
varying float vT;
varying vec3 vNormal;
varying vec3 vView;
void main() {
  vT = -position.z;
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vNormal = normalize(normalMatrix * normal);
  vView = normalize(-mv.xyz);
  gl_Position = projectionMatrix * mv;
}`;
const BEAM_FRAGMENT = `
uniform vec3 uColour;
uniform float uIntensity;
varying float vT;
varying vec3 vNormal;
varying vec3 vView;
void main() {
  // brightest at the lens, fading along the beam; soft at the cone's silhouette
  float edge = pow(abs(dot(normalize(vNormal), normalize(vView))), 0.9);
  float a = uIntensity * 0.6 * pow(max(0.0, 1.0 - vT), 1.1) * edge;
  gl_FragColor = vec4(uColour, a);
}`;
const SPOT_VERTEX = `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;
const SPOT_FRAGMENT = `
uniform vec3 uColour;
uniform float uIntensity;
varying vec2 vUv;
void main() {
  float d = length(vUv - 0.5) * 2.0;
  float a = uIntensity * 0.85 * (1.0 - smoothstep(0.55, 1.0, d));
  gl_FragColor = vec4(uColour, a);
}`;

const lerp = (a, b, k) => a + (b - a) * k;

export function createLiveLight(THREE) {
  const {
    AdditiveBlending,
    BufferGeometry,
    CircleGeometry,
    Color,
    DoubleSide,
    Float32BufferAttribute,
    Group,
    Mesh,
    Quaternion,
    Raycaster,
    ShaderMaterial,
    SpotLight,
    Sprite,
    SpriteMaterial,
    Vector3,
    Matrix4,
  } = THREE;

  // A unit cone: apex at the origin, open base of radius 1 at z = -1; scaled per beam to (r, r, L).
  const cone = (() => {
    const segments = 40;
    const rings = 6;
    const positions = [];
    const normals = [];
    const indices = [];
    for (let j = 0; j <= rings; j += 1) {
      const t = j / rings;
      for (let i = 0; i <= segments; i += 1) {
        const a = (i / segments) * Math.PI * 2;
        positions.push(Math.cos(a) * t, Math.sin(a) * t, -t);
        // the side's outward normal of a cone with half-angle 45 deg before scaling
        normals.push(Math.cos(a), Math.sin(a), 1);
      }
    }
    for (let j = 0; j < rings; j += 1) {
      for (let i = 0; i < segments; i += 1) {
        const a = j * (segments + 1) + i;
        const b = a + segments + 1;
        indices.push(a, b, a + 1, a + 1, b, b + 1);
      }
    }
    const g = new BufferGeometry();
    g.setAttribute('position', new Float32BufferAttribute(positions, 3));
    g.setAttribute('normal', new Float32BufferAttribute(normals, 3));
    g.setIndex(indices);
    return g;
  })();
  const disc = new CircleGeometry(0.5, 40);
  const glow = glowTexture(THREE);

  const group = new Group();
  group.name = 'live-light';
  const beams = new Map(); // id -> beam
  // The real lights, re-aimed each frame at the brightest beams.
  const lights = [];
  for (let i = 0; i < LIGHT_POOL; i += 1) {
    const light = new SpotLight(0xffffff, 0, 0, Math.PI / 8, 0.45, 2);
    light.castShadow = false;
    group.add(light, light.target);
    lights.push(light);
  }
  let haze = 0.6;
  const caster = new Raycaster();
  caster.far = MAX_REACH_M;
  const tmp = { a: new Vector3(), b: new Vector3(), n: new Vector3(), q: new Quaternion(), m: new Matrix4() };
  const FORWARD = new Vector3(0, 0, -1);

  function shader(vertexShader, fragmentShader) {
    return new ShaderMaterial({
      vertexShader,
      fragmentShader,
      uniforms: { uColour: { value: new Color(1, 1, 1) }, uIntensity: { value: 0 } },
      transparent: true,
      depthWrite: false,
      blending: AdditiveBlending,
      side: DoubleSide,
    });
  }

  function make(id) {
    const beam = {
      cone: new Mesh(cone, shader(BEAM_VERTEX, BEAM_FRAGMENT)),
      spot: new Mesh(disc, shader(SPOT_VERTEX, SPOT_FRAGMENT)),
      lens: new Sprite(
        new SpriteMaterial({ map: glow, color: 0xffffff, blending: AdditiveBlending, depthWrite: false, transparent: true }),
      ),
      now: null, // { intensity, colour [3], dir Vector3, beamDeg }
      target: null,
      origin: new Vector3(),
      hit: null,
      castFor: null,
    };
    for (const m of [beam.cone, beam.spot, beam.lens]) {
      m.renderOrder = 10;
      m.frustumCulled = false;
    }
    group.add(beam.cone, beam.spot, beam.lens);
    beams.set(id, beam);
    return beam;
  }

  function drop(id) {
    const beam = beams.get(id);
    if (!beam) return;
    group.remove(beam.cone, beam.spot, beam.lens);
    beam.cone.material.dispose();
    beam.spot.material.dispose();
    beam.lens.material.dispose();
    beams.delete(id);
  }

  // The fixtures to draw: [{ id, origin [x,y,z] world, dir [x,y,z] world (unit), intensity,
  // colour [r,g,b], beamDeg }]. Ones not listed any more are removed.
  function setTargets(list) {
    const seen = new Set();
    for (const f of list) {
      seen.add(f.id);
      const beam = beams.get(f.id) || make(f.id);
      beam.origin.set(...f.origin);
      const target = {
        intensity: f.intensity,
        colour: f.colour,
        dir: new Vector3(...f.dir).normalize(),
        beamDeg: f.beamDeg,
      };
      beam.target = target;
      if (!beam.now) beam.now = { ...target, dir: target.dir.clone(), colour: [...target.colour] };
    }
    const gone = [...beams.keys()].filter((id) => !seen.has(id));
    for (const id of gone) drop(id);
    if (gone.length) aimLights();
  }

  // Where a beam lands: the first surface along it, re-cast only when the beam has moved.
  function land(beam, targets) {
    const key = `${beam.origin.x.toFixed(3)},${beam.origin.y.toFixed(3)},${beam.origin.z.toFixed(3)}|${beam.now.dir
      .toArray()
      .map((v) => v.toFixed(3))
      .join(',')}`;
    if (beam.castFor === key) return beam.hit;
    beam.castFor = key;
    caster.set(beam.origin, beam.now.dir);
    const hit = caster.intersectObjects(targets, false)[0] || null;
    beam.hit = hit
      ? {
          distance: hit.distance,
          point: hit.point.clone(),
          normal: hit.face ? hit.face.normal.clone().transformDirection(hit.object.matrixWorld) : null,
        }
      : null;
    return beam.hit;
  }

  function place(beam, targets) {
    const { intensity, colour, dir, beamDeg } = beam.now;
    const visible = intensity > MIN_VISIBLE;
    beam.cone.visible = visible;
    beam.spot.visible = false;
    // the glow at the lens, just in front of it so the fixture's own body does not hide it
    beam.lens.visible = visible;
    beam.lens.position.copy(beam.origin).addScaledVector(dir, 0.06);
    beam.lens.scale.setScalar(0.18 + 0.32 * intensity);
    beam.lens.material.color.setRGB(colour[0] * intensity, colour[1] * intensity, colour[2] * intensity);
    if (!visible) return;
    const hit = land(beam, targets);
    const length = hit ? Math.max(0.05, hit.distance) : MAX_REACH_M * 0.5;
    const radius = length * Math.tan(((beamDeg / 2) * Math.PI) / 180);
    tmp.q.setFromUnitVectors(FORWARD, dir);
    beam.cone.position.copy(beam.origin);
    beam.cone.quaternion.copy(tmp.q);
    beam.cone.scale.set(radius, radius, length);
    beam.cone.material.uniforms.uColour.value.setRGB(...colour);
    // a long beam spreads the same light thinner; keep it readable but dimmer
    beam.cone.material.uniforms.uIntensity.value = haze * intensity * Math.min(1, 8 / Math.max(1, length));
    beam.length = length;
    if (!hit || !hit.normal) return;
    // The spot: a disc on the surface, stretched along the beam's slant (an ellipse).
    const n = tmp.n.copy(hit.normal);
    if (n.dot(dir) > 0) n.negate();
    const cos = Math.max(0.15, Math.abs(n.dot(dir)));
    const along = tmp.a.copy(dir).addScaledVector(n, -dir.dot(n));
    if (along.lengthSq() < 1e-6) {
      // straight onto the surface: any direction in its plane will do for a circle
      along.set(Math.abs(n.z) < 0.9 ? 0 : 1, 0, Math.abs(n.z) < 0.9 ? 1 : 0);
      along.addScaledVector(n, -along.dot(n));
    }
    along.normalize();
    const side = tmp.b.copy(n).cross(along).normalize();
    tmp.m.makeBasis(along, side, n);
    beam.spot.quaternion.setFromRotationMatrix(tmp.m);
    beam.spot.position.copy(hit.point).addScaledVector(n, 0.01);
    beam.spot.scale.set((2 * radius) / cos, 2 * radius, 1);
    beam.spot.material.uniforms.uColour.value.setRGB(...colour);
    beam.spot.material.uniforms.uIntensity.value = Math.min(1, intensity * 1.2);
    beam.spot.visible = true;
  }

  // Ease every beam towards its target over `dt` seconds and lay it out; true when anything moved
  // (the view then renders a frame). `targets` are the meshes a beam can land on.
  function step(dt, targets) {
    const k = 1 - Math.exp(-Math.max(0, dt) / EASE_SECONDS);
    let moved = false;
    for (const beam of beams.values()) {
      const { now, target } = beam;
      if (!now || !target) continue;
      const before = [now.intensity, ...now.colour, now.dir.x, now.dir.y, now.dir.z, now.beamDeg];
      now.intensity = lerp(now.intensity, target.intensity, k);
      now.colour = now.colour.map((c, i) => lerp(c, target.colour[i], k));
      now.dir.lerp(target.dir, k).normalize();
      now.beamDeg = lerp(now.beamDeg, target.beamDeg, k);
      const after = [now.intensity, ...now.colour, now.dir.x, now.dir.y, now.dir.z, now.beamDeg];
      const changed = !beam.placed || before.some((v, i) => Math.abs(v - after[i]) > 1e-4);
      if (changed) {
        place(beam, targets);
        beam.placed = true;
        moved = true;
      }
    }
    if (moved) aimLights();
    return moved;
  }

  // The pool's lights on the brightest beams now (ties keep their order, so a light doesn't hop
  // between equal beams from frame to frame); the rest off.
  function aimLights() {
    const lit = [...beams.values()]
      .filter((b) => b.now && b.now.intensity > MIN_VISIBLE && b.placed)
      .sort((a, b) => b.now.intensity - a.now.intensity)
      .slice(0, LIGHT_POOL);
    lights.forEach((light, i) => {
      const beam = lit[i];
      if (!beam) {
        light.intensity = 0;
        return;
      }
      const { intensity, colour, dir, beamDeg } = beam.now;
      const reach = beam.length || MAX_REACH_M * 0.5;
      light.position.copy(beam.origin);
      light.target.position.copy(beam.origin).addScaledVector(dir, reach);
      light.target.updateMatrixWorld();
      light.angle = Math.min(Math.PI / 2.2, ((beamDeg / 2) * Math.PI) / 180 * 1.1);
      light.color.setRGB(...colour);
      light.intensity = CANDELA_PER_M2 * reach * reach * intensity;
    });
  }

  // How much of the beam shows in the air: 0 = clean air (spots only), 1 = thick haze.
  function setHaze(value) {
    haze = Math.min(1, Math.max(0, Number(value) || 0));
    for (const beam of beams.values()) beam.placed = false;
  }

  // Lay out again from scratch (after a rebuild of the scene: surfaces may have moved).
  function invalidate() {
    for (const beam of beams.values()) {
      beam.castFor = null;
      beam.placed = false;
    }
  }

  function dispose() {
    for (const id of [...beams.keys()]) drop(id);
    for (const light of lights) {
      group.remove(light, light.target);
      light.dispose();
    }
    cone.dispose();
    disc.dispose();
    glow.dispose();
  }

  return {
    group,
    setTargets,
    step,
    invalidate,
    setHaze,
    dispose,
    count: () => beams.size,
    // how many of the pool's lights are on, for tests and the scene's data attributes
    litCount: () => lights.filter((l) => l.intensity > 0).length,
  };
}
