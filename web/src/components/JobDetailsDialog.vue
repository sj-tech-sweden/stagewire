<template>
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card style="width: 640px; max-width: 100vw">
      <q-card-section class="text-h6">
        {{ t('workspace.jobDetails') }}
      </q-card-section>
      <q-card-section class="q-pt-none q-gutter-sm">
        <q-input
          v-model="form.title"
          dense
          outlined
          :label="t('jobs.fieldTitle')"
          data-testid="job-title"
        />
        <q-select
          v-model="form.venue_id"
          dense
          outlined
          clearable
          emit-value
          map-options
          :options="venueOptions"
          :label="t('venues.assignLabel')"
          :hint="t('venues.assignHint')"
          data-testid="job-venue"
        />
        <DateTimePicker
          v-model="form.event_date"
          :label="t('jobs.fieldEventDate')"
        />
        <div class="row q-col-gutter-sm">
          <DatePicker
            v-model="form.start_date"
            class="col-6"
            :label="t('jobs.fieldStartDate')"
            data-testid="job-start-date"
          />
          <DatePicker
            v-model="form.end_date"
            class="col-6"
            :label="t('jobs.fieldEndDate')"
            data-testid="job-end-date"
          />
        </div>
        <div class="row items-start q-gutter-xs">
          <NotesDisplay
            v-if="form.notes"
            class="col"
            :notes="form.notes"
            :rows="3"
          />
          <q-btn
            dense
            flat
            no-caps
            size="sm"
            :icon="form.notes ? 'edit' : 'add'"
            :label="form.notes ? undefined : t('jobs.fieldNotes')"
            :aria-label="t('workspace.editNotes')"
            data-testid="job-edit-notes"
            @click="notesOpen = true"
          />
        </div>

        <template v-if="stockwire.isEnabled">
          <q-separator class="q-my-md" />
          <div class="text-subtitle2">
            {{ t('stockwire.linkedJob') }}
          </div>
          <div class="row items-center q-gutter-sm">
            <q-chip
              dense
              square
              :color="job?.stockwire_job_id ? 'positive' : 'grey-7'"
              text-color="white"
              icon="link"
              data-testid="job-stockwire-status"
            >
              {{ job?.stockwire_job_id ? t('stockwire.linkedAs', { id: job.stockwire_job_id }) : t('stockwire.notLinked') }}
            </q-chip>
            <template v-if="!job?.stockwire_job_id">
              <q-btn
                dense
                outline
                no-caps
                color="primary"
                icon="link"
                :label="t('stockwire.linkExisting')"
                data-testid="job-link-existing"
                @click="openLink"
              />
              <q-btn
                dense
                outline
                no-caps
                color="primary"
                icon="add"
                :label="t('stockwire.createNew')"
                :loading="busy"
                data-testid="job-create-stockwire"
                @click="link(null)"
              />
            </template>
            <q-btn
              dense
              outline
              no-caps
              color="primary"
              icon="open_in_new"
              :label="t('stockwire.openInStockwire')"
              :disable="!job?.stockwire_job_id"
              data-testid="job-open-stockwire"
              @click="openInStockwire"
            />
            <q-btn
              dense
              outline
              no-caps
              color="primary"
              icon="playlist_add"
              :label="t('workspace.syncStockwire')"
              :loading="pushing"
              :disable="!job?.stockwire_job_id"
              data-testid="job-sync-stockwire"
              @click="sync"
            />
          </div>
          <div class="text-caption text-grey-6">
            {{ t('stockwire.addDevicesHint') }}
          </div>
          <div
            v-if="message"
            class="text-caption"
            :class="error ? 'text-negative' : 'text-positive'"
          >
            {{ message }}
          </div>

          <div v-if="linkOpen">
            <q-input
              v-model="search"
              dense
              outlined
              :label="t('stockwire.linkSearch')"
              data-testid="job-link-search"
              @update:model-value="onSearch"
            />
            <q-list
              bordered
              separator
              class="q-mt-xs"
            >
              <q-item
                v-for="r in results"
                :key="r.id"
                clickable
                data-testid="job-link-result"
                @click="link(r.id)"
              >
                <q-item-section>
                  <q-item-label>{{ r.name || r.title || r.id }}</q-item-label>
                  <q-item-label caption>
                    #{{ r.id }}<span v-if="r.venue_name"> · {{ r.venue_name }}</span>
                  </q-item-label>
                </q-item-section>
              </q-item>
              <q-item v-if="!results.length && !loading">
                <q-item-section class="text-grey-6">
                  {{ t('stockwire.notFound') }}
                </q-item-section>
              </q-item>
            </q-list>
          </div>
        </template>

        <template v-if="netbox.isEnabled">
          <q-separator class="q-my-md" />
          <div class="text-subtitle2">
            {{ t('netbox.jobSection') }}
          </div>
          <div class="row items-center q-gutter-sm">
            <q-toggle
              v-model="form.netbox_enabled"
              :label="t('netbox.jobEnabled')"
              data-testid="job-netbox-enabled"
            />
            <q-btn
              dense
              outline
              no-caps
              color="primary"
              icon="sync"
              :label="t('netbox.syncJob')"
              :loading="pushingNetbox"
              data-testid="job-sync-netbox"
              @click="syncNetbox"
            />
          </div>
          <div class="text-caption text-grey-6">
            {{ t('netbox.jobHint') }}
          </div>
          <div
            v-if="netboxMessage"
            class="text-caption"
            :class="netboxError ? 'text-negative' : 'text-positive'"
          >
            {{ netboxMessage }}
          </div>
        </template>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn
          v-close-popup
          flat
          no-caps
          :label="t('common.cancel')"
        />
        <AsyncBtn
          color="primary"
          no-caps
          :disable="!form.title.trim()"
          :label="t('workspace.save')"
          data-testid="job-save"
          :action="save"
        />
      </q-card-actions>
    </q-card>

    <!-- Shared markdown editor for job notes; nested inside the job details dialog. -->
    <MarkdownEditorDialog
      v-model="notesOpen"
      :title="t('jobs.fieldNotes')"
      :value="form.notes || ''"
      @save="(text) => (form.notes = text)"
    />
  </q-dialog>
