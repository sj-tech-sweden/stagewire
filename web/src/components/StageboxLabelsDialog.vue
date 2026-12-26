<template>
  <AppDialog
    :model-value="modelValue"
    :title="t('labels.title')"
    data-testid="labels-dialog"
    data-view-ok
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <div class="column q-gutter-sm">
      <div class="text-caption text-grey-6">
        {{ t('labels.hint') }}
      </div>

      <!-- Print to: a Brother QL straight over USB, or the PDF on any printer (the same
             two ways as stockwire-rental, @sj-tech-sweden/label-printing). -->
      <div class="text-body2">
        {{ t('labels.printTo') }}
      </div>
      <q-btn-toggle
        v-model="target"
        spread
        unelevated
        no-caps
        toggle-color="primary"
        :options="targetOptions"
        :disable="busy"
        data-testid="labels-target"
      />
      <div
        v-if="target === 'brother'"
        class="row items-center q-gutter-sm"
        data-testid="labels-printer"
      >
        <div
          v-if="connected"
          class="text-positive text-caption"
        >
          <q-icon name="check_circle" /> {{ t('labels.printerConnected') }}
        </div>
        <template v-else>
          <div class="text-warning text-caption">
            <q-icon name="warning" /> {{ t('labels.noPrinter') }}
          </div>
          <q-btn
            dense
            flat
            no-caps
            color="primary"
            :label="t('labels.connectPrinter')"
            :loading="connecting"
            data-testid="labels-connect"
            @click="connectPrinter"
          />
        </template>
      </div>

      <div class="row items-center q-gutter-sm">
        <span class="text-body2">{{ t('labels.roll') }}</span>
        <q-btn-toggle
          v-model="options.roll_mm"
          dense
          no-caps
          toggle-color="primary"
          :options="[
            { label: '62 mm', value: 62 },
            { label: '29 mm', value: 29 },
          ]"
          data-testid="labels-roll"
        />
      </div>
      <q-toggle
        v-model="options.box_label"
        :label="t('labels.boxLabel')"
        data-testid="labels-box"
      />
      <div
        v-if="options.box_label"
        class="row q-col-gutter-sm items-center q-pl-lg"
      >
        <q-toggle
          v-model="options.qr"
          class="col-12 col-sm-5"
          :label="t('labels.qr')"
          data-testid="labels-qr"
        />
        <q-select
          v-if="options.qr"
          v-model="options.ttl_minutes"
          class="col-12 col-sm-7"
          dense
          outlined
          emit-value
          map-options
          :options="lifetimeOptions"
          :label="t('labels.lifetime')"
          data-testid="labels-lifetime"
        />
      </div>
      <q-toggle
        v-model="options.strips"
        :label="t('labels.strips')"
        data-testid="labels-strips"
      />
      <NumberField
        v-if="options.strips"
        v-model="options.pitch_mm"
        live
        nullable
        class="q-pl-lg"
        :min="8"
        :max="60"
        suffix="mm"
        :label="t('labels.pitch')"
        :hint="t('labels.pitchHint')"
        data-testid="labels-pitch"
      />
      <q-toggle
        v-model="options.cables"
        :label="t('labels.cables')"
        data-testid="labels-cables"
      />

      <div class="text-subtitle2 q-mt-md">
        {{ t('labels.boxes') }}
      </div>
      <q-spinner
        v-if="loading"
        color="primary"
      />
      <EcEmptyState
        v-else-if="!boxes.length"
        dense
        :text="t('labels.noBoxes')"
      />
      <q-list
        v-else
        dense
        bordered
        separator
        class="labels-boxes rounded-borders"
      >
        <q-item
          v-for="box in boxes"
          :key="box.id"
          v-ripple
          tag="label"
          data-testid="labels-box-row"
        >
          <q-item-section side>
            <q-checkbox
              :aria-label="box.name"
              :model-value="picked.has(box.id)"
              data-testid="labels-box-pick"
              @update:model-value="picked = togglePick(picked, box.id)"
            />
          </q-item-section>
          <q-item-section>
            <q-item-label>{{ box.name }}</q-item-label>
            <q-item-label caption>
              {{ t('labels.used', { used: box.used, sockets: box.sockets }) }}
            </q-item-label>
          </q-item-section>
        </q-item>
      </q-list>

      <div
        v-if="error"
        class="text-negative text-body2"
        data-testid="labels-error"
      >
        {{ error }}
      </div>
    </div>
    <template #actions>
      <q-btn
        v-close-popup
        flat
        no-caps
        :label="t('app.actions.cancel')"
      />
      <q-btn
        flat
        no-caps
        icon="download"
        :label="t('labels.download')"
        :loading="busy === 'download'"
        :disable="!ready || !!busy"
        data-testid="labels-download"
        @click="make('download')"
      />
      <q-btn
        unelevated
        color="primary"
        no-caps
        icon="print"
        :label="t('labels.print', { count: picked.size }, picked.size)"
        :loading="busy === 'print'"
        :disable="!ready || !!busy || (target === 'brother' && !connected)"
        data-testid="labels-print"
        @click="make('print')"
      />
    </template>
  </AppDialog>
