<template>
  <section
    class="q-mb-md"
    data-testid="micplan-channels-section"
  >
    <div class="row items-center q-gutter-sm q-mb-xs">
      <div class="text-subtitle2">
        {{ t('micplan.mics') }}
      </div>
      <q-space />
      <q-toggle
        :model-value="hideUnticked"
        :label="t('micplan.channelsHideUnticked')"
        dense
        :data-testid="hideUnticked ? 'micplan-hide-unticked-on' : 'micplan-hide-unticked-off'"
        @update:model-value="$emit('update:hide-unticked', $event)"
      />
    </div>
    <div class="text-caption text-grey-7 q-mb-sm">
      {{ t('micplan.micsHint') }}
    </div>

    <div
      v-if="plan"
      class="mic-grid q-mb-md"
      role="group"
      :aria-label="t('micplan.mics')"
      data-testid="micplan-channels"
    >
      <div
        v-for="channel in visibleChannels"
        :key="channel.id"
        class="mic-cell"
      >
        <button
          type="button"
          :class="['mic-tile', { 'is-ticked': channel.applicable }]"
          :disabled="ctx.busy.value"
          :aria-pressed="channel.applicable ? 'true' : 'false'"
          :data-testid="`micplan-tick-${channel.number}`"
          @click="ctx.actions.setApplicable(channel, !channel.applicable)"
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
          <span
            class="mic-device"
            :data-testid="`micplan-device-${channel.number}`"
          >{{ sourceInfo[channel.id]?.device || ' ' }}</span>
          <span class="mic-names">{{ channel.performer_name || ' ' }}</span>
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
        <MicPreferenceFooter
          v-if="channel.applicable"
          :channel="channel"
          :pref="plan.config.mic_preferences?.[channel.id] || null"
          :people="plan.people"
          :disabled="ctx.busy.value"
          @change="(pref) => ctx.actions.saveMicPreference(channel.id, pref)"
        />
        <!-- Several people on this one mic, set by hand: a group that shares it. It only builds a
             proposal; nothing changes until it is accepted. -->
        <q-select
          v-if="channel.applicable"
          :model-value="peopleOn(channel)"
          :options="personOptions"
          multiple
          use-chips
          emit-value
          map-options
          outlined
          dense
          class="q-mt-xs mic-people"
          :disable="ctx.busy.value"
          :label="t('micplan.manualMic')"
          :data-testid="`micplan-manual-mic-${channel.number}`"
          @update:model-value="(keys) => ctx.actions.setMicPeople(channel, keys)"
        />
        <MicPresetFooter
          v-if="channel.applicable"
          :job-id="ctx.jobId"
          :list-id="ctx.listId"
          :channel="channel"
          @edit="ctx.actions.openEditor"
        />
        <!-- Who gives this mic to whom between songs (accepted plan only; derived by the API). -->
        <ul
          v-if="handoversByChannel[channel.id]?.length"
          class="mic-handovers"
          :aria-label="t('micplan.handoversTitle')"
          :data-testid="`micplan-handovers-${channel.number}`"
        >
          <li
            v-for="h in handoversByChannel[channel.id]"
            :key="h.event_id"
            :data-testid="`micplan-handover-${channel.number}-${h.event_id}`"
          >
            <span class="mic-handover-song">{{ h.title }}</span>
            {{ h.from }} → {{ h.to }}
          </li>
        </ul>
      </div>
    </div>

    <q-chip
      v-if="hideUnticked && hiddenCount"
      dense
      clickable
      icon="visibility"
      :label="t('micplan.channelsShowHidden', { n: hiddenCount })"
      data-testid="micplan-channels-show-hidden"
      @click="$emit('update:hide-unticked', false)"
    />
  </section>
</template>

<script setup>
import { computed, inject } from 'vue';
import { useI18n } from 'vue-i18n';
import MicPreferenceFooter from '@/components/MicPreferenceFooter.vue';
import MicPresetFooter from '@/components/MicPresetFooter.vue';

const props = defineProps({
  hideUnticked: { type: Boolean, default: false },
});
defineEmits(['update:hide-unticked']);

const { t } = useI18n();
const ctx = inject('micplan');
const plan = ctx.plan;
const sourceInfo = ctx.sourceInfo;

// The people who can be put on a mic by hand (anyone hidden from the plan is left out), and who is
// on a given mic now.
const personOptions = computed(() =>
  (plan.value?.people || []).filter((p) => !p.ignored).map((p) => ({ label: p.display, value: p.key })),
);
const peopleOn = (channel) =>
  (plan.value?.people || []).filter((p) => p.manual_channel_id === channel.id).map((p) => p.key);

const visibleChannels = computed(() => {
  const channels = plan.value?.channels || [];
  return props.hideUnticked ? channels.filter((c) => c.applicable) : channels;
});
// The API sends handovers as a flat list (whole show); group them per mic tile.
const handoversByChannel = computed(() => {
  const out = {};
  for (const h of plan.value?.handovers || []) {
    if (h.channel_id) (out[h.channel_id] ||= []).push(h);
  }
  return out;
});
const hiddenCount = computed(
  () => (plan.value?.channels || []).filter((c) => !c.applicable).length,
);
</script>

<style scoped>
.mic-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(132px, 1fr));
  gap: 6px;
}
.mic-cell {
  display: flex;
  flex-direction: column;
}
.mic-handovers {
  margin: 2px 0 0;
  padding: 0 4px;
  list-style: none;
  font-size: 0.72rem;
  line-height: 1.25;
  overflow-wrap: anywhere;
}
.mic-handover-song {
  opacity: 0.65;
  margin-right: 4px;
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
</style>
