<template>
  <!-- Shown only while the realtime socket is down (composables/useLiveStatus): changes made by
       others are not arriving then, and the page reloads by itself once the connection is back. -->
  <EcStatusChip
    v-if="state === 'closed'"
    icon="cloud_off"
    tone="warning"
    data-testid="live-offline"
  >
    {{ t('live.offline') }}
    <q-tooltip>{{ t('live.offlineHint') }}</q-tooltip>
  </EcStatusChip>
</template>

<script setup>
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import { useI18n } from 'vue-i18n';

defineProps({
  // 'connecting' | 'open' | 'closed'
  state: { type: String, default: 'connecting' },
});
const { t } = useI18n();
</script>
