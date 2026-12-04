<template>
  <q-card
    flat
    bordered
    data-testid="micplan-panel"
  >
    <q-card-section>
      <div class="text-subtitle2 q-mb-xs">
        {{ t('micplan.title') }}
      </div>
      <div class="text-caption text-grey-7 q-mb-md">
        {{ t('micplan.hint') }}
      </div>

      <q-banner
        v-if="store.errors[listId]"
        dense
        rounded
        class="bg-negative text-white q-mb-md"
        data-testid="micplan-error"
      >
        {{ store.errors[listId] }}
      </q-banner>

      <!-- The rundown changed in Ontime under a plan that was already accepted. -->
      <q-banner
        v-if="proposal?.reason === 'rundown'"
        dense
        rounded
        class="bg-warning text-dark q-mb-md"
        data-testid="micplan-rundown-changed"
      >
        {{ t('micplan.rundownChangedBanner') }}
        <template #action>
          <q-btn
            flat
            no-caps
            :label="t('micplan.review')"
            data-testid="micplan-rundown-changed-review"
            @click="reviewOpen = true"
          />
        </template>
      </q-banner>

      <!-- 1. Connection to Ontime through a Link utility ------------------------------------>
      <div class="text-subtitle2 q-mb-sm">
        {{ t('micplan.connection') }}
      </div>
      <div
        v-if="plan && !plan.utilities.length"
        class="text-caption text-grey-7 q-mb-sm"
        data-testid="micplan-no-utility"
      >
        {{ t('micplan.noUtility') }}
      </div>
      <!-- Say why nothing will happen instead of letting a fetch wait forever. -->
      <q-banner
        v-if="selectedUtility && !selectedUtility.supports_ontime"
        dense
        rounded
        class="bg-warning text-dark q-mb-sm"
        data-testid="micplan-utility-outdated"
      >
        {{ t('micplan.utilityOutdated') }}
      </q-banner>
      <q-banner
        v-else-if="selectedUtility && selectedUtility.outdated"
        dense
        rounded
        class="bg-warning text-dark q-mb-sm"
        data-testid="micplan-utility-old"
      >
        {{ t('micplan.utilityOld') }}
      </q-banner>
      <q-banner
        v-else-if="selectedUtility && !selectedUtility.connected"
        dense
        rounded
        class="bg-warning text-dark q-mb-sm"
        data-testid="micplan-utility-offline"
      >
        {{ t('micplan.utilityOffline') }}
      </q-banner>
      <div class="row q-col-gutter-sm items-center q-mb-sm">
        <div class="col-12 col-sm-6">
          <q-select
            v-model="form.utility_id"
            :options="utilityOptions"
            emit-value
            map-options
            outlined
            dense
            clearable
            :label="t('micplan.utility')"
            data-testid="micplan-utility"
            @popup-show="refresh"
          />
        </div>
        <div class="col-12 col-sm-6">
          <q-select
            v-model="form.rundown_id"
            :options="rundownOptions"
            emit-value
            map-options
            outlined
            dense
            :label="t('micplan.rundown')"
            data-testid="micplan-rundown"
            @popup-show="refreshRundowns"
          />
        </div>
        <div class="col-6">
          <q-input
            v-model="form.solist_field"
            outlined
            dense
            :label="t('micplan.solistField')"
            data-testid="micplan-solist-field"
          />
        </div>
        <div class="col-6">
          <q-input
            v-model="form.write_field"
            outlined
            dense
            :label="t('micplan.writeField')"
            data-testid="micplan-write-field"
          />
        </div>
        <div class="col-12">
          <q-input
            v-model="form.changes_field"
            outlined
            dense
            :label="t('micplan.changesField')"
            :hint="t('micplan.changesFieldHint')"
            data-testid="micplan-changes-field"
          />
        </div>
      </div>

      <!-- Live names: Link renames each mic after who is on it while Ontime runs the song. The
           switch saves at once (a kill switch should not wait for the Save button). -->
      <q-toggle
        v-model="form.live_names"
        :label="t('micplan.liveNames')"
        :disable="busy"
        class="q-mb-xs"
        data-testid="micplan-live-names"
        @update:model-value="saveLiveNames"
      />
      <div class="text-caption text-grey-7 q-mb-md">
        {{ t('micplan.liveNamesHint') }}
      </div>

      <!-- Roles: an Ontime field naming who plays an instrument, tied to that instrument's mic -->
      <div class="text-caption text-grey-7 q-mb-xs">
        {{ t('micplan.rolesHint') }}
      </div>
      <div
        v-for="(role, index) in form.roles"
        :key="index"
        class="row q-col-gutter-sm items-center q-mb-xs"
        :data-testid="`micplan-role-${index}`"
      >
        <div class="col-5">
          <q-input
            v-model="role.field"
            outlined
            dense
            :label="t('micplan.roleField')"
            :data-testid="`micplan-role-field-${index}`"
          />
        </div>
        <div class="col">
          <q-select
            v-model="role.channel_id"
            :options="channelOptions"
            emit-value
            map-options
            outlined
            dense
            clearable
            :label="t('micplan.roleChannel')"
            :data-testid="`micplan-role-channel-${index}`"
          />
        </div>
        <div class="col-auto">
          <q-btn
            flat
            round
            dense
            icon="close"
            :aria-label="t('micplan.removeRole')"
            @click="form.roles.splice(index, 1)"
          />
        </div>
      </div>
      <q-btn
        flat
        dense
        no-caps
        icon="add"
        :label="t('micplan.addRole')"
        data-testid="micplan-add-role"
        @click="form.roles.push({ field: '', channel_id: null })"
      />

      <div class="row q-gutter-sm q-mt-sm q-mb-md">
        <q-btn
          color="primary"
          no-caps
          icon="save"
          :label="t('micplan.save')"
          :disable="busy"
          data-testid="micplan-save"
          @click="saveConfig"
        />
        <q-btn
          outline
          color="primary"
          no-caps
          icon="cloud_download"
          :label="t('micplan.fetch')"
          :disable="busy || !form.utility_id"
          data-testid="micplan-fetch"
          @click="fetchRundown"
        />
      </div>

      <div
        v-if="plan && plan.config.live_names && plan.live"
        class="text-caption q-mb-xs"
        data-testid="micplan-live"
      >
        <q-icon
          name="graphic_eq"
          size="xs"
          class="q-mr-xs"
        />
        <span v-if="plan.live.event_id && plan.live.in_plan">
          {{ t('micplan.nowPlaying', { title: plan.live.title }) }}
        </span>
        <span
          v-else-if="plan.live.event_id"
          class="text-warning"
        >{{ t('micplan.nowPlayingUnknown') }}</span>
        <span v-else>{{ t('micplan.nowIdle') }}</span>
      </div>
      <!-- Who is on each mic right now: the same table Link puts on the console. -->
      <div
        v-if="plan && plan.config.live_names && plan.live && plan.live.mics.length"
        class="row items-center q-gutter-xs q-mb-sm"
        data-testid="micplan-live-mics"
      >
        <span class="text-caption text-grey-7">{{ t('micplan.liveMicsNow') }}</span>
        <q-chip
          v-for="mic in plan.live.mics"
          :key="mic.channel_id"
          dense
          color="primary"
          text-color="white"
          icon="mic"
          :data-testid="`micplan-live-mic-${mic.number}`"
        >
          {{ mic.label }} → {{ mic.name }}
        </q-chip>
      </div>

      <div
        v-if="plan"
        class="text-caption q-mb-md"
        data-testid="micplan-status"
      >
        <span v-if="plan.last_fetch.pending">
          {{ t('micplan.fetching') }}
          <span
            v-if="fetchStalled"
            class="text-warning"
            data-testid="micplan-fetch-stalled"
          >{{ t('micplan.fetchStalled') }}</span>
        </span>
        <span
          v-else-if="plan.last_fetch.ok === false && plan.last_fetch.code === 'rundown_missing'"
          class="text-negative"
          data-testid="micplan-rundown-missing"
        >{{ t('micplan.rundownMissing') }}</span>
        <span
          v-else-if="plan.last_fetch.ok === false"
          class="text-negative"
        >{{ t('micplan.fetchFailed') }}: {{ plan.last_fetch.error }}</span>
        <span v-else-if="plan.snapshot.song_count">
          {{ t('micplan.songsRead', { n: plan.snapshot.song_count }) }}
        </span>
        <span
          v-else
          class="text-grey-7"
        >{{ t('micplan.noRundown') }}</span>
        <div
          v-if="plan.snapshot.loaded === false"
          class="text-warning"
        >
          {{ t('micplan.notLoaded') }}
        </div>
        <div
          v-if="plan.snapshot.missing_fields?.length"
          class="text-warning"
        >
          {{ t('micplan.missingFields', { names: plan.snapshot.missing_fields.join(', ') }) }}
        </div>
      </div>

      <!-- 2. Which channels are microphones for this list ------------------------------------>
      <q-separator class="q-mb-md" />
      <div class="text-subtitle2 q-mb-xs">
        {{ t('micplan.mics') }}
      </div>
      <div class="text-caption text-grey-7 q-mb-sm">
        {{ t('micplan.micsHint') }}
      </div>
      <!-- One tile per channel, like the stereo-link tiles: tap to tick it as a shared mic. The tile is
           the whole control (a big touch target, no hover needed) and ticked ones are filled. -->
      <div
        v-if="plan"
        class="mic-grid q-mb-md"
        role="group"
        :aria-label="t('micplan.mics')"
        data-testid="micplan-channels"
      >
        <div
          v-for="channel in plan.channels"
          :key="channel.id"
          class="mic-cell"
        >
          <button
            type="button"
            :class="['mic-tile', { 'is-ticked': channel.applicable }]"
            :disabled="busy"
            :aria-pressed="channel.applicable ? 'true' : 'false'"
            :data-testid="`micplan-tick-${channel.number}`"
            @click="setApplicable(channel, !channel.applicable)"
          >
            <span class="mic-top">
              <q-icon
                :name="channel.applicable ? 'mic' : 'mic_off'"
                size="14px"
              />
              <span class="mic-num">{{ channel.number }}</span>
              <span
                class="mic-type"
                :data-testid="`micplan-type-${channel.number}`"
              >{{ sourceInfo[channel.id]?.type }}</span>
            </span>
            <span class="mic-label">{{ channel.label }}</span>
            <!-- What is plugged in (the source device), so every SM58 is easy to spot and tick. -->
            <span
              class="mic-device"
              :data-testid="`micplan-device-${channel.number}`"
            >{{ sourceInfo[channel.id]?.device || '\u00a0' }}</span>
            <span class="mic-names">{{ channel.performer_name || '\u00a0' }}</span>
            <q-tooltip
              :delay="400"
              anchor="top middle"
              self="bottom middle"
            >
              {{ channel.number }} · {{ channel.label }}
              <div
                v-if="sourceInfo[channel.id]?.device || sourceInfo[channel.id]?.type"
                class="text-caption"
              >
                {{ [sourceInfo[channel.id]?.device, sourceInfo[channel.id]?.type].filter(Boolean).join(' · ') }}
              </div>
              <div
                v-if="channel.performer_name"
                class="text-caption"
              >
                {{ channel.performer_name }}
              </div>
            </q-tooltip>
          </button>
          <!-- Soft preference: who should get this mic, or how good it is (only ticked mics are used) -->
          <MicPreferenceFooter
            v-if="channel.applicable"
            :channel="channel"
            :pref="plan.config.mic_preferences?.[channel.id] || null"
            :people="plan.people"
            :disabled="busy"
            @change="(pref) => saveMicPreference(channel.id, pref)"
          />
          <!-- Person presets: the baseline this mic returns to, kept with the mic it belongs to -->
          <MicPresetFooter
            v-if="channel.applicable"
            :job-id="jobId"
            :list-id="listId"
            :channel="channel"
            @edit="openEditor"
          />
        </div>
      </div>

      <!-- 3. People found in the rundown ----------------------------------------------------->
      <q-separator class="q-mb-md" />
      <div class="text-subtitle2 q-mb-xs">
        {{ t('micplan.people') }}
      </div>
      <div class="text-caption text-grey-7 q-mb-sm">
        {{ t('micplan.peopleHint') }}
      </div>
      <div
        v-if="plan && !plan.people.length"
        class="text-caption text-grey-7 q-mb-md"
      >
        {{ t('micplan.noPeople') }}
      </div>
      <!-- One card per person, in a grid like the stereo-link tiles: the name and what they sing,
           their own-mic picker and the hide toggle all in reach without scrolling a long list. -->
      <div
        v-else-if="plan"
        class="person-grid q-mb-md"
        data-testid="micplan-people"
      >
        <q-card
          v-for="person in plan.people"
          :key="person.key"
          flat
          bordered
          :class="['person-card', { 'is-ignored': person.ignored }]"
          :data-testid="`micplan-person-${person.key}`"
        >
          <div class="row items-start no-wrap">
            <div class="col ellipsis">
              <div :class="['person-name ellipsis', { 'text-strike': person.ignored }]">
                {{ person.display }}
              </div>
              <div class="text-caption text-grey-6 ellipsis">
                {{ t('micplan.songsCount', { n: person.songs }) }}
                <span v-if="person.accepted_channel_id">
                  · {{ channelLabel(person.accepted_channel_id) }}
                </span>
              </div>
            </div>
            <q-btn
              flat
              round
              dense
              :icon="person.ignored ? 'visibility_off' : 'visibility'"
              :aria-label="t('micplan.toggleIgnore')"
              :disable="busy"
              :data-testid="`micplan-ignore-${person.key}`"
              @click="toggleIgnore(person)"
            />
          </div>
          <q-select
            :model-value="person.pin_channel_id"
            :options="channelOptions"
            emit-value
            map-options
            outlined
            dense
            clearable
            class="q-mt-xs"
            :disable="busy || person.ignored"
            :label="t('micplan.pin')"
            :data-testid="`micplan-pin-${person.key}`"
            @update:model-value="(v) => setPin(person, v)"
          />
          <!-- Mic type: a mic is only shared between people of the same type (mic-need count) -->
          <q-select
            :model-value="plan.config.person_types?.[person.key] || 'handheld'"
            :options="micTypeOptions"
            emit-value
            map-options
            outlined
            dense
            class="q-mt-xs"
            :disable="busy || person.ignored"
            :label="t('micplan.need.typeLabel')"
            :data-testid="`micneed-type-select-${person.key}`"
            @update:model-value="(v) => setMicType(person, v)"
          />
          <!-- Person presets: the settings that follow this person from mic to mic -->
          <PersonPresetFooter
            v-if="!person.ignored"
            :job-id="jobId"
            :list-id="listId"
            :person="person"
            @edit="openEditor"
          />
        </q-card>
      </div>

      <!-- 3b. How many mics the show needs, with the rules for it ------------------------------>
      <q-separator class="q-mb-md" />
      <MicNeedCard
        class="q-mb-md"
        :plan="plan"
        :busy="busy"
        @save="saveNeed"
      />

      <!-- 4. The suggestion ------------------------------------------------------------------>
      <q-separator class="q-mb-md" />
      <div class="row items-center q-gutter-sm q-mb-sm">
        <q-btn
          color="primary"
          no-caps
          icon="auto_fix_high"
          :label="t('micplan.suggest')"
          :loading="busy"
          :disable="busy || !plan?.snapshot.song_count"
          data-testid="micplan-suggest"
          @click="suggest"
        />
        <q-btn
          v-if="proposal"
          color="positive"
          no-caps
          icon="rate_review"
          :label="t('micplan.review')"
          data-testid="micplan-review"
          @click="reviewOpen = true"
        />
        <span
          v-else-if="plan?.snapshot.song_count"
          class="text-caption text-grey-7"
          data-testid="micplan-uptodate"
        >{{ t('micplan.upToDate') }}</span>
      </div>
      <!-- A greyed-out button with no reason looks broken: say what it is waiting for. -->
      <div
        v-if="plan && !plan.snapshot.song_count"
        class="text-caption text-grey-7 q-mb-sm"
        data-testid="micplan-suggest-hint"
      >
        {{ t('micplan.suggestNeedsRundown') }}
      </div>

      <!-- 5. Outcome of the last Ontime write -------------------------------------------------->
      <div
        v-if="plan?.last_write"
        class="q-mt-md"
        data-testid="micplan-write"
      >
        <div class="text-subtitle2 q-mb-xs">
          {{ t('micplan.lastWrite') }}
          <q-badge
            :color="writeColor"
            :label="t(`micplan.write.${plan.last_write.status}`)"
            data-testid="micplan-write-status"
          />
        </div>
        <q-list
          v-if="plan.last_write.results?.length"
          dense
        >
          <q-item
            v-for="result in plan.last_write.results"
            :key="`${result.event_id}:${result.key}`"
          >
            <q-item-section>
              <q-item-label>
                {{ result.title || result.event_id }}
                <span
                  v-if="result.field === 'changes'"
                  class="text-caption text-grey-6"
                > · {{ plan.config.changes_field }}</span>
              </q-item-label>
            </q-item-section>
            <q-item-section side>
              <q-badge
                :color="result.status === 'written' ? 'positive' : 'warning'"
                :label="t(`micplan.result.${result.status}`)"
              />
            </q-item-section>
          </q-item>
        </q-list>
        <div
          v-if="plan.last_write.skipped_for_old_link"
          class="text-caption text-warning q-mt-xs"
          data-testid="micplan-skipped-old-link"
        >
          {{ t('micplan.skippedOldLink', { field: plan.config.changes_field }) }}
        </div>
        <q-btn
          v-if="canRetry"
          flat
          no-caps
          icon="refresh"
          :label="t('micplan.retryWrite')"
          :disable="busy"
          data-testid="micplan-retry-write"
          @click="retryWrite"
        />
      </div>
    </q-card-section>

    <!-- 6. Person presets: EQ / compressor that follow the singer from mic to mic --------------->
    <q-card-section class="q-pt-none">
      <MicPlanPresets
        :job-id="jobId"
        :list-id="listId"
        @edit="openEditor"
      />
      <!-- One editor for a person's preset, the common baseline and a mic's own baseline -->
      <PresetEditorDialog
        v-model="editor.open"
        :job-id="jobId"
        :list-id="listId"
        :kind="editor.kind"
        :key-name="editor.key"
        :title="editor.title"
        :reference-mic="referenceMic"
        :can-describe="!!selectedUtility?.connected && !busy"
      />
    </q-card-section>

    <!-- Review dialog: exactly what accepting would change, nothing applied before ----------->
    <q-dialog
      v-model="reviewOpen"
      :maximized="$q.screen.lt.sm"
    >
      <q-card
        v-if="proposal"
        style="min-width: 340px; width: 720px; max-width: 98vw"
        data-testid="micplan-dialog"
      >
        <q-card-section class="text-h6">
          {{ t('micplan.reviewTitle') }}
        </q-card-section>
        <q-card-section class="scroll q-pt-none">
          <q-banner
            v-if="!proposal.feasible"
            dense
            rounded
            class="bg-negative text-white q-mb-md"
            data-testid="micplan-infeasible"
          >
            {{ t('micplan.infeasible', { n: proposal.needed_mics ?? '?' }) }}
          </q-banner>
          <q-banner
            v-for="(warning, index) in proposal.warnings"
            :key="index"
            dense
            rounded
            class="bg-grey-3 text-dark q-mb-xs"
            data-testid="micplan-warning"
          >
            {{ warningText(warning) }}
          </q-banner>

          <div class="text-subtitle2 q-mt-md q-mb-xs">
            {{ t('micplan.assignments') }}
          </div>
          <q-list
            dense
            separator
            data-testid="micplan-assignments"
          >
            <q-item
              v-for="group in assignmentsByMic"
              :key="group.mic"
            >
              <q-item-section>
                <q-item-label>{{ group.mic }}</q-item-label>
                <q-item-label caption>
                  {{ group.people.join(', ') }}
                </q-item-label>
              </q-item-section>
            </q-item>
          </q-list>

          <div class="text-subtitle2 q-mt-md q-mb-xs">
            {{ t('micplan.channelChanges') }}
          </div>
          <div
            v-if="!proposal.channel_changes.length"
            class="text-caption text-grey-7"
          >
            {{ t('micplan.noChannelChanges') }}
          </div>
          <q-list
            dense
            separator
            data-testid="micplan-channel-changes"
          >
            <q-item
              v-for="change in proposal.channel_changes"
              :key="change.channel_id"
            >
              <q-item-section>
                <q-item-label>{{ change.number }} · {{ change.label }}</q-item-label>
                <q-item-label caption>
                  {{ change.performer_before || '—' }} → {{ change.performer_after || '—' }}
                </q-item-label>
              </q-item-section>
            </q-item>
          </q-list>

          <div class="text-subtitle2 q-mt-md q-mb-xs">
            {{ t('micplan.ontimeChanges') }}
          </div>
          <div
            v-if="!proposal.ontime_writes.length"
            class="text-caption text-grey-7"
          >
            {{ t('micplan.noOntimeChanges') }}
          </div>
          <q-list
            dense
            separator
            data-testid="micplan-songs"
          >
            <q-item
              v-for="song in changedSongs"
              :key="song.event_id"
            >
              <q-item-section>
                <q-item-label>{{ song.cue }} {{ song.title }}</q-item-label>
                <q-item-label caption>
                  {{ song.ljud_before || '—' }} → {{ song.ljud_after || '—' }}
                </q-item-label>
                <q-item-label
                  v-if="plan.config.changes_field && (song.changes_before || song.changes_after)"
                  caption
                  :data-testid="`micplan-song-changes-${song.event_id}`"
                >
                  {{ plan.config.changes_field }}: {{ song.changes_before || '—' }} →
                  {{ song.changes_after || '—' }}
                </q-item-label>
              </q-item-section>
            </q-item>
          </q-list>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            flat
            no-caps
            :label="t('micplan.close')"
            data-testid="micplan-close"
            @click="reviewOpen = false"
          />
          <q-btn
            flat
            no-caps
            color="negative"
            :label="t('micplan.decline')"
            :disable="busy"
            data-testid="micplan-decline"
            @click="decline"
          />
          <q-btn
            color="positive"
            no-caps
            :label="t('micplan.accept')"
            :disable="busy || !proposal.feasible"
            data-testid="micplan-accept"
            @click="accept"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </q-card>
