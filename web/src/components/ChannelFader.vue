<template>
  <div
    :class="['fader', { 'is-compact': compact, 'is-disabled': disabled }]"
    :data-testid="testid"
  >
    <div
      class="fader-body"
      :style="{ height: `${height}px` }"
    >
      <!-- the dB scale, spaced by the fader's own taper so 0 dB sits where the cap rests at unity -->
      <div
        v-if="!compact"
        class="fader-scale"
      >
        <span
          v-for="mark in marks"
          :key="mark.text"
          class="fader-mark"
          :style="{ bottom: `${mark.position * 100}%` }"
        >{{ mark.text }}</span>
      </div>
      <div
        ref="track"
        class="fader-track"
        role="slider"
        tabindex="0"
        :aria-label="label"
        :aria-orientation="'vertical'"
        :aria-valuemin="min"
        :aria-valuemax="max"
        :aria-valuenow="modelValue"
        :aria-valuetext="`${shown} dB`"
        :aria-disabled="disabled ? 'true' : 'false'"
        @pointerdown.prevent="down"
        @pointermove="move"
        @pointerup="up"
        @pointercancel="up"
        @wheel.prevent="wheel"
        @keydown="key"
        @dblclick="emit('update:modelValue', clampUnity)"
      >
        <div class="fader-slot" />
        <div
          v-for="mark in marks"
          :key="`t${mark.text}`"
          class="fader-tick"
          :style="{ bottom: `${mark.position * 100}%` }"
        />
        <!-- the cap: wide and tall enough for a thumb, with the centre line a real fader has -->
        <div
          class="fader-cap"
          :style="{ bottom: `${position * 100}%` }"
        >
          <span class="fader-grip" />
          <span class="fader-line" />
          <span class="fader-grip" />
        </div>
      </div>
    </div>
    <div
      v-if="readout"
      class="fader-readout"
    >
      {{ shown }}<span class="fader-unit"> dB</span>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue';
import { clamp, faderFromPosition, faderToPosition, snap } from '@/utils/mixerGraphs';

const props = defineProps({
  modelValue: { type: Number, default: 0 },
  min: { type: Number, default: -90 },
  max: { type: Number, default: 10 },
  step: { type: Number, default: 0 },
  label: { type: String, default: '' },
  height: { type: Number, default: 260 },
  compact: { type: Boolean, default: false },
  readout: { type: Boolean, default: true },
  disabled: { type: Boolean, default: false },
  testid: { type: String, default: '' },
});
const emit = defineEmits(['update:modelValue']);

const track = ref(null);
const range = computed(() => ({ min: props.min, max: props.max }));
const position = computed(() => faderToPosition(props.modelValue, range.value));
const shown = computed(() => {
  const v = props.modelValue;
  if (!Number.isFinite(v)) return '–';
  if (v <= props.min + 0.05) return '-∞';
  return v.toFixed(1);
});
// Unity (0 dB) when the fader reaches it, for a double-click to snap back to.
const clampUnity = computed(() => clamp(0, props.min, props.max));

const MARKS = [10, 0, -10, -20, -30, -40, -60, -90];
const marks = computed(() =>
  MARKS.filter((db) => db >= props.min && db <= props.max).map((db) => ({
    text: db <= props.min + 0.05 ? '-∞' : db > 0 ? `+${db}` : `${db}`,
    position: faderToPosition(db, range.value),
  })),
);

function commit(next) {
  const value = snap(next, { min: props.min, max: props.max, step: props.step });
  if (value !== props.modelValue) emit('update:modelValue', value);
}

