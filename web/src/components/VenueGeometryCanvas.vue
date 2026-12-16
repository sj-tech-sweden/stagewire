<template>
  <div>
    <div
      ref="host"
      class="canvas-host"
      :class="{ 'hand-cursor': drawFootprint || drawStage || drawSurface }"
      :data-zoom="zoom"
      :data-offset="`${offset.x},${offset.y}`"
      data-testid="geometry-canvas"
    >
      <!-- Zoom and pan: the stage fills the host and is moved (offset) and scaled (zoom) over the
           venue. Dragging empty canvas pans (dragDistance keeps a tap a click, so drawing still
           works); the wheel and a pinch zoom about the pointer; the buttons zoom / fit. -->
      <v-stage
        ref="stageRef"
        :config="{ width: hostWidth, height: hostHeight, x: offset.x, y: offset.y, draggable: !pinching, dragDistance: 4 }"
        @click="onStageClick"
        @tap="onStageClick"
        @mousemove="onPointerMove"
        @mouseleave="pointer = null"
        @dragend="onPanEnd"
        @wheel="onWheel"
        @touchmove="onTouchMove"
        @touchend="onTouchEnd"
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
              :config="{ ...vertexConfig(p), listening: !drawStage && !drawSurface }"
              @dragmove="(e) => onVertexDragMove(e, i, 'footprint')"
              @dragend="(e) => onVertexDragEnd(e, i, 'footprint')"
              @dblclick="() => onVertexDblClick(i, 'footprint')"
              @dbltap="() => onVertexDblClick(i, 'footprint')"
            />
          </template>
          <template v-else>
            <v-rect :config="footprintRectConfig" />
            <v-text :config="venueLabelConfig" />
            <!-- Green handle resizes the venue footprint. -->
            <!-- while a surface is drawn these handles sit on the very corners being clicked, so
                 they let the click through to the canvas -->
            <v-circle
              :config="{ ...venueResizeHandle, listening: !drawing }"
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
                :config="{ ...vertexConfig(p), listening: !drawFootprint && !drawSurface }"
                @dragmove="(e) => onVertexDragMove(e, i, 'stage')"
                @dragend="(e) => onVertexDragEnd(e, i, 'stage')"
                @dblclick="() => onVertexDblClick(i, 'stage')"
                @dbltap="() => onVertexDblClick(i, 'stage')"
              />
            </template>
            <template v-else>
              <v-rect
                :config="{ ...stageRectConfig, listening: !drawing, draggable: !drawing }"
                @dragend="onStageDragEnd"
              />
              <v-text :config="stageLabelConfig" />
              <!-- Blue handle resizes the stage (distinct from the green venue handle). -->
              <v-circle
                :config="{ ...stageResizeHandle, listening: !drawing }"
                @dragend="onStageResize"
              />
            </template>
          </v-group>

          <!-- Roofs and floors (#269): roofs dashed orange, floors tinted (grey where nothing can
               stand under them). Drawn on top so a balcony over the stage is still seen. Only
               the surface being edited takes the pointer: its corners drag, double-click removes. -->
          <v-line
            v-for="cfg in surfaceLines"
            :key="cfg.key"
            :config="cfg"
          />
          <v-text
            v-for="cfg in surfaceLabels"
            :key="cfg.key"
            :config="cfg"
          />
          <v-line
            v-if="cutLineConfig"
            :config="cutLineConfig"
          />
          <!-- Tap an outline's edge to edit that surface (an invisible, wide hit line; the tinted
               fill does not take the pointer, so the stage under a roof still drags). -->
          <v-line
            v-for="cfg in surfaceHits"
            :key="cfg.key"
            :config="cfg"
            @click="emit('select-surface', cfg.surfaceId)"
            @tap="emit('select-surface', cfg.surfaceId)"
          />
          <!-- "+" on each edge of the outline being edited: drag it out to insert a corner. -->
          <v-circle
            v-for="h in edgeHandles"
            :key="h.key"
            :config="h.config"
            @dragmove="(e) => onEdgeDragMove(e, h)"
            @dragend="(e) => onEdgeDragEnd(e, h)"
          />
          <!-- Drawing aid: the wall the next click adds, with its length and angle (CAD-style). -->
          <template v-if="preview">
            <v-line :config="preview.line" />
            <v-circle :config="preview.dot" />
            <v-label :config="preview.labelBox">
              <v-tag :config="{ fill: 'rgba(0, 0, 0, 0.7)', cornerRadius: 3 }" />
              <v-text :config="preview.text" />
            </v-label>
          </template>
          <template v-if="editedSurface">
            <v-circle
              v-for="(p, i) in editedSurface.polygon"
              :key="`sc${i}`"
              :config="{ ...vertexConfig(p), fill: '#4DD0E1', stroke: '#00838F' }"
              @dragmove="(e) => onSurfaceCornerDragMove(e, i)"
              @dragend="(e) => onSurfaceCornerDragEnd(e, i)"
              @dblclick="() => emit('surface-change', removeCorner(editedSurface, i))"
              @dbltap="() => emit('surface-change', removeCorner(editedSurface, i))"
            />
          </template>
        </v-layer>
      </v-stage>
      <div
        class="zoom-tools"
        data-testid="geometry-zoom"
      >
        <q-btn
          dense
          round
          size="sm"
          icon="zoom_in"
          color="grey-8"
          :aria-label="t('venues.geometry.zoomIn')"
          data-testid="geometry-zoom-in"
          @click="zoomBy(1.25)"
        />
        <q-btn
          dense
          round
          size="sm"
          icon="zoom_out"
          color="grey-8"
          :aria-label="t('venues.geometry.zoomOut')"
          data-testid="geometry-zoom-out"
          @click="zoomBy(1 / 1.25)"
        />
        <q-btn
          dense
          round
          size="sm"
          icon="fit_screen"
          :color="userZoom === null ? 'primary' : 'grey-8'"
          :aria-label="t('venues.geometry.zoomFit')"
          data-testid="geometry-zoom-fit"
          @click="fitView"
        />
      </div>
    </div>

    <div class="text-caption text-grey-6 q-mt-xs">
      {{ drawFootprint || drawStage || drawSurface ? t('venues.geometry.drawHint') : t('venues.geometry.hint') }}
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
          data-edit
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
        data-edit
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
          data-edit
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
        data-edit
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
import {
  EDITOR_MAX_ZOOM,
  EDITOR_MIN_ZOOM,
  fitZoom,
  polygonBounds,
  stairTreads,
  stairsFromFields,
} from '@/utils/plotFrame';
import { zoomAround } from '@/utils/plotBounds';
import {
  addCorner,
  angleOf,
  insertCorner,
  centroid,
  lockedCorner,
  moveCorner,
  pointAt,
  removeCorner,
  snapPoint,
} from '@/utils/surfaces';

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
  // Roofs and floors (utils/surfaces.js, venue cm): every surface is outlined; the one whose id
  // is `surfaceId` (a stored one) gets corner handles, and with `drawSurface` a click on empty
  // canvas adds a corner to it. `cut` ({ axis, pos }) marks where the section view cuts.
  surfaces: { type: Array, default: () => [] },
  surfaceId: { type: String, default: null },
  drawSurface: { type: Boolean, default: false },
  cut: { type: Object, default: null },
  // Drawing aids, shared by every draw mode (footprint, stage, surface): with `drawLength` (cm) set
  // the next corner lands exactly that far from the last, turned towards the pointer (or at
  // `drawAngle` degrees when that is set: 0 = right, 90 = down the plan, clockwise).
  drawLength: { type: Number, default: 0 },
  drawAngle: { type: Number, default: null },
});
// change: venue fields; surface-change: the whole edited surface (corners moved keep its plane)
// select-surface: an outline was tapped (the page selects it, turning derived surfaces into stored)
const emit = defineEmits(['change', 'surface-change', 'select-surface']);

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
// The fitted zoom shows the whole venue (never past 1.5x); zooming by hand replaces it until "fit".
const fit = computed(() => Math.min(1.5, fitZoom(frame.value, hostWidth.value, hostHeight.value, 12)));
const userZoom = ref(null);
const pan = ref({ x: 0, y: 0 });
const zoom = computed(() => userZoom.value ?? fit.value);
// fitted: centred across the width, from the top
const offset = computed(() =>
  userZoom.value === null
    ? { x: Math.max(0, Math.round((hostWidth.value - frame.value.width * fit.value) / 2)), y: 0 }
    : pan.value,
);
const canvasW = computed(() => Math.round(frame.value.width * zoom.value));
const canvasH = computed(() => Math.round(frame.value.height * zoom.value));

