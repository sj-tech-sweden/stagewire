<template>
  <!-- Offline show-day reading (issue #380): the page shows the copy saved on this device -->
  <q-banner
    v-if="offline.active"
    dense
    class="offline-banner bg-warning text-black"
    data-testid="offline-banner"
    role="status"
  >
    <template #avatar>
      <q-icon name="cloud_off" />
    </template>
    {{ savedAt ? t('offline.banner', { time: savedTime }) : t('offline.bannerNoCopy') }}
  </q-banner>
</template>

<script setup>
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';
import { useRoute } from 'vue-router';
import { useOfflineStore } from '@/stores/offline';
import { formatSavedAt, jobIdOfPath } from '@/utils/offline/rules';

const { t, locale } = useI18n({ useScope: 'global' });
const route = useRoute();
const offline = useOfflineStore();
// the time of the copy of the job on screen (its oldest answer shown); none on other pages
const savedAt = computed(() => offline.savedAt[jobIdOfPath(route.path)] || null);
const savedTime = computed(() => formatSavedAt(savedAt.value, locale.value));
</script>
