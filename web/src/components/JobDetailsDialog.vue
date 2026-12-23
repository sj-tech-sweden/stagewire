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
          :hint="linked ? t('stockwire.fromStockwire') : t('venues.assignHint')"
          :disable="linked"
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
            :disable="linked"
            data-testid="job-start-date"
          />
          <DatePicker
            v-model="form.end_date"
            class="col-6"
            :label="t('jobs.fieldEndDate')"
            :disable="linked"
            data-testid="job-end-date"
          />
        </div>
        <!-- Customer and location: typed here on an unlinked job (they go over when the rental job
             is created), then owned by the Stockwire job and read-only (#293). -->
        <div class="row q-col-gutter-sm">
          <q-input
            v-model="form.company_name"
            class="col-12 col-sm-6"
            dense
            outlined
            :label="t('stockwire.company')"
            :hint="linked ? t('stockwire.fromStockwire') : undefined"
            :disable="linked"
            data-testid="job-company"
          />
          <q-input
            v-model="form.location_in_venue"
            class="col-12 col-sm-6"
            dense
            outlined
            :label="t('stockwire.locationInVenue')"
            :hint="linked ? t('stockwire.fromStockwire') : undefined"
            :disable="linked"
            data-testid="job-location"
          />
        </div>
        <div
          v-if="linked && job?.contact_name"
          class="text-caption"
          data-testid="job-contact"
        >
          {{ t('stockwire.contact') }}: {{ job.contact_name }}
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
            <q-chip
              v-if="linked && job?.stockwire_status"
              dense
              square
              :color="job.stockwire_status === 'cancelled' ? 'negative' : 'grey-8'"
              text-color="white"
              data-testid="job-stockwire-rental-status"
            >
              {{ t('stockwire.status', { status: job.stockwire_status }) }}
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
                data-edit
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
              data-edit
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
            v-if="linked"
            class="text-caption text-grey-6"
            data-testid="job-stockwire-owned"
          >
            {{ t('stockwire.ownedHint') }}
          </div>
          <div
            v-if="venueDetailLines.length"
            class="text-caption q-mt-xs"
            data-testid="job-venue-details"
          >
            <div class="text-weight-medium">
              {{ t('stockwire.venueDetails') }}
            </div>
            <div
              v-for="line in venueDetailLines"
              :key="line"
            >
              {{ line }}
            </div>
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
                @click="link(r)"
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
        <!-- moves the job to the trash (restorable for 30 days); the workspace does the delete, so
             it can leave the page without its own socket reporting the job as gone -->
        <q-btn
          flat
          no-caps
          color="negative"
          icon="delete_outline"
          :label="t('jobs.trash.moveToTrash')"
          data-edit
          data-testid="job-move-to-trash"
          @click="askTrash"
        />
        <q-space />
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
    <StockwireVenueQuestion
      v-model="questionOpen"
      :question="question"
      @answered="onVenueAnswered"
    />
  </q-dialog>
</template>

<script setup>
import AsyncBtn from '@/components/AsyncBtn.vue';
import { apiErrorText } from '@/utils/errors';
import { computed, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { api } from '@/boot/api';
import DateTimePicker from '@/components/DateTimePicker.vue';
import DatePicker from '@/components/DatePicker.vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import MarkdownEditorDialog from '@/components/MarkdownEditorDialog.vue';
import StockwireVenueQuestion from '@/components/StockwireVenueQuestion.vue';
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
const emit = defineEmits(['update:modelValue', 'saved', 'trash']);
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
  company_name: '',
  location_in_venue: '',
  netbox_enabled: false,
});
// Once linked, stockwire-rental owns the dates, customer, location and venue (api
// stockwire/job_sync.py): those inputs are read-only and are left out of the save, so the API's
// ownership check never sees a changed value from this form.
const linked = computed(() => !!props.job?.stockwire_job_id);
const venueDetails = ref({});
// The venue question (StockwireVenueQuestion) and the link waiting for its answer.
const questionOpen = ref(false);
const question = ref(null);
let pendingLink;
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
const $q = useQuasar();