</template>

<script setup>
import {
  computed,
  nextTick,
  onActivated,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch,
} from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useMicPlanStore } from '@/stores/micplan';
import MicNeedCard from '@/components/MicNeedCard.vue';
import MicPlanPresets from '@/components/MicPlanPresets.vue';
import MicPreferenceFooter from '@/components/MicPreferenceFooter.vue';
import MicPresetFooter from '@/components/MicPresetFooter.vue';
import PersonPresetFooter from '@/components/PersonPresetFooter.vue';
import PresetEditorDialog from '@/components/PresetEditorDialog.vue';
import { useGraphStore } from '@/stores/graph';

const props = defineProps({
  jobId: { type: String, required: true },
  listId: { type: String, required: true },
});

const { t, te } = useI18n();
const $q = useQuasar();
const store = useMicPlanStore();
const graph = useGraphStore();

const plan = computed(() => store.plans[props.listId] || null);
const proposal = computed(() => plan.value?.proposal || null);
const busy = computed(() => !!store.busy[props.listId]);
const reviewOpen = ref(false);

// The editable copy of the config. It is re-seeded whenever the server's copy changes (a
// co-editor saved, or this client did), so the form never drifts from the stored plan.
const form = reactive({
  utility_id: null,
  rundown_id: '',
  solist_field: 'Solist',
  write_field: 'Ljud',
  changes_field: 'Mikbyten',
  live_names: true,
  roles: [],
});
function seedForm() {
  if (!plan.value) return;
  form.utility_id = plan.value.utility_id;
  form.rundown_id = plan.value.rundown_id || '';
  form.solist_field = plan.value.config.solist_field;
  form.write_field = plan.value.config.write_field;
  form.changes_field = plan.value.config.changes_field ?? 'Mikbyten';
  form.live_names = plan.value.config.live_names !== false;
  form.roles = plan.value.config.roles.map((r) => ({ ...r }));
}
// The live-names switch saves by itself and must not drag other, still-unsaved form edits along
// (or wipe them when the server's copy comes back): while it saves, only the switch is re-seeded.
let keepFormEdits = false;
// Re-seed only when something THIS form edits changed on the server. Other saves (the person-presets
// controls below save their own block) bump updated_at too and must not wipe what is being typed.
const formSignature = computed(() => {
  const p = plan.value;
  if (!p) return '';
  const c = p.config;
  return JSON.stringify([
    p.utility_id,
    p.rundown_id,
    c.solist_field,
    c.write_field,
    c.changes_field,
    c.live_names,
    c.roles,
  ]);
});
watch(
  formSignature,
  () => {
    if (keepFormEdits) {
      form.live_names = plan.value.config.live_names !== false;
      return;
    }
    seedForm();
  },
);

