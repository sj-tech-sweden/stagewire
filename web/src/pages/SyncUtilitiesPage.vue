<template>
  <q-page class="q-pa-md">
    <div class="row items-center q-mb-md">
      <div class="col-12 col-sm">
        <div class="text-h5">
          {{ t('syncUtilities.title') }}
        </div>
        <div class="text-caption text-grey-7">
          {{ t('syncUtilities.subtitle') }}
        </div>
      </div>
      <div class="col-12 col-sm-auto row justify-end q-gutter-sm q-sm-mt-none">
        <q-btn
          v-if="canEdit"
          color="primary"
          icon="add"
          :label="t('syncUtilities.register')"
          data-testid="sync-register"
          @click="registerOpen = true"
        />
      </div>
    </div>

    <q-card
      flat
      bordered
      class="q-mb-md"
    >
      <q-card-section>
        <div class="text-subtitle1 q-mb-sm">
          {{ t('syncUtilities.downloadTitle') }}
        </div>
        <div class="text-caption text-grey-7 q-mb-md">
          {{ t('syncUtilities.downloadHint') }}
        </div>
        <q-btn
          :href="downloadUrl"
          target="_blank"
          rel="noopener noreferrer"
          color="primary"
          icon="download"
          no-caps
          :label="t('syncUtilities.downloadButton')"
          data-testid="sync-download"
        />
        <div class="text-caption text-grey-7 q-mt-sm">
          {{ t('syncUtilities.unsignedNotice') }}
        </div>
      </q-card-section>
    </q-card>

    <q-banner
      v-if="store.oneTimeToken"
      class="bg-positive text-white q-mb-md"
      data-testid="sync-token-banner"
    >
      <template #avatar>
        <q-icon name="key" />
      </template>
      {{ t('syncUtilities.tokenHint') }}
      <div class="q-mt-sm">
        <code data-testid="sync-token-value">{{ store.oneTimeToken }}</code>
      </div>
      <div class="q-mt-sm">
        <div class="text-caption">
          {{ t('syncUtilities.wsUrlHint') }}
        </div>
        <code data-testid="sync-ws-url">{{ utilityWsUrl }}</code>
      </div>
      <template #action>
        <q-btn
          flat
          color="white"
          :label="t('syncUtilities.copyToken')"
          data-testid="sync-copy-token"
          @click="copyToken"
        />
        <q-btn
          flat
          color="white"
          :label="t('syncUtilities.copyWsUrl')"
          data-testid="sync-copy-ws-url"
          @click="copyValue(utilityWsUrl, 'syncUtilities.wsUrlCopied')"
        />
        <q-btn
          flat
          color="white"
          :label="t('syncUtilities.dismiss')"
          @click="store.oneTimeToken = null"
        />
      </template>
    </q-banner>

    <q-banner
      v-if="store.error"
      class="bg-negative text-white q-mb-md"
      data-testid="sync-error"
    >
      {{ store.error }}
    </q-banner>

    <div
      v-if="store.loading && !store.utilities.length"
      class="row justify-center q-pa-xl"
    >
      <q-spinner
        color="primary"
        size="36px"
      />
    </div>

    <div
      v-else
      class="row q-col-gutter-md"
    >
      <div class="col-12 col-md-6">
        <q-card
          flat
          bordered
          class="ec-card"
        >
          <q-card-section class="row items-center justify-between">
            <div class="text-subtitle1">
              {{ t('syncUtilities.utilities') }}
            </div>
            <q-badge
              :color="socketState === 'open' ? 'positive' : 'grey'"
              :label="socketState === 'open' ? t('syncUtilities.live') : t('syncUtilities.offline')"
              data-testid="sync-socket-state"
            />
          </q-card-section>
          <q-separator />
          <q-list v-if="store.utilities.length">
            <q-item
              v-for="utility in store.utilities"
              :key="utility.id"
              :data-testid="`sync-utility-${utility.id}`"
            >
              <q-item-section avatar>
                <q-icon
                  :name="utility.connected ? 'cloud_done' : 'cloud_off'"
                  :color="utility.connected ? 'positive' : 'grey'"
                />
              </q-item-section>
              <q-item-section>
                <q-item-label>{{ utility.name }}</q-item-label>
                <q-item-label caption>
                  {{ utility.connected ? t('syncUtilities.connected') : t('syncUtilities.disconnected') }}
                  <span v-if="utility.console_model"> · {{ utility.console_model }}</span>
                  <span v-if="utility.platform"> · {{ utility.platform }}</span>
                  <span v-if="utility.version"> · v{{ utility.version }}</span>
                  <q-badge
                    v-if="utility.outdated"
                    color="warning"
                    text-color="dark"
                    class="q-ml-xs"
                    :label="t('syncUtilities.outdated')"
                    :data-testid="`sync-utility-outdated-${utility.id}`"
                  >
                    <q-tooltip>{{ t('syncUtilities.outdatedHint') }}</q-tooltip>
                  </q-badge>
                  <span
                    v-if="freeshow.utilityStatusFor(utility.id)"
                    data-testid="freeshow-utility-badge"
                  >
                    <q-badge
                      :color="freeshowBadge(utility.id).color"
                      :text-color="freeshowBadge(utility.id).textColor"
                      class="q-ml-xs"
                      :label="freeshowBadge(utility.id).label"
                      :data-testid="`freeshow-utility-badge-${utility.id}`"
                    >
                      <q-tooltip>{{ t('syncUtilities.freeshowHint') }}</q-tooltip>
                    </q-badge>
                  </span>
                  <span v-if="utility.settings_revision > utility.settings_acked_revision">
                    · {{ t('syncUtilities.settingsPending') }}
                  </span>
                </q-item-label>
                <!-- What the connected mixer supports, read by Link from Mixing Station. Chips wrap, so
                     the list stays readable on a phone. -->
                <div
                  v-if="consoleFeatures(utility).length"
                  class="row q-gutter-xs q-mt-xs"
                  :data-testid="`sync-utility-console-${utility.id}`"
                >
                  <q-chip
                    v-for="feature in consoleFeatures(utility)"
                    :key="feature.key"
                    dense
                    square
                    size="sm"
                    :color="feature.ok ? 'positive' : 'grey-8'"
                    text-color="white"
                    :icon="feature.ok ? 'check' : 'remove'"
                    :label="feature.label"
                  />
                </div>
                <q-item-label
                  v-if="utility.last_seen_at"
                  caption
                >
                  {{ t('syncUtilities.lastSeen') }}: {{ formatDate(utility.last_seen_at) }}
                </q-item-label>
              </q-item-section>
              <q-item-section side>
                <q-btn
                  flat
                  dense
                  round
                  icon="more_vert"
                  :data-testid="`sync-utility-menu-${utility.id}`"
                >
                  <q-menu>
                    <q-list style="min-width: 180px">
                      <q-item
                        v-if="canEdit"
                        v-close-popup
                        clickable
                        :data-testid="`sync-rename-${utility.id}`"
                        @click="startRename(utility)"
                      >
                        <q-item-section>{{ t('syncUtilities.rename') }}</q-item-section>
                      </q-item>
                      <q-item
                        v-if="canEdit"
                        v-close-popup
                        clickable
                        :data-testid="`sync-clear-stale-${utility.id}`"
                        @click="confirmClearStale(utility)"
                      >
                        <q-item-section>{{ t('syncUtilities.clearStale') }}</q-item-section>
                      </q-item>
                      <q-item
                        v-close-popup
                        clickable
                        :disable="!utility.connected || !canReportDrift(utility)"
                        :data-testid="`sync-drift-${utility.id}`"
                        @click="openDrift(utility)"
                      >
                        <q-item-section>{{ t('syncUtilities.drift.menu') }}</q-item-section>
                        <q-tooltip v-if="utility.connected && !canReportDrift(utility)">
                          {{ t('syncUtilities.drift.needsUpdate') }}
                        </q-tooltip>
                      </q-item>
                      <q-item
                        v-if="canEdit"
                        v-close-popup
                        clickable
                        :disable="!utility.connected || !utility.can_restart"
                        :data-testid="`sync-restart-${utility.id}`"
                        @click="restartUtility(utility)"
                      >
                        <q-item-section>{{ t('syncUtilities.restart') }}</q-item-section>
                        <q-tooltip v-if="utility.connected && !utility.can_restart">
                          {{ t('syncUtilities.restartNeedsUpdate') }}
                        </q-tooltip>
                      </q-item>
                      <q-item
                        v-if="canEdit"
                        v-close-popup
                        clickable
                        :data-testid="`sync-settings-${utility.id}`"
                        @click="openSettings(utility)"
                      >
                        <q-item-section>{{ t('syncUtilities.settings') }}</q-item-section>
                      </q-item>
                      <q-item
                        v-if="canEdit"
                        v-close-popup
                        clickable
                        :data-testid="`sync-regenerate-${utility.id}`"
                        @click="regenerate(utility.id)"
                      >
                        <q-item-section>{{ t('syncUtilities.regenerate') }}</q-item-section>
                      </q-item>
                      <q-item
                        v-if="canEdit"
                        v-close-popup
                        clickable
                        class="text-negative"
                        :data-testid="`sync-revoke-${utility.id}`"
                        @click="revoke(utility)"
                      >
                        <q-item-section>{{ t('syncUtilities.revoke') }}</q-item-section>
                      </q-item>
                    </q-list>
                  </q-menu>
                </q-btn>
              </q-item-section>
            </q-item>
          </q-list>
          <div
            v-else
            class="q-pa-md text-grey-7"
            data-testid="sync-empty"
          >
            {{ t('syncUtilities.empty') }}
          </div>
        </q-card>
      </div>

      <div class="col-12 col-md-6">
        <q-card
          flat
          bordered
          class="ec-card"
        >
          <q-card-section v-if="canEdit">
            <div class="text-subtitle1 q-mb-sm">
              {{ t('syncUtilities.sendTitle') }}
            </div>
            <div class="text-caption text-grey-7 q-mb-md">
              {{ t('syncUtilities.sendHint') }}
            </div>
            <div class="row q-col-gutter-sm">
              <div class="col-12">
                <q-select
                  v-model="selectedJobId"
                  :options="jobOptions"
                  emit-value
                  map-options
                  outlined
                  dense
                  clearable
                  :label="t('syncUtilities.job')"
                  data-testid="sync-job-select"
                  @update:model-value="onJobChange"
                />
              </div>
              <div class="col-12">
                <q-select
                  v-model="selectedListId"
                  :options="listOptions"
                  emit-value
                  map-options
                  outlined
                  dense
                  clearable
                  :disable="!selectedJobId"
                  :label="t('syncUtilities.channelList')"
                  data-testid="sync-list-select"
                />
              </div>
              <div class="col-12">
                <q-select
                  v-model="selectedUtilityId"
                  :options="utilityOptions"
                  emit-value
                  map-options
                  outlined
                  dense
                  clearable
                  :label="t('syncUtilities.utility')"
                  data-testid="sync-utility-select"
                />
              </div>
              <div class="col-12 row justify-end">
                <q-btn
                  color="primary"
                  icon="send"
                  :label="t('syncUtilities.send')"
                  :disable="!selectedJobId || !selectedListId || !selectedUtilityId || sending"
                  :loading="sending"
                  data-testid="sync-send"
                  @click="send"
                />
              </div>
            </div>
          </q-card-section>

          <q-separator />

          <q-card-section>
            <div class="text-subtitle2 q-mb-sm">
              {{ t('syncUtilities.assignments') }}
            </div>
            <q-list v-if="store.assignments.length">
              <q-item
                v-for="assignment in store.assignments"
                :key="assignment.id"
                :data-testid="`sync-assignment-${assignment.id}`"
              >
                <q-item-section>
                  <q-item-label>{{ assignmentLabel(assignment) }}</q-item-label>
                  <q-item-label caption>
                    {{ t('syncUtilities.appliedRevision') }}: {{ assignment.applied_revision }}
                    <span
                      v-if="assignment.last_error"
                      class="text-negative"
                    > · {{ assignment.last_error }}</span>
                  </q-item-label>
                </q-item-section>
                <q-item-section side>
                  <q-btn
                    v-if="canEdit"
                    flat
                    dense
                    color="negative"
                    icon="link_off"
                    :data-testid="`sync-unassign-${assignment.id}`"
                    @click="store.unassign(assignment.id)"
                  />
                </q-item-section>
              </q-item>
            </q-list>
            <div
              v-else
              class="text-caption text-grey-7"
              data-testid="sync-no-assignments"
            >
              {{ t('syncUtilities.noAssignments') }}
            </div>
          </q-card-section>
        </q-card>
      </div>
    </div>

    <q-card
      flat
      bordered
      class="ec-card q-mt-md"
      data-testid="video-sync-card"
    >
      <q-card-section v-if="canEdit">
        <div class="text-subtitle1 q-mb-sm">
          {{ t('syncUtilities.videoTitle') }}
        </div>
        <div class="text-caption text-grey-7 q-mb-md">
          {{ t('syncUtilities.videoHint') }}
        </div>
        <div class="row q-col-gutter-sm items-end">
          <div class="col-12 col-sm-4">
            <q-select
              v-model="videoUtilityId"
              :options="utilityOptions"
              emit-value
              map-options
              outlined
              dense
              clearable
              :label="t('syncUtilities.utility')"
              data-testid="video-sync-utility"
            />
          </div>
          <div class="col-12 col-sm-4">
            <q-select
              v-model="videoJobId"
              :options="jobOptions"
              emit-value
              map-options
              outlined
              dense
              clearable
              :label="t('syncUtilities.job')"
              data-testid="video-sync-job"
            />
          </div>
          <div class="col-12 col-sm-auto">
            <q-btn
              color="primary"
              icon="smart_display"
              :label="t('syncUtilities.videoPush')"
              :disable="!videoUtilityId || !videoJobId || videoSending"
              :loading="videoSending"
              data-testid="video-sync-push"
              @click="pushVideo"
            />
          </div>
        </div>
      </q-card-section>

      <q-separator />

      <q-card-section>
        <div class="text-subtitle2 q-mb-sm">
          {{ t('syncUtilities.videoAssignments') }}
        </div>
        <q-list
          v-if="store.videoAssignments.length"
          separator
        >
          <q-item
            v-for="assignment in store.videoAssignments"
            :key="assignment.id"
            :data-testid="`video-sync-assignment-${assignment.id}`"
          >
            <q-item-section>
              <q-item-label>
                {{ utilityName(assignment.utility_id) }} ·
                {{ jobTitle(assignment.job_id) }}
              </q-item-label>
              <q-item-label caption>
                {{ t('syncUtilities.videoDeviceCount', { n: assignment.device_count }) }} ·
                {{ t('syncUtilities.appliedRevision') }}: {{ assignment.applied_revision }}
                <span
                  v-if="assignment.last_error"
                  class="text-negative"
                > · {{ assignment.last_error }}</span>
              </q-item-label>
            </q-item-section>
            <q-item-section side>
              <q-btn
                v-if="canEdit"
                flat
                dense
                color="negative"
                icon="link_off"
                :aria-label="t('console.syncUnlink')"
                :data-testid="`video-sync-unassign-${assignment.id}`"
                @click="store.unassignVideo(assignment.id)"
              />
            </q-item-section>
          </q-item>
        </q-list>
        <div
          v-else
          class="text-caption text-grey-7"
          data-testid="video-sync-no-assignments"
        >
          {{ t('syncUtilities.videoNoAssignments') }}
        </div>
      </q-card-section>

      <q-separator />

      <q-card-section>
        <div class="text-subtitle2 q-mb-sm">
          {{ t('syncUtilities.videoTelemetry') }}
        </div>
        <q-list
          v-if="store.videoTelemetry.length"
          separator
        >
          <q-item
            v-for="item in store.videoTelemetry"
            :key="`${item.utility_id}-${item.identifier}`"
            :data-testid="`video-sync-telemetry-${item.identifier}`"
          >
            <q-item-section>
              <q-item-label>{{ item.identifier }}</q-item-label>
              <q-item-label caption>
                {{ item.payload?.transport_state || item.payload?.stream_status || '—' }}
                <span v-if="item.payload?.bitrate_kbps">
                  · {{ item.payload.bitrate_kbps }} kbps
                </span>
                <span v-if="item.observed_at"> · {{ formatDate(item.observed_at) }}</span>
              </q-item-label>
            </q-item-section>
          </q-item>
        </q-list>
        <div
          v-else
          class="text-caption text-grey-7"
        >
          {{ t('syncUtilities.videoNoTelemetry') }}
        </div>
      </q-card-section>

      <q-separator />

      <q-card-section>
        <div class="text-subtitle2 q-mb-sm">
          {{ t('syncUtilities.videoProposals') }}
        </div>
        <q-list
          v-if="pendingVideoProposals.length"
          separator
        >
          <q-item
            v-for="proposal in pendingVideoProposals"
            :key="proposal.id"
            :data-testid="`video-sync-proposal-${proposal.id}`"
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
                  :label="t('syncUtilities.videoApprove')"
                  :data-testid="`video-proposal-approve-${proposal.id}`"
                  @click="resolveProposal(proposal, true)"
                />
                <q-btn
                  v-if="canEdit"
                  flat
                  dense
                  color="negative"
                  icon="close"
                  :label="t('syncUtilities.videoReject')"
                  :data-testid="`video-proposal-reject-${proposal.id}`"
                  @click="resolveProposal(proposal, false)"
                />
              </div>
            </q-item-section>
          </q-item>
        </q-list>
        <div
          v-else
          class="text-caption text-positive"
          data-testid="video-sync-no-proposals"
        >
          {{ t('syncUtilities.videoNoProposals') }}
        </div>
      </q-card-section>
    </q-card>

    <q-dialog v-model="registerOpen">
      <q-card style="min-width: 300px">
        <q-card-section class="text-h6">
          {{ t('syncUtilities.register') }}
        </q-card-section>
        <q-card-section>
          <q-input
            v-model="newUtilityName"
            outlined
            autofocus
            :label="t('syncUtilities.name')"
            data-testid="sync-new-name"
            @keyup.enter="createUtility"
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            :label="t('syncUtilities.cancel')"
          />
          <AsyncBtn
            color="primary"
            :label="t('syncUtilities.create')"
            :disable="!newUtilityName.trim()"
            data-testid="sync-create"
            :action="createUtility"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="renameOpen">
      <q-card style="min-width: 300px">
        <q-card-section class="text-h6">
          {{ t('syncUtilities.rename') }}
        </q-card-section>
        <q-card-section>
          <q-input
            v-model="renameName"
            outlined
            autofocus
            :label="t('syncUtilities.name')"
            data-testid="sync-rename-name"
            @keyup.enter="saveRename"
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            :label="t('syncUtilities.cancel')"
          />
          <AsyncBtn
            color="primary"
            :label="t('syncUtilities.save')"
            :disable="!renameName.trim()"
            data-testid="sync-save-rename"
            :action="saveRename"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <LinkUtilitySettingsDialog
      v-model="settingsOpen"
      :utility="settingsTarget"
      :default-tab="settingsDefaultTab"
      @saved="store.load()"
    />

    <ConsoleDriftDialog
      ref="driftDialog"
      v-model="driftOpen"
      :utility="driftTarget"
      :can-edit="canEdit"
    />
  </q-page>