</template>

<script setup>
import AsyncBtn from '@/components/AsyncBtn.vue';
import { apiErrorText } from '@/utils/errors';
import { computed, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { api } from '@/boot/api';
import DateTimePicker from '@/components/DateTimePicker.vue';
import DatePicker from '@/components/DatePicker.vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import MarkdownEditorDialog from '@/components/MarkdownEditorDialog.vue';
import { useVenuesStore } from '@/stores/venues';
import { useStockwireStore } from '@/stores/stockwire';
import { useNetboxStore } from '@/stores/netbox';

// The job itself: title, venue, date and notes, and its link to a Stockwire job (link an existing
// one, create one, open it through the deeplink, send the gear to it). These are the same calls the
// job page makes, so both show the same job.
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  jobId: { type: String, required: true },
  job: { type: Object, default: null },
});
const emit = defineEmits(['update:modelValue', 'saved']);
const { t } = useI18n();
const venues = useVenuesStore();
const stockwire = useStockwireStore();
const netbox = useNetboxStore();
// Job notes editor is the shared MarkdownEditorDialog, nested inside this dialog.
const notesOpen = ref(false);
const form = reactive({
  title: '',
  venue_id: null,
  event_date: '',
  start_date: '',
  end_date: '',
  notes: '',
  netbox_enabled: false,
});
const busy = ref(false);
const pushing = ref(false);
const message = ref('');
const error = ref(false);
const linkOpen = ref(false);
const search = ref('');
const results = ref([]);
const loading = ref(false);
const pushingNetbox = ref(false);
const netboxMessage = ref('');
const netboxError = ref(false);
let timer = null;

