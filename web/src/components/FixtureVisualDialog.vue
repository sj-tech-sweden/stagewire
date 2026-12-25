<template>
  <!-- The channel layout the 3D view draws one fixture mode from (live lighting): which channel is
       the dimmer, the colours, pan/tilt and zoom, plus the beam and travel in degrees. Filled from
       the GDTF on an MVR import, or here, from a preset or by hand. -->
  <AppDialog
    :model-value="modelValue"
    :title="t('fixtureVisual.title')"
    :subtitle="`${[typeName, mode?.name].filter(Boolean).join(' · ')} · ${t('fixtureVisual.channelsOf', { n: footprint })}`"
    size="lg"
    data-testid="fixture-visual-dialog"
    @update:model-value="(v) => emit('update:modelValue', v)"
    @show="reset"
  >
    <div class="q-gutter-sm">
      <div class="text-caption text-grey-6">
        {{ t('fixtureVisual.hint') }}
      </div>
      <div class="text-subtitle2">
        {{ t('fixtureVisual.presets') }}
      </div>
      <div class="row q-gutter-xs">
        <q-chip
          v-for="p in VISUAL_PRESETS"
          :key="p.id"
          clickable
          dense
          outline
          :disable="presetFootprint(p) > footprint"
          data-edit
          :data-testid="`fixture-visual-preset-${p.id}`"
          @click="usePreset(p)"
        >
          {{ t(`fixtureVisual.preset.${p.id}`) }}
          <q-tooltip>
            {{ p.channels.map((c) => `${c.offset}: ${t(`fixtureVisual.attr.${c.attribute}`)}`).join(', ') }}
          </q-tooltip>
        </q-chip>
      </div>

      <div class="text-subtitle2 q-pt-sm">
        {{ t('fixtureVisual.channels') }}
      </div>
      <div
        v-if="!draft.channels.length"
        class="text-caption text-grey-6"
      >
        {{ t('fixtureVisual.none') }}
      </div>
      <div
        v-for="(c, i) in draft.channels"
        :key="i"
        class="row q-col-gutter-xs items-center"
        data-testid="fixture-visual-row"
      >
        <NumberField
          v-model="c.offset"
          live
          nullable
          integer
          class="col-3"
          :min="1"
          :max="footprint"
          :label="t('fixtureVisual.offset')"
        />
        <q-select
          v-model="c.attribute"
          class="col"
          dense
          outlined
          emit-value
          map-options
          :options="attributeOptions"
          :label="t('fixtureVisual.attribute')"
          :error="duplicate(c)"
          hide-bottom-space
        />
        <q-btn
          flat
          dense
          round
          icon="close"
          data-edit
          :aria-label="t('workspace.remove')"
          @click="draft.channels.splice(i, 1)"
        />
      </div>
      <q-btn
        flat
        dense
        no-caps
        icon="add"
        color="primary"
        data-edit
        :disable="draft.channels.length >= 32"
        :label="t('fixtureVisual.addChannel')"
        data-testid="fixture-visual-add"
        @click="addChannel"
      />

      <div class="row q-col-gutter-sm q-pt-sm">
        <NumberField
          v-model="draft.beam_deg"
          live
          nullable
          class="col-6"
          :min="1"
          :max="180"
          :label="t(hasZoom ? 'fixtureVisual.beamAtZero' : 'fixtureVisual.beam')"
          :placeholder="String(DEFAULT_BEAM_DEG)"
        />
        <NumberField
          v-if="hasZoom"
          v-model="draft.beam_full_deg"
          live
          nullable
          class="col-6"
          :min="1"
          :max="180"
          :label="t('fixtureVisual.beamAtFull')"
        />
        <NumberField
          v-if="hasPan"
          v-model="draft.pan_deg"
          live
          nullable
          class="col-6"
          :min="1"
          :max="720"
          :label="t('fixtureVisual.pan')"
          :placeholder="String(DEFAULT_PAN_DEG)"
        />
        <NumberField
          v-if="hasTilt"
          v-model="draft.tilt_deg"
          live
          nullable
          class="col-6"
          :min="1"
          :max="720"
          :label="t('fixtureVisual.tilt')"
          :placeholder="String(DEFAULT_TILT_DEG)"
        />
      </div>

      <q-list
        bordered
        class="rounded-borders q-mt-sm"
      >
        <!-- how the real head turns, so the drawn one and the aim readout match it -->
        <q-expansion-item
          v-if="hasPan || hasTilt"
          dense
          :label="t('fixtureVisual.headTitle')"
          :caption="t('fixtureVisual.headHint')"
          data-testid="fixture-visual-head"
        >
          <div class="row q-col-gutter-sm q-pa-sm items-center">
            <template v-if="hasPan">
              <q-toggle
                v-model="draft.pan_invert"
                class="col-6"
                dense
                data-edit
                :label="t('fixtureVisual.panInvert')"
                data-testid="fixture-visual-pan-invert"
              />
              <NumberField
                v-model="draft.pan_offset_deg"
                live
                nullable
                class="col-6"
                :min="-360"
                :max="360"
                :label="t('fixtureVisual.panOffset')"
                placeholder="0"
                data-testid="fixture-visual-pan-offset"
              />
            </template>
            <template v-if="hasTilt">
              <q-toggle
                v-model="draft.tilt_invert"
                class="col-6"
                dense
                data-edit
                :label="t('fixtureVisual.tiltInvert')"
              />
              <NumberField
                v-model="draft.tilt_offset_deg"
                live
                nullable
                class="col-6"
                :min="-360"
                :max="360"
                :label="t('fixtureVisual.tiltOffset')"
                placeholder="0"
              />
            </template>
          </div>
        </q-expansion-item>

        <q-expansion-item
          dense
          :label="t('fixtureVisual.whiteTitle')"
          :caption="t('fixtureVisual.whiteHint')"
        >
          <div class="row q-col-gutter-sm q-pa-sm">
            <NumberField
              v-model="draft.white_k"
              live
              nullable
              integer
              class="col-4"
              :min="1000"
              :max="20000"
              :label="t('fixtureVisual.whiteK')"
            />
            <template v-if="used('color_temp')">
              <NumberField
                v-model="draft.ctc_from_k"
                live
                nullable
                integer
                class="col-4"
                :min="1000"
                :max="20000"
                :label="t('fixtureVisual.ctcFrom')"
                :placeholder="String(DEFAULT_CTC_FROM_K)"
              />
              <NumberField
                v-model="draft.ctc_to_k"
                live
                nullable
                integer
                class="col-4"
                :min="1000"
                :max="20000"
                :label="t('fixtureVisual.ctcTo')"
                :placeholder="String(DEFAULT_CTC_TO_K)"
              />
            </template>
          </div>
        </q-expansion-item>

        <!-- the DMX ranges of the shutter and the wheels: what each value means -->
        <q-expansion-item
          v-for="kind in rangeKinds"
          :key="kind"
          dense
          :label="t(`fixtureVisual.rangeTitle.${kind}`)"
          :caption="t('fixtureVisual.rangeCount', { n: draft.ranges[kind].length })"
          :data-testid="`fixture-visual-ranges-${kind}`"
        >
          <div class="q-pa-sm q-gutter-y-xs">
            <div
              v-for="(r, i) in draft.ranges[kind]"
              :key="i"
              class="row q-col-gutter-xs items-center no-wrap"
              data-testid="fixture-visual-range"
            >
              <NumberField
                v-model="r.from"
                live
                nullable
                integer
                class="col-2"
                :min="0"
                :max="255"
                :label="t('fixtureVisual.from')"
              />
              <NumberField
                v-model="r.to"
                live
                nullable
                integer
                class="col-2"
                :min="0"
                :max="255"
                :label="t('fixtureVisual.to')"
              />
              <template v-if="kind === 'shutter'">
                <q-select
                  v-model="r.kind"
                  class="col"
                  dense
                  outlined
                  emit-value
                  map-options
                  :options="['open', 'closed', 'strobe'].map((k) => ({ value: k, label: t(`fixtureVisual.shutterKind.${k}`) }))"
                  :label="t('fixtureVisual.shutterIs')"
                />
                <template v-if="r.kind === 'strobe'">
                  <NumberField
                    v-model="r.hz_from"
                    live
                    nullable
                    class="col-2"
                    :min="0"
                    :max="60"
                    :label="t('fixtureVisual.hzFrom')"
                  />
                  <NumberField
                    v-model="r.hz_to"
                    live
                    nullable
                    class="col-2"
                    :min="0"
                    :max="60"
                    :label="t('fixtureVisual.hzTo')"
                  />
                </template>
              </template>
              <template v-else-if="kind === 'color_wheel'">
                <input
                  v-model="r.colour"
                  type="color"
                  class="colour-swatch"
                  data-edit
                  :aria-label="t('fixtureVisual.slotColour')"
                >
                <q-toggle
                  :model-value="!!r.colour2"
                  dense
                  data-edit
                  :label="t('fixtureVisual.split')"
                  @update:model-value="(v) => (r.colour2 = v ? r.colour : null)"
                />
                <input
                  v-if="r.colour2"
                  v-model="r.colour2"
                  type="color"
                  class="colour-swatch"
                  data-edit
                  :aria-label="t('fixtureVisual.slotColour2')"
                >
                <q-space />
              </template>
              <template v-else>
                <NumberField
                  v-model="r.gobo"
                  live
                  nullable
                  integer
                  class="col-2"
                  :min="0"
                  :max="64"
                  :label="t('fixtureVisual.goboNo')"
                />
                <q-input
                  v-model="r.name"
                  class="col"
                  dense
                  outlined
                  maxlength="60"
                  :label="t('fixtureVisual.goboName')"
                />
              </template>
              <q-btn
                flat
                dense
                round
                icon="close"
                data-edit
                :aria-label="t('workspace.remove')"
                @click="draft.ranges[kind].splice(i, 1)"
              />
            </div>
            <div
              v-if="rangeTrouble(kind)"
              class="text-caption text-warning"
            >
              {{ rangeTrouble(kind) }}
            </div>
            <q-btn
              flat
              dense
              no-caps
              icon="add"
              color="primary"
              data-edit
              :disable="draft.ranges[kind].length >= 128"
              :label="t('fixtureVisual.addRange')"
              :data-testid="`fixture-visual-add-range-${kind}`"
              @click="addRange(kind)"
            />
          </div>
        </q-expansion-item>

        <!-- a pixel fixture: each cell's own colour channels, left to right -->
        <q-expansion-item
          dense
          :label="t('fixtureVisual.cellsTitle')"
          :caption="draft.cells.length ? t('fixtureVisual.cellsCount', { n: draft.cells.length }) : t('fixtureVisual.cellsNone')"
          data-testid="fixture-visual-cells"
        >
          <div class="q-pa-sm q-gutter-y-sm">
            <div class="text-caption text-grey-6">
              {{ t('fixtureVisual.cellsHint') }}
            </div>
            <div class="row q-col-gutter-xs items-center">
              <NumberField
                v-model="cellFill.count"
                live
                nullable
                integer
                class="col-3"
                :min="2"
                :max="128"
                :label="t('fixtureVisual.cellCount')"
                data-testid="fixture-visual-cell-count"
              />
              <q-select
                v-model="cellFill.pattern"
                class="col"
                dense
                outlined
                emit-value
                map-options
                :options="CELL_PATTERNS.map((p) => ({ value: p.id, label: t(`fixtureVisual.preset.${p.id}`) }))"
                :label="t('fixtureVisual.cellPattern')"
              />
              <NumberField
                v-model="cellFill.start"
                live
                nullable
                integer
                class="col-3"
                :min="1"
                :max="footprint"
                :label="t('fixtureVisual.cellStart')"
              />
              <q-btn
                flat
                dense
                no-caps
                color="primary"
                data-edit
                :disable="!cellFillOk"
                :label="t('fixtureVisual.cellFill')"
                data-testid="fixture-visual-cell-fill"
                @click="fillCells"
              />
            </div>
            <div
              v-for="(cell, ci) in draft.cells"
              :key="ci"
              class="row items-center q-gutter-xs"
              data-testid="fixture-visual-cell"
            >
              <span class="text-caption text-grey-6 cell-no">{{ ci + 1 }}</span>
              <span
                v-for="(c, i) in cell"
                :key="i"
                class="row items-center no-wrap"
              >
                <NumberField
                  v-model="c.offset"
                  live
                  nullable
                  integer
                  dense
                  style="width: 64px"
                  :min="1"
                  :max="footprint"
                  :label="t('fixtureVisual.offset')"
                />
                <q-select
                  v-model="c.attribute"
                  dense
                  outlined
                  emit-value
                  map-options
                  style="width: 104px"
                  :options="cellAttributeOptions"
                  :label="t('fixtureVisual.attribute')"
                />
                <q-btn
                  flat
                  dense
                  round
                  size="sm"
                  icon="close"
                  data-edit
                  :aria-label="t('workspace.remove')"
                  @click="cell.splice(i, 1)"
                />
              </span>
              <q-btn
                flat
                dense
                round
                size="sm"
                icon="add"
                data-edit
                :disable="cell.length >= 12"
                :aria-label="t('fixtureVisual.addChannel')"
                @click="cell.push({ offset: Math.min(footprint, lastOffset() + 1), attribute: 'dimmer' })"
              />
              <q-btn
                flat
                dense
                round
                size="sm"
                icon="delete"
                color="negative"
                data-edit
                :aria-label="t('workspace.remove')"
                @click="draft.cells.splice(ci, 1)"
              />
            </div>
            <div class="row q-gutter-sm">
              <q-btn
                flat
                dense
                no-caps
                icon="add"
                color="primary"
                data-edit
                :disable="draft.cells.length >= 128"
                :label="t('fixtureVisual.addCell')"
                @click="draft.cells.push([{ offset: Math.min(footprint, lastOffset() + 1), attribute: 'dimmer' }])"
              />
              <q-btn
                v-if="draft.cells.length"
                flat
                dense
                no-caps
                color="negative"
                data-edit
                :label="t('fixtureVisual.clearCells')"
                @click="draft.cells = []"
              />
            </div>
          </div>
        </q-expansion-item>

        <q-expansion-item
          dense
          :label="t('fixtureVisual.shapeTitle')"
          :caption="t(`fixtureVisual.shape.${draft.shape || 'auto'}`)"
        >
          <div class="q-pa-sm">
            <q-btn-toggle
              v-model="draft.shape"
              no-caps
              dense
              unelevated
              toggle-color="primary"
              data-edit
              :options="SHAPES.map((s) => ({ value: s, label: t(`fixtureVisual.shape.${s || 'auto'}`) }))"
            />
          </div>
        </q-expansion-item>
      </q-list>
    </div>
    <template #actions>
      <q-btn
        flat
        no-caps
        color="negative"
        data-edit
        :disable="!draft.channels.length && !draft.cells.length"
        :label="t('fixtureVisual.clear')"
        @click="clearAll"
      />
      <q-space />
      <q-btn
        v-close-popup
        flat
        no-caps
        :label="t('common.cancel')"
      />
      <q-btn
        color="primary"
        no-caps
        data-edit
        :disable="!valid"
        :label="t('common.save')"
        data-testid="fixture-visual-save"
        @click="save"
      />
    </template>
  </AppDialog>
