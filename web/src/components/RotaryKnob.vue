<template>
  <div
    class="knob"
    :data-testid="testid"
  >
    <svg
      ref="svg"
      class="knob-face"
      viewBox="0 0 64 64"
      role="slider"
      tabindex="0"
      :aria-label="label"
      :aria-valuemin="min"
      :aria-valuemax="max"
      :aria-valuenow="modelValue"
      :aria-disabled="disabled ? 'true' : 'false'"
      @pointerdown="down"
      @pointermove="move"
      @pointerup="up"
      @pointercancel="up"
      @wheel.prevent="wheel"
      @keydown="key"
      @dblclick="emit('reset')"
    >
      <!-- track and value arc -->
      <path
        :d="arc(1)"
        class="knob-track"
      />
      <path
        v-if="fraction > 0"
        :d="arc(fraction)"
        class="knob-value"
      />
      <circle
        cx="32"
        cy="32"
        r="17"
        class="knob-cap"
      />
      <line
        x1="32"
        y1="32"
        x2="32"
        y2="19"
        class="knob-pointer"
        :transform="`rotate(${angle} 32 32)`"
      />
    </svg>
    <div class="knob-readout">
      {{ shown }}<span class="knob-unit">{{ unit }}</span>
    </div>
    <div class="knob-label">
      {{ label }}
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue';
import {
  KNOB_SWEEP_DEG,
  KNOB_START_DEG,
  fromFraction,
  knobAngle,
  snap,
  toFraction,
} from '@/utils/mixerGraphs';

const props = defineProps({
  modelValue: { type: Number, default: 0 },
  min: { type: Number, default: 0 },
  max: { type: Number, default: 1 },
  step: { type: Number, default: 0 },
  log: { type: Boolean, default: false },
  label: { type: String, default: '' },
  unit: { type: String, default: '' },
  disabled: { type: Boolean, default: false },
  testid: { type: String, default: '' },
});
const emit = defineEmits(['update:modelValue', 'reset']);

const svg = ref(null);
const range = computed(() => ({ min: props.min, max: props.max, log: props.log }));
const fraction = computed(() => toFraction(props.modelValue, range.value));
const angle = computed(() => knobAngle(fraction.value));
const shown = computed(() => {
  const v = props.modelValue;
  if (!Number.isFinite(v)) return '–';
  const abs = Math.abs(v);
  return abs >= 100 ? Math.round(v) : abs >= 10 ? v.toFixed(1) : v.toFixed(2).replace(/\.?0+$/, '');
});

// Arc from the knob's start angle to ``upTo`` (0..1 of the sweep), as an SVG path.
function arc(upTo) {
  const r = 27;
  const point = (deg) => {
    const rad = ((deg - 90) * Math.PI) / 180;
    return [32 + r * Math.cos(rad), 32 + r * Math.sin(rad)];
  };
  const [x0, y0] = point(KNOB_START_DEG);
  const end = KNOB_START_DEG + upTo * KNOB_SWEEP_DEG;
  const [x1, y1] = point(end);
  const large = upTo * KNOB_SWEEP_DEG > 180 ? 1 : 0;
  return `M ${x0} ${y0} A ${r} ${r} 0 ${large} 1 ${x1} ${y1}`;
}

function commit(next) {
  const value = snap(next, { min: props.min, max: props.max, step: props.step });
  if (value !== props.modelValue) emit('update:modelValue', value);
}

// Drag up/right to turn up, down/left to turn down, like every knob in a mixer app. 160 px is a
// full sweep; the Shift key makes it fine.
let drag = null;
function down(event) {
  if (props.disabled) return;
  event.currentTarget.setPointerCapture(event.pointerId);
  drag = { x: event.clientX, y: event.clientY, start: fraction.value };
}
function move(event) {
  if (!drag) return;
  const travel = (drag.y - event.clientY) + (event.clientX - drag.x) * 0.5;
  const scale = event.shiftKey ? 640 : 160;
  commit(fromFraction(drag.start + travel / scale, range.value));
}
function up() {
  drag = null;
}
function wheel(event) {
  if (props.disabled) return;
  const delta = (event.deltaY < 0 ? 1 : -1) * (event.shiftKey ? 0.005 : 0.02);
  commit(fromFraction(fraction.value + delta, range.value));
}
function key(event) {
  if (props.disabled) return;
  const big = event.shiftKey ? 5 : 1;
  const stepFraction = 0.02 * big;
  const moves = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1, PageUp: 5, PageDown: -5 };
  if (event.key in moves) {
    event.preventDefault();
    commit(fromFraction(fraction.value + moves[event.key] * stepFraction, range.value));
  } else if (event.key === 'Home') commit(props.min);
  else if (event.key === 'End') commit(props.max);
}
</script>

<style scoped>
.knob {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 84px;
  user-select: none;
}
.knob-face {
  width: 64px;
  height: 64px;
  touch-action: none; /* a drag on a phone must turn the knob, not scroll the page */
  cursor: ns-resize;
  outline: none;
}
.knob-face:focus-visible .knob-cap {
  stroke: var(--q-primary);
  stroke-width: 2;
}
.knob-track {
  fill: none;
  stroke: rgba(128, 128, 128, 0.35);
  stroke-width: 5;
  stroke-linecap: round;
}
.knob-value {
  fill: none;
  stroke: var(--q-primary);
  stroke-width: 5;
  stroke-linecap: round;
}
.knob-cap {
  fill: rgba(128, 128, 128, 0.18);
  stroke: rgba(128, 128, 128, 0.5);
}
.knob-pointer {
  stroke: currentcolor;
  stroke-width: 3;
  stroke-linecap: round;
}
.knob-readout {
  margin-top: -2px;
  font-size: 0.85rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.knob-unit {
  margin-left: 2px;
  font-size: 0.7rem;
  font-weight: 400;
  opacity: 0.7;
}
.knob-label {
  max-width: 100%;
  overflow: hidden;
  font-size: 0.72rem;
  opacity: 0.75;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