</template>

<script setup>
import AsyncBtn from '@/components/AsyncBtn.vue';
import { computed, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useRoute } from 'vue-router';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';
import { useFreeshowStore } from '@/stores/freeshow';
import { useAuthStore } from '@/stores/auth';
import LinkUtilitySettingsDialog from '@/components/LinkUtilitySettingsDialog.vue';
import ConsoleDriftDialog from '@/components/ConsoleDriftDialog.vue';
import { useSyncUtilitiesSocket } from '@/composables/useSyncUtilitiesSocket';
import { api } from '@/boot/api';

const { t } = useI18n({ useScope: 'global' });
const $q = useQuasar();
const route = useRoute();
const store = useSyncUtilitiesStore();
// FreeShow health is delivered on this same observer socket as freeshow.status (issue #195).
const freeshow = useFreeshowStore();

const registerOpen = ref(false);
const renameOpen = ref(false);
const newUtilityName = ref('');
const renameTarget = ref(null);
const renameName = ref('');
const settingsOpen = ref(false);
const settingsTarget = ref(null);
const settingsDefaultTab = ref('audio');
const selectedJobId = ref(null);
const selectedListId = ref(null);
const selectedUtilityId = ref(null);
const sending = ref(false);
const socketState = ref('closed');
const videoUtilityId = ref(null);
const videoJobId = ref(null);
const videoSending = ref(false);
const pendingVideoProposals = computed(() =>
  store.videoProposals.filter((proposal) => proposal.status === 'pending')
);

