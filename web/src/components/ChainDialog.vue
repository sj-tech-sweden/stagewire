<template>
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card
      :class="['chain-card column no-wrap', { 'chain-card--full': $q.screen.lt.sm }]"
    >
      <q-card-section>
        <div class="text-h6">
          {{ title }}
        </div>
        <div class="text-caption text-grey-6">
          {{ t(hintKey) }}
        </div>
      </q-card-section>
      <div class="dialog-body">
        <q-card-section
          v-if="direct.length"
          class="q-pt-none"
          data-testid="chain-direct"
        >
          <div class="text-caption text-grey-6 q-mb-xs">
            {{ t('workspace.directConnections') }}
          </div>
          <div
            v-for="(line, i) in direct"
            :key="i"
            class="text-body2"
          >
            {{ line }}
          </div>
        </q-card-section>
        <q-card-section class="q-pt-none">
          <template
            v-for="(step, i) in steps"
            :key="i"
          >
            <div
              v-if="!step.hidden"
              class="row q-col-gutter-xs items-center q-mb-md chain-step"
              :class="{ 'chain-step-soft': isSoftPatched(i) }"
              data-testid="chain-step"
            >
              <div class="col-auto text-grey-6">
                {{ displayedNumber(i) }}
              </div>
              <!-- The soft-patched hop (the socket feeding the mixer strip, or the output a bus leaves
               by) is an ordinary step (issue #263): its socket is edited here or in the Soft patch tab,
               and the server keeps a channel's soft-patched hop at the strip end. The badge says so. -->
              <div
                v-if="isSoftPatched(i)"
                class="col-12 row items-center q-gutter-sm"
              >
                <q-badge
                  color="primary"
                  data-testid="chain-soft-patch-badge"
                >
                  {{ t('workspace.softPatchBadge', { label: softLabel(step) }) }}
                </q-badge>
                <q-btn
                  flat
                  dense
                  no-caps
                  size="sm"
                  icon="settings_input_component"
                  :label="t('workspace.changeInSoftPatch')"
                  data-testid="chain-change-soft-patch"
                  @click="emit('open-soft-patch')"
                />
              </div>
              <q-select
                v-model="step.device_id"
                class="col"
                dense
                outlined
                emit-value
                map-options
                use-input
                input-debounce="0"
                :options="filtered"
                :label="t('workspace.stepDevice')"
                :hint="isNewDeviceValue(step.device_id) ? t('workspace.newDeviceHint') : ''"
                :display-value="stepDeviceLabel(step)"
                data-testid="chain-device"
                @filter="filterDevices"
                @update:model-value="clearSockets(step)"
              >
                <template #option="scope">
                  <q-item
                    v-bind="scope.itemProps"
                    :data-testid="scope.opt.create ? 'chain-device-create' : undefined"
                  >
                    <q-item-section
                      v-if="scope.opt.create"
                      avatar
                    >
                      <q-icon
                        name="add_circle"
                        color="primary"
                      />
                    </q-item-section>
                    <q-item-section>
                      <q-item-label>{{ scope.opt.label }}</q-item-label>
                    </q-item-section>
                  </q-item>
                </template>
              </q-select>
              <q-btn
                flat
                dense
                round
                icon="edit"
                class="tap-target"
                :disable="!step.device_id || isNewDeviceValue(step.device_id)"
                :aria-label="t('workspace.editDevice')"
                data-testid="chain-edit-device"
                @click="editedId = step.device_id"
              >
                <q-tooltip>{{ t('workspace.editDevice') }}</q-tooltip>
              </q-btn>
              <StockwireProductPicker
                v-if="contextKind === 'job' && stockwire.isEnabled"
                class="col-12 col-sm-4"
                :model-value="null"
                own
                :label="t('workspace.stepFromStockwire')"
                :hint="''"
                data-testid="chain-stockwire"
                @update:model-value="(p) => addFromStockwire(step, p)"
              />
              <div class="col-auto">
                <q-btn
                  flat
                  dense
                  round
                  icon="arrow_upward"
                  :disable="i === 0 || branching"
                  :aria-label="t('workspace.stepUp')"
                  @click="move(i, -1)"
                />
                <q-btn
                  flat
                  dense
                  round
                  icon="arrow_downward"
                  :disable="i === steps.length - 1 || branching"
                  :aria-label="t('workspace.stepDown')"
                  @click="move(i, 1)"
                />
                <q-btn
                  flat
                  dense
                  round
                  color="negative"
                  icon="close"
                  :aria-label="t('workspace.remove')"
                  @click="steps.splice(i, 1)"
                />
              </div>
              <div class="col-12 chain-fields-gap" />
              <template
                v-for="field in fields"
                :key="field.key"
              >
                <ConnectorSelect
                  v-if="field.key === 'connector'"
                  v-model="step.connector"
                  class="col-6 col-sm"
                  :label="t(field.label)"
                  :data-testid="`chain-${field.key}`"
                />
                <q-input
                  v-else
                  v-model="step[field.key]"
                  class="col-6 col-sm"
                  dense
                  outlined
                  :label="t(field.label)"
                  :data-testid="`chain-${field.key}`"
                />
              </template>
              <q-select
                v-if="busChannels.length"
                v-model="step.bus_connector"
                class="col-6 col-sm"
                dense
                outlined
                clearable
                use-input
                hide-selected
                fill-input
                new-value-mode="add-unique"
                input-debounce="0"
                :options="busChannels"
                :label="t('workspace.busChannel')"
                data-testid="chain-bus-channel"
                @new-value="(v, done) => done(v.trim(), 'add-unique')"
              />
              <q-select
                v-if="branching && i > 0"
                v-model="step.parent_index"
                class="col-6 col-sm"
                dense
                outlined
                emit-value
                map-options
                clearable
                :options="parentOptions(i)"
                :label="t('workspace.stepFrom')"
                data-testid="chain-from-step"
              />
              <!-- exact sockets (issue #263): where the signal arrives at this device, and where it
                   leaves the device before it; folded away so a long chain stays short on a phone -->
              <q-expansion-item
                v-if="socketsOn && step.device_id && !isNewDeviceValue(step.device_id)"
                class="col-12"
                dense
                dense-toggle
                icon="settings_input_component"
                header-class="q-px-none text-caption"
                :label="socketSummary(step, i)"
                data-testid="chain-sockets"
              >
                <div class="row q-col-gutter-sm q-pt-xs">
                  <!-- signal order: audio In then Out (same device), video Out (parent) then In -->
                  <div
                    v-if="fromDevice(i)"
                    :class="['col-12 col-sm-6', { 'order-last': !video }]"
                  >
                    <div class="text-caption text-grey-6 q-mb-xs">
                      {{ t('patching.stepOut', { name: deviceName(fromDevice(i)) }) }}
                    </div>
                    <SocketPicker
                      :model-value="outRef(step, i)"
                      :sockets="sockets"
                      direction="out"
                      :fixed-device="fromDevice(i)"
                      :owner-id="ownerId"
                      data-testid="chain-out-socket"
                      @update:model-value="(r) => setOut(step, i, r)"
                    />
                  </div>
                  <div class="col-12 col-sm-6">
                    <div class="text-caption text-grey-6 q-mb-xs">
                      {{ t('patching.stepIn', { name: deviceName(step.device_id) }) }}
                    </div>
                    <SocketPicker
                      :model-value="inRef(step)"
                      :sockets="sockets"
                      direction="in"
                      :fixed-device="step.device_id"
                      :owner-id="ownerId"
                      data-testid="chain-in-socket"
                      @update:model-value="(r) => setIn(step, r)"
                    />
                  </div>
                </div>
              </q-expansion-item>
            </div>
          </template>
          <q-btn
            flat
            no-caps
            icon="add"
            :label="t('workspace.addStep')"
            data-testid="chain-add-step"
            @click="addStep"
          />
        </q-card-section>
      </div>
      <q-card-actions align="right">
        <q-btn
          v-close-popup
          flat
          no-caps
          :label="t('common.cancel')"
        />
        <q-btn
          color="primary"
          no-caps
          :disable="saving || steps.some((s) => !s.device_id)"
          :loading="saving"
          :label="t('workspace.save')"
          data-testid="chain-save"
          @click="save"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
  <DeviceEditDialog
    :model-value="!!editedId"
    :device="editedDevice"
    :job-id="jobId"
    :venue-id="venueId"
    @update:model-value="(v) => !v && (editedId = null)"
  />
</template>

<script setup>
import { apiErrorText } from '@/utils/errors';
import { computed, nextTick, ref, watch } from 'vue';
import ConnectorSelect from '@/components/ConnectorSelect.vue';
import DeviceEditDialog from '@/components/DeviceEditDialog.vue';
import StockwireProductPicker from '@/components/StockwireProductPicker.vue';
import SocketPicker from '@/components/SocketPicker.vue';
import { useGraphStore } from '@/stores/graph';
import {
  chainDeviceOptions,
  findDeviceByName,
  isNewDeviceValue,
  newChainDeviceBody,
  newDeviceName,
} from '@/utils/workspace';
import { useStockwireStore } from '@/stores/stockwire';
import { useQuasar } from 'quasar';
import { useI18n } from 'vue-i18n';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  title: { type: String, default: '' },
  initial: { type: Array, default: () => [] },
  // {device_id, label, ...} of a channel's soft-patched hop (see softPatchInfo): the last step on
  // that device gets the soft patch badge
  lock: { type: Object, default: null },
  // Cables made outside the chain (in the inspector), shown read-only so the endpoints are visible.
  direct: { type: Array, default: () => [] },
  devices: { type: Array, default: () => [] },
  jobId: { type: String, default: '' },
  venueId: { type: String, default: '' },
  branching: { type: Boolean, default: false },
  // the channels of the bus an output chain feeds (L, R, C, Sub ...); empty for other chains
  busChannels: { type: Array, default: () => [] },
  // i18n key for the hint line; buses explain that the path runs from the bus to its outputs.
  hintKey: { type: String, default: 'workspace.chainHint' },
  // Name of the source node for chains whose first step is hidden (a bus feeds its own chain).
  sourceLabel: { type: String, default: '' },
  // Exact sockets per step (issue #263): 'audio' (in_port/in_socket, out_port/out_socket on the
  // step's own device) or 'video' (input_port/input_socket on the step's device, source_port/
  // source_socket on the device it comes from). `sockets` are the rows of GET /graph/sockets; with
  // none (a venue base rig) the pickers are hidden and the steps' sockets are sent back unchanged.
  socketMode: { type: String, default: null },
  sockets: { type: Array, default: () => [] },
  // the channel / bus / video node the chain belongs to: its own sockets are not shown as taken
  ownerId: { type: String, default: null },
  fields: {
    type: Array,
    default: () => [
      { key: 'connector', label: 'workspace.stepConnector' },
      { key: 'patch_label', label: 'workspace.stepLabel' },
    ],
  },
});
const emit = defineEmits(['update:modelValue', 'save', 'open-soft-patch']);
const { t } = useI18n();
const graph = useGraphStore();
const stockwire = useStockwireStore();
// A chain can live on a job or a venue base rig; scope graph writes to the right context.
const contextId = computed(() => props.venueId || props.jobId);
const contextKind = computed(() => (props.venueId ? 'venue' : 'job'));
// a step's device can be opened for editing without leaving the chain being edited
const editedId = ref(null);
const editedDevice = computed(() => graph.devices.find((d) => d.id === editedId.value) || null);
const $q = useQuasar();
const steps = ref([]);
const filtered = ref([]);
const saving = ref(false);

