<template>
  <!-- The read-only lighting network check (Link protocol 34). Link listens to the venue's
       lighting network for a few seconds (one ArtPoll for the Art-Net nodes, Art-Net and sACN
       DMX) and the API compares that with this job's universes and fixture patch. The report is
       realtime only (lighting.network.result in the job room), so everyone on the job sees it. -->
  <div data-testid="lighting-network">
    <div class="row items-center q-mt-xl q-mb-sm q-gutter-sm">
      <div class="text-subtitle1 col">
        {{ t('lightingNetwork.title') }}
      </div>
    </div>
    <div class="text-caption text-grey-7 q-mb-sm">
      {{ t('lightingNetwork.hint') }}
    </div>

    <div class="row items-start q-col-gutter-sm q-mb-sm">
      <q-select
        v-model="utilityId"
        class="col-12 col-sm-4"
        :options="utilityOptions"
        emit-value
        map-options
        outlined
        dense
        :label="t('lightingNetwork.utility')"
        data-testid="lighting-network-utility"
      />
      <q-select
        v-model="artnetBase"
        class="col-12 col-sm-4"
        :options="baseOptions"
        emit-value
        map-options
        outlined
        dense
        :label="t('lightingNetwork.numbering')"
        data-testid="lighting-network-base"
      />
      <div class="col-12 col-sm-auto">
        <q-btn
          color="primary"
          no-caps
          unelevated
          icon="wifi_tethering"
          data-edit
          :label="checking ? t('lightingNetwork.checking') : t('lightingNetwork.check')"
          :loading="checking"
          :disable="!canEdit || !utilityId || checking"
          data-testid="lighting-network-check"
          @click="check"
        />
      </div>
    </div>

    <div
      v-if="error"
      class="text-caption text-negative q-mb-sm"
      data-testid="lighting-network-error"
    >
      {{ error === 'timeout' ? t('lightingNetwork.noAnswer') : error }}
    </div>

    <template v-if="report">
      <div
        class="text-caption text-grey-7 q-mb-sm"
        data-testid="lighting-network-summary"
      >
        {{ summary }}
      </div>
      <div
        v-for="warning in report.warnings || []"
        :key="warning"
        class="text-caption text-warning q-mb-xs"
        data-testid="lighting-network-warning"
      >
        {{ warning }}
      </div>
      <div
        v-if="report.error"
        class="text-caption text-negative q-mb-xs"
      >
        {{ report.error }}
      </div>

      <q-list
        bordered
        separator
        class="q-mb-md"
      >
        <q-item
          v-for="uni in report.universes || []"
          :key="uni.number"
          :data-testid="`lighting-network-universe-${uni.number}`"
        >
          <q-item-section>
            <q-item-label class="row items-center q-gutter-x-sm">
              <span class="text-weight-bold">U{{ uni.number }}</span>
              <span v-if="uni.name">{{ uni.name }}</span>
              <q-chip
                dense
                square
                :color="STATUS_COLOR[uni.status] || 'grey-6'"
                text-color="white"
                :data-testid="`lighting-network-status-${uni.number}`"
              >
                {{ t(`lightingNetwork.status.${uni.status}`) }}
              </q-chip>
              <span
                v-if="uni.artnet_port_address != null"
                class="text-caption text-grey-7"
              >
                Art-Net {{ artnetLabel(uni.artnet_port_address) }}
              </span>
            </q-item-label>
            <q-item-label
              caption
              class="q-mt-xs"
            >
              {{ statusText(uni) }}
            </q-item-label>
            <q-item-label
              v-for="(source, i) in uni.sources"
              :key="`s${i}`"
              caption
            >
              {{ t('lightingNetwork.from') }} {{ sourceLabel(source) }}
            </q-item-label>
            <q-item-label
              v-if="uni.nodes.length"
              caption
            >
              {{ t('lightingNetwork.outputs') }}
              {{ uni.nodes.map((n) => `${n.name} ${t('lightingNetwork.port')} ${n.port}`).join(', ') }}
            </q-item-label>
            <q-item-label
              v-if="notes(uni).beyond.length"
              caption
              class="text-warning"
              :data-testid="`lighting-network-beyond-${uni.number}`"
            >
              {{ t('lightingNetwork.beyond', { slots: uni.slots }) }}
              {{ notes(uni).beyond.map((f) => `${f.label} ${patchLabel(f)}`).join(', ') }}
            </q-item-label>
            <q-item-label
              v-if="notes(uni).quiet.length"
              caption
              :data-testid="`lighting-network-quiet-${uni.number}`"
            >
              {{ t('lightingNetwork.quiet') }}
              {{ notes(uni).quiet.map((f) => `${f.label} ${patchLabel(f)}`).join(', ') }}
            </q-item-label>
          </q-item-section>
        </q-item>
        <q-item v-if="!(report.universes || []).length">
          <q-item-section class="text-grey-6">
            {{ t('lightingNetwork.noUniverses') }}
          </q-item-section>
        </q-item>
      </q-list>

      <div
        v-if="(report.unplanned || []).length"
        class="q-mb-md"
        data-testid="lighting-network-unplanned"
      >
        <div class="text-subtitle2">
          {{ t('lightingNetwork.unplanned') }}
        </div>
        <div
          v-for="uni in report.unplanned"
          :key="`${uni.protocol}${uni.number}`"
          class="text-caption"
        >
          U{{ uni.number }} ·
          {{ uni.protocol === 'sacn' ? 'sACN' : `Art-Net ${artnetLabel(uni.port_address)}` }} ·
          {{ (uni.sources || []).map((s) => sourceLabel({ ...s, protocol: uni.protocol })).join('; ') }}
        </div>
      </div>

      <div data-testid="lighting-network-nodes">
        <div class="text-subtitle2">
          {{ t('lightingNetwork.nodes', { n: (report.nodes || []).length }) }}
        </div>
        <div
          v-if="!(report.nodes || []).length"
          class="text-caption text-grey-7"
        >
          {{ t('lightingNetwork.noNodes') }}
        </div>
        <div
          v-for="node in report.nodes || []"
          :key="node.ip"
          class="text-caption"
          :data-testid="`lighting-network-node-${node.ip}`"
        >
          <span class="text-weight-medium">{{ node.short_name || node.long_name || node.ip }}</span>
          · {{ node.ip }}
          <template v-if="outputs(node).length">
            · {{ outputs(node).join(', ') }}
          </template>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { api } from '@/boot/api';