function utilityName(id) {
  return store.utilities.find((utility) => utility.id === id)?.name || id;
}

function jobTitle(id) {
  return store.jobs.find((job) => job.id === id)?.title || id;
}

async function pushVideo() {
  if (!videoUtilityId.value || !videoJobId.value) return;
  videoSending.value = true;
  try {
    await store.pushVideo({ utilityId: videoUtilityId.value, jobId: videoJobId.value });
    $q.notify({ type: 'positive', message: t('syncUtilities.videoPushed') });
  } catch (err) {
    $q.notify({ type: 'negative', message: err.message || t('syncUtilities.error') });
  } finally {
    videoSending.value = false;
  }
}

async function resolveProposal(proposal, approve) {
  try {
    await store.resolveVideoProposal(proposal.id, approve);
    $q.notify({
      type: 'positive',
      message: t(approve ? 'syncUtilities.videoApproved' : 'syncUtilities.videoRejected'),
    });
  } catch (err) {
    $q.notify({ type: 'negative', message: err.message || t('syncUtilities.error') });
  }
}

const jobOptions = computed(() =>
  store.jobs.map((job) => ({ label: job.title, value: job.id }))
);
const listOptions = computed(() =>
  store.lists.map((list) => ({ label: list.name, value: list.id }))
);
const utilityOptions = computed(() =>
  store.utilities.map((utility) => ({ label: utility.name, value: utility.id }))
);

