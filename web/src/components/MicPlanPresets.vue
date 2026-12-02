<template>
  <section
    v-if="plan"
    class="q-mt-lg"
    data-testid="micplan-presets"
  >
    <div class="text-subtitle1">
      {{ t('presets.title') }}
    </div>
    <div class="text-caption text-grey-7 q-mb-sm">
      {{ t('presets.hint') }}
    </div>

    <q-banner
      v-if="!live"
      dense
      rounded
      class="bg-warning text-dark q-mb-sm"
      data-testid="presets-needs-live"
    >
      {{ t('presets.needsLive') }}
    </q-banner>

    <!-- Master switch. Off by default; it saves at once (a kill switch should not wait). -->
    <q-toggle
      :model-value="cfg.enabled"
      :label="t('presets.enabled')"
      :disable="busy"
      data-testid="presets-enabled"
      @update:model-value="(v) => savePresets({ enabled: v })"
    />
    <div class="text-caption text-grey-7 q-mb-sm">
      {{ t('presets.enabledHint') }}
    </div>
    <q-toggle
      :model-value="cfg.reapply_same"
      :label="t('presets.reapplySame')"
      :disable="busy"
      data-testid="presets-reapply"
      @update:model-value="(v) => savePresets({ reapply_same: v })"
    />
    <div class="text-caption text-grey-7 q-mb-md">
      {{ t('presets.reapplySameHint') }}
    </div>

    <!-- Which parts of a channel a preset may touch. The list decides, once. -->
    <div class="text-subtitle2">
      {{ t('presets.scope') }}
    </div>
    <div class="text-caption text-grey-7">
      {{ t('presets.scopeHint') }}
    </div>
    <div
      v-if="scopes.length"
      class="row q-gutter-x-md q-mb-xs"
      data-testid="presets-scope"
    >
      <q-checkbox
        v-for="item in scopes"
        :key="item.bit"
        :model-value="(scopeMask & item.bit) !== 0"
        :label="item.name"
        dense
        :data-testid="`presets-scope-${item.name}`"
        @update:model-value="(v) => toggleScope(item.bit, v)"
      />
    </div>
    <div
      v-else
      class="text-caption text-warning q-mb-xs"
      data-testid="presets-no-scopes"
    >
      {{ t('presets.noScopes') }}
    </div>
    <q-btn
      v-if="scopes.length"
      flat
      dense
      no-caps
      color="primary"
      icon="save"
      :label="t('presets.saveScope')"
      :disable="busy || scopeMask === cfg.scope || scopeMask === 0"
      class="q-mb-md"
      data-testid="presets-save-scope"
      @click="savePresets({ scope: scopeMask })"
    />
    <div
      v-else
      class="q-mb-md"
    />

    <!-- Common baseline: captured ONCE and used for all mics (or a selection) -->
    <q-card
      flat
      bordered
      class="q-mb-md"
      data-testid="presets-common"
    >
      <q-card-section>
        <div class="text-subtitle2">
          {{ t('presets.common') }}
        </div>
        <div class="text-caption text-grey-7 q-mb-sm">
          {{ t('presets.commonHint') }}
        </div>
        <div
          class="text-body2 q-mb-sm"
          data-testid="presets-common-status"
        >
          <template v-if="common">
            {{ t('presets.capturedFrom', { source: common.source, when: when(common.captured_at) }) }}
            <q-badge
              v-if="common.stale"
              color="warning"
              text-color="dark"
              :label="t('presets.outOfDate')"
              data-testid="presets-common-stale"
            />
          </template>
          <span
            v-else
            class="text-grey-7"
          >{{ t('presets.none') }}</span>
        </div>
        <div class="row q-col-gutter-sm items-center">
          <div class="col-12 col-sm-6">
            <q-select
              v-model="referenceMic"
              :options="micOptions"
              emit-value
              map-options
              outlined
              dense
              :label="t('presets.readFrom')"
              data-testid="presets-common-source"
            />
          </div>
          <div class="col-12 col-sm-6">
            <q-btn
              color="primary"
              no-caps
              icon="mic"
              :label="t('presets.captureCommon')"
              :disable="!canCapture || !referenceMic"
              data-testid="presets-capture-common"
              @click="capture({ kind: 'common', channel_id: referenceMic })"
            />
            <q-btn
              v-if="common"
              flat
              dense
              round
              color="primary"
              icon="edit"
              class="q-ml-sm"
              :aria-label="t('presets.edit')"
              data-testid="presets-edit-common"
              @click="openEditor('common', '', t('presets.common'))"
            />
            <q-btn
              v-if="common"
              flat
              dense
              round
              color="negative"
              icon="delete"
              class="q-ml-xs"
              :aria-label="t('presets.remove')"
              :disable="busy"
              data-testid="presets-delete-common"
              @click="remove('common', 'common')"
            />
          </div>
        </div>
        <!-- Which mics the common baseline covers -->
        <q-option-group
          v-model="commonMode"
          :options="[
            { label: t('presets.commonAll'), value: 'all' },
            { label: t('presets.commonSelected'), value: 'selected' },
          ]"
          type="radio"
          dense
          class="q-mt-sm"
          data-testid="presets-common-mode"
        />
        <q-select
          v-if="commonMode === 'selected'"
          v-model="commonIds"
          :options="micOptions"
          emit-value
          map-options
          multiple
          use-chips
          outlined
          dense
          class="q-mt-sm"
          :label="t('presets.commonWhich')"
          data-testid="presets-common-which"
        />
        <q-btn
          flat
          dense
          no-caps
          color="primary"
          icon="save"
          class="q-mt-sm"
          :label="t('presets.saveCommon')"
          :disable="busy || !commonDirty"
          data-testid="presets-save-common"
          @click="saveCommon"
        />
      </q-card-section>
    </q-card>

    <!-- A mic's own baseline overrides the common one -->
    <div class="text-subtitle2">
      {{ t('presets.mics') }}
    </div>
    <div class="text-caption text-grey-7 q-mb-xs">
      {{ t('presets.micsHint') }}
    </div>
    <q-list
      v-if="mics.length"
      bordered
      separator
      class="q-mb-md"
      data-testid="presets-mics"
    >
      <q-item
        v-for="mic in mics"
        :key="mic.id"
        :data-testid="`presets-mic-${mic.number}`"
      >
        <q-item-section>
          <q-item-label>{{ mic.label }} <span class="text-grey-6">#{{ mic.number }}</span></q-item-label>
          <q-item-label
            caption
            :class="mic.state === 'none' ? 'text-warning' : ''"
          >
            {{ mic.text }}
          </q-item-label>
        </q-item-section>
        <q-item-section side>
          <div class="row no-wrap">
            <q-btn
              flat
              dense
              no-caps
              color="primary"
              icon="mic"
              :label="$q.screen.lt.sm ? '' : t('presets.capture')"
              :aria-label="t('presets.capture')"
              :disable="!canCapture"
              :data-testid="`presets-capture-mic-${mic.number}`"
              @click="capture({ kind: 'baseline', channel_id: mic.id })"
            />
            <q-btn
              v-if="mic.own"
              flat
              dense
              round
              color="primary"
              icon="edit"
              :aria-label="t('presets.edit')"
              :data-testid="`presets-edit-mic-${mic.number}`"
              @click="openEditor('baseline', mic.id, mic.label)"
            />
            <q-btn
              v-if="mic.own"
              flat
              dense
              round
              color="negative"
              icon="delete"
              :aria-label="t('presets.remove')"
              :disable="busy"
              :data-testid="`presets-delete-mic-${mic.number}`"
              @click="remove('baseline', mic.id)"
            />
          </div>
        </q-item-section>
      </q-item>
    </q-list>
    <div
      v-else
      class="text-caption text-grey-7 q-mb-md"
    >
      {{ t('presets.noMics') }}
    </div>

    <!-- Person presets, captured from the console while the person is on a mic -->
    <div class="text-subtitle2">
      {{ t('presets.people') }}
    </div>
    <div class="text-caption text-grey-7 q-mb-xs">
      {{ t('presets.peopleHint') }}
    </div>
    <q-list
      v-if="plan.people.length"
      bordered
      separator
      class="q-mb-md"
      data-testid="presets-people"
    >
      <q-item
        v-for="person in plan.people"
        :key="person.key"
        class="items-center"
        :data-testid="`presets-person-${person.key}`"
      >
        <q-item-section>
          <q-item-label>{{ person.display }}</q-item-label>
          <q-item-label caption>
            <template v-if="stored[person.key]">
              {{ t('presets.capturedFrom', { source: stored[person.key].source, when: when(stored[person.key].captured_at) }) }}
              <q-badge
                v-if="stored[person.key].stale"
                color="warning"
                text-color="dark"
                :label="t('presets.outOfDate')"
              />
            </template>
            <template v-else>
              {{ t('presets.none') }}
            </template>
          </q-item-label>
        </q-item-section>
        <q-item-section class="col-12 col-sm-5">
          <q-select
            v-model="personMic[person.key]"
            :options="micOptions"
            emit-value
            map-options
            outlined
            dense
            :label="t('presets.readFrom')"
            :data-testid="`presets-person-source-${person.key}`"
          />
        </q-item-section>
        <q-item-section side>
          <div class="row no-wrap">
            <q-btn
              flat
              dense
              no-caps
              color="primary"
              icon="tune"
              :label="$q.screen.lt.sm ? '' : t('presets.capture')"
              :aria-label="t('presets.capture')"
              :disable="!canCapture || !personMic[person.key]"
              :data-testid="`presets-capture-person-${person.key}`"
              @click="capture({ kind: 'person', key: person.key, channel_id: personMic[person.key] })"
            />
            <q-btn
              v-if="stored[person.key]"
              flat
              dense
              round
              color="primary"
              icon="edit"
              :aria-label="t('presets.edit')"
              :data-testid="`presets-edit-person-${person.key}`"
              @click="openEditor('person', person.key, person.display)"
            />
            <q-btn
              v-if="stored[person.key]"
              flat
              dense
              round
              color="negative"
              icon="delete"
              :aria-label="t('presets.remove')"
              :disable="busy"
              :data-testid="`presets-delete-person-${person.key}`"
              @click="remove('person', person.key)"
            />
          </div>
        </q-item-section>
      </q-item>
    </q-list>
    <div
      v-else
      class="text-caption text-grey-7 q-mb-md"
    >
      {{ t('presets.noPeople') }}
    </div>

    <PresetEditorDialog
      v-model="editor.open"
      :job-id="jobId"
      :list-id="listId"
      :kind="editor.kind"
      :key-name="editor.key"
      :title="editor.title"
      :reference-mic="referenceMic"
      :can-describe="canCapture"
    />

    <!-- What just happened -->
    <div
      v-if="presets.pending"
      class="text-caption q-mb-xs"
      data-testid="presets-pending"
    >
      <q-spinner
        size="xs"
        class="q-mr-xs"
      />
      {{ t('presets.reading', { what: presets.pending.label }) }}
    </div>
    <q-banner
      v-if="presets.last_capture"
      dense
      rounded
      :class="presets.last_capture.ok ? 'bg-positive text-white' : 'bg-negative text-white'"
      class="q-mb-sm"
      data-testid="presets-last-capture"
    >
      <template v-if="presets.last_capture.ok">
        {{ t('presets.captured', { what: presets.last_capture.label }) }}
      </template>
      <template v-else>
        {{ t('presets.captureFailed') }}: {{ presets.last_capture.error }}
      </template>
    </q-banner>
    <div
      v-if="presets.report"
      class="text-caption"
      data-testid="presets-report"
    >
      <div class="text-weight-medium">
        {{ t('presets.lastCue', { title: presets.report.title || presets.report.event_id || '—' }) }}
      </div>
      <div
        v-for="(item, i) in presets.report.applied"
        :key="`a${i}`"
      >
        {{ t('presets.reportApplied', { mic: item.mic, person: item.person, status: item.status }) }}
      </div>
      <div
        v-for="(item, i) in presets.report.restored"
        :key="`r${i}`"
      >
        {{ t('presets.reportRestored', { mic: item.mic, status: item.status }) }}
      </div>
      <div
        v-for="(item, i) in presets.report.problems"
        :key="`p${i}`"
        class="text-negative"
      >
        {{ t('presets.reportProblem', { mic: item.mic, what: item.what || '' }) }}
      </div>
    </div>
  </section>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useMicPlanStore } from '@/stores/micplan';