import { useAuthStore } from '@/stores/auth';
import { useLightingNetworkStore } from '@/stores/lightingNetwork';
import {
  STATUS_COLOR,
  artnetLabel,
  fixtureNotes,
  patchLabel,
  sourceLabel,
} from '@/utils/lightingNetwork';

const props = defineProps({
  jobId: { type: String, required: true },
});
const { t } = useI18n();
const auth = useAuthStore();
const store = useLightingNetworkStore();
// Asking makes a venue laptop act on the network: editors only (the API refuses viewers too).
const canEdit = computed(() => auth.canEdit);

const utilities = ref([]);
const utilityId = ref('');
// 1: Art-Net 0 is Universe 1 (grandMA3 and most consoles). 0: Art-Net 1 is Universe 1.
const artnetBase = ref(1);
const baseOptions = computed(() => [
  { label: t('lightingNetwork.base1'), value: 1 },
  { label: t('lightingNetwork.base0'), value: 0 },
]);
const utilityOptions = computed(() =>
  utilities.value.map((u) => ({
    label: `${u.name} ${u.connected ? '●' : '○'}`,
    value: u.id,
  })),
);

const report = computed(() => store.reportFor(props.jobId));
const checking = computed(() => store.checking(props.jobId));
const error = computed(() => store.errorFor(props.jobId));

const summary = computed(() => {
  const r = report.value || {};
  const when = r.checked_at ? new Date(r.checked_at * 1000).toLocaleTimeString() : '';
  return t('lightingNetwork.summary', {
    when,
    link: r.utility_name || '',
    seconds: r.listened?.seconds ?? '?',
  });
});

function statusText(uni) {
  if (uni.status === 'not_heard') {
    return t('lightingNetwork.notHeardText');
  }
  if (uni.status === 'short') {
    return t('lightingNetwork.shortText', { slots: uni.slots, needed: uni.needed_slots });
  }
  if (uni.status === 'conflict') {
    return uni.protocols.length > 1
      ? t('lightingNetwork.bothText')
      : t('lightingNetwork.conflictText');
  }
  return t('lightingNetwork.okText', { slots: uni.slots });
}

const notes = (uni) => fixtureNotes(uni);

function outputs(node) {
  return (node.ports || [])
    .filter((p) => p.output && p.universe != null)
    .map((p) => `${t('lightingNetwork.port')} ${p.index} → U${p.universe}`);
}

async function check() {
  if (!utilityId.value || !canEdit.value) return;
  await store.check(props.jobId, { utilityId: utilityId.value, artnetBase: artnetBase.value });
}

onMounted(async () => {
  try {
    const { data } = await api.get('/sync/utilities');
    utilities.value = data || [];
    // Prefer a connected Link that serves lighting, then any connected one.
    const lighting = utilities.value.find(
      (u) => u.connected && (u.settings?.domains || []).includes('lighting'),
    );
    const connected = utilities.value.find((u) => u.connected);
    utilityId.value = String((lighting || connected || utilities.value[0])?.id || '');
  } catch {
    /* no utilities yet: the button stays disabled */
  }
  if (report.value?.artnet_base != null) artnetBase.value = report.value.artnet_base;
});
</script>