const blank = () => ({
  device_id: null,
  connector: '',
  patch_label: '',
  in_port: '',
  in_socket: null,
  out_port: '',
  out_socket: null,
  source_port: '',
  source_socket: null,
  input_port: '',
  input_socket: null,
  bus_connector: '',
  notes: '',
  parent_index: null,
});

// --- sockets (issue #263) -------------------------------------------------------------------------
const socketsOn = computed(() => !!props.socketMode && props.sockets.length > 0);
const video = computed(() => props.socketMode === 'video');
// the keys a step keeps its arrival and its departure socket in
const inKeys = computed(() => (video.value ? ['input_port', 'input_socket'] : ['in_port', 'in_socket']));
const outKeys = computed(() => (video.value ? ['source_port', 'source_socket'] : ['out_port', 'out_socket']));
const lastVisible = computed(() => steps.value.reduce((last, s, i) => (s.hidden ? last : i), -1));
// The device the signal leaves to reach step i, i.e. whose output socket the "Out" picker shows:
// - audio: the step's own device (the socket it leaves by toward the next step), on every step but
//   the last of a channel chain (that one feeds the strip); every step of a branching bus chain;
// - video: the step's parent (the previous step, or "From step" on a branching chain), whose
//   output the step is fed from; a first step / root has none.
function fromDevice(i) {
  const step = steps.value[i];
  if (!step) return null;
  if (!video.value) return props.branching || i < lastVisible.value ? step.device_id : null;
  const parent = props.branching ? steps.value[step.parent_index] : steps.value[i - 1];
  return parent && !parent.hidden && !isNewDeviceValue(parent.device_id) ? parent.device_id : null;
}
const refFrom = (deviceId, [portKey, socketKey], step) =>
  deviceId && step[portKey] ? { device_id: deviceId, port_id: step[portKey], socket: step[socketKey] || 1 } : null;
