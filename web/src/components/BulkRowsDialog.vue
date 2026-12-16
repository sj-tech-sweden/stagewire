<template>
  <!-- Rename the picked rows from a pattern and/or set one column on all of them (issue #334).
       The server names the rows (api/app/domains/audio/bulk_rows.py) in list order; the dialog
       asks for a dry run as the pattern changes and shows old -> new, then writes all rows at once.
       A secondary stereo leg follows its primary and is shown as such. A dialog, so a phone uses
       it the same way by tap. -->
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card
      :style="$q.screen.lt.sm ? '' : 'width: 560px; max-width: 94vw'"
      data-testid="bulk-rows-dialog"
    >
      <q-card-section class="text-h6">
        {{ t('bulkRows.title', { count: ids.length }, ids.length) }}
      </q-card-section>
      <q-card-section class="q-pt-none column q-gutter-sm">
        <q-toggle
          v-model="renaming"
          :label="t('bulkRows.rename')"
          data-testid="bulk-rename-toggle"
        />
        <div
          v-if="renaming"
          class="row q-col-gutter-sm"
        >
          <q-input
            v-model="pattern.prefix"
            dense
            outlined
            class="col-12 col-sm-6"
            :label="t('bulkRows.prefix')"
            data-testid="bulk-prefix"
          />
          <q-input
            v-model="alternateText"
            dense
            outlined
            class="col-12 col-sm-6"
            :label="t('bulkRows.alternate')"
            :hint="t('bulkRows.alternateHint')"
            data-testid="bulk-alternate"
          />
          <q-toggle
            v-model="pattern.number"
            class="col-12"
            :label="t('bulkRows.number')"
            data-testid="bulk-number"
          />
          <template v-if="pattern.number">
            <q-input
              v-model.number="pattern.start"
              dense
              outlined
              type="number"
              class="col-4"
              :label="t('bulkRows.start')"
              data-testid="bulk-start"
            />
            <q-input
              v-model.number="pattern.step"
              dense
              outlined
              type="number"
              class="col-4"
              :label="t('bulkRows.step')"
              data-testid="bulk-step"
            />
            <q-input
              v-model.number="pattern.pad"
              dense
              outlined
              type="number"
              min="0"
              max="4"
              class="col-4"
              :label="t('bulkRows.pad')"
              data-testid="bulk-pad"
            />
          </template>
        </div>

        <q-toggle
          v-model="setting"
          :label="t('bulkRows.setColumn')"
          data-testid="bulk-set-toggle"
        />
        <div
          v-if="setting"
          class="row q-col-gutter-sm"
        >
          <q-select
            v-model="field"
            dense
            outlined
            emit-value
            map-options
            :options="fieldOptions"
            class="col-12 col-sm-6"
            :label="t('bulkRows.column')"
            data-testid="bulk-field"
          />
          <!-- the value is edited with the same picker as one row of the table -->
          <div class="col-12 col-sm-6">
            <q-toggle
              v-if="fieldKind === 'bool'"
              v-model="value"
              :label="fieldLabel"
              data-testid="bulk-value"
            />
            <q-select
              v-else-if="fieldKind === 'choice'"
              v-model="value"
              dense
              outlined
              emit-value
              map-options
              :clearable="field === 'tap_point' || field === 'input_type'"
              :options="choices"
              :label="fieldLabel"
              data-testid="bulk-value"
            />
            <StockwireProductPicker
              v-else-if="fieldKind === 'stand'"
              v-model="value"
              gear-type="stand"
              own
              :label="t('stockwire.selectStand')"
              :hint="''"
              data-testid="bulk-value"
            />
            <StockwireProductPicker
              v-else-if="fieldKind === 'source'"
              v-model="value"
              own
              :label="fieldLabel"
              :hint="t('bulkRows.sourceHint')"
              data-testid="bulk-value"
            />
            <div
              v-else-if="fieldKind === 'colour'"
              data-testid="bulk-value"
            >
              <div class="row items-center q-gutter-xs q-mb-xs">
                <q-btn
                  v-for="preset in PRESET_COLOURS"
                  :key="preset"
                  dense
                  unelevated
                  round
                  size="sm"
                  :style="{ background: preset, outline: value === preset ? '2px solid white' : '' }"
                  :aria-label="preset"
                  :data-testid="`bulk-colour-preset-${preset.slice(1)}`"
                  @click="value = preset"
                />
                <q-btn
                  dense
                  flat
                  round
                  size="sm"
                  icon="palette"
                  :aria-label="t('workspace.colourPick')"
                  data-testid="bulk-colour-custom"
                >
                  <q-popup-proxy>
                    <q-color
                      :model-value="value || '#ffffff'"
                      format-model="hex"
                      no-header
                      no-footer
                      default-view="spectrum"
                      flat
                      @change="(v) => (value = v)"
                    />
                  </q-popup-proxy>
                </q-btn>
                <q-btn
                  dense
                  flat
                  no-caps
                  size="sm"
                  icon="format_color_reset"
                  :label="t('workspace.colourClear')"
                  data-testid="bulk-colour-clear"
                  @click="value = null"
                />
              </div>
              <div class="text-caption text-grey-6">
                {{ value || t('workspace.colourUnset') }}
              </div>
            </div>
            <q-input
              v-else
              v-model="value"
              dense
              outlined
              :label="fieldLabel"
              data-testid="bulk-value"
            />
          </div>
        </div>

        <div
          v-if="error"
          class="text-negative text-body2"
          data-testid="bulk-error"
        >
          {{ error }}
        </div>
        <q-list
          v-else-if="preview.length"
          dense
          bordered
          separator
          class="bulk-preview"
          data-testid="bulk-preview"
        >
          <q-item
            v-for="row in preview"
            :key="row.id"
            data-testid="bulk-preview-row"
          >
            <q-item-section>
              <q-item-label>
                <span class="text-grey-5">{{ row.name || '–' }}</span>
                <template v-if="row.follows_primary">
                  → <em>{{ t('bulkRows.followsPrimary') }}</em>
                </template>
                <template v-else-if="row.new_name !== null && row.new_name !== undefined">
                  → <span data-testid="bulk-new-name">{{ row.new_name }}</span>
                </template>
              </q-item-label>
            </q-item-section>
          </q-item>
        </q-list>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn
          flat
          no-caps
          :label="t('common.cancel')"
          @click="emit('update:modelValue', false)"
        />
        <q-btn
          color="primary"
          no-caps
          :label="t('bulkRows.apply', { count: ids.length }, ids.length)"
          :loading="busy"
          :disable="!ready || !!error"
          data-testid="bulk-apply"
          @click="apply"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { INSTRUMENT_GROUP_KEYS } from '@/utils/instrumentGroups';
import { bulkFields, INPUT_TYPES, parseAlternate } from '@/utils/bulkRows';
import { PRESET_COLOURS } from '@/utils/colour';
import StockwireProductPicker from '@/components/StockwireProductPicker.vue';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  // `/jobs/<id>`: the bulk route is a job route
  root: { type: String, required: true },
  listId: { type: String, required: true },
  kind: { type: String, default: 'channel' }, // channel | bus
  // the picked rows' public ids, in any order (the server takes them in list order)
  ids: { type: Array, default: () => [] },
  // (ids, pick) => Promise<number>: sets the Mic / device column on those rows the way its picker
  // does on one row (a device per channel), resolving to how many rows got it. Without it the
  // column is not offered. Devices already in the job are not offered: one device cannot be the
  // source of several channels.
  setSource: { type: Function, default: null },
});
const emit = defineEmits(['update:modelValue', 'done']);
const { t } = useI18n();
const $q = useQuasar();

