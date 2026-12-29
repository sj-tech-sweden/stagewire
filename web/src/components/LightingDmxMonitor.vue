<template>
  <!-- Live DMX monitor (Link protocol 39, #399). Anyone on the job (viewers too: Link only
       listens) picks up to 4 universes and starts it; the job's linked Link sends the levels as
       they change, to everyone on the job who has this table or the 3D view's live light open.
       Link only listens. It stops on its own 30 s after this view stops renewing (closed tab,
       Stop, or leaving the tab), so nothing keeps running when nobody watches. -->
  <q-expansion-item
    v-if="utility || linkedOld || shownUniverses.length"
    v-model="open"
    dense
    switch-toggle-side
    header-class="q-px-none"
    class="q-mb-md"
    data-testid="dmx-monitor"
  >
    <template #header>
      <q-item-section>
        <div class="row items-center q-gutter-sm">
          <div class="text-subtitle2">
            {{ t('dmxMonitor.title') }}
          </div>
          <EcStatusChip
            v-if="running"
            :label="t('dmxMonitor.live')"
            tone="success"
            data-testid="dmx-monitor-live"
          />
        </div>
      </q-item-section>
    </template>

    <div
      v-if="linkedOld && !utility"
      class="text-caption text-grey-7 q-mb-sm"
    >
      {{ t('dmxMonitor.oldLink') }}
    </div>
    <div
      v-if="utility"
      class="row items-center q-gutter-sm q-mb-sm"
    >
      <q-chip
        v-for="n in universeOptions"
        :key="n"
        clickable
        dense
        :outline="!picked.includes(n)"
        :color="picked.includes(n) ? 'primary' : undefined"
        :text-color="picked.includes(n) ? 'white' : undefined"
        :disable="!picked.includes(n) && picked.length >= 4"
        data-view-ok
        :data-testid="`dmx-monitor-pick-${n}`"
        @click="togglePick(n)"
      >
        U{{ n }}
      </q-chip>
      <q-btn
        v-if="!running"
        dense
        no-caps
        color="primary"
        icon="play_arrow"
        :label="t('dmxMonitor.start')"
        :disable="!picked.length"
        data-view-ok
        data-testid="dmx-monitor-start"
        @click="start"
      />
      <q-btn
        v-else
        dense
        no-caps
        outline
        color="primary"
        icon="stop"
        :label="t('dmxMonitor.stop')"
        data-view-ok
        data-testid="dmx-monitor-stop"
        @click="stop"
      />
    </div>
    <div
      v-if="error"
      class="text-caption text-negative q-mb-sm"
      data-testid="dmx-monitor-error"
    >
      {{ error }}
    </div>

    <div
      v-for="n in shownUniverses"
      :key="n"
      class="q-mb-md"
      :data-testid="`dmx-monitor-universe-${n}`"
    >
      <div class="row items-center q-gutter-x-sm q-mb-xs">
        <span class="text-weight-bold">U{{ n }}</span>
        <span
          class="text-caption"
          :class="frames[n]?.sources?.length ? 'text-grey-7' : 'text-grey-6'"
          :data-testid="`dmx-monitor-sources-${n}`"
        >
          {{ sourcesText(n) }}
        </span>
      </div>
      <EcBanner
        v-if="frames[n]?.fight"
        :data-testid="`dmx-monitor-fight-${n}`"
        tone="warning"
        class="q-mb-xs"
        :text="t('dmxMonitor.fight')"
      />
      <div
        class="dmx-grid"
        :class="{ 'dmx-grid--narrow': $q.screen.lt.sm }"
      >
        <div
          v-for="c in cellsOf(n)"
          :key="c.channel"
          class="dmx-cell"
          :class="c.fixture ? `dmx-cell--fixture dmx-cell--${c.parity}` : ''"
          :style="{ backgroundColor: `rgba(255, 193, 7, ${c.value / 320})` }"
          :title="c.title"
          :data-testid="`dmx-${n}-${c.channel}`"
        >
          <div class="dmx-cell__ch">
            {{ c.fixtureStart ? c.fixtureLabel : c.channel }}
          </div>
          <div class="dmx-cell__v">
            {{ c.value }}
          </div>
        </div>
      </div>
    </div>
  </q-expansion-item>
</template>

<script setup>
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue';
import { computed, onBeforeUnmount, ref, toRef, watch } from 'vue';
import { useQuasar } from 'quasar';
import { useI18n } from 'vue-i18n';
import { newMonitorWatcher, useLightingNetworkStore } from '@/stores/lightingNetwork';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';

const MONITOR_MIN_PROTOCOL = 39;
const RENEW_MS = 10000;

const props = defineProps({
  jobId: { type: String, required: true },
  // The Lights tab's fixture rows (graph devices), to outline and name each fixture's channels.
  fixtures: { type: Array, default: () => [] },
  // Universe numbers in the patch.
  universes: { type: Array, default: () => [] },
});
const { t } = useI18n();
const $q = useQuasar();
const store = useLightingNetworkStore();
const syncStore = useSyncUtilitiesStore();
const jobKey = toRef(props, 'jobId');

const linkedIds = computed(() => store.links.filter((l) => l.job_id === String(jobKey.value)).map((l) => l.utility_id));
const utility = computed(
  () =>
    syncStore.utilities.find(
      (u) => linkedIds.value.includes(u.id) && u.connected && (u.capabilities?.protocol ?? 0) >= MONITOR_MIN_PROTOCOL,
    ) || null,
);
const linkedOld = computed(() =>
  syncStore.utilities.some(
    (u) => linkedIds.value.includes(u.id) && u.connected && (u.capabilities?.protocol ?? 0) < MONITOR_MIN_PROTOCOL,
  ),
);