</template>

<script setup>
import { computed, reactive } from 'vue';
import AppDialog from '@/components/AppDialog.vue';
import NumberField from '@/components/NumberField.vue';
import { useI18n } from 'vue-i18n';
import {
  CELL_ATTRIBUTES,
  DEFAULT_BEAM_DEG,
  DEFAULT_CTC_FROM_K,
  DEFAULT_CTC_TO_K,
  DEFAULT_PAN_DEG,
  DEFAULT_TILT_DEG,
  VISUAL_ATTRIBUTES,
  VISUAL_PRESETS,
  applyPreset,
  presetFootprint,
} from '@/utils/fixtureVisual';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  // a library mode: { id, name, footprint, visual }
  mode: { type: Object, default: null },
  typeName: { type: String, default: '' },
});
const emit = defineEmits(['update:modelValue', 'save']);
const { t } = useI18n();

const RANGE_KINDS = ['shutter', 'color_wheel', 'gobo_wheel'];
const SHAPES = [null, 'par', 'moving_head', 'bar', 'strobe'];
// quick fill for pixel cells: the same channels per cell, one cell after the other
const CELL_PATTERNS = ['dimmer', 'rgb', 'rgbw', 'rgba', 'drgb', 'rgbwauv'].map((id) => VISUAL_PRESETS.find((p) => p.id === id));

