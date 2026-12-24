<template>
  <!-- The turn of an item on the plan, in degrees: typed, or a quarter turn either way with a tap
       (so it is as easy on a phone as with a keyboard). Its icon and label stay right way up at any
       angle; only the box and the facing chevron turn. Shared by every inspector. -->
  <div class="row items-center q-gutter-xs q-mb-sm">
    <NumberField
      :model-value="current"
      nullable
      class="col"
      :label="t('stagePlot.rotation')"
      :data-testid="`${testidPrefix}-rotation`"
      @update:model-value="(v) => set(v ?? 0)"
    />
    <q-btn
      dense
      flat
      round
      icon="rotate_left"
      data-edit
      :aria-label="t('stagePlot.rotateLeft')"
      :data-testid="`${testidPrefix}-rotate-left`"
      @click="set(quarter(-90))"
    />
    <q-btn
      dense
      flat
      round
      icon="rotate_right"
      data-edit
      :aria-label="t('stagePlot.rotateRight')"
      :data-testid="`${testidPrefix}-rotate-right`"
      @click="set(quarter(90))"
    />
  </div>
</template>

<script setup>
import { ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import NumberField from '@/components/NumberField.vue';

const props = defineProps({
  rotation: { type: Number, default: 0 },
  testidPrefix: { type: String, default: 'element' },
});
const emit = defineEmits(['set']);
const { t } = useI18n();

// The angle the next tap turns from. `rotation` only changes once the parent's save has come back,
// so a second quick tap turned from the old angle (90°, left, left gave 0°, not 270°). A tap moves
// this at once; a new value from outside (a landed save, a co-editor) replaces it.
const current = ref(props.rotation || 0);
watch(
  () => props.rotation,
  (v) => (current.value = v || 0),
);
function set(value) {
  current.value = value;
  emit('set', value);
}

// Kept in 0..359 so repeated taps never build up 720-style values.
const quarter = (delta) => (((Math.round(current.value || 0) + delta) % 360) + 360) % 360;
</script>
