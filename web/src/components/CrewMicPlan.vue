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
        <div
          v-if="nowSong"
          class="col-12 col-sm"
        >
          <q-btn
            no-caps
            unelevated
            color="positive"
            icon="my_location"
            class="full-width crew-jump"
            :label="t('workspace.share.micPlanJump', { title: nowSong.title })"
            data-testid="crew-micplan-jump"
            @click="jumpToNow"
          />
        </div>
      </div>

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
              <q-badge
                v-if="song.event_id === now"
                color="positive"
                class="crew-badge"
                :label="t('workspace.share.micPlanNow')"
              />
              <q-badge
                v-else-if="song.event_id === next"
                color="warning"
                text-color="black"
                class="crew-badge"
                :label="t('workspace.share.micPlanNext')"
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
            <div class="crew-title">
              <q-icon
                name="mic"
                size="sm"
                class="q-mr-xs"
              />{{ mic.label }}
            </div>
          </q-card-section>
          <q-list
            dark
            separator
          >
            <q-item
              v-for="who in mic.people"
              :key="who.name"
              class="crew-row crew-row-wrap"
              :data-testid="`crew-micplan-mic-${mic.number}-person`"
            >
              <q-item-section>
                <span class="crew-who">{{ who.name }}</span>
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
import { computed, nextTick, onMounted, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';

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
      if (!people.has(entry.name)) people.set(entry.name, { name: entry.name, songs: [] });
      people.get(entry.name).songs.push({ event_id: song.event_id, title: song.title });
    }
    return { number: mic.number, label: mic.label, people: [...people.values()] };
  });
});

function jumpToNow() {
  if (view.value !== 'song') view.value = 'song';
  nextTick(() => {
    document
      .getElementById(`crew-song-${props.now}`)
      ?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  });
}

// Once, when the tab first opens with a song running: bring it into view. After that the page never
// scrolls by itself (someone may be reading another song); the Jump button is there for that.
let scrolled = false;
function scrollOnce() {
  if (scrolled || !props.now || view.value !== 'song' || !props.plan) return;
  scrolled = true;
  nextTick(() => {
    document.getElementById(`crew-song-${props.now}`)?.scrollIntoView({ block: 'center' });
  });
}
onMounted(scrollOnce);
watch(() => [props.now, props.plan], scrollOnce);
</script>

<style scoped>
/* One column on a phone; cards fill a tablet or laptop in as many columns as fit. */
.crew-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr));
  gap: 10px;
  align-items: start;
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
.crew-toggle :deep(.q-btn),
.crew-jump {
  min-height: 48px;
  font-size: 1rem;
  white-space: nowrap;
}
.crew-toggle :deep(.q-btn) {
  padding: 0 20px;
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
.crew-row-wrap {
  padding-top: 8px;
  padding-bottom: 8px;
}
.crew-mic {
  min-width: 5.5em;
  font-size: 1rem;
  font-weight: 600;
  color: var(--q-secondary);
  text-align: left;
}
.crew-who {
  font-size: 1.15rem;
  overflow-wrap: anywhere;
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