// The preset editor, shared by every Edit button (a person, the common baseline, a mic's baseline).
const editor = reactive({ open: false, kind: 'person', key: '', title: '' });
function openEditor(kind, key, title) {
  Object.assign(editor, { open: true, kind, key, title });
}
// Any ticked mic will do to read the console's parameter ranges from.
const referenceMic = computed(() => plan.value?.channels.find((c) => c.applicable)?.id || null);

const selectedUtility = computed(
  () => plan.value?.utilities.find((u) => u.id === form.utility_id) || null,
);

// The plan is a server read model, so it only knows what it was last told. Re-read it whenever
// the answer could have changed without this component hearing about it: the tab being shown
// again (it is kept alive between visits), the utility list opening (Ontime may just have been
// enabled in another dialog) and any channel edit (ticks, names, a new channel). A plain reload
// never rewrites the form, so unsaved settings are not lost.
async function refresh() {
  try {
    await store.load(props.jobId, props.listId);
  } catch {
    /* the next trigger retries; the inline error covers explicit actions */
  }
}
onActivated(refresh);
// The rundown list comes from Ontime itself, so opening the picker asks Link for the current one
// (a rundown may have been added, renamed or replaced since the last read). The reply arrives
// over the plan's realtime events; a failed read still carries the list. Nothing to ask without a
// bound utility or while a read is already running.
async function refreshRundowns() {
  if (!plan.value?.utility_id || plan.value.last_fetch?.pending) return;
  try {
    await store.fetchRundown(props.jobId, props.listId);
  } catch {
    /* the inline status line reports it; the picker keeps its last list */
  }
}
const channelSignature = computed(() =>
  graph.devices
    .filter((d) => d.kind === 'channel')
    .map((d) =>
      [
        d.id,
        d.name,
        d.attributes?.channel_number,
        d.attributes?.performer_name,
        d.attributes?.mic_plan_applicable,
        (d.attributes?.mic_plan_names || []).join(','),
      ].join('|'),
    )
    .join(';'),
);
let channelTimer = null;
watch(channelSignature, () => {
  clearTimeout(channelTimer);
  channelTimer = setTimeout(refresh, 300);
});

