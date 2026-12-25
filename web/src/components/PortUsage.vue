<template>
  <div
    v-if="usage.length"
    data-testid="port-usage"
  >
    <div class="text-subtitle2">
      {{ t('devices.portUsage') }}
    </div>
    <div
      v-for="port in usage"
      :key="port.id"
      class="row items-center q-gutter-xs q-mt-xs"
      data-testid="port-usage-row"
    >
      <div
        class="text-caption ellipsis"
        style="width: 96px"
      >
        {{ port.direction === 'out' ? t('devices.directionOut') : t('devices.directionIn') }}
        · {{ port.connector || port.id }}
      </div>
      <q-linear-progress
        :value="Math.min(1, port.used / (port.capacity || 1))"
        :color="port.direction === 'out' ? 'secondary' : 'primary'"
        class="col"
        style="height: 8px"
      />
      <div class="text-caption">
        {{ port.used }}/{{ port.capacity }}
      </div>
      <EcStatusChip
        v-if="port.used >= port.capacity"
        tone="danger"
      >
        {{ t('devices.full') }}
      </EcStatusChip>
    </div>
  </div>
</template>

<script setup>
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';
import { useGraphStore } from '@/stores/graph';
import { portUsage } from '@/utils/workspace';
import { socketUsage } from '@/utils/patching';

// How much of each port of one device is used (used / capacity, and a "full" badge). Shared by the
// inspector and the device dialog, so it is found from either. Given the job's socket rows (GET
// /graph/sockets, issue #263) it counts occupied sockets, the same occupancy every patch is checked
// against, so chain hops and soft patches count too; without them it counts the graph's edges.
const props = defineProps({
  device: { type: Object, default: null },
  sockets: { type: Array, default: null },
});
const { t } = useI18n();
const graph = useGraphStore();
const usage = computed(() => {
  if (props.sockets) {
    const counted = socketUsage(props.device, props.sockets);
    // ports outside the socket model (power, data, DMX) still count by their edges
    const seen = new Set(counted.map((p) => p.id));
    return [...counted, ...portUsage(props.device, graph.edges).filter((p) => !seen.has(p.id))];
  }
  return portUsage(props.device, graph.edges);
});
</script>
