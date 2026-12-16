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

    <q-toggle
      :model-value="cfg.learn"
      :label="t('presets.learn')"
      :disable="busy"
      data-testid="presets-learn"
      @update:model-value="(v) => savePresets({ learn: v })"
    />
    <div class="text-caption text-grey-7 q-mb-md">
      {{ t('presets.learnHint') }}
    </div>

    <!-- Fade between presets: ramp the chosen sections instead of snapping everything at once. -->
    <div
      class="row items-center no-wrap q-gutter-xs q-pa-xs cursor-pointer"
      data-testid="presets-fade-toggle"
      @click="fadeCollapsed = !fadeCollapsed"
    >
      <q-icon
        :name="fadeCollapsed ? 'chevron_right' : 'expand_more'"
        size="14px"
        class="cursor-pointer"
        :aria-label="fadeCollapsed ? t('presets.expand') : t('presets.collapse')"
      />
      <div class="text-subtitle2">
        {{ t('presets.fade') }}
      </div>
    </div>
    <div v-show="!fadeCollapsed">
      <div class="text-caption text-grey-7 q-mb-xs">
        {{ t('presets.fadeHint') }}
      </div>
      <q-toggle
        :model-value="cfg.fade_enabled"
        :label="t('presets.fadeEnabled')"
        :disable="busy || !fadeSupported"
        data-testid="presets-fade-enabled"
        @update:model-value="(v) => savePresets({ fade_enabled: v })"
      />
      <div class="text-caption text-grey-7 q-mb-sm">
        {{ t('presets.fadeEnabledHint') }}
      </div>
      <div
        v-if="!fadeSupported"
        class="text-caption text-warning q-mb-sm"
        data-testid="presets-fade-unsupported"
      >
        {{ t('presets.fadeUnsupported') }}
      </div>
      <div
        v-if="cfg.fade_enabled"
        class="q-ml-sm"
      >
        <div class="row items-center q-gutter-sm">
          <q-input
            :model-value="cfg.fade_ms"
            type="number"
            :min="50"
            :max="5000"
            :step="50"
            dense
            outlined
            style="width: 150px"
            :label="t('presets.fadeMs')"
            :disable="busy || !fadeSupported"
            data-testid="presets-fade-ms"
            @update:model-value="(v) => savePresets({ fade_ms: clampFadeMs(v) })"
          >
            <template #append>
              <span class="text-caption">ms</span>
            </template>
          </q-input>
        </div>
        <div class="text-caption text-grey-7 q-mt-xs">
          {{ t('presets.fadeMsHint') }}
        </div>
        <div class="text-subtitle2 q-mt-sm">
          {{ t('presets.fadeSections') }}
        </div>
        <div class="text-caption text-grey-7 q-mb-xs">
          {{ t('presets.fadeSectionsHint') }}
        </div>
        <div
          class="row q-gutter-x-md q-gutter-y-xs"
          data-testid="presets-fade-sections"
        >
          <q-checkbox
            v-for="opt in fadeSectionOptions"
            :key="opt.value"
            :model-value="fadeSections.includes(opt.value)"
            :label="opt.label"
            dense
            :disable="busy || !fadeSupported"
            :data-testid="`presets-fade-${opt.value}`"
            @update:model-value="(v) => toggleFadeSection(opt.value, v)"
          />
        </div>
      </div>
    </div>

    <!-- Which parts of a channel a preset may touch. The list decides, once. -->
    <div
      class="row items-center no-wrap q-gutter-xs q-pa-xs cursor-pointer"
      data-testid="presets-scope-toggle"
      @click="scopeCollapsed = !scopeCollapsed"
    >
      <q-icon
        :name="scopeCollapsed ? 'chevron_right' : 'expand_more'"
        size="14px"
        class="cursor-pointer"
        :aria-label="scopeCollapsed ? t('presets.expand') : t('presets.collapse')"
      />
      <div class="text-subtitle2">
        {{ t('presets.scope') }}
      </div>
    </div>
    <div v-show="!scopeCollapsed">
      <div class="text-caption text-grey-7 q-mb-xs">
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
        data-edit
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
    </div>

    <!-- Common baseline: captured ONCE and used for all mics (or a selection). Collapsible: the
         header keeps the capture status visible at a glance and the chevron folds the body. -->
    <q-card
      flat
      bordered
      class="q-mb-md"
      data-testid="presets-common"
    >
      <div
        class="row items-center no-wrap q-gutter-xs q-pa-sm cursor-pointer"
        data-testid="presets-common-toggle"
        @click="commonCollapsed = !commonCollapsed"
      >
        <q-icon
          :name="commonCollapsed ? 'chevron_right' : 'expand_more'"
          size="14px"
          class="cursor-pointer"
          :aria-label="commonCollapsed ? t('presets.expand') : t('presets.collapse')"
        />
        <div class="text-subtitle2">
          {{ t('presets.common') }}
        </div>
        <q-space />
        <div class="text-caption text-grey-7 ellipsis col">
          <template v-if="common">
            {{ t('presets.capturedFrom', { source: common.source, when: when(common.captured_at) }) }}
            <q-badge
              v-if="common.stale"
              color="warning"
              text-color="dark"
              :label="t('presets.outOfDate')"
            />
          </template>
          <span
            v-else
            class="text-grey-7"
          >{{ t('presets.none') }}</span>
        </div>
      </div>
      <q-card-section v-show="!commonCollapsed">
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
              @click="emit('edit', 'common', '', t('presets.common'))"
            />
            <q-btn
              v-if="common"
              flat
              dense
              round
              color="negative"
              icon="delete"
              data-edit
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
          data-edit
          class="q-mt-sm"
          :label="t('presets.saveCommon')"
          :disable="busy || !commonDirty"
          data-testid="presets-save-common"
          @click="saveCommon"
        />
      </q-card-section>
    </q-card>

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
import { computed, inject, ref, toRef, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useMicPlanStore } from '@/stores/micplan';
import { usePresetState } from '@/composables/usePresetState';

