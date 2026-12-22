<template>
  <!-- Offline show-day reading (issue #380): the jobs that can be read from this device's copy.
       Shown on the start page while offline, instead of the server's job list. -->
  <div data-testid="saved-jobs">
    <div class="text-subtitle1 q-mb-xs">
      {{ t('offline.savedTitle') }}
    </div>
    <div class="text-caption text-grey q-mb-sm">
      {{ t('offline.savedHint') }}
    </div>
    <q-list
      v-if="offline.jobs.length"
      bordered
      separator
    >
      <q-item
        v-for="job in offline.jobs"
        :key="job.jobId"
        v-ripple
        clickable
        data-view-ok
        data-testid="saved-job"
        @click="open(job)"
      >
        <q-item-section>
          <q-item-label>{{ job.title }}</q-item-label>
          <q-item-label caption>
            {{ job.venueName || t('jobs.noVenue') }}
            <span v-if="job.eventDate"> · {{ formatDateTime(job.eventDate) }}</span>
          </q-item-label>
        </q-item-section>
        <q-item-section side>
          <q-item-label caption>
            {{ t('offline.savedAt', { time: formatSavedAt(job.savedAt, locale) }) }}
          </q-item-label>
          <q-item-label caption>
            {{ t(`offline.reason.${job.reason}`) }}
          </q-item-label>
        </q-item-section>
      </q-item>
    </q-list>
    <div
      v-else-if="offline.loaded"
      class="text-grey q-pa-md"
      data-testid="saved-jobs-empty"
    >
      {{ t('offline.savedEmpty') }}
    </div>
  </div>
</template>

<script setup>
import { onMounted } from 'vue';
import { useI18n } from 'vue-i18n';
import { useRouter } from 'vue-router';
import { useOfflineStore } from '@/stores/offline';
import { formatSavedAt } from '@/utils/offline/rules';
import { formatDateTime } from '@/utils/datetime';

const { t, locale } = useI18n({ useScope: 'global' });
const router = useRouter();
const offline = useOfflineStore();

onMounted(() => offline.loadJobs());

// A job saved only from a crew share link has no signed-in copy: open it the way it was saved.
function open(job) {
  if (job.shareToken && !job.appCopy) {
    router.push({ path: `/jobs/${job.jobId}/view`, query: { token: job.shareToken } });
  } else {
    router.push(`/jobs/${job.jobId}`);
  }
}
</script>
