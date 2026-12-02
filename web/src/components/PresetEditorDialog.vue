<template>
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => emit('update:modelValue', v)"
    @show="load"
  >
    <q-card
      class="column no-wrap"
      style="width: 640px; max-width: 100vw"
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

      <q-card-section class="scroll col">
        <div class="text-caption text-grey-7 q-mb-sm">
          {{ t('presets.editor.rounding') }}
        </div>
        <q-banner
          v-if="loaded && !described"
          dense
          rounded
          class="bg-warning text-dark q-mb-sm"
          data-testid="preset-editor-undescribed"
        >
          {{ t('presets.editor.undescribed') }}
          <template #action>
            <q-btn
              flat
              no-caps
              :label="t('presets.editor.describe')"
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

        <template v-else>
          <div
            v-for="section in sections"
            :key="section.id"
            class="q-mb-md"
            :data-testid="`preset-editor-${section.id}`"
          >
            <div class="text-subtitle1">
              {{ t(`presets.editor.section.${section.id}`) }}
            </div>
            <div
              v-for="group in section.groups"
              :key="group.id"
              class="q-mt-xs"
            >
              <div
                v-if="group.label"
                class="text-caption text-grey-7"
              >
                {{ group.label }}
              </div>
              <div class="row q-col-gutter-sm">
                <div
                  v-for="param in group.params"
                  :key="param.key"
                  class="col-12 col-sm-6"
                >
                  <q-toggle
                    v-if="param.bool"
                    :model-value="current(section.id, param.key)"
                    :label="param.label"
                    :data-testid="`preset-param-${section.id}-${param.key}`"
                    @update:model-value="(v) => set(section.id, param.key, v)"
                  />
                  <q-input
                    v-else
                    :model-value="current(section.id, param.key)"
                    type="number"
                    outlined
                    dense
                    :label="param.label"
                    :suffix="param.unit"
                    :min="param.min"
                    :max="param.max"
                    :step="param.step"
                    :hint="param.range"
                    :data-testid="`preset-param-${section.id}-${param.key}`"
                    @update:model-value="(v) => set(section.id, param.key, v)"
                  />
                </div>
              </div>
            </div>
          </div>
        </template>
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
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useMicPlanStore } from '@/stores/micplan';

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

const { t } = useI18n();
const $q = useQuasar();
const store = useMicPlanStore();

const loaded = ref(false);
const original = ref({});
const definitions = ref(null);
const edits = ref({});
const error = ref('');
const busy = computed(() => !!store.busy[props.listId]);
const described = computed(() => !!definitions.value);

// The sections the editor offers, in the order a sound engineer thinks of them. The high-pass
// filter and sidechain/parallel settings are left out on purpose (see docs/person-presets.md).
const SECTIONS = ['eq', 'dyn', 'gate'];
const HIDDEN = /^(filter\.|parallel\.|processingType)/;

function humanise(key) {
  return key.replace(/\./g, ' ').replace(/^./, (c) => c.toUpperCase());
}

const sections = computed(() =>
  SECTIONS.filter((id) => original.value[id]).map((id) => {
    const groups = new Map();
    for (const key of Object.keys(original.value[id]).filter((k) => !HIDDEN.test(k))) {
      const band = /^bands\.(\d+)\.(.+)$/.exec(key);
      const groupId = band ? `band${band[1]}` : 'general';
      if (!groups.has(groupId)) {
        groups.set(groupId, {
          id: groupId,
          label: band ? t('presets.editor.band', { n: Number(band[1]) + 1 }) : '',
          params: [],
        });
      }
      const def = definitions.value?.[id]?.[key];
      const bool = typeof original.value[id][key] === 'boolean';
      groups.get(groupId).params.push({
        key,
        bool,
        label: def?.title || humanise(band ? band[2] : key),
        unit: def?.unit?.trim() || '',
        min: def?.min,
        max: def?.max,
        step: def?.delta,
        range: def && def.min !== undefined && def.max !== undefined ? `${def.min} … ${def.max}` : '',
      });
    }
    return { id, groups: [...groups.values()] };
  }),
);

const current = (section, key) => edits.value[section]?.[key] ?? original.value[section]?.[key];
function set(section, key, value) {
  const boolean = typeof original.value[section][key] === 'boolean';
  const next = boolean ? !!value : value === '' || value === null ? NaN : Number(value);
  const same = next === original.value[section][key];
  const copy = { ...(edits.value[section] || {}) };
  if (same || Number.isNaN(next)) delete copy[key];
  else copy[key] = next;
  edits.value = { ...edits.value, [section]: copy };
}
const changedCount = computed(() =>
  Object.values(edits.value).reduce((n, section) => n + Object.keys(section).length, 0),
);

async function load() {
  loaded.value = false;
  error.value = '';
  edits.value = {};
  try {
    const data = await store.loadPresetValues(props.jobId, props.listId, props.kind, props.keyName);
    original.value = data.values || {};
    definitions.value = data.definitions || null;
  } catch (err) {
    error.value = store.errors[props.listId] || err.message;
  } finally {
    loaded.value = true;
  }
}

async function describe() {
  try {
    await store.describePresets(props.jobId, props.listId, props.referenceMic);
    // The answer arrives over the Link socket; re-read the values shortly after it has landed.
    setTimeout(load, 1500);
  } catch (err) {
    error.value = store.errors[props.listId] || err.message;
  }
}

async function save() {
  error.value = '';
  const values = Object.fromEntries(Object.entries(edits.value).filter(([, v]) => Object.keys(v).length));
  try {
    const data = await store.savePresetValues(
      props.jobId,
      props.listId,
      props.kind,
      props.keyName,
      values,
    );
    original.value = data.values;
    edits.value = {};
    $q.notify({ type: 'positive', message: t('presets.editor.saved') });
  } catch (err) {
    error.value = store.errors[props.listId] || err.message;
  }
}
</script>
