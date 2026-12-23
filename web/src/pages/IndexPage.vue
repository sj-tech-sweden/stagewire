<template>
  <q-page class="q-pa-md">
    <div class="row items-center q-mb-md">
      <div class="text-h5">
        {{ t('jobs.title') }}
      </div>
      <q-space />
      <!-- deleted jobs, restorable for 30 days (components/JobTrashDialog.vue) -->
      <q-btn
        v-if="!offline.active"
        flat
        no-caps
        icon="delete_outline"
        class="q-mr-sm"
        :label="$q.screen.gt.xs ? t('jobs.trash.title') : undefined"
        data-view-ok
        data-testid="job-trash-open"
        @click="trashOpen = true"
      />
      <q-btn
        v-if="auth.canEdit"
        color="primary"
        icon="add"
        :label="t('jobs.newJob')"
        data-testid="new-job"
        @click="dialog = true"
      />
    </div>

    <q-input
      v-model="query"
      data-view-ok
      dense
      outlined
      clearable
      debounce="300"
      class="q-mb-md"
      :label="t('jobs.search')"
      data-testid="job-search"
      @update:model-value="(v) => store.fetchJobs({ search: v || '' })"
    >
      <template #prepend>
        <q-icon name="search" />
      </template>
    </q-input>

    <!-- offline (issue #380): the jobs saved on this device, not the server's list -->
    <SavedJobsList
      v-if="offline.active"
      class="q-mb-md"
    />

    <q-banner
      v-if="store.error && !offline.active"
      class="bg-negative text-white q-mb-md"
    >
      {{ store.error }}
    </q-banner>

    <q-linear-progress
      v-if="store.loading && store.jobs.length"
      indeterminate
      color="primary"
      class="q-mb-sm"
    />

    <q-inner-loading :showing="store.loading && !store.jobs.length" />

    <q-list
      v-if="store.jobs.length && !offline.active"
      bordered
      separator
    >
      <q-item
        v-for="job in store.jobs"
        :key="job.id"
        v-ripple
        clickable
        @click="openJob(job.id)"
      >
        <q-item-section>
          <q-item-label>{{ job.title }}</q-item-label>
          <q-item-label caption>
            {{ job.venue_name || t('jobs.noVenue') }}
            <span v-if="job.event_date"> · {{ formatDate(job.event_date) }}</span>
          </q-item-label>
        </q-item-section>
        <q-item-section side>
          <q-item-label
            v-if="stockwire.isEnabled"
            caption
          >
            {{ t('jobs.stockwire') }}: {{ job.stockwire_job_id || '—' }}
          </q-item-label>
        </q-item-section>
        <q-item-section
          v-if="auth.canEdit"
          side
        >
          <q-btn
            flat
            round
            dense
            icon="content_copy"
            :aria-label="t('jobCopy.action')"
            data-testid="job-copy"
            @click.stop="copyFrom = job"
          >
            <q-tooltip>{{ t('jobCopy.action') }}</q-tooltip>
          </q-btn>
        </q-item-section>
      </q-item>
    </q-list>

    <div
      v-if="store.jobs.length && !offline.active"
      class="row items-center justify-center q-gutter-sm q-mt-sm"
      data-testid="jobs-footer"
    >
      <span class="text-caption text-grey-6">
        {{ t('jobs.showing', { n: store.jobs.length, total: store.total }) }}
      </span>
      <q-btn
        v-if="store.hasMore"
        flat
        no-caps
        icon="expand_more"
        :label="t('jobs.loadMore')"
        :loading="store.loading"
        data-testid="jobs-more"
        @click="store.loadMore()"
      />
    </div>

    <q-card
      v-else-if="!offline.active"
      flat
      bordered
      class="q-pa-lg text-center text-grey"
    >
      {{ t('jobs.noJobs') }}
    </q-card>

    <q-dialog v-model="dialog">
      <q-card style="min-width: 400px">
        <q-card-section>
          <div class="text-h6">
            {{ t('jobs.createTitle') }}
          </div>
        </q-card-section>
        <q-card-section class="q-gutter-md">
          <q-input
            v-model="form.title"
            :label="t('jobs.fieldTitle')"
            outlined
            dense
            autofocus
          />
          <q-select
            v-model="form.venue_id"
            outlined
            dense
            :options="venueOptions"
            :label="t('jobs.fieldVenue')"
            :hint="t('jobs.venueHint')"
            use-input
            emit-value
            map-options
            clearable
            input-debounce="0"
            @filter="onVenueFilter"
          >
            <template #no-option="{ inputValue }">
              <q-item>
                <q-item-section>
                  <q-btn
                    flat
                    no-caps
                    color="primary"
                    :label="t('venues.createNew', { name: inputValue || '' })"
                    @click="onCreateVenue(inputValue)"
                  />
                </q-item-section>
              </q-item>
            </template>
          </q-select>
          <DateTimePicker
            v-model="form.event_date"
            :label="t('jobs.fieldEventDate')"
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            :label="t('app.actions.cancel')"
          />
          <q-btn
            unelevated
            :label="t('jobs.create')"
            color="primary"
            :disable="!form.title"
            :loading="creating"
            data-testid="job-create"
            @click="create"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <CopyJobDialog
      :model-value="!!copyFrom"
      :source="copyFrom"
      @update:model-value="(open) => { if (!open) copyFrom = null }"
    />
    <JobTrashDialog v-model="trashOpen" />
  </q-page>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { useQuasar } from 'quasar'
import { apiErrorText } from '@/utils/errors';
import { useJobsStore } from '@/stores/jobs';
import { useAuthStore } from '@/stores/auth';
import { useVenuesStore } from '@/stores/venues';
import { useStockwireStore } from '@/stores/stockwire';
import DateTimePicker from '@/components/DateTimePicker.vue';
import SavedJobsList from '@/components/offline/SavedJobsList.vue';
import CopyJobDialog from '@/components/jobs/CopyJobDialog.vue';
import JobTrashDialog from '@/components/JobTrashDialog.vue';
import { subscribeInstance } from '@/utils/instanceSocket';
import { useOfflineStore } from '@/stores/offline';
import { formatDateTime } from '@/utils/datetime';

const { t } = useI18n({ useScope: "global" })
const auth = useAuthStore()
const router = useRouter()
const $q = useQuasar()
const store = useJobsStore();
const venues = useVenuesStore();
const stockwire = useStockwireStore();
const offline = useOfflineStore();

function openJob(id) {
  router.push(`/jobs/${id}`)
}
const dialog = ref(false);
const query = ref(store.search || '');
const venueSearch = ref('');
const venueOptions = computed(() =>
  venues.venues
    .filter((v) => v.name.toLowerCase().includes(venueSearch.value.toLowerCase()))
    .map((v) => ({ value: v.id, label: v.name })),
);
const form = ref({
  title: '',
  venue_id: null,
  event_date: '',
});

// The venue picker filters the cached venue list; the no-option button adds a brand new venue
// when the typed name does not match an existing one, so the picker doubles as a quick venue form.
function onVenueFilter(val, update) {
  venueSearch.value = val || '';
  update(() => {});
}

async function onCreateVenue(name) {
  const trimmed = (name || '').trim();
  if (!trimmed) return;
  const created = await venues.createVenue({ name: trimmed });
  form.value.venue_id = created.id;
  venueSearch.value = '';
}

watch(dialog, (open) => {
  if (open) venues.fetchVenues();
});

// "Copy job" (#381): the job the dialog copies, or null while it is closed
const copyFrom = ref(null);
const trashOpen = ref(false);

onMounted(() => store.fetchJobs());
// the list follows jobs made, copied, renamed and deleted by anyone (#381); a reconnect reads it again
const stopLive = subscribeInstance({
  onEvent: (event) => store.applyEvent(event),
  onReconnect: () => store.fetchJobs(),
});
onBeforeUnmount(stopLive);

// Creating is guarded against a second press: the button had no busy state, so a double-click (or a
// retry after a slow response) created the job twice. Errors are shown instead of failing silently.
const creating = ref(false);
async function create() {
  if (creating.value) return;
  creating.value = true;
  // venue_id goes in the create request: the server links the venue (copies its size and seeds
  // the job from its base rig) in the same request, so a job is never left half made.
  const payload = { ...form.value };
  for (const key of Object.keys(payload)) {
    if (payload[key] === '') payload[key] = null;
  }
  try {
    try {
      await store.createJob(payload);
    } catch (err) {
      // nothing was created: keep the dialog open so the user can fix it and try again
      $q.notify({ type: 'negative', message: apiErrorText(err, t('jobs.createFailed')) });
      return;
    }
    dialog.value = false;
    form.value = { title: '', venue_id: null, event_date: '' };
    query.value = '';
    await store.fetchJobs({ search: '' });
  } finally {
    creating.value = false;
  }
}

function formatDate(value) {
  // Fixed YYYY-MM-DD HH:mm (24h) display so the date matches what the picker edits and is
  // not reformatted by the browser locale (which previously showed 12h in Swedish).
  return formatDateTime(value);
}
</script>
