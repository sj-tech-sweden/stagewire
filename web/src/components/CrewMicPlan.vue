<template>
  <!-- Read-only mic plan for the crew view: the accepted plan only, nothing here edits anything.
       Two views of the same data. "By song" is the cue list (who is on which mic in each song) and is
       what a crew member reads during the show; "By mic" answers "who has mic 3, and when?".
       Mobile-first: one column of cards on a phone, the same cards in a responsive grid on a tablet
       or laptop, 16px+ text and 44px+ tap targets throughout. The running song is marked live, and
       the view never moves by itself after it first opens, so reading is never interrupted. -->
  <div data-testid="crew-micplan">
    <div
      v-if="!loaded"
      class="text-grey-5 q-pa-md text-center"
      data-testid="crew-micplan-loading"
    >
      <q-spinner size="sm" />
    </div>
    <div
      v-else-if="!plan"
      class="text-grey-5 q-pa-md text-center"
      data-testid="crew-micplan-empty"
    >
      {{ t('workspace.share.micPlanNone') }}
    </div>

    <template v-else>
      <div class="row items-center q-col-gutter-sm q-mb-sm">
        <div class="col-12 col-sm-auto">
          <q-btn-toggle
            v-model="view"
            no-caps
            spread
            unelevated
            toggle-color="primary"
            color="grey-9"
            text-color="grey-4"
            class="crew-toggle"
            :options="[
              { label: t('workspace.share.micPlanBySong'), value: 'song', attrs: { 'data-testid': 'crew-micplan-view-song' } },
              { label: t('workspace.share.micPlanByMic'), value: 'mic', attrs: { 'data-testid': 'crew-micplan-view-mic' } },
            ]"
          />
        </div>
        <!-- Follow lives up here, out of the way: it is a setting, set once, not a control to reach
             while scrolling. Only the song view has a running song to follow. -->
        <div
          v-if="view === 'song'"
          class="col-auto"
        >
          <q-toggle
            v-model="follow"
            dark
            color="positive"
            class="crew-follow"
            :label="t('workspace.share.micPlanFollow')"
            data-testid="crew-micplan-follow"
          />
        </div>
      </div>

      <!-- The jump button floats (always reachable while scrolling) but only while it is useful: the
           running song is out of view and Follow is off. Song view only. Teleported to <body>: the tab
           panels around this clip their overflow and may be mid-transition, either of which would break
           a fixed element inside them. -->
      <Teleport
        v-if="view === 'song' && nowSong && !follow && !nowInView"
        to="body"
      >
        <div
          class="crew-float"
          data-testid="crew-micplan-float"
        >
          <q-btn
            round
            unelevated
            color="positive"
            icon="my_location"
            size="lg"
            :aria-label="t('workspace.share.micPlanJump', { title: nowSong.title })"
            data-testid="crew-micplan-jump"
            @click="jumpToNow"
          />
        </div>
      </Teleport>

      <!-- BY SONG: the cue list ---------------------------------------------------------------- -->
      <div
        v-if="view === 'song'"
        class="crew-grid"
        data-testid="crew-micplan-songs"
      >
        <q-card
          v-for="(song, i) in plan.songs"
          :id="`crew-song-${song.event_id}`"
          :key="song.event_id"
          flat
          bordered
          class="crew-card bg-grey-9 text-white"
          :class="{ 'is-now': song.event_id === now, 'is-next': song.event_id === next }"
          :data-testid="`crew-micplan-song-${song.event_id}`"
          :data-state="stateOf(song.event_id)"
        >
          <q-card-section class="q-pb-xs">
            <div class="row items-center no-wrap">
              <span class="crew-pos text-grey-5">{{ i + 1 }}</span>
              <div class="col crew-title">
                {{ song.title }}
                <span
                  v-if="song.cue && song.cue !== String(i + 1)"
                  class="text-caption text-grey-5 q-ml-xs"
                >{{ song.cue }}</span>
              </div>
              <EcStatusChip
                v-if="song.event_id === now"
                class="crew-badge"
                :label="t('workspace.share.micPlanNow')"
                tone="success"
              />
              <EcStatusChip
                v-else-if="song.event_id === next"
                class="crew-badge"
                :label="t('workspace.share.micPlanNext')"
                tone="warning"
              />
            </div>
          </q-card-section>
          <q-list
            v-if="song.mics.length"
            dark
            separator
          >
            <q-item
              v-for="m in song.mics"
              :key="m.number"
              class="crew-row"
              :data-testid="`crew-micplan-row-${song.event_id}-${m.number}`"
            >
              <q-item-section side>
                <span class="crew-mic">{{ m.label }}</span>
              </q-item-section>
              <q-item-section>
                <span class="crew-who">{{ m.name }}</span>
                <span
                  v-if="m.plays_only"
                  class="crew-note"
                  data-testid="crew-micplan-plays-only"
                >{{ t('workspace.share.micPlanPlaysOnly') }}</span>
              </q-item-section>
              <!-- Live meter on the running song only: it is the same channel in every song. -->
              <q-item-section
                v-if="song.event_id === now && meterOf(m.number)"
                side
                class="crew-meter"
              >
                <DisplayMeter v-bind="meterOf(m.number)" />
              </q-item-section>
            </q-item>
          </q-list>
          <q-card-section
            v-else
            class="text-grey-5 q-pt-none"
          >
            {{ t('workspace.share.micPlanNoMics') }}
          </q-card-section>
        </q-card>
      </div>

      <!-- BY MIC: per mic, who has it and in which songs --------------------------------------- -->
      <div
        v-else
        class="crew-grid"
        data-testid="crew-micplan-mics"
      >
        <q-card
          v-for="mic in byMic"
          :key="mic.number"
          flat
          bordered
          class="crew-card bg-grey-9 text-white"
          :data-testid="`crew-micplan-mic-${mic.number}`"
        >
          <q-card-section class="q-pb-xs">
            <div class="row items-center no-wrap">
              <div class="col crew-title">
                <q-icon
                  name="mic"
                  size="sm"
                  class="q-mr-xs"
                />{{ mic.label }}
              </div>
              <div
                v-if="meterOf(mic.number)"
                class="crew-meter"
              >
                <DisplayMeter v-bind="meterOf(mic.number)" />
              </div>
            </div>
          </q-card-section>
          <q-list
            dark
            separator
          >
            <q-item
              v-for="who in mic.people"
              :key="`${who.name}|${who.playsOnly}`"
              class="crew-row crew-row-wrap"
              :data-testid="`crew-micplan-mic-${mic.number}-person`"
            >
              <q-item-section>
                <span class="crew-who">{{ who.name }}</span>
                <span
                  v-if="who.playsOnly"
                  class="crew-note"
                  data-testid="crew-micplan-plays-only"
                >{{ t('workspace.share.micPlanPlaysOnly') }}</span>
                <div class="crew-chips">
                  <span
                    v-for="s in who.songs"
                    :key="s.event_id"
                    class="crew-chip"
                    :class="{ 'is-now': s.event_id === now, 'is-next': s.event_id === next }"
                    :data-state="stateOf(s.event_id)"
                  >{{ s.title }}</span>
                </div>
              </q-item-section>
            </q-item>
          </q-list>
        </q-card>
        <div
          v-if="!byMic.length"
          class="text-grey-5 q-pa-md text-center"
        >
          {{ t('workspace.share.micPlanNoMics') }}
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import DisplayMeter from '@/components/display/DisplayMeter.vue';
import { useMixerLevelsStore } from '@/stores/mixerLevels';
import { levelFor } from '@/utils/displayMeter';