function setView(next) {
  userZoom.value = next.zoom;
  pan.value = next.offset;
}
function zoomAt(factor, anchor) {
  setView(zoomAround({ zoom: zoom.value, offset: offset.value }, factor, anchor, EDITOR_MIN_ZOOM, EDITOR_MAX_ZOOM));
}
const zoomBy = (factor) => zoomAt(factor, { x: hostWidth.value / 2, y: hostHeight.value / 2 });
function fitView() {
  userZoom.value = null;
  pan.value = { x: 0, y: 0 };
}
function onWheel(e) {
  e.evt.preventDefault();
  const anchor = stageRef.value.getStage().getPointerPosition();
  if (anchor) zoomAt(e.evt.deltaY < 0 ? 1.15 : 1 / 1.15, anchor);
}
// a drag of empty canvas pans; shapes' own drags bubble here too and are not pans
function onPanEnd(e) {
  const stage = stageRef.value?.getStage();
  if (e.target !== stage) return;
  setView({ zoom: zoom.value, offset: { x: stage.x(), y: stage.y() } });
}
// two fingers zoom about their midpoint (one finger pans, via the stage drag)
const pinching = ref(false);
let lastPinch = null;
function onTouchMove(e) {
  const touches = e.evt.touches;
  if (!touches || touches.length !== 2) return;
  e.evt.preventDefault();
  const stage = stageRef.value.getStage();
  if (stage.isDragging()) stage.stopDrag();
  pinching.value = true;
  const rect = stage.container().getBoundingClientRect();
  const [a, b] = [touches[0], touches[1]];
  const dist = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
  const mid = { x: (a.clientX + b.clientX) / 2 - rect.left, y: (a.clientY + b.clientY) / 2 - rect.top };
  if (lastPinch && lastPinch > 0) zoomAt(dist / lastPinch, mid);
  lastPinch = dist;
}
function onTouchEnd() {
  lastPinch = null;
  pinching.value = false;
}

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