const empty = () => ({
  channels: [],
  beam_deg: null,
  beam_full_deg: null,
  pan_deg: null,
  tilt_deg: null,
  pan_invert: false,
  tilt_invert: false,
  pan_offset_deg: null,
  tilt_offset_deg: null,
  white_k: null,
  ctc_from_k: null,
  ctc_to_k: null,
  shape: null,
  ranges: { shutter: [], color_wheel: [], gobo_wheel: [] },
  cells: [],
});
const draft = reactive(empty());
const cellFill = reactive({ count: 8, pattern: 'rgb', start: 1 });
const footprint = computed(() => Number(props.mode?.footprint) || 1);
const attributeOptions = VISUAL_ATTRIBUTES.map((a) => ({ value: a, label: t(`fixtureVisual.attr.${a}`) }));
const cellAttributeOptions = CELL_ATTRIBUTES.map((a) => ({ value: a, label: t(`fixtureVisual.attr.${a}`) }));
const used = (a) => draft.channels.some((c) => c.attribute === a);
const hasZoom = computed(() => used('zoom'));
const hasPan = computed(() => used('pan'));
const hasTilt = computed(() => used('tilt'));
// a range list shows for a channel the layout has (a shutter's ranges mean nothing without one)
const rangeKinds = computed(() => RANGE_KINDS.filter(used));