// A fetch the utility never answers (offline, or a Link build without Ontime support) leaves the
// plan "pending" forever; after a few seconds say so rather than keep waiting silently.
const now = ref(Date.now());
const clock = setInterval(() => {
  now.value = Date.now();
}, 1000);
onBeforeUnmount(() => {
  clearInterval(clock);
  clearTimeout(channelTimer);
});
const fetchStalled = computed(() => {
  const last = plan.value?.last_fetch;
  return !!last?.pending && now.value - Date.parse(last.at) > 8000;
});

const utilityOptions = computed(() =>
  (plan.value?.utilities || []).map((u) => ({
    label: `${u.name} ${u.connected ? '●' : '○'}`,
    value: u.id,
  })),
);
const rundownOptions = computed(() => [
  { label: t('micplan.loadedRundown'), value: '' },
  ...(plan.value?.snapshot.rundowns || []).map((r) => ({ label: r.title || r.id, value: r.id })),
]);
const channelOptions = computed(() =>
  (plan.value?.channels || []).map((c) => ({ label: `${c.number} · ${c.label}`, value: c.id })),
);
// What each channel is and what is plugged into it, read live from the graph store (the same
// rule as the channel list: the linked source device, else the channel's own device, else its
// Stockwire product). The plan read model does not carry it, so edits show without a reload.
const sourceInfo = computed(() => {
  const byId = new Map(graph.devices.map((d) => [d.id, d]));
  const info = {};
  for (const channel of plan.value?.channels || []) {
    const node = byId.get(channel.id);
    if (!node) continue;
    const a = node.attributes || {};
    const kind = a.input_type;
    info[channel.id] = {
      type: kind ? (te(`channels.type.${kind}`) ? t(`channels.type.${kind}`) : String(kind)) : '',
      device: byId.get(a.source_device_id)?.name || a.device || node.stockwire_product_name || '',
    };
  }
  return info;
});
const channelLabel = (id) => plan.value?.channels.find((c) => c.id === id)?.label || '';

