<template>
  <svg
    ref="svg"
    class="eq"
    :viewBox="`0 0 ${W} ${H}`"
    role="group"
    :aria-label="label"
    :data-testid="testid"
    @pointermove="move"
    @pointerup="up"
    @pointercancel="up"
  >
    <!-- frequency grid (log) -->
    <g class="eq-grid">
      <template
        v-for="mark in freqMarks"
        :key="mark.freq"
      >
        <line
          :x1="OX + freqToX(mark.freq, PW)"
          :y1="OY"
          :x2="OX + freqToX(mark.freq, PW)"
          :y2="OY + PH"
        />
        <text
          :x="OX + freqToX(mark.freq, PW)"
          :y="H - 4"
          text-anchor="middle"
        >{{ mark.text }}</text>
      </template>
      <!-- gain grid -->
      <template
        v-for="db in gainMarks"
        :key="db"
      >
        <line
          :class="{ 'eq-zero': db === 0 }"
          :x1="OX"
          :y1="OY + gainY(db)"
          :x2="OX + PW"
          :y2="OY + gainY(db)"
        />
        <text
          :x="OX - 4"
          :y="OY + gainY(db) + 3"
          text-anchor="end"
        >{{ db }}</text>
      </template>
    </g>

    <!-- the summed response -->
    <path
      :d="areaPath"
      class="eq-area"
    />
    <path
      :d="linePath"
      class="eq-line"
    />

    <!-- one handle per band: drag for frequency and gain, wheel (or the Q knob) for width -->
    <g
      v-for="band in bands"
      :key="band.index"
    >
      <circle
        :cx="OX + freqToX(band.freq, PW)"
        :cy="OY + gainY(band.gain)"
        :r="band.index === selected ? 11 : 9"
        :class="['eq-dot', `eq-band-${band.index % 4}`, { 'is-selected': band.index === selected, 'is-off': band.on === false }]"
        tabindex="0"
        role="slider"
        :aria-label="`${t('presets.editor.band', { n: band.index + 1 })}: ${Math.round(band.freq)} Hz, ${band.gain.toFixed(1)} dB`"
        :aria-valuenow="band.gain"
        :data-testid="`eq-band-${band.index}`"
        @pointerdown.prevent="down($event, band)"
        @wheel.prevent="wheel($event, band)"
        @keydown="key($event, band)"
        @focus="emit('select', band.index)"
      />
      <text
        :x="OX + freqToX(band.freq, PW)"
        :y="OY + gainY(band.gain) + 4"
        text-anchor="middle"
        class="eq-dot-num"
        pointer-events="none"
      >{{ band.index + 1 }}</text>
    </g>
  </svg>
</template>

<script setup>
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { clamp, eqCurve, freqToX, FREQ_MAX, FREQ_MIN, gainToY, xToFreq, yToGain } from '@/utils/mixerGraphs';

const props = defineProps({
  // [{ index, freq, gain, q, on }] with the console's numbers
  bands: { type: Array, default: () => [] },
  selected: { type: Number, default: 0 },
  gainMin: { type: Number, default: -15 },
  gainMax: { type: Number, default: 15 },
  qMin: { type: Number, default: 0.1 },
  qMax: { type: Number, default: 10 },
  label: { type: String, default: '' },
  testid: { type: String, default: '' },
});
const emit = defineEmits(['select', 'change']);
const { t } = useI18n();

// A fixed drawing space; the SVG scales to its container, so it is the same on a phone.
const W = 620;
const H = 215;
const OX = 34;
const OY = 8;
const PW = W - OX - 8;
const PH = H - OY - 20;

const svg = ref(null);
const gainY = (db) => gainToY(db, PH, props.gainMin, props.gainMax);

const freqMarks = [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000].map((freq) => ({
  freq,
  text: freq >= 1000 ? `${freq / 1000}k` : `${freq}`,
}));
const gainMarks = computed(() => {
  const span = props.gainMax - props.gainMin;
  const step = span <= 18 ? 3 : span <= 36 ? 6 : 12;
  const marks = [];
  for (let db = Math.ceil(props.gainMin / step) * step; db <= props.gainMax; db += step) marks.push(db);
  return marks;
});

