<template>
  <!-- The RDM patch check (Link protocol 35). Devices are tied to fixtures ONLY by exact
       universe/address, so nothing here is a guess: a device somewhere else is listed as "not in
       the patch" and the operator decides if it is a fixture set wrong. "No RDM answer" is grey:
       many fixtures have no RDM or have it switched off.
       A device that is not on a fixture's address can be set to one (protocol 36): the operator
       picks the fixture and confirms (LightingRdmSetDialog), one device at a time. -->
  <div data-testid="lighting-rdm">
    <div class="text-subtitle2 q-mb-xs">
      {{ t('lightingRdm.title') }}
    </div>
    <div
      class="text-caption text-grey-7 q-mb-sm"
      data-testid="lighting-rdm-summary"
    >
      {{ summary }}
    </div>
    <div
      v-for="warning in report.warnings || []"
      :key="warning"
      class="text-caption text-warning q-mb-xs"
    >
      {{ warning }}
    </div>
    <div
      v-if="report.error"
      class="text-caption text-negative q-mb-xs"
    >
      {{ report.error }}
    </div>
    <div
      v-if="setPending"
      class="row items-center q-gutter-x-sm text-caption q-mb-xs"
      data-testid="lighting-rdm-set-pending"
    >
      <q-spinner size="14px" />
      <span>{{ t('lightingRdm.set.running', { label: setPending.label, to: `${universeOf(setPending)}/${setPending.address}` }) }}</span>
    </div>
    <q-banner
      v-else-if="setResult"
      dense
      rounded
      class="q-mb-sm"
      :class="setResult.ok ? 'bg-positive text-white' : 'bg-warning text-black'"
      data-testid="lighting-rdm-set-result"
    >
      {{ resultText }}
    </q-banner>
    <q-list
      bordered
      separator
      class="q-mb-md"
    >
      <q-item
        v-for="uni in report.universes || []"
        :key="uni.number"
        class="column"
        :data-testid="`lighting-rdm-universe-${uni.number}`"
      >
        <div class="row items-center q-gutter-x-sm q-mb-xs">
          <span class="text-weight-bold">U{{ uni.number }}</span>
          <span v-if="uni.name">{{ uni.name }}</span>
          <span class="text-caption text-grey-7">
            {{ portsText(uni) }}
          </span>
        </div>
        <div
          v-for="f in uni.fixtures"
          :key="f.id"
          class="row items-center q-gutter-x-sm text-caption"
          :data-testid="`lighting-rdm-fixture-${f.id}`"
        >
          <q-badge
            :color="FIXTURE_COLOR[f.status] || 'grey-6'"
            :text-color="f.status === 'footprint' || f.status === 'duplicate' ? 'black' : 'white'"
            :label="t(`lightingRdm.fixture.${f.status}`)"
          />
          <span>{{ f.label }} {{ patchLabel(f) }}</span>
          <span
            v-if="f.device"
            class="text-grey-7"
          >
            · {{ deviceText(f.device) }}
          </span>
          <span
            v-if="f.device && rdmHealth(f.device, t).text"
            :class="rdmHealth(f.device, t).alert ? 'text-negative' : 'text-grey-7'"
            :data-testid="`lighting-rdm-health-${f.device.uid}`"
          >
            · {{ rdmHealth(f.device, t).text }}
          </span>
          <span
            v-if="f.status === 'footprint'"
            class="text-warning"
          >
            · {{ t('lightingRdm.footprintText', { patch: f.footprint, device: f.device.footprint }) }}
          </span>
        </div>
        <div
          v-for="d in strayDevices(uni)"
          :key="d.uid"
          class="row items-center q-gutter-x-sm text-caption"
          :data-testid="`lighting-rdm-device-${d.uid}`"
        >
          <q-badge
            :color="DEVICE_COLOR[d.status] || 'grey-6'"
            :text-color="d.status === 'unread' ? 'white' : 'black'"
            :label="t(`lightingRdm.device.${d.status}`)"
          />
          <span>{{ deviceText(d) }}</span>
          <span
            v-if="rdmHealth(d, t).text"
            :class="rdmHealth(d, t).alert ? 'text-negative' : 'text-grey-7'"
            :data-testid="`lighting-rdm-health-${d.uid}`"
          >
            {{ rdmHealth(d, t).text }}
          </span>
          <span v-if="d.address != null">{{ uni.number }}/{{ d.address }}{{ d.last && d.last !== d.address ? `-${d.last}` : '' }}</span>
          <span
            v-if="d.overlaps.length"
            class="text-warning"
          >
            · {{ t('lightingRdm.overlaps', { names: d.overlaps.join(', ') }) }}
          </span>
          <q-btn
            v-if="settable(d)"
            flat
            dense
            no-caps
            size="sm"
            color="primary"
            icon="edit_location_alt"
            :label="t('lightingRdm.set.button')"
            :disable="!!setPending"
            data-edit
            :data-testid="`lighting-rdm-set-${d.uid}`"
            @click="openSet(d, uni)"
          />
        </div>
        <div
          v-if="!uni.fixtures.length && !uni.devices.length"
          class="text-caption text-grey-7"
        >
          {{ t('lightingRdm.empty') }}
        </div>
      </q-item>
    </q-list>
    <LightingRdmSetDialog
      v-model="setOpen"
      :device="setDevice"
      :uni="setUni"
      @confirm="confirmSet"
    />
  </div>
