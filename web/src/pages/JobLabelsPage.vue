<template>
  <q-page
    class="q-pa-md"
    data-testid="job-labels-page"
    data-view-ok
  >
    <EcPageHeader
      :title="t('labels.pageTitle')"
      :back-label="hasJob ? t('labels.back') : t('labels.backToJobs')"
      :back-to="hasJob ? `/jobs/${jobId}` : '/'"
    >
      <template v-if="auth.canEdit">
        <q-btn
          v-if="chosen"
          flat
          no-caps
          color="negative"
          icon="delete"
          :label="t('labels.removeDesign')"
          data-testid="label-design-remove"
          @click="remove"
        />
        <q-btn
          v-if="chosen"
          outline
          no-caps
          color="primary"
          icon="save"
          :label="t('app.actions.save')"
          data-testid="label-design-save"
          @click="save(chosen.name, chosen.id)"
        />
        <q-btn
          outline
          no-caps
          color="primary"
          icon="save_as"
          :label="t('labels.saveAsNew')"
          data-testid="label-design-save-new"
          @click="saveAsNew"
        />
      </template>
      <q-btn
        unelevated
        no-caps
        color="primary"
        icon="print"
        :label="t('app.actions.print')"
        :disable="!hasJob || !items[kind].length"
        data-testid="label-open-print"
        @click="printing = true"
      />
    </EcPageHeader>

    <div class="row q-col-gutter-sm q-mb-md">
      <div class="col-12 col-sm-4 col-md-3">
        <q-select
          v-model="kind"
          dense
          outlined
          emit-value
          map-options
          :options="LABEL_KINDS.map((value) => ({ value, label: t(`labels.kinds.${value}`) }))"
          :label="t('labels.labelFor')"
          data-testid="label-kind"
        />
      </div>
      <div class="col-12 col-sm-8 col-md-4">
        <q-select
          :model-value="chosen?.id ?? null"
          dense
          outlined
          clearable
          emit-value
          map-options
          :options="saved.map(({ id, name }) => ({ value: id, label: name }))"
          :label="t('labels.savedDesign')"
          :disable="!saved.length"
          data-testid="label-saved"
          @update:model-value="open"
        />
      </div>
    </div>

    <!-- Without a job the editor previews with made-up items; a job brings the real ones, and printing. -->
    <div
      v-if="!hasJob"
      class="row items-center q-col-gutter-sm q-mb-md"
    >
      <div class="col-12 col-md-5">
        <q-select
          v-model="jobPick"
          dense
          outlined
          use-input
          hide-selected
          fill-input
          input-debounce="250"
          :options="jobOptions"
          :label="t('labels.openWithJob')"
          :hint="t('labels.openWithJobHint')"
          data-testid="label-job"
          @filter="findJobs"
          @update:model-value="(job) => router.push(`/jobs/${job.value}/labels`)"
        />
      </div>
    </div>
    <EcEmptyState
      v-if="hasJob && loaded && !items[kind].length"
      icon="label"
      :text="t('labels.nothing')"
      class="q-mb-md"
      data-testid="label-nothing"
    />
    <EcLabelEditor
      v-if="loaded"
      :key="kind"
      v-model="designs[kind]"
      class="job-labels__editor"
      :fields="labelFields(kind, used, t)"
      :fields-title="t(`labels.fieldsOf.${kind}`)"
      :repeats="labelRepeats(kind, t)"
      :items="previewed"
      :item-name="nameOf"
      :content="content"
      :ready-made="readyMade"
      :labels="labelEditorTexts(t)"
    />

    <LabelPrintDialog
      v-if="hasJob"
      v-model="printing"
      :job-id="jobId"
      :design="designs[kind]"
      :items="items[kind]"
      :name-of="nameOf"
      :caption-of="captionOf"
      :content="content"
      :design-options="readyMade"
      :design-key="pickedKey[kind] ?? ''"
      :initial="kind === 'device' ? boxPicks(items.device) : undefined"
      @choose="choose"
      @fit="fit"
    />
  </q-page>