const curve = computed(() =>
  eqCurve(props.bands.filter((b) => b.on !== false).map((b) => ({ freq: b.freq, gain: b.gain, q: b.q }))),
);
const points = computed(() =>
  curve.value.map((p) => [OX + freqToX(p.freq, PW), OY + gainY(p.db)]),
);
const linePath = computed(() =>
  points.value.map(([x, y], i) => `${i ? 'L' : 'M'} ${x.toFixed(1)} ${y.toFixed(1)}`).join(' '),
);
const areaPath = computed(() => {
  if (!points.value.length) return '';
  const zero = OY + gainY(0);
  const first = points.value[0];
  const last = points.value.at(-1);
  return `${linePath.value} L ${last[0].toFixed(1)} ${zero} L ${first[0].toFixed(1)} ${zero} Z`;
});

// --- interaction ---------------------------------------------------------------------------------

let dragging = null;
function toPlot(event) {
  const box = svg.value.getBoundingClientRect();
  const x = ((event.clientX - box.left) / box.width) * W - OX;
  const y = ((event.clientY - box.top) / box.height) * H - OY;
  return { x, y };
}
function down(event, band) {
  emit('select', band.index);
  svg.value.setPointerCapture?.(event.pointerId);
  dragging = band.index;
}
function move(event) {
  if (dragging === null) return;
  const { x, y } = toPlot(event);
  emit('change', {
    index: dragging,
    freq: clamp(xToFreq(x, PW), FREQ_MIN, FREQ_MAX),
    gain: yToGain(y, PH, props.gainMin, props.gainMax),
  });
}
function up() {
  dragging = null;
}
function wheel(event, band) {
  const factor = event.deltaY < 0 ? 1.1 : 1 / 1.1;
  emit('change', { index: band.index, q: clamp(band.q * factor, props.qMin, props.qMax) });
}
function key(event, band) {
  const gainStep = event.shiftKey ? 0.1 : 0.5;
  const moves = {
    ArrowUp: { gain: band.gain + gainStep },
    ArrowDown: { gain: band.gain - gainStep },
    ArrowRight: { freq: band.freq * (event.shiftKey ? 1.01 : 1.05) },
    ArrowLeft: { freq: band.freq / (event.shiftKey ? 1.01 : 1.05) },
  };
  if (event.key in moves) {
    event.preventDefault();
    emit('change', { index: band.index, ...moves[event.key] });
  }
}
</script>

<style scoped>
.eq {
  display: block;
  width: 100%;
  border: 1px solid rgba(128, 128, 128, 0.35);
  border-radius: 6px;
  background: rgba(128, 128, 128, 0.06);
  touch-action: none; /* dragging a band on a phone must not scroll the page */
}
.eq-grid line {
  stroke: rgba(128, 128, 128, 0.2);
}
.eq-grid .eq-zero {
  stroke: rgba(128, 128, 128, 0.55);
}
.eq-grid text {
  fill: currentcolor;
  font-size: 10px;
  opacity: 0.6;
}
.eq-area {
  fill: var(--q-primary);
  opacity: 0.15;
}
.eq-line {
  fill: none;
  stroke: var(--q-primary);
  stroke-width: 2.5;
}
.eq-dot {
  cursor: grab;
  stroke: #fff;
  stroke-width: 1.5;
  outline: none;
}
.eq-dot.is-selected {
  stroke-width: 3;
}
.eq-dot.is-off {
  opacity: 0.35;
}
.eq-dot:focus-visible {
  stroke: currentcolor;
  stroke-width: 3;
}
.eq-band-0 {
  fill: #e53935;
}
.eq-band-1 {
  fill: #fb8c00;
}
.eq-band-2 {
  fill: #43a047;
}
.eq-band-3 {
  fill: #1e88e5;
}
.eq-dot-num {
  fill: #fff;
  font-size: 11px;
  font-weight: 700;
}
</style>
