<template>
  <q-popup-proxy ref="popup">
    <EcColorPicker
      :model-value="colourToHex(modelValue)"
      :presets="PRESET_COLOURS"
      :clear-label="t('workspace.colourClear')"
      data-edit
      data-testid="colour-menu"
      @update:model-value="pick"
    />
  </q-popup-proxy>
</template>

<script setup>
// The colour choice that a swatch button opens: put it inside the button. The value is '#rrggbb', or null
// when the colour is taken away. An older colour name ("red") is shown as its colour.
import { ref } from 'vue';
import { useI18n } from 'vue-i18n';
import EcColorPicker from '@sj-tech-sweden/ui/vue/EcColorPicker.vue';
import { PRESET_COLOURS, colourToHex } from '@/utils/colour';

defineProps({
  modelValue: { type: String, default: null },
});
const emit = defineEmits(['update:modelValue']);
const { t } = useI18n();
const popup = ref(null);

function pick(colour) {
  emit('update:modelValue', colour);
  if (colour === null) popup.value.hide();
}
</script>
