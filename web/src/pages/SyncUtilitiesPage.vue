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
      <div class="col-12 col-sm-auto row justify-end q-gutter-sm q-mt-sm q-sm-mt-none">
        <q-btn
          color="primary"
          icon="add"
          :label="t('syncUtilities.register')"
          data-testid="sync-register"
          @click="registerOpen = true"
        />
      </div>
    </div>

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
                  <span v-if="utility.settings_revision > utility.settings_acked_revision">
                    · {{ t('syncUtilities.settingsPending') }}
                  </span>
                </q-item-label>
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
                        v-close-popup
                        clickable
                        :data-testid="`sync-rename-${utility.id}`"
                        @click="startRename(utility)"
                      >
                        <q-item-section>{{ t('syncUtilities.rename') }}</q-item-section>
                      </q-item>
                      <q-item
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
                        :data-testid="`sync-settings-${utility.id}`"
                        @click="openSettings(utility)"
                      >
                        <q-item-section>{{ t('syncUtilities.settings') }}</q-item-section>
                      </q-item>
                      <q-item
                        v-close-popup
                        clickable
                        :data-testid="`sync-regenerate-${utility.id}`"
                        @click="regenerate(utility.id)"
                      >
                        <q-item-section>{{ t('syncUtilities.regenerate') }}</q-item-section>
                      </q-item>
                      <q-item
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
          <q-card-section>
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
      <q-card-section>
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
                  flat
                  dense
                  color="positive"
                  icon="check"
                  :label="t('syncUtilities.videoApprove')"
                  :data-testid="`video-proposal-approve-${proposal.id}`"
                  @click="resolveProposal(proposal, true)"
                />
                <q-btn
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
          <q-btn
            color="primary"
            :label="t('syncUtilities.create')"
            :disable="!newUtilityName.trim()"
            data-testid="sync-create"
            @click="createUtility"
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
          <q-btn
            color="primary"
            :label="t('syncUtilities.save')"
            :disable="!renameName.trim()"
            data-testid="sync-save-rename"
            @click="saveRename"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="settingsOpen">
      <q-card style="min-width: 360px; max-width: 95vw">
        <q-card-section class="text-h6">
          {{ t('syncUtilities.settings') }} · {{ settingsTarget?.name }}
        </q-card-section>
        <q-card-section>
          <div class="text-caption text-grey-7 q-mb-sm">
            {{ t('syncUtilities.settingsHint') }}
          </div>
          <q-option-group
            v-model="settingsForm.domains"
            :options="domainOptions"
            type="checkbox"
            inline
            data-testid="sync-settings-domains"
          />
          <q-tabs
            v-model="settingsTab"
            dense
            align="justify"
            active-color="primary"
            indicator-color="primary"
            no-caps
            class="q-mb-sm"
            data-testid="sync-settings-tabs"
          >
            <q-tab
              name="audio"
              :label="t('syncUtilities.domainAudio')"
              data-testid="sync-settings-tab-audio"
            />
            <q-tab
              name="video"
              :label="t('syncUtilities.domainVideo')"
              data-testid="sync-settings-tab-video"
            />
            <q-tab
              name="lighting"
              :label="t('syncUtilities.domainLighting')"
              data-testid="sync-settings-tab-lighting"
            />
          </q-tabs>
          <q-tab-panels
            v-model="settingsTab"
            animated
            class="bg-transparent"
          >
            <q-tab-panel
              name="audio"
              class="q-pa-none"
            >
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
                :hint="utilityHasPassword(settingsTarget) ? t('syncUtilities.passwordKeep') : ''"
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
            </q-tab-panel>
            <q-tab-panel
              name="video"
              class="q-pa-none"
            >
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
                :hint="utilityHasVideoToken(settingsTarget) ? t('syncUtilities.videoTokenKeep') : ''"
                data-testid="sync-settings-video-token"
              />
              <div class="text-caption text-grey-7 q-mt-sm">
                {{ t('syncUtilities.videoSettingsHint') }}
              </div>
            </q-tab-panel>
            <q-tab-panel
              name="lighting"
              class="q-pa-none"
            >
              <div class="text-caption text-grey-7">
                {{ t('syncUtilities.lightingSoon') }}
              </div>
            </q-tab-panel>
          </q-tab-panels>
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
  </q-page>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useRoute } from 'vue-router';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';
import { useSyncUtilitiesSocket } from '@/composables/useSyncUtilitiesSocket';
import { api } from '@/boot/api';

const { t } = useI18n({ useScope: 'global' });
const $q = useQuasar();
const route = useRoute();
const store = useSyncUtilitiesStore();

const registerOpen = ref(false);
const renameOpen = ref(false);
const newUtilityName = ref('');
const renameTarget = ref(null);
const renameName = ref('');
const settingsOpen = ref(false);
const settingsTarget = ref(null);
const settingsForm = ref({
  ms_base_url: '',
  ms_api_user: '',
  ms_api_password: '',
  sync_48v: false,
  sync_dca: false,
  sync_patch: false,
  sync_buses: true,
  sync_sends: false,
  routing_prefix: "dSnake",
  routing_local_offset: 40,
  domains: ['audio'],
  video_base_url: '',
  video_token: '',
  extra: '',
});
const settingsTab = ref('audio');
const domainOptions = [
  { label: t('syncUtilities.domainAudio'), value: 'audio' },
  { label: t('syncUtilities.domainVideo'), value: 'video' },
  { label: t('syncUtilities.domainLighting'), value: 'lighting', disable: true },
];
const settingsSaving = ref(false);
const settingsVideoDeviceId = ref(null);
const settingsAtemHost = ref('');
const settingsAtemModel = ref('');
const settingsDiscoveryResults = ref([]);
const settingsDiscovering = ref(false);
const settingsRequestId = ref(null);
const videoDeviceOptions = computed(() =>
  store.videoSetupDevices.map((device) => ({ label: device.label, value: device.value }))
);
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