import PresetEditorDialog from '@/components/PresetEditorDialog.vue';

const props = defineProps({
  jobId: { type: String, required: true },
  listId: { type: String, required: true },
});

const { t } = useI18n();
const $q = useQuasar();
const store = useMicPlanStore();

const plan = computed(() => store.plans[props.listId] || null);
const presets = computed(() => plan.value?.presets || {});
const cfg = computed(
  () => plan.value?.config.presets || { enabled: false, scope: 24, reapply_same: false },
);
const busy = computed(() => !!store.busy[props.listId]);
const live = computed(() => plan.value?.config.live_names !== false);
const scopes = computed(() => presets.value.scopes || []);
const common = computed(() => presets.value.common || null);
const stored = computed(() => presets.value.people || {});
const utility = computed(
  () => plan.value?.utilities.find((u) => u.id === plan.value.utility_id) || null,
);
// A capture reads the console, so it needs a connected Link and none already running.
const canCapture = computed(() => !!utility.value?.connected && !busy.value && !presets.value.pending);

const mics = computed(() =>
  (plan.value?.channels || [])
    .filter((c) => c.applicable)
    .map((c) => {
      const own = presets.value.baselines?.[c.id];
      const covered =
        common.value && (cfg.value.common_channel_ids == null || cfg.value.common_channel_ids.includes(c.id));
      let state = 'none';
      let text = t('presets.micNone');
      if (own) {
        state = 'own';
        text = t('presets.micOwn', { when: when(own.captured_at) }) + (own.stale ? ` · ${t('presets.outOfDate')}` : '');
      } else if (covered) {
        state = 'common';
        text = t('presets.micCommon');
      }
      return { id: c.id, number: c.number, label: c.label, own: !!own, state, text };
    }),
);
const micOptions = computed(() =>
  (plan.value?.channels || []).map((c) => ({ label: `${c.label} (#${c.number})`, value: c.id })),
);