const venueOptions = computed(() => venues.venues.map((v) => ({ value: v.id, label: v.name })));
const failure = (err) => apiErrorText(err) || t('stockwire.noIntegration');

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    const eventDate = props.job?.event_date || '';
    // Seed the rental range from the event date when the job has no explicit range yet. The
    // rental dates stay editable afterwards, so an event spanning more days can be widened.
    const eventDay = eventDate ? eventDate.slice(0, 10) : '';
    Object.assign(form, {
      title: props.job?.title || '',
      venue_id: props.job?.venue_id || null,
      event_date: eventDate,
      start_date: props.job?.start_date || eventDay,
      end_date: props.job?.end_date || eventDay,
      notes: props.job?.notes || '',
      netbox_enabled: !!props.job?.netbox_enabled,
    });
    message.value = '';
    netboxMessage.value = '';
    linkOpen.value = false;
    venues.fetchVenues();
  },
);

async function save() {
  try {
    await api.patch(`/jobs/${props.jobId}`, {
      title: form.title,
      event_date: form.event_date || null,
      start_date: form.start_date || null,
      end_date: form.end_date || null,
      notes: form.notes,
      netbox_enabled: form.netbox_enabled,
    });
    if ((form.venue_id || null) !== (props.job?.venue_id || null)) {
      await venues.assignJobVenue(props.jobId, form.venue_id || null);
    }
    emit('saved');
    emit('update:modelValue', false);
  } catch (err) {
    error.value = true;
    message.value = failure(err);
  }
}

async function searchJobs() {
  loading.value = true;
  try {
    const { data } = await api.get('/stockwire/rental-jobs', {
      params: { search: search.value?.trim() || undefined },
    });
    results.value = data.items || [];
  } catch (err) {
    results.value = [];
    error.value = true;
    message.value = failure(err);
  } finally {
    loading.value = false;
  }
}

function onSearch() {
  clearTimeout(timer);
  timer = setTimeout(searchJobs, 300);
}

function openLink() {
  linkOpen.value = true;
  search.value = '';
  searchJobs();
}

async function link(existingId) {
  busy.value = true;
  message.value = '';
  error.value = false;
  try {
    const { data } = await api.post(`/stockwire/jobs/${props.jobId}/link`, {
      stockwire_job_id: existingId ? String(existingId) : null,
    });
    message.value = t('stockwire.linked', { id: data.stockwire_job_id });
    linkOpen.value = false;
    emit('saved');
  } catch (err) {
    error.value = true;
    message.value = failure(err);
  } finally {
    busy.value = false;
  }
}

async function openInStockwire() {
  const tab = window.open('', '_blank');
  try {
    const url = await stockwire.jobDeeplink(props.jobId);
    if (tab) tab.location.href = url;
    else window.location.href = url;
  } catch (err) {
    tab?.close();
    error.value = true;
    message.value = failure(err);
  }
}

async function sync() {
  pushing.value = true;
  message.value = '';
  error.value = false;
  try {
    const { data } = await api.post(`/jobs/${props.jobId}/sync-stockwire`);
    const summary = t('workspace.stockwireSynced', {
      added: data.added.length,
      updated: data.updated.length,
      removed: data.removed.length,
    });
    // items Stockwire refused are listed, not hidden behind a green message
    error.value = Boolean(data.errors?.length);
    message.value = data.errors?.length
      ? `${summary}. ${t('workspace.syncErrors', { n: data.errors.length })}: ${data.errors.slice(0, 3).join('; ')}`
      : summary;
  } catch (err) {
    error.value = true;
    message.value = failure(err);
  } finally {
    pushing.value = false;
  }
}

async function syncNetbox() {
  pushingNetbox.value = true;
  netboxMessage.value = '';
  netboxError.value = false;
  try {
    const { data } = await api.post(`/netbox/sync-job/${props.jobId}`);
    if (data?.ok) {
      netboxMessage.value = t('netbox.syncOk', {
        created: data.devices_created,
        updated: data.devices_updated,
      });
    } else {
      netboxError.value = true;
      netboxMessage.value = data?.message || t('netbox.syncFailed');
    }
  } catch (err) {
    netboxError.value = true;
    netboxMessage.value = apiErrorText(err) || t('netbox.syncFailed');
  } finally {
    pushingNetbox.value = false;
  }
}
</script>