// --- roofs and floors ----------------------------------------------------------------------------
const editedSurface = computed(
  () => props.surfaces.find((s) => s.id === props.surfaceId && !s.derived) || null,
);
function surfaceStyle(s) {
  if (s.kind === 'roof') return { stroke: '#FFA726', dash: [10, 6], fill: undefined };
  if (s.solid_below) return { stroke: '#78909C', fill: 'rgba(120, 144, 156, 0.22)' };
  if (s.id === 'ground') return { stroke: '#607D8B', fill: undefined };
  return { stroke: '#42A5F5', fill: 'rgba(66, 165, 245, 0.18)' };
}
const surfaceLines = computed(() =>
  // roofs last so a roof's dashed outline is never hidden under a floor's tint
  [...props.surfaces]
    .sort((a, b) => (a.kind === 'roof') - (b.kind === 'roof'))
    .map((s) => {
      const style = surfaceStyle(s);
      const selected = s.id === props.surfaceId;
      return {
        key: `surf-${s.id}`,
        points: s.polygon.flatMap(([x, y]) => [x * zoom.value, y * zoom.value]),
        closed: true,
        stroke: selected ? ($q.dark.isActive ? '#FFFFFF' : '#1B5E20') : style.stroke,
        strokeWidth: selected ? 3 : 1.5,
        dash: style.dash,
        fill: style.fill,
        listening: false,
      };
    }),
);
const surfaceLabels = computed(() =>
  props.surfaces
    .filter((s) => s.kind === 'floor' && s.id !== 'ground' && !s.id.startsWith('stair:'))
    .map((s) => {
      const [x, y] = centroid(s.polygon);
      return {
        key: `surf-label-${s.id}`,
        x: x * zoom.value - 60,
        y: y * zoom.value - 6,
        width: 120,
        align: 'center',
        text: s.name || s.id,
        fontSize: 11,
        fill: $q.dark.isActive ? '#90CAF9' : '#0D47A1',
        listening: false,
      };
    }),
);
const cutLineConfig = computed(() => {
  if (!props.cut) return null;
  const at = props.cut.pos * zoom.value;
  return {
    points: props.cut.axis === 'x' ? [0, at, canvasW.value, at] : [at, 0, at, canvasH.value],
    stroke: '#EF5350',
    strokeWidth: 2,
    dash: [6, 4],
    listening: false,
  };
});
// --- drawing and dragging corners (footprint, stage, surfaces) -----------------------------------
// Everything here works in venue cm; the stage's own outline is stored stage-relative, so it is
// moved by the stage offset on the way in and out.
const drawing = computed(() => props.drawFootprint || props.drawStage || props.drawSurface);
const toVenue = (pts) => pts.map(([x, y]) => [x + props.stageX, y + props.stageY]);
const footprintOutline = computed(() =>
  props.footprintShape === 'custom_polygon' && props.footprintPolygon.length >= 3
    ? props.footprintPolygon
    : [[0, 0], [props.venueWidth, 0], [props.venueWidth, props.venueHeight], [0, props.venueHeight]],
);
const stageOutline = computed(() =>
  toVenue(
    props.stageShape === 'custom_polygon' && props.stagePolygon.length >= 3
      ? props.stagePolygon
      : [[0, 0], [props.stageW, 0], [props.stageW, props.stageH], [0, props.stageH]],
  ),
);
// The outline being drawn or dragged ('footprint' | 'stage' | 'surface'), in venue cm.
function outlineOf(kind) {
  if (kind === 'footprint') return props.footprintPolygon;
  if (kind === 'stage') return toVenue(props.stagePolygon);
  return editedSurface.value?.polygon || [];
}
const drawKind = computed(() => {
  if (props.drawSurface) return 'surface';
  if (props.drawFootprint) return 'footprint';
  return props.drawStage ? 'stage' : null;
});
// What a corner snaps to (utils/surfaces.snapPoint): every outline except the one being edited,
// whose own corners are only lined up with (snapping onto them would collapse an edge).
function snapTargets(kind) {
  const out = [];
  if (kind !== 'footprint') out.push(footprintOutline.value);
  if (kind !== 'stage') out.push(stageOutline.value);
  for (const s of props.surfaces) {
    if (!(kind === 'surface' && s.id === props.surfaceId)) out.push(s.polygon);
  }
  return out;
}
// about 12 screen px, whatever the zoom
const snapTol = () => 12 / zoom.value;
const snapIn = (kind, x, y, align) =>
  snapPoint([x, y], { polygons: snapTargets(kind), align: align.filter(Boolean), tol: snapTol() });