const props = defineProps({
  // one entry of GET /jobs/{id}/mic-plan: { list_id, list_name, mics, songs }, or null
  plan: { type: Object, default: null },
  // false until the first answer has arrived (so "nothing yet" is not shown while still loading)
  loaded: { type: Boolean, default: true },
  // the running and the next song's ids (from /mic-switch), null when unknown
  now: { type: String, default: null },
  next: { type: String, default: null },
});
const { t } = useI18n();

// Live meters (issue #342): asked for while this view is open, shown only for a fresh reading of a
// list a Link is serving. Without one nothing is drawn, so an empty meter never reads as a dead mic.
const levels = useMixerLevelsStore();
const tick = ref(Date.now());
let ticker = null;
onMounted(() => {
  levels.watch();
  ticker = setInterval(() => (tick.value = Date.now()), 500);
});
onBeforeUnmount(() => {
  levels.unwatch();
  clearInterval(ticker);
});
function meterOf(number) {
  const reading = levelFor(levels.sections[props.plan?.list_id], number, tick.value);
  return reading.stale ? null : reading;
}

// The chosen view is a per-viewer convenience: remembered when storage works, never required.
const VIEW_KEY = 'stagewire.crew.micplan.view';
function storedView() {
  try {
    const v = localStorage.getItem(VIEW_KEY);
    return v === 'mic' ? 'mic' : 'song';
  } catch {
    return 'song';
  }
}
const view = ref(storedView());
watch(view, (v) => {
  try {
    localStorage.setItem(VIEW_KEY, v);
  } catch {
    /* private window or blocked storage: the choice just is not remembered */
  }
});

const nowSong = computed(() => (props.plan?.songs || []).find((s) => s.event_id === props.now) || null);
const stateOf = (id) => (id === props.now ? 'now' : id === props.next ? 'next' : 'idle');

// By mic: for each mic, who has it, and in which songs (in running order). People are grouped so a
// singer who keeps a mic for six songs is one line with six chips instead of six lines.
const byMic = computed(() => {
  const songs = props.plan?.songs || [];
  return (props.plan?.mics || []).map((mic) => {
    const people = new Map();
    for (const song of songs) {
      const entry = song.mics.find((m) => m.number === mic.number);
      if (!entry) continue;
      // someone who sings on this mic in one song and only plays in another is two lines, so the
      // "plays only" note is true for every song under it
      const key = `${entry.name}|${entry.plays_only ? 1 : 0}`;
      if (!people.has(key)) {
        people.set(key, { name: entry.name, playsOnly: !!entry.plays_only, songs: [] });
      }
      people.get(key).songs.push({ event_id: song.event_id, title: song.title });
    }
    return { number: mic.number, label: mic.label, people: [...people.values()] };
  });
});

