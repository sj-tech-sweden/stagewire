<template>
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card class="device-card">
      <q-card-section>
        <div class="text-h6">
          {{ node ? t('devices.edit') : t('devices.createDevice') }}
        </div>
      </q-card-section>
      <q-card-section class="q-pt-none q-gutter-sm">
        <StockwireProductPicker
          v-if="stockwire.isEnabled"
          :model-value="null"
          :label="t('devices.fromStockwire')"
          :hint="t('devices.fromStockwireHint')"
          data-testid="device-from-stockwire"
          @update:model-value="importProduct"
        />
        <div
          v-if="canShowAvailability && stockwire.isEnabled"
          class="q-mt-xs"
          data-testid="device-availability"
        >
          <div class="text-subtitle2">
            {{ t('stockwire.availabilityForJob') }}
          </div>
          <div
            v-if="availLoading"
            class="text-caption text-grey-6"
          >
            …
          </div>
          <div
            v-else-if="!availability || !availability.configured"
            class="text-caption text-grey-6"
          >
            {{ t('stockwire.notConfigured') }}
          </div>
          <div
            v-else-if="availability.missing_dates"
            class="text-caption text-grey-6"
          >
            {{ t('stockwire.missingDates') }}
          </div>
          <div
            v-else-if="availabilityItem"
            class="row items-center q-gutter-xs"
          >
            <q-chip
              :color="availabilityItem.short ? 'negative' : 'positive'"
              text-color="white"
              dense
            >
              {{ availabilityItem.short ? t('stockwire.shortBy', { n: availabilityItem.needed - availabilityItem.available }) : t('stockwire.inStock') }}
            </q-chip>
            <span class="text-caption">
              {{ t('stockwire.available') }}: {{ availabilityItem.available }}
              · {{ t('stockwire.needed') }}: {{ availabilityItem.needed }}
              <span v-if="availabilityItem.total || availabilityItem.reserved">
                · {{ t('stockwire.availabilityDetail', { total: availabilityItem.total, reserved: availabilityItem.reserved }) }}
              </span>
            </span>
          </div>
          <div
            v-else
            class="text-caption text-grey-6"
          >
            {{ t('stockwire.availabilityEmpty') }}
          </div>
        </div>
        <div class="row q-col-gutter-sm">
          <q-input
            v-model="form.name"
            class="col-12 col-sm-7"
            dense
            outlined
            :label="t('devices.name')"
            data-testid="device-name"
          />
          <q-select
            v-model="form.device_type"
            class="col-12 col-sm-5"
            dense
            outlined
            emit-value
            map-options
            :options="typeOptions"
            :label="t('devices.type')"
            data-testid="device-type"
          />
        </div>
        <div class="row items-start q-gutter-xs">
          <NotesDisplay
            v-if="form.notes"
            class="col"
            :notes="form.notes"
            :rows="3"
          />
          <q-btn
            dense
            flat
            no-caps
            size="sm"
            :icon="form.notes ? 'edit' : 'add'"
            :label="form.notes ? undefined : t('channels.fieldNotes')"
            :aria-label="t('workspace.editNotes')"
            data-testid="device-edit-notes"
            @click="notesOpen = true"
          />
        </div>

        <PortUsage
          v-if="node"
          :device="node"
          class="q-mt-md"
        />
        <div class="text-subtitle2 q-mt-md">
          {{ t('devices.ports') }}
        </div>
        <div class="text-caption text-grey-6 q-mb-xs">
          {{ t('devices.portsHint') }}
        </div>
        <div
          class="row q-gutter-xs q-mb-sm"
          data-testid="connector-presets"
        >
          <q-chip
            v-for="preset in CONNECTOR_PRESETS"
            :key="preset.label"
            dense
            clickable
            icon="add"
            data-testid="connector-preset"
            @click="form.ports = addConnector(form.ports, preset)"
          >
            {{ preset.label }}
          </q-chip>
        </div>
        <!-- dSnake links, in plain words: what the port is for (to the console, an expander for the
             next box, a monitor feed), instead of a connector row with direction and count. -->
        <div
          class="q-mb-sm"
          data-testid="dsnake-links"
        >
          <div class="text-subtitle2">
            {{ t('devices.dsnake.title') }}
          </div>
          <div class="text-caption text-grey-6">
            {{ isMixerForm ? t('devices.dsnake.hintMixer') : t('devices.dsnake.hint') }}
          </div>
          <div class="text-caption text-grey-6">
            {{ t('devices.dsnake.channelsHint') }}
          </div>
          <q-card
            v-for="group in dsnakeGroups"
            :key="form.ports.indexOf(group)"
            flat
            bordered
            class="q-mt-xs q-pa-sm"
            data-testid="dsnake-link"
          >
            <div class="row q-col-gutter-xs items-start">
              <q-select
                v-model="group.role"
                class="col-12 col-sm-5"
                dense
                outlined
                emit-value
                map-options
                :options="dsnakeRoleOptions"
                :label="t('devices.dsnake.whatFor')"
                data-testid="dsnake-role"
                @update:model-value="(role) => onDsnakeRole(group, role)"
              />
              <q-input
                v-model="group.name"
                class="col-7 col-sm-3"
                dense
                outlined
                :label="t('devices.dsnake.name')"
                data-testid="dsnake-name"
              />
              <q-input
                v-model.number="group.max_cable_m"
                class="col-5 col-sm-3"
                dense
                outlined
                type="number"
                min="0"
                suffix="m"
                :label="t('devices.dsnake.maxCable')"
                data-testid="dsnake-max-cable"
              />
              <div class="col-12 col-sm-1 text-right">
                <q-btn
                  flat
                  dense
                  round
                  color="negative"
                  icon="close"
                  :aria-label="t('workspace.remove')"
                  data-testid="dsnake-remove"
                  @click="form.ports.splice(form.ports.indexOf(group), 1)"
                />
              </div>
              <!-- Channels over the link, always shown and counted per direction as seen from the
                   console: inputs travel stage -> console (microphones), outputs console -> stage
                   (returns, monitors). A number lists those channels as sockets in the soft patch. -->
              <q-input
                v-model.number="group.count_in"
                class="col-6 col-sm-3"
                dense
                outlined
                type="number"
                min="0"
                :label="t('devices.dsnake.channelsIn')"
                data-testid="dsnake-count-in"
              />
              <q-input
                v-model.number="group.count_out"
                class="col-6 col-sm-3"
                dense
                outlined
                type="number"
                min="0"
                :label="t('devices.dsnake.channelsOut')"
                data-testid="dsnake-count-out"
              />
            </div>
            <div class="text-caption text-grey-6 q-mt-xs">
              {{ t(`devices.dsnake.explain.${group.role || 'none'}`) }}
            </div>
          </q-card>
          <div class="row q-gutter-xs q-mt-xs">
            <q-btn
              v-for="kind in dsnakeKinds"
              :key="kind.role"
              outline
              dense
              no-caps
              icon="add"
              data-edit
              :label="t(`devices.dsnake.add.${isMixerForm ? 'mixer_' : ''}${kind.role}`)"
              :data-testid="`dsnake-add-${kind.role}`"
              @click="addDsnake(kind)"
            />
          </div>
        </div>
        <template
          v-for="(port, i) in form.ports"
          :key="i"
        >
          <div
            v-if="!isDsnakeGroup(port)"
            class="row q-col-gutter-xs items-center"
          >
            <q-select
              v-model="port.direction"
              class="col-4 col-sm-3"
              dense
              outlined
              emit-value
              map-options
              :options="[
                { label: t('devices.directionIn'), value: 'in' },
                { label: t('devices.directionOut'), value: 'out' },
                { label: t('devices.directionBoth'), value: 'both' },
              ]"
              :label="t('devices.direction')"
              data-testid="port-direction"
            />
            <ConnectorSelect
              v-model="port.connector"
              class="col-4 col-sm-4"
              :label="t('channels.patchPoint.connector')"
              data-testid="port-connector"
            />
            <q-input
              v-model="port.name"
              class="col-4 col-sm-3"
              dense
              outlined
              :label="t('devices.interfaceName')"
              :placeholder="t('devices.interfaceNameOptional')"
              :hint="isNetworkConnector(port.connector) ? t('devices.interfaceNameHint') : null"
              data-testid="port-name"
            />
            <q-input
              v-model.number="port.count"
              class="col-3 col-sm-2"
              dense
              outlined
              type="number"
              min="0"
              :label="t('devices.count')"
              :hint="isNetworkConnector(port.connector) ? t('devices.countHint') : null"
              data-testid="port-count"
            />
            <q-btn
              flat
              dense
              round
              color="negative"
              icon="close"
              :aria-label="t('workspace.remove')"
              @click="form.ports.splice(i, 1)"
            />
          </div>
        </template>
        <q-btn
          flat
          no-caps
          icon="add"
          data-edit
          :label="t('devices.addPort')"
          data-testid="add-port"
          @click="form.ports.push({ direction: 'in', connector: '', count: 1, name: null })"
        />

        <!-- FreeShow endpoint (issue #195): the device-level target Link verifies against the
             venue's FreeShow instance. Stored in the free-form attributes.freeshow dict. Always
             visible (and tappable on phones) so a binding can be added or cleared on any device. -->
        <div
          class="q-mt-md"
          data-testid="freeshow-binding"
        >
          <div class="text-subtitle2">
            {{ t('devices.freeshow.title') }}
          </div>
          <div class="text-caption text-grey-6 q-mb-xs">
            {{ t('devices.freeshow.hint') }}
          </div>
          <div class="row q-col-gutter-xs">
            <q-input
              v-model="form.freeshow.output_id"
              class="col-12 col-sm-4"
              dense
              outlined
              :label="t('devices.freeshow.outputId')"
              data-testid="freeshow-output-id"
            />
            <q-input
              v-model="form.freeshow.stage_layout"
              class="col-12 col-sm-4"
              dense
              outlined
              :label="t('devices.freeshow.stageLayout')"
              data-testid="freeshow-stage-layout"
            />
            <q-input
              v-model="form.freeshow.show_name"
              class="col-12 col-sm-4"
              dense
              outlined
              :label="t('devices.freeshow.showName')"
              data-testid="freeshow-show-name"
            />
          </div>
        </div>

        <!-- Shure wireless receiver (issue #198, phase 6): a first-class device type. These
             fields write attributes.shure, so the row stays valid for shure-routing / Link. -->
        <div
          v-if="form.device_type === 'wireless_receiver'"
          class="q-mt-md"
          data-testid="shure-receiver-device"
        >
          <div class="text-subtitle2">
            {{ t('shure.title') }}
          </div>
          <div class="row q-col-gutter-xs">
            <q-input
              v-model="form.shure.model"
              class="col-12 col-sm-4"
              dense
              outlined
              :label="t('shure.model')"
              data-testid="shure-device-model"
            />
            <q-input
              v-model="form.shure.ip"
              class="col-12 col-sm-4"
              dense
              outlined
              :label="t('shure.ip')"
              data-testid="shure-device-ip"
            />
            <q-input
              v-model="form.shure.rf_band"
              class="col-12 col-sm-4"
              dense
              outlined
              :label="t('shure.rfBand')"
              data-testid="shure-device-band"
            />
            <q-input
              v-model.number="form.shure.channel_count"
              class="col-6 col-sm-3"
              dense
              outlined
              type="number"
              :min="1"
              :label="t('shure.channelCount')"
              data-testid="shure-device-count"
            />
            <q-input
              v-model.number="form.shure.port"
              class="col-6 col-sm-3"
              dense
              outlined
              type="number"
              :min="1"
              :label="t('shure.port')"
              data-testid="shure-device-port"
            />
          </div>
          <div class="row q-gutter-md q-mt-xs">
            <q-toggle
              v-model="form.shure.dante"
              :label="t('shure.dante')"
              data-testid="shure-device-dante"
            />
            <q-toggle
              v-model="form.shure.encryption"
              :label="t('shure.encryption')"
              data-testid="shure-device-encryption"
            />
          </div>
        </div>

        <div class="row q-col-gutter-sm q-mt-md">
          <q-input
            v-model="form.weight_kg"
            class="col-6"
            dense
            outlined
            type="number"
            :label="t('devices.weight')"
            :hint="hintFor('weight_kg_effective', 'weight_source')"
            data-testid="device-weight"
          />
          <q-input
            v-model="form.power_w"
            class="col-6"
            dense
            outlined
            type="number"
            :label="t('devices.power')"
            :hint="hintFor('power_watts_effective', 'power_source')"
            data-testid="device-power"
          />
          <q-input
            v-model="form.width_cm"
            class="col-6"
            dense
            outlined
            type="number"
            min="1"
            :label="t('devices.plotWidth')"
            data-testid="device-plot-width"
          />
          <q-input
            v-model="form.depth_cm"
            class="col-6"
            dense
            outlined
            type="number"
            min="1"
            :label="t('devices.plotDepth')"
            :hint="t('devices.plotSizeHint')"
            data-testid="device-plot-depth"
          />
          <q-input
            v-model="form.size_z_cm"
            class="col-6"
            dense
            outlined
            type="number"
            min="1"
            :label="t('placement.sizeZ')"
            data-testid="device-size-z"
          />
          <q-select
            v-model="form.power_inlet"
            class="col-12"
            dense
            outlined
            emit-value
            map-options
            clearable
            :options="POWER_INLETS"
            :label="t('workspace.powerInlet')"
            :hint="t('workspace.powerInletHint')"
            data-testid="power-inlet"
          />
        </div>
        <div
          v-if="IO_DEVICE_TYPES.includes(form.device_type)"
          class="row q-col-gutter-sm"
        >
          <q-input
            v-model="form.input_override"
            class="col-6"
            dense
            outlined
            type="number"
            :label="t('devices.inputs')"
          />
          <q-input
            v-model="form.output_override"
            class="col-6"
            dense
            outlined
            type="number"
            :label="t('devices.outputs')"
          />
        </div>

        <div
          v-if="form.device_type === 'fixture'"
          class="row q-col-gutter-sm"
        >
          <q-input
            v-model="form.fixture_type"
            class="col-12 col-sm-6"
            dense
            outlined
            :label="t('devices.fixtureType')"
          />
          <q-input
            v-model="form.channel_mode"
            class="col-6 col-sm-3"
            dense
            outlined
            :label="t('devices.channelMode')"
          />
          <q-input
            v-model="form.footprint_channels"
            class="col-6 col-sm-3"
            dense
            outlined
            type="number"
            :label="t('devices.footprint')"
          />
          <q-input
            v-model="form.default_gel"
            class="col-12"
            dense
            outlined
            :label="t('devices.defaultGel')"
          />
        </div>
        <div
          v-if="CAMERA_TYPES.includes(form.device_type)"
          class="q-gutter-sm"
          data-testid="sensor-calculator"
        >
          <q-select
            v-model="sensorPreset"
            :options="sensorPresetOptions"
            :label="t('devices.sensorPreset')"
            emit-value
            map-options
            clearable
            dense
            outlined
            data-testid="sensor-preset"
            @update:model-value="applySensorPreset"
          />
          <div class="row q-col-gutter-sm">
            <q-input
              v-model="sensorAspect"
              :label="t('devices.sensorAspect')"
              :hint="t('devices.sensorAspectHint')"
              dense
              outlined
              class="col-4"
              data-testid="sensor-aspect"
            />
            <q-input
              v-model="sensorDiagonal"
              :label="t('devices.sensorDiagonal')"
              :hint="t('devices.sensorDiagonalHint')"
              dense
              outlined
              class="col-5"
              data-testid="sensor-diagonal"
            />
            <q-select
              :model-value="sensorDiagonalUnit"
              :options="sensorUnitOptions"
              emit-value
              map-options
              dense
              outlined
              class="col-3"
              @update:model-value="convertSensorDiagonal"
            />
          </div>
          <div class="row items-center q-gutter-sm">
            <div
              class="col text-caption"
              data-testid="sensor-calc-text"
            >
              {{ sensorCalcText }}
            </div>
            <q-btn
              v-if="calculatedSensorWidth"
              flat
              dense
              no-caps
              color="primary"
              :label="t('devices.useCalculatedWidth')"
              data-testid="sensor-use-calculated"
              @click="useCalculatedSensorWidth"
            />
          </div>
        </div>
        <!-- typical optics for common kit (utils/opticsPresets.js), so a view can be drawn
             without looking the numbers up; the product's own specs are better when known -->
        <q-select
          v-if="CAMERA_TYPES.includes(form.device_type)"
          :model-value="null"
          :options="cameraPresetOptions"
          :label="t('optics.preset.camera')"
          emit-value
          map-options
          dense
          outlined
          data-testid="device-camera-preset"
          @update:model-value="(id) => Object.assign(form, presetValues(cameraPreset(id), CAMERA_FIELDS))"
        />
        <div
          v-if="CAMERA_TYPES.includes(form.device_type)"
          class="row q-col-gutter-sm"
        >
          <q-input
            v-model="form.sensor_width_mm"
            class="col-6 col-sm-3"
            dense
            outlined
            type="number"
            :label="t('devices.sensorWidth')"
          />
          <q-input
            v-model="form.focal_min_mm"
            class="col-6 col-sm-3"
            dense
            outlined
            type="number"
            :label="t('devices.focalMin')"
          />
          <q-input
            v-model="form.focal_max_mm"
            class="col-6 col-sm-3"
            dense
            outlined
            type="number"
            :label="t('devices.focalMax')"
          />
          <q-input
            v-model="form.max_distance_m"
            class="col-6 col-sm-3"
            dense
            outlined
            type="number"
            :label="t('devices.maxDistance')"
          />
        </div>
        <q-select
          v-if="form.device_type === 'projector'"
          :model-value="null"
          :options="projectorPresetOptions"
          :label="t('optics.preset.projector')"
          emit-value
          map-options
          dense
          outlined
          data-testid="device-projector-preset"
          @update:model-value="(id) => Object.assign(form, presetValues(projectorPreset(id), PROJECTOR_FIELDS))"
        />
        <div
          v-if="form.device_type === 'projector'"
          class="row q-col-gutter-sm"
        >
          <q-input
            v-model="form.throw_ratio_min"
            class="col-4"
            dense
            outlined
            type="number"
            :label="t('devices.throwRatioMin')"
          />
          <q-input
            v-model="form.throw_ratio_max"
            class="col-4"
            dense
            outlined
            type="number"
            :label="t('devices.throwRatioMax')"
          />
          <AspectInput
            v-model="form.image_aspect_ratio"
            class="col-4"
            dense
            outlined
            :label="t('devices.imageAspect')"
            :hint="t('devices.imageAspectHint')"
            data-testid="device-image-aspect"
          />
        </div>
        <!-- what the lens can do: the 3D view checks a throw's shift and keystone against these -->
        <div
          v-if="form.device_type === 'projector'"
          class="row q-col-gutter-sm"
        >
          <q-input
            v-for="field in PROJECTOR_RANGE_FIELDS"
            :key="field"
            v-model="form[field]"
            class="col-6 col-sm-3"
            dense
            outlined
            type="number"
            min="0"
            :label="t(`optics.field.${field}`)"
            :data-testid="`device-${field}`"
          />
        </div>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn
          v-close-popup
          flat
          no-caps
          :label="t('common.cancel')"
        />
        <q-btn
          :loading="saving"
          color="primary"
          no-caps
          :disable="!form.name.trim()"
          :label="t('workspace.save')"
          data-testid="device-save"
          @click="emit('save', form)"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>

  <!-- Reusable markdown editor for device notes; nested inside the device dialog. -->
  <MarkdownEditorDialog
    v-model="notesOpen"
    :title="t('channels.fieldNotes')"
    :value="form.notes || ''"
    @save="(text) => (form.notes = text)"
  />
</template>

<script setup>
import { apiErrorText } from '@/utils/errors';
import {
  CAMERA_FIELDS,
  CAMERA_PRESETS,
  PROJECTOR_FIELDS,
  PROJECTOR_PRESETS,
  cameraPreset,
  presetValues,
  projectorPreset,
} from '@/utils/opticsPresets';
import AspectInput from '@/components/AspectInput.vue';

// the projector's lens shift / keystone ranges (devices_native SPEC_FIELDS)
const PROJECTOR_RANGE_FIELDS = ['lens_shift_v_max_pct', 'lens_shift_h_max_pct', 'keystone_v_max_deg', 'keystone_h_max_deg'];
import { computed, reactive, ref, watch } from 'vue';
import PortUsage from '@/components/PortUsage.vue';
import ConnectorSelect from '@/components/ConnectorSelect.vue';
import StockwireProductPicker from '@/components/StockwireProductPicker.vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import MarkdownEditorDialog from '@/components/MarkdownEditorDialog.vue';
import { api } from '@/boot/api';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useStockwireStore } from '@/stores/stockwire';
import {
  diagonalToMm,
  findPreset,
  mmToDiagonal,
  parseAspect,
  parseLength,
  SENSOR_PRESETS,
  sensorDiagonalMm,
  sensorWidthFromDiagonal,
} from '@/utils/sensor';
import {
  CAMERA_TYPES,
  CONNECTOR_PRESETS,
  DEVICE_TYPES,
  IO_DEVICE_TYPES,
  POWER_INLETS,
  DSNAKE_KINDS,
  addConnector,
  deviceForm,
  dsnakeDefaultName,
  dsnakeLinkGroup,
  fillFormFromSpecs,
  isDsnakeGroup,
  isNetworkConnector,
  physicalHintKey,
} from '@/utils/workspace';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  // the parent is saving: the Save button shows it and ignores another press (no double save)
  saving: { type: Boolean, default: false },
  node: { type: Object, default: null },
  // the server's computed values for this device (weight/power and where they come from)
  effective: { type: Object, default: null },
  // the job this device belongs to, used to show its Stockwire availability inline
  jobId: { type: String, default: null },
});
const emit = defineEmits(['update:modelValue', 'save']);
const { t } = useI18n();
const cameraPresetOptions = computed(() => CAMERA_PRESETS.map((p) => ({ value: p.id, label: t(p.labelKey) })));
const projectorPresetOptions = computed(() => PROJECTOR_PRESETS.map((p) => ({ value: p.id, label: t(p.labelKey) })));
const $q = useQuasar();
const stockwire = useStockwireStore();
const form = reactive(deviceForm(null));

