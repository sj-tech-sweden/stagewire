<template>
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => emit('update:modelValue', v)"
    @show="load"
  >
    <q-card
      class="column no-wrap editor-card"
      data-testid="preset-editor"
    >
      <q-card-section class="row items-center q-pb-none">
        <div class="text-h6">
          {{ t('presets.editor.title', { name: title }) }}
        </div>
        <q-space />
        <q-btn
          flat
          round
          dense
          icon="close"
          :aria-label="t('micplan.close')"
          @click="emit('update:modelValue', false)"
        />
      </q-card-section>

      <q-tabs
        v-model="tab"
        dense
        align="left"
        class="text-grey-7"
        active-color="primary"
        indicator-color="primary"
      >
        <q-tab
          v-for="id in tabs"
          :key="id"
          :name="id"
          :label="t(`presets.editor.section.${id}`)"
          :data-testid="`preset-tab-${id}`"
        />
      </q-tabs>
      <q-separator />

      <q-card-section class="scroll col">
        <!-- Ranges are read from the console by themselves; this only shows while that is pending
             or when it could not be done (Link offline, console off). -->
        <q-banner
          v-if="loaded && !described"
          dense
          rounded
          class="bg-warning text-dark q-mb-sm"
          data-testid="preset-editor-undescribed"
        >
          <template v-if="reading">
            <q-spinner
              size="xs"
              class="q-mr-xs"
            />
            {{ t('presets.editor.reading') }}
          </template>
          <template v-else>
            {{ t('presets.editor.undescribed') }}
          </template>
          <template
            v-if="!reading"
            #action
          >
            <q-btn
              flat
              no-caps
              :label="t('presets.editor.retry')"
              :disable="!canDescribe"
              data-testid="preset-editor-describe"
              @click="describe"
            />
          </template>
        </q-banner>
        <q-banner
          v-if="error"
          dense
          rounded
          class="bg-negative text-white q-mb-sm"
          data-testid="preset-editor-error"
        >
          {{ error }}
        </q-banner>
        <div
          v-if="!loaded"
          class="text-center q-pa-md"
        >
          <q-spinner color="primary" />
        </div>

        <q-tab-panels
          v-else
          v-model="tab"
          class="bg-transparent"
        >
          <!-- EQ: a graph with one draggable handle per band, and knobs for the selected one -->
          <q-tab-panel
            v-if="has('eq')"
            name="eq"
            class="q-pa-none"
            data-testid="preset-editor-eq"
          >
            <q-toggle
              v-if="isBool('eq', 'on')"
              :model-value="val('eq', 'on')"
              :label="t('presets.editor.param.on')"
              data-testid="preset-param-eq-on"
              @update:model-value="(v) => setValue('eq', 'on', v)"
            />
            <EqGraph
              :bands="bands"
              :selected="selectedBand"
              :gain-min="gainRange.min"
              :gain-max="gainRange.max"
              :label="t('presets.editor.section.eq')"
              testid="eq-graph"
              @select="(i) => (selectedBand = i)"
              @change="moveBand"
            />
            <div class="text-caption text-grey-7 q-mt-xs">
              {{ t('presets.editor.eqHint') }}
            </div>
            <div
              v-if="band"
              class="q-mt-sm"
            >
              <q-btn-toggle
                :model-value="selectedBand"
                dense
                no-caps
                toggle-color="primary"
                :options="bands.map((b) => ({ label: t('presets.editor.band', { n: b.index + 1 }), value: b.index }))"
                class="q-mb-sm"
                @update:model-value="(i) => (selectedBand = i)"
              />
              <div class="row items-start justify-center q-gutter-md">
                <RotaryKnob
                  v-for="p in ['freq', 'gain', 'q']"
                  :key="p"
                  :model-value="band[p]"
                  v-bind="knobProps('eq', `bands.${band.index}.${p}`)"
                  :label="paramLabel('eq', p)"
                  :testid="`preset-knob-eq-bands.${band.index}.${p}`"
                  @update:model-value="(v) => setValue('eq', `bands.${band.index}.${p}`, v)"
                />
              </div>
            </div>
          </q-tab-panel>

          <!-- Compressor -->
          <q-tab-panel
            v-if="has('dyn')"
            name="dyn"
            class="q-pa-none"
            data-testid="preset-editor-dyn"
          >
            <div class="row items-center q-gutter-md q-mb-sm">
              <q-toggle
                v-if="isBool('dyn', 'on')"
                :model-value="val('dyn', 'on')"
                :label="t('presets.editor.param.on')"
                data-testid="preset-param-dyn-on"
                @update:model-value="(v) => setValue('dyn', 'on', v)"
              />
              <q-toggle
                v-if="isBool('dyn', 'softKnee')"
                :model-value="val('dyn', 'softKnee')"
                :label="t('presets.editor.param.softKnee')"
                data-testid="preset-param-dyn-softKnee"
                @update:model-value="(v) => setValue('dyn', 'softKnee', v)"
              />
            </div>
            <div class="row items-start q-gutter-md">
              <DynamicsCurve
                kind="comp"
                :thr="val('dyn', 'thr') ?? -20"
                :ratio="val('dyn', 'ratio') ?? 1"
                :knee="val('dyn', 'knee') ?? 0"
                :makeup="val('dyn', 'gain') ?? 0"
                :low="curveLow('dyn')"
                :label="t('presets.editor.section.dyn')"
                testid="dyn-curve"
              />
              <div class="row q-gutter-sm col">
                <RotaryKnob
                  v-for="key in present('dyn', ['thr', 'ratio', 'attack', 'release', 'gain', 'knee'])"
                  :key="key"
                  :model-value="val('dyn', key)"
                  v-bind="knobProps('dyn', key)"
                  :label="paramLabel('dyn', key)"
                  :testid="`preset-knob-dyn-${key}`"
                  @update:model-value="(v) => setValue('dyn', key, v)"
                />
              </div>
            </div>
          </q-tab-panel>

          <!-- Gate -->
          <q-tab-panel
            v-if="has('gate')"
            name="gate"
            class="q-pa-none"
            data-testid="preset-editor-gate"
          >
            <q-toggle
              v-if="isBool('gate', 'on')"
              :model-value="val('gate', 'on')"
              :label="t('presets.editor.param.on')"
              class="q-mb-sm"
              data-testid="preset-param-gate-on"
              @update:model-value="(v) => setValue('gate', 'on', v)"
            />
            <div class="row items-start q-gutter-md">
              <DynamicsCurve
                kind="gate"
                :thr="val('gate', 'thr') ?? -40"
                :range="val('gate', 'range') ?? 30"
                :low="curveLow('gate')"
                :label="t('presets.editor.section.gate')"
                testid="gate-curve"
              />
              <div class="row q-gutter-sm col">
                <RotaryKnob
                  v-for="key in present('gate', ['thr', 'range', 'attack', 'hold', 'release'])"
                  :key="key"
                  :model-value="val('gate', key)"
                  v-bind="knobProps('gate', key)"
                  :label="paramLabel('gate', key)"
                  :testid="`preset-knob-gate-${key}`"
                  @update:model-value="(v) => setValue('gate', key, v)"
                />
              </div>
            </div>
          </q-tab-panel>
        </q-tab-panels>

        <!-- Exact values: for typing a number, and the only controls a screen reader needs -->
        <div
          v-if="loaded"
          class="q-mt-md"
        >
          <div class="text-caption text-grey-7 q-mb-xs">
            {{ t('presets.editor.exact') }}
          </div>
          <div class="row q-col-gutter-xs">
            <div
              v-for="param in exactParams"
              :key="param.key"
              class="col-6 col-sm-4"
            >
              <q-input
                :model-value="val(tab, param.key)"
                type="number"
                outlined
                dense
                :label="param.label"
                :suffix="param.unit"
                :min="param.min"
                :max="param.max"
                :step="param.step"
                :data-testid="`preset-param-${tab}-${param.key}`"
                @update:model-value="(v) => setValue(tab, param.key, v, true)"
                @blur="commitTyped(tab, param.key)"
              />
            </div>
          </div>
          <div class="text-caption text-grey-6 q-mt-xs">
            {{ t('presets.editor.rounding') }}
          </div>
        </div>
      </q-card-section>

      <q-separator />
      <q-card-actions align="right">
        <q-btn
          flat
          no-caps
          :label="t('micplan.close')"
          @click="emit('update:modelValue', false)"
        />
        <q-btn
          color="primary"
          no-caps
          icon="save"
          :label="t('presets.editor.save')"
          :disable="busy || !changedCount"
          data-testid="preset-editor-save"
          @click="save"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useMicPlanStore } from '@/stores/micplan';
