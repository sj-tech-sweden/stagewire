<template>
  <!-- The turn of an item on the plan, in degrees: typed, or a quarter turn either way with a tap
       (so it is as easy on a phone as with a keyboard). Its icon and label stay right way up at any
       angle; only the box and the facing chevron turn. Shared by every inspector. -->
  <div class="row items-center q-gutter-xs q-mb-sm">
    <q-input
      :model-value="rotation"
      dense
      outlined
      type="number"
      class="col"
      :label="t('stagePlot.rotation')"
      :data-testid="`${testidPrefix}-rotation`"
      @change="(v) => emit('set', Number(v) || 0)"
    />
    <q-btn
      dense
      flat
      round
      icon="rotate_left"
      :aria-label="t('stagePlot.rotateLeft')"
      :data-testid="`${testidPrefix}-rotate-left`"
      @click="emit('set', quarter(-90))"
    />
    <q-btn
      dense
      flat
      round
      icon="rotate_right"
      :aria-label="t('stagePlot.rotateRight')"
      :data-testid="`${testidPrefix}-rotate-right`"
      @click="emit('set', quarter(90))"
    />
  </div>
</template>

<script setup>
import { useI18n } from 'vue-i18n';

const props = defineProps({
  rotation: { type: Number, default: 0 },
  testidPrefix: { type: String, default: 'element' },
});
const emit = defineEmits(['set']);
const { t } = useI18n();

// Kept in 0..359 so repeated taps never build up 720-style values.
const quarter = (delta) => (((Math.round(props.rotation || 0) + delta) % 360) + 360) % 360;
</script>
