<template>
  <div>
    <div
      ref="host"
      class="canvas-host"
      :class="{ 'hand-cursor': drawFootprint || drawStage }"
    >
      <v-stage
        ref="stageRef"
        :config="{ width: canvasW, height: canvasH, x: 0, y: 0 }"
        @click="onStageClick"
        @tap="onStageClick"
      >
        <v-layer>
          <!-- Faint bounding box that the whole drawing sits inside. -->
          <v-rect :config="boundsConfig" />

          <!-- Footprint: rectangle (presets) or drawn polygon (custom_polygon). -->
          <template v-if="footprintShape === 'custom_polygon'">
            <v-line :config="footprintLineConfig" />
            <v-circle
              v-for="(p, i) in footprintPolygon"
              :key="`f${i}`"
              :config="vertexConfig(p)"
              @dragend="(e) => onVertexDragEnd(e, i, 'footprint')"
              @dblclick="() => onVertexDblClick(i, 'footprint')"
              @dbltap="() => onVertexDblClick(i, 'footprint')"
            />
          </template>
          <template v-else>
            <v-rect :config="footprintRectConfig" />
            <v-text :config="venueLabelConfig" />
            <!-- Green handle resizes the venue footprint. -->
            <v-circle
              :config="venueResizeHandle"
              @dragend="onVenueResize"
            />
          </template>

          <!-- Stage group (translated to its position inside the venue). -->
          <v-group :config="{ x: stageX * zoom, y: stageY * zoom }">
            <!-- Stairs: treads get darker towards the floor; the label gives steps and deck height. -->
            <v-rect
              v-for="(tread, i) in treadRects"
              :key="`tread${i}`"
              :config="tread"
            />
            <v-text
              v-for="label in stairLabels"
              :key="`stairlabel${label.id}`"
              :config="label"
            />
            <template v-if="stageShape === 'custom_polygon'">
              <v-line :config="stageLineConfig" />
              <v-circle
                v-for="(p, i) in stagePolygon"
                :key="`s${i}`"
                :config="vertexConfig(p)"
                @dragend="(e) => onVertexDragEnd(e, i, 'stage')"
                @dblclick="() => onVertexDblClick(i, 'stage')"
                @dbltap="() => onVertexDblClick(i, 'stage')"
              />
            </template>
            <template v-else>
              <v-rect
                :config="stageRectConfig"
                @dragend="onStageDragEnd"
              />
              <v-text :config="stageLabelConfig" />
              <!-- Blue handle resizes the stage (distinct from the green venue handle). -->
              <v-circle
                :config="stageResizeHandle"
                @dragend="onStageResize"
              />
            </template>
          </v-group>
        </v-layer>
      </v-stage>
    </div>

    <div class="text-caption text-grey-6 q-mt-xs">
      {{ drawFootprint || drawStage ? t('venues.geometry.drawHint') : t('venues.geometry.hint') }}
    </div>
    <div class="row q-gutter-sm q-mt-xs items-center text-caption">
      <span class="row items-center no-wrap">
        <span class="handle-swatch bg-venue" /> {{ t('venues.geometry.venueHandle') }}
      </span>
      <span class="row items-center no-wrap">
        <span class="handle-swatch bg-stage" /> {{ t('venues.geometry.stageHandle') }}
      </span>
      <span class="text-grey-7">{{ t('venues.geometry.handleHint') }}</span>
    </div>

    <!-- Precise corner editor: set every wall endpoint exactly, even while drawing. -->
    <div
      v-if="footprintShape === 'custom_polygon' && footprintPolygon.length"
      class="q-mt-sm"
    >
      <div class="text-caption text-grey-7">
        {{ t('venues.geometry.footprintCorners') }}
      </div>
      <div
        v-for="(p, i) in footprintPolygon"
        :key="`fe${i}`"
        class="row items-center q-gutter-xs q-mb-xs"
      >
        <span
          class="text-caption text-grey-6"
          style="width: 22px"
        >{{ i + 1 }}.</span>
        <q-input
          dense
          outlined
          type="number"
          :label="t('venues.geometry.xCm')"
          :model-value="p[0]"
          class="col"
          @update:model-value="(v) => onVertexInput('footprint', i, 0, v)"
        />
        <q-input
          dense
          outlined
          type="number"
          :label="t('venues.geometry.yCm')"
          :model-value="p[1]"
          class="col"
          @update:model-value="(v) => onVertexInput('footprint', i, 1, v)"
        />
        <q-btn
          dense
          flat
          round
          icon="remove_circle"
          color="negative"
          :disable="footprintPolygon.length <= 3"
          @click="removeVertex('footprint', i)"
        />
      </div>
      <q-btn
        dense
        flat
        no-caps
        icon="add"
        :label="t('venues.geometry.addCorner')"
        @click="addVertex('footprint')"
      />
    </div>

    <div
      v-if="stageShape === 'custom_polygon' && stagePolygon.length"
      class="q-mt-sm"
    >
      <div class="text-caption text-grey-7">
        {{ t('venues.geometry.stageCorners') }}
      </div>
      <div
        v-for="(p, i) in stagePolygon"
        :key="`se${i}`"
        class="row items-center q-gutter-xs q-mb-xs"
      >
        <span
          class="text-caption text-grey-6"
          style="width: 22px"
        >{{ i + 1 }}.</span>
        <q-input
          dense
          outlined
          type="number"
          :label="t('venues.geometry.xCm')"
          :model-value="p[0]"
          class="col"
          @update:model-value="(v) => onVertexInput('stage', i, 0, v)"
        />
        <q-input
          dense
          outlined
          type="number"
          :label="t('venues.geometry.yCm')"
          :model-value="p[1]"
          class="col"
          @update:model-value="(v) => onVertexInput('stage', i, 1, v)"
        />
        <q-btn
          dense
          flat
          round
          icon="remove_circle"
          color="negative"
          :disable="stagePolygon.length <= 3"
          @click="removeVertex('stage', i)"
        />
      </div>
      <q-btn
        dense
        flat
        no-caps
        icon="add"
        :label="t('venues.geometry.addCorner')"
        @click="addVertex('stage')"
      />
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { fitZoom, polygonBounds, stairTreads, stairsFromFields } from '@/utils/plotFrame';

