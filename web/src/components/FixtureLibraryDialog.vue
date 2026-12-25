<template>
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card class="library-card column no-wrap">
      <q-card-section class="row items-center q-pb-none">
        <div class="text-h6 col">
          {{ t('workspace.library') }}
        </div>
        <q-btn
          v-close-popup
          flat
          round
          icon="close"
          :aria-label="t('common.cancel')"
        />
      </q-card-section>

      <q-card-section class="q-gutter-sm">
        <div class="text-caption text-grey-6">
          {{ t('lights.subtitle') }}
        </div>
        <div class="row q-col-gutter-sm items-center">
          <q-input
            v-model="newType"
            class="col"
            dense
            outlined
            :label="t('workspace.typeName')"
            data-testid="library-type-name"
            @keyup.enter="addType"
          />
          <q-btn
            color="primary"
            no-caps
            icon="add"
            data-edit
            :disable="!newType.trim()"
            :label="t('workspace.addType')"
            data-testid="library-add-type"
            @click="addType"
          />
        </div>
        <StockwireProductPicker
          :model-value="null"
          gear-type="fixture"
          :label="t('lights.fromStockwire')"
          :hint="t('lights.fromStockwireHint')"
          @update:model-value="importFromStockwire"
        />
      </q-card-section>

      <q-separator />
      <div class="col scroll">
        <div
          v-if="!library.types.length"
          class="q-pa-md text-grey-6"
        >
          {{ t('workspace.noTypes') }}
        </div>
        <q-expansion-item
          v-for="type in library.types"
          :key="type.id"
          group="types"
          :label="type.name"
          :caption="[type.manufacturer, `${type.modes.length} ${t('workspace.modes')}`].filter(Boolean).join(' · ')"
          data-testid="library-type"
        >
          <div class="q-pa-md q-gutter-sm">
            <div class="row q-col-gutter-sm">
              <q-input
                :model-value="type.name"
                class="col-12 col-sm-6"
                dense
                outlined
                :label="t('workspace.typeName')"
                @change="(v) => saveType(type, { name: v })"
              />
              <q-input
                :model-value="type.manufacturer"
                class="col-12 col-sm-6"
                dense
                outlined
                :label="t('workspace.maker')"
                @change="(v) => saveType(type, { manufacturer: v })"
              />
              <NumberField
                :model-value="type.weight_kg"
                nullable
                class="col-6"
                :label="t('lights.typeWeight')"
                @update:model-value="(v) => saveType(type, { weight_kg: v })"
              />
              <NumberField
                :model-value="type.power_watts"
                nullable
                class="col-6"
                :label="t('lights.typePower')"
                @update:model-value="(v) => saveType(type, { power_watts: v })"
              />
            </div>
            <q-badge
              v-if="type.source !== 'manual'"
              color="teal"
              :label="type.source"
            />
            <q-select
              :model-value="null"
              dense
              outlined
              use-input
              hide-dropdown-icon
              input-debounce="250"
              :options="qlcOptions"
              :option-label="(o) => `${o.manufacturer} ${o.model}`"
              :label="t('fixtureVisual.fromQlc')"
              :hint="t('fixtureVisual.fromQlcHint')"
              data-edit
              data-testid="library-qlcplus"
              @filter="searchQlc"
              @update:model-value="(fixture) => fillFromQlc(type, fixture)"
            >
              <template #option="scope">
                <q-item v-bind="scope.itemProps">
                  <q-item-section>
                    <q-item-label>{{ scope.opt.manufacturer }} {{ scope.opt.model }}</q-item-label>
                    <q-item-label caption>
                      {{ scope.opt.modes.map((m) => m.name).join(' · ') }}
                    </q-item-label>
                  </q-item-section>
                </q-item>
              </template>
              <template #no-option>
                <q-item>
                  <q-item-section class="text-grey-6">
                    {{ t('fixtureVisual.fromQlcNone') }}
                  </q-item-section>
                </q-item>
              </template>
            </q-select>
            <template v-if="gdtfShareOn">
              <q-select
                :model-value="null"
                dense
                outlined
                use-input
                hide-dropdown-icon
                input-debounce="300"
                :options="gdtfOptions"
                :option-label="(o) => `${o.manufacturer} ${o.fixture}`"
                :label="t('gdtfShare.fill')"
                :hint="t('gdtfShare.fillHint')"
                :loading="gdtfBusy"
                data-edit
                data-testid="library-gdtf-share"
                @filter="searchGdtf"
                @update:model-value="(row) => fillFromGdtf(type, row)"
              >
                <template #option="scope">
                  <q-item v-bind="scope.itemProps">
                    <q-item-section>
                      <q-item-label>{{ scope.opt.manufacturer }} {{ scope.opt.fixture }}</q-item-label>
                      <q-item-label caption>
                        {{ [scope.opt.revision, scope.opt.modes.map((m) => m.name).join(' · ')].filter(Boolean).join(' · ') }}
                      </q-item-label>
                    </q-item-section>
                    <q-item-section side>
                      <!-- GDTF Share's rule: say who uploaded the file -->
                      <q-badge
                        :color="scope.opt.uploader === 'manufacturer' ? 'teal' : 'grey-7'"
                        :label="t(`gdtfShare.uploader.${scope.opt.uploader}`)"
                      />
                    </q-item-section>
                  </q-item>
                </template>
                <template #no-option>
                  <q-item>
                    <q-item-section class="text-grey-6">
                      {{ gdtfError || t('gdtfShare.none') }}
                    </q-item-section>
                  </q-item>
                </template>
              </q-select>
              <PoweredByGdtf />
            </template>

            <div class="text-subtitle2">
              {{ t('workspace.modes') }}
            </div>
            <div
              v-for="mode in type.modes"
              :key="mode.id"
              class="row q-col-gutter-xs items-center"
              data-testid="library-mode"
            >
              <q-input
                :model-value="mode.name"
                class="col"
                dense
                outlined
                :label="t('lights.mode')"
                @change="(v) => saveMode(type, mode, { name: v })"
              />
              <NumberField
                :model-value="mode.footprint"
                integer
                class="col-4"
                :min="1"
                :max="512"
                :label="t('lights.colFootprint')"
                @update:model-value="(v) => saveMode(type, mode, { footprint: v })"
              />
              <q-btn
                flat
                dense
                round
                icon="view_in_ar"
                :color="hasLayout(mode.visual) ? 'amber-7' : 'grey-6'"
                :aria-label="t('fixtureVisual.open')"
                data-view-ok
                data-testid="library-mode-visual"
                @click="visualFor = { type, mode }"
              >
                <q-tooltip>
                  {{ hasLayout(mode.visual) ? t('fixtureVisual.set', { n: layoutChannels(mode.visual) }) : t('fixtureVisual.unset') }}
                </q-tooltip>
              </q-btn>
              <q-btn
                flat
                dense
                round
                color="negative"
                icon="close"
                :aria-label="t('workspace.remove')"
                @click="run(() => library.deleteMode(context.value, type.id, mode.id))"
              />
            </div>
            <div class="row q-col-gutter-xs items-center">
              <q-input
                v-model="drafts[type.id].name"
                class="col"
                dense
                outlined
                :label="t('workspace.modeName')"
                data-testid="library-mode-name"
              />
              <NumberField
                v-model="drafts[type.id].footprint"
                live
                nullable
                integer
                class="col-4"
                :min="1"
                :max="512"
                :label="t('lights.colFootprint')"
                data-testid="library-mode-footprint"
              />
              <q-btn
                color="primary"
                dense
                no-caps
                icon="add"
                data-edit
                :disable="!drafts[type.id].name.trim() || !drafts[type.id].footprint"
                :label="t('workspace.addMode')"
                data-testid="library-add-mode"
                @click="addMode(type)"
              />
            </div>
            <q-btn
              flat
              no-caps
              color="negative"
              icon="delete"
              data-edit
              :label="t('workspace.deleteType')"
              @click="removeType(type)"
            />
          </div>
        </q-expansion-item>
      </div>
    </q-card>
    <FixtureVisualDialog
      :model-value="!!visualFor"
      :mode="visualFor?.mode"
      :type-name="visualFor?.type.name"
      @update:model-value="(v) => !v && (visualFor = null)"
      @save="(visual) => saveMode(visualFor.type, visualFor.mode, { visual })"
    />
  </q-dialog>
