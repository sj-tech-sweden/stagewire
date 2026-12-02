<template>
  <svg
    class="curve"
    :viewBox="`0 0 ${size} ${size}`"
    role="img"
    :aria-label="label"
    :data-testid="testid"
  >
    <!-- grid every 12 dB, the diagonal is "output = input" (no processing) -->
    <g class="curve-grid">
      <template
        v-for="level in grid"
        :key="level"
      >
        <line
          :x1="px(level)"
          y1="0"
          :x2="px(level)"
          :y2="size"
        />
        <line
          x1="0"
          :y1="py(level)"
          :x2="size"
          :y2="py(level)"
        />
      </template>
    </g>
    <line
      :x1="px(low)"
      :y1="py(low)"
      :x2="px(high)"
      :y2="py(high)"
      class="curve-unity"
    />
    <path
      :d="path"
      class="curve-line"
    />
    <!-- the threshold: where the line leaves the diagonal -->
    <circle
      :cx="px(thr)"
      :cy="py(outAtThr)"
      r="5"
      class="curve-thr"
    />
    <text
      x="4"
      :y="size - 4"
      class="curve-axis"
    >
      {{ low }} dB
    </text>
    <text
      :x="size - 4"
      :y="size - 4"
      class="curve-axis"
      text-anchor="end"
    >
      in
    </text>
    <text
      x="4"
      y="12"
      class="curve-axis"
    >
      out
    </text>
  </svg>
</template>

<script setup>
import { computed } from 'vue';
import { compressorOutDb, gateOutDb, transferCurve } from '@/utils/mixerGraphs';

const props = defineProps({
  kind: { type: String, default: 'comp' }, // 'comp' | 'gate'
  thr: { type: Number, default: -20 },
  ratio: { type: Number, default: 1 },
  knee: { type: Number, default: 0 },
  makeup: { type: Number, default: 0 },
  range: { type: Number, default: 30 },
  low: { type: Number, default: -60 },
  high: { type: Number, default: 0 },
  label: { type: String, default: '' },
  testid: { type: String, default: '' },
});

const size = 200;
// The vertical axis shows the same span as the horizontal one so unity is a true 45-degree line;
// makeup gain or a deep gate range can push the curve off the top or bottom, so it is clipped.
const span = computed(() => props.high - props.low);
const px = (level) => ((level - props.low) / span.value) * size;
const py = (level) => size - ((Math.min(Math.max(level, props.low), props.high) - props.low) / span.value) * size;

const fn = computed(() =>
  props.kind === 'gate'
    ? (inDb) => gateOutDb(inDb, { thr: props.thr, range: props.range })
    : (inDb) =>
        compressorOutDb(inDb, {
          thr: props.thr,
          ratio: props.ratio,
          knee: props.knee,
          makeup: props.makeup,
        }),
);
const path = computed(() =>
  transferCurve(fn.value, props.low, props.high)
    .map((p, i) => `${i ? 'L' : 'M'} ${px(p.input).toFixed(1)} ${py(p.output).toFixed(1)}`)
    .join(' '),
);
const outAtThr = computed(() => fn.value(props.thr));
const grid = computed(() => {
  const out = [];
  for (let level = props.low; level <= props.high; level += 12) out.push(level);
  return out;
});
</script>

<style scoped>
.curve {
  width: 100%;
  max-width: 220px;
  aspect-ratio: 1;
  border: 1px solid rgba(128, 128, 128, 0.35);
  border-radius: 6px;
  background: rgba(128, 128, 128, 0.06);
}
.curve-grid line {
  stroke: rgba(128, 128, 128, 0.2);
}
.curve-unity {
  stroke: rgba(128, 128, 128, 0.5);
  stroke-dasharray: 4 4;
}
.curve-line {
  fill: none;
  stroke: var(--q-primary);
  stroke-width: 2.5;
}
.curve-thr {
  fill: var(--q-primary);
  stroke: #fff;
  stroke-width: 1.5;
}
.curve-axis {
  fill: currentcolor;
  font-size: 9px;
  opacity: 0.6;
}
</style>
