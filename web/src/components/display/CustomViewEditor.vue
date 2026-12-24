<template>
  <!-- Full screen at every size: Quasar caps a normal dialog at 560px on wider screens, which
       made the labels and the preview unreadable. -->
  <q-dialog
    :model-value="modelValue"
    maximized
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card
      class="view-editor column no-wrap"
      data-testid="view-editor"
    >
      <q-card-section class="row items-center q-col-gutter-sm">
        <div class="col-12 col-sm">
          <q-input
            v-model="name"
            dense
            outlined
            :label="t('display.manage.presetName')"
            data-testid="view-name"
          />
        </div>
        <div class="col-auto text-caption text-grey-6">
          {{ t('display.editor.hint') }}
        </div>
      </q-card-section>

      <q-card-section class="view-editor-body row q-col-gutter-md">
        <!-- The widget list: order, width, and what each custom fields widget shows. -->
        <div class="col-12 col-md-5">
          <div class="text-subtitle2 q-mb-xs">
            {{ t('display.editor.widgets') }}
          </div>
          <div
            v-for="(widget, index) in widgets"
            :key="index"
            class="view-editor-row q-pa-sm q-mb-sm"
            data-testid="view-widget-row"
          >
            <div class="row items-center no-wrap q-gutter-xs">
              <div class="col text-weight-medium">
                {{ index + 1 }}. {{ t(`display.widgets.${widget.type}`) }}
              </div>
              <q-select
                v-model="widget.span"
                dense
                outlined
                emit-value
                map-options
                :options="spanOptions"
                style="min-width: 110px"
                :aria-label="t('display.editor.width')"
                data-testid="view-widget-span"
              />
              <q-btn
                flat
                round
                dense
                icon="arrow_upward"
                data-edit
                :disable="index === 0"
                :aria-label="t('display.editor.moveUp')"
                data-testid="view-widget-up"
                @click="move(index, -1)"
              />
              <q-btn
                flat
                round
                dense
                icon="arrow_downward"
                data-edit
                :disable="index === widgets.length - 1"
                :aria-label="t('display.editor.moveDown')"
                data-testid="view-widget-down"
                @click="move(index, 1)"
              />
              <q-btn
                flat
                round
                dense
                color="negative"
                icon="delete"
                data-edit
                :aria-label="t('display.editor.remove')"
                data-testid="view-widget-remove"
                @click="widgets.splice(index, 1)"
              />
            </div>
            <q-select
              v-if="widget.type === 'mic_plan'"
              v-model="widget.scope"
              class="q-mt-xs"
              dense
              outlined
              emit-value
              map-options
              :options="scopeOptions"
              :label="t('display.editor.scope')"
              data-testid="view-widget-scope"
            />
            <q-toggle
              v-if="widget.type === 'mic_plan'"
              v-model="widget.follow"
              dense
              :label="t('display.editor.follow')"
              data-testid="view-widget-follow"
            >
              <q-tooltip>{{ t('display.editor.followHint') }}</q-tooltip>
            </q-toggle>
            <!-- Only meaningful with Follow on (the bounded, scrolling card); empty = no limit. -->
            <NumberField
              v-if="widget.type === 'mic_plan'"
              v-model="widget.max_songs"
              integer
              live
              nullable
              class="q-mt-xs"
              clearable
              :min="1"
              :max="50"
              :disable="!widget.follow"
              :label="t('display.editor.maxSongs')"
              :hint="t('display.editor.maxSongsHint')"
              data-testid="view-widget-max-songs"
            />
            <q-select
              v-if="widget.type === 'custom_fields' || widget.type === 'mic_plan'"
              v-model="widget.fields"
              class="q-mt-xs"
              dense
              outlined
              multiple
              use-chips
              use-input
              new-value-mode="add-unique"
              hide-dropdown-icon
              :options="fieldOptions"
              :label="t('display.editor.fields')"
              :hint="t('display.editor.fieldsHint')"
              data-testid="view-widget-fields"
            />
          </div>
          <div class="row items-center q-gutter-sm q-mt-sm">
            <q-select
              v-model="addType"
              dense
              outlined
              emit-value
              map-options
              style="min-width: 220px"
              :options="addOptions"
              :label="t('display.editor.addWidget')"
              data-testid="view-add-type"
            />
            <q-btn
              no-caps
              outline
              icon="add"
              data-edit
              :label="t('display.editor.add')"
              :disable="!addType || widgets.length >= maxWidgets"
              data-testid="view-add"
              @click="addWidget"
            />
          </div>
        </div>

        <!-- The preview: the same components a screen draws, with the job's data. -->
        <div class="col-12 col-md-7">
          <div class="text-subtitle2 q-mb-xs">
            {{ t('display.editor.preview') }}
          </div>
          <div
            class="view-preview"
            data-testid="view-preview"
          >
            <!-- Follow is left off here on purpose: it bounds the card and scrolls the running song to
                 its top, which would fight the preview's own layout. It only acts on a real screen.
                 With follow off max_songs is ignored too, so the preview always shows the full list. -->
            <div class="view-preview-grid">
              <DisplayWidget
                v-for="(widget, index) in widgets"
                :key="index"
                :type="widget.type"
                :span="widget.span"
                :source="sources[widget.type] || 'link'"
                :planning="preview.planning || []"
                :live="liveForType(widget.type, preview.live || {})"
                :fields="widget.fields || []"
                :scope="widget.scope || 'all'"
                :follow="false"
              />
            </div>
          </div>
        </div>
      </q-card-section>

      <q-card-actions align="right">
        <q-btn
          v-close-popup
          flat
          no-caps
          :label="t('common.cancel')"
        />
        <AsyncBtn
          color="primary"
          no-caps
          :disable="!name.trim() || !widgets.length"
          :label="t('common.save')"
          data-testid="view-save"
          :action="save"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import AsyncBtn from '@/components/AsyncBtn.vue';