import { clamp, prefersLog, snap } from '@/utils/mixerGraphs';
import EqGraph from '@/components/EqGraph.vue';
import RotaryKnob from '@/components/RotaryKnob.vue';
import DynamicsCurve from '@/components/DynamicsCurve.vue';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  jobId: { type: String, required: true },
  listId: { type: String, required: true },
  kind: { type: String, default: 'person' },
  keyName: { type: String, default: '' },
  title: { type: String, default: '' },
  // A mic to read the console's parameter descriptions from (any mic of the list will do).
  referenceMic: { type: String, default: null },
  canDescribe: { type: Boolean, default: false },
});
const emit = defineEmits(['update:modelValue']);

const { t, te } = useI18n();
const $q = useQuasar();
const store = useMicPlanStore();

const loaded = ref(false);
const original = ref({});
const definitions = ref(null);
const edits = ref({});
const error = ref('');
const tab = ref('eq');
const selectedBand = ref(0);
const reading = ref(false);
let readTimer = null;

const busy = computed(() => !!store.busy[props.listId]);
const described = computed(() => !!definitions.value);
const plan = computed(() => store.plans[props.listId] || null);

// The sections the editor offers. The high-pass filter and the sidechain / parallel settings are left
// out on purpose (see docs/person-presets.md).
const ALL_TABS = ['eq', 'dyn', 'gate'];
const tabs = computed(() => ALL_TABS.filter((id) => has(id)));
const has = (section) => !!original.value[section];
const HIDDEN = /^(filter\.|parallel\.|processingType)/;