// Console drift report (issue #345). Link answers from protocol 26 (DRIFT_MIN_PROTOCOL in the
// API's sync schemas); an older one would never answer, so the menu item is disabled for it.
const DRIFT_MIN_PROTOCOL = 26;
const driftOpen = ref(false);
const driftTarget = ref(null);
const driftDialog = ref(null);

function canReportDrift(utility) {
  const protocol = utility.capabilities?.protocol;
  return Number.isInteger(protocol) && protocol >= DRIFT_MIN_PROTOCOL;
}

function openDrift(utility) {
  driftTarget.value = utility;
  driftOpen.value = true;
}

function onSyncEvent(event) {
  if (event.type === 'sync.drift.report' || event.type === 'sync.drift.fixed') {
    driftDialog.value?.onEvent(event);
    return;
  }
  store.applyEvent(event);
  // Compact FreeShow health for the per-utility badge; the job-room readiness report is handled
  // by JobWorkspacePage instead, so this page only ever sees the observer event.
  freeshow.apply(event);
}

// A badge is shown only for utilities that reported a FreeShow status (i.e. a Link with the
// plugin enabled), so a plain audio-only utility is not cluttered with an irrelevant chip.
function freeshowBadge(utilityId) {
  const status = freeshow.utilityStatusFor(utilityId);
  if (!status) return { color: 'grey-8', textColor: 'white', label: '' };
  if (!status.reachable) {
    return { color: 'negative', textColor: 'white', label: t('syncUtilities.freeshowOffline') };
  }
  if (status.warnings > 0) {
    return {
      color: 'warning',
      textColor: 'dark',
      label: t('syncUtilities.freeshowWarnings', { n: status.warnings }),
    };
  }
  return { color: 'positive', textColor: 'white', label: t('syncUtilities.freeshowOk') };
}