function configBody(overrides = {}) {
  return {
    utility_id: form.utility_id || null,
    rundown_id: form.rundown_id || '',
    solist_field: form.solist_field.trim() || 'Solist',
    write_field: form.write_field.trim() || 'Ljud',
    changes_field: form.changes_field.trim(),
    live_names: form.live_names,
    roles: form.roles
      .filter((r) => r.field.trim())
      .map((r) => ({ field: r.field.trim(), channel_id: r.channel_id || null })),
    ignored: plan.value?.config.ignored || [],
    ...overrides,
  };
}

function failed(err) {
  // The store already shows the server's message inline; the toast covers the dialog case.
  $q.notify({ type: 'negative', message: store.errors[props.listId] || err.message });
}
async function run(fn) {
  try {
    await fn();
  } catch (err) {
    failed(err);
  }
}

const saveConfig = () =>
  run(async () => {
    await store.saveConfig(props.jobId, props.listId, configBody());
    seedForm();
  });
const saveLiveNames = () =>
  run(async () => {
    // Send the STORED config with only the switch changed, not the form: a half-typed field name
    // would otherwise be saved with it (and a changed field name re-parses the whole rundown).
    const stored = plan.value.config;
    keepFormEdits = true;
    try {
      await store.saveConfig(props.jobId, props.listId, {
        utility_id: plan.value.utility_id || null,
        rundown_id: plan.value.rundown_id || '',
        solist_field: stored.solist_field,
        write_field: stored.write_field,
        changes_field: stored.changes_field ?? '',
        roles: stored.roles.map((r) => ({ field: r.field, channel_id: r.channel_id || null })),
        ignored: stored.ignored || [],
        live_names: form.live_names,
      });
      await nextTick(); // let the watcher above see the new copy before edits are re-seeded again
    } finally {
      keepFormEdits = false;
    }
  });
