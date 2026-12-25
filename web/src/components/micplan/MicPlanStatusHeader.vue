<template>
  <div
    class="micplan-header row items-center q-gutter-sm q-pa-sm bg-surface sticky-header"
    data-testid="micplan-header"
  >
    <!-- Link / Ontime status. -->
    <EcStatusChip
      :icon="linkConnected ? 'link' : 'link_off'"
      :tone="linkConnected ? 'success' : 'neutral'"
      :data-testid="linkConnected ? 'micplan-link-online' : 'micplan-link-offline'"
    >
      {{ linkConnected ? t('micplan.statusLinkOnline') : t('micplan.statusLinkOffline') }}
    </EcStatusChip>
    <EcStatusChip
      :icon="ontimeActive ? 'graphic_eq' : 'pause'"
      :tone="ontimeActive ? 'info' : 'neutral'"
      data-testid="micplan-ontime-status"
    >
      <span v-if="ontimeActive && plan?.live?.in_plan">{{ plan.live.title }}</span>
      <span v-else-if="ontimeActive">{{ t('micplan.statusOntimePlaying') }}</span>
      <span v-else>{{ t('micplan.statusOntimeIdle') }}</span>
    </EcStatusChip>

    <q-space />

    <!-- Context actions: planning in Plan mode, review in Show mode. -->
    <q-btn
      v-if="mode === 'plan'"
      outline
      color="primary"
      no-caps
      dense
      icon="cloud_download"
      :label="t('micplan.fetch')"
      :disable="!canFetch"
      data-testid="micplan-header-fetch"
      @click="$emit('fetch')"
    />
    <q-btn
      v-if="mode === 'plan'"
      color="primary"
      no-caps
      dense
      icon="auto_fix_high"
      data-edit
      :label="t('micplan.suggest')"
      :disable="!canSuggest"
      data-testid="micplan-header-suggest"
      @click="$emit('suggest')"
    />
    <q-btn
      v-if="mode === 'show' && hasProposal"
      outline
      color="primary"
      no-caps
      dense
      icon="rate_review"
      :label="t('micplan.review')"
      data-testid="micplan-header-review"
      @click="$emit('review')"
    />

    <!-- Plan / Show switcher. -->
    <q-btn-toggle
      :model-value="mode"
      :options="[
        { label: t('micplan.modePlan'), value: 'plan' },
        { label: t('micplan.modeShow'), value: 'show' },
      ]"
      dense
      spread
      no-caps
      color="grey-3"
      text-color="dark"
      toggle-color="primary"
      :data-testid="mode === 'show' ? 'micplan-mode-show' : 'micplan-mode-plan'"
      @update:model-value="$emit('set-mode', $event)"
    />

    <!-- Live cue & assignment feed: what Ontime is running and who is on each mic right now. Hidden
         when live names are off so the toggle in the connection panel is the single source of truth. -->
    <!-- `plan` is a computed that resolves to null until the plan GET lands. Under a slow API the
         tab panel mounts first, so every dereference here must be null-safe: an unguarded
         `plan.live` used to throw during render and Vue dropped the whole micplan-panel. -->
    <div
      v-if="plan?.live && plan?.config?.live_names"
      class="row items-center q-gutter-sm q-px-sm q-pb-xs live-strip"
    >
      <div
        class="text-caption"
        data-testid="micplan-live"
      >
        <q-icon
          name="graphic_eq"
          size="xs"
          class="q-mr-xs"
        />
        <span v-if="plan.live.event_id && plan.live.in_plan">{{ t('micplan.nowPlaying', { title: plan.live.title }) }}</span>
        <span
          v-else-if="plan.live.event_id"
          class="text-warning"
        >{{ t('micplan.nowPlayingUnknown') }}</span>
        <span v-else>{{ t('micplan.nowIdle') }}</span>
      </div>
      <div
        v-if="plan.live.mics?.length"
        class="row items-center q-gutter-xs"
        data-testid="micplan-live-mics"
      >
        <span class="text-caption text-grey-7">{{ t('micplan.liveMicsNow') }}</span>
        <q-chip
          v-for="mic in plan.live.mics || []"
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
    </div>
  </div>
</template>

<script setup>
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import { computed, inject } from 'vue';
import { useI18n } from 'vue-i18n';

defineEmits(['set-mode', 'fetch', 'suggest', 'review']);

const { t } = useI18n();
const ctx = inject('micplan');
const plan = ctx.plan;
const mode = ctx.mode;

// Same null-safety as the template: the injected `plan` is null while the plan is loading, and
// a partially built plan can be missing `utilities` / `snapshot` too.
const linkConnected = computed(() =>
  plan.value?.utilities?.some((u) => u.id === plan.value.utility_id && u.connected) ?? false,
);
const ontimeActive = computed(() => !!plan.value?.live?.event_id);
const canFetch = computed(() => !!(plan.value?.utility_id && !ctx.busy.value));
const canSuggest = computed(() => !!(plan.value?.snapshot?.song_count && !ctx.busy.value));
const hasProposal = computed(() => !!plan.value?.proposal);
</script>

<style scoped>
.sticky-header {
  position: sticky;
  top: 0;
  z-index: 5;
  border-bottom: 1px solid rgba(128, 128, 128, 0.3);
  border-radius: 0;
}
.bg-surface {
  background: var(--q-dark, #fff);
}
:global(.body--light) .bg-surface {
  background: #fff;
}
:global(.body--dark) .bg-surface {
  background: #1d2529;
}
</style>