// Read-only users see every utility, its status and the read-only console check, but none of the
// actions: the API refuses them (require_editor), so the controls are not offered either.
const auth = useAuthStore();
const canEdit = computed(() => ['admin', 'manager'].includes(auth.user?.role));

const socket = useSyncUtilitiesSocket(onSyncEvent, (state) => {
  socketState.value = state;
});

// Show the exact URL the utility needs; it follows the same host/path as the
// browser's API connection, so it works on localhost, a LAN IP and production WSS.
const utilityWsUrl = computed(() => {
  const base = (api.defaults.baseURL || '').replace(/^http/, 'ws');
  return `${base}/ws/sync-utilities`;
});

// One page for every OS: GitHub's "latest" release page lists the Windows, macOS (Intel and Apple
// Silicon) and Linux builds. Per-file ".../releases/download/latest/<file>" links 404, because
// "latest" there is read as a tag name, and no release is tagged "latest".
const downloadUrl = 'https://github.com/sj-tech-sweden/stagewire/releases/latest';

// One chip per thing Link can (or cannot) sync on the connected mixer, from the capabilities Link
// reported in sync.hello (`capabilities.console`). Empty for a Link older than protocol 8, which
// reports nothing, so no misleading "unsupported" chips appear for it.
function consoleFeatures(utility) {
  const info = utility.capabilities?.console;
  if (!info || !info.probed) return [];
  const patchLabels = { matrix: 'patchMatrix', source: 'patchSource' };
  return [
    { key: 'colors', ok: !!info.colors?.length, label: t('syncUtilities.cap.colors', { n: info.colors?.length || 0 }) },
    { key: 'phantom', ok: !!info.phantom, label: t('syncUtilities.cap.phantom') },
    { key: 'stereo', ok: !!info.stereo, label: t('syncUtilities.cap.stereo') },
    { key: 'dca', ok: info.dca > 0, label: t('syncUtilities.cap.dca', { n: info.dca ?? 0 }) },
    { key: 'sends', ok: info.sends > 0, label: t('syncUtilities.cap.sends', { n: info.sends ?? 0 }) },
    {
      key: 'patch',
      // a source switch is driven from the cabling Stagewire drew (Qu: Local / dSnake)
      ok: info.patch === 'matrix' || (info.patch === 'source' && !!info.sources?.length),
      label: t(`syncUtilities.cap.${patchLabels[info.patch] || 'patchNone'}`, { sources: (info.sources || []).join(', ') }),
    },
  ];
}

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function assignmentLabel(assignment) {
  const utility = store.utilities.find((u) => u.id === assignment.utility_id);
  const job = store.jobs.find((j) => j.id === assignment.job_id);
  const list = store.lists.find((l) => l.id === assignment.list_id);
  return [utility?.name, job?.title, list?.name].filter(Boolean).join(' · ') || assignment.id;
}

