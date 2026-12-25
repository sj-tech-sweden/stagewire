<template>
  <!-- Start a new job from an earlier one (#381, api/app/domains/audio/job_copy.py).
       Two ways in: "Copy job" on a job (a new job: title, dates, venue), or "Start from an
       earlier job" on the empty job a Stockwire deeplink made (`intoJob`: pick the earlier job;
       the job keeps its own title, dates, venue and Stockwire link). -->
  <AppDialog
    :model-value="modelValue"
    :title="intoJob ? t('jobCopy.intoTitle', { title: intoJob.title }) : t('jobCopy.title', { title: source?.title || '' })"
    :subtitle="t('jobCopy.hint')"
    size="sm"
    data-testid="copy-job-dialog"
    @update:model-value="(v) => emit('update:modelValue', v)"
    @before-show="reset"
  >
    <div class="q-gutter-md">
      <SearchSelect
        v-if="intoJob"
        v-model="pickedSource"
        remote
        :loading="searching"
        :options="sourceOptions"
        :label="t('jobCopy.fromJob')"
        data-testid="copy-job-source"
        @search="searchSource"
      />
      <template v-else>
        <q-input
          v-model="form.title"
          outlined
          :label="t('jobs.fieldTitle')"
          autofocus
          data-testid="copy-job-title"
        />
        <DateField
          v-model="form.event_date"
          time
          :label="t('jobs.fieldEventDate')"
        />
        <div>
          <div class="text-caption text-grey q-mb-xs">
            {{ t('jobs.fieldVenue') }}
          </div>
          <q-option-group
            v-model="form.venueMode"
            :options="venueModes"
            dense
            data-testid="copy-job-venue-mode"
          />
          <q-select
            v-if="form.venueMode === 'other'"
            v-model="form.venue_id"
            outlined
            :options="venueOptions"
            :label="t('jobCopy.otherVenue')"
            emit-value
            map-options
            class="q-mt-sm"
            data-testid="copy-job-venue"
          />
          <EcBanner
            v-if="form.venueMode !== 'keep'"
            tone="warning"
            class="q-mt-sm"
            data-testid="copy-job-venue-warning"
            :text="t('jobCopy.otherVenueWarning')"
          />
        </div>
      </template>

      <div>
        <div class="text-caption text-grey q-mb-xs">
          {{ t('jobCopy.parts') }}
        </div>
        <q-option-group
          v-model="form.parts"
          :options="partOptions"
          type="checkbox"
          dense
          data-testid="copy-job-parts"
        />
        <div class="text-caption text-grey q-mt-xs">
          {{ t('jobCopy.neverCopied') }}
        </div>
      </div>
    </div>
    <template #actions>
      <q-btn
        v-close-popup
        flat
        :label="t('app.actions.cancel')"
      />
      <q-btn
        unelevated
        color="primary"
        :label="intoJob ? t('jobCopy.fill') : t('jobCopy.create')"
        :disable="!canSubmit"
        :loading="busy"
        data-testid="copy-job-submit"
        @click="submit"
      />
    </template>
  </AppDialog>
</template>

<script setup>
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useRouter } from 'vue-router';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { useVenuesStore } from '@/stores/venues';
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue';
import AppDialog from '@/components/AppDialog.vue';
import DateField from '@/components/DateField.vue';
import SearchSelect from '@/components/SearchSelect.vue';
import { COPY_PARTS, copyPayload } from '@/utils/jobCopy';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  // the job to copy ({id, title, venue_id, venue_name}); not needed with intoJob
  source: { type: Object, default: null },
  // fill this (Stockwire-linked, untouched) job instead of making a new one
  intoJob: { type: Object, default: null },
});
const emit = defineEmits(['update:modelValue', 'copied']);

const { t } = useI18n({ useScope: 'global' });
const $q = useQuasar();
const router = useRouter();
const venues = useVenuesStore();

const form = ref(blank());
const busy = ref(false);
const pickedSource = ref(null);
const sourceOptions = ref([]);

function blank() {
  return {
    title: props.source ? t('jobCopy.defaultTitle', { title: props.source.title }) : '',
    event_date: '',
    venueMode: 'keep',
    venue_id: null,
    parts: [...COPY_PARTS],
  };
}

function reset() {
  form.value = blank();
  pickedSource.value = null;
  if (!props.intoJob) venues.fetchVenues();
}

const partOptions = computed(() => COPY_PARTS.map((p) => ({ value: p, label: t(`jobCopy.part.${p}`) })));
const venueModes = computed(() => [
  {
    value: 'keep',
    label: props.source?.venue_name
      ? t('jobCopy.keepVenue', { name: props.source.venue_name })
      : t('jobCopy.keepNoVenue'),
  },
  { value: 'other', label: t('jobCopy.otherVenue') },
  { value: 'none', label: t('jobCopy.noVenue') },
]);
const venueOptions = computed(() =>
  venues.venues.filter((v) => v.id !== props.source?.venue_id).map((v) => ({ value: v.id, label: v.name })),
);

// the earlier jobs to fill from: a search of the job list, never the job being filled. Only the
// newest search may answer: an older, slower one would otherwise replace (and reopen) the list.
let searchSeq = 0;
const searching = ref(false);
async function searchSource(text) {
  const seq = ++searchSeq;
  searching.value = true;
  try {
    const { data } = await api.get('/jobs', {
      params: { search: text || undefined, newest_first: true, limit: 30 },
    });
    if (seq !== searchSeq) return;
    sourceOptions.value = data
      .filter((j) => j.id !== props.intoJob?.id)
      .map((j) => ({ value: j.id, label: j.venue_name ? `${j.title} · ${j.venue_name}` : j.title }));
  } catch {
    // the list keeps what it had
  } finally {
    if (seq === searchSeq) searching.value = false;
  }
}

const canSubmit = computed(() => {
  if (!form.value.parts.length) return false;
  if (props.intoJob) return !!pickedSource.value;
  if (!form.value.title?.trim()) return false;
  return form.value.venueMode !== 'other' || !!form.value.venue_id;
});

async function submit() {
  if (busy.value || !canSubmit.value) return;
  busy.value = true;
  const sourceId = props.intoJob ? pickedSource.value : props.source.id;
  try {
    const { data } = await api.post(
      `/jobs/${sourceId}/copy`,
      copyPayload(form.value, props.intoJob?.id || null),
    );
    emit('update:modelValue', false);
    emit('copied', data);
    $q.notify({ type: 'positive', message: props.intoJob ? t('jobCopy.filled') : t('jobCopy.created', { title: data.title }) });
    if (!props.intoJob) router.push(`/jobs/${data.id}`);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err, t('jobCopy.failed')) });
  } finally {
    busy.value = false;
  }
}
</script>
