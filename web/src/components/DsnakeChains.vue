<template>
  <!-- The job's dSnake chains, resolved by the server (api/app/domains/audio/dsnake.py): each box in
       cable order with the slice of the dSnake stream its sockets occupy, the problems found, and the
       cable data (length, label) of every hop. Connecting a hop is done with the quick-connect above
       it; this card shows the result and lets you disconnect and describe the cables. Mobile-first:
       every hop is a card-like block that stacks its fields on a phone. -->
  <q-card
    flat
    bordered
    class="q-mb-md"
    data-testid="dsnake-chains"
  >
    <q-card-section class="q-py-sm">
      <div class="row items-center">
        <div class="text-subtitle2 col">
          {{ t('console.dsnake.title') }}
        </div>
        <!-- Devices made from a Stockwire product get their dSnake capabilities (link roles, longest
             cable) when they are added; this fills them in on devices that were added before. -->
        <q-btn
          flat
          dense
          no-caps
          icon="sync"
          :loading="refreshing"
          :label="t('console.dsnake.refresh')"
          data-testid="dsnake-refresh"
          @click="refreshFromStockwire"
        />
      </div>
      <div class="text-caption text-grey-6">
        {{ t('console.dsnake.hint') }}
      </div>

      <!-- problems: errors first, warnings after; never blocking here, the server already refused
           what is invalid, so these are what is wrong with what exists -->
      <div
        v-if="issues.length"
        class="q-mt-sm column q-gutter-xs"
        data-testid="dsnake-issues"
      >
        <q-banner
          v-for="(issue, i) in issues"
          :key="`${issue.code}-${i}`"
          dense
          rounded
          :class="issue.severity === 'error' ? 'bg-negative text-white' : 'bg-warning text-black'"
          :data-testid="`dsnake-issue-${issue.code}`"
          :data-severity="issue.severity"
        >
          <template #avatar>
            <q-icon :name="issue.severity === 'error' ? 'error' : 'warning'" />
          </template>
          {{ issue.message }}
        </q-banner>
      </div>

      <div
        v-if="loaded && !chains.length"
        class="text-grey-6 q-mt-sm"
        data-testid="dsnake-empty"
      >
        {{ t('console.dsnake.empty') }}
      </div>

      <div
        v-for="chain in chains"
        :key="`${chain.root_id}-${chain.root_port}`"
        class="q-mt-md"
        :data-testid="`dsnake-chain-${chain.root_port}`"
      >
        <div class="row items-center q-gutter-sm">
          <div class="text-subtitle2">
            {{ chain.root_name }}
            <span class="text-grey-6">· {{ chain.root_label || chain.root_port }}</span>
          </div>
          <q-chip
            dense
            :color="over(chain, 'in') ? 'warning' : 'grey-8'"
            :text-color="over(chain, 'in') ? 'black' : 'white'"
            :label="t('console.dsnake.totalIn', { n: chain.total_in, max: limit(chain).max_in })"
            data-testid="dsnake-total-in"
          />
          <q-chip
            dense
            :color="over(chain, 'out') ? 'warning' : 'grey-8'"
            :text-color="over(chain, 'out') ? 'black' : 'white'"
            :label="t('console.dsnake.totalOut', { n: chain.total_out, max: limit(chain).max_out })"
            data-testid="dsnake-total-out"
          />
          <span
            v-if="limit(chain).source === 'default'"
            class="text-caption text-grey-6"
          >{{ t('console.dsnake.defaultLimit') }}</span>
        </div>

        <q-list
          bordered
          separator
          class="q-mt-xs rounded-borders"
        >
          <q-item
            v-for="hop in chain.hops"
            :key="hop.edge_id"
            class="dsnake-hop"
            :data-testid="`dsnake-hop-${hop.name}`"
          >
            <q-item-section>
              <q-item-label
                class="text-weight-medium"
                :style="{ paddingLeft: `${(hop.depth - 1) * 16}px` }"
              >
                <q-icon
                  name="subdirectory_arrow_right"
                  size="xs"
                  class="q-mr-xs"
                  :class="{ invisible: hop.depth === 1 }"
                />{{ hop.name }}
              </q-item-label>
              <!-- in/out spelled out: "In" are the box's mic inputs (stage -> console), "Out" its
                   returns (console -> stage); numbers are the dSnake channels they occupy -->
              <q-item-label
                caption
                :style="{ paddingLeft: `${(hop.depth - 1) * 16}px` }"
              >
                <span
                  v-if="hop.in_range"
                  data-testid="dsnake-in-range"
                >{{ t('console.dsnake.inRange', { from: hop.in_range.from, to: hop.in_range.to }) }}</span>
                <span v-if="hop.in_range && hop.out_range"> · </span>
                <span
                  v-if="hop.out_range"
                  data-testid="dsnake-out-range"
                >{{ t('console.dsnake.outRange', { from: hop.out_range.from, to: hop.out_range.to }) }}</span>
              </q-item-label>
              <div class="row q-col-gutter-xs q-mt-xs items-center">
                <div class="col-6 col-sm-3">
                  <NumberField
                    :model-value="lengthText(hop)"
                    live
                    nullable
                    :min="0"
                    :step="1"
                    suffix="m"
                    :label="t('console.dsnake.length')"
                    :data-testid="`dsnake-length-${hop.name}`"
                    @update:model-value="(v) => (lengthDraft[hop.edge_id] = v)"
                    @blur="saveCable(hop)"
                    @keyup.enter="saveCable(hop)"
                  />
                </div>
                <div class="col-6 col-sm-4">
                  <q-input
                    :model-value="labelText(hop)"
                    dense
                    outlined
                    :label="t('console.dsnake.cable')"
                    :data-testid="`dsnake-label-${hop.name}`"
                    @update:model-value="(v) => (labelDraft[hop.edge_id] = v)"
                    @blur="saveCable(hop)"
                    @keyup.enter="saveCable(hop)"
                  />
                </div>
              </div>
            </q-item-section>
            <q-item-section side>
              <q-btn
                flat
                round
                dense
                icon="link_off"
                data-edit
                :aria-label="t('console.dsnake.disconnect', { name: hop.name })"
                :data-testid="`dsnake-disconnect-${hop.name}`"
                @click="disconnect(hop.edge_id, hop.name)"
              />
            </q-item-section>
          </q-item>
          <q-item
            v-for="m in chain.monitors"
            :key="m.edge_id"
            :data-testid="`dsnake-monitor-${m.name}`"
          >
            <q-item-section avatar>
              <q-icon name="headphones" />
            </q-item-section>
            <q-item-section>
              <q-item-label>{{ m.name }}</q-item-label>
              <q-item-label caption>
                {{ t('console.dsnake.monitor') }}
              </q-item-label>
            </q-item-section>
            <q-item-section side>
              <q-btn
                flat
                round
                dense
                icon="link_off"
                data-edit
                :aria-label="t('console.dsnake.disconnect', { name: m.name })"
                @click="disconnect(m.edge_id, m.name)"
              />
            </q-item-section>
          </q-item>
        </q-list>
      </div>
    </q-card-section>
  </q-card>
