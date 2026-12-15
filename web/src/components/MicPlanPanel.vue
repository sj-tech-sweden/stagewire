<template>
  <q-card
    flat
    bordered
    data-testid="micplan-panel"
  >
    <!-- Sticky status header + Plan/Show switcher. -->
    <MicPlanStatusHeader
      :mode="mode"
      @set-mode="(m) => (mode = m)"
      @fetch="fetchRundown"
      @suggest="suggest"
      @review="reviewOpen = true"
    />

    <q-card-section>
      <q-banner
        v-if="store.errors[listId]"
        dense
        rounded
        class="bg-negative text-white q-mb-md"
        data-testid="micplan-error"
      >
        {{ store.errors[listId] }}
      </q-banner>

      <!-- The rundown changed in Ontime under a plan that was already accepted. -->
      <q-banner
        v-if="proposal?.reason === 'rundown'"
        dense
        rounded
        class="bg-warning text-dark q-mb-md"
        data-testid="micplan-rundown-changed"
      >
        {{ t('micplan.rundownChangedBanner') }}
        <template #action>
          <q-btn
            flat
            no-caps
            :label="t('micplan.review')"
            data-testid="micplan-rundown-changed-review"
            @click="reviewOpen = true"
          />
        </template>
      </q-banner>

      <!-- Read-only whole-show overview (song x mic matrix; cards on phones). -->
      <MicPlanOverview />

      <!-- 1. Connection to Ontime through a Link utility (collapsible once configured). -->
      <MicPlanConnection v-model:collapsed="connectionCollapsed" />

      <!-- 2. Which channels are microphones for this list. -->
      <MicPlanChannels v-model:hide-unticked="hideUnticked" />

      <!-- 3. People found in the rundown. -->
      <MicPlanPeople />

      <!-- 3a. Lock the accepted plan and keep named copies of it to come back to. -->
      <MicPlanVersions />

      <!-- 3b/4. How many mics the show needs + the suggestion, inline. -->
      <MicPlanSolver
        v-model:collapsed="needCollapsed"
        @review="reviewOpen = true"
      />

      <!-- 5. Outcome of the last Ontime write (collapsed to a pill by default). -->
      <MicPlanWriteLog
        v-if="plan?.last_write"
        v-model:collapsed="writeCollapsed"
      />

      <!-- 6. Person presets: EQ / compressor that follow the singer + common baseline. -->
      <MicPlanPresetsCard
        v-model:collapsed="presetsCollapsed"
        @edit="openEditor"
      />
    </q-card-section>

    <!-- Review dialog: exactly what accepting would change, nothing applied before ----------->
    <q-dialog
      v-model="reviewOpen"
      :maximized="$q.screen.lt.sm"
    >
      <q-card
        v-if="proposal"
        style="min-width: 340px; width: 720px; max-width: 98vw"
        data-testid="micplan-dialog"
      >
        <q-card-section class="text-h6">
          {{ t('micplan.reviewTitle') }}
        </q-card-section>
        <q-card-section class="scroll q-pt-none">
          <q-banner
            v-if="proposal.reason === 'manual' || proposal.reason === 'restore'"
            dense
            rounded
            class="bg-info text-white q-mb-md"
            data-testid="micplan-review-origin"
          >
            {{ proposal.reason === 'restore' ? t('micplan.reviewRestore') : t('micplan.reviewManual') }}
          </q-banner>
          <q-banner
            v-if="!proposal.feasible"
            dense
            rounded
            class="bg-negative text-white q-mb-md"
            data-testid="micplan-infeasible"
          >
            {{ t('micplan.infeasible', { n: proposal.needed_mics ?? '?' }) }}
          </q-banner>
          <q-banner
            v-for="(warning, index) in proposal.warnings"
            :key="index"
            dense
            rounded
            class="bg-grey-3 text-dark q-mb-xs"
            data-testid="micplan-warning"
          >
            {{ warningText(warning) }}
          </q-banner>

          <div class="text-subtitle2 q-mt-md q-mb-xs">
            {{ t('micplan.assignments') }}
          </div>
          <q-list
            dense
            separator
            data-testid="micplan-assignments"
          >
            <q-item
              v-for="group in assignmentsByMic"
              :key="group.mic"
            >
              <q-item-section>
                <q-item-label>{{ group.mic }}</q-item-label>
                <q-item-label caption>
                  {{ group.people.join(', ') }}
                </q-item-label>
              </q-item-section>
            </q-item>
          </q-list>

          <div class="text-subtitle2 q-mt-md q-mb-xs">
            {{ t('micplan.channelChanges') }}
          </div>
          <div
            v-if="!proposal.channel_changes.length"
            class="text-caption text-grey-7"
          >
            {{ t('micplan.noChannelChanges') }}
          </div>
          <q-list
            dense
            separator
            data-testid="micplan-channel-changes"
          >
            <q-item
              v-for="change in proposal.channel_changes"
              :key="change.channel_id"
            >
              <q-item-section>
                <q-item-label>{{ change.number }} · {{ change.label }}</q-item-label>
                <q-item-label caption>
                  {{ change.performer_before || '—' }} → {{ change.performer_after || '—' }}
                </q-item-label>
              </q-item-section>
            </q-item>
          </q-list>

          <div class="text-subtitle2 q-mt-md q-mb-xs">
            {{ t('micplan.ontimeChanges') }}
          </div>
          <div
            v-if="!proposal.ontime_writes.length"
            class="text-caption text-grey-7"
          >
            {{ t('micplan.noOntimeChanges') }}
          </div>
          <q-list
            dense
            separator
            data-testid="micplan-songs"
          >
            <q-item
              v-for="song in changedSongs"
              :key="song.event_id"
            >
              <q-item-section>
                <q-item-label>{{ song.cue }} {{ song.title }}</q-item-label>
                <q-item-label caption>
                  {{ song.ljud_before || '—' }} → {{ song.ljud_after || '—' }}
                </q-item-label>
                <q-item-label
                  v-if="plan.config.changes_field && (song.changes_before || song.changes_after)"
                  caption
                  :data-testid="`micplan-song-changes-${song.event_id}`"
                >
                  {{ plan.config.changes_field }}: {{ song.changes_before || '—' }} →
                  {{ song.changes_after || '—' }}
                </q-item-label>
              </q-item-section>
            </q-item>
          </q-list>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            flat
            no-caps
            :label="t('micplan.close')"
            data-testid="micplan-close"
            @click="reviewOpen = false"
          />
          <q-btn
            flat
            no-caps
            color="negative"
            :label="t('micplan.decline')"
            :disable="busy"
            data-testid="micplan-decline"
            @click="decline"
          />
          <q-btn
            color="positive"
            no-caps
            :label="t('micplan.accept')"
            :disable="busy || !proposal.feasible"
            data-testid="micplan-accept"
            @click="accept"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- One editor for a person's preset, the common baseline and a mic's own baseline ----------->
    <PresetEditorDialog
      v-model="editor.open"
      :job-id="jobId"
      :list-id="listId"
      :kind="editor.kind"
      :key-name="editor.key"
      :title="editor.title"
      :reference-mic="referenceMic"
      :can-describe="!!selectedUtility?.connected && !busy"
    />
  </q-card>