async function onJobChange(jobId) {
  selectedListId.value = null;
  await store.loadLists(jobId);
}

async function createUtility() {
  const name = newUtilityName.value.trim();
  if (!name) return;
  try {
    await store.register(name);
    registerOpen.value = false;
    newUtilityName.value = '';
  } catch (err) {
    $q.notify({ type: 'negative', message: err.message || t('syncUtilities.error') });
  }
}

function startRename(utility) {
  renameTarget.value = utility;
  renameName.value = utility.name;
  renameOpen.value = true;
}

async function saveRename() {
  const name = renameName.value.trim();
  if (!name || !renameTarget.value) return;
  try {
    await store.rename(renameTarget.value.id, name);
    renameOpen.value = false;
    renameTarget.value = null;
  } catch (err) {
    $q.notify({ type: 'negative', message: err.message || t('syncUtilities.error') });
  }
}

function openSettings(utility, tab = 'audio') {
  settingsTarget.value = utility;
  settingsDefaultTab.value = ['audio', 'video', 'lighting', 'ontime'].includes(tab) ? tab : 'audio';
  settingsOpen.value = true;
}


function confirmClearStale(utility) {
  $q.dialog({
    title: t('syncUtilities.clearStale'),
    message: t('syncUtilities.clearStaleConfirm', { name: utility.name }),
    cancel: true,
    persistent: true,
  }).onOk(async () => {
    try {
      await store.clearStale(utility.id);
      $q.notify({ type: 'positive', message: t('syncUtilities.clearStaleQueued') });
    } catch (err) {
      $q.notify({ type: 'negative', message: err.message || t('syncUtilities.error') });
    }
  });
}