</template>

<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { useQuasar } from 'quasar';
import { useI18n } from 'vue-i18n';
import { useConfirm } from '@/composables/useConfirm';
import { api } from '@/boot/api';
import { useGraphStore } from '@/stores/graph';
import { graphBase } from '@/utils/patching';
import NumberField from '@/components/NumberField.vue';

const props = defineProps({
  jobId: { type: String, default: "" },
  // a venue's Standard Base Rig (#267): the same chains, read from /venues/:id/graph/dsnake
  venueId: { type: String, default: "" },
});
const scopeId = computed(() => props.venueId || props.jobId);
const graphRoot = computed(() => graphBase(scopeId.value, props.venueId ? "venue" : "job"));
// the parent refreshes its own views after a change (e.g. the soft patch's socket numbers)
const emit = defineEmits(['changed']);
const { t } = useI18n();
const $q = useQuasar();
const confirm = useConfirm();
const graph = useGraphStore();

const report = ref({ chains: [], issues: [], limits: {} });
const loaded = ref(false);
const chains = computed(() => report.value.chains || []);
// errors first, then warnings, each in the order the server found them
const issues = computed(() =>
  [...(report.value.issues || [])].sort(
    (a, b) => (a.severity === 'error' ? 0 : 1) - (b.severity === 'error' ? 0 : 1),
  ),
);
const limit = (chain) => report.value.limits?.[chain.root_id] || { max_in: 40, max_out: 20, source: 'default' };
const over = (chain, side) =>
  side === 'in' ? chain.total_in > limit(chain).max_in : chain.total_out > limit(chain).max_out;