// What a console typically allows, used only until its own ranges have been read.
const FALLBACK = {
  eq: { freq: { min: 20, max: 20000 }, gain: { min: -15, max: 15, delta: 0.5 }, q: { min: 0.1, max: 10 } },
  dyn: {
    thr: { min: -60, max: 0, delta: 0.1 },
    ratio: { min: 1, max: 20, delta: 0.1 },
    attack: { min: 0.03, max: 300 },
    release: { min: 50, max: 2000 },
    gain: { min: -20, max: 20, delta: 0.5 },
    knee: { min: 0, max: 30 },
  },
  gate: {
    thr: { min: -72, max: 18, delta: 0.1 },
    range: { min: 0, max: 60, delta: 0.5 },
    attack: { min: 0.05, max: 300 },
    hold: { min: 0, max: 2000 },
    release: { min: 5, max: 2000 },
  },
};

const val = (section, key) => edits.value[section]?.[key] ?? original.value[section]?.[key];
const isBool = (section, key) => typeof original.value[section]?.[key] === 'boolean';
const present = (section, keys) => keys.filter((k) => typeof original.value[section]?.[k] === 'number');

function limits(section, key) {
  // the band parameters share one description: bands.N.gain -> the "gain" fallback
  const base = key.replace(/^bands\.\d+\./, '');
  return definitions.value?.[section]?.[key] || FALLBACK[section]?.[base] || {};
}
function knobProps(section, key) {
  const l = limits(section, key);
  const min = typeof l.min === 'number' ? l.min : 0;
  const max = typeof l.max === 'number' ? l.max : 100;
  return {
    min,
    max,
    step: typeof l.delta === 'number' ? l.delta : 0,
    unit: (l.unit || '').trim(),
    log: prefersLog({ min, max }),
  };
}
function paramLabel(section, key) {
  const base = key.replace(/^bands\.\d+\./, '');
  const path = `presets.editor.param.${base}`;
  return te(path) ? t(path) : limits(section, key).title || base;
}

function setValue(section, key, value, fromInput = false) {
  const boolean = typeof original.value[section][key] === 'boolean';
  let next = boolean ? !!value : value === '' || value === null ? NaN : Number(value);
  if (!boolean && !Number.isNaN(next) && !fromInput) {
    // dragged and turned values are held to the console's range and step. A typed value is left as
    // typed until the field loses focus (see ``commitTyped``): rewriting half a number mid-typing
    // ("-", "1" on the way to "18") would make typing impossible.
    const l = limits(section, key);
    next = snap(next, { min: l.min ?? -Infinity, max: l.max ?? Infinity, step: l.delta });
  }
  const copy = { ...(edits.value[section] || {}) };
  if (Number.isNaN(next) || next === original.value[section][key]) delete copy[key];
  else copy[key] = next;
  edits.value = { ...edits.value, [section]: copy };
}
// A typed number is held inside the console's range once the field is left (and again at save).
function commitTyped(section, key) {
  const typed = edits.value[section]?.[key];
  if (typeof typed !== 'number') return;
  const l = limits(section, key);
  const held = clamp(typed, l.min ?? -Infinity, l.max ?? Infinity);
  if (held !== typed) setValue(section, key, held);
}
const changedCount = computed(() =>
  Object.values(edits.value).reduce((n, section) => n + Object.keys(section).length, 0),
);

