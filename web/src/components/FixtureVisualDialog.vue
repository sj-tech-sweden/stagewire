<template>
  <!-- The channel layout the 3D view draws one fixture mode from (live lighting): which channel is
       the dimmer, the colours, pan/tilt and zoom, plus the beam and travel in degrees. Filled from
       the GDTF on an MVR import, or here, from a preset or by hand. -->
  <q-dialog
    :model-value="modelValue"
    @update:model-value="(v) => emit('update:modelValue', v)"
    @show="reset"
  >
    <q-card
      class="visual-card"
      data-testid="fixture-visual-dialog"
    >
      <q-card-section class="q-pb-none">
        <div class="text-h6">
          {{ t('fixtureVisual.title') }}
        </div>
        <div class="text-caption text-grey-6">
          {{ [typeName, mode?.name].filter(Boolean).join(' · ') }} ·
          {{ t('fixtureVisual.channelsOf', { n: footprint }) }}
        </div>
      </q-card-section>

      <q-card-section class="q-gutter-sm">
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
          <q-input
            v-model.number="c.offset"
            class="col-3"
            dense
            outlined
            type="number"
            min="1"
            :max="footprint"
            :label="t('fixtureVisual.offset')"
            :error="!offsetOk(c)"
            hide-bottom-space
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
          <q-input
            v-model.number="draft.beam_deg"
            class="col-6"
            dense
            outlined
            type="number"
            min="1"
            max="180"
            :label="t(hasZoom ? 'fixtureVisual.beamAtZero' : 'fixtureVisual.beam')"
            :placeholder="String(DEFAULT_BEAM_DEG)"
          />
          <q-input
            v-if="hasZoom"
            v-model.number="draft.beam_full_deg"
            class="col-6"
            dense
            outlined
            type="number"
            min="1"
            max="180"
            :label="t('fixtureVisual.beamAtFull')"
          />
          <q-input
            v-if="hasPan"
            v-model.number="draft.pan_deg"
            class="col-6"
            dense
            outlined
            type="number"
            min="1"
            max="720"
            :label="t('fixtureVisual.pan')"
            :placeholder="String(DEFAULT_PAN_DEG)"
          />
          <q-input
            v-if="hasTilt"
            v-model.number="draft.tilt_deg"
            class="col-6"
            dense
            outlined
            type="number"
            min="1"
            max="720"
            :label="t('fixtureVisual.tilt')"
            :placeholder="String(DEFAULT_TILT_DEG)"
          />
        </div>
      </q-card-section>

      <q-card-actions align="right">
        <q-btn
          flat
          no-caps
          color="negative"
          data-edit
          :disable="!draft.channels.length"
          :label="t('fixtureVisual.clear')"
          @click="draft.channels = []"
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
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, reactive } from 'vue';
import { useI18n } from 'vue-i18n';
import {
  DEFAULT_BEAM_DEG,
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

const draft = reactive({ channels: [], beam_deg: null, beam_full_deg: null, pan_deg: null, tilt_deg: null });
const footprint = computed(() => Number(props.mode?.footprint) || 1);
const attributeOptions = VISUAL_ATTRIBUTES.map((a) => ({ value: a, label: t(`fixtureVisual.attr.${a}`) }));
const used = (a) => draft.channels.some((c) => c.attribute === a);
const hasZoom = computed(() => used('zoom'));
const hasPan = computed(() => used('pan'));
const hasTilt = computed(() => used('tilt'));

function reset() {
  const v = props.mode?.visual || {};
  draft.channels = (v.channels || []).map((c) => ({ ...c }));
  draft.beam_deg = v.beam_deg ?? null;
  draft.beam_full_deg = v.beam_full_deg ?? null;
  draft.pan_deg = v.pan_deg ?? null;
  draft.tilt_deg = v.tilt_deg ?? null;
}

function usePreset(preset) {
  Object.assign(draft, applyPreset(preset, { ...draft }));
}

function addChannel() {
  const free = VISUAL_ATTRIBUTES.find((a) => !used(a)) || 'dimmer';
  const next = Math.min(footprint.value, Math.max(0, ...draft.channels.map((c) => Number(c.offset) || 0)) + 1);
  draft.channels.push({ offset: next, attribute: free });
}

const offsetOk = (c) => Number.isInteger(c.offset) && c.offset >= 1 && c.offset <= footprint.value;
const duplicate = (c) => draft.channels.filter((x) => x.attribute === c.attribute).length > 1;
const angleOk = (v, max) => v == null || v === '' || (Number(v) > 0 && Number(v) <= max);
const valid = computed(
  () =>
    draft.channels.every((c) => offsetOk(c) && !duplicate(c)) &&
    angleOk(draft.beam_deg, 180) &&
    angleOk(draft.beam_full_deg, 180) &&
    angleOk(draft.pan_deg, 720) &&
    angleOk(draft.tilt_deg, 720),
);

const orNull = (v) => (v == null || v === '' ? null : Number(v));
function save() {
  if (!valid.value) return;
  const channels = [...draft.channels].sort((a, b) => a.offset - b.offset).map((c) => ({ offset: c.offset, attribute: c.attribute }));
  emit(
    'save',
    channels.length
      ? {
          channels,
          beam_deg: orNull(draft.beam_deg),
          beam_full_deg: hasZoom.value ? orNull(draft.beam_full_deg) : null,
          pan_deg: hasPan.value ? orNull(draft.pan_deg) : null,
          tilt_deg: hasTilt.value ? orNull(draft.tilt_deg) : null,
        }
      : null,
  );
  emit('update:modelValue', false);
}
</script>

<style scoped>
.visual-card {
  width: 520px;
  max-width: 100vw;
}
</style>
