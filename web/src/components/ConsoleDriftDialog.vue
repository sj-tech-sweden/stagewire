<template>
  <q-dialog
    :model-value="modelValue"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <q-card
      style="width: 900px; max-width: 95vw"
      data-testid="sync-drift-dialog"
    >
      <q-card-section>
        <div class="text-h6">
          {{ t('syncUtilities.drift.title', { name: utility?.name || '' }) }}
        </div>
        <div class="text-caption text-grey-7">
          {{ t('syncUtilities.drift.hint') }}
        </div>
      </q-card-section>

      <q-card-section
        v-if="state === 'waiting'"
        class="row items-center q-gutter-sm"
      >
        <q-spinner size="20px" />
        <span>{{ t('syncUtilities.drift.reading') }}</span>
      </q-card-section>

      <q-card-section
        v-else-if="state === 'error'"
        data-testid="sync-drift-error"
        class="text-negative"
      >
        {{ error }}
      </q-card-section>

      <q-card-section
        v-else-if="state === 'done' && !items.length && !unchecked.length"
        data-testid="sync-drift-clean"
      >
        <q-icon
          name="check_circle"
          color="positive"
          class="q-mr-sm"
        />
        {{ t('syncUtilities.drift.clean') }}
      </q-card-section>

      <q-card-section
        v-else-if="state === 'done' && items.length"
        class="q-pa-none"
      >
        <q-markup-table
          flat
          dense
          separator="horizontal"
          data-testid="sync-drift-table"
        >
          <thead>
            <tr>
              <th class="text-left">
                {{ t('syncUtilities.drift.channel') }}
              </th>
              <th class="text-left">
                {{ t('syncUtilities.drift.what') }}
              </th>
              <th class="text-left">
                {{ t('syncUtilities.drift.stagewire') }}
              </th>
              <th class="text-left">
                {{ t('syncUtilities.drift.console') }}
              </th>
              <th class="text-left">
                {{ t('syncUtilities.drift.which') }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(item, index) in items"
              :key="`${item.number}-${item.field}-${index}`"
              data-testid="sync-drift-row"
              :data-field="item.field"
            >
              <td>{{ item.number }}</td>
              <td>{{ t(`syncUtilities.drift.field.${item.field}`) }}</td>
              <td>{{ show(item.stagewire) }}</td>
              <td class="text-weight-medium">
                {{ show(item.console) }}
              </td>
              <td>
                <q-chip
                  v-if="rowState(item).status === 'stagewire' || rowState(item).status === 'console'"
                  dense
                  square
                  icon="check"
                  color="positive"
                  text-color="white"
                  data-testid="sync-drift-resolved"
                  :data-kept="rowState(item).status"
                >
                  {{ t(rowState(item).status === 'stagewire' ? 'syncUtilities.drift.consoleUpdated' : 'syncUtilities.drift.stagewireUpdated') }}
                </q-chip>
                <div
                  v-else-if="canEdit"
                  class="row no-wrap q-gutter-xs items-center"
                >
                  <q-btn
                    dense
                    no-caps
                    outline
                    size="sm"
                    color="primary"
                    :label="t('syncUtilities.drift.useStagewire')"
                    :loading="rowState(item).status === 'busy'"
                    :disable="rowState(item).status === 'busy'"
                    data-testid="sync-drift-use-stagewire"
                    @click="useStagewire(item)"
                  />
                  <q-btn
                    v-if="item.field !== 'patch'"
                    dense
                    no-caps
                    outline
                    size="sm"
                    :label="t('syncUtilities.drift.useConsole')"
                    :disable="rowState(item).status === 'busy'"
                    data-testid="sync-drift-use-console"
                    @click="useConsole(item)"
                  />
                  <q-icon
                    v-else
                    name="info"
                    size="xs"
                    color="grey-6"
                  >
                    <q-tooltip>{{ t('syncUtilities.drift.patchOnlyStagewire') }}</q-tooltip>
                  </q-icon>
                </div>
                <div
                  v-if="rowState(item).status === 'error'"
                  class="text-negative text-caption"
                  style="overflow-wrap: anywhere"
                  data-testid="sync-drift-row-error"
                >
                  {{ rowState(item).error }}
                </div>
              </td>
            </tr>
          </tbody>
        </q-markup-table>
        <div class="text-caption text-grey-7 q-pa-md">
          {{ t('syncUtilities.drift.fixHint') }}
        </div>
      </q-card-section>

      <q-card-section
        v-if="state === 'done' && listName"
        class="text-caption text-grey-7"
        data-testid="sync-drift-compared"
      >
        {{ t('syncUtilities.drift.comparedWith', { name: listName, n: channelCount }) }}
      </q-card-section>

      <q-card-section
        v-if="state === 'done' && unchecked.length"
        class="text-warning"
        data-testid="sync-drift-unchecked"
      >
        <q-icon
          name="help_outline"
          class="q-mr-sm"
        />
        {{ t('syncUtilities.drift.unchecked', { list: uncheckedLabel }) }}
      </q-card-section>

      <q-card-actions align="right">
        <q-btn
          flat
          :label="t('syncUtilities.drift.again')"
          :disable="state === 'waiting'"
          data-testid="sync-drift-again"
          @click="start"
        />
        <q-btn
          v-close-popup
          flat
          color="primary"
          :label="t('syncUtilities.dismiss')"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
// Console drift report (issue #345): asks the connected Link to read names, 48V and patch from the
// console once and lists where they differ from the assigned channel list. Each row can then be
// resolved either way: "Use Stagewire" writes that one field to the console, "Use console" edits
// the channel in Stagewire. Nothing changes until a row is picked. The answer arrives on the Sync utilities socket, which the page forwards to
// `onEvent`; it is matched on the request id so a late answer to an older request is ignored.
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { api } from '@/boot/api';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  utility: { type: Object, default: null },
  // read-only users see the report but not the per-row buttons (the API refuses them anyway)
  canEdit: { type: Boolean, default: true },
});
const emit = defineEmits(['update:modelValue']);
const { t } = useI18n();

