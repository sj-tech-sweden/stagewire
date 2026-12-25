<template>
  <!--
    Pick one physical socket (issue #263): device -> port -> socket. Each socket shows whether it is
    free and who holds it, so the user sees a conflict before making it. The rows come from GET
    /graph/sockets (see utils/patching.js); the parent loads them once and passes them in, so
    several pickers on one form share one request.
  -->
  <div
    class="socket-picker"
    data-testid="socket-picker"
  >
    <q-select
      v-if="!fixedDevice"
      :model-value="deviceId"
      :options="deviceOptions"
      option-value="id"
      option-label="name"
      emit-value
      map-options
      dense
      outlined
      :label="label || t('patching.device')"
      data-testid="socket-picker-device"
      @update:model-value="pickDevice"
    />

    <template v-if="deviceId">
      <!-- ports: chips with "used/n" on a wide screen, a select on a phone -->
      <q-select
        v-if="$q.screen.lt.sm || ports.length > 8"
        :model-value="portId"
        :options="ports"
        option-value="port_id"
        :option-label="portOptionLabel"
        emit-value
        map-options
        dense
        outlined
        class="q-mt-sm"
        :label="t('patching.port')"
        data-testid="socket-picker-port"
        @update:model-value="pickPort"
      />
      <div
        v-else
        class="row q-gutter-xs q-mt-sm"
      >
        <q-chip
          v-for="p in ports"
          :key="p.port_id"
          clickable
          dense
          square
          :outline="p.port_id !== portId"
          :color="p.port_id === portId ? 'primary' : undefined"
          :text-color="p.port_id === portId ? 'white' : undefined"
          :data-testid="`socket-picker-port-${p.port_id}`"
          @click="pickPort(p.port_id)"
        >
          {{ p.label }}
          <EcStatusChip
            class="q-ml-xs"
            :label="`${p.used}/${p.count}`"
            :tone="p.used >= p.count ? 'danger' : 'neutral'"
          />
        </q-chip>
      </div>
      <div
        v-if="!ports.length"
        class="text-caption text-grey-6 q-mt-sm"
        data-testid="socket-picker-no-ports"
      >
        {{ direction === 'out' ? t('patching.noOutputs') : t('patching.noInputs') }}
      </div>
      <!-- a chosen socket can always be taken off again (a speaker whose output is not used); a
           button, not a second tap on the socket, so it is plain on a phone -->
      <q-btn
        v-if="modelValue"
        flat
        dense
        no-caps
        size="sm"
        icon="close"
        color="grey-5"
        class="q-mt-xs"
        :label="direction === 'out' ? t('patching.noOutput') : t('patching.noInput')"
        data-testid="socket-picker-clear"
        @click="emit('update:modelValue', null)"
      />

      <template v-if="port">
        <div
          v-if="port.count > 16"
          class="row items-center q-gutter-sm q-mt-sm"
        >
          <q-input
            v-model="search"
            dense
            outlined
            clearable
            class="col"
            :placeholder="t('patching.searchSockets')"
            :aria-label="t('patching.searchSockets')"
            data-testid="socket-picker-search"
          />
          <q-pagination
            v-if="pages > 1"
            v-model="page"
            :max="pages"
            :max-pages="5"
            boundary-numbers
            direction-links
            dense
            data-testid="socket-picker-pager"
          />
        </div>
        <div
          class="socket-grid q-mt-sm"
          data-testid="socket-picker-grid"
        >
          <q-btn
            v-for="s in pagedSockets"
            :key="s.socket"
            dense
            no-caps
            unelevated
            size="sm"
            class="socket-btn"
            :outline="!isSelected(s) && !isTaken(s)"
            :color="isSelected(s) ? 'primary' : isTaken(s) ? 'grey-8' : undefined"
            :title="s.taken ? occupantsText(s) : undefined"
            :aria-pressed="isSelected(s)"
            :data-testid="`socket-picker-socket-${s.socket}`"
            :data-taken="isTaken(s) ? 'true' : 'false'"
            @click="pickSocket(s)"
          >
            <div class="column items-center no-wrap">
              <span>{{ s.socket }}</span>
              <span
                v-if="s.taken"
                class="socket-name text-caption"
                data-testid="socket-picker-holder"
              >{{ occupantsText(s) }}</span>
            </div>
            <q-badge
              v-if="s.shared"
              floating
              color="warning"
              text-color="black"
              data-testid="socket-picker-shared"
            >
              {{ t('console.splitBadge', { n: s.occupants.length }) }}
            </q-badge>
          </q-btn>
        </div>
        <div class="text-caption text-grey-6 q-mt-xs">
          {{ t('patching.pickerHint') }}
        </div>
      </template>
    </template>
  </div>
</template>

<script setup>
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import { computed, ref, watch } from 'vue';
import { useQuasar } from 'quasar';
import { useI18n } from 'vue-i18n';
import {
  filterSockets,
  occupantsText,
  ownedBy,
  refOf,
  sameSocket,
  socketDevices,
  socketRows,
} from '@/utils/patching';
import { pageOf } from '@/utils/workspace';

const props = defineProps({
  // { device_id, port_id, socket } or null
  modelValue: { type: Object, default: null },
  // rows of GET /graph/sockets (all of the job, or at least the devices to offer)
  sockets: { type: Array, default: () => [] },
  // 'in' (a socket the signal enters) or 'out' (one it leaves)
  direction: { type: String, default: 'in' },
  // lock the device (the inspected device's own side): only port and socket are picked
  fixedDevice: { type: String, default: null },
  // offer only these devices (e.g. the ones in a chain); null = every device with sockets
  deviceIds: { type: Array, default: null },
  // the channel / bus / cable being patched: its own sockets are not shown as taken
  ownerId: { type: String, default: null },
  label: { type: String, default: '' },
  // sockets picked as one (a stereo pair 2, LCR 3): a tap on 11 picks 11-12, and the whole run is
  // shown selected. The value stays the first socket; a run never starts past the end of the port.
  span: { type: Number, default: 1 },
});
const emit = defineEmits(['update:modelValue']);

const $q = useQuasar();
const { t } = useI18n();
const PAGE = 64;

const deviceOptions = computed(() => {
  const all = socketDevices(props.sockets, props.direction);
  return props.deviceIds ? all.filter((d) => props.deviceIds.includes(d.id)) : all;
});
// the picked device and port stay picked while the user browses, even before a socket is chosen
const pickedDevice = ref(props.modelValue?.device_id || null);
const pickedPort = ref(props.modelValue?.port_id || null);
const deviceId = computed(() => props.fixedDevice || pickedDevice.value);
const ports = computed(() => socketRows(props.sockets, deviceId.value, props.direction));
const portId = computed(() => {
  if (ports.value.some((p) => p.port_id === pickedPort.value)) return pickedPort.value;
  return ports.value.length === 1 ? ports.value[0].port_id : null;
});
const port = computed(() => ports.value.find((p) => p.port_id === portId.value) || null);

watch(
  () => props.modelValue,
  (value) => {
    if (value?.device_id) pickedDevice.value = value.device_id;
    if (value?.port_id) pickedPort.value = value.port_id;
  },
);

const search = ref('');
const page = ref(1);
const filtered = computed(() => filterSockets(port.value?.sockets, search.value));
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / PAGE)));
const pagedSockets = computed(() => pageOf(filtered.value, Math.min(page.value, pages.value), PAGE));
watch([portId, search], () => {
  // open on the page that holds the chosen socket, else the first
  const at = filtered.value.findIndex((s) => sameSocket(s, props.modelValue));
  page.value = at >= 0 ? Math.floor(at / PAGE) + 1 : 1;
});