const renaming = ref(false);
const setting = ref(false);
const pattern = reactive({ prefix: '', number: true, start: 1, step: 1, pad: 0 });
const alternateText = ref('');
const field = ref(null);
const value = ref(null);
const preview = ref([]);
const error = ref('');
const busy = ref(false);

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    renaming.value = false;
    setting.value = false;
    Object.assign(pattern, { prefix: '', number: true, start: 1, step: 1, pad: 0 });
    alternateText.value = '';
    field.value = null;
    value.value = null;
    preview.value = [];
    error.value = '';
  },
);

const fields = computed(() => bulkFields(props.kind).filter((f) => f.kind !== 'source' || props.setSource));
const fieldOptions = computed(() => fields.value.map((f) => ({ value: f.field, label: t(`bulkRows.fields.${f.field}`) })));
const fieldKind = computed(() => fields.value.find((f) => f.field === field.value)?.kind || 'text');
const fieldLabel = computed(() => (field.value ? t(`bulkRows.fields.${field.value}`) : ''));
const choices = computed(() => {
  if (field.value === 'instrument_group') {
    return INSTRUMENT_GROUP_KEYS.map((v) => ({ value: v, label: t(`channels.instrumentGroups.${v}`) }));
  }
  if (field.value === 'input_type') {
    return INPUT_TYPES.map((v) => ({ value: v, label: t(`channels.type.${v}`) }));
  }
  if (field.value === 'tap_point') {
    return ['pre_eq', 'post_eq', 'post_fade'].map((v) => ({ value: v, label: t(`console.tapPoint.${v}`) }));
  }
  return [];
});
watch(field, () => {
  value.value = fieldKind.value === 'bool' ? false : null;
});

