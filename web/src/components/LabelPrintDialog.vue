<template>
  <AppDialog
    :model-value="modelValue"
    :title="t('labels.choose')"
    data-testid="label-print-dialog"
    data-view-ok
    @update:model-value="(open) => emit('update:modelValue', open)"
  >
    <div class="column q-gutter-sm">
      <!-- Which design is printed: the saved ones and the ready-made ones, so it is chosen here
           and not only on the page behind. -->
      <q-select
        v-if="designOptions.length"
        :model-value="designIndex"
        :display-value="designIndex === null ? t('labels.designOpen') : undefined"
        dense
        outlined
        emit-value
        map-options
        :options="designChoices"
        :label="t('labels.design')"
        :hint="t('labels.designHelp')"
        :disable="busy"
        data-testid="label-design"
        @update:model-value="(index) => emit('choose', designOptions[index])"
      />
      <q-btn-toggle
        v-model="target"
        spread
        unelevated
        no-caps
        toggle-color="primary"
        :options="targets"
        :disable="busy"
      />
      <div
        v-if="target === 'brother' && !connected"
        class="row items-center q-gutter-sm"
      >
        <EcStatusChip
          tone="warning"
          :label="t('labels.noPrinter')"
        />
        <q-btn
          flat
          dense
          no-caps
          color="primary"
          :label="t('labels.connectPrinter')"
          :loading="connecting"
          data-testid="label-connect"
          @click="connectPrinter"
        />
      </div>
      <!-- The roll the printer says is loaded, read again on demand because it may be changed. -->
      <div
        v-if="target === 'brother' && connected"
        class="column q-gutter-xs"
        data-testid="label-roll"
      >
        <div class="row items-center q-gutter-sm">
          <EcStatusChip
            :tone="roll ? 'success' : 'warning'"
            :label="rollText"
            data-testid="label-roll-text"
          />
          <q-btn
            flat
            dense
            no-caps
            color="primary"
            icon="refresh"
            :label="t('labels.rollReread')"
            :loading="reading"
            data-testid="label-roll-reread"
            @click="readRoll"
          />
        </div>
        <EcBanner
          v-if="rollMismatch"
          tone="warning"
          data-testid="label-roll-mismatch"
        >
          {{ rollMismatch }}
          <q-btn
            flat
            dense
            no-caps
            color="primary"
            icon="aspect_ratio"
            :label="t('labels.fitToRoll')"
            data-testid="label-fit"
            @click="fitToRoll"
          />
        </EcBanner>
      </div>
      <q-select
        v-if="hasLink"
        v-model="lifetime"
        dense
        outlined
        emit-value
        map-options
        :options="lifetimeOptions(auth.canEdit, t)"
        :label="t('labels.lifetime')"
        data-testid="label-lifetime"
      />

      <q-input
        v-model="search"
        dense
        outlined
        clearable
        :label="t('labels.searchItems')"
        data-testid="label-search"
      >
        <template #prepend>
          <q-icon name="search" />
        </template>
      </q-input>
      <q-checkbox
        v-if="shown.length"
        :model-value="allShown"
        :label="t('labels.chooseAll')"
        data-testid="label-all"
        @update:model-value="chooseAll"
      />
      <q-list
        v-if="shown.length"
        dense
        bordered
        separator
        class="label-print__items rounded-borders"
      >
        <q-item
          v-for="item in shown"
          :key="item.id"
          v-ripple
          tag="label"
          data-testid="label-item"
        >
          <q-item-section side>
            <q-checkbox
              :model-value="picked.has(item.id)"
              :aria-label="nameOf(item)"
              @update:model-value="picked = togglePick(picked, item.id)"
            />
          </q-item-section>
          <q-item-section>
            <q-item-label>{{ nameOf(item) }}</q-item-label>
            <q-item-label
              v-if="captionOf(item)"
              caption
            >
              {{ captionOf(item) }}
            </q-item-label>
          </q-item-section>
        </q-item>
      </q-list>
      <EcEmptyState
        v-else
        dense
        :text="t('labels.noMatch')"
      />

      <NumberField
        v-model="copies"
        live
        nullable
        integer
        dense
        outlined
        :min="1"
        :max="99"
        :label="t('labels.copies')"
        :disable="busy"
        data-testid="label-copies"
      />
      <EcBanner
        v-if="warnings.length"
        tone="warning"
        data-testid="label-warnings"
      >
        <div
          v-for="warning in warnings"
          :key="warning"
        >
          {{ warning }}
        </div>
      </EcBanner>
      <div
        v-if="busy && progress"
        role="status"
      >
        <q-linear-progress
          :value="progress.sent / progress.count"
          color="primary"
        />
        {{ t('labels.progress', progress) }}
      </div>
      <EcBanner
        v-if="error"
        tone="danger"
        data-testid="label-error"
      >
        {{ error }}
      </EcBanner>
    </div>
    <template #actions>
      <q-btn
        v-if="busy && target === 'brother'"
        flat
        no-caps
        color="negative"
        icon="stop"
        :label="t('labels.stop')"
        data-testid="label-stop"
        @click="stop?.abort()"
      />
      <q-btn
        v-else
        v-close-popup
        flat
        no-caps
        :label="t('app.actions.cancel')"
      />
      <q-btn
        unelevated
        no-caps
        color="primary"
        icon="print"
        :label="t('labels.printCount', { count: chosen.length * (copies || 0) }, chosen.length * (copies || 0))"
        :loading="busy"
        :disable="!chosen.length || !copies || (target === 'brother' && !connected)"
        data-testid="label-print"
        @click="print"
      />
    </template>
  </AppDialog>
