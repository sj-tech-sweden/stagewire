<template>
  <div>
    <div class="row items-center q-gutter-sm q-mb-xs">
      <q-btn-toggle
        :model-value="cut.axis"
        dense
        no-caps
        unelevated
        toggle-color="primary"
        :options="[
          { label: t('venues.surfaces.alongWidth'), value: 'x' },
          { label: t('venues.surfaces.alongDepth'), value: 'y' },
        ]"
        data-testid="section-axis"
        @update:model-value="onAxis"
      />
      <div class="col text-caption text-grey-6">
        {{ t('venues.surfaces.cutAt', { axis: cut.axis === 'x' ? 'y' : 'x', m: (cut.pos / 100).toFixed(1) }) }}
      </div>
    </div>
    <q-slider
      :model-value="cut.pos"
      :min="0"
      :max="Math.max(1, Math.round(across))"
      :step="10"
      dense
      data-testid="section-pos"
      @update:model-value="(pos) => emit('update:cut', { axis: cut.axis, pos })"
    />
    <div
      ref="host"
      class="section-host"
      data-testid="section-canvas"
      :data-profiles="profiles.length"
    >
      <v-stage :config="{ width: hostWidth, height: hostHeight }">
        <v-layer>
          <!-- a line every metre of height, labelled on the left -->
          <template
            v-for="line in grid"
            :key="line.key"
          >
            <v-line :config="line.line" />
            <v-text :config="line.label" />
          </template>
          <!-- what is under a solid floor (the deck, a stair) is filled: nothing stands there -->
          <v-line
            v-for="p in profiles.filter((q) => q.fill)"
            :key="`fill-${p.key}`"
            :config="p.fill"
          />
          <v-line
            v-for="p in profiles"
            :key="p.key"
            :config="p.line"
            @click="emit('select', p.id)"
            @tap="emit('select', p.id)"
          />
          <v-text
            v-for="p in profiles.filter((q) => q.label)"
            :key="`label-${p.key}`"
            :config="p.label"
          />
          <!-- The edited surface's handles: an end tilts the surface along the cut (the other
               end stays), the middle moves it all up or down. Dragging is vertical only. -->
          <v-circle
            v-for="h in handles"
            :key="h.key"
            :config="h.config"
            @dragend="(e) => onHandleDrop(h, e)"
          />
        </v-layer>
      </v-stage>
    </div>
    <div class="text-caption text-grey-6 q-mt-xs">
      {{ t('venues.surfaces.sectionHint') }}
    </div>
  </div>
</template>

<script setup>
// The side-section view of the surfaces editor (#269): a cut through the venue, along its width
// (at a y) or its depth (at an x), with every roof and floor drawn as its profile (height against
// distance along the cut). The surface being edited gets handles; dragging one rewrites the
// surface's corner heights from a new plane (utils/surfaces.tiltAlongCut / raise), so the surface
// stays planar and its slope across the cut is kept. Same scale both ways, so pitches read true.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { raise, sectionProfile, tiltAlongCut } from '@/utils/surfaces';

const props = defineProps({
  // every surface (stored or derived, stairs included), venue cm
  surfaces: { type: Array, default: () => [] },
  // the venue's extent (cm): the cut runs across the whole of it
  width: { type: Number, default: 0 },
  depth: { type: Number, default: 0 },
  cut: { type: Object, required: true }, // { axis: 'x' | 'y', pos }
  selectedId: { type: String, default: null },
  readonly: { type: Boolean, default: false },
});
const emit = defineEmits(['update:cut', 'select', 'surface-change']);

const { t } = useI18n({ useScope: 'global' });
const $q = useQuasar();

const host = ref(null);
const hostWidth = ref(640);
const hostHeight = ref(260);
let observer = null;
onMounted(() => {
  const fit = () => {
    hostWidth.value = Math.max(260, host.value?.clientWidth || 640);
    hostHeight.value = Math.max(180, host.value?.clientHeight || 260);
  };
  fit();
  observer = new ResizeObserver(fit);
  observer.observe(host.value);
});
onBeforeUnmount(() => observer?.disconnect());

const MARGIN = { left: 34, right: 12, top: 14, bottom: 14 };
// the length of the cut and the extent across it
const along = computed(() => Math.max(1, props.cut.axis === 'x' ? props.width : props.depth));
const across = computed(() => Math.max(1, props.cut.axis === 'x' ? props.depth : props.width));
// a new axis starts its cut in the middle of *its* extent (across the new axis, not the old one)
function onAxis(axis) {
  emit('update:cut', { axis, pos: Math.round(Math.max(1, axis === 'x' ? props.depth : props.width) / 2) });
}
// the selected profile stands out on either theme (white vanished on the light background)
const SELECTED = $q.dark.isActive ? '#FFFFFF' : '#1B5E20';