const inRef = (step) => refFrom(step.device_id, inKeys.value, step);
const outRef = (step, i) => refFrom(fromDevice(i), outKeys.value, step);
function setSocket(step, [portKey, socketKey], ref) {
  step[portKey] = ref?.port_id || '';
  step[socketKey] = ref ? ref.socket || 1 : null;
}
const setIn = (step, ref) => setSocket(step, inKeys.value, ref);
const setOut = (step, i, ref) => setSocket(step, outKeys.value, ref);
// a step moved to another device keeps no socket of the old one
function clearSockets(step) {
  setSocket(step, inKeys.value, null);
  setSocket(step, outKeys.value, null);
}
// "XLR in 3" for a chosen socket (the number only on a port with several sockets)
function refText(ref) {
  if (!ref) return '';
  const row = props.sockets.find((r) => r.device_id === ref.device_id && r.port_id === ref.port_id);
  const many = (Number(row?.sockets) || 1) > 1;
  return `${row?.label || ref.port_id}${many ? ` ${ref.socket || 1}` : ''}`;
}
// The folded line, in signal order (section 8 of the #263 plan): inside a device In -> Out, on a
// cable Out -> In. Audio: the signal arrives at the step's device, then leaves it ("In 7 → Out 2").
// Video: the row is the cable into the step, so the Out is named with the device it leaves
// ("ATEM Out 2 → In 7"); without the name it would read as Out -> In inside one device.
function socketSummary(step, i) {
  const out = outRef(step, i);
  const into = inRef(step);
  const inText = into ? `${t('patching.inShort')} ${refText(into)}` : '';
  const outWho = video.value && out ? `${deviceName(out.device_id)} ` : '';
  const outText = out ? `${outWho}${t('patching.outShort')} ${refText(out)}` : '';
  const parts = (video.value ? [outText, inText] : [inText, outText]).filter(Boolean);
  return parts.length ? parts.join(' → ') : t('patching.noSockets');
}

