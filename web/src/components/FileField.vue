<template>
  <EcFileField :labels="{ type: t('app.fileWrongType'), size: t('app.fileTooBig') }" />
</template>

<script setup>
// The file field of the app: the shared field from @sj-tech-sweden/ui with the texts of this app. A file can
// also be dropped on it. All q-file props pass through.
import { useI18n } from 'vue-i18n';
import EcFileField from '@sj-tech-sweden/ui/vue/EcFileField.vue';

const { t } = useI18n({ useScope: 'global' });
</script>