// Reading a whole CQ or GLD over Mixing Station takes a few seconds; past this the Link is
// assumed gone (or stuck) and the user is told, instead of a spinner that never ends.
const TIMEOUT_MS = 30000;

const state = ref('idle');
const items = ref([]);
// Values the console did not answer: they were not compared, so they are never shown as matching.
const unchecked = ref([]);
// The list the Link compared with (protocol 33), so a list other than the one on screen is visible.
const listName = ref('');
const channelCount = ref(0);
const uncheckedLabel = computed(() =>
  unchecked.value.map((entry) => `${t('syncUtilities.drift.channel')} ${entry.number} ${t(`syncUtilities.drift.field.${entry.field}`)}`).join(', ')
);
const error = ref('');
// Where the report came from: "use the console" edits this job's channel by its number.
const source = ref({ job_id: '', list_id: '' });
// Per row: '' (open), 'busy', 'stagewire' (console now holds Stagewire's value), 'console'
// (Stagewire now holds the console's value) or 'error'.
const rows = ref({});
let requestId = null;
let timer = null;
// A fast Link can answer before the POST that asked it has returned (the report and the HTTP
// response race), so reports that arrive while waiting without a request id are kept here and
// matched once the id is known.
let early = [];
// Bumped by every start and by closing, so the POST of an older request (closed, or "Check
// again" pressed while it was still asking) cannot take over the current one.
let generation = 0;

function stopTimer() {
  if (timer) clearTimeout(timer);
  timer = null;
}

async function start() {
  if (!props.utility) return;
  const mine = ++generation;
  stopTimer();
  state.value = 'waiting';
  items.value = [];
  unchecked.value = [];
  listName.value = '';
  channelCount.value = 0;
  error.value = '';
  // A row write still pending from the previous report must not mark a row of this one.
  clearFixes();
  rows.value = {};
  requestId = null;
  early = [];
  try {
    const { data } = await api.post(`/sync/utilities/${props.utility.id}/drift`);
    if (mine !== generation || state.value !== 'waiting') return;
    requestId = data.request_id;
    const answered = early.find((payload) => payload.request_id === requestId);
    early = [];
    if (answered) {
      apply(answered);
      return;
    }
    timer = setTimeout(() => {
      if (state.value !== 'waiting') return;
      requestId = null;
      state.value = 'error';
      error.value = t('syncUtilities.drift.timeout');
    }, TIMEOUT_MS);
  } catch (err) {
    if (mine !== generation) return;
    state.value = 'error';
    error.value = err.response?.data?.detail || err.message || t('syncUtilities.error');
  }
}

