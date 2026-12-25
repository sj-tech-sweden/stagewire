<template>
  <EcNumberField
    :labels="labels"
    :units="cm ? { m: 100, cm: 1 } : undefined"
  >
    <slot />
    <template
      v-if="$slots.append"
      #append
    >
      <slot name="append" />
    </template>
  </EcNumberField>
</template>

<script setup>
// The number field of the app: the shared field from @sj-tech-sweden/ui with the texts of this app. It takes
// a calculation ("(420+60)/2"), and with `cm` also metres ("2m+35"). Use it for every number:
// - a form with a save button: `v-model` with `live nullable`, so the form follows what is typed
// - a field that saves itself: `:model-value` and `@update:model-value`, sent when the field is left
// All other props pass through.
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';
import EcNumberField from '@sj-tech-sweden/ui/vue/EcNumberField.vue';
import { numberLabels } from '@/composables/numberLabels';

const props = defineProps({
  cm: { type: Boolean, default: false }, // the value is in centimetres
});

const { t } = useI18n({ useScope: 'global' });
const labels = computed(() => numberLabels(t, props.cm));
</script>
