<template>
  <q-page
    class="q-pa-md"
    data-testid="job-displays-page"
  >
    <div class="row items-center q-mb-md">
      <q-btn
        flat
        round
        icon="arrow_back"
        :aria-label="t('display.manage.back')"
        :to="`/jobs/${jobId}`"
      />
      <div class="text-h5 q-ml-sm">
        {{ t('display.manage.title') }}
      </div>
    </div>

    <q-card
      v-if="canEdit"
      flat
      bordered
      class="q-mb-md"
    >
      <q-card-section>
        <div class="text-subtitle1">
          {{ t('display.manage.claimTitle') }}
        </div>
        <div class="text-caption text-grey-6">
          {{ t('display.manage.claimHint') }}
        </div>
      </q-card-section>
      <q-card-section class="row q-col-gutter-sm items-end">
        <div class="col-12 col-sm-3">
          <q-input
            v-model="claim.code"
            dense
            outlined
            maxlength="8"
            :label="t('display.manage.code')"
            data-testid="claim-code"
            @update:model-value="(v) => (claim.code = String(v || '').toUpperCase())"
          />
        </div>
        <div class="col-12 col-sm-4">
          <q-input
            v-model="claim.name"
            dense
            outlined
            :label="t('display.manage.name')"
            data-testid="claim-name"
          />
        </div>
        <div class="col-12 col-sm-3">
          <q-select
            v-model="claim.preset"
            dense
            outlined
            emit-value
            map-options
            :options="presetOptions"
            :label="t('display.manage.preset')"
            data-testid="claim-preset"
          />
        </div>
        <div class="col-12 col-sm-2">
          <q-btn
            color="primary"
            no-caps
            class="full-width"
            :label="t('display.manage.claim')"
            :disable="!claim.code || !claim.name"
            data-testid="claim-submit"
            @click="claimScreen"
          />
        </div>
      </q-card-section>
    </q-card>

    <div
      v-if="canEdit && screens.length"
      class="row items-center q-gutter-sm q-mb-md"
      data-testid="bulk-bar"
    >
      <q-select
        v-model="bulkPreset"
        dense
        outlined
        emit-value
        map-options
        style="min-width: 240px"
        :options="presetOptions"
        :label="t('display.manage.preset')"
        data-testid="bulk-preset"
      />
      <q-btn
        no-caps
        color="primary"
        :disable="!selected.length || !bulkPreset"
        :label="t('display.manage.switchSelected', { count: selected.length })"
        data-testid="bulk-switch"
        @click="switchSelected"
      />
      <q-btn
        no-caps
        outline
        :disable="!selected.length"
        :label="t('display.manage.bannerSelected')"
        data-testid="bulk-banner"
        @click="openBanner(selectedIds())"
      />
      <q-btn
        no-caps
        outline
        :label="t('display.manage.bannerAll')"
        data-testid="bulk-banner-all"
        @click="openBanner(null)"
      />
    </div>

    <div
      v-if="!screens.length"
      class="text-grey-6"
      data-testid="no-screens"
    >
      {{ t('display.manage.empty') }}
    </div>
    <div class="row q-col-gutter-md">
      <div
        v-for="screen in screens"
        :key="screen.id"
        class="col-12 col-sm-6 col-lg-4"
      >
        <q-card
          flat
          bordered
          data-testid="screen-card"
        >
          <q-card-section class="row items-center no-wrap">
            <q-checkbox
              v-if="canEdit"
              v-model="selected"
              :val="screen.id"
              dense
              :aria-label="t('display.manage.select')"
            />
            <div class="col q-ml-xs">
              <div
                class="text-subtitle1 ellipsis"
                data-testid="screen-name"
              >
                {{ screen.name || t('display.manage.unnamed') }}
              </div>
              <div class="text-caption text-grey-6">
                {{ viewportText(screen) }} · {{ lastSeenText(screen) }}
              </div>
            </div>
            <q-chip
              dense
              :color="statusColor(screen.status)"
              text-color="white"
              :label="t(`display.manage.status.${screen.status}`)"
              data-testid="screen-status"
            />
          </q-card-section>
          <q-card-section
            v-if="screen.pairing_code"
            class="q-pt-none text-caption"
          >
            {{ t('display.manage.waitingCode') }}:
            <strong>{{ screen.pairing_code }}</strong>
          </q-card-section>
          <q-card-section
            v-if="canEdit && screen.status !== 'pairing'"
            class="q-pt-none"
          >
            <q-select
              :model-value="screen.active_preset_id"
              dense
              outlined
              emit-value
              map-options
              :options="presetOptions"
              :label="t('display.manage.preset')"
              data-testid="screen-preset"
              @update:model-value="(v) => setPreset(screen, v)"
            />
          </q-card-section>
          <q-card-actions
            v-if="canEdit && screen.status !== 'pairing'"
            align="right"
          >
            <q-btn
              flat
              no-caps
              icon="campaign"
              :label="t('display.manage.banner')"
              data-testid="screen-banner"
              @click="openBanner([screen.id])"
            />
            <q-btn
              flat
              no-caps
              color="negative"
              icon="link_off"
              :label="t('display.manage.remove')"
              data-testid="screen-remove"
              @click="removeScreen(screen)"
            />
          </q-card-actions>
        </q-card>
      </div>
    </div>

    <q-card
      flat
      bordered
      class="q-mt-lg"
    >
      <q-card-section class="row items-center">
        <div class="text-subtitle1">
          {{ t('display.manage.presetsTitle') }}
        </div>
        <q-space />
        <q-btn
          v-if="canEdit"
          flat
          no-caps
          icon="add"
          :label="t('display.manage.newPreset')"
          data-testid="new-preset"
          @click="openPresetDialog"
        />
      </q-card-section>
      <q-list separator>
        <q-item
          v-for="preset in presets"
          :key="preset.id"
        >
          <q-item-section>
            <q-item-label>{{ preset.name }}</q-item-label>
            <q-item-label caption>
              {{ preset.builtin ? t('display.manage.builtin') : t('display.manage.custom') }}
            </q-item-label>
          </q-item-section>
          <q-item-section
            v-if="canEdit && !preset.builtin"
            side
          >
            <q-btn
              flat
              round
              dense
              icon="delete"
              color="negative"
              :aria-label="t('display.manage.deletePreset')"
              @click="deletePreset(preset)"
            />
          </q-item-section>
        </q-item>
      </q-list>
    </q-card>

    <q-dialog v-model="presetDialog.open">
      <q-card style="width: min(560px, 95vw)">
        <q-card-section class="text-h6">
          {{ t('display.manage.newPreset') }}
        </q-card-section>
        <q-card-section class="q-gutter-sm">
          <q-input
            v-model="presetDialog.name"
            dense
            outlined
            :label="t('display.manage.presetName')"
            data-testid="preset-name"
          />
          <div
            v-for="kind in widgetKinds"
            :key="kind"
            class="row items-center no-wrap"
          >
            <q-checkbox
              v-model="presetDialog.picked"
              :val="kind"
              :label="t(`display.widgets.${kind}`)"
              class="col"
            />
          </div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            no-caps
            :label="t('common.cancel')"
          />
          <q-btn
            color="primary"
            no-caps
            :disable="!presetDialog.name || !presetDialog.picked.length"
            :label="t('common.save')"
            data-testid="preset-save"
            @click="savePreset"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="bannerDialog.open">
      <q-card style="width: min(480px, 95vw)">
        <q-card-section class="text-h6">
          {{ t('display.manage.bannerTitle') }}
        </q-card-section>
        <q-card-section class="q-gutter-sm">
          <q-input
            v-model="bannerDialog.text"
            dense
            outlined
            :label="t('display.manage.bannerText')"
            data-testid="banner-text"
          />
          <q-select
            v-model="bannerDialog.tone"
            dense
            outlined
            emit-value
            map-options
            :options="toneOptions"
            :label="t('display.manage.tone')"
          />
          <q-input
            v-model.number="bannerDialog.seconds"
            dense
            outlined
            type="number"
            min="1"
            :label="t('display.manage.seconds')"
            :hint="t('display.manage.secondsHint')"
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            no-caps
            :label="t('common.cancel')"
          />
          <q-btn
            color="primary"
            no-caps
            :disable="!bannerDialog.text"
            :label="t('display.manage.sendBanner')"
            data-testid="banner-send"
            @click="sendBanner"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </q-page>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useRoute } from 'vue-router';