function when(iso) {
  if (!iso) return '—';
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString();
}

// --- the scope: an OR of the console's own bits ---------------------------------------------
const scopeMask = ref(24);
// --- the common baseline: reference mic, and which mics it covers ---------------------------
const commonSource = ref(null);
// Until one is picked, read from the first mic: ticking mics must not leave the select empty.
const referenceMic = computed({
  get: () => commonSource.value || mics.value[0]?.id || null,
  set: (value) => {
    commonSource.value = value;
  },
});
const commonMode = ref('all');
const commonIds = ref([]);
const personMic = reactive({});

function seed() {
  if (!plan.value) return;
  scopeMask.value = cfg.value.scope;
  commonMode.value = cfg.value.common_channel_ids == null ? 'all' : 'selected';
  commonIds.value = [...(cfg.value.common_channel_ids || [])];
  for (const person of plan.value.people) {
    // default to the mic the plan put them on: that is where their sound is set up
    if (!personMic[person.key]) {
      personMic[person.key] = person.pin_channel_id || person.accepted_channel_id || null;
    }
  }
}
watch(
  () => [plan.value?.updated_at, plan.value?.people.length],
  seed,
  { immediate: true },
);

// The preset editor (a person's preset, the common baseline or a mic's own baseline).
const editor = reactive({ open: false, kind: 'person', key: '', title: '' });
function openEditor(kind, key, title) {
  Object.assign(editor, { open: true, kind, key, title });
}