const props = defineProps({
  venueWidth: { type: Number, default: 0 },
  venueHeight: { type: Number, default: 0 },
  stageX: { type: Number, default: 0 },
  stageY: { type: Number, default: 0 },
  stageW: { type: Number, default: 0 },
  stageH: { type: Number, default: 0 },
  footprintShape: { type: String, default: 'rectangular' },
  footprintPolygon: { type: Array, default: () => [] },
  stageShape: { type: String, default: 'proscenium' },
  stagePolygon: { type: Array, default: () => [] },
  // staircases (stage-relative cm, see stairsFromFields) and the deck height they climb to
  stairs: { type: Array, default: () => [] },
  deckHeight: { type: Number, default: 0 },
  // When true, a click on empty canvas appends a corner to that polygon.
  drawFootprint: { type: Boolean, default: false },
  drawStage: { type: Boolean, default: false },
});
const emit = defineEmits(['change']);

const { t } = useI18n({ useScope: 'global' });
const $q = useQuasar();

const host = ref(null);
const stageRef = ref(null);
const hostWidth = ref(640);
const hostHeight = ref(380);

let observer = null;
onMounted(() => {
  const fit = () => {
    hostWidth.value = Math.max(280, host.value?.clientWidth || 640);
    hostHeight.value = Math.max(240, host.value?.clientHeight || 380);
  };
  fit();
  observer = new ResizeObserver(fit);
  observer.observe(host.value);
});
onBeforeUnmount(() => observer?.disconnect());

