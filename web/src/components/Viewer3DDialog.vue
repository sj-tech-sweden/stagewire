<template>
  <q-dialog
    :model-value="modelValue"
    maximized
    @update:model-value="(v) => emit('update:modelValue', v)"
    @show="start"
    @hide="stop"
  >
    <q-card
      class="column no-wrap"
      data-testid="viewer-3d-dialog"
    >
      <q-card-section class="row items-center q-py-sm">
        <div class="text-h6 col">
          {{ t('placement.view3dTitle') }}
        </div>
        <q-toggle
          v-model="showRoofs"
          dense
          :label="t('placement.roofs')"
          class="q-mr-md"
          data-testid="viewer-3d-roofs"
        />
        <q-btn
          v-close-popup
          flat
          round
          dense
          icon="close"
          :aria-label="t('app.actions.close')"
          data-testid="viewer-3d-close"
        />
      </q-card-section>
      <div class="q-px-md text-caption text-grey-6">
        {{ t('placement.view3dHint') }}
      </div>
      <!-- The data-* attributes say what was built, for tests and for anyone checking a scene
           without WebGL: how many surfaces and objects, and whether WebGL came up at all. -->
      <div
        ref="host"
        class="col viewer-host"
        data-testid="viewer-3d"
        :data-webgl="webgl"
        :data-surfaces="counts.surfaces"
        :data-objects="counts.objects"
      >
        <div
          v-if="webgl === 'false'"
          class="absolute-center text-grey-5"
        >
          {{ t('placement.noWebgl') }}
        </div>
      </div>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
// static: this whole component is a lazy chunk (defineAsyncComponent in the pages), so three.js
// is still only fetched when the 3D view is first opened
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { objectPose, sceneCentre, surfaceTriangles } from '@/utils/scene3d';
import { isPlotElement } from '@/utils/workspace';

// A read-only 3D view of the venue and everything placed in it (#269, phase 4a): floors, roofs,
// and each object as a box of its real size at its elevation, turned by yaw / pitch / roll, with
// an arrow out of its front so aim and a cabinet on its side are readable. Placement is still
// edited on the plan and in the inspector; this is for checking it. Built when opened and torn
// down when closed (three.js and the WebGL context are not kept alive in the background), and
// rebuilt when the surfaces or the devices change, so a co-editor's move shows up live.
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  surfaces: { type: Array, default: () => [] },
  devices: { type: Array, default: () => [] },
  frame: { type: Object, default: null },
  deviceScale: { type: Number, default: 1 },
});
const emit = defineEmits(['update:modelValue']);
const { t } = useI18n();

const host = ref(null);
const webgl = ref('');
const showRoofs = ref(true);
const counts = reactive({ surfaces: 0, objects: 0 });

const DOMAIN_COLOUR = { audio: 0x3f873f, video: 0x26a69a, lighting: 0xffc107, power: 0xef5350 };
const ELEMENT_COLOUR = 0x42a5f5;

const three = THREE;
let ctx = null; // { renderer, scene, camera, controls, content, roofs, observer }

function render() {
  if (ctx) ctx.renderer.render(ctx.scene, ctx.camera);
}

function disposeGroup(group) {
  group.traverse((obj) => {
    obj.geometry?.dispose();
    if (obj.material) [].concat(obj.material).forEach((m) => m.dispose());
  });
  group.clear();
}