</template>

<script setup>
import { apiErrorText } from '@/utils/errors';
import { computed, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useFixtureLibraryStore } from '@/stores/fixtureLibrary';
import StockwireProductPicker from '@/components/StockwireProductPicker.vue';
import FixtureVisualDialog from '@/components/FixtureVisualDialog.vue';
import { hasLayout, layoutChannels } from '@/utils/fixtureVisual';
import NumberField from '@/components/NumberField.vue';
import PoweredByGdtf from '@/components/PoweredByGdtf.vue';
import { loadEnabledIntegrations } from '@/utils/integrations';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  // Either a job or a venue owns the library; the dialog builds its store context from whichever is
  // provided (venue takes precedence so a venue mount never silently hits the job endpoints).
  jobId: { type: String, default: null },
  venueId: { type: String, default: null },
});
const emit = defineEmits(['update:modelValue']);
const { t } = useI18n();
const $q = useQuasar();
const library = useFixtureLibraryStore();
const newType = ref('');
const drafts = reactive({});
// the mode whose 3D layout is open: { type, mode }
const visualFor = ref(null);

const context = computed(() =>
  props.venueId
    ? { kind: 'venue', id: props.venueId }
    : { kind: 'job', id: props.jobId },
);

watch(
  () => library.types,
  (types) => {
    for (const type of types) drafts[type.id] ||= { name: '', footprint: null };
  },
  { immediate: true, deep: true },
);
watch(
  () => props.modelValue,
  (open) => {
    if (open) library.fetch(context.value).catch(() => {});
  },
);

