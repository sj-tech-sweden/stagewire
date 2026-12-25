<template>
  <!-- One panel for both domains. Audio pushes a channel list; video pushes a
       job's compound devices and additionally shows telemetry and changes
       coming back from the utility for approval. -->
  <q-card
    flat
    bordered
    data-testid="link-panel"
  >
    <q-card-section>
      <div class="text-subtitle2 q-mb-sm">
        {{ isVideo ? t('video.linkAssignments') : t('console.syncTitle') }}
      </div>
      <div class="text-caption text-grey-7 q-mb-md">
        {{ isVideo ? t('video.linkHint') : t('console.syncHint') }}
      </div>

      <div
        v-if="selectedUtility"
        class="row items-center q-gutter-sm q-mb-md"
        :data-testid="tid('status')"
      >
        <EcStatusChip
          :label="selectedUtility.connected ? t('syncUtilities.connected') : t('syncUtilities.disconnected')"
          :tone="selectedUtility.connected ? 'success' : 'neutral'"
          :data-testid="tid('statusBadge')"
        />
        <span class="text-caption text-grey-7">
          {{ selectedUtility.name }}
          <span v-if="selectedUtility.platform"> · {{ selectedUtility.platform }}</span>
          <span v-if="selectedUtility.version"> {{ selectedUtility.version }}</span>
          <span v-if="selectedUtility.last_seen_at">
            · {{ t('syncUtilities.lastSeen') }}: {{ formatDate(selectedUtility.last_seen_at) }}
          </span>
        </span>
      </div>

      <div class="row q-col-gutter-sm items-center">
        <div class="col-12 col-sm">
          <q-select
            v-model="selectedUtilityId"
            :options="visibleUtilities"
            emit-value
            map-options
            use-input
            fill-input
            hide-selected
            input-debounce="0"
            outlined
            dense
            clearable
            :label="t('console.syncUtility')"
            :data-testid="tid('utility')"
            @filter="filterUtilities"
            @popup-hide="utilityFilter = ''"
            @update:model-value="load"
          >
            <template #option="scope">
              <q-item
                v-bind="scope.itemProps"
                :data-testid="`console-sync-utility-option-${scope.opt.value}`"
              >
                <q-item-section>
                  <q-item-label>{{ scope.opt.label }}</q-item-label>
                  <q-item-label caption>
                    {{ scope.opt.caption }}
                  </q-item-label>
                  <q-item-label
                    caption
                    class="text-grey-8"
                  >
                    {{ scope.opt.linkedText }}
                  </q-item-label>
                </q-item-section>
                <q-item-section side>
                  <EcStatusChip
                    :label="scope.opt.connected ? t('syncUtilities.connected') : t('syncUtilities.disconnected')"
                    :tone="scope.opt.connected ? 'success' : 'neutral'"
                  />
                  <EcStatusChip
                    v-if="scope.opt.outdated"
                    :label="t('syncUtilities.outdated')"
                    tone="warning"
                  />
                </q-item-section>
              </q-item>
            </template>
          </q-select>
        </div>
        <div class="col-12 col-sm-auto row q-gutter-sm">
          <q-btn
            v-if="canEdit"
            :color="selectedHasUnsent ? 'warning' : 'primary'"
            :text-color="selectedHasUnsent ? 'black' : undefined"
            icon="cloud_sync"
            :label="isVideo ? t('video.linkPush') : t('console.syncSend')"
            :disable="!selectedUtilityId || pushing || (isVideo ? !jobId : !jobId || !listId)"
            :loading="pushing"
            :data-testid="tid('push')"
            @click="push"
          />
          <q-btn
            v-if="isVideo && canEdit"
            flat
            no-caps
            icon="router"
            :label="t('video.setup')"
            :disable="!selectedUtilityId"
            data-testid="video-link-device-setup"
            @click="deviceSetupOpen = true"
          />
          <q-btn
            flat
            dense
            round
            icon="refresh"
            :aria-label="t('video.refresh')"
            :data-testid="tid('refresh')"
            @click="load"
          />
        </div>
      </div>
      <div
        v-if="!utilityOptions.length"
        class="text-caption text-grey-7 q-mt-sm"
      >
        {{ t('console.syncNoUtilities') }}
      </div>
    </q-card-section>

    <q-separator />

    <q-card-section>
      <q-list
        v-if="assignments.length"
        separator
      >
        <q-item
          v-for="assignment in assignments"
          :key="assignment.id"
          :data-testid="tid('assignment', assignment.id)"
        >
          <q-item-section>
            <q-item-label class="row items-center q-gutter-sm">
              {{ utilityName(assignment.utility_id) }}
              <span
                v-if="!isVideo"
                class="text-caption text-grey-7"
                :data-testid="tid('list', assignment.id)"
              >
                · {{ listNameOf(assignment.list_id) }}
              </span>
              <EcStatusChip
                :tone="utilityFor(assignment.utility_id)?.connected ? 'success' : 'neutral'"
                :label="utilityFor(assignment.utility_id)?.connected ? t('syncUtilities.connected') : t('syncUtilities.disconnected')"
                :data-testid="tid('statusBadge')"
              />
            </q-item-label>
            <q-item-label
              caption
              :data-testid="tid('stats')"
            >
              <template v-if="isVideo">
                {{ t('syncUtilities.videoDeviceCount', { n: assignment.device_count }) }}
              </template>
              <template v-else>
                {{ t('console.syncApplied') }}: {{ assignment.applied_revision }}
                · {{ t('console.syncSettings') }}:
                {{ settingsUpToDate(assignment.utility_id) }}
                <div class="q-mt-xs text-grey-7">
                  48V: {{ flag(assignment.utility_id, 'sync_48v') }} ·
                  DCA: {{ flag(assignment.utility_id, 'sync_dca') }} ·
                  {{ t('console.syncPatch') }}: {{ flag(assignment.utility_id, 'sync_patch') }} ·
                  {{ t('syncUtilities.syncBuses') }}: {{ flag(assignment.utility_id, 'sync_buses', true) }}
                </div>
                <div
                  v-if="unsentScopes(assignment).length"
                  class="q-mt-xs text-warning"
                  :data-testid="`console-sync-unsent-${assignment.id}`"
                >
                  {{ t('console.syncUnsentShort', { scopes: unsentLabel(assignment) }) }}
                </div>
                <!-- Issue #343: mutes, signal and meters for the screens even without a mic plan.
                     Link still reads them only while a screen with a mixer widget is online. -->
                <q-toggle
                  :model-value="!!assignment.mixer_without_plan"
                  :disable="!canEdit"
                  dense
                  size="sm"
                  class="q-mt-xs"
                  :label="t('console.mixerWithoutPlan')"
                  :data-testid="`console-sync-mixer-without-plan-${assignment.id}`"
                  @update:model-value="(on) => setMixerWithoutPlan(assignment, on)"
                >
                  <q-tooltip max-width="320px">
                    {{ t('console.mixerWithoutPlanHint') }}
                  </q-tooltip>
                </q-toggle>
              </template>
              <span
                v-if="assignment.last_error"
                class="text-negative"
              >
                · {{ assignment.last_error }}
              </span>
            </q-item-label>
          </q-item-section>
          <q-item-section side>
            <div class="row q-gutter-sm items-center">
              <q-btn
                v-if="!isVideo"
                flat
                dense
                round
                icon="fact_check"
                :aria-label="t('syncUtilities.drift.menu')"
                :disable="!canCheckConsole(utilityFor(assignment.utility_id))"
                :data-testid="`console-sync-drift-${assignment.utility_id}`"
                @click="openDrift(utilityFor(assignment.utility_id))"
              >
                <q-tooltip>
                  {{ utilityFor(assignment.utility_id)?.connected && !canCheckConsole(utilityFor(assignment.utility_id))
                    ? t('syncUtilities.drift.needsUpdate')
                    : t('syncUtilities.drift.menu') }}
                </q-tooltip>
              </q-btn>
              <q-btn
                v-if="canEdit"
                flat
                dense
                round
                icon="settings"
                :aria-label="t('syncUtilities.settings')"
                :data-testid="tid('settings', assignment.utility_id)"
                @click="openSettings(utilityFor(assignment.utility_id))"
              />
              <q-btn
                v-if="!isVideo && canEdit"
                flat
                dense
                round
                icon="cleaning_services"
                data-edit
                :aria-label="t('syncUtilities.clearStale')"
                :data-testid="tid('clear', assignment.utility_id)"
                @click="clearStale(assignment.utility_id)"
              />
              <q-btn
                v-if="canEdit"
                flat
                dense
                round
                color="negative"
                icon="link_off"
                data-edit
                :aria-label="t('console.syncUnlink')"
                :data-testid="tid('unassign', assignment.id)"
                @click="unassign(assignment)"
              />
            </div>
          </q-item-section>
        </q-item>
      </q-list>
      <div
        v-else
        class="text-caption text-grey-7"
        :data-testid="tid('empty')"
      >
        {{ isVideo ? t('video.linkNoAssignments') : t('console.syncNoAssignments') }}
      </div>

      <template v-if="isVideo">
        <q-separator class="q-mt-md q-mb-sm" />
        <div class="text-subtitle2 q-mb-sm">
          {{ t('syncUtilities.videoTelemetry') }}
        </div>
        <div
          v-if="!telemetry.length"
          class="text-caption text-grey-7"
        >
          {{ t('syncUtilities.videoNoTelemetry') }}
        </div>
        <q-list
          v-else
          separator
        >
          <q-item
            v-for="item in telemetry"
            :key="`${item.utility_id}-${item.identifier}`"
            :data-testid="tid('telemetry', item.identifier)"
          >
            <q-item-section>
              <q-item-label>{{ item.identifier }}</q-item-label>
              <q-item-label caption>
                {{ item.payload?.transport_state || item.payload?.stream_status || '—' }}
              </q-item-label>
            </q-item-section>
          </q-item>
        </q-list>

        <q-separator class="q-mt-md q-mb-sm" />
        <div class="text-subtitle2 q-mb-sm">
          {{ t('syncUtilities.videoProposals') }}
        </div>
        <div
          v-if="!proposals.length"
          class="text-caption text-positive"
          :data-testid="tid('noProposals')"
        >
          {{ t('syncUtilities.videoNoProposals') }}
        </div>
        <q-list
          v-else
          separator
        >
          <q-item
            v-for="proposal in proposals"
            :key="proposal.id"
            :data-testid="tid('proposal', proposal.id)"
          >
            <q-item-section>
              <q-item-label>
                {{ t('syncUtilities.videoProposalLabel', { kind: proposal.kind, path: proposal.path }) }}
              </q-item-label>
              <q-item-label caption>
                {{ proposal.identifier }}
              </q-item-label>
            </q-item-section>
            <q-item-section side>
              <div class="row q-gutter-sm">
                <q-btn
                  v-if="canEdit"
                  flat
                  dense
                  color="positive"
                  icon="check"
                  :aria-label="t('syncUtilities.videoApprove')"
                  :data-testid="tid('approve', proposal.id)"
                  @click="resolve(proposal, true)"
                />
                <q-btn
                  v-if="canEdit"
                  flat
                  dense
                  color="negative"
                  icon="close"
                  :aria-label="t('syncUtilities.videoReject')"
                  :data-testid="tid('reject', proposal.id)"
                  @click="resolve(proposal, false)"
                />
              </div>
            </q-item-section>
          </q-item>
        </q-list>
      </template>

      <q-btn
        flat
        no-caps
        size="sm"
        :label="t('console.syncManage')"
        :to="assignments.length ? `/sync-utilities?utility=${assignments[0].utility_id}` : '/sync-utilities'"
        :data-testid="tid('manage')"
      />
    </q-card-section>
  </q-card>
  <ConsoleDriftDialog
    v-if="!isVideo"
    ref="driftDialog"
    v-model="driftOpen"
    :utility="driftUtility"
    :can-edit="canEdit"
  />
  <VideoDeviceSetupDialog
    v-if="isVideo"
    v-model="deviceSetupOpen"
    :utility-id="selectedUtilityId"
    @saved="load"
  />
  <LinkUtilitySettingsDialog
    v-model="settingsOpen"
    :utility="settingsUtility"
    :default-tab="isVideo ? 'video' : 'audio'"
    :job-id="jobId || ''"
    :list-id="listId || ''"
    @saved="load"
  />
