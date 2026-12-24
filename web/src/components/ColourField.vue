<template>
  <EcColorField
    :labels="labels"
    :presets="PRESET_COLOURS"
  />
</template>

<script setup>
// The colour field of the app: the shared field from @sj-tech-sweden/ui with the texts and the ready-made
// colours of this app. The value is '#rrggbb', or null when the field is emptied.
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';
import EcColorField from '@sj-tech-sweden/ui/vue/EcColorField.vue';
import { PRESET_COLOURS } from '@/utils/colour';

const { t } = useI18n();
const labels = computed(() => ({ pick: t('workspace.colourPick'), invalid: t('workspace.colourInvalid') }));
</script>