async function run(action) {
  try {
    await action();
  } catch (err) {
    $q.notify({
      type: 'negative',
      message: apiErrorText(err),
    });
  }
}

const saveType = (type, changes) => run(() => library.updateType(context.value, type.id, changes));
const saveMode = (type, mode, changes) =>
  run(() => library.updateMode(context.value, type.id, mode.id, changes));

function addType() {
  const name = newType.value.trim();
  if (!name) return;
  run(async () => {
    await library.createType(context.value, { name });
    newType.value = '';
  });
}

function addMode(type) {
  const draft = drafts[type.id];
  run(async () => {
    await library.createMode(context.value, type.id, { name: draft.name.trim(), footprint: draft.footprint });
    draft.name = '';
    draft.footprint = null;
  });
}

function removeType(type) {
  $q.dialog({ title: t('workspace.deleteType'), message: type.name, cancel: true, persistent: true }).onOk(() =>
    run(() => library.deleteType(context.value, type.id)),
  );
}

// GDTF Share search, shown when an admin has entered the organisation's own login (Settings)
const gdtfShareOn = ref(false);
loadEnabledIntegrations()
  .then((flags) => (gdtfShareOn.value = !!flags?.gdtf_share))
  .catch(() => {});
const gdtfOptions = ref([]);
const gdtfError = ref('');
const gdtfBusy = ref(false);
function searchGdtf(query, update, abort) {
  if (query.trim().length < 2) {
    abort();
    return;
  }
  gdtfError.value = '';
  library
    .searchGdtfShare(query)
    .then((rows) => update(() => (gdtfOptions.value = rows)))
    .catch((err) => {
      gdtfError.value = apiErrorText(err);
      update(() => (gdtfOptions.value = []));
    });
}
// A fill replaces the 3D layout of every mode it names: ask first when the type already has one,
// since an editor may have set it by hand.
function confirmReplace(type, name, action) {
  // the type as the library holds it now (a fill just before may have added layouts)
  const current = library.types.find((x) => x.id === type.id) || type;
  if (!current.modes.some((m) => hasLayout(m.visual))) return action();
  $q.dialog({
    title: t('fixtureVisual.replaceTitle'),
    message: t('fixtureVisual.replaceMessage', { name }),
    cancel: true,
    persistent: true,
  }).onOk(action);
}

function fillFromGdtf(type, row) {
  if (!row) return;
  gdtfOptions.value = [];
  confirmReplace(type, `${row.manufacturer} ${row.fixture}`, () => doFillFromGdtf(type, row));
}
function doFillFromGdtf(type, row) {
  gdtfBusy.value = true;
  run(async () => {
    await library.fillFromGdtfShare(context.value, type.id, row.rid);
    $q.notify({
      type: 'positive',
      message: t('fixtureVisual.fromQlcDone', { name: `${row.manufacturer} ${row.fixture}` }),
    });
  }).finally(() => (gdtfBusy.value = false));
}

// QLC+ library search: two letters or more, so a viewer typing does not page the whole library
const qlcOptions = ref([]);
function searchQlc(query, update, abort) {
  if (query.trim().length < 2) {
    abort();
    return;
  }
  library
    .searchQlcplus(query)
    .then((rows) => update(() => (qlcOptions.value = rows)))
    .catch(() => abort());
}

function fillFromQlc(type, fixture) {
  if (!fixture) return;
  // the next search starts empty, so a stale list from this one can't be picked from
  qlcOptions.value = [];
  confirmReplace(type, `${fixture.manufacturer} ${fixture.model}`, () => doFillFromQlc(type, fixture));
}
function doFillFromQlc(type, fixture) {
  run(async () => {
    await library.fillFromQlcplus(context.value, type.id, fixture);
    $q.notify({
      type: 'positive',
      message: t('fixtureVisual.fromQlcDone', { name: `${fixture.manufacturer} ${fixture.model}` }),
    });
  });
}

function importFromStockwire(product) {
  if (!product?.id) return;
  run(async () => {
    const data = await library.importFromStockwire(context.value, product.id);
    $q.notify({ type: 'positive', message: t('lights.fromStockwireDone', { name: data.name }) });
  });
}
</script>

<style scoped>
.library-card {
  width: 640px;
  max-width: 100vw;
  max-height: 90vh;
}
</style>