// Restarting Link applies connection details it only reads at start-up. The button is disabled for
// an offline utility or a Link older than the restart message (the API answers 409 for both).
async function restartUtility(utility) {
  try {
    await store.restart(utility.id);
    $q.notify({ type: 'positive', message: t('syncUtilities.restartQueued', { name: utility.name }) });
  } catch (err) {
    $q.notify({ type: 'negative', message: err.response?.data?.detail || err.message || t('syncUtilities.error') });
  }
}

async function regenerate(utilityId) {
  try {
    await store.regenerate(utilityId);
  } catch (err) {
    $q.notify({ type: 'negative', message: err.message || t('syncUtilities.error') });
  }
}

function revoke(utility) {
  $q.dialog({
    title: t('syncUtilities.revoke'),
    message: t('syncUtilities.revokeConfirm', { name: utility.name }),
    cancel: true,
    persistent: true,
  }).onOk(async () => {
    try {
      await store.revoke(utility.id);
    } catch (err) {
      $q.notify({ type: 'negative', message: err.message || t('syncUtilities.error') });
    }
  });
}

async function send() {
  if (!selectedJobId.value || !selectedListId.value || !selectedUtilityId.value) return;
  sending.value = true;
  try {
    await store.push({
      utilityId: selectedUtilityId.value,
      jobId: selectedJobId.value,
      listId: selectedListId.value,
    });
    $q.notify({ type: 'positive', message: t('syncUtilities.sent') });
  } catch (err) {
    $q.notify({ type: 'negative', message: err.message || t('syncUtilities.error') });
  } finally {
    sending.value = false;
  }
}

async function copyValue(value, messageKey) {
  try {
    await navigator.clipboard.writeText(value || '');
    $q.notify({ type: 'positive', message: t(messageKey) });
  } catch {
    $q.notify({ type: 'negative', message: t('syncUtilities.copyFailed') });
  }
}

function copyToken() {
  copyValue(store.oneTimeToken || '', 'syncUtilities.copied');
}

onMounted(async () => {
  socket.connect();
  await Promise.all([store.load(), store.loadJobs()]);
  // Deep link from a channel list's Sync tab: open that utility's settings.
  const utilityId = route.query.utility;
  if (typeof utilityId === 'string') {
    const target = store.utilities.find((utility) => utility.id === utilityId);
    if (target) openSettings(target, typeof route.query.tab === "string" ? route.query.tab : "audio");
  }
});
</script>