</template>

<script setup>
import { computed, nextTick, onActivated, onBeforeUnmount, onMounted, provide, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useMicPlanStore } from '@/stores/micplan';
import { useGraphStore } from '@/stores/graph';
import MicPlanStatusHeader from '@/components/micplan/MicPlanStatusHeader.vue';
import MicPlanOverview from '@/components/micplan/MicPlanOverview.vue';
import MicPlanConnection from '@/components/micplan/MicPlanConnection.vue';
import MicPlanChannels from '@/components/micplan/MicPlanChannels.vue';
import MicPlanPeople from '@/components/micplan/MicPlanPeople.vue';
import MicPlanSolver from '@/components/micplan/MicPlanSolver.vue';
import MicPlanVersions from '@/components/micplan/MicPlanVersions.vue';
import MicPlanWriteLog from '@/components/micplan/MicPlanWriteLog.vue';
import MicPlanPresetsCard from '@/components/micplan/MicPlanPresetsCard.vue';
import PresetEditorDialog from '@/components/PresetEditorDialog.vue';

const props = defineProps({
  jobId: { type: String, required: true },
  listId: { type: String, required: true },
});

const { t, te } = useI18n();
const $q = useQuasar();
const store = useMicPlanStore();
const graph = useGraphStore();

const plan = computed(() => store.plans[props.listId] || null);
const proposal = computed(() => plan.value?.proposal || null);
const busy = computed(() => !!store.busy[props.listId]);
const reviewOpen = ref(false);