function toggleScope(bit, on) {
  scopeMask.value = on ? scopeMask.value | bit : scopeMask.value & ~bit;
}

const commonDirty = computed(() => {
  const saved = cfg.value.common_channel_ids;
  if (commonMode.value === 'all') return saved != null;
  return saved == null || [...saved].sort().join() !== [...commonIds.value].sort().join();
});

// --- saving: the STORED config with only the presets block changed --------------------------
// The presets controls save by themselves and must not drag along (or wipe) edits still being typed
// in the connection form above, so the body is built from the stored config, not from that form.
function storedBody(presetsPatch) {
  const c = plan.value.config;
  return {
    utility_id: plan.value.utility_id || null,
    rundown_id: plan.value.rundown_id || '',
    solist_field: c.solist_field,
    write_field: c.write_field,
    changes_field: c.changes_field ?? '',
    roles: c.roles.map((r) => ({ field: r.field, channel_id: r.channel_id || null })),
    ignored: c.ignored || [],
    live_names: c.live_names !== false,
    presets: { ...cfg.value, ...presetsPatch },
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

const savePresets = (patch) =>
  run(() => store.saveConfig(props.jobId, props.listId, storedBody(patch)));
const saveCommon = () =>
  run(() =>
    store.saveConfig(
      props.jobId,
      props.listId,
      storedBody({ common_channel_ids: commonMode.value === 'all' ? null : [...commonIds.value] }),
    ),
  );
const capture = (body) => run(() => store.capturePreset(props.jobId, props.listId, body));
const remove = (kind, key) => run(() => store.deletePreset(props.jobId, props.listId, kind, key));
</script>