// Device-notes editor is the shared MarkdownEditorDialog, nested inside this dialog.
const notesOpen = ref(false);

// Inline availability: when the device is linked to a Stockwire product and we know the job,
// reuse the cached availability so the user sees stock vs need without opening the panel.
const availLoading = ref(false);
const availability = ref(null);
const availabilityItem = computed(() => {
  if (!availability.value?.items || !props.node) return null;
  const pid = props.node.stockwire_product_id;
  if (!pid) return null;
  return (
    availability.value.items.find((i) => String(i.product_id) === String(pid)) || null
  );
});
const canShowAvailability = computed(
  () => Boolean(props.jobId) && Boolean(props.node?.stockwire_product_id),
);

watch(
  () => [props.modelValue, props.node?.stockwire_product_id, props.jobId],
  async ([open, pid, jobId]) => {
    availability.value = null;
    if (!open || !jobId || !pid) return;
    availLoading.value = true;
    try {
      availability.value = await stockwire.ensureJobAvailability(jobId);
    } finally {
      availLoading.value = false;
    }
  },
);
function hintFor(valueKey, sourceKey) {
  const { key, value } = physicalHintKey(props.effective, valueKey, sourceKey);
  return t(key, { value });
}
// dSnake links: the form's dSnake connector groups, edited in their own section. A console only has
// links that offer a chain (and monitor feeds); a stagebox or a personal monitor also attaches upward.
const isMixerForm = computed(() => form.device_type === 'mixer');
const dsnakeGroups = computed(() => form.ports.filter(isDsnakeGroup));
const dsnakeKinds = computed(() =>
  DSNAKE_KINDS.filter((k) => !isMixerForm.value || k.forMixer || k.role === 'monitor'),
);
const dsnakeRoleOptions = computed(() =>
  dsnakeKinds.value.map((k) => ({
    value: k.role,
    label: t(`devices.dsnake.role.${isMixerForm.value ? 'mixer_' : ''}${k.role}`),
  })),
);
function addDsnake(kind) {
  form.ports.push(
    dsnakeLinkGroup(
      kind.role,
      dsnakeDefaultName(kind.role, { mixer: isMixerForm.value, existing: dsnakeGroups.value }),
    ),
  );
}
// Changing what a link is for renames it when it still carries a default name, so a name the user
// typed is never overwritten.
function onDsnakeRole(group, role) {
  const others = dsnakeGroups.value.filter((g) => g !== group);
  const defaults = new Set(
    ['uplink', 'downlink', 'monitor'].flatMap((r) =>
      [0, 1, 2, 3].map((n) =>
        dsnakeDefaultName(r, { mixer: isMixerForm.value, existing: Array.from({ length: n }, () => ({ role: r })) }),
      ),
    ),
  );
  if (!group.name || defaults.has(group.name)) {
    group.name = dsnakeDefaultName(role, { mixer: isMixerForm.value, existing: others });
  }
}

