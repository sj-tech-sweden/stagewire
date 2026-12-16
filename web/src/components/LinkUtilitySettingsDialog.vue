<template>
  <q-dialog
    :model-value="modelValue"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <q-card style="min-width: 360px; max-width: 95vw; max-height: 90vh">
      <q-card-section class="text-h6">
        {{ t('syncUtilities.settings') }} · {{ utility?.name }}
      </q-card-section>
      <q-card-section
        class="scroll"
        style="max-height: calc(90vh - 130px)"
      >
        <div class="text-caption text-grey-7 q-mb-sm">
          {{ t('syncUtilities.settingsHint') }}
        </div>

        <!-- One collapsible section per plugin category. Each holds BOTH its enable toggles
             and its settings fields, so Audio / Video / Lighting / General are the single
             organising idea instead of a flat checkbox row plus a separate tab strip.
             Ontime is general (it feeds every domain), Shure sits under Audio and
             ATEM / HyperDeck / FreeShow sit under Video. -->
        <div data-testid="sync-settings-domains">
          <div
            v-for="section in sections"
            :key="section.key"
            class="q-mb-sm"
            :data-testid="`sync-settings-section-${section.key}`"
          >
            <div class="row items-center q-gutter-sm">
              <q-btn
                flat
                dense
                round
                size="sm"
                :icon="expanded[section.key] ? 'expand_less' : 'expand_more'"
                :aria-label="section.label"
                :data-testid="`sync-settings-section-${section.key}-toggle`"
                @click="expanded[section.key] = !expanded[section.key]"
              />
              <div class="text-subtitle2">
                {{ section.label }}
              </div>
              <q-space />
              <q-chip
                v-if="!expanded[section.key]"
                dense
                outline
                class="text-grey-7"
              >
                {{ t('syncUtilities.enabledCount', { n: enabledIn(section) }) }}
              </q-chip>
            </div>

            <div
              v-if="expanded[section.key]"
              class="q-pl-md q-mt-sm"
            >
              <div
                class="row wrap q-gutter-md q-mb-sm"
                :data-testid="`sync-settings-domains-${section.key}`"
              >
                <q-toggle
                  v-for="domain in section.domains"
                  :key="domain.value"
                  :model-value="isDomainOn(domain.value)"
                  :label="domain.label"
                  :disable="domain.disable"
                  :data-testid="`sync-settings-domain-${domain.value}`"
                  @update:model-value="(v) => setDomain(domain.value, v)"
                />
              </div>

              <!-- Audio: Mixing Station credentials / sync flags, plus Shure wireless. -->
              <template v-if="section.key === 'audio'">
                <q-input
                  v-model="settingsForm.ms_base_url"
                  outlined
                  dense
                  :label="t('syncUtilities.msUrl')"
                  data-testid="sync-settings-ms-url"
                  class="q-mb-sm"
                />
                <q-input
                  v-model="settingsForm.ms_api_user"
                  outlined
                  dense
                  :label="t('syncUtilities.apiUser')"
                  data-testid="sync-settings-api-user"
                  class="q-mb-sm"
                />
                <q-input
                  v-model="settingsForm.ms_api_password"
                  outlined
                  dense
                  type="password"
                  :label="t('syncUtilities.apiPassword')"
                  :hint="utilityHasPassword(utility) ? t('syncUtilities.passwordKeep') : ''"
                  data-testid="sync-settings-api-password"
                  class="q-mb-sm"
                />
                <q-toggle
                  v-model="settingsForm.sync_sends"
                  :label="t('syncUtilities.syncSends')"
                  data-testid="sync-settings-sends"
                />
                <q-toggle
                  v-model="settingsForm.sync_48v"
                  :label="t('syncUtilities.sync48v')"
                  data-testid="sync-settings-48v"
                />
                <q-toggle
                  v-model="settingsForm.sync_dca"
                  :label="t('syncUtilities.syncDca')"
                  data-testid="sync-settings-dca"
                />
                <q-toggle
                  v-model="settingsForm.sync_patch"
                  :label="t('syncUtilities.syncPatch')"
                  data-testid="sync-settings-patch"
                />
                <q-toggle
                  v-model="settingsForm.sync_stereo"
                  :disable="consoleCannotLink"
                  :label="t('syncUtilities.syncStereo')"
                  data-testid="sync-settings-stereo"
                />
                <!-- A GLD is ganged on the desk and Mixing Station has no switch for it, so Link
                     cannot link or unlink pairs there: say so instead of a toggle that does nothing. -->
                <div
                  v-if="consoleCannotLink"
                  class="text-caption text-grey-6 q-mb-xs"
                  data-testid="sync-settings-stereo-unsupported"
                >
                  {{ t('syncUtilities.syncStereoUnsupported') }}
                </div>
                <q-toggle
                  v-model="settingsForm.sync_stereo_copy"
                  :disable="!settingsForm.sync_stereo || consoleCannotLink"
                  :label="t('syncUtilities.syncStereoCopy')"
                  data-testid="sync-settings-stereo-copy"
                />
                <q-toggle
                  v-model="settingsForm.sync_buses"
                  :label="t('syncUtilities.syncBuses')"
                  data-testid="sync-settings-buses"
                />
                <q-input
                  v-model="settingsForm.routing_prefix"
                  outlined
                  dense
                  :label="t('syncUtilities.routingPrefix')"
                  data-testid="sync-settings-routing-prefix"
                  class="q-mb-sm"
                />
                <q-input
                  v-model.number="settingsForm.routing_local_offset"
                  outlined
                  dense
                  type="number"
                  :label="t('syncUtilities.routingOffset')"
                  class="q-mb-sm"
                />
                <q-separator class="q-mt-md q-mb-md" />
                <div class="text-subtitle2 q-mb-xs">
                  {{ t('shure.title') }}
                </div>
                <!-- Phase 3: LAN discovery of Shure receivers, run by this Link utility. -->
                <ShureDiscoveryPanel
                  :utility-id="utility?.id || ''"
                  :job-id="jobId"
                  :list-id="listId"
                  :receivers="shureReceivers"
                  @added="loadShureReceivers"
                />
              </template>

              <!-- Video: linked device, ATEM / HyperDeck API and discovery. -->
              <template v-else-if="section.key === 'video'">
                <div class="text-subtitle2 q-mb-xs">
                  {{ t('syncUtilities.setupDeviceTitle') }}
                </div>
                <div class="text-caption text-grey-7 q-mb-sm">
                  {{ t('syncUtilities.setupDeviceHint') }}
                </div>
                <q-select
                  v-model="settingsVideoDeviceId"
                  :options="videoDeviceOptions"
                  emit-value
                  map-options
                  outlined
                  dense
                  clearable
                  :label="t('syncUtilities.linkedDevice')"
                  data-testid="sync-settings-video-device"
                  @update:model-value="onVideoDeviceChange"
                />
                <q-input
                  v-model="settingsAtemHost"
                  outlined
                  dense
                  :label="t('video.atemHost')"
                  data-testid="sync-settings-atem-host"
                  class="q-mb-sm"
                />
                <q-input
                  v-model="settingsAtemModel"
                  outlined
                  dense
                  :label="t('video.atemModel')"
                  data-testid="sync-settings-atem-model"
                />
                <div class="row items-center q-gutter-sm q-mt-sm">
                  <q-btn
                    flat
                    no-caps
                    icon="search"
                    :label="t('video.setupDiscover')"
                    :loading="settingsDiscovering"
                    data-testid="sync-settings-discover"
                    @click="runVideoDiscovery"
                  />
                </div>
                <q-list
                  v-if="settingsDiscoveryResults.length"
                  separator
                  class="q-mt-sm"
                >
                  <q-item
                    v-for="device in settingsDiscoveryResults"
                    :key="device.identifier"
                    clickable
                    :data-testid="`sync-settings-discovery-${device.identifier}`"
                    @click="chooseDiscovery(device)"
                  >
                    <q-item-section>
                      <q-item-label>{{ device.payload?.hostname || device.identifier }}</q-item-label>
                      <q-item-label caption>
                        {{ device.payload?.model || device.payload?.ip || device.identifier }}
                      </q-item-label>
                    </q-item-section>
                  </q-item>
                </q-list>
                <q-separator class="q-mt-md q-mb-md" />
                <div class="text-subtitle2 q-mb-xs">
                  {{ t('syncUtilities.videoApiTitle') }}
                </div>
                <q-input
                  v-model="settingsForm.video_base_url"
                  outlined
                  dense
                  :label="t('syncUtilities.videoBaseUrl')"
                  data-testid="sync-settings-video-url"
                  class="q-mb-sm"
                />
                <q-input
                  v-model="settingsForm.video_token"
                  outlined
                  dense
                  type="password"
                  :label="t('syncUtilities.videoToken')"
                  :hint="utilityHasVideoToken(utility) ? t('syncUtilities.videoTokenKeep') : ''"
                  data-testid="sync-settings-video-token"
                />
                <div class="text-caption text-grey-7 q-mt-sm">
                  {{ t('syncUtilities.videoSettingsHint') }}
                  <br>
                  {{ t('syncUtilities.hyperdeckToolsHint') }}
                  <a
                    href="https://github.com/sj-tech-sweden/hyperdeck-tools"
                    target="_blank"
                    rel="noopener noreferrer"
                    data-testid="hyperdeck-tools-link"
                  >github.com/sj-tech-sweden/hyperdeck-tools</a>
                </div>
              </template>

              <!-- Lighting is a reserved placeholder until its plugin exists. -->
              <template v-else-if="section.key === 'lighting'">
                <div class="text-caption text-grey-7">
                  {{ t('syncUtilities.lightingSoon') }}
                </div>
              </template>

              <!-- General: Ontime has no auth, so the connection is just its URL. -->
              <template v-else-if="section.key === 'general'">
                <q-input
                  v-model="settingsForm.ontime_base_url"
                  outlined
                  dense
                  :label="t('syncUtilities.ontimeBaseUrl')"
                  data-testid="sync-settings-ontime-url"
                  class="q-mb-sm"
                />
                <div class="text-caption text-grey-7">
                  {{ t('syncUtilities.ontimeHint') }}
                </div>
              </template>
            </div>
          </div>
        </div>

        <q-select
          v-model="settingsForm.log_level"
          :options="logLevelOptions"
          emit-value
          map-options
          clearable
          :disable="logLevelLocked"
          outlined
          dense
          :label="t('syncUtilities.logLevel')"
          :hint="logLevelLocked ? t('syncUtilities.logLevelLocked') : t('syncUtilities.logLevelHint')"
          data-testid="sync-settings-log-level"
          class="q-mt-sm"
        />
        <q-input
          v-model="settingsForm.extra"
          outlined
          dense
          type="textarea"
          rows="2"
          :label="t('syncUtilities.extraSettings')"
          data-testid="sync-settings-extra"
          hint="JSON object"
          class="q-mt-sm"
        />
      </q-card-section>
      <q-card-actions align="right">
        <q-btn
          v-close-popup
          flat
          :label="t('syncUtilities.cancel')"
        />
        <q-btn
          color="primary"
          :label="t('syncUtilities.save')"
          :disable="settingsSaving"
          :loading="settingsSaving"
          data-testid="sync-settings-save"
          @click="saveSettings"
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
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';
import { useSyncUtilitiesSocket } from '@/composables/useSyncUtilitiesSocket';
import ShureDiscoveryPanel from '@/components/ShureDiscoveryPanel.vue';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  utility: { type: Object, default: null },
  defaultTab: { type: String, default: 'audio' },
  // Optional job scope, forwarded by LinkPanel when the dialog opens from a job workspace.
  // Shure receiver discovery can then create a receiver straight from a discovered unit.
  jobId: { type: String, default: '' },
  listId: { type: String, default: '' },
});
const emit = defineEmits(['update:modelValue', 'saved']);
const { t } = useI18n();
const $q = useQuasar();