</template>

<script setup>
// Prints a design of the label editor for the items that are chosen: straight to a Brother QL, or with the print window
// of the browser.
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import {
  connect,
  isConnected,
  isSupported,
  fitDesign,
  onDisconnect,
  printDesign,
  printOnPaper,
  readStatus,
} from '@sj-tech-sweden/label-printing';
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue';
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue';
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import { api } from '@/boot/api';
import AppDialog from '@/components/AppDialog.vue';
import NumberField from '@/components/NumberField.vue';
import { useAuthStore } from '@/stores/auth';
import { togglePick } from '@/utils/bulkRows';
import { apiErrorText } from '@/utils/errors';
import { labelWarnings, numbered, usedFields } from '@/utils/labelEditor';
import { printedMessages, printerErrorText } from '@/utils/labelPrinter';
import { lifetimeOptions } from '@/utils/labels';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  jobId: { type: String, required: true },
  design: { type: Object, required: true },
  items: { type: Array, required: true },
  nameOf: { type: Function, required: true },
  captionOf: { type: Function, required: true },
  content: { type: Object, required: true },
  // [{ key, label, group, design }]: what can be printed, as the page's editor offers it. Without any, the design is
  // the one that was given and cannot be changed here.
  designOptions: { type: Array, default: () => [] },
  // The `key` of the option that is open, or '' when the design in the editor is not one of them (it was changed
  // there). The designs are not compared: the editor writes its own version of what it is given.
  designKey: { type: String, default: '' },
  // The ids that are ticked when the dialog opens, such as the boxes of a stagebox label. Nothing is ticked without.
  initial: { type: Object, default: () => new Set() },
});
// `choose` gives the design the user picked here, `fit` the open design scaled to the roll in the printer; the page
// puts either one in its editor, so that what is printed is what is seen.
const emit = defineEmits(['update:modelValue', 'choose', 'fit']);
const { t, locale } = useI18n();
const $q = useQuasar();
const auth = useAuthStore();

// WebUSB (Chrome and Edge) reaches the Brother printer.
const target = ref(isSupported() ? 'brother' : 'system');
const targets = computed(() => [
  { label: t('labels.printerBrother'), value: 'brother', disable: !isSupported() },
  { label: t('labels.systemPrinter'), value: 'system' },
]);
const connected = ref(isConnected()); // a ref: the printer lives on a plain module object
const connecting = ref(false);
onBeforeUnmount(
  onDisconnect(() => {
    connected.value = false;
    status.value = null;
  }),
);

// What the printer says: its roll, and what it complains about. Null until it is read, or when it does not answer
// (some models do not), and then the label is printed at the size of the design.
const status = ref(null);
const reading = ref(false);
const roll = computed(() => (status.value?.mediaLoaded ? status.value.media : null));
async function readRoll() {
  if (!connected.value) return;
  reading.value = true;
  try {
    status.value = await readStatus();
  } finally {
    reading.value = false;
  }
}
const rollSize = (media) =>
  media.continuous
    ? t('labels.rollContinuous', { width: media.widthMm })
    : t('labels.rollDieCut', { width: media.widthMm, height: media.heightMm });