function onSyncEvent(event) {
  store.applyEvent(event);
  if (
    event.type === 'video.discovery.result' &&
    event.payload?.request_id === settingsRequestId.value
  ) {
    settingsDiscoveryResults.value = event.payload.devices || [];
    settingsDiscovering.value = false;
  }
}

const socket = useSyncUtilitiesSocket(onSyncEvent, (state) => {
  socketState.value = state;
});

// Show the exact URL the utility needs; it follows the same host/path as the
// browser's API connection, so it works on localhost, a LAN IP and production WSS.
const utilityWsUrl = computed(() => {
  const base = (api.defaults.baseURL || '').replace(/^http/, 'ws');
  return `${base}/ws/sync-utilities`;
});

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

function openSettings(utility, tab = "audio") {
  settingsTarget.value = utility;
  settingsVideoDeviceId.value = null;
  settingsAtemHost.value = '';
  settingsAtemModel.value = '';
  settingsDiscoveryResults.value = [];
  settingsRequestId.value = null;
  store.loadVideoSetupDevices(utility.id).then(() => {
    if (videoDeviceOptions.value.length) onVideoDeviceChange(videoDeviceOptions.value[0].value);
  });
  settingsForm.value = {
    ms_base_url: utility.ms_base_url || '',
    ms_api_user: utility.has_api_password ? 'admin' : '',
    ms_api_password: '',
    sync_48v: !!utility.settings?.sync_48v,
    sync_dca: !!utility.settings?.sync_dca,
    sync_patch: !!utility.settings?.sync_patch,
    sync_buses: utility.settings?.sync_buses !== false,
    sync_sends: !!utility.settings?.sync_sends,
    routing_prefix: utility.settings?.routing_prefix || "dSnake",
    routing_local_offset: Number(utility.settings?.routing_local_offset ?? 40),
    domains: utility.settings?.domains || ['audio'],
    video_base_url: utility.settings?.video_base_url || '',
    video_token: '',
    extra: '',
  };
  settingsTab.value = ['audio', 'video', 'lighting'].includes(tab) ? tab : 'audio';
  settingsOpen.value = true;
}

function utilityHasPassword(utility) {
  return !!utility?.has_api_password;
}

function utilityHasVideoToken(utility) {
  return !!utility?.video_has_token;
}

function onVideoDeviceChange(id) {
  const device = store.videoSetupDevices.find((item) => item.value === id);
  settingsAtemHost.value = device?.host || '';
  settingsAtemModel.value = device?.model || '';
}

async function runVideoDiscovery() {
  if (!settingsTarget.value) return;
  settingsDiscovering.value = true;
  settingsDiscoveryResults.value = [];
  try {
    const { data } = await api.post('/sync/video/discover', {
      utility_id: settingsTarget.value.id,
      kind: 'atem',
    });
    settingsRequestId.value = data.request_id;
    const { data: stored } = await api.get('/sync/video/discovery', {
      params: { utility_id: settingsTarget.value.id, kind: 'atem' },
    });
    settingsDiscoveryResults.value = stored;
    setTimeout(() => { settingsDiscovering.value = false; }, 8000);
  } catch (err) {
    settingsDiscovering.value = false;
    $q.notify({ type: 'negative', message: err.message || t('syncUtilities.error') });
  }
}

function chooseDiscovery(device) {
  settingsAtemHost.value = device.payload?.ip || device.identifier;
  settingsAtemModel.value = device.payload?.model || device.payload?.hostname || '';
}

async function saveSettings() {
  if (!settingsTarget.value) return;
  let extra = {};
  try {
    extra = JSON.parse(settingsForm.value.extra || '{}');
    if (extra === null || typeof extra !== 'object' || Array.isArray(extra)) {
      throw new Error('object required');
    }
  } catch {
    $q.notify({ type: 'negative', message: t('syncUtilities.invalidJson') });
    return;
  }
  settingsSaving.value = true;
  try {
    await store.updateSettings(settingsTarget.value.id, {
      ms_base_url: settingsForm.value.ms_base_url,
      ms_api_user: settingsForm.value.ms_api_user,
      ms_api_password: settingsForm.value.ms_api_password,
      domains: settingsForm.value.domains,
      video_base_url: settingsForm.value.video_base_url,
      video_token: settingsForm.value.video_token,
      extra: {
        ...extra,
        sync_48v: settingsForm.value.sync_48v,
        sync_dca: settingsForm.value.sync_dca,
        sync_patch: settingsForm.value.sync_patch,
        sync_buses: settingsForm.value.sync_buses,
        routing_prefix: settingsForm.value.routing_prefix,
        routing_local_offset: settingsForm.value.routing_local_offset,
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
    settingsOpen.value = false;
  } catch (err) {
    $q.notify({ type: 'negative', message: err.message || t('syncUtilities.error') });
  } finally {
    settingsSaving.value = false;
  }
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
