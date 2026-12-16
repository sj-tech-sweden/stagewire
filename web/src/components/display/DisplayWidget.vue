<template>
  <div
    class="display-widget"
    :class="[`span-${span}`, { 'is-follow': type === 'mic_plan' && follow }]"
    :data-testid="`display-widget-${type}`"
  >
    <div class="display-widget-title">
      {{ t(`display.widgets.${type}`) }}
    </div>

    <template v-if="type === 'ontime_clock'">
      <div
        v-if="live && live.current_ms != null"
        class="display-clock"
        data-testid="display-clock"
      >
        {{ clockText }}
      </div>
      <div
        v-else
        class="display-widget-empty"
      >
        {{ t('display.live.noTimer') }}
      </div>
      <div
        v-if="live"
        class="display-clock-meta"
      >
        <span>{{ t(`display.live.playback.${live.playback}`) }}</span>
        <span v-if="live.event_title">· {{ live.event_title }}</span>
      </div>
    </template>

    <template v-else-if="type === 'mic_plan'">
      <div
        v-if="planRows.length"
        ref="planEl"
        class="display-mp"
        data-testid="display-mic-plan"
      >
        <div
          v-for="row in planRows"
          :key="row.event_id"
          class="display-mp-row"
          :class="{ 'is-current': row.current, 'is-next': row.next }"
          data-testid="display-mp-row"
        >
          <div class="display-mp-head">
            <span class="display-board-number">{{ row.cue }}</span>
            <span class="display-run-title">{{ row.title }}</span>
            <span
              v-if="row.current"
              class="display-mp-badge is-now"
              data-testid="display-mp-now"
            >{{ t('display.live.nowBadge') }}</span>
            <span
              v-else-if="row.next"
              class="display-mp-badge is-next"
              data-testid="display-mp-next"
            >{{ t('display.live.nextBadge') }}</span>
          </div>
          <div class="display-mp-mics">
            {{ row.mics || t('display.live.noMics') }}
          </div>
          <div
            v-for="field in row.fields"
            :key="field.key"
            class="display-custom-row"
          >
            <span class="display-board-performer">{{ field.label }}</span>
            <span class="display-custom-value">{{ field.value || '—' }}</span>
          </div>
        </div>
      </div>
      <div
        v-else
        class="display-widget-empty"
      >
        {{ props.live?.link?.outdated ? t('display.live.micPlanNeedsLink') : t('display.live.noSongs') }}
      </div>
    </template>

    <template v-else-if="type === 'changeover'">
      <div
        v-if="live?.next"
        class="display-changeover"
        data-testid="display-changeover"
      >
        <div class="display-changeover-next">
          {{ t('display.live.changeoverNext') }}: <strong>{{ live.next.title }}</strong>
        </div>
        <div
          v-if="live.people_in?.length"
          class="display-changeover-in"
        >
          {{ t('display.live.joining') }}:
          {{ live.people_in.map((p) => `${p.person} (${p.mic})`).join(', ') }}
        </div>
        <div
          v-if="live.people_out?.length"
          class="display-changeover-out"
        >
          {{ t('display.live.leaving') }}:
          {{ live.people_out.map((p) => `${p.person} (${p.mic})`).join(', ') }}
        </div>
        <div
          v-for="swap in live.mic_changes || []"
          :key="swap.person"
          class="display-changeover-swap"
        >
          {{ t('display.live.micSwap') }}: {{ swap.person }} {{ swap.from }} → {{ swap.to }}
        </div>
        <div
          v-for="swap in live.handovers || []"
          :key="`handover-${swap.mic}`"
          class="display-changeover-handover"
          data-testid="display-changeover-handover"
        >
          {{ t('display.live.handover') }}: {{ swap.mic }} {{ swap.from }} → {{ swap.to }}
        </div>
        <div
          v-if="!hasChangeoverChanges"
          class="display-widget-empty"
        >
          {{ t('display.live.noChanges') }}
        </div>
      </div>
      <div
        v-else
        class="display-widget-empty"
      >
        {{ t('display.live.noNextBlock') }}
      </div>
    </template>

    <template v-else-if="type === 'ontime_rundown'">
      <div
        v-if="live?.items?.length"
        class="display-run"
        data-testid="display-run"
      >
        <div
          v-for="item in live.items"
          :key="item.event_id"
          class="display-run-row"
          :class="{ 'is-current': item.current }"
          data-testid="display-run-row"
        >
          <span class="display-board-number">{{ item.cue }}</span>
          <span class="display-run-title">{{ item.title }}</span>
        </div>
      </div>
      <div
        v-else
        class="display-widget-empty"
      >
        {{ t('display.live.noRundown') }}
      </div>
    </template>

    <template v-else-if="type === 'custom_fields'">
      <div
        v-for="field in customFields"
        :key="field.key"
        class="display-custom-row"
      >
        <span class="display-board-performer">{{ field.key }}</span>
        <span class="display-custom-value">{{ field.value || '—' }}</span>
      </div>
      <div
        v-if="!customFields.length"
        class="display-widget-empty"
      >
        {{ t('display.live.noCustom') }}
      </div>
    </template>

    <template v-else-if="type === 'link_health'">
      <div
        v-if="live"
        class="display-link"
        data-testid="display-link-health"
      >
        <div :class="live.connected ? 'text-positive' : 'text-negative'">
          {{ live.connected ? t('display.live.linkOnline') : t('display.live.linkOffline') }}
        </div>
        <div
          v-if="live.outdated"
          class="text-warning"
        >
          {{ t('display.live.linkOutdated') }}
        </div>
        <div class="display-widget-empty">
          {{ live.name }} · {{ live.version || '—' }}
        </div>
      </div>
      <div
        v-else
        class="display-widget-empty"
      >
        {{ t('display.live.noLink') }}
      </div>
    </template>

    <template v-else-if="type === 'freeshow_context'">
      <div
        v-if="live"
        class="display-fs"
        data-testid="display-freeshow"
      >
        <div
          v-if="live.cleared"
          class="display-fs-clear"
        >
          {{ t('display.live.outputClear') }}
        </div>
        <template v-else>
          <div class="display-fs-group">
            {{ live.show_name ? `${live.show_name} · ` : '' }}{{ live.group || '—' }}
          </div>
          <div class="display-fs-text">
            {{ live.slide_text || t('display.live.outputNoText') }}
          </div>
        </template>
      </div>
      <div
        v-else
        class="display-widget-empty"
      >
        {{ t('display.live.noFreeShow') }}
      </div>
    </template>

    <template v-else-if="type === 'line_check'">
      <div
        v-if="live?.checks"
        class="display-lc-summary"
        data-testid="display-lc-summary"
      >
        {{ t('display.live.lineCheckHeard', { heard: lineCheckRows.filter((r) => r.heard).length, total: lineCheckRows.filter((r) => r.heard !== null).length }) }}
      </div>
      <div
        v-for="row in lineCheckRows"
        :key="row.number"
        class="display-lc-row"
        data-testid="display-line-check-row"
      >
        <span class="display-board-number">{{ row.number }}</span>
        <span class="display-board-performer">
          {{ row.label }}
          <!-- near full scale in the last few seconds (issue #347): turn the gain down -->
          <span
            v-if="row.clip"
            class="display-clip"
            data-testid="display-clip"
          >{{ t('display.live.clip') }}</span>
        </span>
        <DisplayMeter v-bind="row.meter" />
        <span
          class="display-lc-cell"
          :class="row.mixerSignal ? 'is-lit' : ''"
          data-testid="display-lc-mixer"
        >{{ t('display.live.mixerShort') }}</span>
        <span
          class="display-lc-cell"
          :class="row.shureSignal ? 'is-lit' : ''"
          data-testid="display-lc-shure"
        >{{ t('display.live.shureShort') }}</span>
        <span
          class="display-lc-cell"
          :class="row.mixerSignal && row.shureSignal ? 'is-lit is-both' : ''"
        >{{ row.mixerSignal && row.shureSignal ? t('display.live.linked') : '—' }}</span>
        <!-- heard at least once since the line check started (issue #344); empty with no check -->
        <span
          class="display-lc-cell"
          :class="row.heard ? 'is-lit is-heard' : ''"
          data-testid="display-lc-heard"
          :data-heard="row.heard === null ? '' : String(row.heard)"
        >{{ row.heard === null ? '' : row.heard ? '✓' : '·' }}</span>
      </div>
      <div
        v-if="!lineCheckRows.length"
        class="display-widget-empty"
      >
        {{ t('display.live.noLineCheck') }}
      </div>
    </template>

    <template v-else-if="type === 'mixer_status'">
      <div
        v-for="ch in live?.channels || []"
        :key="ch.number"
        class="display-rx-row"
        :class="{ 'display-mixer-muted': ch.muted }"
        data-testid="display-mixer-channel"
      >
        <span class="display-board-number">{{ ch.number }}</span>
        <span class="display-board-performer">
          {{ labelFor(ch.number) }}
          <span
            v-if="ch.clip === true"
            class="display-clip"
            data-testid="display-clip"
          >{{ t('display.live.clip') }}</span>
        </span>
        <DisplayMeter v-bind="levelFor(live?.levels, ch.number, now)" />
        <span class="display-rf">{{ ch.muted ? t('display.live.muted') : t('display.live.open') }}</span>
      </div>
      <div
        v-if="!live?.channels?.length"
        class="display-widget-empty"
      >
        {{ t('display.live.noMixer') }}
      </div>
    </template>

    <template v-else-if="type === 'shure_health'">
      <div
        v-for="receiver in live?.receivers || []"
        :key="receiver.device_id"
        class="display-rx"
      >
        <div class="display-rx-head">
          <span class="display-board-performer">{{ receiver.model || receiver.device_id }}</span>
          <span :class="receiver.reachable ? 'text-positive' : 'text-negative'">
            {{ receiver.reachable ? t('display.live.reachable') : t('display.live.unreachable') }}
          </span>
        </div>
        <div
          v-for="ch in receiver.channels"
          :key="ch.channel"
          class="display-rx-row"
        >
          <span class="display-board-number">{{ ch.channel }}</span>
          <span class="display-board-performer">{{ ch.name || '—' }}</span>
          <span class="display-rf">
            {{ t('display.live.battery') }} {{ ch.battery_bars ?? '—' }}/5
          </span>
          <span class="display-rf">
            {{ t('display.live.rf') }} {{ ch.rf_lvl ?? '—' }}
          </span>
          <span class="display-rf">
            {{ t('display.live.audio') }} {{ ch.audio_lvl ?? '—' }}
          </span>
        </div>
      </div>
      <div
        v-if="!live?.receivers?.length"
        class="display-widget-empty"
      >
        {{ t('display.live.noReceivers') }}
      </div>
    </template>

    <template v-else-if="type === 'clock'">
      <div
        class="display-clock"
        data-testid="display-time-of-day"
      >
        {{ timeOfDay }}
      </div>
    </template>

    <template v-else-if="source === 'planning'">
      <div
        v-for="list in planning"
        :key="list.id"
        class="display-board"
      >
        <div class="display-board-list">
          {{ list.name }}
        </div>
        <div
          v-for="ch in list.channels"
          :key="`${list.id}-${ch.channel_number}`"
          class="display-board-row"
        >
          <span class="display-board-number">{{ ch.channel_number }}</span>
          <span class="display-board-performer">{{ ch.performer_name || '—' }}</span>
          <span class="display-board-source">{{ ch.source_label }}</span>
          <span
            v-if="ch.wireless_pack"
            class="display-board-rf"
          >
            {{ ch.wireless_pack }}<template v-if="ch.wireless_frequency_mhz">
              · {{ ch.wireless_frequency_mhz }} MHz
            </template>
          </span>
        </div>
      </div>
      <div
        v-if="!planning.length"
        class="display-widget-empty"
      >
        {{ t('display.widgets.noPlanning') }}
      </div>
    </template>

    <div
      v-else
      class="display-widget-empty"
    >
      {{ t('display.widgets.waitingLink') }}
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { micPlanWindow } from '@/utils/displayMicPlan';
import { levelFor } from '@/utils/displayMeter';
import DisplayMeter from './DisplayMeter.vue';

// One widget of a screen's grid. Planning widgets read the channel lists sent with the config.
// Link widgets read the latest live section for their kind (``live``). The clock counts down on
// this device from the timer Link reported and when it arrived, so it needs no message per second.
const props = defineProps({
  type: { type: String, required: true },
  span: { type: Number, default: 1 },
  source: { type: String, default: 'link' },
  planning: { type: Array, default: () => [] },
  live: { type: Object, default: null },
  // Custom field names to show, in this order. Empty shows every field of the running event.
  fields: { type: Array, default: () => [] },
  scope: { type: String, default: 'all' },
  // Mic plan only: scroll the running song into view as the show moves on (like the crew view's Follow).
  // With follow on the card is bounded to the screen and scrolls inside itself (see the watcher below).
  follow: { type: Boolean, default: false },
  // Mic plan, follow only: list at most this many songs counted from the running song. null = no limit.
  maxSongs: { type: Number, default: null },
});
const { t } = useI18n();

const now = ref(Date.now());

// The mic plan by song. The songs come from the running order Link sends; each song's planned mics
// come from the mic plan's written blocks; the card shows the custom fields the view chose.
// "current_next" keeps the running song and the one after; with nothing running it keeps the first two.
// True when the next block changes nothing for the crew (no join, leave, mic swap or handover).
const hasChangeoverChanges = computed(() => {
  const l = props.live || {};
  return Boolean(
    l.people_in?.length || l.people_out?.length || l.mic_changes?.length || l.handovers?.length,
  );
});
const planRows = computed(() => {
  // The running order from Link when it has sent one; otherwise the mic plan's own songs, so the card
  // still shows the show when an older Link is in use.
  const fromPlan = props.planning.find((list) => (list.songs || []).length)?.songs || [];
  const events = props.live?.schedule?.events?.length ? props.live.schedule.events : fromPlan;
  const labels = props.live?.schedule?.labels || {};
  const runningId = props.live?.ontime?.event_id || null;
  const index = events.findIndex((e) => e.id === runningId);
  // scope and max_songs compose in micPlanWindow (smaller wins; max_songs only with follow on).
  const visible = micPlanWindow(events, index, {
    scope: props.scope,
    follow: props.follow,
    maxSongs: props.maxSongs,
  });
  const uses = {};
  for (const list of props.planning) Object.assign(uses, list.uses || {});
  return visible.map((event) => {
    const pairs = uses[event.id] || [];
    return {
      event_id: event.id,
      cue: event.cue,
      title: event.title,
      current: event.id === runningId,
      // The song after the running one. Only defined while something runs: with nothing running there
      // is no "next" to point at (the scope fallback to the first two songs is just a preview).
      next: index >= 0 && event.id === events[index + 1]?.id,
      mics: pairs.map((p) => `${p.person} · ${p.mic}`).join('  ·  '),
      fields: props.fields
        .filter((key) => event.custom && event.custom[key])
        .map((key) => ({ key, label: labels[key] || key, value: event.custom[key] })),
    };
  });
});

// Follow: keep the running song at the TOP of the card. With follow on the card is bounded to the screen
// height and `.display-mp` is its own scroll area (position: relative, so a row's offsetTop is measured
// from the scroll container's content origin). We scroll only that container with scrollTo, never
// scrollIntoView: that also scrolls every ancestor, i.e. the whole page, which pushed the header and
// neighbouring widgets off a kiosk screen.
// Watches the running row's id (not just the live object, which changes on every timer tick) so it only
// scrolls when the song actually changes, and re-runs when the row first renders (the live data usually
// arrives after mount). The first scroll is immediate ('auto', since some older WebKit builds reject
// 'instant') so a freshly loaded screen is not seen gliding; later ones are smooth. Nothing runs -> nothing moves.
const planEl = ref(null);
const runningRowId = computed(() => planRows.value.find((r) => r.current)?.event_id || null);
let hasScrolled = false;
watch(
  () => [props.follow, runningRowId.value],
  ([follow, id]) => {
    if (!follow || !id) return;
    const box = planEl.value;
    const row = box?.querySelector('.display-mp-row.is-current');
    if (!row || !box.scrollTo) return;
    box.scrollTo({ top: row.offsetTop, behavior: hasScrolled ? 'smooth' : 'auto' });
    hasScrolled = true;
  },
  // post: the row must be in the DOM; immediate: cover a widget mounted with the data already there.
  { flush: 'post', immediate: true },
);

const customFields = computed(() => {
  const all = props.live?.fields || [];
  if (!props.fields.length) return all;
  return props.fields.map((key) => all.find((f) => f.key === key) || { key, value: '' });
});

// Each planned channel with its mixer signal and its wireless receiver's audio. Both sides must
// show signal to count as a verified path. The Shure AUDIO_LVL scale is not confirmed on hardware
// yet, so any reading above zero counts as signal here; that threshold needs checking on a receiver.
const lineCheckRows = computed(() => {
  const rows = [];
  for (const list of props.planning) {
    for (const ch of list.channels) {
      const mixer = props.live?.mixer?.channels?.find((c) => c.number === ch.channel_number);
      const receiver = props.live?.shure?.receivers?.find((r) => r.device_id === ch.receiver_id);
      const rx = receiver?.channels?.find((c) => c.channel === ch.receiver_channel);
      rows.push({
        number: ch.channel_number,
        label: ch.source_label || ch.performer_name || `${ch.channel_number}`,
        mixerSignal: mixer?.signal === true,
        clip: mixer?.clip === true,
        meter: levelFor(props.live?.levels, ch.channel_number, now.value),
        shureSignal: rx?.audio_lvl != null && rx.audio_lvl > 0,
        // null while no line check runs on this row's list, so nothing is shown, not "not heard"
        heard: props.live?.checks?.[list.id]
          ? String(ch.channel_number) in (props.live.checks[list.id].seen || {})
          : null,
      });
    }
  }
  return rows;
});

// The name a channel number has on the planning board, for the mixer widget.
function labelFor(number) {
  for (const list of props.planning) {
    const channel = list.channels.find((c) => c.channel_number === number);
    if (channel) return channel.source_label || channel.performer_name || `${number}`;
  }
  return `${number}`;
}
let ticker = null;
onMounted(() => {
  ticker = setInterval(() => (now.value = Date.now()), 250);
});
onUnmounted(() => clearInterval(ticker));

const remainingMs = computed(() => {
  const data = props.live;
  if (!data || data.current_ms == null) return null;
  // Only a running timer moves on; paused or stopped it shows the value it reported.
  const sinceReport = data.playback === 'play' && data.received_at ? now.value - data.received_at : 0;
  return data.current_ms - sinceReport;
});

// Time of day on this device, HH:MM:SS. It follows the screen's own clock (kept right by the OS) so
// it needs no message from the server; the 250ms ticker above is what moves it on.
const timeOfDay = computed(() =>
  new Date(now.value).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }),
);