// True when the connected Link probed its console and found no stereo-link switch (an Allen &
// Heath GLD, which only gangs on the desk). A Link older than protocol 8 reports no console info
// and a console that was never probed is not judged, so both stay editable.
const consoleCannotLink = computed(() => {
  const info = props.utility?.capabilities?.console;
  return !!info?.probed && info.stereo === false;
});
const store = useSyncUtilitiesStore();

const settingsForm = ref({
  ms_base_url: '',
  ms_api_user: '',
  ms_api_password: '',
  sync_48v: false,
  sync_dca: false,
  sync_patch: false,
  sync_buses: true,
  sync_sends: false,
  sync_stereo: false,
  sync_stereo_copy: false,
  routing_prefix: 'dSnake',
  routing_local_offset: 40,
  domains: ['audio'],
  video_base_url: '',
  video_token: '',
  ontime_base_url: '',
  log_level: null,
  extra: '',
});

// The Link reports when STAGEWIRE_LOG_LEVEL fixes its level; the dropdown then shows that and is locked.
const logLevelLocked = computed(() => !!props.utility?.capabilities?.log_level_locked);

// Link's log levels (config.LOG_LEVELS). DEBUG is for diagnosing a Link on a console, not day-to-day.
const logLevelOptions = ['DEBUG', 'INFO', 'WARNING', 'ERROR'].map((level) => ({ label: level, value: level }));

