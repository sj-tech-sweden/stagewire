<template>
  <q-input
    :model-value="text"
    :label="label"
    :dense="dense"
    :outlined="outlined"
    :hint="hint"
    :placeholder="placeholder"
    :error="invalid"
    :error-message="t('app.calcInvalid')"
    :disable="disable"
    inputmode="text"
    autocomplete="off"
    @update:model-value="onType"
    @blur="commit"
    @change="commit"
    @keydown.enter.prevent="commit"
  >
    <template #append>
      <q-icon
        name="calculate"
        size="xs"
        color="grey-6"
      >
        <q-tooltip>{{ t('app.calcHint') }}</q-tooltip>
      </q-icon>
    </template>
  </q-input>
</template>

<script setup>
// A number field that also accepts a calculation ("1200-350", "(420+60)/2", "2m+35"). The result is
// committed (update:modelValue) on blur or Enter, never while typing, so a half-typed expression
// never moves anything. While typing, the hint shows what it currently adds up to.
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { evalExpression } from '@/utils/calc';

const props = defineProps({
  modelValue: { type: [Number, String], default: null },
  label: { type: String, default: '' },
  dense: { type: Boolean, default: true },
  outlined: { type: Boolean, default: false },
  disable: { type: Boolean, default: false },
  placeholder: { type: String, default: '' },
  // an empty field means "no value" (emits null) instead of being put back as it was
  clearable: { type: Boolean, default: false },
});
const emit = defineEmits(['update:modelValue']);
const { t } = useI18n({ useScope: 'global' });

const show = (v) => (v === null || v === undefined || v === '' ? '' : String(v));
const text = ref(show(props.modelValue));
const invalid = ref(false);
// the last text that was committed, so a blur with no edit does not emit
let committed = text.value;

watch(
  () => props.modelValue,
  (v) => {
    text.value = show(v);
    committed = text.value;
    invalid.value = false;
  },
);

function onType(v) {
  text.value = v;
  invalid.value = false;
}

const isPlain = (s) => /^-?\d+([.,]\d+)?$/.test(s.trim());
// shown only when the text is a calculation, not a plain number
const hint = computed(() => {
  const s = text.value.trim();
  if (!s || isPlain(s)) return undefined;
  const v = evalExpression(s);
  return v === null ? undefined : `= ${v}`;
});

// Runs on blur, on the native `change` and on Enter. QInput emits `blur` from a timer, after a
// click on a Save button has already been handled, so a value typed last and then saved straight
// away was lost; the native change event fires as focus leaves, before that click, and commits it.
// Running twice is harmless (the second sees nothing new).
function commit() {
  const s = text.value.trim();
  if (s === committed.trim()) return;
  if (s === '') {
    if (props.clearable) {
      committed = '';
      emit('update:modelValue', null);
    } else {
      // an empty coordinate is not meaningful: put the old value back
      text.value = committed;
    }
    return;
  }
  const v = evalExpression(s);
  if (v === null) {
    invalid.value = true;
    return;
  }
  text.value = String(v);
  committed = text.value;
  emit('update:modelValue', v);
}
</script>