async function load() {
  try {
    const { data } = await api.get(`${graphRoot.value}/dsnake`);
    report.value = data;
  } catch {
    // keep the last good report; the chain card is informational and must not break the soft patch
  } finally {
    loaded.value = true;
  }
}

// The server is the single source of truth for the chain, so it is re-read whenever the graph's
// cabling or its devices change (this client's edits and other people's, which arrive as realtime
// events and land in the store). Debounced: one connect fires several store updates.
let timer = null;
const signature = computed(() =>
  JSON.stringify([
    graph.edges.map((e) => [e.id, e.revision]),
    graph.devices.map((d) => [d.id, d.revision]),
  ]),
);
watch(
  signature,
  () => {
    clearTimeout(timer);
    timer = setTimeout(load, 250);
  },
  { immediate: true },
);
onBeforeUnmount(() => clearTimeout(timer));

// --- cable data -------------------------------------------------------------------------------
// Typed values are drafts until the field is left (or Enter): saving per keystroke would hit the
// server for every digit and fight the realtime update that echoes the edge back.
const lengthDraft = reactive({});
const labelDraft = reactive({});
const edgeOf = (hop) => graph.edges.find((e) => e.id === hop.edge_id);
const lengthText = (hop) =>
  hop.edge_id in lengthDraft ? lengthDraft[hop.edge_id] : (hop.length_m ?? '');
const labelText = (hop) =>
  hop.edge_id in labelDraft ? labelDraft[hop.edge_id] : (hop.cable_label ?? '');

function notifyError(err) {
  const detail = err?.response?.data?.detail;
  const message =
    typeof detail === 'string'
      ? detail
      : detail?.issues?.map((i) => i.message).join('; ') || t('console.dsnake.saveFailed');
  $q.notify({ type: 'negative', message });
}

async function saveCable(hop) {
  const edge = edgeOf(hop);
  if (!edge) return;
  const changes = {};
  if (hop.edge_id in lengthDraft) {
    // the server merges attributes, so a cleared field is sent as null (it reads as "no length")
    const next = lengthDraft[hop.edge_id];
    if (next !== ((edge.attributes || {}).length_m ?? null)) changes.attributes = { length_m: next };
  }
  if (hop.edge_id in labelDraft && labelDraft[hop.edge_id] !== (edge.cable_label ?? '')) {
    changes.cable_label = labelDraft[hop.edge_id];
  }
  delete lengthDraft[hop.edge_id];
  delete labelDraft[hop.edge_id];
  if (!Object.keys(changes).length) return;
  try {
    await graph.updateEdge(scopeId.value, hop.edge_id, changes, edge);
    emit('changed');
  } catch (err) {
    notifyError(err);
    load(); // show what the server really has
  }
}

async function disconnect(edgeId, name) {
  confirm({
    title: t('console.dsnake.disconnectTitle'),
    message: t('console.dsnake.disconnectConfirm', { name }),
    okLabel: t('console.dsnake.disconnectTitle'),
    danger: true,
  }).onOk(async () => {
    try {
      await graph.deleteEdge(scopeId.value, edgeId);
      emit('changed');
    } catch (err) {
      notifyError(err);
    }
  });
}

const refreshing = ref(false);
async function refreshFromStockwire() {
  refreshing.value = true;
  try {
    const { data } = await api.post(`${graphRoot.value}/dsnake/refresh-from-stockwire`);
    $q.notify({
      type: data.updated.length ? 'positive' : 'info',
      message: data.updated.length
        ? t('console.dsnake.refreshed', { n: data.updated.length })
        : t('console.dsnake.refreshNothing'),
    });
    if (data.skipped?.length) {
      $q.notify({ type: 'warning', message: t('console.dsnake.refreshSkipped', { n: data.skipped.length }) });
    }
    await load();
    emit('changed');
  } catch (err) {
    notifyError(err);
  } finally {
    refreshing.value = false;
  }
}

defineExpose({ load });
</script>

<style scoped>
.dsnake-hop {
  align-items: flex-start;
}
</style>
