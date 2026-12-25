// Live light in the 3D view: one beam per fixture, drawn from what the fixture shows now
// (utils/fixtureVisual.js fixtureState) and eased towards it each frame.
//
// A beam is a soft additive cone from the lens to the first thing it meets (floor, wall, roof, or
// gear and people on the plot, at their real size; never the fixture's own body), a spot where it
// lands (stretched into an ellipse on a slanted surface) and a glow at the lens. The cone's
// strength follows the haze setting: in clean air you see the spots, not the beams; in haze the
// cone drifts (moving noise) and glows brighter looking into the beam, as haze scatters forward.
//
// The brightest LIGHT_POOL beams also get a real three.js SpotLight, so gear, people and walls in
// their path are lit in their colour. The pool is fixed (lights are only re-aimed and re-coloured,
// never added or removed) because changing the number of lights recompiles every material's
// shader; a light with nothing to do is set to 0. With shadows on (setShadows) each pool light
// casts a small shadow map, so gear in a beam throws its shadow on the floor and the back wall.
// While live light is on the view's own lights are dimmed so the beams read.
//
// A strobing fixture flashes here at its rate (the monitor's ten frames a second could never show
// it), a gobo is drawn as a pattern in the spot and as rays in the cone (a pattern per slot number:
// the real gobo's picture is not known), and a moving head's pan and tilt are eased as angles and
// turned into a direction by the caller's `aim`, so a drawn head that turns with them
// (`pose(id)`) and its beam always agree.
//
// Values arrive 10 to 30 times a second (the monitor's rate: 10 from an older Link, else what the
// view asked for, see utils/frameRate.js), so each beam eases towards its target over about one
// update (`setUpdateRate`): fast enough that a chase still looks like a chase, slow enough that
// a fade between two updates is a glide rather than a step.

export const easeSeconds = (rate) => 0.7 / Math.min(60, Math.max(1, Number(rate) || 10));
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

// A gobo pattern by slot number (1, 2, ...; 0 is open), on a disc of radius 1: six kinds (star,
// dots, rings, bars, break-up, blades) with a count that changes every six slots, so the slots of
// one wheel look different from each other.
const GOBO = `
float gobo(vec2 p, float g) {
  if (g < 0.5) return 1.0;
  float k = mod(g - 1.0, 6.0);
  float n = 4.0 + mod(floor((g - 1.0) / 6.0), 3.0) * 2.0;
  float r = length(p);
  float a = atan(p.y, p.x);
  float v;
  if (k < 0.5) v = smoothstep(-0.2, 0.2, cos(a * n)) * step(0.12, r) + step(r, 0.12);
  else if (k < 1.5) {
    float s = 6.2831853 / (n + 2.0);
    float b = mod(a + s * 0.5, s) - s * 0.5;
    vec2 q = vec2(cos(b), sin(b)) * r - vec2(0.55, 0.0);
    v = 1.0 - smoothstep(0.16, 0.22, length(q));
  }
  else if (k < 2.5) v = smoothstep(-0.25, 0.25, sin(r * n * 4.0));
  else if (k < 3.5) v = smoothstep(-0.3, 0.3, sin(p.x * n * 3.0));
  else if (k < 4.5) v = smoothstep(0.1, 0.4, sin(p.x * 9.0 + sin(p.y * 7.0) * 2.0) * sin(p.y * 8.0 + cos(p.x * 6.0) * 2.0) + 0.2);
  else v = smoothstep(-0.1, 0.1, sin(a * (n - 1.0) + r * 5.0));
  return clamp(v, 0.0, 1.0);
}`;

// Smooth 3D value noise 0..1, for drifting haze.
const NOISE = `
float hash3(vec3 p) { return fract(sin(dot(p, vec3(127.1, 311.7, 74.7))) * 43758.5453); }
float noise(vec3 p) {
  vec3 i = floor(p);
  vec3 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  float n000 = hash3(i), n100 = hash3(i + vec3(1, 0, 0)), n010 = hash3(i + vec3(0, 1, 0)), n110 = hash3(i + vec3(1, 1, 0));
  float n001 = hash3(i + vec3(0, 0, 1)), n101 = hash3(i + vec3(1, 0, 1)), n011 = hash3(i + vec3(0, 1, 1)), n111 = hash3(i + vec3(1, 1, 1));
  return mix(mix(mix(n000, n100, f.x), mix(n010, n110, f.x), f.y), mix(mix(n001, n101, f.x), mix(n011, n111, f.x), f.y), f.z);
}`;