const rawProfiles = computed(() =>
  props.surfaces.flatMap((s) =>
    sectionProfile(s, props.cut.axis, props.cut.pos).map((seg, i) => ({ s, seg, key: `${s.id}#${i}` })),
  ),
);
// room above the highest point (2 m when nothing has a height yet)
const top = computed(() =>
  Math.max(200, ...rawProfiles.value.flatMap(({ seg }) => [seg.z0, seg.z1])) * 1.1,
);
const scale = computed(() =>
  Math.max(
    0.01,
    Math.min(
      (hostWidth.value - MARGIN.left - MARGIN.right) / along.value,
      (hostHeight.value - MARGIN.top - MARGIN.bottom) / top.value,
    ),
  ),
);
const px = (d) => MARGIN.left + d * scale.value;
const py = (z) => hostHeight.value - MARGIN.bottom - z * scale.value;
const zOf = (y) => (hostHeight.value - MARGIN.bottom - y) / scale.value;

const grid = computed(() => {
  const out = [];
  const step = top.value > 2500 ? 500 : 100;
  for (let z = 0; z <= top.value; z += step) {
    out.push({
      key: `g${z}`,
      line: {
        points: [MARGIN.left, py(z), px(along.value), py(z)],
        stroke: z === 0 ? '#78909C' : 'rgba(128, 128, 128, 0.18)',
        strokeWidth: 1,
        listening: false,
      },
      label: { x: 2, y: py(z) - 6, text: `${z / 100} m`, fontSize: 10, fill: '#90A4AE', listening: false },
    });
  }
  return out;
});

function colourOf(s) {
  if (s.kind === 'roof') return '#FFA726';
  if (s.solid_below) return '#90A4AE';
  return s.id === 'ground' ? '#78909C' : '#42A5F5';
}
const profiles = computed(() =>
  rawProfiles.value.map(({ s, seg, key }) => {
    const selected = s.id === props.selectedId;
    const pts = [px(seg.d0), py(seg.z0), px(seg.d1), py(seg.z1)];
    return {
      key,
      id: s.id,
      line: {
        points: pts,
        stroke: selected ? SELECTED : colourOf(s),
        strokeWidth: selected ? 4 : 2.5,
        dash: s.kind === 'roof' && !selected ? [10, 5] : undefined,
        hitStrokeWidth: 16,
      },
      fill: s.solid_below
        ? {
            points: [...pts, px(seg.d1), py(0), px(seg.d0), py(0)],
            closed: true,
            fill: $q.dark.isActive ? 'rgba(144, 164, 174, 0.25)' : 'rgba(96, 125, 139, 0.2)',
            listening: false,
          }
        : null,
      label:
        seg.d1 - seg.d0 > along.value / 6
          ? {
              x: px(seg.d0) + 4,
              y: py(Math.max(seg.z0, seg.z1)) - 14,
              text: s.name || s.id,
              fontSize: 10,
              fill: colourOf(s),
              listening: false,
            }
          : null,
    };
  }),
);

const edited = computed(
  () => props.surfaces.find((s) => s.id === props.selectedId && !s.derived) || null,
);
const handles = computed(() => {
  if (props.readonly || !edited.value) return [];
  return sectionProfile(edited.value, props.cut.axis, props.cut.pos).flatMap((seg, i) => {
    const handle = (role, d, z, fill) => ({
      key: `${role}${i}`,
      role,
      seg,
      d,
      z,
      config: {
        x: px(d),
        y: py(z),
        radius: role === 'mid' ? 8 : 9,
        fill,
        stroke: '#263238',
        strokeWidth: 2,
        draggable: true,
        // vertical only: the handle sets a height, the distance along the cut stays
        dragBoundFunc(pos) {
          return { x: px(d), y: pos.y };
        },
      },
    });
    return [
      handle('end0', seg.d0, seg.z0, '#4DD0E1'),
      handle('mid', (seg.d0 + seg.d1) / 2, (seg.z0 + seg.z1) / 2, '#FFEB3B'),
      handle('end1', seg.d1, seg.z1, '#4DD0E1'),
    ];
  });
});

function onHandleDrop(h, e) {
  const s = edited.value;
  if (!s) return;
  const z = Math.round(zOf(e.target.y()));
  // back to where the data says; the new heights move it (a drop that changes nothing must not
  // leave the handle hanging where it was let go)
  e.target.y(h.config.y);
  let heights;
  if (h.role === 'mid') heights = raise(s, z - h.z);
  else if (h.role === 'end0') heights = tiltAlongCut(s, props.cut.axis, props.cut.pos, h.seg.d1, h.seg.d0, z);
  else heights = tiltAlongCut(s, props.cut.axis, props.cut.pos, h.seg.d0, h.seg.d1, z);
  emit('surface-change', { ...s, heights_cm: heights });
}
</script>

<style scoped>
.section-host {
  width: 100%;
  height: clamp(200px, 32vh, 340px);
  overflow: hidden;
  border-radius: 4px;
  touch-action: none;
  border: 1px solid rgba(128, 128, 128, 0.35);
}
</style>