// Plan/Show mode: Show collapses the planning-only panels and hides unticked channels so the live
// controls (Link status, presets, capture) are what a user sees during soundcheck and the show.
const mode = ref('plan');
const connectionCollapsed = ref(false);
const needCollapsed = ref(false);
const writeCollapsed = ref(false);
const presetsCollapsed = ref(false);
const hideUnticked = ref(false);
watch(mode, (m) => {
  const show = m === 'show';
  connectionCollapsed.value = show;
  needCollapsed.value = show;
  writeCollapsed.value = show;
  presetsCollapsed.value = show;
  hideUnticked.value = show;
});

// The editable copy of the config. It is re-seeded whenever the server's copy changes (a
// co-editor saved, or this client did), so the form never drifts from the stored plan.
const form = reactive({
  utility_id: null,
  rundown_id: '',
  solist_field: 'Solist',
  write_field: 'Ljud',
  changes_field: 'Mikbyten',
  live_names: true,
  roles: [],
});
function seedForm() {
  if (!plan.value) return;
  form.utility_id = plan.value.utility_id;
  form.rundown_id = plan.value.rundown_id || '';
  form.solist_field = plan.value.config.solist_field;
  form.write_field = plan.value.config.write_field;
  form.changes_field = plan.value.config.changes_field ?? 'Mikbyten';
  form.live_names = plan.value.config.live_names !== false;
  form.roles = plan.value.config.roles.map((r) => ({ ...r }));
}
// The live-names switch saves by itself and must not drag other, still-unsaved form edits along
// (or wipe them when the server's copy comes back): while it saves, only the switch is re-seeded.
let keepFormEdits = false;
// Re-seed only when something THIS form edits changed on the server. Other saves (the person-presets
// controls below save their own block) bump updated_at too and must not wipe what is being typed.
const formSignature = computed(() => {
  const p = plan.value;
  if (!p) return '';
  const c = p.config;
  return JSON.stringify([
    p.utility_id,
    p.rundown_id,
    c.solist_field,
    c.write_field,
    c.changes_field,
    c.live_names,
    c.roles,
  ]);
});
watch(formSignature, () => {
  if (keepFormEdits) {
    form.live_names = plan.value.config.live_names !== false;
    return;
  }
  seedForm();
});

// The preset editor, shared by every Edit button (a person, the common baseline, a mic's baseline).
const editor = reactive({ open: false, kind: 'person', key: '', title: '' });
function openEditor(kind, key, title) {
  Object.assign(editor, { open: true, kind, key, title });
}
// Any ticked mic will do to read the console's parameter ranges from.
const referenceMic = computed(() => plan.value?.channels.find((c) => c.applicable)?.id || null);

const selectedUtility = computed(
  () => plan.value?.utilities.find((u) => u.id === form.utility_id) || null,
);

