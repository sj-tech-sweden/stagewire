<template>
  <div
    class="display-meter"
    :class="{ 'is-stale': stale }"
    data-testid="display-meter"
    :data-level="stale ? '' : level"
    :data-peak="held ? held.db : ''"
    role="meter"
    :aria-valuemin="METER_FLOOR_DB"
    :aria-valuemax="METER_FULL_SCALE_DB"
    :aria-valuenow="stale || level == null ? undefined : level"
  >
    <span
      v-for="index in METER_SEGMENTS"
      :key="index"
      class="display-meter-seg"
      :class="[
        `is-${segmentZone(index - 1)}`,
        { 'is-lit': !stale && index - 1 <= lit, 'is-peak': !stale && index - 1 === peakSegment },
      ]"
    />
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue';
import {
  METER_FLOOR_DB,
  METER_FULL_SCALE_DB,
  METER_SEGMENTS,
  holdPeak,
  segmentFor,
  segmentZone,
} from '@/utils/displayMeter';

// A segmented level meter with peak hold, for the display screens (issue #341). The level and the
// peak come from Link; the hold is kept here, per meter, so it needs no extra messages.
const props = defineProps({
  level: { type: Number, default: null },
  peak: { type: Number, default: null },
  stale: { type: Boolean, default: true },
});

const held = ref(null);
// Re-evaluated on every new reading (Link repeats a steady level each second), which is also what
// lets a held peak run out.
watch(
  () => [props.peak, props.level, props.stale],
  () => {
    held.value = props.stale ? null : holdPeak(held.value, props.peak, Date.now());
  },
  { immediate: true },
);

const lit = computed(() => segmentFor(props.level));
const peakSegment = computed(() => (held.value ? segmentFor(held.value.db) : -1));
</script>

<style scoped>
.display-meter {
  display: flex;
  gap: 2px;
  align-items: stretch;
  height: 0.9em;
  min-width: 6em;
}
.display-meter-seg {
  flex: 1;
  border-radius: 2px;
  background: rgba(255, 255, 255, 0.08);
}
.display-meter-seg.is-green.is-lit,
.display-meter-seg.is-green.is-peak {
  background: #35a853;
}
.display-meter-seg.is-amber.is-lit,
.display-meter-seg.is-amber.is-peak {
  background: #f2c037;
}
.display-meter-seg.is-red.is-lit,
.display-meter-seg.is-red.is-peak {
  background: #c10015;
}
/* The held peak is one segment, dimmer than the live bar, so the two can be told apart. */
.display-meter-seg.is-peak:not(.is-lit) {
  opacity: 0.6;
}
/* No fresh reading: grey and dashed, so it never reads as a silent channel. */
.display-meter.is-stale .display-meter-seg {
  background: transparent;
  border: 1px dashed rgba(255, 255, 255, 0.2);
}
</style>