</template>

<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { togglePick } from '@/utils/bulkRows';
import { LINK_LIFETIMES, defaultPicks, sortBoxes } from '@/utils/labels';
import { useAuthStore } from '@/stores/auth';
// The labels arrive as 300 dpi bitmaps from the server (api labels.rasterize), so a direct print and
// the PDF are the same labels.
import {
  connect,
  isConnected,
  isSupported,
  onDisconnect,
  printImages,
  readStatus,
} from '@sj-tech-sweden/label-printing';
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue';
import AppDialog from '@/components/AppDialog.vue';
import NumberField from '@/components/NumberField.vue';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  jobId: { type: String, required: true },
});
const emit = defineEmits(['update:modelValue']);
const { t, locale } = useI18n();
const $q = useQuasar();

const boxes = ref([]);
const picked = ref(new Set());
const loading = ref(false);
const busy = ref(''); // '' | 'download' | 'print'
// Where Print sends the labels. WebUSB (Chrome / Edge) can print straight to a Brother QL; the
// system printer gets the PDF, opened in a new tab to print from the browser's viewer.
const usb = isSupported();
const target = ref(usb ? 'brother' : 'system');
const connected = ref(false); // a ref: the printer lives on a plain module object
const connecting = ref(false);
// an unplugged printer shows as such, so Connect is offered again
onBeforeUnmount(
  onDisconnect(() => {
    connected.value = false;
  }),
);
const targetOptions = computed(() => [
  { label: t('labels.printerBrother'), value: 'brother', disable: !usb },
  { label: t('labels.printerSystem'), value: 'system' },
]);
const error = ref('');
// Remembered across opens on this device: a crew prints on the same roll every time.
const OPTIONS_KEY = 'sw_label_options';
const defaults = { roll_mm: 62, pitch_mm: 20, box_label: true, qr: true, strips: true, cables: false, ttl_minutes: null };
const options = reactive({ ...defaults });

const auth = useAuthStore();
// A never-expiring link is for editors only, as in the Share dialog (the API refuses it too).
const lifetimeOptions = computed(() =>
  LINK_LIFETIMES.filter((value) => value !== 0 || auth.canEdit).map((value) => ({
    value,
    label:
      value === null
        ? t('labels.lifetimeDefault')
        : value === 0
          ? t('labels.lifetimeNever')
          : t('labels.lifetimeDays', { count: value / 1440 }, value / 1440),
  })),
);

watch(
  () => props.modelValue,
  async (open) => {
    if (!open) return;
    error.value = '';
    connected.value = isConnected();
    try {
      Object.assign(options, defaults, JSON.parse(localStorage.getItem(OPTIONS_KEY) || '{}'));
      if (options.ttl_minutes === 0 && !auth.canEdit) options.ttl_minutes = null;
    } catch {
      Object.assign(options, defaults);
    }
    loading.value = true;
    try {
      const { data } = await api.get(`/reports/jobs/${props.jobId}/labels`);
      boxes.value = sortBoxes(data);
      picked.value = defaultPicks(data);
    } catch (err) {
      error.value = apiErrorText(err);
    } finally {
      loading.value = false;
    }
  },
);

const pitchOk = computed(() => Number(options.pitch_mm) >= 8 && Number(options.pitch_mm) <= 60);
const ready = computed(
  () =>
    picked.value.size > 0 &&
    (options.box_label || options.strips || options.cables) &&
    (!options.strips || pitchOk.value),
);

