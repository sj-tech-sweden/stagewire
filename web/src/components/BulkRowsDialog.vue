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
              :clearable="field === 'tap_point'"
              :options="choices"
              :label="fieldLabel"
              data-testid="bulk-value"
            />
            <q-input
              v-else
              v-model="value"
              dense
              outlined
              :label="fieldLabel"
              :placeholder="field === 'color_code' ? '#ff0000' : ''"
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
import { bulkFields, parseAlternate } from '@/utils/bulkRows';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  // `/jobs/<id>`: the bulk route is a job route
  root: { type: String, required: true },
  listId: { type: String, required: true },
  kind: { type: String, default: 'channel' }, // channel | bus
  // the picked rows' public ids, in any order (the server takes them in list order)
  ids: { type: Array, default: () => [] },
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

const fields = computed(() => bulkFields(props.kind));
const fieldOptions = computed(() => fields.value.map((f) => ({ value: f.field, label: t(`bulkRows.fields.${f.field}`) })));
const fieldKind = computed(() => fields.value.find((f) => f.field === field.value)?.kind || 'text');
const fieldLabel = computed(() => (field.value ? t(`bulkRows.fields.${field.value}`) : ''));
const choices = computed(() => {
  if (field.value === 'instrument_group') {
    return INSTRUMENT_GROUP_KEYS.map((v) => ({ value: v, label: t(`channels.instrumentGroups.${v}`) }));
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
  set: setting.value && field.value ? { field: field.value, value: value.value === '' ? null : value.value } : null,
  ...extra,
});
// a rename is sent only once it gives names (a name, a number or an alternation)
const naming = computed(
  () => renaming.value && (!!pattern.prefix.trim() || !!pattern.number || parseAlternate(alternateText.value).length > 0),
);
const ready = computed(() => props.ids.length > 0 && (naming.value || (setting.value && !!field.value)));
const url = computed(() => `${props.root}/channel-lists/${props.listId}/rows/bulk`);

// The new names, asked for whenever the pattern changes; a newer answer always wins (`asked`).
let asked = 0;
watch(
  [() => props.modelValue, renaming, setting, field, value, () => ({ ...pattern }), alternateText],
  async () => {
    const mine = ++asked;
    error.value = '';
    if (!props.modelValue || !ready.value) {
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
    const { data } = await api.post(url.value, body());
    $q.notify({ type: 'positive', message: t('bulkRows.done', { count: data.applied }, data.applied) });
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