// The plan is a server read model, so it only knows what it was last told. Re-read it whenever
// the answer could have changed without this component hearing about it.
async function refresh() {
  try {
    await store.load(props.jobId, props.listId);
  } catch {
    /* the next trigger retries; the inline error covers explicit actions */
  }
}
onActivated(refresh);
async function refreshRundowns() {
  if (!plan.value?.utility_id || plan.value.last_fetch?.pending) return;
  try {
    await store.fetchRundown(props.jobId, props.listId);
  } catch {
    /* the inline status line reports it; the picker keeps its last list */
  }
}
const channelSignature = computed(() =>
  graph.devices
    .filter((d) => d.kind === 'channel')
    .map((d) =>
      [
        d.id,
        d.name,
        d.attributes?.channel_number,
        d.attributes?.performer_name,
        d.attributes?.mic_plan_applicable,
        (d.attributes?.mic_plan_names || []).join(','),
      ].join('|'),
    )
    .join(';'),
);
let channelTimer = null;
watch(channelSignature, () => {
  clearTimeout(channelTimer);
  channelTimer = setTimeout(refresh, 300);
});

// A fetch the utility never answers leaves the plan "pending" forever; after a few seconds say so.
const now = ref(Date.now());
const clock = setInterval(() => {
  now.value = Date.now();
}, 1000);
onBeforeUnmount(() => {
  clearInterval(clock);
  clearTimeout(channelTimer);
});
const fetchStalled = computed(() => {
  const last = plan.value?.last_fetch;
  return !!last?.pending && now.value - Date.parse(last.at) > 8000;
});

const utilityOptions = computed(() =>
  (plan.value?.utilities || []).map((u) => ({
    label: `${u.name} ${u.connected ? '●' : '○'}`,
    value: u.id,
  })),
);
const rundownOptions = computed(() => [
  { label: t('micplan.loadedRundown'), value: '' },
  ...(plan.value?.snapshot.rundowns || []).map((r) => ({ label: r.title || r.id, value: r.id })),
]);
const channelOptions = computed(() =>
  (plan.value?.channels || []).map((c) => ({ label: `${c.number} · ${c.label}`, value: c.id })),
);
// Source device info, read live from the graph store (same rule as the channel list).
const sourceInfo = computed(() => {
  const byId = new Map(graph.devices.map((d) => [d.id, d]));
  const info = {};
  for (const channel of plan.value?.channels || []) {
    const node = byId.get(channel.id);
    if (!node) continue;
    const a = node.attributes || {};
    const kind = a.input_type;
    info[channel.id] = {
      type: kind ? (te(`channels.type.${kind}`) ? t(`channels.type.${kind}`) : String(kind)) : '',
      device: byId.get(a.source_device_id)?.name || a.device || node.stockwire_product_name || '',
    };
  }
  return info;
});
const channelLabel = (id) => plan.value?.channels.find((c) => c.id === id)?.label || '';

function configBody(overrides = {}) {
  return {
    utility_id: form.utility_id || null,
    rundown_id: form.rundown_id || '',
    solist_field: form.solist_field.trim() || 'Solist',
    write_field: form.write_field.trim() || 'Ljud',
    changes_field: form.changes_field.trim(),
    live_names: form.live_names,
    roles: form.roles
      .filter((r) => r.field.trim())
      .map((r) => ({ field: r.field.trim(), channel_id: r.channel_id || null })),
    ignored: plan.value?.config.ignored || [],
    ...overrides,
  };
}

function failed(err) {
  $q.notify({ type: 'negative', message: store.errors[props.listId] || err.message });
}
async function run(fn) {
  try {
    await fn();
  } catch (err) {
    failed(err);
  }
}

const saveConfig = () =>
  run(async () => {
    await store.saveConfig(props.jobId, props.listId, configBody());
    seedForm();
  });
const saveLiveNames = () =>
  run(async () => {
    const stored = plan.value.config;
    keepFormEdits = true;
    try {
      await store.saveConfig(props.jobId, props.listId, {
        utility_id: plan.value.utility_id || null,
        rundown_id: plan.value.rundown_id || '',
        solist_field: stored.solist_field,
        write_field: stored.write_field,
        changes_field: stored.changes_field ?? '',
        roles: stored.roles.map((r) => ({ field: r.field, channel_id: r.channel_id || null })),
        ignored: stored.ignored || [],
        live_names: form.live_names,
      });
      await nextTick();
    } finally {
      keepFormEdits = false;
    }
  });