const angleTyped = () => props.drawAngle != null && props.drawAngle !== '' && Number.isFinite(Number(props.drawAngle));

// Where the next drawn corner goes for a pointer at (x, y) venue cm: a typed length (and angle)
// from the last corner, else snapped (lined up with the last and the first corner).
function nextCorner(kind, x, y) {
  const poly = outlineOf(kind);
  const last = poly.at(-1);
  if (last && props.drawLength > 0) {
    if (angleTyped()) return pointAt(last, props.drawLength, Number(props.drawAngle));
    return lockedCorner(last, [x, y], props.drawLength);
  }
  return snapIn(kind, x, y, [last, poly[0]]);
}

function addDrawnCorner(kind, [x, y]) {
  if (kind === 'surface') {
    if (editedSurface.value) emit('surface-change', addCorner(editedSurface.value, x, y));
  } else if (kind === 'footprint') {
    emitChange({ footprint_polygon: [...props.footprintPolygon, [x, y]] });
  } else {
    emitChange({ stage_polygon: [...props.stagePolygon, [x - props.stageX, y - props.stageY]] });
  }
}

// "Add corner" in the drawing bar: a typed length and angle place it without a click.
function addTypedCorner() {
  const kind = drawKind.value;
  const last = kind && outlineOf(kind).at(-1);
  if (!last || !(props.drawLength > 0) || !angleTyped()) return false;
  addDrawnCorner(kind, pointAt(last, props.drawLength, Number(props.drawAngle)));
  return true;
}
defineExpose({ addTypedCorner });

