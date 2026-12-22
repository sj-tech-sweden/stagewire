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

    <!-- Link this job's lighting to a Link, the same way a sound list is sent (one per Link):
         linking moves the Link off whatever job it served before. Same picker as the Sound panel:
         connected Links first, with their status and what they are already on. -->
    <div class="row items-start q-col-gutter-sm q-mb-sm">
      <q-select
        v-model="utilityId"
        class="col-12 col-sm"
        :options="visibleUtilities"
        emit-value
        map-options
        use-input
        fill-input
        hide-selected
        input-debounce="0"
        outlined
        dense
        clearable
        :label="t('lightingNetwork.utility')"
        data-testid="lighting-network-utility"
        @filter="filterUtilities"
        @popup-hide="utilityFilter = ''"
      >
        <template #option="scope">
          <q-item
            v-bind="scope.itemProps"
            :data-testid="`lighting-network-utility-option-${scope.opt.value}`"
          >
            <q-item-section>
              <q-item-label>{{ scope.opt.label }}</q-item-label>
              <q-item-label caption>
                {{ scope.opt.caption }}
              </q-item-label>
              <q-item-label
                caption
                class="text-grey-8"
              >
                {{ scope.opt.linkedText }}
              </q-item-label>
            </q-item-section>
            <q-item-section side>
              <q-badge
                :color="scope.opt.connected ? 'positive' : 'grey'"
                :label="scope.opt.connected ? t('syncUtilities.connected') : t('syncUtilities.disconnected')"
              />
              <q-badge
                v-if="scope.opt.outdated"
                color="warning"
                text-color="black"
                :label="t('syncUtilities.outdated')"
              />
            </q-item-section>
          </q-item>
        </template>
      </q-select>
      <div class="col-12 col-sm-auto">
        <q-btn
          color="primary"
          no-caps
          unelevated
          icon="link"
          data-edit
          :label="t('lightingNetwork.link')"
          :disable="!canEdit || !utilityId || linking"
          :loading="linking"
          data-testid="lighting-network-link"
          @click="link"
        />
      </div>
    </div>

    <q-list
      v-if="jobLinks.length"
      bordered
      separator
      class="q-mb-sm"
    >
      <q-item
        v-for="item in jobLinks"
        :key="item.id"
        :data-testid="`lighting-network-linked-${item.utility_id}`"
      >
        <q-item-section>
          <q-item-label class="row items-center q-gutter-sm">
            <span>{{ utilityFor(item.utility_id)?.name || item.utility_id }}</span>
            <q-badge
              :color="utilityFor(item.utility_id)?.connected ? 'positive' : 'grey'"
              :label="utilityFor(item.utility_id)?.connected ? t('syncUtilities.connected') : t('syncUtilities.disconnected')"
            />
            <q-badge
              v-if="utilityFor(item.utility_id)?.outdated"
              color="warning"
              text-color="black"
              :label="t('syncUtilities.outdated')"
            />
          </q-item-label>
        </q-item-section>
        <q-item-section side>
          <div class="row items-center q-gutter-sm">
            <q-btn
              color="primary"
              no-caps
              outline
              icon="wifi_tethering"
              data-edit
              :label="checking ? t('lightingNetwork.checking') : t('lightingNetwork.check')"
              :loading="checking"
              :disable="!canEdit || checking || !utilityFor(item.utility_id)?.connected"
              :data-testid="`lighting-network-check-${item.utility_id}`"
              @click="check(item.utility_id)"
            />
            <q-btn
              color="primary"
              no-caps
              outline
              icon="settings_remote"
              data-edit
              :label="rdmProgress ? rdmLabel : t('lightingRdm.read')"
              :loading="!!rdmProgress"
              :disable="!canEdit || !!rdmProgress || !utilityFor(item.utility_id)?.connected"
              :data-testid="`lighting-rdm-read-${item.utility_id}`"
              @click="readRdm(item.utility_id)"
            >
              <q-tooltip max-width="320px">
                {{ t('lightingRdm.hint') }}
              </q-tooltip>
            </q-btn>
            <q-btn
              v-if="canEdit"
              flat
              dense
              round
              color="negative"
              icon="link_off"
              data-edit
              :aria-label="t('lightingNetwork.unlink')"
              :data-testid="`lighting-network-unlink-${item.utility_id}`"
              @click="unlink(item)"
            />
          </div>
        </q-item-section>
      </q-item>
    </q-list>
    <div
      v-else
      class="text-caption text-grey-7 q-mb-sm"
      data-testid="lighting-network-not-linked"
    >
      {{ t('lightingNetwork.notLinked') }}
    </div>

    <q-select
      v-model="artnetBase"
      class="q-mb-sm"
      style="max-width: 460px"
      :options="baseOptions"
      emit-value
      map-options
      outlined
      dense
      :label="t('lightingNetwork.numbering')"
      data-testid="lighting-network-base"
    />

    <div
      v-if="error"
      class="text-caption text-negative q-mb-sm"
      data-testid="lighting-network-error"
    >
      {{ error === 'timeout' ? t('lightingNetwork.noAnswer') : error }}
    </div>

    <div
      v-if="rdmError"
      class="text-caption text-negative q-mb-sm"
      data-testid="lighting-rdm-error"
    >
      {{ rdmError === 'timeout' ? t('lightingNetwork.noAnswer') : rdmError }}
    </div>
    <LightingRdmReport
      v-if="rdmReport"
      :report="rdmReport"
      :job-id="jobId"
    />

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
import { useQuasar } from 'quasar';
import { useAuthStore } from '@/stores/auth';
import { useLightingNetworkStore } from '@/stores/lightingNetwork';
import LightingRdmReport from '@/components/LightingRdmReport.vue';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';
import { apiErrorText } from '@/utils/errors';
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
const $q = useQuasar();
const auth = useAuthStore();
const store = useLightingNetworkStore();
// Asking makes a venue laptop act on the network: editors only (the API refuses viewers too).
const canEdit = computed(() => auth.canEdit);