const portOptionLabel = (p) => (p ? `${p.label} (${p.used}/${p.count})` : '');
const isSelected = (s) => {
  const v = props.modelValue;
  if (props.span <= 1 || !v) return sameSocket(s, v);
  const first = Number(v.socket) || 1;
  return s.device_id === v.device_id && s.port_id === v.port_id && s.socket >= first && s.socket < first + props.span;
};
// the thing being patched holding the socket itself is not "taken" for it
const isTaken = (s) => s.taken && !ownedBy(s, props.ownerId);

function pickDevice(id) {
  pickedDevice.value = id;
  pickedPort.value = null;
  search.value = '';
  // a device with one single-socket port (a mic, a DI) has nothing left to choose: pick it
  const only = ports.value.length === 1 && ports.value[0].count === 1 ? ports.value[0] : null;
  emit('update:modelValue', only ? refOf(only.sockets[0]) : null);
}
function pickPort(id) {
  pickedPort.value = id;
  search.value = '';
  const only = ports.value.find((p) => p.port_id === id);
  // a single-socket port is the socket: picking the port picks it
  if (only?.count === 1) pickSocket(only.sockets[0]);
  // a socket chosen on another port no longer applies
  else if (props.modelValue && props.modelValue.port_id !== id) emit('update:modelValue', null);
}
// A taken socket can be picked too: the write then asks whether to move its holder here.
function pickSocket(s) {
  if (props.span > 1 && port.value) {
    const start = Math.max(1, Math.min(s.socket, port.value.count - props.span + 1));
    const row = port.value.sockets.find((x) => x.socket === start) || s;
    emit('update:modelValue', refOf(row));
    return;
  }
  emit('update:modelValue', refOf(s));
}
</script>

<style scoped>
/* the same look as the soft patch grid in ConsolePanel */
.socket-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(84px, 1fr));
  gap: 4px;
}
.socket-btn { min-height: 40px; }
.socket-name { max-width: 7.5em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; opacity: 0.85; }
</style>
