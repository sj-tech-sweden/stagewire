<template>
  <q-dialog
    :model-value="modelValue"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <q-card
      style="width: 720px; max-width: 95vw"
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
        v-else-if="state === 'done' && !items.length"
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
        v-else-if="state === 'done'"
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
            </tr>
          </tbody>
        </q-markup-table>
        <div class="text-caption text-grey-7 q-pa-md">
          {{ t('syncUtilities.drift.fixHint') }}
        </div>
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
// console once and lists where they differ from the assigned channel list. Read only: fixing stays
// the explicit "Send". The answer arrives on the Sync utilities socket, which the page forwards to
// `onEvent`; it is matched on the request id so a late answer to an older request is ignored.
import { onBeforeUnmount, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { api } from '@/boot/api';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  utility: { type: Object, default: null },
});
const emit = defineEmits(['update:modelValue']);
const { t } = useI18n();

// Reading a whole CQ or GLD over Mixing Station takes a few seconds; past this the Link is
// assumed gone (or stuck) and the user is told, instead of a spinner that never ends.
const TIMEOUT_MS = 30000;

const state = ref('idle');
const items = ref([]);
const error = ref('');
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
  error.value = '';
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
  state.value = 'done';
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
      requestId = null;
      state.value = 'idle';
    }
  },
);

onBeforeUnmount(stopTimer);

defineExpose({ onEvent });
</script>
