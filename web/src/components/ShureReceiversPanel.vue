<template>
  <!-- Read-only Shure receiver status (issue #198, phase 4). Everything shown here comes from
       Link's transient `shure.status` job-room report; the only write is an explicit snapshot
       into attributes.shure.observed. The manually entered wireless_* planning fields on
       channels are never touched. -->
  <q-card
    flat
    bordered
    data-testid="shure-receivers-panel"
  >
    <q-card-section>
      <div class="text-subtitle1">
        {{ t('shure.receiversTitle') }}
      </div>
      <div class="text-caption text-grey-7">
        {{ t('shure.receiversHint') }}
      </div>
      <!-- Per-list default CHAN_NAME mode (issue #198, phase 7). Wireless channels inherit it
           unless they explicitly override it in the channel editor. -->
      <div
        v-if="listId"
        class="q-mt-sm"
        data-testid="shure-list-default"
      >
        <q-select
          v-model="listDefaultMode"
          :options="listModeOptions"
          emit-value
          map-options
          dense
          outlined
          :label="t('shure.defaultNameMode')"
          :hint="t('shure.defaultNameModeHint')"
          data-testid="shure-list-default-select"
          @update:model-value="saveListDefault"
        />
      </div>
    </q-card-section>

    <q-card-section
      v-if="!receivers.length"
      class="text-caption text-grey-7"
      data-testid="shure-receivers-empty"
    >
      {{ t('shure.receiversEmpty') }}
    </q-card-section>
    <q-card-section
      v-else-if="!status"
      class="text-caption text-grey-7"
      data-testid="shure-receivers-waiting"
    >
      {{ t('shure.receiversWaiting') }}
    </q-card-section>

    <q-list
      v-else
      separator
    >
      <q-expansion-item
        v-for="device in receivers"
        :key="device.id"
        v-model="expanded[device.id]"
        dense
        dense-toggle
        :data-testid="`shure-receiver-${device.id}`"
      >
        <template #header>
          <q-item-section>
            <q-item-label>{{ device.name }}</q-item-label>
            <q-item-label caption>
              {{ configuredModel(device) }}
              <template v-if="configuredBand(device)">
                · {{ configuredBand(device) }}
              </template>
            </q-item-label>
          </q-item-section>
          <q-item-section side>
            <EcStatusChip
              v-if="liveFor(device.id)"
              :tone="liveFor(device.id).reachable ? 'success' : 'danger'"
              :data-testid="`shure-receiver-live-${device.id}`"
            >
              {{ liveFor(device.id).reachable ? t('shure.reachable') : t('shure.offline') }}
            </EcStatusChip>
            <q-chip
              v-else
              dense
              outline
              class="text-grey-7"
            >
              {{ t('shure.noLiveReading') }}
            </q-chip>
          </q-item-section>
        </template>

        <div class="q-pa-sm">
          <!-- Persisted snapshot, if the operator saved one earlier. -->
          <div
            v-if="observed(device).observed_at"
            class="text-caption text-grey-7 q-mb-sm"
            :data-testid="`shure-receiver-observed-${device.id}`"
          >
            {{ t('shure.lastSaved', { time: formatTime(observed(device).observed_at) }) }}
            <template v-if="observed(device).channels?.length">
              · {{ observed(device).channels.length }} {{ t('shure.channelsRead') }}
            </template>
          </div>

          <template v-if="liveFor(device.id)">
            <div class="text-caption text-grey-7 q-mb-xs">
              {{ liveFor(device.id).firmware || liveFor(device.id).model || '' }}
              <template v-if="liveFor(device.id).ip">
                · {{ liveFor(device.id).ip }}
              </template>
              <template v-if="liveFor(device.id).error">
                · {{ liveFor(device.id).error }}
              </template>
            </div>

            <!-- Desktop: compact table. Phones: same rows as a stacked list (§10). -->
            <q-markup-table
              v-if="$q.screen.gt.sm"
              flat
              dense
              wrap-cells
            >
              <thead>
                <tr>
                  <th class="text-left">
                    {{ t('shure.colSlot') }}
                  </th>
                  <th class="text-left">
                    {{ t('shure.colFrequency') }}
                  </th>
                  <th class="text-left">
                    {{ t('shure.colGroup') }}
                  </th>
                  <th class="text-left">
                    {{ t('shure.colChannel') }}
                  </th>
                  <th class="text-left">
                    {{ t('shure.colRf') }}
                  </th>
                  <th class="text-left">
                    {{ t('shure.colAudio') }}
                  </th>
                  <th class="text-left">
                    {{ t('shure.colChanName') }}
                  </th>
                  <th class="text-left">
                    {{ t('shure.colFlags') }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="channel in liveFor(device.id).channels"
                  :key="channel.channel"
                  :data-testid="`shure-channel-${device.id}-${channel.channel}`"
                >
                  <td>{{ channel.channel }}</td>
                  <td>{{ formatFrequency(channel.frequency_mhz) }}</td>
                  <td>{{ channel.group || '—' }}</td>
                  <td>{{ channel.channel_number || '—' }}</td>
                  <td>{{ formatLevel(channel.rf_lvl) }}</td>
                  <td>{{ formatLevel(channel.audio_lvl) }}</td>
                  <td>{{ channel.chan_name || '—' }}</td>
                  <td>{{ flags(channel) || '—' }}</td>
                </tr>
              </tbody>
            </q-markup-table>
            <q-list
              v-else
              separator
            >
              <q-item
                v-for="channel in liveFor(device.id).channels"
                :key="channel.channel"
                :data-testid="`shure-channel-${device.id}-${channel.channel}`"
              >
                <q-item-section>
                  <q-item-label>
                    {{ t('shure.slotN', { n: channel.channel }) }} ·
                    {{ formatFrequency(channel.frequency_mhz) }}
                  </q-item-label>
                  <q-item-label caption>
                    {{ t('shure.colGroup') }} {{ channel.group || '—' }} ·
                    {{ t('shure.colChannel') }} {{ channel.channel_number || '—' }} ·
                    {{ t('shure.colRf') }} {{ formatLevel(channel.rf_lvl) }} ·
                    {{ t('shure.colAudio') }} {{ formatLevel(channel.audio_lvl) }}
                  </q-item-label>
                  <q-item-label caption>
                    {{ channel.chan_name || '—' }}
                    <template v-if="flags(channel)">
                      · {{ flags(channel) }}
                    </template>
                  </q-item-label>
                </q-item-section>
              </q-item>
            </q-list>

            <q-btn
              flat
              dense
              no-caps
              icon="save"
              data-edit
              :label="t('shure.saveReading')"
              :loading="saving === device.id"
              :data-testid="`shure-receiver-save-${device.id}`"
              class="q-mt-sm"
              @click="saveReading(device)"
            />
          </template>
          <div
            v-else
            class="text-caption text-grey-7"
          >
            {{ t('shure.readingNone') }}
          </div>
        </div>
      </q-expansion-item>
    </q-list>
  </q-card>
</template>

<script setup>
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import { computed, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { shureObservedSnapshot } from '@/utils/shureStatus';
import { useGraphStore } from '@/stores/graph';
import { useShureStatusStore } from '@/stores/shureStatus';

const props = defineProps({
  jobId: { type: String, required: true },
  // The channel list this panel is shown for (Sound view). Used for per-list defaults.
  listId: { type: String, default: '' },
});
const { t } = useI18n();
const $q = useQuasar();
const graph = useGraphStore();
const shureStatus = useShureStatusStore();

const expanded = reactive({});
const saving = ref('');
const receivers = computed(() =>
  (graph.devices || []).filter((device) => device.kind === 'wireless_receiver'),
);
const status = computed(() => shureStatus.forJob(props.jobId));

// Per-list default CHAN_NAME mode. Written straight to the channel_list GraphDevice through
// the generic (versioned) PATCH, which publishes graph.device.upsert and re-pushes
// shure.assignment (§11). Channels with no explicit mode inherit this value.
const listModeOptions = computed(() => [
  { value: 'disabled', label: t('shure.nameModeDisabled') },
  { value: 'static_patch', label: t('shure.nameModeStatic') },
  { value: 'dynamic_performer', label: t('shure.nameModeDynamic') },
]);
const listDefaultMode = ref('disabled');
watch(
  () => [props.listId, graph.devices],
  () => {
    const node = (graph.devices || []).find((device) => device.id === props.listId);
    const value = node?.attributes?.shure_default_name_mode;
    listDefaultMode.value = ['disabled', 'static_patch', 'dynamic_performer'].includes(value)
      ? value
      : 'disabled';
  },
  { immediate: true },
);
async function saveListDefault(value) {
  if (!props.listId) return;
  try {
    await graph.updateDevice(props.jobId, props.listId, {
      attributes: { shure_default_name_mode: value },
    });
    $q.notify({ type: 'positive', message: t('shure.defaultSaved') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err, t('shure.defaultFailed')) });
  }
}

// New receivers default to expanded: the point of the panel is to see the live reading
// without an extra tap. Keep any collapse the operator chose for existing rows.
watch(
  receivers,
  (rows) => {
    for (const device of rows) {
      if (expanded[device.id] === undefined) expanded[device.id] = true;
    }
  },
  { immediate: true },
);

function liveFor(id) {
  return status.value?.receivers.find((receiver) => receiver.device_id === String(id)) || null;
}
function shureAttrs(device) {
  const raw = device?.attributes?.shure;
  return raw && typeof raw === 'object' ? raw : {};
}
function configuredModel(device) {
  return String(shureAttrs(device).model || '');
}
function configuredBand(device) {
  return String(shureAttrs(device).rf_band || '');
}
function observed(device) {
  const raw = shureAttrs(device).observed;
  return raw && typeof raw === 'object' ? raw : {};
}
function formatFrequency(value) {
  return value === null || value === undefined ? '—' : `${Number(value).toFixed(3)} MHz`;
}
function formatLevel(value) {
  return value === null || value === undefined ? '—' : String(value);
}
function formatTime(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
}
function flags(channel) {
  const out = [];
  if (channel.encryption) out.push(t('shure.encryption'));
  if (channel.dante) out.push(t('shure.dante'));
  return out.join(' · ');
}

// Persist the reading the operator is currently looking at. `graph.device.upsert` from the
// server updates the store, so the "Last saved" line appears without a manual refetch (§11).
async function saveReading(device) {
  const live = liveFor(device.id);
  if (!live) return;
  saving.value = String(device.id);
  try {
    await api.post(
      `/jobs/${props.jobId}/graph/devices/${device.id}/shure-observed`,
      shureObservedSnapshot(live),
    );
    $q.notify({ type: 'positive', message: t('shure.readingSaved') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err, t('shure.readingFailed')) });
  } finally {
    saving.value = '';
  }
}
</script>