const pointer = ref(null);
function onPointerMove() {
  if (!drawing.value) return;
  const pos = stageRef.value.getStage().getRelativePointerPosition();
  pointer.value = pos ? [pos.x / zoom.value, pos.y / zoom.value] : null;
}
const preview = computed(() => {
  const kind = drawKind.value;
  if (!kind) return null;
  const last = outlineOf(kind).at(-1);
  // a typed angle shows where the corner goes even before the pointer moves (phones have none)
  const typed = last && props.drawLength > 0 && angleTyped();
  if (!last || (!pointer.value && !typed)) return null;
  const at = nextCorner(kind, ...(pointer.value || last));
  if (!at) return null;
  const z = zoom.value;
  const len = Math.hypot(at[0] - last[0], at[1] - last[1]);
  return {
    line: {
      points: [last[0] * z, last[1] * z, at[0] * z, at[1] * z],
      stroke: '#FF7043',
      strokeWidth: 2,
      dash: [6, 4],
      listening: false,
    },
    dot: { x: at[0] * z, y: at[1] * z, radius: 4, fill: '#FF7043', listening: false },
    labelBox: { x: at[0] * z + 8, y: at[1] * z + 8, listening: false },
    text: {
      text: `${(len / 100).toFixed(2)} m · ${Math.round(angleOf(last, at))}°`,
      fontSize: 11,
      padding: 3,
      fill: '#FFFFFF',
    },
  };
});

// --- editing existing outlines ---------------------------------------------------------------------
const surfaceHits = computed(() =>
  drawing.value
    ? []
    : props.surfaces
        .filter((s) => !s.id.startsWith('stair:'))
        .map((s) => ({
          key: `hit-${s.id}`,
          surfaceId: s.id,
          // open, with the first corner repeated: a closed line's hit region is its whole area,
          // so a roof over the venue caught every tap inside it
          points: [...s.polygon, s.polygon[0]].flatMap(([x, y]) => [x * zoom.value, y * zoom.value]),
          stroke: 'rgba(0, 0, 0, 0)',
          strokeWidth: 1,
          hitStrokeWidth: 14,
        })),
);
// The outlines whose edges get a "+" handle: the surface being edited, and a drawn footprint or
// stage (their corners already drag). Not while drawing: a click there adds a corner instead.
const edgeTargets = computed(() => {
  if (drawing.value) return [];
  const out = [];
  if (editedSurface.value && editedSurface.value.polygon.length >= 3) out.push('surface');
  if (props.footprintShape === 'custom_polygon' && props.footprintPolygon.length >= 3) out.push('footprint');
  if (props.stageShape === 'custom_polygon' && props.stagePolygon.length >= 3) out.push('stage');
  return out;
});
const edgeHandles = computed(() =>
  edgeTargets.value.flatMap((kind) => {
    const poly = outlineOf(kind);
    return poly.map((p, i) => {
      const q = poly[(i + 1) % poly.length];
      return {
        key: `edge-${kind}-${i}`,
        kind,
        index: i,
        config: {
          x: ((p[0] + q[0]) / 2) * zoom.value,
          y: ((p[1] + q[1]) / 2) * zoom.value,
          radius: 5,
          fill: 'rgba(255, 255, 255, 0.85)',
          stroke: kind === 'surface' ? '#00838F' : '#F9A825',
          strokeWidth: 2,
          draggable: true,
        },
      };
    });
  }),
);
const snappedEdge = (e, h) => {
  const poly = outlineOf(h.kind);
  return snapIn(h.kind, e.target.x() / zoom.value, e.target.y() / zoom.value, [
    poly[h.index],
    poly[(h.index + 1) % poly.length],
  ]);
};
function onEdgeDragMove(e, h) {
  const [x, y] = snappedEdge(e, h);
  e.target.position({ x: x * zoom.value, y: y * zoom.value });
}
function onEdgeDragEnd(e, h) {
  const [x, y] = snappedEdge(e, h);
  // back to the edge's middle; the new corner (and its own handles) redraw from the data
  e.target.position({ x: h.config.x, y: h.config.y });
  if (h.kind === 'surface') {
    emit('surface-change', insertCorner(editedSurface.value, h.index, x, y));
    return;
  }
  const local = h.kind === 'stage' ? [x - props.stageX, y - props.stageY] : [x, y];
  const src = h.kind === 'stage' ? props.stagePolygon : props.footprintPolygon;
  const poly = [...src.slice(0, h.index + 1), local, ...src.slice(h.index + 1)];
  emitChange(h.kind === 'stage' ? { stage_polygon: poly } : { footprint_polygon: poly });
}