// A mic's soft preference (null clears it). Like the live-names switch this sends the STORED config
// with only the preferences changed, never the form: a half-typed field name must not be saved with
// it, and the server replaces the whole preference map, so it is built from the current one.
const saveMicPreference = (channelId, pref) =>
  run(async () => {
    const stored = plan.value.config;
    const next = { ...(stored.mic_preferences || {}) };
    if (pref && (pref.person_key || pref.priority)) next[channelId] = pref;
    else delete next[channelId];
    keepFormEdits = true;
    try {
      await store.saveConfig(props.jobId, props.listId, {
        utility_id: plan.value.utility_id || null,
        rundown_id: plan.value.rundown_id || '',
        solist_field: stored.solist_field,
        write_field: stored.write_field,
        changes_field: stored.changes_field ?? '',
        roles: stored.roles.map((r) => ({ field: r.field, channel_id: r.channel_id || null })),
        ignored: stored.ignored || [],
        live_names: stored.live_names,
        mic_preferences: next,
      });
      await nextTick();
    } finally {
      keepFormEdits = false;
    }
  });
// The mic-need rules and person types. Like the preferences this sends the STORED connection
// settings with only the new block added (never the form), and the server keeps whatever block is
// omitted, so saving rules never wipes the preferences or person types and vice versa.
const saveNeed = (extra) =>
  run(async () => {
    const stored = plan.value.config;
    keepFormEdits = true;
    try {
      await store.saveConfig(props.jobId, props.listId, {
        utility_id: plan.value.utility_id || null,
        rundown_id: plan.value.rundown_id || '',
        solist_field: stored.solist_field,
        write_field: stored.write_field,
        changes_field: stored.changes_field ?? '',
        roles: stored.roles.map((r) => ({ field: r.field, channel_id: r.channel_id || null })),
        ignored: stored.ignored || [],
        live_names: stored.live_names,
        ...extra,
      });
      await nextTick();
    } finally {
      keepFormEdits = false;
    }
  });