</template>

<script setup>
// Labels that users make themselves, for the devices and the cables of a job (EcLabelEditor from the shared ui
// package). The simple labels for stageboxes are in StageboxLabelsDialog.vue.
import { computed, onMounted, onUnmounted, reactive, ref, shallowReactive } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { createDesign } from '@sj-tech-sweden/label-printing';
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router';
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue';
import EcLabelEditor from '@sj-tech-sweden/ui/vue/EcLabelEditor.vue';
import EcPageHeader from '@sj-tech-sweden/ui/vue/EcPageHeader.vue';
import { api } from '@/boot/api';
import LabelPrintDialog from '@/components/LabelPrintDialog.vue';
import { useConfirm } from '@/composables/useConfirm';
import { useJobSocket } from '@/composables/useJobSocket';
import { usePrompt } from '@/composables/usePrompt';
import { useAuthStore } from '@/stores/auth';
import { useLabelDesignsStore } from '@/stores/labelDesigns';
import { apiErrorText } from '@/utils/errors';
import { boxPicks } from '@/utils/labels';
import {
  LABEL_KINDS,
  labelContent,
  labelEditorTexts,
  labelFields,
  exampleLabelData,
  labelItems,
  labelRepeats,
  numbered,
  readyMadeLabels,
  usedFields,
} from '@/utils/labelEditor';

const { t, te } = useI18n();
const $q = useQuasar();
const confirm = useConfirm();
const prompt = usePrompt();
const auth = useAuthStore();
const store = useLabelDesignsStore();
const router = useRouter();
// Without a job (the page opened from the menu) the editor shows examples and nothing can be printed.
const jobId = useRoute().params.jobId ?? '';
const hasJob = !!jobId;

const kind = ref('device');
const loaded = ref(false);
const printing = ref(false);
const items = ref(Object.fromEntries(LABEL_KINDS.map((each) => [each, []])));
const designs = shallowReactive(
  Object.fromEntries(LABEL_KINDS.map((each) => [each, readyMadeLabels(each, t)[0].design])),
);
// The saved design that each kind of label was opened from
const opened = reactive({});
// Which option of the print dialog's list is open, as `saved:<id>` or `ready:<name>`: empty when the design was
// picked in the editor itself.
const pickedKey = reactive({});

// The designs as they were opened or saved. The editor gives a new one with every change.
const kept = { ...designs };

/** Asks first when there are changes to one of these kinds of labels that would be lost. */
const mayLose = (kinds) =>
  new Promise((resolve) => {
    if (kinds.every((each) => designs[each] === kept[each])) return resolve(true);
    confirm({ title: t('labels.leaveTitle'), message: t('labels.leaveQuestion'), okLabel: t('labels.leave'), danger: true })
      .onOk(() => resolve(true))
      .onCancel(() => resolve(false));
  });
onBeforeRouteLeave(() => mayLose(LABEL_KINDS));

const content = labelContent(t, te);
const NAMES = {
  device: (item) => item.name,
  cable: (item) => `${item.from.text} → ${item.to.text}`,
  channel: (item) => item.text,
  job: (item) => item.job.title,
};
const nameOf = (item) => NAMES[kind.value](item);
const captionOf = (item) =>
  ({
    device: [item.product],
    cable: [item.name, item.carries, content.value({ source: 'signal' }, item)],
    channel: [item.mic, item.list],
    job: [item.job.venue, item.job.dates],
  })[kind.value]
    .filter(Boolean)
    .join(' · ');

const previewed = computed(() => numbered(items.value[kind.value], auth.user?.email));
const saved = computed(() => store.items.filter((item) => item.kind === kind.value));
const chosen = computed(() => saved.value.find(({ id }) => id === opened[kind.value]) ?? null);
const used = computed(() => usedFields(designs[kind.value]));
const readyMade = computed(() => [
  ...saved.value.map(({ id, name, design }) => ({
    key: `saved:${id}`,
    label: name,
    design,
    group: t('labels.groupOwn'),
  })),
  ...readyMadeLabels(kind.value, t, items.value[kind.value]).map((each) => ({
    ...each,
    key: `ready:${each.label}`,
    group: t('labels.groupApp'),
  })),
]);