import { computed, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { api } from '@/boot/api';
import DisplayWidget from '@/components/display/DisplayWidget.vue';
import NumberField from '@/components/NumberField.vue';
import { liveForType } from '@/utils/displayLive';

// A custom view, edited with a live preview (issue #199). The left column sets what is shown, in
// which order and how wide; the right column draws it with the job's current planning and live data.
// `view` is null for a new view, or ``{ id, name, grid }`` to edit one (a built-in is copied first).
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  jobId: { type: String, required: true },
  view: { type: Object, default: null },
  widgetTypes: { type: Array, default: () => [] },
});
const emit = defineEmits(['update:modelValue', 'saved']);
const { t } = useI18n();
const $q = useQuasar();

const maxWidgets = 12;
const name = ref('');
const widgets = ref([]);
const addType = ref(null);
const preview = reactive({ planning: [], live: {} });
const sources = ref({});

const spanOptions = [1, 2, 3, 4].map((value) => ({ label: `${value} / 4`, value }));
const addOptions = computed(() =>
  props.widgetTypes.map((type) => ({ label: t(`display.widgets.${type}`), value: type })),
);
// Every custom field the show uses: the running event's keys, plus those on the whole running order.
const fieldOptions = computed(() => {
  const keys = new Set(preview.live?.custom?.keys || []);
  for (const event of preview.live?.schedule?.events || []) {
    for (const key of Object.keys(event.custom || {})) keys.add(key);
  }
  return [...keys];
});
const scopeOptions = [
  { label: t('display.editor.scopeAll'), value: 'all' },
  { label: t('display.editor.scopeCurrentNext'), value: 'current_next' },
];

function widgetOf(type) {
  return { type, span: type === 'mic_board' || type === 'mic_plan' ? 2 : 1, fields: [], scope: 'all', follow: false, max_songs: null };
}

watch(
  () => props.modelValue,
  async (open) => {
    if (!open) return;
    name.value = props.view?.name || '';
    widgets.value = (props.view?.grid?.widgets || [widgetOf('mic_board')]).map((w) => ({
      type: w.type,
      span: w.span || 1,
      fields: [...(w.fields || [])],
      scope: w.scope || 'all',
      follow: w.follow === true,
      max_songs: Number.isInteger(w.max_songs) ? w.max_songs : null,
    }));
    addType.value = null;
    await loadPreview();
  },
);

async function loadPreview() {
  try {
    const { data } = await api.get('/display/preview', { params: { job_id: props.jobId } });
    preview.planning = data.planning || [];
    preview.live = data.live || {};
    sources.value = data.widget_sources || {};
  } catch {
    $q.notify({ type: 'negative', message: t('display.manage.failed') });
  }
}

function move(index, step) {
  const target = index + step;
  const list = [...widgets.value];
  [list[index], list[target]] = [list[target], list[index]];
  widgets.value = list;
}

function addWidget() {
  if (!addType.value || widgets.value.length >= maxWidgets) return;
  widgets.value = [...widgets.value, widgetOf(addType.value)];
  addType.value = null;
}

function payloadGrid() {
  return {
    widgets: widgets.value.map((w) => {
      const item = { type: w.type, span: w.span };
      if (w.type === 'custom_fields' || w.type === 'mic_plan') {
        item.fields = w.fields.map((f) => String(f).trim()).filter(Boolean);
      }
      if (w.type === 'mic_plan') {
        item.scope = w.scope;
        // Strict bool: the API rejects anything else (a cleared toggle can read null).
        item.follow = w.follow === true;
        // A whole number or null (an emptied input reads '' or null); the API rejects anything else.
        item.max_songs = Number.isInteger(w.max_songs) ? w.max_songs : null;
      }
      return item;
    }),
  };
}

async function save() {
  const body = { name: name.value.trim(), grid: payloadGrid() };
  try {
    const { data } = props.view?.id
      ? await api.patch(`/display/presets/${props.view.id}`, body, { params: { job_id: props.jobId } })
      : await api.post('/display/presets', { job_id: props.jobId, ...body });
    emit('saved', data);
    emit('update:modelValue', false);
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('display.manage.failed') });
  }
}
</script>

<style scoped>
.view-editor {
  width: 100%;
  height: 100%;
  max-width: none;
}
.view-editor-body {
  overflow: auto;
}
.view-editor-row {
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 6px;
}
.view-preview {
  background: #0c1114;
  color: #e6f2ef;
  border-radius: 8px;
  padding: 12px;
  min-height: 240px;
}
.view-preview-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}
@media (max-width: 599px) {
  .view-preview-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
