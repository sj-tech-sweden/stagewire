<template>
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => emit('update:modelValue', v)"
    @show="load"
  >
    <q-card
      class="column no-wrap editor-card"
      :style="{ width: cardWidth }"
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
        outside-arrows
        mobile-arrows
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

          <!-- Preamp: gain, pad and phantom power -->
          <q-tab-panel
            v-if="has('headamp')"
            name="headamp"
            class="q-pa-none"
            data-testid="preset-editor-headamp"
          >
            <q-banner
              dense
              rounded
              class="bg-warning text-dark q-mb-sm"
            >
              {{ t('presets.editor.warn.headamp') }}
            </q-banner>
            <div class="row items-start q-gutter-md">
              <RotaryKnob
                v-for="key in present('headamp', ['gain'])"
                :key="key"
                :model-value="val('headamp', key)"
                v-bind="knobProps('headamp', key)"
                :label="paramLabel('headamp', key)"
                :testid="`preset-knob-headamp-${key}`"
                @update:model-value="(v) => setValue('headamp', key, v)"
              />
              <div class="column">
                <q-toggle
                  v-for="key in ['pad', '+48v'].filter((k) => isBool('headamp', k))"
                  :key="key"
                  :model-value="val('headamp', key)"
                  :label="paramLabel('headamp', key)"
                  :color="key === '+48v' ? 'negative' : 'primary'"
                  :data-testid="`preset-param-headamp-${key}`"
                  @update:model-value="(v) => setValue('headamp', key, v)"
                />
              </div>
            </div>
          </q-tab-panel>

          <!-- Main: the channel's level, pan and assignment -->
          <q-tab-panel
            v-if="has('main')"
            name="main"
            class="q-pa-none"
            data-testid="preset-editor-main"
          >
            <q-banner
              dense
              rounded
              class="bg-warning text-dark q-mb-sm"
            >
              {{ t('presets.editor.warn.main') }}
            </q-banner>
            <div class="row items-end justify-center q-gutter-xl">
              <ChannelFader
                v-if="typeof val('main', 'mix.lvl') === 'number'"
                :model-value="val('main', 'mix.lvl')"
                v-bind="faderProps('main', 'mix.lvl')"
                :height="faderHeight"
                :label="paramLabel('main', 'mix.lvl')"
                testid="preset-fader-main-mix.lvl"
                @update:model-value="(v) => setValue('main', 'mix.lvl', v)"
              />
              <div class="column items-center q-gutter-md">
                <RotaryKnob
                  v-for="key in present('main', ['mix.pan'])"
                  :key="key"
                  :model-value="val('main', key)"
                  v-bind="knobProps('main', key)"
                  :label="paramLabel('main', key)"
                  :testid="`preset-knob-main-${key}`"
                  @update:model-value="(v) => setValue('main', key, v)"
                />
                <q-toggle
                  v-for="key in ['mix.stOn', 'mix.rawOn'].filter((k) => isBool('main', k))"
                  :key="key"
                  :model-value="val('main', key)"
                  :label="paramLabel('main', key)"
                  :data-testid="`preset-param-main-${key}`"
                  @update:model-value="(v) => setValue('main', key, v)"
                />
              </div>
            </div>
          </q-tab-panel>

          <!-- Sends: one row per destination, with only the controls that destination has -->
          <q-tab-panel
            v-if="has('sends')"
            name="sends"
            class="q-pa-none"
            data-testid="preset-editor-sends"
          >
            <div class="text-caption text-grey-7 q-mb-xs">
              {{ t('presets.editor.sendsHint') }}
            </div>
            <!-- A bank of channel strips like on a desk: swipe sideways for the rest -->
            <div
              class="strip-bank"
              data-testid="preset-sends-bank"
            >
              <div
                v-for="row in sendRows"
                :key="row.dest"
                class="strip"
                :data-testid="`preset-send-${row.dest}`"
              >
                <div class="strip-name">
                  {{ t('presets.editor.send', { n: row.slot }) }}
                  <span class="text-grey-6 text-caption">{{ row.dest.replace('_', '·') }}</span>
                </div>
                <q-btn
                  v-if="row.on"
                  dense
                  no-caps
                  size="md"
                  :unelevated="!!val('sends', row.on)"
                  :outline="!val('sends', row.on)"
                  :color="val('sends', row.on) ? 'positive' : 'grey-7'"
                  :label="t('presets.editor.param.on')"
                  class="strip-on"
                  :aria-pressed="val('sends', row.on) ? 'true' : 'false'"
                  :data-testid="`preset-param-sends-${row.on}`"
                  @click="setValue('sends', row.on, !val('sends', row.on))"
                />
                <ChannelFader
                  v-if="row.lvl"
                  compact
                  :readout="false"
                  :model-value="val('sends', row.lvl)"
                  v-bind="faderProps('sends', row.lvl)"
                  :height="stripFaderHeight"
                  :label="`${t('presets.editor.send', { n: row.slot })} ${t('presets.editor.param.level')}`"
                  :testid="`preset-fader-sends-${row.lvl}`"
                  @update:model-value="(v) => setValue('sends', row.lvl, v)"
                />
                <q-input
                  v-if="row.lvl"
                  :model-value="shown('sends', row.lvl)"
                  type="number"
                  outlined
                  dense
                  suffix="dB"
                  class="strip-num"
                  :data-testid="`preset-param-sends-${row.lvl}`"
                  @update:model-value="(v) => setValue('sends', row.lvl, v, true)"
                  @blur="leaveField('sends', row.lvl)"
                  @focus="enterField('sends', row.lvl)"
                />
                <RotaryKnob
                  v-if="row.pan"
                  :model-value="val('sends', row.pan)"
                  v-bind="knobProps('sends', row.pan)"
                  :label="t('presets.editor.param.pan')"
                  :testid="`preset-knob-sends-${row.pan}`"
                  @update:model-value="(v) => setValue('sends', row.pan, v)"
                />
                <q-btn-toggle
                  v-if="row.tap && [4, 5].includes(val('sends', row.tap))"
                  :model-value="val('sends', row.tap)"
                  dense
                  no-caps
                  toggle-color="primary"
                  :options="[{ label: t('presets.editor.pre'), value: 4 }, { label: t('presets.editor.post'), value: 5 }]"
                  :data-testid="`preset-param-sends-${row.tap}`"
                  @update:model-value="(v) => setValue('sends', row.tap, v)"
                />
              </div>
            </div>
          </q-tab-panel>

          <!-- Delay -->
          <q-tab-panel
            v-if="has('delay')"
            name="delay"
            class="q-pa-none"
            data-testid="preset-editor-delay"
          >
            <div class="row items-start q-gutter-md">
              <RotaryKnob
                v-for="key in present('delay', ['delay.time'])"
                :key="key"
                :model-value="val('delay', key)"
                v-bind="knobProps('delay', key)"
                :label="paramLabel('delay', key)"
                :testid="`preset-knob-delay-${key}`"
                @update:model-value="(v) => setValue('delay', key, v)"
              />
              <q-toggle
                v-if="isBool('delay', 'delay.on')"
                :model-value="val('delay', 'delay.on')"
                :label="paramLabel('delay', 'delay.on')"
                data-testid="preset-param-delay-delay.on"
                @update:model-value="(v) => setValue('delay', 'delay.on', v)"
              />
            </div>
          </q-tab-panel>

          <!-- Config: polarity, trim, mute groups and DCAs -->
          <q-tab-panel
            v-if="has('cfg')"
            name="cfg"
            class="q-pa-none"
            data-testid="preset-editor-cfg"
          >
            <div class="row items-start q-gutter-md q-mb-sm">
              <RotaryKnob
                v-for="key in present('cfg', ['preamp.trim'])"
                :key="key"
                :model-value="val('cfg', key)"
                v-bind="knobProps('cfg', key)"
                :label="paramLabel('cfg', key)"
                :testid="`preset-knob-cfg-${key}`"
                @update:model-value="(v) => setValue('cfg', key, v)"
              />
              <q-toggle
                v-if="isBool('cfg', 'preamp.inv')"
                :model-value="val('cfg', 'preamp.inv')"
                :label="paramLabel('cfg', 'preamp.inv')"
                data-testid="preset-param-cfg-preamp.inv"
                @update:model-value="(v) => setValue('cfg', 'preamp.inv', v)"
              />
            </div>
            <div
              v-for="group in groupRows"
              :key="group.prefix"
              class="q-mb-sm"
            >
              <div class="text-caption text-grey-7">
                {{ t(`presets.editor.${group.id}`) }}
              </div>
              <div class="row q-gutter-xs">
                <q-btn
                  v-for="item in group.items"
                  :key="item.key"
                  dense
                  no-caps
                  size="sm"
                  :unelevated="!!val('cfg', item.key)"
                  :outline="!val('cfg', item.key)"
                  :color="val('cfg', item.key) ? 'primary' : 'grey-7'"
                  :label="String(item.n)"
                  class="group-chip"
                  :aria-pressed="val('cfg', item.key) ? 'true' : 'false'"
                  :data-testid="`preset-param-cfg-${item.key}`"
                  @click="setValue('cfg', item.key, !val('cfg', item.key))"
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
          <div
            v-if="!['sends', 'cfg'].includes(tab)"
            class="text-caption text-grey-7 q-mb-xs"
          >
            {{ t('presets.editor.exact') }}
          </div>
          <!-- EQ: one column per band, one row per parameter, so Freq / Gain / Q line up -->
          <div
            v-if="tab === 'eq' && bandRows.length"
            class="band-grid"
            :style="{ '--bands': bandColumns.length }"
            data-testid="preset-exact-bands"
          >
            <div class="band-head" />
            <div
              v-for="b in bandColumns"
              :key="`h${b.index}`"
              :class="['band-head', `eq-band-${b.index % 4}`, { 'is-selected': b.index === selectedBand }]"
              @click="selectedBand = b.index"
            >
              {{ t('presets.editor.band', { n: b.index + 1 }) }}
            </div>
            <template
              v-for="row in bandRows"
              :key="row.param"
            >
              <div class="band-row-label">
                {{ row.label }}<span
                  v-if="row.unit"
                  class="text-grey-6"
                > ({{ row.unit }})</span>
              </div>
              <q-input
                v-for="b in bandColumns"
                :key="`${row.param}${b.index}`"
                :model-value="shown('eq', `bands.${b.index}.${row.param}`)"
                type="number"
                outlined
                dense
                :min="limits('eq', `bands.${b.index}.${row.param}`).min"
                :max="limits('eq', `bands.${b.index}.${row.param}`).max"
                :step="limits('eq', `bands.${b.index}.${row.param}`).delta"
                :data-testid="`preset-param-eq-bands.${b.index}.${row.param}`"
                @update:model-value="(v) => setValue('eq', `bands.${b.index}.${row.param}`, v, true)"
                @blur="leaveField('eq', `bands.${b.index}.${row.param}`)"
                @focus="enterField('eq', `bands.${b.index}.${row.param}`, b.index)"
              />
            </template>
          </div>
          <div
            v-if="tab === 'eq'"
            class="row q-col-gutter-xs q-mt-sm"
          >
            <div
              v-for="param in generalExact"
              :key="param.key"
              class="col-6 col-sm-3"
            >
              <q-input
                :model-value="val('eq', param.key)"
                type="number"
                outlined
                dense
                :label="param.label"
                :suffix="param.unit"
                :data-testid="`preset-param-eq-${param.key}`"
                @update:model-value="(v) => setValue('eq', param.key, v, true)"
                @blur="commitTyped('eq', param.key)"
              />
            </div>
          </div>
          <div
            v-else-if="!['sends', 'cfg'].includes(tab)"
            class="row q-col-gutter-xs"
          >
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
          <!-- Only the tabs with timing, Q or frequency values: the console snaps those to its own steps -->
          <div
            v-if="['eq', 'dyn', 'gate'].includes(tab)"
            class="text-caption text-grey-6 q-mt-xs"
            data-testid="preset-rounding-hint"
          >
            {{ t(`presets.editor.rounding.${tab}`) }}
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
        <AsyncBtn
          color="primary"
          no-caps
          icon="save"
          :label="t('presets.editor.save')"
          :disable="busy || !changedCount"
          data-testid="preset-editor-save"
          :action="save"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import AsyncBtn from '@/components/AsyncBtn.vue';
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useMicPlanStore } from '@/stores/micplan';
import { clamp, niceNumber, prefersLog, snap } from '@/utils/mixerGraphs';
import EqGraph from '@/components/EqGraph.vue';
import RotaryKnob from '@/components/RotaryKnob.vue';
import DynamicsCurve from '@/components/DynamicsCurve.vue';
import ChannelFader from '@/components/ChannelFader.vue';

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
const ALL_TABS = ['eq', 'dyn', 'gate', 'headamp', 'main', 'sends', 'delay', 'cfg'];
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
  headamp: { gain: { min: 5, max: 60, delta: 1 } },
  delay: { 'delay.time': { min: 0, max: 85, delta: 0.1 } },
  main: { 'mix.lvl': { min: -90, max: 10, delta: 0.1 }, 'mix.pan': { min: -37, max: 37, delta: 0.5 } },
  cfg: { 'preamp.trim': { min: -20, max: 20, delta: 0.5 } },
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
// Settings whose raw names are dotted, symbols or clash across sections get a readable label.
const ALIASES = {
  'headamp.gain': 'preampGain',
  'headamp.pad': 'pad',
  'headamp.+48v': 'phantom',
  'delay.delay.time': 'delayTime',
  'delay.delay.on': 'on',
  'main.mix.lvl': 'level',
  'main.mix.pan': 'pan',
  'main.mix.stOn': 'toMain',
  'main.mix.rawOn': 'on',
  'cfg.preamp.inv': 'polarity',
  'cfg.preamp.trim': 'trim',
};
// A level fader takes the console's own range and step; bigger on a phone is not needed (it is
// already large), but the main one is shorter there so it fits with the rest of the dialog.
function faderProps(section, key) {
  const l = limits(section, key);
  return {
    min: typeof l.min === 'number' ? l.min : -90,
    max: typeof l.max === 'number' ? l.max : 10,
    step: typeof l.delta === 'number' ? l.delta : 0,
  };
}
// The sends tab is a bank of up to 18 strips: give it nearly the whole screen so they fit in one or two
// rows and nothing scrolls sideways; the other tabs read better at a moderate width.
const cardWidth = computed(() => (tab.value === 'sends' ? 'min(1800px, 96vw)' : 'min(780px, 100vw)'));
const faderHeight = computed(() => ($q.screen.lt.sm ? 230 : 300));
const stripFaderHeight = computed(() => ($q.screen.lt.sm ? 170 : 200));

