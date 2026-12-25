<template>
  <EcDateField :labels="labels" />
</template>

<script setup>
// The date field of the app: the shared field from @sj-tech-sweden/ui with the texts of this app. Add `time`
// for a date with a time. All other props pass through.
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';
import EcDateField from '@sj-tech-sweden/ui/vue/EcDateField.vue';

const { t } = useI18n();
const labels = computed(() => ({
  pick: t('app.datePick'),
  invalid: t('app.dateInvalid'),
  done: t('app.dateDone'),
  clear: t('app.dateClear'),
}));
</script>