function askTrash() {
  $q.dialog({
    title: t('jobs.trash.moveToTrash'),
    message: t('jobs.trash.moveConfirm', { title: props.job?.title || '' }),
    cancel: true,
    persistent: true,
    ok: { label: t('jobs.trash.moveToTrash'), color: 'negative', 'data-testid': 'job-trash-move-confirm' },
  }).onOk(() => {
    emit('update:modelValue', false);
    emit('trash');
  });
}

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
      company_name: props.job?.company_name || '',
      location_in_venue: props.job?.location_in_venue || '',
      netbox_enabled: !!props.job?.netbox_enabled,
    });
    venueDetails.value = {};
    if (linked.value && props.job?.venue_id) loadVenueDetails();
    message.value = '';
    netboxMessage.value = '';
    linkOpen.value = false;
    venues.fetchVenues();
  },
);

async function save() {
  try {
    const body = {
      title: form.title,
      event_date: form.event_date || null,
      notes: form.notes,
      netbox_enabled: form.netbox_enabled,
    };
    if (!linked.value) {
      Object.assign(body, {
        start_date: form.start_date || null,
        end_date: form.end_date || null,
        company_name: form.company_name,
        location_in_venue: form.location_in_venue,
      });
    }
    await api.patch(`/jobs/${props.jobId}`, body);
    if (!linked.value && (form.venue_id || null) !== (props.job?.venue_id || null)) {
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

// `existing` is a rental job row from the search, or null to create a new rental job.
// When the job's venue is about to go to Stockwire (a new rental job, or a rental job without a
// venue) and that venue is not linked to a rental venue yet, ask first: the answer is remembered,
// so only the first job at a venue asks.
async function link(existing) {
  message.value = '';
  error.value = false;
  const venueId = props.job?.venue_id;
  if (venueId && (!existing || !existing.venue_id)) {
    let match = null;
    try {
      match = await stockwire.matchVenue(venueId);
    } catch {
      match = null; // Stockwire unreachable: the link call below reports it
    }
    if (match && !match.stockwire_venue_id) {
      pendingLink = existing;
      const venue = venues.venues.find((v) => v.id === venueId);
      question.value = {
        direction: 'toStockwire',
        venueId,
        name: venue?.name || props.job?.venue_name || '',
        options: match.matches || [],
      };
      questionOpen.value = true;
      return;
    }
  }
  await doLink(existing);
}

async function doLink(existing) {
  busy.value = true;
  try {
    const { data } = await api.post(`/stockwire/jobs/${props.jobId}/link`, {
      stockwire_job_id: existing ? String(existing.id) : null,
    });
    message.value = t('stockwire.linked', { id: data.stockwire_job_id });
    linkOpen.value = false;
    emit('saved');
    if (data.venue_question) askFromStockwire(data.venue_question);
  } catch (err) {
    error.value = true;
    message.value = failure(err);
  } finally {
    busy.value = false;
  }
}

function askFromStockwire(q) {
  question.value = {
    direction: 'fromStockwire',
    jobId: props.jobId,
    name: q.name,
    options: q.candidates || [],
  };
  questionOpen.value = true;
}

async function onVenueAnswered() {
  if (question.value?.direction === 'toStockwire') {
    await doLink(pendingLink);
    pendingLink = undefined;
  } else {
    emit('saved');
  }
}

async function loadVenueDetails() {
  try {
    venueDetails.value = await stockwire.jobVenueDetails(props.jobId);
  } catch {
    venueDetails.value = {};
  }
}

// Read-only lines for the linked rental venue: address, phone/e-mail, contact person.
const venueDetailLines = computed(() => {
  const d = venueDetails.value || {};
  const place = [d.address, d.city, d.country].filter(Boolean).join(', ');
  return [place, [d.phone, d.email].filter(Boolean).join(' · '), d.contact_person].filter(Boolean);
});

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