const props = defineProps({
  jobId: { type: String, required: true },
  listId: { type: String, required: true },
});

const { t } = useI18n();
const $q = useQuasar();
const store = useMicPlanStore();

const {
  plan,
  presets,
  cfg,
  busy,
  canCapture,
  fadeSupported,
  common,
  mics,
  micOptions,
  when,
} = usePresetState(toRef(props, 'listId'));
const scopes = computed(() => presets.value.scopes || []);

// Mode-aware collapse for the verbose sub-sections. In Show mode they start collapsed (you are
// operating live, not editing the verbose config); in Plan mode they start expanded. A mode switch
// re-applies the default so the form always opens in the sensible state. Manual collapse/expand within
// a mode still works — this only resets the default when the mode changes.
const ctx = inject('micplan', null);
const showMode = () => ctx?.mode.value === 'show';
const fadeCollapsed = ref(showMode());
const scopeCollapsed = ref(showMode());
const commonCollapsed = ref(showMode());
if (ctx) {
  watch(ctx.mode, (m) => {
    const s = m === 'show';
    fadeCollapsed.value = s;
    scopeCollapsed.value = s;
    commonCollapsed.value = s;
  });
}

// --- fade between presets: which sections to ramp, and for how long --------------------------
// Sections a preset may ramp. Offered here are the processing sections; a console that cannot set a
// section live (e.g. a Qu's EQ bands) is snapped by Link instead. The default is EQ only: the most
// audible part of a swap and the smallest section, so it fades smoothest.
const fadeSectionOptions = [
  { value: 'eq', label: t('presets.editor.section.eq') },
  { value: 'dyn', label: t('presets.editor.section.dyn') },
  { value: 'gate', label: t('presets.editor.section.gate') },
  { value: 'headamp', label: t('presets.editor.section.headamp') },
  { value: 'delay', label: t('presets.editor.section.delay') },
];
const fadeSections = ref(['eq']);

function clampFadeMs(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return 400;
  return Math.min(5000, Math.max(50, Math.round(n)));
}

function toggleFadeSection(value, on) {
  const next = on
    ? [...new Set([...fadeSections.value, value])]
    : fadeSections.value.filter((s) => s !== value);
  // Never leave the fade with no sections: with none it would just snap, so keep at least one.
  if (next.length === 0) return;
  fadeSections.value = next;
  savePresets({ fade_sections: [...next] });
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

function seed() {
  if (!plan.value) return;
  scopeMask.value = cfg.value.scope;
  commonMode.value = cfg.value.common_channel_ids == null ? 'all' : 'selected';
  commonIds.value = [...(cfg.value.common_channel_ids || [])];
  fadeSections.value = [...(cfg.value.fade_sections || ['eq'])];
}
// Re-seed the unsaved scope / common-baseline selection only when the SAVED values change (a
// co-editor saved, or this client did). Seeding on every plan update threw away a half-made selection
// whenever anything else happened on the job (a capture answered, a cue reported), which also left
// the Save button greyed out under the user's hands.
watch(
  () =>
    plan.value
      ? JSON.stringify([
          cfg.value.scope,
          cfg.value.common_channel_ids,
          cfg.value.fade_sections,
        ])
      : '',
  seed,
  { immediate: true },
);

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
const emit = defineEmits(['edit']);
</script>