// The soft-patched hop: a bus's endpoint hops (flagged by busChainEditorSteps) or, for a channel,
// the last step on the soft patch's device.
function isSoftPatched(i) {
  const step = steps.value[i];
  if (step?.softPatched) return true;
  if (!props.lock?.device_id || String(step?.device_id) !== String(props.lock.device_id)) return false;
  return !steps.value.slice(i + 1).some((s) => String(s.device_id) === String(props.lock.device_id));
}
const softLabel = (step) => (step.softPatched ? step.patch_label : props.lock?.label || step.patch_label);
// The picker's devices, plus a typed-but-not-yet-created device of any step so it keeps showing its
// name after it is chosen (it only becomes a real device on Save).
const options = () => [
  ...props.devices.map((d) => ({ label: d.name, value: d.id })),
  ...steps.value
    .filter((s) => isNewDeviceValue(s.device_id))
    .map((s) => ({ label: `${newDeviceName(s.device_id)} (${t('workspace.newDeviceTag')})`, value: s.device_id })),
];

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    steps.value = props.initial.map((s) => ({ ...s }));
    filtered.value = options();
  },
);

// Searching Stockwire from a patch point: the picked product becomes a device in the job (with
// its connectors and power inlet) and is chosen for this step at once.
async function addFromStockwire(step, product) {
  if (!product) return;
  // A venue base rig doesn't mint Stockwire product devices, so the picker is hidden in venue mode.
  if (contextKind.value === 'venue') return;
  try {
    const created = await graph.createDeviceFromProduct(contextId.value, product);
    await nextTick();
    filtered.value = options();
    if (!filtered.value.some((o) => o.value === created.id)) {
      filtered.value = [...filtered.value, { label: created.name, value: created.id }];
    }
    step.device_id = created.id;
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

function filterDevices(value, update) {
  update(() => {
    // typing a name that is not a device offers 'Create "<name>"' first; typing the exact name of an
    // existing device offers just that device (no duplicate is made)
    filtered.value = chainDeviceOptions(options(), value, (text) => t('workspace.createDeviceNamed', { text }));
  });
}

function parentOptions(i) {
  return steps.value.slice(0, i).map((step, index) => ({
    // A hidden first step is the source itself (e.g. the bus), so label it as such.
    label: step.hidden && props.sourceLabel ? props.sourceLabel : `${t('workspace.stepFrom')} ${displayedNumber(index)}`,
    value: index,
  }));
}

// The select's own option list is rebuilt for every search, so a device that is only a typed name
// ("new:Snake 16", not created yet) is no longer among the options once the filter changes; the
// field would then show nothing. Its label is therefore derived from the value itself.
const stepDeviceLabel = (step) =>
  isNewDeviceValue(step.device_id)
    ? `${newDeviceName(step.device_id)} (${t('workspace.newDeviceTag')})`
    : step.device_id
      ? deviceName(step.device_id)
      : '';

const deviceName = (id) => props.devices.find((d) => d.id === id)?.name || graph.devices.find((d) => d.id === id)?.name || '?';

// Hidden steps (e.g. a bus's input hop) don't get a visible number or a parent-picker slot.
const displayedNumber = (i) => steps.value.slice(0, i + 1).filter((s) => !s.hidden).length;

// A new step goes at the end; the server keeps a channel's soft-patched hop at the strip end, and a
// bus's new step can pick its parent ("From step") among all the steps before it.
function addStep() {
  steps.value.push(blank());
}

function move(i, delta) {
  const target = i + delta;
  if (target < 0 || target >= steps.value.length) return;
  const [item] = steps.value.splice(i, 1);
  steps.value.splice(target, 0, item);
}

// A typed device is created when the chain is SAVED, not when it is chosen, so cancelling the dialog
// leaves no stray devices behind. Each step's id is replaced by the new device's id right away, so a
// second press of Save (or a retry after a failure part-way) reuses what was already made instead of
// creating it again. A name that matches an existing device picks that device.
async function materialise() {
  for (const step of steps.value) {
    if (!isNewDeviceValue(step.device_id)) continue;
    const name = newDeviceName(step.device_id);
    const existing = findDeviceByName(props.devices, name) || findDeviceByName(graph.devices, name);
    if (existing) {
      step.device_id = existing.id;
      continue;
    }
    const created = await graph.createAudioDevice(contextId.value, newChainDeviceBody(name));
    step.device_id = created.id;
  }
}

async function save() {
  if (saving.value) return;
  saving.value = true;
  try {
    await materialise();
    emit('save', cleaned());
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    saving.value = false;
  }
}

function cleaned() {
  // the steps' sockets are sent back as they are (picked here, or unchanged), so a save never drops
  // a socket chosen elsewhere; an empty port is "" and an empty socket null
  const socketKeys = !props.socketMode ? [] : [...inKeys.value, ...outKeys.value];
  return steps.value.map((s) => ({
    device_id: s.device_id,
    ...Object.fromEntries(props.fields.map((f) => [f.key, s[f.key] || ''])),
    ...Object.fromEntries(socketKeys.map((k) => [k, k.endsWith('_socket') ? s[k] || null : s[k] || ''])),
    notes: s.notes || '',
    ...(props.busChannels.length ? { bus_connector: s.bus_connector || null } : {}),
    ...(props.branching ? { parent_index: s.parent_index ?? null } : {}),
  }));
}
</script>

<style scoped>
.chain-card {
  width: 860px;
  max-width: 100vw;
  /* A long chain must not push Save off screen: the card is capped to the viewport and only the
     steps in the middle scroll, so the title and the buttons stay in view. */
  max-height: calc(100vh - 32px);
}
.chain-card--full {
  max-height: 100vh;
  height: 100%;
}
.dialog-body {
  flex: 1 1 auto;
  /* min-height 0 lets a flex child shrink below its content so overflow can scroll */
  min-height: 0;
  overflow: auto;
}
.chain-step-soft {
  border-left: 3px solid var(--q-primary);
  padding-left: 8px;
}
</style>