const saveMicPreference = (channelId, pref) =>
  run(async () => {
    const stored = plan.value.config;
    const next = { ...(stored.mic_preferences || {}) };
    if (pref && (pref.person_key || pref.priority)) next[channelId] = pref;
    else delete next[channelId];
    keepFormEdits = true;
    try {
      await store.saveConfig(props.jobId, props.listId, {
        utility_id: plan.value.utility_id || null,
        rundown_id: plan.value.rundown_id || '',
        solist_field: stored.solist_field,
        write_field: stored.write_field,
        changes_field: stored.changes_field ?? '',
        roles: stored.roles.map((r) => ({ field: r.field, channel_id: r.channel_id || null })),
        ignored: stored.ignored || [],
        live_names: stored.live_names,
        mic_preferences: next,
      });
      await nextTick();
    } finally {
      keepFormEdits = false;
    }
  });
const saveNeed = (extra) =>
  run(async () => {
    const stored = plan.value.config;
    keepFormEdits = true;
    try {
      await store.saveConfig(props.jobId, props.listId, {
        utility_id: plan.value.utility_id || null,
        rundown_id: plan.value.rundown_id || '',
        solist_field: stored.solist_field,
        write_field: stored.write_field,
        changes_field: stored.changes_field ?? '',
        roles: stored.roles.map((r) => ({ field: r.field, channel_id: r.channel_id || null })),
        ignored: stored.ignored || [],
        live_names: stored.live_names,
        ...extra,
      });
      await nextTick();
    } finally {
      keepFormEdits = false;
    }
  });
const micTypeOptions = ['handheld', 'headset', 'lavalier', 'instrument'].map((value) => ({
  value,
  label: t(`micplan.need.types.${value}`),
}));
const setMicType = (person, value) =>
  saveNeed({ person_types: { ...(plan.value.config.person_types || {}), [person.key]: value } });
const fetchRundown = () =>
  run(async () => {
    await store.saveConfig(props.jobId, props.listId, configBody());
    await store.fetchRundown(props.jobId, props.listId);
  });
const suggest = () =>
  run(async () => {
    await store.suggest(props.jobId, props.listId);
    if (proposal.value) reviewOpen.value = true;
    else $q.notify({ type: 'info', message: t('micplan.upToDate') });
  });
const retryWrite = () => run(() => store.retryWrite(props.jobId, props.listId));

async function refreshSuggestion() {
  if (plan.value?.snapshot.song_count) await store.suggest(props.jobId, props.listId);
  else await store.load(props.jobId, props.listId);
}

const setApplicable = (channel, value) =>
  run(async () => {
    await graph.updateDevice(props.jobId, channel.id, {
      attributes: { mic_plan_applicable: !!value },
    });
    await refreshSuggestion();
  });

function performerWith(channel, manual) {
  return [...manual, ...channel.plan_names].join(', ');
}
const setPin = (person, channelId) =>
  run(async () => {
    for (const channel of plan.value.channels) {
      const without = channel.manual_names.filter(
        (n) => n.trim().replace(/\s+/g, ' ').toLowerCase() !== person.key,
      );
      const hadIt = without.length !== channel.manual_names.length;
      const target = channel.id === channelId;
      if (!hadIt && !target) continue;
      const manual = target && !hadIt ? [...without, person.display] : without;
      await graph.updateDevice(props.jobId, channel.id, {
        attributes: { performer_name: performerWith(channel, manual) || null },
      });
    }
    await refreshSuggestion();
  });

// The manual plan: choose the people who share one mic (a group). Anyone chosen who was on
// another mic by hand moves here; anyone dropped is released. The answer is a proposal, never an
// applied change, so a toast offers the review (the select stays open for more picks, so the
// dialog does not jump up on every click).
const setMicPeople = (channel, keys) =>
  run(async () => {
    const assignments = {};
    for (const [key, mic] of Object.entries(plan.value.config.manual || {})) {
      if (mic !== channel.id) assignments[key] = mic;
    }
    for (const key of keys) assignments[key] = channel.id;
    const data = await store.setManual(props.jobId, props.listId, assignments);
    if (data?.proposal) {
      $q.notify({
        type: 'info',
        message: t('micplan.manualProposed'),
        actions: [{ label: t('micplan.review'), color: 'white', handler: () => (reviewOpen.value = true) }],
      });
    }
  });