const clockText = computed(() => {
  if (remainingMs.value == null) return '--:--';
  const total = Math.round(Math.abs(remainingMs.value) / 1000);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  const pad = (n) => String(n).padStart(2, '0');
  const body = hours ? `${hours}:${pad(minutes)}:${pad(seconds)}` : `${minutes}:${pad(seconds)}`;
  return `${remainingMs.value < 0 ? '-' : ''}${body}`;
});
</script>

<style scoped>
.display-widget {
  border: 1px solid var(--ec-border, #2a3438);
  border-radius: 8px;
  padding: 12px 16px;
  min-width: 0;
  background: var(--ec-surface, #151b1e);
}
.display-widget.span-2 {
  grid-column: span 2;
}
.display-widget.span-3 {
  grid-column: span 3;
}
.display-widget.span-4 {
  grid-column: span 4;
}
/* A phone shows one column, so a wide widget takes the full width instead of overflowing. */
@media (max-width: 599px) {
  .display-widget {
    grid-column: auto !important;
  }
}
.display-widget-title {
  font-size: 13px;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  opacity: 0.7;
  margin-bottom: 8px;
}
.display-widget-empty {
  opacity: 0.55;
  font-style: italic;
}
.display-changeover > div {
  margin-bottom: 4px;
  font-size: clamp(15px, 1.9vw, 22px);
}
.display-lc-row {
  display: grid;
  grid-template-columns: 40px minmax(0, 1.4fr) minmax(0, 1.2fr) repeat(2, minmax(0, 0.8fr)) minmax(0, 1fr) minmax(0, 0.5fr);
  gap: 6px;
  align-items: center;
  font-size: clamp(14px, 1.9vw, 22px);
  padding: 4px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
.display-lc-cell {
  text-align: center;
  border-radius: 4px;
  padding: 2px 4px;
  opacity: 0.35;
}
.display-lc-cell.is-lit {
  opacity: 1;
  background: #1f7a4d;
}
.display-lc-summary {
  font-size: clamp(14px, 1.9vw, 22px);
  font-weight: 700;
  padding: 2px 0 6px;
}
.display-lc-cell.is-both {
  background: #2fa86a;
  font-weight: 700;
}
.display-run-row {
  display: grid;
  grid-template-columns: 48px minmax(0, 1fr);
  gap: 8px;
  font-size: clamp(16px, 2.2vw, 26px);
  padding: 4px 6px;
  border-radius: 4px;
}
.display-run-row.is-current {
  background: #1f4d3a;
  font-weight: 700;
}
.display-run-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.display-custom-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 2fr);
  gap: 8px;
  font-size: clamp(15px, 2vw, 24px);
  padding: 4px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
.display-link {
  font-size: clamp(16px, 2.2vw, 26px);
  display: grid;
  gap: 4px;
}
.display-fs-group {
  opacity: 0.7;
  font-size: clamp(13px, 1.6vw, 18px);
}
.display-fs-text {
  font-size: clamp(22px, 3.4vw, 42px);
  font-weight: 600;
  line-height: 1.2;
  white-space: pre-line;
}
.display-fs-clear {
  font-size: clamp(18px, 2.4vw, 28px);
  opacity: 0.6;
}
/* Clip warning (issue #347): Link flags a channel that came near the console's full scale and
   holds it for a few seconds, so even a short peak is seen. Red like the meter's top segments. */
.display-clip {
  display: inline-block;
  margin-left: 6px;
  padding: 0 6px;
  border-radius: 4px;
  background: #c10015;
  color: #fff;
  font-weight: 700;
  font-size: 0.75em;
  vertical-align: middle;
}
.display-mixer-muted {
  opacity: 0.5;
  text-decoration: line-through;
}
/* Follow mode: the card fills the display but is never taller than the screen. --display-chrome is the
   space the page keeps for itself (its 16px padding top and bottom, the screen name and the offline
   notice); 100dvh follows mobile browser bars, 100vh is the fallback. The scroll happens in
   .display-mp only, so the page itself never scrolls and neighbouring widgets stay in view.
   Without follow the card is full height and has no inner scroll. */
.display-widget.is-follow {
  display: flex;
  flex-direction: column;
  max-height: calc(100vh - var(--display-chrome, 160px));
  max-height: calc(100dvh - var(--display-chrome, 160px));
}
.display-widget.is-follow .display-mp {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  /* offsetParent of the rows, so row.offsetTop is the scroll position that puts the row at the top */
  position: relative;
}
.display-mp-row {
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
  padding: 6px 4px;
}
.display-mp-row.is-current {
  background: #1f4d3a;
}
.display-mp-head {
  display: grid;
  /* third column is the Now/Next badge; "auto" collapses to nothing on rows without one */
  grid-template-columns: 48px minmax(0, 1fr) auto;
  gap: 8px;
  font-weight: 600;
  font-size: clamp(15px, 2vw, 24px);
}
.display-mp-badge {
  align-self: center;
  border-radius: 999px;
  padding: 0 10px;
  font-size: 0.65em;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
.display-mp-badge.is-now {
  background: #3f873f;
  color: #fff;
}
.display-mp-badge.is-next {
  border: 1px solid rgba(255, 255, 255, 0.5);
}
.display-mp-mics {
  font-size: clamp(14px, 1.8vw, 20px);
  opacity: 0.85;
  padding: 2px 0 2px 56px;
}
.display-changeover-swap,
.display-changeover-handover {
  color: #ffd27a;
}
.display-clock {
  font-family: monospace;
  font-size: clamp(48px, 9vw, 120px);
  font-weight: 700;
  line-height: 1.05;
}
.display-clock-meta {
  display: flex;
  gap: 8px;
  opacity: 0.75;
  font-size: clamp(14px, 1.8vw, 20px);
}
.display-board-list {
  font-weight: 600;
  margin-top: 6px;
}
.display-board-row,
.display-rx-row {
  display: grid;
  grid-template-columns: 40px minmax(0, 1.2fr) minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
  font-size: clamp(16px, 2.2vw, 26px);
  padding: 4px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
.display-rx-head {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-weight: 600;
  margin-top: 6px;
}
.display-rf {
  font-size: 0.75em;
  opacity: 0.8;
  white-space: nowrap;
}
.display-board-number {
  opacity: 0.6;
}
.display-board-performer,
.display-board-source {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.display-board-rf {
  font-size: 0.7em;
  opacity: 0.75;
  white-space: nowrap;
}
</style>
