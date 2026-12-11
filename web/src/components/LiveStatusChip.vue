<template>
  <!-- Shown only while the realtime socket is down (composables/useLiveStatus): changes made by
       others are not arriving then, and the page reloads by itself once the connection is back. -->
  <q-chip
    v-if="state === 'closed'"
    dense
    color="warning"
    text-color="dark"
    icon="cloud_off"
    data-testid="live-offline"
  >
    {{ t('live.offline') }}
    <q-tooltip>{{ t('live.offlineHint') }}</q-tooltip>
  </q-chip>
</template>

<script setup>
import { useI18n } from 'vue-i18n';

defineProps({
  // 'connecting' | 'open' | 'closed'
  state: { type: String, default: 'connecting' },
});
const { t } = useI18n();
</script>