function reset() {
  const v = JSON.parse(JSON.stringify(props.mode?.visual || {}));
  const base = empty();
  Object.assign(draft, base, {
    ...Object.fromEntries(Object.keys(base).map((k) => [k, v[k] ?? base[k]])),
    ranges: { ...base.ranges, ...(v.ranges || {}) },
    cells: v.cells || [],
  });
  cellFill.start = lastOffset() + 1 > footprint.value ? 1 : lastOffset() + 1;
}

function clearAll() {
  Object.assign(draft, { channels: [], cells: [], ranges: empty().ranges });
}

function usePreset(preset) {
  Object.assign(draft, applyPreset(preset, { ...draft }));
}

function lastOffset() {
  return Math.max(0, ...draft.channels.map((c) => Number(c.offset) || 0), ...draft.cells.flat().map((c) => Number(c.offset) || 0));
}

function addChannel() {
  const free = VISUAL_ATTRIBUTES.find((a) => !used(a)) || 'dimmer';
  const next = Math.min(footprint.value, Math.max(0, ...draft.channels.map((c) => Number(c.offset) || 0)) + 1);
  draft.channels.push({ offset: next, attribute: free });
}

function addRange(kind) {
  const list = draft.ranges[kind];
  const from = Math.min(255, list.length ? (Number(list[list.length - 1].to) || 0) + 1 : 0);
  const row = { from, to: Math.min(255, from + 9) };
  if (kind === 'shutter') Object.assign(row, { kind: 'strobe', hz_from: 1, hz_to: 20 });
  if (kind === 'color_wheel') Object.assign(row, { colour: '#ffffff', colour2: null });
  if (kind === 'gobo_wheel') Object.assign(row, { gobo: list.length, name: '' });
  list.push(row);
}

