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

    <!-- Optional IP range for the Link to sweep (protocol 27+). Empty = the Link computer's own
         network, the right default; a typed range finds a receiver on another network card or
         subnet, which the UDP broadcast never reaches. Enter starts the scan. -->
    <q-input
      v-model="rangesText"
      outlined
      dense
      clearable
      :label="t('shure.discoveryRanges')"
      :hint="t('shure.discoveryRangesHint')"
      :disable="!canEdit"
      data-testid="shure-discovery-ranges"
      class="q-mb-md"
      @keyup.enter="scan"
    />

    <!-- What is being scanned and how far it has come. An older Link sends no progress
         (total stays 0), so the bar is indeterminate then. -->
    <div
      v-if="discovery.scanning"
      class="q-mb-sm"
      data-testid="shure-discovery-progress"
    >
      <div class="text-caption">
        {{ scanningLabel }}
        <template v-if="discovery.total">
          · {{ t('shure.scanProgress', { scanned: discovery.scanned, total: discovery.total, found: discovery.found }, discovery.total) }}
        </template>
      </div>
      <q-linear-progress
        :value="discovery.total ? discovery.scanned / discovery.total : 0"
        :indeterminate="!discovery.total"
        color="primary"
        rounded
        size="6px"
        class="q-mt-xs"
        data-testid="shure-discovery-progress-bar"
      />
    </div>
    <div
      v-else-if="discovery.scannedAt"
      class="text-caption text-grey-7 q-mb-xs"
      data-testid="shure-discovery-summary"
    >
      {{ summaryLabel }}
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
            data-edit
            :label="t('shure.discoveryAdd')"
            :loading="adding === device.identifier"
            :data-testid="`shure-discovery-add-${device.identifier}`"
            @click="addDevice(device)"
          />
        </q-item-section>
      </q-item>
    </q-list>
    <!-- While scanning, the progress block above says it all. -->
    <div
      v-else-if="!discovery.scanning && discovery.error"
      class="text-caption text-negative"
      data-testid="shure-discovery-error"
    >
      {{ discovery.error === 'timeout' ? t('shure.scanNoAnswer') : discovery.error }}
    </div>
    <div
      v-else-if="!discovery.scanning"
      class="text-caption text-grey-7"
      data-testid="shure-discovery-none"
    >
      {{ t('shure.discoveryNone') }}
      <template v-if="!canAdd">
        {{ t('shure.discoveryAddHint') }}
      </template>
      <template v-else-if="!manual">
        {{ t('shure.manualFormHint') }}
      </template>
    </div>

    <!-- Manual add: for a receiver no scan finds (another network, a firewall, a Link that is
         not on site yet). Only where a receiver can be created (job + list) and only where the
         surrounding dialog has no receiver form of its own (the channel dialog does, so it sets
         manual=false). "Check" scans just that one IP through the Link and fills in what the
         receiver reports; the add itself never needs the Link. -->
    <template v-if="manual && canAdd">
      <q-btn
        flat
        dense
        no-caps
        icon="edit"
        color="primary"
        class="q-mt-sm"
        data-edit
        :label="t('shure.manualAdd')"
        data-testid="shure-manual-toggle"
        @click="manualOpen = !manualOpen"
      />
      <div
        v-if="manualOpen"
        class="q-gutter-sm q-mt-xs"
        data-testid="shure-manual-form"
      >
        <div class="text-caption text-grey-7">
          {{ t('shure.manualHint') }}
        </div>
        <div class="row items-start q-gutter-sm no-wrap">
          <q-input
            v-model="manualForm.ip"
            outlined
            dense
            class="col"
            :label="t('shure.ip')"
            data-testid="shure-manual-ip"
            @keyup.enter="checkManual"
          />
          <q-btn
            outline
            no-caps
            color="primary"
            :label="t('shure.manualCheck')"
            :loading="checking"
            :disable="!canEdit || !effectiveUtilityId || !manualForm.ip.trim() || discovery.scanning"
            data-testid="shure-manual-check"
            @click="checkManual"
          />
        </div>
        <div
          v-if="checkMessage"
          class="text-caption"
          :class="checkFound ? 'text-positive' : 'text-grey-7'"
          data-testid="shure-manual-check-result"
        >
          {{ checkMessage }}
        </div>
        <q-input
          v-model="manualForm.name"
          outlined
          dense
          :label="t('shure.name')"
          data-testid="shure-manual-name"
        />
        <q-input
          v-model="manualForm.model"
          outlined
          dense
          :label="t('shure.model')"
          data-testid="shure-manual-model"
        />
        <q-input
          v-model="manualForm.rf_band"
          outlined
          dense
          :label="t('shure.rfBand')"
          data-testid="shure-manual-band"
        />
        <NumberField
          v-model="manualForm.channel_count"
          live
          nullable
          integer
          :min="1"
          :label="t('shure.channelCount')"
          data-testid="shure-manual-count"
        />
        <div class="row justify-end">
          <q-btn
            color="primary"
            unelevated
            no-caps
            icon="add"
            data-edit
            :label="t('shure.discoveryAdd')"
            :loading="adding === 'manual'"
            data-testid="shure-manual-add"
            @click="addManual"
          />
        </div>
      </div>
    </template>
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
import NumberField from '@/components/NumberField.vue';

