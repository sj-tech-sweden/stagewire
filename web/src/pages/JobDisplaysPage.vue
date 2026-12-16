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

    <q-banner
      dense
      rounded
      class="bg-grey-9 q-mb-md"
      data-testid="add-display-hint"
    >
      {{ t('display.manage.addHint') }}
      <strong class="q-ml-xs">{{ displayAddress }}</strong>
      <template #action>
        <q-btn
          flat
          dense
          no-caps
          icon="content_copy"
          :label="t('display.manage.copyAddress')"
          data-testid="copy-display-address"
          @click="copyAddress"
        />
      </template>
    </q-banner>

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
            <!-- Full width inside the card, so it stacks under the preset on a phone too. -->
            <q-select
              :model-value="screen.locale || 'auto'"
              dense
              outlined
              emit-value
              map-options
              class="q-mt-sm"
              :options="languageOptions"
              :label="t('display.manage.language')"
              data-testid="screen-language"
              @update:model-value="(v) => setLanguage(screen, v)"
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
          @click="openEditor(null)"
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
            v-if="canEdit"
            side
          >
            <div class="row no-wrap q-gutter-xs">
              <q-btn
                flat
                no-caps
                dense
                icon="edit"
                :label="preset.builtin ? t('display.manage.copyEdit') : t('display.manage.edit')"
                data-testid="preset-edit"
                @click="openEditor(preset)"
              />
              <q-btn
                v-if="!preset.builtin"
                flat
                round
                dense
                icon="delete"
                color="negative"
                :aria-label="t('display.manage.deletePreset')"
                data-testid="preset-delete"
                @click="deletePreset(preset)"
              />
            </div>
          </q-item-section>
        </q-item>
      </q-list>
    </q-card>

    <CustomViewEditor
      v-model="editor.open"
      :job-id="jobId"
      :view="editor.view"
      :widget-types="widgetKinds"
      @saved="onViewSaved"
    />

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
import CustomViewEditor from '@/components/display/CustomViewEditor.vue';

// The operator's view of one job's display screens (issue #199). Screens are paired and claimed
// here; live status and changes arrive on the job room, so a second operator sees them immediately.
const { t } = useI18n();
const $q = useQuasar();
const route = useRoute();
const auth = useAuthStore();
const jobId = computed(() => route.params.jobId);
const canEdit = computed(() => auth.canEdit);

const screens = ref([]);
const presets = ref([]);
const selected = ref([]);
const bulkPreset = ref('stage_tech');
const claim = reactive({ code: String(route.query.code || '').toUpperCase(), name: '', preset: 'stage_tech' });
const editor = reactive({ open: false, view: null });
const bannerDialog = reactive({ open: false, targets: null, text: '', tone: 'info', seconds: null });

// The address a screen's browser opens to get a pairing code (see DisplayPage).
const displayAddress = `${window.location.origin}/display`;

async function copyAddress() {
  try {
    await navigator.clipboard.writeText(displayAddress);
  } catch {
    const area = document.createElement('textarea');
    area.value = displayAddress;
    document.body.appendChild(area);
    area.select();
    document.execCommand('copy');
    area.remove();
  }
  $q.notify({ type: 'positive', message: t('display.pair.copied') });
}

const widgetKinds = [
  'mic_board',
  'clock',
  'ontime_clock',
  'ontime_rundown',
  'custom_fields',
  'mic_plan',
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

// The screen has no login, so its language is set here and the server pushes it to the screen in
// the next display.config; the PATCH response (and the job-room display.upsert) update this list.
const languageOptions = computed(() =>
  ['auto', 'en', 'sv'].map((value) => ({ label: t(`display.manage.languages.${value}`), value })),
);

async function setLanguage(screen, locale) {
  try {
    const { data } = await api.patch(`/display/screens/${screen.id}`, { locale }, { params: { job_id: jobId.value } });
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

function openEditor(preset) {
  // A built-in view is fixed in code, so editing it means copying it into a custom view first.
  if (!preset) editor.view = null;
  else if (preset.builtin) editor.view = { id: null, name: `${preset.name} (copy)`, grid: preset.grid };
  else editor.view = { id: preset.id, name: preset.name, grid: preset.grid };
  editor.open = true;
}

async function onViewSaved() {
  await load();
}

// Asks first, like removing a screen, a list or a venue: a custom view is someone's layout work,
// and the screens showing it switch to the default view at once.
function deletePreset(preset) {
  const inUse = screens.value.filter((s) => s.active_preset_id === preset.id).length;
  $q.dialog({
    title: t('display.manage.deletePreset'),
    message: inUse
      ? t('display.manage.deletePresetInUse', { name: preset.name, count: inUse }, inUse)
      : t('display.manage.deletePresetMessage', { name: preset.name }),
    cancel: true,
    ok: { label: t('common.delete'), color: 'negative', flat: true, 'data-testid': 'preset-delete-confirm' },
  }).onOk(async () => {
    try {
      await api.delete(`/display/presets/${preset.id}`, { params: { job_id: jobId.value } });
      presets.value = presets.value.filter((p) => p.id !== preset.id);
    } catch (error) {
      fail(error);
    }
  });
}

onMounted(() => {
  load();
  connect();
});
</script>
