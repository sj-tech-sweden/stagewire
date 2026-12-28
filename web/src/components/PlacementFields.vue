<template>
  <!-- The rest of an object's place in 3D (#269, phase 4e; utils/placement.js). The yaw is the
       rotation control above and the floor the level picker; these add how high its bottom is,
       how tall it is, and pitch / roll (a speaker tilted down, or laid on its side as a monitor).
       An empty elevation or height means the type's default, shown as the placeholder. -->
  <div
    class="q-mb-sm"
    data-testid="placement-fields"
  >
    <div class="row q-col-gutter-sm">
      <NumberField
        :key="`elevation-${nonce}`"
        :model-value="device.canvas_elevation_cm ?? ''"
        nullable
        cm
        class="col-6"
        :placeholder="String(Math.round(defaultElevation(device)))"
        :label="t('placement.elevation')"
        :disable="readonly"
        data-testid="place-elevation"
        @update:model-value="(v) => emit('save', { canvas_elevation_cm: blankOr(v, 0, 100000) })"
      />
      <NumberField
        :key="`size-z-${nonce}`"
        :model-value="device.size_z_cm ?? ''"
        nullable
        cm
        class="col-6"
        :placeholder="String(Math.round(sizeZOf({ ...device, size_z_cm: null })))"
        :label="t('placement.sizeZ')"
        :disable="readonly"
        data-testid="place-size-z"
        @update:model-value="(v) => emit('save', { size_z_cm: blankOr(v, 1, 100000) })"
      />
      <NumberField
        :key="`pitch-${nonce}`"
        :model-value="Number(device.canvas_pitch) || 0"
        nullable
        class="col-6"
        :label="t('placement.pitch')"
        :hint="t('placement.pitchHint')"
        :disable="readonly"
        data-testid="place-pitch"
        @update:model-value="(v) => emit('save', { canvas_pitch: clamp(v, -90, 90) })"
      />
      <NumberField
        :key="`roll-${nonce}`"
        :model-value="Number(device.canvas_roll) || 0"
        nullable
        class="col-6"
        :label="t('placement.roll')"
        :hint="t('placement.rollHint')"
        :disable="readonly"
        data-testid="place-roll"
        @update:model-value="(v) => emit('save', { canvas_roll: clamp(v, -180, 180) })"
      />
    </div>
    <ModelColourField
      :device="device"
      :readonly="readonly"
      @save="(changes) => emit('save', changes)"
    />
    <div
      v-if="headroomCm != null && topOf(device) > headroomCm"
      class="text-warning text-caption q-mt-xs"
      data-testid="above-roof"
    >
      <q-icon
        name="warning"
        class="q-mr-xs"
      />
      {{ t('placement.aboveRoof', { top: (topOf(device) / 100).toFixed(2), roof: (headroomCm / 100).toFixed(2) }) }}
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { defaultElevation, sizeZOf, topOf } from '@/utils/placement';
import ModelColourField from '@/components/ModelColourField.vue';
import NumberField from '@/components/NumberField.vue';

defineProps({
  device: { type: Object, required: true },
  readonly: { type: Boolean, default: false },
  // roof minus floor (cm) over the object on its level; null when no roof is known there
  headroomCm: { type: Number, default: null },
});
const emit = defineEmits(['save']);
const { t } = useI18n();

// The graph PATCH validates these ranges too; clamping here turns a typo into the nearest valid
// value instead of a 422.
// A focused Quasar number input keeps showing what was typed even when the stored value differs,
// so when clamping changes the number the fields are remounted (nonce) to show the saved value.
const nonce = ref(0);
function clamp(raw, low, high) {
  const value = Math.min(high, Math.max(low, Number(raw) || 0));
  if (value !== Number(raw)) nonce.value += 1;
  return value;
}
// empty = back to the type's default (null)
const blankOr = (raw, low, high) => (raw === '' || raw == null ? null : clamp(raw, low, high));
</script>