</template>

<script setup>
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import LightingRdmSetDialog from '@/components/LightingRdmSetDialog.vue';
import { useLightingNetworkStore } from '@/stores/lightingNetwork';
import { artnetLabel, patchLabel } from '@/utils/lightingNetwork';
import { rdmHealth } from '@/utils/rdmHealth';

const props = defineProps({
  report: { type: Object, required: true },
  jobId: { type: String, required: true },
});
const { t } = useI18n();
const store = useLightingNetworkStore();

const setOpen = ref(false);
const setDevice = ref(null);
const setUni = ref(null);
const setPending = computed(() => store.rdmSetPendingFor(props.jobId));
const setResult = computed(() => store.rdmSetResultFor(props.jobId));
const base = computed(() => (props.report.artnet_base === 0 ? 0 : 1));
const universeOf = (row) => (row.port_address ?? 0) + base.value;

// Only a device that answered with an address and is not on a fixture's address (or shares one
// with another device), read through a Link this report came from. Editors only (data-edit).
function settable(d) {
  return (
    props.report.utility_id &&
    (d.status === 'unpatched' || d.status === 'duplicate') &&
    d.address != null &&
    !d.error &&
    d.footprint !== 0
  );
}

function openSet(device, uni) {
  setDevice.value = device;
  setUni.value = uni;
  setOpen.value = true;
}

async function confirmSet({ device, fixture }) {
  await store.setRdmAddress(props.jobId, {
    utilityId: props.report.utility_id,
    artnetBase: base.value,
    device,
    fixture,
  });
}

const resultText = computed(() => {
  const r = setResult.value || {};
  const to = r.address != null ? `${universeOf(r)}/${r.address}` : '';
  if (r.ok) {
    return t('lightingRdm.set.done', { label: r.label, from: r.previous ?? '?', to });
  }
  const error = r.error === 'timeout' ? t('lightingRdm.set.timeout') : r.error;
  if (r.read_back != null) {
    return t('lightingRdm.set.mismatch', { label: r.label || r.uid, to, now: r.read_back, error });
  }
  return t('lightingRdm.set.failed', { label: r.label || r.uid, error });
});

// A match is green; a device at the address in another footprint, or two devices on one address,
// is a real finding (amber); "no RDM answer" is only a hint (grey).
const FIXTURE_COLOR = { match: 'positive', footprint: 'warning', duplicate: 'warning', missing: 'grey-6' };
const DEVICE_COLOR = { unpatched: 'warning', duplicate: 'warning', overlap: 'warning', unread: 'grey-6' };

const summary = computed(() => {
  const r = props.report;
  const when = r.checked_at ? new Date(r.checked_at * 1000).toLocaleTimeString() : '';
  const devices = (r.universes || []).reduce((n, u) => n + u.devices.length, 0);
  return t('lightingRdm.summary', { when, link: r.utility_name || '', n: devices });
});

function portsText(uni) {
  const art = uni.artnet_port_address != null ? `Art-Net ${artnetLabel(uni.artnet_port_address)}` : '';
  if (!uni.ports.length) return [art, t('lightingRdm.noPort')].filter(Boolean).join(' · ');
  const ports = uni.ports.map((p) => `${p.node_ip} (${p.devices})`).join(', ');
  return [art, ports].filter(Boolean).join(' · ');
}

function deviceText(d) {
  const name = [d.manufacturer, d.model].filter(Boolean).join(' ') || d.uid;
  const parts = [d.label && d.label !== name ? `${name} "${d.label}"` : name];
  if (d.personality_name) parts.push(d.personality_name);
  else if (d.personality) parts.push(`${t('lightingRdm.mode')} ${d.personality}`);
  if (d.footprint) parts.push(`${d.footprint} ch`);
  return parts.join(' · ');
}

// Devices shown under the fixtures: those not cleanly matched to one (matched ones are shown on
// their fixture's line already).
const strayDevices = (uni) => uni.devices.filter((d) => d.status !== 'matched');
</script>