// Follow: keep the running song in view as the show moves on. A per-viewer convenience like the view.
const FOLLOW_KEY = 'stagewire.crew.micplan.follow';
function storedFollow() {
  try {
    return localStorage.getItem(FOLLOW_KEY) === '1';
  } catch {
    return false;
  }
}
const follow = ref(storedFollow());
watch(follow, (on) => {
  try {
    localStorage.setItem(FOLLOW_KEY, on ? '1' : '0');
  } catch {
    /* not remembered, still works */
  }
  if (on) scrollToNow(true);
});

function scrollToNow(smooth) {
  nextTick(() => {
    document
      .getElementById(`crew-song-${props.now}`)
      ?.scrollIntoView({ block: 'center', behavior: smooth ? 'smooth' : 'auto' });
  });
}
const jumpToNow = () => scrollToNow(true);

// Is the running song's card where the reader is looking? "In place" means at least half of it, or
// half the screen's height of it (a card taller than a small phone screen can never be half visible).
const nowInView = ref(false);
let observer = null;
function watchNowCard() {
  observer?.disconnect();
  observer = null;
  nowInView.value = false;
  if (!props.now || view.value !== 'song' || typeof IntersectionObserver === 'undefined') return;
  nextTick(() => {
    const el = document.getElementById(`crew-song-${props.now}`);
    if (!el) return;
    observer = new IntersectionObserver(
      ([entry]) => {
        const screen = entry.rootBounds?.height || window.innerHeight;
        nowInView.value =
          entry.isIntersecting &&
          (entry.intersectionRatio >= 0.5 || entry.intersectionRect.height >= screen * 0.5);
      },
      { threshold: [0, 0.25, 0.5, 0.75, 1] },
    );
    observer.observe(el);
  });
}

// When the tab first opens with a song running, bring it into view once. After that the page only
// moves by itself while Follow is on; otherwise someone may be reading another song.
let scrolled = false;
function onPlanOrNow(nowChanged) {
  if (!props.plan || view.value !== 'song') return;
  if (props.now && (!scrolled || (follow.value && nowChanged))) {
    // the first scroll is instant; later ones follow the show, smoothly
    scrollToNow(scrolled);
    scrolled = true;
  }
  watchNowCard();
}
onMounted(() => onPlanOrNow(false));
watch(
  () => [props.now, props.plan],
  ([now], [before]) => onPlanOrNow(now !== before),
);
watch(view, () => watchNowCard());
onBeforeUnmount(() => observer?.disconnect());
</script>

<style scoped>
/* One column on a phone; cards fill a tablet or laptop in as many columns as fit. */
.crew-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr));
  gap: 10px;
  align-items: start;
  /* room under the last card for the floating jump/follow control */
  padding-bottom: 80px;
}
.crew-card {
  border-color: rgba(255, 255, 255, 0.16);
}
.crew-card.is-now {
  border: 2px solid var(--q-positive);
}
.crew-card.is-next {
  border: 2px solid var(--q-warning);
}
.crew-toggle {
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 6px;
}
.crew-toggle :deep(.q-btn) {
  min-height: 48px;
  font-size: 1rem;
  white-space: nowrap;
}
.crew-toggle :deep(.q-btn) {
  padding: 0 20px;
}
.crew-follow {
  min-height: 48px;
}
.crew-pos {
  min-width: 2ch;
  margin-right: 10px;
  font-size: 1.1rem;
  text-align: right;
}
.crew-title {
  font-size: 1.15rem;
  font-weight: 600;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
.crew-badge {
  margin-left: 8px;
  padding: 4px 8px;
  font-size: 0.8rem;
}
.crew-row {
  min-height: 48px;
}
.crew-meter {
  width: 7.5em;
  font-size: 1rem;
}
.crew-row-wrap {
  padding-top: 8px;
  padding-bottom: 8px;
}
.crew-mic {
  min-width: 5.5em;
  font-size: 1rem;
  font-weight: 600;
  color: var(--ec-text-brand);
  text-align: left;
}
.crew-who {
  font-size: 1.15rem;
  overflow-wrap: anywhere;
}
.crew-note {
  display: block;
  font-size: 0.9rem;
  color: var(--ec-text-brand);
}
.crew-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}
.crew-chip {
  padding: 4px 10px;
  font-size: 0.95rem;
  background: rgba(255, 255, 255, 0.08);
  border-radius: 14px;
}
.crew-chip.is-now {
  color: #fff;
  background: var(--q-positive);
}
.crew-chip.is-next {
  color: #000;
  background: var(--q-warning);
}
</style>

<style>
/* Not scoped: the control is teleported to <body>. Bottom-right, clear of the phone's home bar. */
.crew-float {
  position: fixed;
  right: 16px;
  bottom: calc(16px + env(safe-area-inset-bottom, 0px));
  z-index: 1000;
  filter: drop-shadow(0 2px 6px rgba(0, 0, 0, 0.55));
}
</style>