const syncStore = useSyncUtilitiesStore();
const utilityId = ref(null);
const linking = ref(false);
// 1: Art-Net 0 is Universe 1 (grandMA3 and most consoles). 0: Art-Net 1 is Universe 1.
const artnetBase = ref(1);
const baseOptions = computed(() => [
  { label: t('lightingNetwork.base1'), value: 1 },
  { label: t('lightingNetwork.base0'), value: 0 },
]);
const utilityFor = (id) => syncStore.utilities.find((u) => u.id === id) || null;
const jobLinks = computed(() => store.links.filter((item) => item.job_id === props.jobId));
const jobTitle = (id) => syncStore.jobs.find((job) => job.id === id)?.title || id;

// The same picker as the Sound panel (#375): connected first, status, platform, and the job whose
// lighting each Link already serves. Typing filters on any of it.
const utilityFilter = ref('');
const utilityOptions = computed(() =>
  [...syncStore.utilities]
    .sort((a, b) => Number(b.connected) - Number(a.connected) || a.name.localeCompare(b.name))
    .map((utility) => {
      const on = store.links.find((item) => item.utility_id === utility.id);
      const linkedText = on
        ? `${t('lightingNetwork.on')}: ${jobTitle(on.job_id)}`
        : t('lightingNetwork.notOnAny');
      const caption = [utility.platform, utility.version].filter(Boolean).join(' ');
      return {
        label: utility.name,
        value: utility.id,
        connected: !!utility.connected,
        outdated: !!utility.outdated,
        caption,
        linkedText,
        search: [utility.name, utility.platform, utility.version, linkedText].join(' ').toLowerCase(),
      };
    }),
);
const visibleUtilities = computed(() =>
  utilityOptions.value.filter(
    (option) => !utilityFilter.value || option.search.includes(utilityFilter.value),
  ),
);
function filterUtilities(value, update) {
  update(() => {
    utilityFilter.value = String(value || '').trim().toLowerCase();
  });
}

const report = computed(() => store.reportFor(props.jobId));
const checking = computed(() => store.checking(props.jobId));
const error = computed(() => store.errorFor(props.jobId));
const rdmReport = computed(() => store.rdmReportFor(props.jobId));
const rdmProgress = computed(() => store.rdmProgress(props.jobId));
const rdmError = computed(() => store.rdmErrorFor(props.jobId));
const rdmLabel = computed(() =>
  rdmProgress.value?.total
    ? t('lightingRdm.reading', { read: rdmProgress.value.read, total: rdmProgress.value.total })
    : t('lightingRdm.asking'),
);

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

async function link() {
  if (!utilityId.value || !canEdit.value) return;
  linking.value = true;
  try {
    await store.link(props.jobId, utilityId.value);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    linking.value = false;
  }
}

async function unlink(item) {
  try {
    await store.unlink(item);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function readRdm(id) {
  if (!id || !canEdit.value) return;
  await store.checkRdm(props.jobId, { utilityId: id, artnetBase: artnetBase.value });
}

async function check(id) {
  if (!id || !canEdit.value) return;
  await store.check(props.jobId, { utilityId: id, artnetBase: artnetBase.value });
}

onMounted(async () => {
  try {
    await Promise.all([syncStore.load(), store.loadLinks()]);
    if (!syncStore.jobs.length) await syncStore.loadJobs();
  } catch {
    /* no utilities yet: nothing to link */
  }
  // Start the picker on the Link already serving this job, else the first connected one.
  const linked = jobLinks.value[0]?.utility_id;
  const connected = syncStore.utilities.find((u) => u.connected)?.id;
  utilityId.value = linked || connected || null;
  if (report.value?.artnet_base != null) artnetBase.value = report.value.artnet_base;
});
</script>