// The drawing surface: the footprint bounding box, grown to enclose the stage.
const frame = computed(() => {
  const fp =
    props.footprintShape === 'custom_polygon' && props.footprintPolygon.length >= 3
      ? polygonBounds(props.footprintPolygon)
      : { w: props.venueWidth, h: props.venueHeight };
  const sp =
    props.stageShape === 'custom_polygon' && props.stagePolygon.length >= 3
      ? polygonBounds(props.stagePolygon)
      : { w: props.stageW, h: props.stageH };
  const stairsRight = Math.max(0, ...stairsFromFields(props.stairs).map((st) => st.x + st.w));
  const stairsBottom = Math.max(0, ...stairsFromFields(props.stairs).map((st) => st.y + st.h));
  return {
    width: Math.max(fp.w, props.stageX + sp.w, props.stageX + stairsRight, 100),
    height: Math.max(fp.h, props.stageY + sp.h, props.stageY + stairsBottom, 100),
  };
});
const stairList = computed(() => stairsFromFields(props.stairs));
const treadRects = computed(() =>
  stairList.value.flatMap((stair) =>
    stairTreads(stair).map((tr, i) => ({
      x: tr.x * zoom.value,
      y: tr.y * zoom.value,
      width: tr.w * zoom.value,
      height: tr.h * zoom.value,
      fill: $q.dark.isActive
        ? `rgba(144, 164, 174, ${0.18 + (i / stair.steps) * 0.3})`
        : `rgba(96, 125, 139, ${0.15 + (i / stair.steps) * 0.3})`,
      stroke: '#546e7a',
      strokeWidth: 1,
      listening: false,
    })),
  ),
);
const stairLabels = computed(() =>
  stairList.value.map((stair) => ({
    id: stair.id,
    x: stair.x * zoom.value + 3,
    y: stair.y * zoom.value + 3,
    width: Math.max(10, stair.w * zoom.value - 6),
    text: t('workspace.stairLabel', { n: stair.steps, h: props.deckHeight }),
    fontSize: 10,
    fill: $q.dark.isActive ? '#cfd8dc' : '#263238',
    listening: false,
  })),
);
// Fit the frame into the host (both axes), but never zoom past 1.5x or below readability.
const zoom = computed(() => Math.min(1.5, fitZoom(frame.value, hostWidth.value, hostHeight.value, 12)));
const canvasW = computed(() => Math.round(frame.value.width * zoom.value));
const canvasH = computed(() => Math.round(frame.value.height * zoom.value));

const COL = {
  venueFill: $q.dark.isActive ? '#0b1013' : '#ECEFF1',
  venueStroke: '#455a64',
  stageFill: $q.dark.isActive ? '#0f161a' : '#FAFAFA',
  stageStroke: '#37474f',
};

const boundsConfig = computed(() => ({
  x: 0,
  y: 0,
  width: canvasW.value,
  height: canvasH.value,
  fill: COL.venueFill,
  stroke: '#90a4ae',
  strokeWidth: 1,
  listening: false,
}));
const footprintRectConfig = computed(() => ({
  x: 0,
  y: 0,
  width: Math.max(0, props.venueWidth) * zoom.value,
  height: Math.max(0, props.venueHeight) * zoom.value,
  fill: COL.venueFill,
  stroke: COL.venueStroke,
  strokeWidth: 2,
  listening: false,
}));
const footprintLineConfig = computed(() => ({
  points: props.footprintPolygon.flatMap(([x, y]) => [x * zoom.value, y * zoom.value]),
  closed: true,
  fill: 'rgba(69, 90, 100, 0.06)',
  stroke: COL.venueStroke,
  strokeWidth: 2,
  dash: [8, 4],
  listening: false,
}));
const stageRectConfig = computed(() => ({
  x: 0,
  y: 0,
  width: Math.max(0, props.stageW) * zoom.value,
  height: Math.max(0, props.stageH) * zoom.value,
  fill: COL.stageFill,
  stroke: COL.stageStroke,
  strokeWidth: 2,
  draggable: true,
  listening: true,
}));
const stageLineConfig = computed(() => ({
  points: props.stagePolygon.flatMap(([x, y]) => [x * zoom.value, y * zoom.value]),
  closed: true,
  fill: $q.dark.isActive ? 'rgba(15, 22, 26, 0.6)' : 'rgba(255, 255, 255, 0.6)',
  stroke: COL.stageStroke,
  strokeWidth: 2,
  listening: false,
}));
const venueResizeHandle = computed(() => ({
  x: Math.max(0, props.venueWidth) * zoom.value,
  y: Math.max(0, props.venueHeight) * zoom.value,
  radius: 9,
  fill: '#35A853',
  stroke: '#1B5E20',
  strokeWidth: 2,
  draggable: true,
  listening: true,
}));
const stageResizeHandle = computed(() => ({
  x: Math.max(0, props.stageW) * zoom.value,
  y: Math.max(0, props.stageH) * zoom.value,
  radius: 9,
  // Blue so it is never mistaken for the green venue handle.
  fill: '#1E88E5',
  stroke: '#0D47A1',
  strokeWidth: 2,
  draggable: true,
  listening: true,
}));
// Labels sit just inside each shape so the two handles are self-explanatory.
const venueLabelConfig = computed(() => ({
  x: 6,
  y: 4,
  text: t('venues.geometry.venueHandle'),
  fontSize: 12,
  fontStyle: 'bold',
  fill: $q.dark.isActive ? '#7BD88F' : '#1B5E20',
  listening: false,
}));
const stageLabelConfig = computed(() => ({
  x: 6,
  y: -16,
  text: t('venues.geometry.stageHandle'),
  fontSize: 12,
  fontStyle: 'bold',
  fill: $q.dark.isActive ? '#90CAF9' : '#0D47A1',
  listening: false,
}));