const open = ref(false);
const picked = ref([]);
// this table's own id, so its Stop leaves alone what another view still watches
const watcher = newMonitorWatcher();
// live DMX reaches this tab only while the table is open (the server's DMX room)
let following = false;
function follow(on) {
  if (on === following) return;
  following = on;
  if (on) store.followMonitor();
  else store.unfollowMonitor();
}
watch(open, (v) => follow(v), { immediate: true });
const running = ref(false);
let timer = null;

const frames = computed(() => store.monitorFor(props.jobId));
const universeOptions = computed(() => [...new Set(props.universes.filter((n) => Number.isInteger(n)))].sort((a, b) => a - b));
// What is shown: this browser's picks while it runs, plus any universe someone else is watching.
const shownUniverses = computed(() => {
  const fresh = Object.entries(frames.value)
    .filter(([, f]) => Date.now() - f.at < 35000)
    .map(([n]) => Number(n));
  return [...new Set([...(running.value ? picked.value : []), ...fresh])].sort((a, b) => a - b);
});
const error = computed(() => store.monitorErrors[String(props.jobId)] || '');
// The last network check's Art-Net numbering, so U1 means the same thing in both.
const artnetBase = computed(() => store.reportFor(props.jobId)?.artnet_base ?? 1);

function togglePick(n) {
  picked.value = picked.value.includes(n) ? picked.value.filter((x) => x !== n) : [...picked.value, n];
}

async function renew() {
  if (!utility.value || !picked.value.length) return;
  await store.watchMonitor(props.jobId, {
    utilityId: utility.value.id,
    universes: picked.value,
    artnetBase: artnetBase.value,
    watcher,
  });
}

async function start() {
  const failed = await store.watchMonitor(props.jobId, {
    utilityId: utility.value.id,
    universes: picked.value,
    artnetBase: artnetBase.value,
    watcher,
  });
  if (failed) return;
  running.value = true;
  clearInterval(timer);
  timer = setInterval(renew, RENEW_MS);
}

async function stop() {
  running.value = false;
  clearInterval(timer);
  timer = null;
  if (utility.value) await store.stopMonitor(props.jobId, utility.value.id, picked.value, watcher);
}

// A change of picks while running is sent at once, not at the next renewal.
watch(picked, () => {
  if (running.value) {
    if (picked.value.length) renew();
    else stop();
  }
});

const fixtureAt = computed(() => {
  // universe -> channel -> { label, offset, parity }
  const out = {};
  const sorted = props.fixtures
    .filter((f) => Number.isInteger(f.attributes?.universe) && Number.isInteger(f.attributes?.dmx_address))
    .sort((a, b) => a.attributes.dmx_address - b.attributes.dmx_address);
  sorted.forEach((f, i) => {
    const a = f.attributes;
    const label = [a.fixture_type || f.name, a.location || a.purpose].filter(Boolean).join(' ');
    const footprint = Number.isInteger(a.footprint) && a.footprint > 0 ? a.footprint : 1;
    const table = out[a.universe] || (out[a.universe] = {});
    for (let k = 0; k < footprint && a.dmx_address + k <= 512; k += 1) {
      table[a.dmx_address + k] = { label, offset: k + 1, parity: i % 2 ? 'odd' : 'even' };
    }
  });
  return out;
});

function cellsOf(n) {
  const levels = frames.value[n]?.levels || [];
  const table = fixtureAt.value[n] || {};
  const cells = [];
  for (let channel = 1; channel <= 512; channel += 1) {
    const value = levels[channel - 1] ?? 0;
    const fixture = table[channel];
    cells.push({
      channel,
      value,
      fixture: !!fixture,
      fixtureStart: fixture?.offset === 1,
      fixtureLabel: fixture?.label || '',
      parity: fixture?.parity || '',
      title: fixture
        ? `${n}/${channel}: ${value} · ${fixture.label} (${t('dmxMonitor.channel')} ${fixture.offset})`
        : `${n}/${channel}: ${value}`,
    });
  }
  return cells;
}

function sourcesText(n) {
  const f = frames.value[n];
  if (!f) return t('dmxMonitor.waiting');
  if (!f.sources.length) return t('dmxMonitor.nothing');
  return f.sources
    .map((s) => (s.kind === 'console' ? s.name : s.kind === 'sacn' ? `sACN ${s.name || s.ip} (${s.ip}) ${t('dmxMonitor.priority')} ${s.priority}` : `Art-Net ${s.ip}`))
    .join(' · ');
}

onBeforeUnmount(() => {
  if (running.value) stop();
  follow(false);
});
</script>

<style scoped>
.dmx-grid {
  display: grid;
  grid-template-columns: repeat(32, minmax(0, 1fr));
  gap: 1px;
  font-size: 9px;
  line-height: 1.1;
}
.dmx-grid--narrow {
  grid-template-columns: repeat(16, minmax(0, 1fr));
}
.dmx-cell {
  border: 1px solid rgba(128, 128, 128, 0.25);
  padding: 1px 2px;
  min-width: 0;
  overflow: hidden;
  text-align: center;
}
.dmx-cell--fixture.dmx-cell--even {
  border-color: var(--q-primary);
}
.dmx-cell--fixture.dmx-cell--odd {
  border-color: var(--ec-info);
}
.dmx-cell__ch {
  opacity: 0.6;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.dmx-cell__v {
  font-weight: 600;
}
</style>
