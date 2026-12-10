<template>
  <!-- A picture shape as people say it (16:9, 16:10, 4:3, ...), stored as width ÷ height (1.78).
       Pick a common one, or type another as W:H or a number and press Enter. -->
  <q-select
    :model-value="shown"
    :options="options"
    emit-value
    map-options
    use-input
    hide-selected
    fill-input
    input-debounce="0"
    clearable
    :hint="hint"
    v-bind="$attrs"
    @new-value="(text, done) => (parseAspect(text) ? done(parseAspect(text), 'add-unique') : done())"
    @update:model-value="(v) => emit('update:modelValue', v == null ? null : parseAspect(v))"
  />
</template>

<script setup>
import { computed } from 'vue';
import { ASPECTS, parseAspect } from '@/utils/opticsPresets';

defineOptions({ inheritAttrs: false });
const props = defineProps({
  modelValue: { type: [Number, String], default: null },
  hint: { type: String, default: '' },
});
const emit = defineEmits(['update:modelValue']);
// an older value such as 1.7778 shows as the 16:9 it is
const shown = computed(() => {
  const n = Number(props.modelValue);
  if (props.modelValue == null || props.modelValue === '' || !(n > 0)) return null;
  return ASPECTS.find((a) => Math.abs(a.value - n) < 0.015)?.value ?? n;
});
const options = computed(() => {
  const list = ASPECTS.map((a) => ({ label: a.label, value: a.value }));
  const current = Number(props.modelValue);
  // a typed shape that is not one of the common ones still shows as picked
  if (current > 0 && !ASPECTS.some((a) => Math.abs(a.value - current) < 0.015)) {
    list.push({ label: String(current), value: current });
  }
  return list;
});
</script>
