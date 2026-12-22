<template>
  <!-- "Keep offline" (issue #380): pin the job's copy on this device whatever its date. It only
       changes this device, never the job, so it works for viewers and while offline (data-view-ok). -->
  <q-item
    v-if="asItem"
    clickable
    data-view-ok
    data-testid="keep-offline"
    :aria-pressed="pinned ? 'true' : 'false'"
    @click="toggle"
  >
    <q-item-section avatar>
      <q-icon :name="pinned ? 'offline_pin' : 'download_for_offline'" />
    </q-item-section>
    <q-item-section>{{ pinned ? t('offline.kept') : t('offline.keep') }}</q-item-section>
  </q-item>
  <q-btn
    v-else
    flat
    no-caps
    data-view-ok
    data-testid="keep-offline"
    :icon="pinned ? 'offline_pin' : 'download_for_offline'"
    :label="pinned ? t('offline.kept') : t('offline.keep')"
    :aria-pressed="pinned ? 'true' : 'false'"
    @click="toggle"
  >
    <q-tooltip max-width="300px">
      {{ t('offline.keepHint') }}
    </q-tooltip>
  </q-btn>
</template>

<script setup>
import { computed, onMounted } from 'vue';
import { useI18n } from 'vue-i18n';
import { useOfflineStore } from '@/stores/offline';

const props = defineProps({
  jobId: { type: String, required: true },
  // a menu entry (the phone header menu) instead of a button
  asItem: { type: Boolean, default: false },
});

const { t } = useI18n({ useScope: 'global' });
const offline = useOfflineStore();
const pinned = computed(() => offline.isPinned(props.jobId));

onMounted(() => {
  if (!offline.loaded) offline.loadJobs();
});

function toggle() {
  offline.setPinned(props.jobId, !pinned.value);
}
</script>