function neighbours(poly, i) {
  if (poly.length < 2) return [];
  return [poly[(i - 1 + poly.length) % poly.length], poly[(i + 1) % poly.length]];
}
const snappedSurfaceCorner = (e, i) =>
  snapIn('surface', e.target.x() / zoom.value, e.target.y() / zoom.value, neighbours(outlineOf('surface'), i));
// snapping shows while dragging: the handle jumps onto the corner / wall / line it will land on
function onSurfaceCornerDragMove(e, i) {
  const [x, y] = snappedSurfaceCorner(e, i);
  e.target.position({ x: x * zoom.value, y: y * zoom.value });
}
function onSurfaceCornerDragEnd(e, i) {
  const [x, y] = snappedSurfaceCorner(e, i);
  emit('surface-change', moveCorner(editedSurface.value, i, x, y));
}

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

// Click on empty canvas while drawing appends a corner to whatever is being drawn.
function onStageClick(e) {
  if (e.target !== stageRef.value?.getStage()) return;
  const kind = drawKind.value;
  if (!kind) return;
  const pos = stageRef.value.getStage().getRelativePointerPosition();
  const at = nextCorner(kind, pos.x / zoom.value, pos.y / zoom.value);
  if (at) addDrawnCorner(kind, at);
}

// A footprint or stage corner dragged on the plan snaps like a surface corner (venue cm; the stage
// group draws its corners stage-relative).
function snappedVertex(e, i, kind) {
  const off = kind === 'stage' ? [props.stageX, props.stageY] : [0, 0];
  const [x, y] = snapIn(
    kind,
    e.target.x() / zoom.value + off[0],
    e.target.y() / zoom.value + off[1],
    neighbours(outlineOf(kind), i),
  );
  return [x - off[0], y - off[1]];
}
function onVertexDragMove(e, i, kind) {
  const [x, y] = snappedVertex(e, i, kind);
  e.target.position({ x: x * zoom.value, y: y * zoom.value });
}
function onVertexDragEnd(e, i, kind) {
  const [x, y] = snappedVertex(e, i, kind);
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
  position: relative;
  width: 100%;
  height: clamp(320px, 60vh, 680px);
  overflow: hidden;
  border-radius: 4px;
  touch-action: none;
  border: 1px solid rgba(128, 128, 128, 0.35);
}
.hand-cursor :deep(canvas) {
  cursor: crosshair;
}
.zoom-tools {
  position: absolute;
  top: 6px;
  right: 6px;
  display: flex;
  gap: 4px;
  z-index: 1;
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
