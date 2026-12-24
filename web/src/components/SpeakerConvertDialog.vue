<template>
  <q-dialog
    :model-value="modelValue"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card
      style="width: 560px; max-width: 100vw"
      data-testid="speaker-convert-dialog"
    >
      <q-card-section class="row items-center">
        <div class="text-h6 col">
          {{ t('acoustics.convert.title') }}
        </div>
        <q-btn
          v-close-popup
          flat
          round
          dense
          icon="close"
          :aria-label="t('app.actions.close')"
        />
      </q-card-section>

      <q-card-section class="q-pt-none">
        <div class="text-caption text-grey-5 q-mb-md">
          {{ t('acoustics.convert.hint') }}
        </div>

        <!-- The guess is only a starting point: the user sets the type the device becomes. -->
        <q-select
          v-model="targetType"
          dense
          outlined
          emit-value
          map-options
          :options="typeOptions"
          :label="t('acoustics.convert.target')"
          data-testid="convert-target"
        />

        <div class="text-subtitle2 q-mt-md">
          {{ t('acoustics.convert.specs') }}
        </div>
        <div class="row q-col-gutter-sm q-mt-xs">
          <NumberField
            v-for="field in specFields"
            :key="field.key"
            v-model="values[field.key]"
            live
            nullable
            class="col-6"
            :min="field.min"
            :max="field.max"
            :label="t(field.label)"
            :data-testid="`convert-${field.key}`"
          />
        </div>
        <div class="text-caption text-grey-6 q-mt-sm">
          {{ t('acoustics.convert.missing') }}
        </div>
      </q-card-section>

      <q-card-actions align="right">
        <q-btn
          v-close-popup
          flat
          no-caps
          :label="t('app.actions.cancel')"
        />
        <AsyncBtn
          color="primary"
          no-caps
          :label="t('acoustics.convert.action')"
          data-testid="convert-confirm"
          :action="confirm"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import AsyncBtn from '@/components/AsyncBtn.vue';
import NumberField from '@/components/NumberField.vue';
import { computed, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { SPEAKER_TARGET_TYPES, suggestSpeakerType } from '@/utils/speakerClassify';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  device: { type: Object, default: null },
});
const emit = defineEmits(['update:modelValue', 'convert']);
const { t } = useI18n();

// The same acoustic inputs the element inspector writes (see DeviceInspector.vue). 0 means
// "not filled in": the server then uses the linked Stockwire product's values, else a documented
// default, so a conversion is useful even when the catalog has no specs.
const specFields = [
  { key: 'coverage_angle_h', label: 'stagePlot.coverageAngle', min: 0, max: 360 },
  { key: 'coverage_angle_v', label: 'stagePlot.coverageAngleV', min: 0, max: 360 },
  { key: 'coverage_distance_m', label: 'stagePlot.coverageDistance', min: 0, max: 1000 },
  { key: 'mount_height_cm', label: 'stagePlot.mountHeight', min: 0, max: 100000 },
  { key: 'tilt_deg', label: 'stagePlot.tilt', min: -90, max: 90 },
  { key: 'sensitivity_db', label: 'stagePlot.sensitivity', min: 0, max: 140 },
  { key: 'rated_power_w', label: 'stagePlot.ratedPower', min: 0, max: 1000000 },
];
const emptyValues = () => Object.fromEntries(specFields.map((f) => [f.key, 0]));

const targetType = ref('speaker_main');
const values = reactive(emptyValues());
// The plot's translation keys predate the element types and use camelCase names.
const TYPE_LABELS = {
  speaker_main: 'stagePlot.types.speakerMain',
  speaker_sub: 'stagePlot.types.speakerSub',
  speaker_delay: 'stagePlot.types.speakerDelay',
  speaker_side: 'stagePlot.types.speakerSide',
  speaker_column: 'stagePlot.types.speakerColumn',
};
// computed, so switching the UI language while the dialog is open relabels the options
const typeOptions = computed(() =>
  SPEAKER_TARGET_TYPES.map((type) => ({ value: type, label: t(TYPE_LABELS[type]) })),
);

// Re-seed the guess every time the dialog opens; a later device must not inherit the previous one.
watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    targetType.value = suggestSpeakerType(props.device);
    Object.assign(values, emptyValues());
    // a device that already carries acoustic values keeps them when it is converted
    for (const field of specFields) {
      const value = Number(props.device?.attributes?.[field.key]);
      if (Number.isFinite(value) && value !== 0) values[field.key] = value;
    }
  },
);

function confirm() {
  // Quasar does not apply Vue's `number` modifier, so the inputs hold strings: coerce here. The
  // parent closes the dialog only when the save succeeded, so a failed save keeps the entered
  // values on screen instead of silently losing them.
  emit('convert', {
    element_type: targetType.value,
    ...Object.fromEntries(specFields.map((f) => [f.key, Number(values[f.key]) || 0])),
  });
}
</script>