// Position from where the finger / pointer is on the track. The cap's centre follows the pointer, so
// touching the track anywhere jumps there and dragging from the cap moves it smoothly.
function fromPointer(event) {
  const box = track.value.getBoundingClientRect();
  const raw = 1 - (event.clientY - box.top) / box.height;
  return faderFromPosition(raw, range.value);
}
let dragging = false;
function down(event) {
  if (props.disabled) return;
  track.value.setPointerCapture?.(event.pointerId);
  track.value.focus();
  dragging = true;
  commit(fromPointer(event));
}
function move(event) {
  if (dragging) commit(fromPointer(event));
}
function up() {
  dragging = false;
}
function wheel(event) {
  if (props.disabled) return;
  commit(props.modelValue + (event.deltaY < 0 ? 1 : -1) * (event.shiftKey ? 0.1 : 1));
}
function key(event) {
  if (props.disabled) return;
  const fine = event.shiftKey ? 0.1 : 1;
  const moves = { ArrowUp: fine, ArrowRight: fine, ArrowDown: -fine, ArrowLeft: -fine, PageUp: 6, PageDown: -6 };
  if (event.key in moves) {
    event.preventDefault();
    commit(props.modelValue + moves[event.key]);
  } else if (event.key === 'Home') commit(props.max);
  else if (event.key === 'End') commit(props.min);
}
</script>

<style scoped>
.fader {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  user-select: none;
}
.fader-body {
  position: relative;
  display: flex;
  align-items: stretch;
  gap: 6px;
  /* the cap overhangs the ends of the track by half its height; leave room so it never covers
     whatever sits above or below the fader */
  padding: 34px 0;
  box-sizing: content-box;
}
.is-compact .fader-body {
  padding: 28px 0;
}
.fader-scale {
  position: relative;
  width: 28px;
  font-size: 0.66rem;
  font-variant-numeric: tabular-nums;
  opacity: 0.7;
}
.fader-mark {
  position: absolute;
  right: 0;
  transform: translateY(50%);
}
.fader-track {
  position: relative;
  width: 76px; /* wide enough for a thumb on either side of the cap */
  touch-action: none; /* a drag must move the fader, not scroll the page */
  cursor: ns-resize;
  outline: none;
}
.is-compact .fader-track {
  width: 64px;
}
.fader-track:focus-visible .fader-cap {
  outline: 2px solid var(--q-primary);
  outline-offset: 2px;
}
.fader-slot {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 50%;
  width: 8px;
  margin-left: -4px;
  border-radius: 4px;
  background: linear-gradient(90deg, rgba(0, 0, 0, 0.55), rgba(0, 0, 0, 0.25));
  box-shadow: inset 0 0 0 1px rgba(128, 128, 128, 0.4);
}
.fader-tick {
  position: absolute;
  left: 50%;
  width: 26px;
  height: 1px;
  margin-left: -13px;
  background: rgba(128, 128, 128, 0.45);
}
.fader-cap {
  position: absolute;
  left: 50%;
  width: 52px;
  height: 66px; /* a big, thumb-sized cap */
  margin-left: -26px;
  transform: translateY(50%);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 6px 4px;
  border-radius: 5px;
  background: linear-gradient(180deg, #5c6168 0%, #34383d 48%, #2a2d31 52%, #3d4146 100%);
  box-shadow:
    0 3px 6px rgba(0, 0, 0, 0.5),
    inset 0 1px 0 rgba(255, 255, 255, 0.25);
}
.is-compact .fader-cap {
  width: 44px;
  height: 54px;
  margin-left: -22px;
}
.fader-grip {
  display: block;
  height: 5px;
  border-radius: 2px;
  background: repeating-linear-gradient(180deg, rgba(0, 0, 0, 0.55) 0 1px, rgba(255, 255, 255, 0.18) 1px 2px);
}
.fader-line {
  display: block;
  height: 3px;
  margin: 0 -2px;
  border-radius: 1px;
  background: #f5f5f5; /* the white line that marks the fader's level */
  box-shadow: 0 0 3px rgba(255, 255, 255, 0.6);
}
.is-disabled {
  opacity: 0.5;
}
.fader-readout {
  margin-top: 8px;
  font-size: 0.95rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.fader-unit {
  font-size: 0.72rem;
  font-weight: 400;
  opacity: 0.7;
}
</style>