const micTypeOptions = ['handheld', 'headset', 'lavalier', 'instrument'].map((value) => ({
  value,
  label: t(`micplan.need.types.${value}`),
}));
const setMicType = (person, value) =>
  saveNeed({ person_types: { ...(plan.value.config.person_types || {}), [person.key]: value } });
const fetchRundown = () =>
  run(async () => {
    await store.saveConfig(props.jobId, props.listId, configBody());
    await store.fetchRundown(props.jobId, props.listId);
  });
// Pressing Suggest must visibly do something. A suggestion is also built automatically whenever a
// rundown arrives, so the result may equal what is already pending: open it for review when there
// is one, and say so when there is nothing to change, instead of leaving the screen as it was.
const suggest = () =>
  run(async () => {
    await store.suggest(props.jobId, props.listId);
    if (proposal.value) reviewOpen.value = true;
    else $q.notify({ type: 'info', message: t('micplan.upToDate') });
  });
const retryWrite = () => run(() => store.retryWrite(props.jobId, props.listId));

// Anything that changes the inputs of the plan (ticks, pins, ignored names) recomputes the
// suggestion straight away: a stale suggestion could otherwise be accepted for a mic that was
// just unticked. Recomputing writes nothing but the plan row.
async function refreshSuggestion() {
  if (plan.value?.snapshot.song_count) await store.suggest(props.jobId, props.listId);
  else await store.load(props.jobId, props.listId);
}

const setApplicable = (channel, value) =>
  run(async () => {
    await graph.updateDevice(props.jobId, channel.id, {
      attributes: { mic_plan_applicable: !!value },
    });
    await refreshSuggestion();
  });