import { api } from '@/boot/api';
import { useAuthStore } from '@/stores/auth';
import { useJobSocket } from '@/composables/useJobSocket';

// The operator's view of one job's display screens (issue #199). Screens are paired and claimed
// here; live status and changes arrive on the job room, so a second operator sees them immediately.
const { t } = useI18n();
const $q = useQuasar();
const route = useRoute();
const auth = useAuthStore();
const jobId = computed(() => route.params.jobId);
const canEdit = computed(() => ['admin', 'manager'].includes(auth.user?.role));

const screens = ref([]);
const presets = ref([]);
const selected = ref([]);
const bulkPreset = ref('stage_tech');
const claim = reactive({ code: String(route.query.code || '').toUpperCase(), name: '', preset: 'stage_tech' });
const presetDialog = reactive({ open: false, name: '', picked: ['mic_board'] });
const bannerDialog = reactive({ open: false, targets: null, text: '', tone: 'info', seconds: null });

const widgetKinds = [
  'mic_board',
  'ontime_clock',
  'ontime_rundown',
  'custom_fields',
  'shure_health',
  'mixer_status',
  'freeshow_context',
  'link_health',
  'line_check',
];
const toneOptions = [
  { label: t('display.manage.tones.info'), value: 'info' },
  { label: t('display.manage.tones.warn'), value: 'warn' },
  { label: t('display.manage.tones.alert'), value: 'alert' },
];
const presetOptions = computed(() =>
  presets.value.map((p) => ({ label: p.name, value: p.id })),
);