const BEAM_VERTEX = `
varying float vT;
varying vec2 vAround;
varying vec3 vNormal;
varying vec3 vView;
varying vec3 vWorld;
varying vec3 vAxis;
void main() {
  vT = -position.z;
  vWorld = (modelMatrix * vec4(position, 1.0)).xyz;
  vAxis = normalize((modelMatrix * vec4(0.0, 0.0, -1.0, 0.0)).xyz);
  // the way round the cone; its angle is taken per pixel, since an angle interpolated across the
  // +-180 degree seam would smear the pattern along one line
  vAround = position.xy;
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vNormal = normalize(normalMatrix * normal);
  vView = normalize(-mv.xyz);
  gl_Position = projectionMatrix * mv;
}`;
const BEAM_FRAGMENT = `
uniform vec3 uColour;
uniform float uIntensity;
uniform float uGobo;
uniform float uTime;
uniform float uHaze;
varying float vT;
varying vec2 vAround;
varying vec3 vNormal;
varying vec3 vView;
varying vec3 vWorld;
varying vec3 vAxis;
${GOBO}
${NOISE}
void main() {
  // brightest at the lens, fading along the beam; soft at the cone's silhouette
  float edge = pow(abs(dot(normalize(vNormal), normalize(vView))), 0.9);
  float a = uIntensity * 0.6 * pow(max(0.0, 1.0 - vT), 1.1) * edge;
  // haze is not even: slow drifting wisps, more of them the thicker the haze
  float wisps = noise(vWorld * 0.9 + vec3(uTime * 0.12, uTime * 0.05, -uTime * 0.08));
  a *= mix(1.0, 0.55 + 0.9 * wisps, clamp(uHaze, 0.0, 1.0));
  // forward scatter: looking down the beam towards the lens it glows (Henyey-Greenstein, g 0.6)
  vec3 toEye = normalize(cameraPosition - vWorld);
  float c = dot(-vAxis, toEye);
  float hg = 0.16 / pow(1.36 - 1.2 * c, 1.5);
  a *= 0.6 + 0.7 * hg;
  // a gobo shows in the air as rays: its pattern near the rim, along the beam
  float around = atan(vAround.y, vAround.x);
  a *= mix(1.0, 0.15 + 0.85 * gobo(vec2(cos(around), sin(around)) * 0.8, uGobo), step(0.5, uGobo));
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
uniform float uGobo;
varying vec2 vUv;
${GOBO}
void main() {
  vec2 p = (vUv - 0.5) * 2.0;
  float d = length(p);
  // a gobo's edge is hard: the spot is the pattern, with a crisper rim than an open beam
  float rim = uGobo > 0.5 ? 1.0 - smoothstep(0.85, 1.0, d) : 1.0 - smoothstep(0.55, 1.0, d);
  float a = uIntensity * 0.85 * rim * gobo(p / 0.95, uGobo);
  gl_FragColor = vec4(uColour, a);
}`;