function vertexConfig(p) {
  return {
    x: p[0] * zoom.value,
    y: p[1] * zoom.value,
    radius: 7,
    fill: '#FFEB3B',
    stroke: '#F9A825',
    strokeWidth: 2,
    draggable: true,
    listening: true,
  };
}

function emitChange(partial) {
  emit('change', partial);
}

function currentPolygon(kind) {
  return kind === 'footprint' ? props.footprintPolygon : props.stagePolygon;
}

// Click on empty canvas while drawing appends a corner (footprint in venue cm,
// stage in stage-relative cm).
function onStageClick(e) {
  if (e.target !== stageRef.value?.getStage()) return;
  if (!props.drawFootprint && !props.drawStage) return;
  const pos = stageRef.value.getStage().getRelativePointerPosition();
  const cmX = Math.round(pos.x / zoom.value);
  const cmY = Math.round(pos.y / zoom.value);
  if (props.drawFootprint) {
    emitChange({ footprint_polygon: [...props.footprintPolygon, [cmX, cmY]] });
  } else if (props.drawStage) {
    emitChange({ stage_polygon: [...props.stagePolygon, [cmX - props.stageX, cmY - props.stageY]] });
  }
}

function onVertexDragEnd(e, i, kind) {
  const x = Math.round(e.target.x() / zoom.value);
  const y = Math.round(e.target.y() / zoom.value);
  const src = currentPolygon(kind);
  const poly = src.map((p, idx) => (idx === i ? [x, y] : p));
  emitChange(kind === 'footprint' ? { footprint_polygon: poly } : { stage_polygon: poly });
}

function onVertexDblClick(i, kind) {
  const src = currentPolygon(kind);
  if (src.length <= 3) return;
  const poly = src.filter((_, idx) => idx !== i);
  emitChange(kind === 'footprint' ? { footprint_polygon: poly } : { stage_polygon: poly });
}

function onVertexInput(kind, i, axis, value) {
  const v = Number(value);
  const src = currentPolygon(kind);
  const poly = src.map((p, idx) => {
    if (idx !== i) return p;
    const next = [...p];
    next[axis] = Number.isFinite(v) ? v : 0;
    return next;
  });
  emitChange(kind === 'footprint' ? { footprint_polygon: poly } : { stage_polygon: poly });
}

function addVertex(kind) {
  const src = currentPolygon(kind);
  const last = src[src.length - 1] || [0, 0];
  const poly = [...src, [last[0], last[1]]];
  emitChange(kind === 'footprint' ? { footprint_polygon: poly } : { stage_polygon: poly });
}

function removeVertex(kind, i) {
  const src = currentPolygon(kind);
  if (src.length <= 3) return;
  const poly = src.filter((_, idx) => idx !== i);
  emitChange(kind === 'footprint' ? { footprint_polygon: poly } : { stage_polygon: poly });
}

function onVenueResize(e) {
  emitChange({
    venue_width_cm: Math.max(1, Math.round(e.target.x() / zoom.value)),
    venue_height_cm: Math.max(1, Math.round(e.target.y() / zoom.value)),
  });
}

function onStageResize(e) {
  emitChange({
    stage_width_cm: Math.max(1, Math.round(e.target.x() / zoom.value)),
    stage_height_cm: Math.max(1, Math.round(e.target.y() / zoom.value)),
  });
}

function onStageDragEnd(e) {
  emitChange({
    stage_x_cm: Math.round(e.target.x() / zoom.value),
    stage_y_cm: Math.round(e.target.y() / zoom.value),
  });
}
</script>

<style scoped>
.canvas-host {
  width: 100%;
  height: clamp(320px, 52vh, 560px);
  overflow: hidden;
  border-radius: 4px;
  touch-action: none;
  border: 1px solid rgba(128, 128, 128, 0.35);
}
.hand-cursor :deep(canvas) {
  cursor: crosshair;
}
.handle-swatch {
  display: inline-block;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  margin-right: 4px;
  border: 2px solid;
}
.bg-venue {
  background: #35a853;
  border-color: #1b5e20;
}
.bg-stage {
  background: #1e88e5;
  border-color: #0d47a1;
}
</style>