// The old deep-link tab names still select which category opens by default. Ontime is the
// General section now, so `?tab=ontime` must keep working.
const SECTION_FOR_TAB = {
  audio: 'audio',
  video: 'video',
  lighting: 'lighting',
  ontime: 'general',
};
const expanded = reactive({ audio: true, video: false, lighting: false, general: false });
function applyDefaultTab(tab) {
  const key = SECTION_FOR_TAB[tab] || 'audio';
  Object.keys(expanded).forEach((section) => { expanded[section] = false; });
  expanded[key] = true;
}
applyDefaultTab(props.defaultTab);

// Each category owns both its enable toggles and its settings fields. The toggles are
// bound to one shared `settingsForm.domains` array so the save payload is unchanged;
// isDomainOn/setDomain add or remove just one value without disturbing the others.
const sections = computed(() => [
  {
    key: 'audio',
    label: t('syncUtilities.categoryAudio'),
    domains: [
      { label: t('syncUtilities.pluginMixingStation'), value: 'audio' },
      { label: t('syncUtilities.domainShure'), value: 'shure' },
    ],
  },
  {
    key: 'video',
    label: t('syncUtilities.categoryVideo'),
    domains: [
      { label: t('syncUtilities.pluginVideo'), value: 'video' },
      { label: t('syncUtilities.domainFreeshow'), value: 'freeshow' },
    ],
  },
  {
    key: 'lighting',
    label: t('syncUtilities.categoryLighting'),
    domains: [{ label: t('syncUtilities.domainLighting'), value: 'lighting', disable: true }],
  },
  {
    key: 'general',
    label: t('syncUtilities.categoryGeneral'),
    domains: [{ label: t('syncUtilities.domainOntime'), value: 'ontime' }],
  },
]);
function isDomainOn(value) {
  return settingsForm.value.domains.includes(value);
}
function setDomain(value, on) {
  const rest = settingsForm.value.domains.filter((domain) => domain !== value);
  settingsForm.value.domains = on ? [...rest, value] : rest;
}
function enabledIn(section) {
  return section.domains.filter((domain) => isDomainOn(domain.value)).length;
}