const byteOk = (v) => Number.isInteger(v) && v >= 0 && v <= 255;
const HEX = /^#[0-9a-fA-F]{6}$/;
function rangeOk(kind, r) {
  if (!byteOk(r.from) || !byteOk(r.to) || r.from > r.to) return false;
  if (kind === 'color_wheel') return HEX.test(r.colour || '') && (!r.colour2 || HEX.test(r.colour2));
  if (kind === 'gobo_wheel') return Number.isInteger(r.gobo) && r.gobo >= 0 && r.gobo <= 64;
  return ['open', 'closed', 'strobe'].includes(r.kind);
}
function rangeTrouble(kind) {
  return draft.ranges[kind].some((r) => !rangeOk(kind, r)) ? t('fixtureVisual.rangeBad') : '';
}

const cellFillOk = computed(() => {
  const pattern = CELL_PATTERNS.find((p) => p.id === cellFill.pattern);
  const n = Number(cellFill.count);
  const start = Number(cellFill.start);
  return !!pattern && n >= 2 && n <= 128 && start >= 1 && start - 1 + n * pattern.channels.length <= footprint.value;
});
function fillCells() {
  if (!cellFillOk.value) return;
  const pattern = CELL_PATTERNS.find((p) => p.id === cellFill.pattern).channels;
  draft.cells = Array.from({ length: cellFill.count }, (_, i) =>
    pattern.map((c) => ({ offset: cellFill.start + i * pattern.length + c.offset - 1, attribute: c.attribute })),
  );
}