function onEvent(event) {
  if (event?.type === 'sync.drift.fixed') {
    onFixed(event.payload || {});
    return;
  }
  if (event?.type !== 'sync.drift.report') return;
  const payload = event.payload || {};
  if (!requestId) {
    if (state.value === 'waiting') early.push(payload);
    return;
  }
  if (payload.request_id === requestId) apply(payload);
}

function apply(payload) {
  stopTimer();
  requestId = null;
  if (payload.error) {
    state.value = 'error';
    error.value = payload.error;
    return;
  }
  items.value = Array.isArray(payload.items) ? payload.items : [];
  unchecked.value = Array.isArray(payload.unchecked) ? payload.unchecked : [];
  listName.value = payload.list_name || '';
  channelCount.value = Number(payload.channels) || 0;
  source.value = { job_id: payload.job_id || '', list_id: payload.list_id || '' };
  state.value = 'done';
}

const rowKey = (item) => `${item.number}-${item.field}`;
const rowState = (item) => rows.value[rowKey(item)] || { status: '' };
function setRow(item, status, why = '') {
  rows.value = { ...rows.value, [rowKey(item)]: { status, error: why } };
}

// "Use Stagewire": Link writes this one field to the console and answers with sync.drift.fixed.
// As with the report, a fast answer can beat the POST's response, so answers with an unknown id
// are kept (a few) and matched once the id is known.
const pendingFixes = new Map(); // request id -> { item, timer }
const fixedEarly = new Map(); // request id -> payload

function onFixed(payload) {
  const pending = pendingFixes.get(payload.request_id);
  if (!pending) {
    fixedEarly.set(payload.request_id, payload);
    if (fixedEarly.size > 20) fixedEarly.delete(fixedEarly.keys().next().value);
    return;
  }
  clearTimeout(pending.timer);
  pendingFixes.delete(payload.request_id);
  if (payload.error) setRow(pending.item, 'error', payload.error);
  else setRow(pending.item, 'stagewire');
}

async function useStagewire(item) {
  setRow(item, 'busy');
  try {
    const { data } = await api.post(`/sync/utilities/${props.utility.id}/drift/fix`, {
      number: item.number,
      field: item.field,
    });
    const timer = setTimeout(() => {
      if (!pendingFixes.delete(data.request_id)) return;
      setRow(item, 'error', t('syncUtilities.drift.timeout'));
    }, TIMEOUT_MS);
    pendingFixes.set(data.request_id, { item, timer });
    const early = fixedEarly.get(data.request_id);
    if (early) {
      fixedEarly.delete(data.request_id);
      onFixed(early);
    }
  } catch (err) {
    setRow(item, 'error', err.response?.data?.detail || err.message || t('syncUtilities.error'));
  }
}

// "Use the console": a normal edit of the channel in Stagewire (its own endpoint, revision check
// and realtime events), read fresh so the revision is current. Patch is not offered this way:
// the console only knows its own input socket, and turning that back into a stage box socket in
// Stagewire's patching would be a guess.
async function useConsole(item) {
  const { job_id: jobId, list_id: listId } = source.value;
  if (!jobId || !listId) {
    setRow(item, 'error', t('syncUtilities.drift.noList'));
    return;
  }
  setRow(item, 'busy');
  try {
    const { data: channels } = await api.get(`/jobs/${jobId}/channel-lists/${listId}/channels`);
    const channel = channels.find((candidate) => candidate.channel_number === item.number);
    if (!channel) {
      setRow(item, 'error', t('syncUtilities.drift.noChannel', { n: item.number }));
      return;
    }
    const change =
      item.field === 'name' ? { source_label: String(item.console) } : { phantom_power: !!item.console };
    await api.patch(`/jobs/${jobId}/channels/${channel.id}`, {
      ...change,
      expected_revision: channel.revision,
    });
    setRow(item, 'console');
  } catch (err) {
    setRow(item, 'error', err.response?.data?.detail || err.message || t('syncUtilities.error'));
  }
}

function clearFixes() {
  for (const { timer } of pendingFixes.values()) clearTimeout(timer);
  pendingFixes.clear();
  fixedEarly.clear();
}

function show(value) {
  if (value === true) return t('syncUtilities.drift.on');
  if (value === false) return t('syncUtilities.drift.off');
  return value === '' || value == null ? '—' : String(value);
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) start();
    else {
      generation += 1;
      stopTimer();
      clearFixes();
      requestId = null;
      state.value = 'idle';
    }
  },
);

onBeforeUnmount(() => {
  stopTimer();
  clearFixes();
});

defineExpose({ onEvent });
</script>