const settingsSaving = ref(false);
const settingsVideoDeviceId = ref(null);
const settingsAtemHost = ref('');
const settingsAtemModel = ref('');
const settingsDiscoveryResults = ref([]);
const settingsDiscovering = ref(false);
const settingsRequestId = ref(null);
// Receivers already in the job, used to mark discovered units as "Already added".
const shureReceivers = ref([]);
async function loadShureReceivers() {
  shureReceivers.value = [];
  if (!props.jobId || !props.listId) return;
  try {
    const { data } = await api.get(
      `/jobs/${props.jobId}/graph/lists/${props.listId}/shure-routing`,
    );
    shureReceivers.value = data.receivers || [];
  } catch {
    /* the discovery list still works without the markers */
  }
}
const videoDeviceOptions = computed(() =>
  store.videoSetupDevices.map((device) => ({ label: device.label, value: device.value }))
);

useSyncUtilitiesSocket((event) => {
  store.applyEvent(event);
  if (
    event.type === 'video.discovery.result' &&
    event.payload?.request_id === settingsRequestId.value
  ) {
    settingsDiscoveryResults.value = event.payload.devices || [];
    settingsDiscovering.value = false;
  }
});

function utilityHasPassword(item) {
  return !!item?.has_api_password;
}
function utilityHasVideoToken(item) {
  return !!item?.video_has_token;
}
function onVideoDeviceChange(id) {
  const device = store.videoSetupDevices.find((item) => item.value === id);
  settingsAtemHost.value = device?.host || '';
  settingsAtemModel.value = device?.model || '';
}