// A pin is a hand-typed name on the channel (the Performer field), so it is a plain channel edit
// the user triggers themselves - not something the plan applies. The plan's own names stay put.
function performerWith(channel, manual) {
  return [...manual, ...channel.plan_names].join(', ');
}
const setPin = (person, channelId) =>
  run(async () => {
    for (const channel of plan.value.channels) {
      // Same identity as the server's person_key: trimmed, inner spaces collapsed, case-folded.
      const without = channel.manual_names.filter(
        (n) => n.trim().replace(/\s+/g, ' ').toLowerCase() !== person.key,
      );
      const hadIt = without.length !== channel.manual_names.length;
      const target = channel.id === channelId;
      if (!hadIt && !target) continue;
      const manual = target && !hadIt ? [...without, person.display] : without;
      await graph.updateDevice(props.jobId, channel.id, {
        attributes: { performer_name: performerWith(channel, manual) || null },
      });
    }
    await refreshSuggestion();
  });

const toggleIgnore = (person) =>
  run(async () => {
    const ignored = new Set(plan.value.config.ignored);
    if (person.ignored) ignored.delete(person.key);
    else ignored.add(person.key);
    await store.saveConfig(props.jobId, props.listId, configBody({ ignored: [...ignored] }));
  });

const accept = () =>
  run(async () => {
    await store.accept(props.jobId, props.listId, proposal.value.id);
    reviewOpen.value = false;
    $q.notify({ type: 'positive', message: t('micplan.accepted') });
  });
const decline = () =>
  run(async () => {
    await store.decline(props.jobId, props.listId, proposal.value.id);
    reviewOpen.value = false;
  });

const assignmentsByMic = computed(() => {
  const groups = new Map();
  for (const a of proposal.value?.assignments || []) {
    if (!groups.has(a.mic)) groups.set(a.mic, []);
    groups.get(a.mic).push(a.person);
  }
  return [...groups].map(([mic, people]) => ({ mic, people }));
});
const changedSongs = computed(() =>
  (proposal.value?.songs || []).filter((s) =>
    proposal.value.ontime_writes.some((w) => w.event_id === s.event_id),
  ),
);

function warningText(warning) {
  const d = warning.detail || {};
  return t(`micplan.warning.${warning.kind}`, {
    persons: (d.persons || []).join(', '),
    mic: d.mic || '',
    from: d.from || '',
    to: d.to || '',
    n: d.needed_mics ?? '?',
  });
}

const writeColor = computed(
  () =>
    ({ done: 'positive', failed: 'negative', pending: 'info', queued: 'warning' })[
      plan.value?.last_write?.status
    ] || 'grey',
);
// Retry is offered when nothing has answered yet (queued / failed) or when a finished write left
// songs unwritten (edited in Ontime meanwhile, rundown not loaded, ...).
const canRetry = computed(() => {
  const last = plan.value?.last_write;
  if (!last) return false;
  if (last.status === 'queued' || last.status === 'failed') return true;
  return last.status === 'done' && (last.results || []).some((r) => r.status !== 'written');
});

onMounted(async () => {
  try {
    await store.load(props.jobId, props.listId);
    seedForm();
  } catch (err) {
    failed(err);
  }
});
watch(
  () => props.listId,
  async () => {
    try {
      await store.load(props.jobId, props.listId);
      seedForm();
    } catch (err) {
      failed(err);
    }
  },
);
</script>

<style scoped>
/* Tile and card grids, the same idea as the stereo-link tiles in the console panel. */
.mic-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(132px, 1fr));
  gap: 6px;
}
.mic-cell {
  display: flex;
  flex-direction: column;
}
.mic-cell > .mic-tile {
  flex: 1;
}
.mic-cell > .mic-tile:not(:last-child) {
  border-bottom-left-radius: 0;
  border-bottom-right-radius: 0;
}
.mic-tile {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 2px;
  min-height: 64px;
  padding: 6px 9px;
  border: 1px solid rgba(128, 128, 128, 0.4);
  border-radius: 6px;
  background: rgba(128, 128, 128, 0.07);
  color: inherit;
  font: inherit;
  line-height: 1.15;
  text-align: left;
  cursor: pointer;
}
.mic-tile:focus-visible {
  outline: 2px solid var(--q-primary);
  outline-offset: 1px;
}
.mic-tile:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}
.mic-tile.is-ticked {
  background: var(--q-primary);
  border-color: var(--q-primary);
  color: #fff;
}
.mic-top {
  display: flex;
  align-items: center;
  gap: 4px;
}
.mic-num {
  font-size: 1.1rem;
  font-weight: 700;
}
.mic-type {
  margin-left: auto;
  font-size: 0.68rem;
  opacity: 0.8;
  text-transform: uppercase;
  letter-spacing: 0.02em;
}
.mic-device {
  display: block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.8rem;
  font-weight: 600;
}
.mic-label,
.mic-names {
  display: block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mic-label {
  font-size: 0.85rem;
}
.mic-names {
  font-size: 0.72rem;
  opacity: 0.85;
}

.person-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 8px;
}
.person-card {
  padding: 8px 10px;
}
.person-card.is-ignored {
  opacity: 0.6;
}
.person-name {
  font-weight: 600;
}
</style>