function selectedIds() {
  return [...selected.value];
}

function statusColor(status) {
  return { online: 'positive', offline: 'grey-7', pairing: 'warning' }[status] || 'grey-7';
}

function viewportText(screen) {
  const { width, height } = screen.viewport || {};
  return width && height ? `${width}×${height}` : t('display.manage.noViewport');
}

function lastSeenText(screen) {
  if (!screen.last_seen_at) return t('display.manage.neverSeen');
  return new Date(screen.last_seen_at).toLocaleTimeString();
}

async function load() {
  const [screenRes, presetRes] = await Promise.all([
    api.get('/display/screens', { params: { job_id: jobId.value } }),
    api.get('/display/presets', { params: { job_id: jobId.value } }),
  ]);
  screens.value = screenRes.data;
  presets.value = presetRes.data;
}

function upsertScreen(screen) {
  const index = screens.value.findIndex((s) => s.id === screen.id);
  if (index === -1) screens.value = [...screens.value, screen];
  else screens.value = screens.value.map((s) => (s.id === screen.id ? screen : s));
}

const { connect } = useJobSocket(jobId.value, (message) => {
  if (message.type === 'display.upsert') upsertScreen(message.payload);
  if (message.type === 'display.removed') {
    screens.value = screens.value.filter((s) => s.id !== message.payload.id);
    selected.value = selected.value.filter((id) => id !== message.payload.id);
  }
});

function fail(error) {
  $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('display.manage.failed') });
}

async function claimScreen() {
  try {
    const { data } = await api.post('/display/claim', {
      pairing_code: claim.code,
      job_id: jobId.value,
      name: claim.name,
      preset_id: claim.preset,
    });
    upsertScreen(data);
    claim.code = '';
    claim.name = '';
    $q.notify({ type: 'positive', message: t('display.manage.claimed') });
  } catch (error) {
    fail(error);
  }
}

async function setPreset(screen, presetId) {
  try {
    const { data } = await api.patch(`/display/screens/${screen.id}`, { preset_id: presetId }, { params: { job_id: jobId.value } });
    upsertScreen(data);
  } catch (error) {
    fail(error);
  }
}

async function switchSelected() {
  try {
    await api.post('/display/screens/preset', {
      job_id: jobId.value,
      screen_ids: selectedIds(),
      preset_id: bulkPreset.value,
    });
    $q.notify({ type: 'positive', message: t('display.manage.switched') });
  } catch (error) {
    fail(error);
  }
}

function openBanner(targets) {
  bannerDialog.targets = targets;
  bannerDialog.text = '';
  bannerDialog.tone = 'info';
  bannerDialog.seconds = null;
  bannerDialog.open = true;
}

async function sendBanner() {
  try {
    const body = {
      job_id: jobId.value,
      text: bannerDialog.text,
      tone: bannerDialog.tone,
      seconds: bannerDialog.seconds || null,
      screen_ids: bannerDialog.targets,
    };
    await api.post('/display/screens/banner', body);
    bannerDialog.open = false;
    $q.notify({ type: 'positive', message: t('display.manage.bannerSent') });
  } catch (error) {
    fail(error);
  }
}

function removeScreen(screen) {
  $q.dialog({
    title: t('display.manage.removeTitle'),
    message: t('display.manage.removeMessage', { name: screen.name }),
    cancel: true,
  }).onOk(async () => {
    try {
      await api.delete(`/display/screens/${screen.id}`, { params: { job_id: jobId.value } });
      screens.value = screens.value.filter((s) => s.id !== screen.id);
    } catch (error) {
      fail(error);
    }
  });
}

function openPresetDialog() {
  presetDialog.name = '';
  presetDialog.picked = ['mic_board'];
  presetDialog.open = true;
}

async function savePreset() {
  try {
    await api.post('/display/presets', {
      job_id: jobId.value,
      name: presetDialog.name,
      grid: { widgets: presetDialog.picked.map((type) => ({ type, span: 2 })) },
    });
    presetDialog.open = false;
    presets.value = (await api.get('/display/presets', { params: { job_id: jobId.value } })).data;
  } catch (error) {
    fail(error);
  }
}

async function deletePreset(preset) {
  try {
    await api.delete(`/display/presets/${preset.id}`, { params: { job_id: jobId.value } });
    presets.value = presets.value.filter((p) => p.id !== preset.id);
  } catch (error) {
    fail(error);
  }
}

onMounted(() => {
  load();
  connect();
});
</script>