const rollText = computed(() => {
  if (!status.value) return t('labels.rollUnknown');
  if (!roll.value) return t('labels.rollNone', { model: status.value.model });
  return t('labels.rollLoaded', { model: status.value.model, roll: rollSize(roll.value) });
});
// The design against the roll. A continuous roll only has to match in width, the label grows along it.
const SAME_MM = 0.5;
const rollMismatch = computed(() => {
  const [media, design] = [roll.value, props.design];
  if (!media || !design) return '';
  const wide = Math.abs(design.widthMm - media.widthMm) > SAME_MM;
  const long = !media.continuous && Math.abs(design.heightMm - media.heightMm) > SAME_MM;
  if (!wide && !long) return '';
  return t('labels.rollMismatch', {
    design: `${design.widthMm} × ${design.heightMm}`,
    roll: rollSize(media),
  });
});
function fitToRoll() {
  const media = roll.value;
  if (!media) return;
  emit(
    'fit',
    fitDesign(
      props.design,
      { widthMm: media.widthMm, heightMm: media.heightMm, grow: media.continuous ? 'height' : '' },
      props.design.heightMm,
    ),
  );
}

// The picker lists each option once; the design that is open is the one that matches by value.
const designChoices = computed(() =>
  props.designOptions.map(({ label, group }, value) => ({ value, label, caption: group })),
);

const designIndex = computed(() => {
  const index = props.designOptions.findIndex(({ key }) => key === props.designKey);
  return index < 0 ? null : index;
});

const picked = ref(new Set());
const search = ref('');
const error = ref('');
const busy = ref(false);
const lifetime = ref(null);
const copies = ref(1);
const progress = ref(null);
let stop = null;
const hasLink = computed(() => usedFields(props.design).includes('link'));
const shown = computed(() => {
  const wanted = (search.value || '').trim().toLowerCase();
  return props.items.filter((item) => `${props.nameOf(item)} ${props.captionOf(item)}`.toLowerCase().includes(wanted));
});
const chosen = computed(() => props.items.filter((item) => picked.value.has(item.id)));
const allShown = computed(() => {
  const count = shown.value.filter((item) => picked.value.has(item.id)).length;
  return count === shown.value.length ? true : count ? null : false;
});
const warnings = computed(() =>
  props.modelValue
    ? labelWarnings(props.design, chosen.value, props.content, target.value === 'brother', props.nameOf, t)
    : [],
);
function chooseAll() {
  const next = new Set(picked.value);
  const add = allShown.value !== true;
  for (const { id } of shown.value) add ? next.add(id) : next.delete(id);
  picked.value = next;
}
watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    error.value = '';
    search.value = '';
    copies.value = 1;
    picked.value = new Set(props.initial);
    connected.value = isConnected();
    readRoll();
  },
);

async function connectPrinter() {
  connecting.value = true;
  try {
    await connect();
  } catch (err) {
    // closing the browser's list without a choice is not an error
    if (err?.name !== 'NotFoundError') error.value = printerErrorText(err, t) || t('labels.connectFailed');
  } finally {
    connected.value = isConnected();
    connecting.value = false;
    await readRoll();
  }
}

async function print() {
  busy.value = true;
  error.value = '';
  progress.value = null;
  stop = new AbortController();
  try {
    let items = chosen.value;
    if (hasLink.value) {
      const body = { device_ids: items.map(({ id }) => id), ttl_minutes: lifetime.value, locale: locale.value };
      const { data } = await api.post(`/reports/jobs/${props.jobId}/labels/links`, body);
      items = items.map((item) => ({ ...item, link: data[item.id] }));
    }
    const job = { design: props.design, items: numbered(items, auth.user?.email), content: props.content, copies: copies.value };
    if (target.value === 'brother') {
      const onProgress = (sent, count) => {
        progress.value = { sent, count };
      };
      const result = await printDesign({ ...job, cut: true, onProgress, signal: stop.signal });
      printedMessages(result, t).forEach((message) => $q.notify(message));
    } else {
      await printOnPaper({ ...job, title: t('labels.pageTitle') });
    }
    emit('update:modelValue', false);
  } catch (err) {
    error.value = printerErrorText(err, t) || apiErrorText(err);
  } finally {
    busy.value = false;
    connected.value = isConnected();
    // a change of roll while printing, or the cover left open, shows at once
    readRoll();
  }
}
</script>

<style scoped>
.label-print__items {
  max-height: 40vh;
  overflow: auto;
}
</style>