const body = (extra = {}) => ({
  [props.kind === 'bus' ? 'bus_ids' : 'channel_ids']: props.ids,
  rename: naming.value
    ? {
        prefix: pattern.prefix || '',
        number: !!pattern.number,
        start: Number(pattern.start) || 0,
        step: Number(pattern.step) || 1,
        pad: Math.min(4, Math.max(0, Number(pattern.pad) || 0)),
        alternate: parseAlternate(alternateText.value),
      }
    : null,
  set: serverSet.value,
  ...extra,
});
// the column for the bulk route; the Mic / device column is set by the editor instead (setSource)
const serverSet = computed(() => {
  if (!setting.value || !field.value || fieldKind.value === 'source') return null;
  const v = value.value === '' ? null : value.value;
  // the stand picker gives {id, name}; the route takes it as is
  return { field: field.value, value: fieldKind.value === 'stand' && v ? { id: v.id ?? null, name: v.name } : v };
});
const settingSource = computed(() => setting.value && fieldKind.value === 'source' && !!value.value);
// a rename is sent only once it gives names (a name, a number or an alternation)
const naming = computed(
  () => renaming.value && (!!pattern.prefix.trim() || !!pattern.number || parseAlternate(alternateText.value).length > 0),
);
const ready = computed(
  () => props.ids.length > 0 && (naming.value || !!serverSet.value || settingSource.value),
);
const url = computed(() => `${props.root}/channel-lists/${props.listId}/rows/bulk`);

// The new names, asked for whenever the pattern changes; a newer answer always wins (`asked`).
let asked = 0;
watch(
  [() => props.modelValue, renaming, setting, field, value, () => ({ ...pattern }), alternateText],
  async () => {
    const mine = ++asked;
    error.value = '';
    if (!props.modelValue || !ready.value || !(naming.value || serverSet.value)) {
      preview.value = [];
      return;
    }
    try {
      const { data } = await api.post(url.value, body({ dry_run: true }));
      if (mine === asked) preview.value = data.rows;
    } catch (err) {
      if (mine === asked) error.value = apiErrorText(err);
    }
  },
  { deep: true },
);

async function apply() {
  busy.value = true;
  try {
    let applied = 0;
    if (naming.value || serverSet.value) applied = (await api.post(url.value, body())).data.applied;
    if (settingSource.value) {
      // the editor sets each row as its picker does and says how many it managed (a row that
      // failed has shown its own error); the dialog stays open when any row failed
      const done = await props.setSource(props.ids, value.value);
      applied = Math.max(applied, done);
      if (done < props.ids.length) {
        error.value = t('bulkRows.sourcePartial', { done, count: props.ids.length });
        emit('done');
        return;
      }
    }
    $q.notify({ type: 'positive', message: t('bulkRows.done', { count: applied }, applied) });
    emit('done');
    emit('update:modelValue', false);
  } catch (err) {
    error.value = apiErrorText(err);
  } finally {
    busy.value = false;
  }
}
</script>

<style scoped>
.bulk-preview {
  max-height: 40vh;
  overflow: auto;
}
</style>