// A design picked in the print dialog is opened like one from the editor's ready-made list. A saved one keeps its
// link to the saved design, so that Save changes that one.
async function choose({ key, design }) {
  if (!(await mayLose([kind.value]))) return;
  opened[kind.value] = key.startsWith('saved:') ? key.slice(6) : null;
  pickedKey[kind.value] = key;
  kept[kind.value] = designs[kind.value] = createDesign(design);
}
// The design scaled to the roll in the printer is a changed one, no longer the option that was picked.
function fit(design) {
  designs[kind.value] = design;
  pickedKey[kind.value] = '';
}
async function open(id) {
  if (id && !(await mayLose([kind.value]))) return;
  opened[kind.value] = id;
  pickedKey[kind.value] = id ? `saved:${id}` : '';
  if (chosen.value) kept[kind.value] = designs[kind.value] = createDesign(chosen.value.design);
}
async function save(name, id) {
  const [of, design] = [kind.value, designs[kind.value]];
  try {
    opened[of] = (await store.save({ id, kind: of, name, design })).id;
    pickedKey[of] = `saved:${opened[of]}`;
    kept[of] = design;
    $q.notify({ type: 'positive', message: t('labels.saved') });
  } catch (error) {
    $q.notify({ type: 'negative', message: apiErrorText(error) });
  }
}
const saveAsNew = () =>
  prompt({
    title: t('labels.saveAsNew'),
    message: t('labels.saveAsNewHelp'),
    label: t('labels.designName'),
    okLabel: t('app.actions.save'),
    field: { maxlength: 160 },
  }).onOk((name) => save(name.trim()));
const remove = () =>
  confirm({
    title: t('labels.removeDesign'),
    message: t('labels.removeDesignQuestion', { name: chosen.value.name }),
    danger: true,
  }).onOk(async () => {
    try {
      await store.remove(chosen.value.id);
    } catch (error) {
      $q.notify({ type: 'negative', message: apiErrorText(error) });
    }
  });

// The link is made when the label is printed. Until then the QR code holds one that is just as long, so that it looks
// and is checked as it will be printed.
const LINK_TOKEN_LENGTH = 291; // of a share token, api/app/domains/share/service.py
const exampleLink = (id) => `${window.location.origin}/jobs/${jobId}/view?token=${'x'.repeat(LINK_TOKEN_LENGTH)}&device=${id}`;
async function load() {
  if (!hasJob) {
    items.value = labelItems(exampleLabelData(), (id) => `${window.location.origin}/jobs/example/view?device=${id}`);
    return;
  }
  const { data } = await api.get(`/reports/jobs/${jobId}/labels/items`);
  items.value = labelItems(data, exampleLink);
}

// The jobs to open the page with, found as the user types.
const jobPick = ref(null);
const jobOptions = ref([]);
async function findJobs(text, update) {
  try {
    const { data } = await api.get('/jobs', { params: { search: text || undefined, newest_first: true, limit: 20 } });
    update(() => {
      jobOptions.value = data.map(({ id, title }) => ({ value: id, label: title }));
    });
  } catch {
    update(() => {
      jobOptions.value = [];
    });
  }
}
let timer = null;
const socket = useJobSocket(jobId, () => {
  if (!hasJob) return;
  clearTimeout(timer);
  timer = setTimeout(() => load().catch(() => {}), 800);
});
const leave = store.open();
onUnmounted(() => {
  clearTimeout(timer);
  leave();
});
onMounted(async () => {
  try {
    await Promise.all([load(), store.load()]);
  } catch (error) {
    $q.notify({ type: 'negative', message: apiErrorText(error) });
  }
  loaded.value = true;
  if (hasJob) socket.connect();
});
</script>

<style scoped>
@media (min-width: 1024px) {
  .job-labels__editor {
    height: max(560px, calc(100vh - 230px));
  }
}
</style>