</template>

<script setup>
import { computed, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';
import { api } from '@/boot/api';
import { useAuthStore } from '@/stores/auth';
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import VideoDeviceSetupDialog from '@/components/VideoDeviceSetupDialog.vue';
import LinkUtilitySettingsDialog from '@/components/LinkUtilitySettingsDialog.vue';
import ConsoleDriftDialog from '@/components/ConsoleDriftDialog.vue';
import { useSyncUtilitiesSocket } from '@/composables/useSyncUtilitiesSocket';
import { apiErrorText } from '@/utils/errors';

const props = defineProps({
  mode: { type: String, default: 'audio' },
  jobId: { type: String, default: null },
  listId: { type: String, default: null },
});
// Read-only users see the Link status here but no actions: the API refuses them (require_editor).
const auth = useAuthStore();
const canEdit = computed(() => auth.canEdit);
const { t } = useI18n();
const $q = useQuasar();
const store = useSyncUtilitiesStore();
// The job's channel lists by name, so a Link says which list it is on (not only the list id).
const jobLists = ref([]);
const isVideo = computed(() => props.mode === 'video');
const selectedUtilityId = ref(null);
const pushing = ref(false);
const deviceSetupOpen = ref(false);
const settingsOpen = ref(false);
const settingsUtility = ref(null);
// Console check (issue #345) from the Sound side: the assignment's utility reads its console once and
// compares it with the list pushed to it. Its answer comes on the observer socket, which this panel
// opens (the Sync utilities page is the only other place that opens one).
const driftOpen = ref(false);
const driftUtility = ref(null);
const driftDialog = ref(null);
const DRIFT_MIN_PROTOCOL = 26;

// Keep the original test-id names per host so existing e2e specs keep working.
const IDS = {
  audio: {
    status: 'console-sync-status',
    statusBadge: 'console-sync-status-badge',
    utility: 'console-sync-utility',
    push: 'console-sync-send',
    refresh: 'console-sync-refresh',
    stats: 'console-sync-stats',
    assignment: (id) => `console-sync-assignment-${id}`,
    empty: 'console-sync-empty',
    settings: (id) => `console-sync-settings-${id}`,
    clear: (id) => `console-sync-clear-${id}`,
    unassign: (id) => `console-sync-unlink-${id}`,
    manage: 'console-sync-manage',
    list: (id) => `console-sync-list-${id}`,
  },
  video: {
    status: 'video-link-status',
    statusBadge: 'video-link-status-badge',
    utility: 'video-link-utility',
    push: 'video-link-push',
    refresh: 'video-link-refresh',
    stats: 'video-link-stats',
    assignment: (id) => `video-link-assignment-${id}`,
    empty: 'video-link-no-assignments',
    settings: (id) => `video-link-settings-${id}`,
    clear: (id) => `video-link-clear-${id}`,
    unassign: (id) => `video-link-unassign-${id}`,
    manage: 'video-link-manage',
    telemetry: (id) => `video-link-telemetry-${id}`,
    noProposals: 'video-link-no-proposals',
    proposal: (id) => `video-link-proposal-${id}`,
    approve: (id) => `video-link-approve-${id}`,
    reject: (id) => `video-link-reject-${id}`,
  },
};
const tid = (key, id) => {
  const entry = IDS[props.mode][key];
  return typeof entry === 'function' ? entry(id) : entry;
};

// The utility picker: connected Links first, each with its status, platform and the lists it is on,
// so a list can be sent to the right Link. Typing filters on any of that (name, platform, list, job).
const utilityFilter = ref('');
const utilityOptions = computed(() =>
  [...store.utilities]
    .sort((a, b) => Number(b.connected) - Number(a.connected) || a.name.localeCompare(b.name))
    .map((utility) => {
      const linked = store.assignments
        .filter((item) => item.utility_id === utility.id)
        .map((item) => linkedName(item));
      const linkedText = linked.length
        ? `${t('console.syncOn')}: ${linked.join(', ')}`
        : t('console.syncNotLinked');
      const caption = [utility.platform, utility.version].filter(Boolean).join(' ');
      return {
        label: utility.name,
        value: utility.id,
        connected: !!utility.connected,
        outdated: !!utility.outdated,
        caption,
        linkedText,
        search: [utility.name, utility.platform, utility.version, linkedText].join(' ').toLowerCase(),
      };
    })
);
const visibleUtilities = computed(() =>
  utilityOptions.value.filter((option) => !utilityFilter.value || option.search.includes(utilityFilter.value))
);
function filterUtilities(value, update) {
  update(() => {
    utilityFilter.value = String(value || '').trim().toLowerCase();
  });
}
// "<list> · <job>" for an assignment; another job's list has no name here, so only its job is shown.
function linkedName(item) {
  const job = store.jobs.find((candidate) => candidate.id === item.job_id);
  const list = item.job_id === props.jobId ? listNameOf(item.list_id) : '';
  return [list, job?.title].filter(Boolean).join(' · ') || item.list_id;
}
const utilityFor = (id) => store.utilities.find((utility) => utility.id === id) || null;
const utilityName = (id) => utilityFor(id)?.name || id;
// Which list a Link is on, by name.
const listNameOf = (listId) => jobLists.value.find((list) => list.id === listId)?.name || listId;
const selectedUtility = computed(() => utilityFor(selectedUtilityId.value));

const assignments = computed(() =>
  isVideo.value
    ? store.videoAssignments.filter((item) => item.job_id === props.jobId)
    : store.assignments.filter(
        (item) => item.job_id === props.jobId && (!props.listId || item.list_id === props.listId)
      )
);
const telemetry = computed(() =>
  isVideo.value ? store.videoTelemetry.filter((item) => item.job_id === props.jobId) : []
);
const proposals = computed(() =>
  isVideo.value
    ? store.videoProposals.filter(
        (item) => item.job_id === props.jobId && item.status === 'pending'
      )
    : []
);

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function flag(utilityId, key, fallback = false) {
  const utility = utilityFor(utilityId);
  const value = utility?.settings?.[key];
  return (value ?? fallback) ? t('console.enabled') : t('console.disabled');
}

// Kinds of change made since the list was last sent to this assignment's utility (empty = none).
const unsentScopes = (assignment) => store.unsent[assignment.id] || [];
const unsentLabel = (assignment) =>
  unsentScopes(assignment)
    .map((scope) => t(`console.syncScope.${scope}`))
    .join(', ');
// The Send button turns amber when sending to the selected utility would change something.
const selectedHasUnsent = computed(() =>
  assignments.value.some(
    (assignment) =>
      assignment.utility_id === selectedUtilityId.value && unsentScopes(assignment).length
  )
);

function settingsUpToDate(utilityId) {
  const utility = utilityFor(utilityId);
  return (utility?.settings_acked_revision ?? -1) >= (utility?.settings_revision ?? 0)
    ? t('console.syncUpToDate')
    : t('syncUtilities.settingsPending');
}

// Read-only users may run the check too (the API allows viewers); they just see no fix buttons.
function canCheckConsole(utility) {
  const protocol = utility?.capabilities?.protocol;
  return !!utility?.connected && Number.isInteger(protocol) && protocol >= DRIFT_MIN_PROTOCOL;
}

function openDrift(utility) {
  if (!utility) return;
  driftUtility.value = utility;
  driftOpen.value = true;
}

function onSyncEvent(event) {
  if (event.type === 'sync.drift.report' || event.type === 'sync.drift.fixed') {
    driftDialog.value?.onEvent(event);
  }
}
const socket = useSyncUtilitiesSocket(onSyncEvent);

function openSettings(utility) {
  if (!utility) return;
  settingsUtility.value = utility;
  settingsOpen.value = true;
}

async function load() {
  try {
    await store.load();
    if (!store.jobs.length) await store.loadJobs();
    if (props.jobId) jobLists.value = (await api.get(`/jobs/${props.jobId}/channel-lists`)).data;
    if (isVideo.value) await store.loadVideo(props.jobId);
    else await store.refreshUnsent(props.jobId, { quiet: true });
    if (!selectedUtilityId.value) {
      selectedUtilityId.value =
        (store.utilities.find((utility) => utility.connected) || store.utilities[0])?.id || null;
    }
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function push() {
  if (!selectedUtilityId.value) return;
  pushing.value = true;
  try {
    if (isVideo.value) {
      await store.pushVideo({ utilityId: selectedUtilityId.value, jobId: props.jobId });
    } else {
      await store.push({
        utilityId: selectedUtilityId.value,
        jobId: props.jobId,
        listId: props.listId,
      });
    }
    await load();
    $q.notify({ type: 'positive', message: t(isVideo.value ? 'syncUtilities.videoPushed' : 'console.syncSent') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    pushing.value = false;
  }
}

async function setMixerWithoutPlan(assignment, on) {
  try {
    await store.setMixerWithoutPlan(assignment.id, on);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function unassign(assignment) {
  try {
    if (isVideo.value) await store.unassignVideo(assignment.id);
    else await store.unassign(assignment.id);
    await load();
    $q.notify({ type: 'positive', message: t('console.syncUnlinked') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function clearStale(utilityId) {
  try {
    await store.clearStale(utilityId);
    $q.notify({ type: 'positive', message: t('syncUtilities.clearStaleQueued') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function resolve(proposal, approve) {
  try {
    await store.resolveVideoProposal(proposal.id, approve);
    await load();
    $q.notify({
      type: 'positive',
      message: t(approve ? 'syncUtilities.videoApproved' : 'syncUtilities.videoRejected'),
    });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

onMounted(() => {
  load();
  if (!isVideo.value) socket.connect();
});
</script>
