<template>
  <AppDialog
    :model-value="modelValue"
    :title="t('labels.choose')"
    data-testid="label-print-dialog"
    data-view-ok
    @update:model-value="(open) => emit('update:modelValue', open)"
  >
    <div class="column q-gutter-sm">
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
  onDisconnect,
  printDesign,
  printOnPaper,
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
});
const emit = defineEmits(['update:modelValue']);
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
  }),
);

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
    connected.value = isConnected();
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
  }
}
</script>

<style scoped>
.label-print__items {
  max-height: 40vh;
  overflow: auto;
}
</style>
