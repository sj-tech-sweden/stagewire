<template>
  <!-- Aim a camera or projector from the 3D view (#269 phase 4): the same placement the plan's
       inspector edits (yaw, pitch, roll, elevation), plus the lens: a camera's focal length, a
       projector's zoom and lens shift. Dragging a slider previews live in the scene ('preview');
       letting go saves ('commit'), which goes through the graph store like any edit, so it is
       realtime for co-editors. -->
  <div
    class="q-pa-sm"
    data-testid="aim-panel"
    :data-kind="view.kind"
  >
    <div class="row items-center no-wrap q-mb-xs">
      <q-btn
        flat
        dense
        round
        icon="arrow_back"
        :aria-label="t('optics.aim.back')"
        data-testid="aim-back"
        @click="emit('close')"
      />
      <div class="text-subtitle2 ellipsis q-ml-xs">
        {{ view.infoOnly ? view.name : t('optics.aim.title', { name: view.name }) }}
      </div>
    </div>
    <!-- a fixture's patch: what to look for on the desk -->
    <div
      v-if="view.kind === 'fixture'"
      class="q-mb-sm"
      data-testid="aim-fixture-info"
    >
      <div
        v-if="view.type"
        class="text-caption text-grey-6"
      >
        {{ view.type }}
      </div>
      <div
        v-if="view.patch"
        class="text-body2"
        data-testid="aim-fixture-patch"
      >
        {{ t(view.patch.last ? 'aimAt.patchRange' : 'aimAt.patch', view.patch) }}
      </div>
      <div
        v-if="view.infoOnly"
        class="text-caption text-grey-6"
      >
        {{ t('aimAt.lightToAim') }}
      </div>
    </div>
    <!-- A fixture: tap where it should point. A fixed one is turned there (saved like the
         sliders), a moving head gets the pan and tilt to set on the desk (and, in a look, points
         there in this view). -->
    <template v-if="view.kind === 'fixture' && !view.infoOnly">
      <q-btn
        :color="picking ? 'amber-8' : 'primary'"
        :outline="!picking"
        dense
        no-caps
        icon="ads_click"
        class="full-width q-mb-xs"
        :label="t(picking ? 'aimAt.picking' : 'aimAt.pick')"
        :disable="!view.moving && readonly"
        :data-view-ok="view.moving ? '' : undefined"
        data-testid="aim-pick"
        @click="emit('pick')"
      />
      <div
        v-if="headAim"
        class="text-caption q-mb-sm"
        data-testid="aim-head-result"
        :data-pan="headAim.pan.toFixed(1)"
        :data-tilt="headAim.tilt.toFixed(1)"
      >
        <div :class="headAim.reachable ? 'text-amber-7' : 'text-negative'">
          {{ t('aimAt.head', { pan: headAim.pan.toFixed(1), tilt: headAim.tilt.toFixed(1) }) }}
          <span v-if="!headAim.reachable"> · {{ t('aimAt.outOfRange') }}</span>
        </div>
        <div class="text-grey-6">
          {{ t('aimAt.dmx', {
            pan: headAim.panDmx.coarse, panFine: headAim.panDmx.fine,
            tilt: headAim.tiltDmx.coarse, tiltFine: headAim.tiltDmx.fine,
          }) }}
        </div>
      </div>
    </template>
    <div
      v-for="f in fields"
      :key="f.key"
      class="q-mb-sm"
    >
      <div class="row items-center no-wrap text-caption">
        <div class="col">
          {{ f.label }}
        </div>
        <NumberField
          :aria-label="f.label"
          :model-value="round(value(f))"
          borderless
          input-class="text-right"
          style="width: 72px"
          :suffix="f.unit"
          :readonly="readonly"
          :data-testid="`aim-${f.key}-input`"
          @update:model-value="(v) => commit(f, v)"
        />
      </div>
      <q-slider
        :model-value="value(f)"
        :min="f.min"
        :max="f.max"
        :step="f.step"
        :disable="readonly"
        :data-testid="`aim-${f.key}`"
        @update:model-value="(v) => preview(f, v)"
        @change="(v) => commit(f, v)"
      />
      <div
        v-if="f.hint"
        class="text-caption text-grey-6"
      >
        {{ f.hint }}
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';
import NumberField from '@/components/NumberField.vue';

const props = defineProps({
  // a cast view (Viewer3DDialog castView): id, kind, name, and the lens limits it was cast with
  view: { type: Object, required: true },
  // the plot element node, with any unsaved slider value already merged in
  device: { type: Object, required: true },
  readonly: { type: Boolean, default: false },
  // a fixture: waiting for the tap on where to aim it
  picking: { type: Boolean, default: false },
  // a moving head aimed at a point: { pan, tilt, reachable, panDmx, tiltDmx } (fixtureVisual aimHead)
  headAim: { type: Object, default: null },
});
const emit = defineEmits(['preview', 'commit', 'close', 'pick']);
const { t } = useI18n();

const num = (v) => (v == null || v === '' || Number.isNaN(Number(v)) ? null : Number(v));
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const round = (v) => (v == null ? '' : Math.round(v * 100) / 100);

// One slider each. `get` reads the current value (with a sensible start for an unset one) and
// `set` turns a value into the PATCH body: top-level placement columns, or element attributes.
const fields = computed(() => {
  // a fixture tapped while the rig is dark only shows its patch
  if (props.view.infoOnly) return [];
  const d = props.device;
  const attrs = d.attributes || {};
  const lens = props.view.lens || {};
  const list = [
    {
      key: 'yaw',
      label: t('optics.aim.yaw'),
      unit: '°',
      min: -180,
      max: 180,
      step: 1,
      // the plan stores 0..360; the slider centres "straight up the plan" at 0
      get: () => {
        const r = (num(d.canvas_rotation) ?? 0) % 360;
        return r > 180 ? r - 360 : r < -180 ? r + 360 : r;
      },
      set: (v) => ({ canvas_rotation: (v + 360) % 360 }),
    },
    {
      key: 'pitch',
      label: t('optics.aim.pitch'),
      unit: '°',
      min: -90,
      max: 90,
      step: 1,
      get: () => num(d.canvas_pitch) ?? 0,
      set: (v) => ({ canvas_pitch: v }),
    },
    {
      key: 'roll',
      label: t('optics.aim.roll'),
      unit: '°',
      min: -180,
      max: 180,
      step: 1,
      get: () => num(d.canvas_roll) ?? 0,
      set: (v) => ({ canvas_roll: v }),
    },
    {
      key: 'elevation',
      label: t('optics.aim.elevation'),
      unit: 'cm',
      min: 0,
      max: Math.max(1500, Math.ceil(((num(d.canvas_elevation_cm) ?? 0) + 100) / 100) * 100),
      step: 5,
      // unset = the type's default, which the 3D pose already worked out
      get: () => num(d.canvas_elevation_cm) ?? props.view.elevationCm ?? 0,
      set: (v) => ({ canvas_elevation_cm: v }),
    },
  ];
  if (props.view.kind === 'camera' && lens.focalMax > lens.focalMin) {
    list.push({
      key: 'focal',
      label: t('optics.aim.focal'),
      unit: 'mm',
      min: lens.focalMin,
      max: lens.focalMax,
      step: 0.1,
      get: () => clamp(num(attrs.focal_mm) ?? lens.focal ?? lens.focalMin, lens.focalMin, lens.focalMax),
      set: (v) => ({ attributes: { focal_mm: v } }),
    });
  }
  if (props.view.kind === 'projector') {
    if (lens.throwMax > lens.throwMin) {
      list.push({
        key: 'zoom',
        label: t('optics.aim.zoom'),
        unit: ':1',
        min: lens.throwMin,
        max: lens.throwMax,
        step: 0.01,
        get: () => clamp(num(attrs.throw_ratio) ?? lens.throwMin, lens.throwMin, lens.throwMax),
        set: (v) => ({ attributes: { throw_ratio: v } }),
      });
    }
    // A range of 0 means the lens has no shift; an unknown one allows ±100 % with a hint, so the
    // shift can be tried before the projector's spec is filled in.
    for (const [key, attr, max] of [
      ['shiftV', 'lens_shift_v_pct', lens.shiftVMax],
      ['shiftH', 'lens_shift_h_pct', lens.shiftHMax],
    ]) {
      if (max === 0) continue;
      const limit = max ?? 100;
      list.push({
        key,
        label: t(`optics.aim.${key}`),
        unit: '%',
        min: -limit,
        max: limit,
        step: 1,
        hint: max == null ? t('optics.aim.shiftUnknown') : '',
        get: () => clamp(num(attrs[attr]) ?? 0, -limit, limit),
        set: (v) => ({ attributes: { [attr]: v } }),
      });
    }
  }
  return list;
});

const value = (f) => f.get();
function preview(f, v) {
  if (!props.readonly) emit('preview', f.set(clamp(v, f.min, f.max)));
}
function commit(f, v) {
  if (props.readonly || Number.isNaN(v)) return;
  emit('commit', f.set(clamp(v, f.min, f.max)));
}
</script>