function build() {
  if (!ctx) return;
  const { Line, LineBasicMaterial, Mesh, MeshStandardMaterial, BufferGeometry, Float32BufferAttribute, BoxGeometry, ArrowHelper, Vector3, DoubleSide, Group } = three;
  disposeGroup(ctx.content);
  disposeGroup(ctx.roofs);
  let surfaces = 0;
  for (const s of props.surfaces) {
    if (!s.polygon || s.polygon.length < 3) continue;
    const { positions, indices } = surfaceTriangles(s);
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new Float32BufferAttribute(positions, 3));
    geometry.setIndex(indices);
    geometry.computeVertexNormals();
    const roof = s.kind === 'roof';
    const material = new MeshStandardMaterial({
      color: roof ? 0x90a4ae : s.solid_below ? 0x6d4c41 : 0x5c6b73,
      transparent: roof,
      opacity: roof ? 0.3 : 1,
      side: DoubleSide,
      depthWrite: !roof,
    });
    (roof ? ctx.roofs : ctx.content).add(new Mesh(geometry, material));
    surfaces += 1;
  }
  let objects = 0;
  for (const d of props.devices) {
    const pose = objectPose(d, { frame: props.frame, surfaces: props.surfaces, deviceScale: props.deviceScale });
    if (!pose) continue;
    const group = new Group();
    group.position.set(...pose.position);
    group.rotation.set(...pose.rotation, pose.order);
    const colour = isPlotElement(d) ? ELEMENT_COLOUR : DOMAIN_COLOUR[d.domain] ?? 0x9e9e9e;
    group.add(new Mesh(new BoxGeometry(...pose.size), new MeshStandardMaterial({ color: colour })));
    // the front: three's -z, the plan's "up" at yaw 0
    const reach = Math.max(0.3, pose.size[2]);
    group.add(new ArrowHelper(new Vector3(0, 0, -1), new Vector3(0, 0, -pose.size[2] / 2), reach, 0xffffff, 0.12, 0.08));
    ctx.content.add(group);
    // A raised object floats with no depth cue from above, so drop a line to the floor under it:
    // where it hangs and how high is then readable from any angle.
    if (pose.bottomCm - pose.floorCm > 1) {
      const [px, , pz] = pose.position;
      const drop = new BufferGeometry();
      drop.setAttribute('position', new Float32BufferAttribute([px, pose.floorCm / 100, pz, px, pose.bottomCm / 100, pz], 3));
      ctx.content.add(new Line(drop, new LineBasicMaterial({ color: colour })));
    }
    objects += 1;
  }
  ctx.roofs.visible = showRoofs.value;
  counts.surfaces = surfaces;
  counts.objects = objects;
  render();
}

async function start() {
  await nextTick();
  const { WebGLRenderer, Scene, PerspectiveCamera, AmbientLight, DirectionalLight, Group, Color, GridHelper } = three;
  let renderer;
  try {
    renderer = new WebGLRenderer({ antialias: true });
  } catch {
    webgl.value = 'false';
    return;
  }
  webgl.value = 'true';
  const el = host.value;
  renderer.setPixelRatio(window.devicePixelRatio || 1);
  renderer.setSize(el.clientWidth, el.clientHeight);
  el.appendChild(renderer.domElement);
  const scene = new Scene();
  scene.background = new Color(0x0c1114);
  scene.add(new AmbientLight(0xffffff, 0.7));
  const sun = new DirectionalLight(0xffffff, 1.2);
  sun.position.set(10, 30, 20);
  scene.add(sun);
  const [cx, cy, cz] = sceneCentre(props.frame, props.surfaces);
  const span = Math.max(5, (props.frame?.width || 0) / 100, (props.frame?.height || 0) / 100);
  scene.add(new GridHelper(span * 2, Math.round(span * 2), 0x334, 0x223).translateX(cx).translateZ(cz));
  const camera = new PerspectiveCamera(50, el.clientWidth / Math.max(1, el.clientHeight), 0.05, 1000);
  // from behind the audience end, raised: the usual "looking at the stage" angle
  camera.position.set(cx, cy + span * 0.8, cz + span * 1.2);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(cx, cy, cz);
  controls.update();
  controls.addEventListener('change', render);
  const content = new Group();
  const roofs = new Group();
  scene.add(content, roofs);
  const observer = new ResizeObserver(() => {
    if (!ctx) return;
    renderer.setSize(el.clientWidth, el.clientHeight);
    camera.aspect = el.clientWidth / Math.max(1, el.clientHeight);
    camera.updateProjectionMatrix();
    render();
  });
  observer.observe(el);
  ctx = { renderer, scene, camera, controls, content, roofs, observer };
  build();
}

function stop() {
  if (!ctx) return;
  ctx.observer.disconnect();
  ctx.controls.dispose();
  disposeGroup(ctx.content);
  disposeGroup(ctx.roofs);
  ctx.renderer.dispose();
  ctx.renderer.domElement.remove();
  ctx = null;
}

watch(() => [props.surfaces, props.devices, props.deviceScale], build, { deep: true });
// the pages unmount the dialog when it closes, which can cut its hide transition short
onBeforeUnmount(stop);
watch(showRoofs, (v) => {
  if (ctx) ctx.roofs.visible = v;
  render();
});
</script>

<style scoped>
.viewer-host {
  position: relative;
  min-height: 300px;
  overflow: hidden;
}
</style>