async function runVideoDiscovery() {
  if (!props.utility) return;
  settingsDiscovering.value = true;
  settingsDiscoveryResults.value = [];
  try {
    const { data } = await api.post('/sync/video/discover', {
      utility_id: props.utility.id,
      kind: 'atem',
    });
    settingsRequestId.value = data.request_id;
    const { data: stored } = await api.get('/sync/video/discovery', {
      params: { utility_id: props.utility.id, kind: 'atem' },
    });
    settingsDiscoveryResults.value = stored;
    setTimeout(() => { settingsDiscovering.value = false; }, 8000);
  } catch (err) {
    settingsDiscovering.value = false;
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}
function chooseDiscovery(device) {
  settingsAtemHost.value = device.payload?.ip || device.identifier;
  settingsAtemModel.value = device.payload?.model || device.payload?.hostname || '';
}

// Form values for a utility: what the Link last reported wins over what Stagewire stored.
function settingsFormFor(item) {
  // The values the Link last reported (on connect and after a save) win over what Stagewire
  // stored: whichever side changed a setting last is what is shown. Stored values are the fallback.
  const reported = item.capabilities?.settings || {};
  const pick = (key, stored) => (key in reported ? reported[key] : stored);
  return {
    ms_base_url: pick('ms_base_url', item.ms_base_url || ''),
    ms_api_user: pick('ms_api_user', item.has_api_password ? 'admin' : ''),
    ms_api_password: '',
    sync_48v: !!pick('sync_48v', item.settings?.sync_48v),
    sync_dca: !!pick('sync_dca', item.settings?.sync_dca),
    sync_patch: !!pick('sync_patch', item.settings?.sync_patch),
    sync_buses: pick('sync_buses', item.settings?.sync_buses !== false),
    sync_sends: !!pick('sync_sends', item.settings?.sync_sends),
    sync_stereo: !!pick('sync_stereo', item.settings?.sync_stereo),
    sync_stereo_copy: !!pick('sync_stereo_copy', item.settings?.sync_stereo_copy),
    routing_prefix: pick('routing_prefix', item.settings?.routing_prefix || 'dSnake'),
    routing_local_offset: Number(pick('routing_local_offset', item.settings?.routing_local_offset ?? 40)),
    domains: item.settings?.domains || ['audio'],
    video_base_url: pick('video_base_url', item.settings?.video_base_url || ''),
    video_token: '',
    ontime_base_url: pick('ontime_base_url', item.settings?.ontime_base_url || ''),
    // what the Link runs at (reported on connect and after a save), else the level saved here
    log_level: [item.capabilities?.log_level, item.settings?.log_level].find((level) =>
      logLevelOptions.some((o) => o.value === level)
    ) ?? null,
    extra: '',
  };
}

watch(
  () => [props.modelValue, props.utility?.id],
  async ([open]) => {
    if (!open || !props.utility) return;
    const item = props.utility;
    applyDefaultTab(props.defaultTab);
    settingsVideoDeviceId.value = null;
    settingsAtemHost.value = '';
    settingsAtemModel.value = '';
    settingsDiscoveryResults.value = [];
    settingsRequestId.value = null;
    settingsForm.value = settingsFormFor(item);
    await store.loadVideoSetupDevices(item.id);
    if (videoDeviceOptions.value.length) onVideoDeviceChange(videoDeviceOptions.value[0].value);
    await loadShureReceivers();
  },
  { immediate: true }
);

// The Link reports its saved values on connect and after a save; an open dialog takes in only what
// it reported, so a report that says nothing about a field never overwrites what was typed there.
watch(
  () => (props.modelValue && props.utility
    ? JSON.stringify([props.utility.capabilities?.settings ?? null, props.utility.capabilities?.log_level ?? null])
    : ''),
  (signature, previous) => {
    if (!signature || signature === previous || !props.utility) return;
    const reported = props.utility.capabilities?.settings || {};
    for (const [key, value] of Object.entries(reported)) {
      if (key in settingsForm.value && key !== 'extra') {
        settingsForm.value[key] = key === 'routing_local_offset' ? Number(value) : value;
      }
    }
    const level = props.utility.capabilities?.log_level;
    if (logLevelOptions.some((o) => o.value === level)) settingsForm.value.log_level = level;
  }
);

async function saveSettings() {
  if (!props.utility) return;
  let extra = {};
  try {
    extra = JSON.parse(settingsForm.value.extra || '{}');
    if (extra === null || typeof extra !== 'object' || Array.isArray(extra)) throw new Error('object required');
  } catch {
    $q.notify({ type: 'negative', message: t('syncUtilities.invalidJson') });
    return;
  }
  settingsSaving.value = true;
  try {
    await store.updateSettings(props.utility.id, {
      ms_base_url: settingsForm.value.ms_base_url,
      ms_api_user: settingsForm.value.ms_api_user,
      ms_api_password: settingsForm.value.ms_api_password,
      domains: settingsForm.value.domains,
      video_base_url: settingsForm.value.video_base_url,
      video_token: settingsForm.value.video_token,
      ontime_base_url: settingsForm.value.ontime_base_url,
      extra: {
        ...extra,
        sync_48v: settingsForm.value.sync_48v,
        sync_dca: settingsForm.value.sync_dca,
        sync_patch: settingsForm.value.sync_patch,
        sync_buses: settingsForm.value.sync_buses,
        sync_sends: settingsForm.value.sync_sends,
        sync_stereo: settingsForm.value.sync_stereo,
        // the copy only makes sense with linking on, so it is never saved as on without it
        sync_stereo_copy: settingsForm.value.sync_stereo && settingsForm.value.sync_stereo_copy,
        routing_prefix: settingsForm.value.routing_prefix,
        routing_local_offset: settingsForm.value.routing_local_offset,
        // null = leave the Link's level alone (a locked one is the environment's, not ours to save)
        log_level: logLevelLocked.value ? null : settingsForm.value.log_level,
      },
    });
    if (settingsVideoDeviceId.value) {
      const device = store.videoSetupDevices.find((item) => item.value === settingsVideoDeviceId.value);
      if (device) {
        await store.saveVideoDeviceSetup({
          jobId: device.jobId,
          deviceId: device.value,
          atemHost: settingsAtemHost.value,
          atemModel: settingsAtemModel.value,
        });
      }
    }
    emit('saved');
    emit('update:modelValue', false);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    settingsSaving.value = false;
  }
}
</script>