function paramLabel(section, key) {
  const base = key.replace(/^bands\.\d+\./, '');
  const path = `presets.editor.param.${ALIASES[`${section}.${key}`] || base}`;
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
// The number fields show a rounded value (0.12098537624 -> 0.121) so they are readable; the exact value
// stays in ``edits``/``original`` and is what gets saved. While a field has focus it shows what is
// being typed, untouched, so rounding never rewrites the digits under the cursor.
const typingIn = ref(null);
const shown = (section, key) =>
  typingIn.value === `${section}.${key}` ? val(section, key) : niceNumber(val(section, key));
function enterField(section, key, band) {
  typingIn.value = `${section}.${key}`;
  if (band !== undefined) selectedBand.value = band;
}
function leaveField(section, key) {
  typingIn.value = null;
  commitTyped(section, key);
}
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

// EQ exact values laid out by band: columns are bands, rows are Frequency / Gain / Q (and anything
// else a band has, such as a type), so it is obvious which number is which.
const BAND_ORDER = ['freq', 'gain', 'q', 'type'];
const bandColumns = computed(() => bands.value);
const bandRows = computed(() => {
  const params = new Set();
  for (const key of Object.keys(original.value.eq || {})) {
    const m = /^bands\.\d+\.(.+)$/.exec(key);
    if (m && typeof original.value.eq[key] === 'number') params.add(m[1]);
  }
  return BAND_ORDER.filter((p) => params.has(p)).map((param) => {
    const l = limits('eq', `bands.${bands.value[0]?.index ?? 0}.${param}`);
    return { param, label: paramLabel('eq', param), unit: (l.unit || '').trim() };
  });
});
// EQ settings that are not per band (processing type and the like) stay as a short row below.
const generalExact = computed(() =>
  Object.keys(original.value.eq || {})
    .filter((k) => !HIDDEN.test(k) && !/^bands\./.test(k) && typeof original.value.eq[k] === 'number')
    .map((key) => ({ key, label: paramLabel('eq', key), unit: (limits('eq', key).unit || '').trim() })),
);

// Sends: one row per destination, built from the keys the blob really has (the stereo ones have a pan,
// some only an on/off, one has no pre/post), in the console's order. The send's number is its position.
const sendRows = computed(() => {
  const dests = new Map();
  for (const key of Object.keys(original.value.sends || {})) {
    const m = /^mix\.sends\.(\d+)_(\d+)\.(.+)$/.exec(key);
    if (!m) continue;
    const id = `${m[1]}_${m[2]}`;
    if (!dests.has(id)) dests.set(id, { dest: id, order: [Number(m[1]), Number(m[2])] });
    dests.get(id)[m[3]] = key;
  }
  return [...dests.values()]
    .sort((a, b) => a.order[0] - b.order[0] || a.order[1] - b.order[1])
    .map((row, i) => ({ ...row, slot: i + 1 }));
});
// Config: the 16 mute groups and 16 DCAs as numbered buttons.
const groupRows = computed(() =>
  [
    { prefix: 'grp.mute', id: 'muteGroups' },
    { prefix: 'grp.dca', id: 'dcas' },
  ]
    .map((g) => ({
      ...g,
      items: Object.keys(original.value.cfg || {})
        .filter((k) => k.startsWith(`${g.prefix}.`))
        .map((key) => ({ key, n: Number(key.split('.').at(-1)) + 1 }))
        .sort((a, b) => a.n - b.n),
    }))
    .filter((g) => g.items.length),
);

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
  max-width: 100vw;
  transition: width 0.15s ease;
}
/* One column per EQ band; the first column holds the row labels. */
.band-grid {
  display: grid;
  grid-template-columns: minmax(70px, auto) repeat(var(--bands), minmax(0, 1fr));
  gap: 4px 6px;
  align-items: center;
}
.band-head {
  padding: 2px 4px;
  border-radius: 4px;
  color: #fff;
  font-size: 0.75rem;
  font-weight: 600;
  text-align: center;
  cursor: pointer;
}
.band-head.is-selected {
  outline: 2px solid currentcolor;
}
.band-row-label {
  font-size: 0.78rem;
  opacity: 0.8;
}
/* The strips wrap onto as many rows as the width needs: with a wide window the whole bank is one
   row, on a phone a few per row, and nothing ever scrolls sideways. */
.strip-bank {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(88px, 1fr));
  gap: 10px;
  padding-bottom: 10px;
}
.strip {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 8px 2px;
  border: 1px solid rgba(128, 128, 128, 0.35);
  border-radius: 8px;
  background: rgba(128, 128, 128, 0.07);
}
.strip-name {
  font-size: 0.8rem;
  font-weight: 600;
  text-align: center;
  line-height: 1.15;
}
.strip-on {
  min-width: 56px;
  min-height: 36px;
}
.strip-num {
  width: calc(100% - 8px);
}
.group-chip {
  min-width: 34px;
}
.eq-band-0 {
  background: #e53935;
}
.eq-band-1 {
  background: #fb8c00;
}
.eq-band-2 {
  background: #43a047;
}
.eq-band-3 {
  background: #1e88e5;
}
</style>