const lerp = (a, b, k) => a + (b - a) * k;
// A strobe flash lasts this share of its period (at least one 60 Hz frame, so a fast strobe still
// shows), the way a real strobe is a short flash and a long dark.
const STROBE_DUTY = 0.3;
export const strobeGate = (clock, hz) => (hz > 0 ? ((clock * hz) % 1 < Math.max(STROBE_DUTY, hz / 60) ? 1 : 0) : 1);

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
  // uniforms every beam shares (the same objects), so one write moves every cone's haze
  const shared = { time: { value: 0 }, haze: { value: haze } };
  const caster = new Raycaster();
  caster.far = MAX_REACH_M;
  const tmp = { a: new Vector3(), b: new Vector3(), n: new Vector3(), q: new Quaternion(), m: new Matrix4() };
  const FORWARD = new Vector3(0, 0, -1);

  function shader(vertexShader, fragmentShader) {
    return new ShaderMaterial({
      vertexShader,
      fragmentShader,
      uniforms: {
        uColour: { value: new Color(1, 1, 1) },
        uIntensity: { value: 0 },
        uGobo: { value: 0 },
        uTime: shared.time,
        uHaze: shared.haze,
      },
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
      now: null, // { intensity, colour [3], dir Vector3, beamDeg, pan, tilt }
      target: null,
      gate: 1, // a strobe's flash: 1 lit, 0 dark
      goboShown: 0,
      origin: new Vector3(),
      hit: null,
      castFor: null,
      device: String(id).split('#')[0], // a pixel cell's beam is "device#cell"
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
  // colour [r,g,b], beamDeg, strobeHz, gobo, pan, tilt, aim }]. With `aim` (a moving head), pan and
  // tilt are what is eased and aim(pan, tilt) gives the world direction; `dir` is then ignored.
  // Ones not listed any more are removed.
  function setTargets(list) {
    const seen = new Set();
    for (const f of list) {
      seen.add(f.id);
      const beam = beams.get(f.id) || make(f.id);
      beam.origin.set(...f.origin);
      beam.aim = typeof f.aim === 'function' ? f.aim : null;
      const target = {
        intensity: f.intensity,
        colour: f.colour,
        dir: new Vector3(...(beam.aim ? beam.aim(f.pan || 0, f.tilt || 0) : f.dir)).normalize(),
        beamDeg: f.beamDeg,
        pan: f.pan || 0,
        tilt: f.tilt || 0,
      };
      beam.target = target;
      beam.strobeHz = Number(f.strobeHz) || 0;
      beam.gobo = Number(f.gobo) || 0;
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
    // the first thing in the way that is not the fixture itself (its own box holds the lens)
    const own = beam.device;
    const hit = caster.intersectObjects(targets, false).find((h) => !own || h.object.userData.deviceId !== own) || null;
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
    const { colour, dir, beamDeg } = beam.now;
    const intensity = beam.now.intensity * beam.gate;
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
    beam.cone.material.uniforms.uGobo.value = beam.gobo;
    beam.spot.material.uniforms.uGobo.value = beam.gobo;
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
  let clock = 0;
  let ease = easeSeconds(10);
  function setUpdateRate(rate) {
    ease = easeSeconds(rate);
  }
  function step(dt, targets) {
    const k = 1 - Math.exp(-Math.max(0, dt) / ease);
    clock += Math.max(0, dt);
    shared.time.value = clock;
    // drifting haze moves on its own: a lit cone in haze needs a new frame every tick
    let moved = haze > 0 && [...beams.values()].some((b) => b.cone.visible);
    for (const beam of beams.values()) {
      const { now, target } = beam;
      if (!now || !target) continue;
      const before = [now.intensity, ...now.colour, now.dir.x, now.dir.y, now.dir.z, now.beamDeg, beam.gate, beam.goboShown];
      now.intensity = lerp(now.intensity, target.intensity, k);
      now.colour = now.colour.map((c, i) => lerp(c, target.colour[i], k));
      if (beam.aim) {
        now.pan = lerp(now.pan, target.pan, k);
        now.tilt = lerp(now.tilt, target.tilt, k);
        now.dir.set(...beam.aim(now.pan, now.tilt)).normalize();
      } else {
        now.dir.lerp(target.dir, k).normalize();
      }
      now.beamDeg = lerp(now.beamDeg, target.beamDeg, k);
      // a flash is on or off, never eased
      beam.gate = strobeGate(clock, beam.strobeHz);
      beam.goboShown = beam.gobo;
      const after = [now.intensity, ...now.colour, now.dir.x, now.dir.y, now.dir.z, now.beamDeg, beam.gate, beam.goboShown];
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
    const shown = (b) => b.now.intensity * b.gate;
    const lit = [...beams.values()]
      .filter((b) => b.now && shown(b) > MIN_VISIBLE && b.placed)
      .sort((a, b) => shown(b) - shown(a))
      .slice(0, detail.lights);
    lights.forEach((light, i) => {
      const beam = lit[i];
      if (!beam) {
        light.intensity = 0;
        return;
      }
      const { colour, dir, beamDeg } = beam.now;
      const intensity = shown(beam);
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
    shared.haze.value = haze;
    for (const beam of beams.values()) beam.placed = false;
  }

  // Shadows from the pool's lights (gear in a beam shades what is behind it). The scene's meshes
  // choose whether they cast and receive; the renderer's shadow map must be on. The detail level
  // (setDetail, utils/frameRate.js DETAIL) says how many of the brightest beams cast, and how
  // sharp their shadows are; 0 casters or a 0 map means none at any setting.
  let shadowsOn = false;
  let detail = { shadowMap: 512, casters: LIGHT_POOL, lights: LIGHT_POOL };
  function applyShadows() {
    const size = detail.shadowMap || 512;
    lights.forEach((light, i) => {
      light.castShadow = shadowsOn && detail.shadowMap > 0 && i < detail.casters;
      if (light.shadow.mapSize.x !== size) {
        light.shadow.map?.dispose();
        light.shadow.map = null;
        light.shadow.mapSize.set(size, size);
      }
      light.shadow.bias = -0.0004;
      light.shadow.normalBias = 0.02;
      light.shadow.camera.near = 0.1;
      light.shadow.camera.far = MAX_REACH_M;
    });
  }
  function setShadows(on) {
    shadowsOn = !!on;
    applyShadows();
  }
  function setDetail({ shadowMap = 512, casters = LIGHT_POOL, lights: count = LIGHT_POOL } = {}) {
    detail = { shadowMap, casters: Math.min(LIGHT_POOL, casters), lights: Math.min(LIGHT_POOL, Math.max(0, count)) };
    applyShadows();
    aimLights();
  }
  const casting = () => lights.filter((l) => l.castShadow).length;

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
    setUpdateRate,
    step,
    invalidate,
    setHaze,
    setShadows,
    setDetail,
    dispose,
    count: () => beams.size,
    // how many of the pool's lights cast a shadow now (the detail level and the Shadows toggle)
    casting,
    // a moving head's eased pan and tilt now (degrees), so its drawn head turns with its beam
    pose: (id) => {
      const now = beams.get(id)?.now;
      return now ? { pan: now.pan || 0, tilt: now.tilt || 0 } : null;
    },
    // the brightness shown now (with a strobe's flash), for tests
    shown: (id) => {
      const beam = beams.get(id);
      return beam?.now ? beam.now.intensity * beam.gate : 0;
    },
    // how many of the pool's lights are on, for tests and the scene's data attributes
    litCount: () => lights.filter((l) => l.intensity > 0).length,
  };
}