const props = defineProps({
  // Known in the utility settings dialog; resolved from /sync/utilities elsewhere.
  utilityId: { type: String, default: '' },
  // Receiver creation is strictly job + channel-list scoped.
  jobId: { type: String, default: '' },
  listId: { type: String, default: '' },
  // Existing receivers (from /shure-routing) drive the "already added" marker.
  receivers: { type: Array, default: () => [] },
  // Show the "Add manually" form. The channel dialog's Add-receiver dialog already IS a manual
  // form, so it turns this off and the panel only points at it.
  manual: { type: Boolean, default: true },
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
const canEdit = computed(() => auth.canEdit);
const effectiveUtilityId = computed(() => props.utilityId || selectedUtilityId.value);
const canAdd = computed(() => !!props.jobId && !!props.listId);

const rangesText = ref(discovery.requested || '');
const scanningLabel = computed(() => {
  const ranges = discovery.ranges.length ? discovery.ranges.join(', ') : discovery.requested;
  return ranges ? t('shure.scanningRanges', { ranges }) : t('shure.scanningOwnNetwork');
});
// An old Link (no `total`) only broadcast; say so, so "nothing found" is not read as
// "nothing on that range".
const summaryLabel = computed(() =>
  discovery.total
    ? t('shure.scanDone', { ranges: discovery.ranges.join(', '), total: discovery.total }, discovery.total)
    : t('shure.scanDoneBroadcast'),
);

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
  if (!effectiveUtilityId.value || !canEdit.value || discovery.scanning) return;
  discovery.scan(effectiveUtilityId.value, rangesText.value || '');
}

const manualOpen = ref(false);
const emptyManual = () => ({ ip: '', name: '', model: '', rf_band: '', channel_count: 2 });
const manualForm = ref(emptyManual());
// The IP a "Check" is waiting on; its result arrives as a normal discovery result.
const checkingIp = ref('');
const checking = computed(() => !!checkingIp.value && discovery.scanning);
const checkMessage = ref('');
const checkFound = ref(false);

function checkManual() {
  const ip = manualForm.value.ip.trim();
  if (!ip || !effectiveUtilityId.value || !canEdit.value || discovery.scanning) return;
  checkingIp.value = ip;
  checkMessage.value = '';
  // Scanning exactly this IP also lists it in the results with its one-tap Add.
  rangesText.value = ip;
  discovery.scan(effectiveUtilityId.value, ip);
}

// When the checked IP answers, fill in what the receiver reported without overwriting what the
// operator already typed.
watch(
  () => discovery.scanning,
  (scanning) => {
    if (scanning || !checkingIp.value) return;
    const ip = checkingIp.value;
    checkingIp.value = '';
    const device = (discovery.devices || []).find((d) => (d.ip || d.identifier) === ip);
    checkFound.value = !!device;
    if (!device) {
      checkMessage.value = discovery.error && discovery.error !== 'timeout'
        ? discovery.error
        : t('shure.manualCheckNotFound', { ip });
      return;
    }
    checkMessage.value = t('shure.manualCheckFound', { model: device.model || '?', ip });
    const form = manualForm.value;
    if (!form.model && device.model) form.model = String(device.model);
    if (!form.rf_band && device.rf_band) form.rf_band = String(device.rf_band);
    if (device.channel_count) form.channel_count = Number(device.channel_count);
  },
);

async function addManual() {
  const ip = manualForm.value.ip.trim();
  if (!ip) {
    $q.notify({ type: 'warning', message: t('shure.manualIpRequired') });
    return;
  }
  const model = manualForm.value.model.trim();
  const ok = await createReceiver(
    {
      name: manualForm.value.name.trim() || [model, ip].filter(Boolean).join(' '),
      model,
      ip,
      rf_band: manualForm.value.rf_band.trim(),
      channel_count: Number(manualForm.value.channel_count) || 2,
      dante: false,
      encryption: false,
    },
    'manual',
  );
  if (ok) {
    manualForm.value = emptyManual();
    checkMessage.value = '';
    manualOpen.value = false;
  }
}

function addDevice(device) {
  return createReceiver(
    {
      name: [device.model, device.ip].filter(Boolean).join(' ') || 'Shure receiver',
      model: String(device.model || '').trim(),
      ip: String(device.ip || device.identifier || '').trim(),
      rf_band: String(device.rf_band || '').trim(),
      channel_count: Number(device.channel_count) || 2,
      dante: false,
      encryption: false,
    },
    device.identifier,
  );
}

// Shared by the one-tap add of a scan result and the manual form: both create the same
// job + list scoped receiver row and tell the parent, so it can select it.
async function createReceiver(body, busyKey) {
  if (!canAdd.value) return false;
  adding.value = busyKey;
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
    $q.notify({
      type: 'positive',
      message: busyKey === 'manual' ? t('shure.receiverAdded') : t('shure.discoveryAdded'),
    });
    return true;
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err, t('shure.addFailed')) });
    return false;
  } finally {
    adding.value = '';
  }
}
</script>