// --- EQ bands ------------------------------------------------------------------------------------
const bands = computed(() => {
  const indexes = new Set();
  for (const key of Object.keys(original.value.eq || {})) {
    const m = /^bands\.(\d+)\./.exec(key);
    if (m) indexes.add(Number(m[1]));
  }
  const on = val('eq', 'on') !== false;
  return [...indexes]
    .sort((a, b) => a - b)
    .filter((i) => ['freq', 'gain', 'q'].every((p) => typeof val('eq', `bands.${i}.${p}`) === 'number'))
    .map((i) => ({
      index: i,
      freq: val('eq', `bands.${i}.freq`),
      gain: val('eq', `bands.${i}.gain`),
      q: val('eq', `bands.${i}.q`),
      on,
    }));
});
const band = computed(() => bands.value.find((b) => b.index === selectedBand.value) || bands.value[0] || null);
const gainRange = computed(() => {
  const l = limits('eq', `bands.${band.value?.index ?? 0}.gain`);
  return { min: l.min ?? -15, max: l.max ?? 15 };
});
function moveBand(change) {
  for (const p of ['freq', 'gain', 'q']) {
    if (typeof change[p] === 'number') setValue('eq', `bands.${change.index}.${p}`, change[p]);
  }
}
const curveLow = (section) => {
  const thr = val(section, 'thr');
  // keep the threshold comfortably inside the graph, in 12 dB steps
  return Math.min(-60, Math.floor(((typeof thr === 'number' ? thr : -60) - 12) / 12) * 12);
};

// All numeric settings of the current tab, for typing exact numbers.
const exactParams = computed(() =>
  Object.keys(original.value[tab.value] || {})
    .filter((k) => !HIDDEN.test(k) && typeof original.value[tab.value][k] === 'number')
    .map((key) => {
      const l = limits(tab.value, key);
      const bandMatch = /^bands\.(\d+)\.(.+)$/.exec(key);
      return {
        key,
        label: bandMatch
          ? `${t('presets.editor.band', { n: Number(bandMatch[1]) + 1 })} · ${paramLabel('eq', bandMatch[2])}`
          : paramLabel(tab.value, key),
        unit: (l.unit || '').trim(),
        min: l.min,
        max: l.max,
        step: l.delta,
      };
    }),
);

// --- loading, reading the console's ranges, saving ------------------------------------------------
async function load() {
  loaded.value = false;
  error.value = '';
  edits.value = {};
  try {
    const data = await store.loadPresetValues(props.jobId, props.listId, props.kind, props.keyName);
    original.value = data.values || {};
    definitions.value = data.definitions || null;
    if (!tabs.value.includes(tab.value)) tab.value = tabs.value[0] || 'eq';
  } catch (err) {
    error.value = store.errors[props.listId] || err.message;
  } finally {
    loaded.value = true;
  }
  // The console's ranges are read on their own: nobody should have to press a button for them.
  if (!definitions.value && props.canDescribe && props.referenceMic) describe();
}

async function refreshDefinitions() {
  try {
    const data = await store.loadPresetValues(props.jobId, props.listId, props.kind, props.keyName);
    definitions.value = data.definitions || null;
  } catch {
    // keep what is shown; the values themselves did not change
  }
}

async function describe() {
  error.value = '';
  reading.value = true;
  clearTimeout(readTimer);
  // If Link never answers (offline, console off), stop spinning after a while and offer a retry.
  readTimer = setTimeout(() => {
    reading.value = false;
  }, 10000);
  try {
    await store.describePresets(props.jobId, props.listId, props.referenceMic);
  } catch (err) {
    reading.value = false;
    error.value = store.errors[props.listId] || err.message;
  }
}

// The answer arrives over the Link socket and shows up as the plan's "described" flag.
watch(
  () => plan.value?.presets?.described,
  (now) => {
    if (now && props.modelValue && !definitions.value) {
      reading.value = false;
      clearTimeout(readTimer);
      refreshDefinitions();
    }
  },
);
onBeforeUnmount(() => clearTimeout(readTimer));

async function save() {
  error.value = '';
  // whatever was typed last is held inside the console's range before it is sent
  for (const [section, changes] of Object.entries(edits.value)) {
    for (const key of Object.keys(changes)) commitTyped(section, key);
  }
  const values = Object.fromEntries(Object.entries(edits.value).filter(([, v]) => Object.keys(v).length));
  try {
    const data = await store.savePresetValues(props.jobId, props.listId, props.kind, props.keyName, values);
    original.value = data.values;
    edits.value = {};
    $q.notify({ type: 'positive', message: t('presets.editor.saved') });
  } catch (err) {
    error.value = store.errors[props.listId] || err.message;
  }
}
</script>

<style scoped>
.editor-card {
  width: 760px;
  max-width: 100vw;
}
</style>
