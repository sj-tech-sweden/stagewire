import { computed, onBeforeUnmount, ref, unref } from 'vue';
import { useLightingLooksStore } from '@/stores/lightingLooks';
import { freshLevels } from '@/utils/fixtureVisual';
import { createPlayer, encodeSamples } from '@/utils/dmxRecording';

// Record what the Link hears into a DMX recording on the job, and play one back in the 3D view
// without a desk or a Link (nothing is sent to the rig). Recording samples the live monitor's frames
// (the levels the view already draws) SAMPLE_MS apart and keeps only what changed, as recordings.py
// stores it: [t_ms, universe, levels (first frame of a universe) | [[channel, value], ...]].
//
// Playback stands in for the monitor: frames() gives the same { universe: { levels, sources, at } }
// as useLiveLight's, so the view draws a recording exactly as it drew the live show. It loops.
const SAMPLE_MS = 50;
export const MAX_RECORD_MS = 15 * 60 * 1000; // the API's limit

export function useDmxRecorder(jobId, liveFrames, watchedUniverses) {
  const store = useLightingLooksStore();
  const recording = ref(false);
  const recordedMs = ref(0);
  const full = ref(false); // the limit was reached: the view should stop and save
  const playing = ref(null); // { id, name, duration } while a recording plays
  const playedMs = ref(0);
  let samples = [];
  let startedAt = 0;
  let timer = null;
  let player = null;
  let playStart = 0;

  function sample() {
    const now = Date.now();
    const frames = liveFrames();
    const byUniverse = {};
    for (const u of unref(watchedUniverses) || []) {
      const levels = freshLevels(frames[u], now);
      if (levels) byUniverse[u] = levels;
    }
    recordedMs.value = now - startedAt;
    if (Object.keys(byUniverse).length) samples.push([recordedMs.value, byUniverse]);
    if (recordedMs.value >= MAX_RECORD_MS) {
      // full: stop sampling and let the view save what there is (stopRecording)
      clearInterval(timer);
      timer = null;
      full.value = true;
    }
  }

  function startRecording() {
    stopPlayback();
    samples = [];
    startedAt = Date.now();
    recordedMs.value = 0;
    recording.value = true;
    clearInterval(timer);
    timer = setInterval(sample, SAMPLE_MS);
    sample();
  }

  // Stops and returns the frames to save ([] when nothing was heard).
  function stopRecording() {
    clearInterval(timer);
    timer = null;
    recording.value = false;
    full.value = false;
    const frames = encodeSamples(samples);
    samples = [];
    return frames;
  }

  async function save(name, frames) {
    return frames.length ? store.saveRecording(unref(jobId), name, frames) : null;
  }

  async function play(meta) {
    if (recording.value) stopRecording();
    const data = await store.fetchRecording(unref(jobId), meta.id);
    player = createPlayer(data.frames || []);
    playStart = Date.now();
    playedMs.value = 0;
    playing.value = { id: meta.id, name: meta.name, duration: player.duration };
  }

  function stopPlayback() {
    player = null;
    playing.value = null;
  }

  // the recording's levels now, in the live monitor's shape (looping)
  function frames() {
    if (!player) return {};
    const now = Date.now();
    const length = Math.max(1, player.duration);
    const t = (now - playStart) % (length + 1000); // a second of the end held before it loops
    playedMs.value = Math.min(t, length);
    const out = {};
    for (const [u, levels] of Object.entries(player.at(Math.min(t, length)))) out[u] = { levels, sources: ['playback'], at: now };
    return out;
  }

  onBeforeUnmount(() => {
    clearInterval(timer);
    stopPlayback();
  });

  return {
    recording,
    recordedMs,
    full,
    playing,
    playedMs,
    isPlaying: computed(() => !!playing.value),
    startRecording,
    stopRecording,
    save,
    play,
    stopPlayback,
    frames,
  };
}