const typeOptions = computed(() => DEVICE_TYPES.map((v) => ({ value: v, label: t(`devices.types.${v}`) })));

// Picking a Stockwire product brings in its connectors, power inlet, weight and power (see
// docs/stockwire-integration-spec.md section 3.10); nothing is lost if the product has none.
async function importProduct(product) {
  if (!product || typeof product !== 'object') return;
  try {
    const { data } = await api.get(`/stockwire/products/${product.id}/device-specs`);
    fillFormFromSpecs(form, product, data);
  } catch (err) {
    // the product is still chosen; its connectors, inlet and weight have to be filled in by hand
    fillFormFromSpecs(form, product, {});
    $q.notify({ type: 'warning', message: `${t('devices.specsFailed')}: ${apiErrorText(err)}` });
  }
}

// The sensor width a camera needs for its field of view can be typed in mm, picked from a standard
// sensor size, or worked out from the diagonal and aspect ratio printed on the spec sheet (the
// diagonal may be in inches, also as a fraction such as 1/2.3). Only the width is stored; the
// preset, aspect and diagonal are scratch inputs that are cleared when the dialog opens.
const sensorPreset = ref(null);
const sensorAspect = ref('');
const sensorDiagonal = ref('');
const sensorDiagonalUnit = ref('mm');
const sensorPresetOptions = SENSOR_PRESETS.map((p) => ({ value: p.id, label: `${p.label} · ${p.width} × ${p.height} mm` }));
const sensorUnitOptions = [
  { value: 'mm', label: 'mm' },
  { value: 'in', label: 'in' },
];
const calculatedSensorWidth = computed(() => {
  const diagonal = parseLength(sensorDiagonal.value);
  const aspect = parseAspect(sensorAspect.value);
  if (!diagonal || !aspect) return null;
  return sensorWidthFromDiagonal(diagonalToMm(diagonal, sensorDiagonalUnit.value), aspect);
});
const sensorCalcText = computed(() =>
  calculatedSensorWidth.value
    ? t('devices.sensorCalculated', { mm: calculatedSensorWidth.value.toFixed(2) })
    : t('devices.sensorCalcHint'),
);
function formatDiagonal(mm, unit) {
  const digits = unit === 'in' ? 10000 : 100;
  return String(Math.round(mmToDiagonal(mm, unit) * digits) / digits);
}
function applySensorPreset(id) {
  const preset = findPreset(id);
  if (!preset) return;
  form.sensor_width_mm = preset.width;
  sensorAspect.value = preset.aspect;
  sensorDiagonal.value = formatDiagonal(sensorDiagonalMm(preset.width, preset.height), sensorDiagonalUnit.value);
}
// Switching the unit converts the number already typed instead of reinterpreting it.
function convertSensorDiagonal(unit) {
  const diagonal = parseLength(sensorDiagonal.value);
  if (diagonal) sensorDiagonal.value = formatDiagonal(diagonalToMm(diagonal, sensorDiagonalUnit.value), unit);
  sensorDiagonalUnit.value = unit;
}
function useCalculatedSensorWidth() {
  if (calculatedSensorWidth.value) form.sensor_width_mm = Math.round(calculatedSensorWidth.value * 100) / 100;
}

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    Object.assign(form, deviceForm(props.node));
    sensorPreset.value = null;
    sensorAspect.value = '';
    sensorDiagonal.value = '';
    sensorDiagonalUnit.value = 'mm';
  },
);
</script>

<style scoped>
.device-card {
  width: 760px;
  max-width: 100vw;
}
</style>