const setLocked = (locked) =>
  run(async () => {
    await store.setLocked(props.jobId, props.listId, locked);
  });
const saveVersion = (name) =>
  run(async () => {
    await store.saveVersion(props.jobId, props.listId, name);
    $q.notify({ type: 'positive', message: t('micplan.versions.saved', { name }) });
  });
const deleteVersion = (version) =>
  run(async () => {
    await store.deleteVersion(props.jobId, props.listId, version.id);
  });
const restoreVersion = (version) =>
  run(async () => {
    const data = await store.restoreVersion(props.jobId, props.listId, version.id);
    if (data?.restore_missing) {
      $q.notify({ type: 'warning', message: t('micplan.versions.missing', { n: data.restore_missing }) });
    }
    if (data?.proposal) reviewOpen.value = true;
    else $q.notify({ type: 'info', message: t('micplan.versions.nothingToChange') });
  });

const toggleIgnore = (person) =>
  run(async () => {
    const ignored = new Set(plan.value.config.ignored);
    if (person.ignored) ignored.delete(person.key);
    else ignored.add(person.key);
    await store.saveConfig(props.jobId, props.listId, configBody({ ignored: [...ignored] }));
  });

const accept = () =>
  run(async () => {
    await store.accept(props.jobId, props.listId, proposal.value.id);
    reviewOpen.value = false;
    $q.notify({ type: 'positive', message: t('micplan.accepted') });
  });
const decline = () =>
  run(async () => {
    await store.decline(props.jobId, props.listId, proposal.value.id);
    reviewOpen.value = false;
  });

const assignmentsByMic = computed(() => {
  const groups = new Map();
  for (const a of proposal.value?.assignments || []) {
    if (!groups.has(a.mic)) groups.set(a.mic, []);
    groups.get(a.mic).push(a.person);
  }
  return [...groups].map(([mic, people]) => ({ mic, people }));
});
const changedSongs = computed(() =>
  (proposal.value?.songs || []).filter((s) =>
    proposal.value.ontime_writes.some((w) => w.event_id === s.event_id),
  ),
);

function warningText(warning) {
  const d = warning.detail || {};
  return t(`micplan.warning.${warning.kind}`, {
    persons: (d.persons || []).join(', '),
    mic: d.mic || '',
    from: d.from || '',
    to: d.to || '',
    n: d.needed_mics ?? '?',
  });
}

// Shared context for the presentational sub-components (Plan/Show mode, plan data, config form and
// every action). Kept here so the section components stay thin and the logic is not duplicated.
provide('micplan', {
  jobId: props.jobId,
  listId: props.listId,
  plan,
  busy,
  mode,
  form,
  selectedUtility,
  sourceInfo,
  utilityOptions,
  rundownOptions,
  channelOptions,
  channelLabel,
  fetchStalled,
  actions: {
    saveConfig,
    fetchRundown,
    refresh,
    refreshRundowns,
    saveLiveNames,
    setApplicable,
    saveMicPreference,
    toggleIgnore,
    setPin,
    setMicPeople,
    setLocked,
    saveVersion,
    deleteVersion,
    restoreVersion,
    setMicType,
    saveNeed,
    suggest,
    openEditor,
    retryWrite,
  },
});

onMounted(async () => {
  try {
    await store.load(props.jobId, props.listId);
    seedForm();
  } catch (err) {
    failed(err);
  }
});
watch(
  () => props.listId,
  async () => {
    try {
      await store.load(props.jobId, props.listId);
      seedForm();
    } catch (err) {
      failed(err);
    }
  },
);
</script>