const offsetOk = (c) => Number.isInteger(c.offset) && c.offset >= 1 && c.offset <= footprint.value;
const duplicate = (c) => draft.channels.filter((x) => x.attribute === c.attribute).length > 1;
const inRange = (v, lo, hi) => v == null || v === '' || (Number(v) >= lo && Number(v) <= hi);
const angleOk = (v, max) => v == null || v === '' || (Number(v) > 0 && Number(v) <= max);
const valid = computed(
  () =>
    draft.channels.every((c) => offsetOk(c) && !duplicate(c)) &&
    draft.cells.every((cell) => cell.length && cell.every(offsetOk)) &&
    rangeKinds.value.every((k) => draft.ranges[k].every((r) => rangeOk(k, r))) &&
    angleOk(draft.beam_deg, 180) &&
    angleOk(draft.beam_full_deg, 180) &&
    angleOk(draft.pan_deg, 720) &&
    angleOk(draft.tilt_deg, 720) &&
    inRange(draft.pan_offset_deg, -360, 360) &&
    inRange(draft.tilt_offset_deg, -360, 360) &&
    ['white_k', 'ctc_from_k', 'ctc_to_k'].every((k) => inRange(draft[k], 1000, 20000)),
);

const orNull = (v) => (v == null || v === '' ? null : Number(v));
function save() {
  if (!valid.value) return;
  const channels = [...draft.channels].sort((a, b) => a.offset - b.offset).map((c) => ({ offset: c.offset, attribute: c.attribute }));
  const has = (a) => channels.some((c) => c.attribute === a);
  // a range list goes with its channel; ranges kept in DMX order
  const ranges = Object.fromEntries(
    RANGE_KINDS.filter((k) => has(k) && draft.ranges[k].length).map((k) => [
      k,
      [...draft.ranges[k]]
        .sort((a, b) => a.from - b.from)
        .map((r) => {
          const row = { ...r };
          if (k === 'color_wheel' && !row.colour2) delete row.colour2;
          if (k === 'shutter' && row.kind !== 'strobe') {
            delete row.hz_from;
            delete row.hz_to;
          }
          return row;
        }),
    ]),
  );
  const cells = draft.cells.map((cell) => cell.map((c) => ({ offset: c.offset, attribute: c.attribute })));
  const kept = props.mode?.visual || {};
  if (!channels.length && cells.length < 2) {
    emit('save', null);
    emit('update:modelValue', false);
    return;
  }
  emit('save', {
    ...(kept.size_mm ? { size_mm: kept.size_mm } : {}),
    ...(Object.keys(ranges).length ? { ranges } : {}),
    ...(cells.length ? { cells } : {}),
    ...(draft.shape ? { shape: draft.shape } : {}),
    channels,
    beam_deg: orNull(draft.beam_deg),
    beam_full_deg: hasZoom.value ? orNull(draft.beam_full_deg) : null,
    pan_deg: hasPan.value ? orNull(draft.pan_deg) : null,
    tilt_deg: hasTilt.value ? orNull(draft.tilt_deg) : null,
    pan_invert: hasPan.value && !!draft.pan_invert,
    tilt_invert: hasTilt.value && !!draft.tilt_invert,
    pan_offset_deg: hasPan.value ? orNull(draft.pan_offset_deg) : null,
    tilt_offset_deg: hasTilt.value ? orNull(draft.tilt_offset_deg) : null,
    white_k: orNull(draft.white_k),
    ctc_from_k: has('color_temp') ? orNull(draft.ctc_from_k) : null,
    ctc_to_k: has('color_temp') ? orNull(draft.ctc_to_k) : null,
  });
  emit('update:modelValue', false);
}
</script>

<style scoped>
.colour-swatch {
  width: 36px;
  height: 30px;
  border: none;
  background: none;
  padding: 0;
  cursor: pointer;
}
.cell-no {
  width: 22px;
  text-align: right;
}
</style>