// After connecting, the roll the printer reports picks the roll here (a mismatch would print
// a 62 mm layout on 29 mm tape).
// A die-cut roll is refused: these labels are as long as their content, so they need continuous
// tape (the printer would reject the job anyway).
async function syncRoll() {
  const loaded = (await readStatus())?.media;
  if (!loaded) return;
  if (!loaded.continuous) throw new Error(t('labels.needsContinuous'));
  if (loaded.widthMm === 62 || loaded.widthMm === 29) options.roll_mm = loaded.widthMm;
}

// What went wrong with the printer, in the user's language. '' for any other error.
const PRINTER_ERRORS = {
  'not-connected': 'labels.noPrinter',
  'unsupported-printer': 'labels.unsupportedPrinter',
  'wrong-media': 'labels.needsContinuous',
};
const printerErrorText = (err) => (PRINTER_ERRORS[err?.code] ? t(PRINTER_ERRORS[err.code], err.details || {}) : '');

async function connectPrinter() {
  connecting.value = true;
  try {
    await connect();
    connected.value = isConnected();
    await syncRoll().catch((err) => {
      error.value = err.message;
    });
  } catch (err) {
    connected.value = false;
    // closing the browser's list without a choice is not an error
    if (err?.name !== 'NotFoundError') {
      $q.notify({ type: 'warning', message: printerErrorText(err) || t('labels.connectFailed') });
    }
  } finally {
    connecting.value = false;
  }
}

// The system printer: the PDF in a new tab, printed from the browser's viewer (its page size is
// the label, so the driver prints one label per page). The tab is opened at the click, before the
// request, or the browser would block it as a popup; without one the PDF is downloaded.
function showOrDownload(blob, filename, tab) {
  const url = URL.createObjectURL(blob);
  if (tab) tab.location.href = url;
  else {
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.click();
  }
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

async function make(action) {
  busy.value = action;
  error.value = '';
  const tab = action === 'print' && target.value === 'system' ? window.open('', '_blank') : null;
  try {
    const direct = action === 'print' && target.value === 'brother';
    if (direct) await syncRoll();
    // a spacing left invalid while strips are off is not sent (or kept): it only shapes strips
    const chosen = { ...options, pitch_mm: pitchOk.value ? Number(options.pitch_mm) : defaults.pitch_mm };
    localStorage.setItem(OPTIONS_KEY, JSON.stringify(chosen));
    const ids = boxes.value.map((b) => b.id).filter((id) => picked.value.has(id));
    const body = { ...chosen, device_ids: ids, locale: locale.value };
    const url = `/reports/jobs/${props.jobId}/labels/pdf`;
    if (direct) {
      const { data } = await api.post(url, { ...body, format: 'png' });
      const images = data.labels.map((label) => `data:image/png;base64,${label.png}`);
      const { count, errors } = await printImages(images, { widthMm: data.roll_mm });
      $q.notify({ type: 'positive', message: t('labels.printed', { count }, count) });
      // such as an open cover or an empty roll: the labels were sent, but may not come out
      if (errors.length) {
        const reported = errors.map((item) => item.message).join(', ');
        $q.notify({ type: 'warning', timeout: 8000, message: t('labels.printerReports', { errors: reported }) });
      }
    } else {
      const { data, headers } = await api.post(url, body, { responseType: 'blob' });
      const filename = headers['content-disposition']?.match(/filename="([^"]+)"/)?.[1] || 'labels.pdf';
      showOrDownload(data, filename, tab);
      $q.notify({ type: 'positive', message: t('labels.done') });
    }
    emit('update:modelValue', false);
  } catch (err) {
    // a blob request's JSON error body arrives as a blob too
    const body = err?.response?.data;
    if (body instanceof Blob) {
      try {
        err.response.data = JSON.parse(await body.text());
      } catch {
        // not JSON: the error's own message below
      }
    }
    error.value = printerErrorText(err) || apiErrorText(err);
    tab?.close();
  } finally {
    busy.value = '';
    connected.value = isConnected();
  }
}
</script>

<style scoped>
.labels-boxes {
  max-height: 36vh;
  overflow: auto;
}
</style>
