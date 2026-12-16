<template>
  <!-- Shure receiver LAN discovery (issue #198, phase 3). Shared by the Audio > Shure
       settings and the Add-receiver dialog. The settings dialog knows the utility; the
       channel dialog knows the job/list, so "one-click add" only appears where both a
       discovered device and a job scope are available. -->
  <div
    class="q-mb-sm"
    data-testid="shure-discovery-panel"
  >
    <div class="row items-center q-gutter-sm q-mb-xs">
      <div class="text-subtitle2">
        {{ t('shure.discoveryTitle') }}
      </div>
      <q-space />
      <q-btn
        flat
        dense
        no-caps
        icon="search"
        :label="discovery.scanning ? t('shure.scanning') : t('shure.scanNetwork')"
        :loading="discovery.scanning"
        :disable="!canEdit || !effectiveUtilityId || discovery.scanning"
        data-testid="shure-discovery-scan"
        @click="scan"
      />
    </div>

    <q-select
      v-if="!utilityId"
      v-model="selectedUtilityId"
      :options="utilityOptions"
      emit-value
      map-options
      outlined
      dense
      :label="t('shure.discoveryUtility')"
      data-testid="shure-discovery-utility"
      class="q-mb-sm"
    />

    <div class="text-caption text-grey-7 q-mb-xs">
      {{ t('shure.discoveryHint') }}
    </div>

    <q-list
      v-if="rows.length"
      separator
      data-testid="shure-discovery-results"
    >
      <q-item
        v-for="device in rows"
        :key="device.identifier"
        :data-testid="`shure-discovery-${device.identifier}`"
      >
        <q-item-section>
          <q-item-label>{{ device.model || device.identifier }}</q-item-label>
          <q-item-label caption>
            {{ device.ip || device.identifier }}
            <template v-if="device.rf_band">
              · {{ device.rf_band }}
            </template>
            <template v-if="device.firmware">
              · {{ device.firmware }}
            </template>
            <template v-if="device.channel_count">
              · {{ device.channel_count }} ch
            </template>
          </q-item-label>
        </q-item-section>
        <q-item-section side>
          <q-chip
            v-if="device.alreadyAdded"
            dense
            outline
            color="positive"
            text-color="positive"
            :data-testid="`shure-discovery-added-${device.identifier}`"
          >
            {{ t('shure.discoveryAlreadyAdded') }}
          </q-chip>
          <q-btn
            v-else-if="canAdd"
            flat
            dense
            no-caps
            color="primary"
            icon="add"
            :label="t('shure.discoveryAdd')"
            :loading="adding === device.identifier"
            :data-testid="`shure-discovery-add-${device.identifier}`"
            @click="addDevice(device)"
          />
        </q-item-section>
      </q-item>
    </q-list>
    <div
      v-else-if="discovery.scanning"
      class="text-caption text-grey-7"
      data-testid="shure-discovery-scanning"
    >
      {{ t('shure.scanning') }}
    </div>
    <div
      v-else-if="discovery.error"
      class="text-caption text-negative"
      data-testid="shure-discovery-error"
    >
      {{ discovery.error }}
    </div>
    <div
      v-else
      class="text-caption text-grey-7"
      data-testid="shure-discovery-none"
    >
      {{ t('shure.discoveryNone') }}
      <template v-if="!canAdd">
        {{ t('shure.discoveryAddHint') }}
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { useSyncUtilitiesSocket } from '@/composables/useSyncUtilitiesSocket';
import { useShureDiscoveryStore } from '@/stores/shureDiscovery';
import { useAuthStore } from '@/stores/auth';

const props = defineProps({
  // Known in the utility settings dialog; resolved from /sync/utilities elsewhere.
  utilityId: { type: String, default: '' },
  // Receiver creation is strictly job + channel-list scoped.
  jobId: { type: String, default: '' },
  listId: { type: String, default: '' },
  // Existing receivers (from /shure-routing) drive the "already added" marker.
  receivers: { type: Array, default: () => [] },
});
const emit = defineEmits(['added']);
const { t } = useI18n();
const $q = useQuasar();
const discovery = useShureDiscoveryStore();

const utilities = ref([]);
const selectedUtilityId = ref('');
const adding = ref('');
const utilityOptions = computed(() =>
  utilities.value.map((u) => ({
    label: u.connected ? `${u.name} ●` : `${u.name} ○`,
    value: u.id,
  }))
);
// A scan sends a discovery request through the Link: editors only (the API refuses others).
const auth = useAuthStore();
const canEdit = computed(() => ['admin', 'manager'].includes(auth.user?.role));
const effectiveUtilityId = computed(() => props.utilityId || selectedUtilityId.value);
const canAdd = computed(() => !!props.jobId && !!props.listId);

const rows = computed(() =>
  (discovery.devices || []).map((device) => {
    const identifier = device.identifier || device.ip || device.model || 'unknown';
    return {
      ...device,
      identifier,
      alreadyAdded: !!device.ip && props.receivers.some((r) => r.ip && r.ip === device.ip),
    };
  })
);

// There is no stored-results GET for Shure discovery: the observer socket is the only
// source. Connect it explicitly (useSyncUtilitiesSocket does not auto-connect).
const observer = useSyncUtilitiesSocket((event) => discovery.applyEvent(event));
onMounted(async () => {
  observer.connect();
  if (props.utilityId) return;
  try {
    const { data } = await api.get('/sync/utilities');
    utilities.value = data || [];
    const firstConnected = utilities.value.find((u) => u.connected);
    selectedUtilityId.value = String((firstConnected || utilities.value[0])?.id || '');
  } catch {
    /* no utilities registered yet: the scan button stays disabled */
  }
});
// A settings dialog opened for another utility should not keep the old selection.
watch(() => props.utilityId, (id) => {
  if (id) selectedUtilityId.value = '';
});

function scan() {
  if (!effectiveUtilityId.value) return;
  discovery.scan(effectiveUtilityId.value);
}

async function addDevice(device) {
  if (!canAdd.value) return;
  adding.value = device.identifier;
  const body = {
    name: [device.model, device.ip].filter(Boolean).join(' ') || 'Shure receiver',
    model: String(device.model || '').trim(),
    ip: String(device.ip || device.identifier || '').trim(),
    rf_band: String(device.rf_band || '').trim(),
    channel_count: Number(device.channel_count) || 2,
    dante: false,
    encryption: false,
  };
  try {
    const { data } = await api.post(
      `/jobs/${props.jobId}/graph/lists/${props.listId}/shure/receivers`,
      body,
    );
    emit('added', {
      device_id: String(data.id),
      name: body.name,
      model: body.model,
      ip: body.ip,
      channel_count: body.channel_count,
    });
    $q.notify({ type: 'positive', message: t('shure.discoveryAdded') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err, t('shure.addFailed')) });
  } finally {
    adding.value = '';
  }
}
</script>
