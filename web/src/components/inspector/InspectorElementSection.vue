<template>
  <div
    v-if="isElement"
    class="q-mb-sm"
    data-testid="element-inspector"
  >
    <!-- Preset instance: which built-in definition this item uses, plus the per-item overrides.
         Changing any of these never edits the shared preset catalogue. -->
    <q-select
      :model-value="presetId"
      dense
      outlined
      emit-value
      map-options
      class="q-mb-sm"
      :options="presetOptions"
      :label="t('stagePlot.presets.preset')"
      data-testid="element-preset"
      @update:model-value="setPreset"
    />
    <div class="row q-col-gutter-sm q-mb-sm items-center">
      <!-- One writer only. A native colour input always yields a valid #rrggbb, which both
           Konva and the PDF renderer accept; a free-text field could persist "red" and make
           the printed plan silently fall back to the legacy colour. -->
      <q-field
        class="col"
        dense
        outlined
        :label="t('stagePlot.presets.color')"
        stack-label
      >
        <template #control>
          <div class="row items-center q-gutter-xs full-width no-wrap">
            <input
              type="color"
              :value="normalisedColor"
              :aria-label="t('stagePlot.presets.color')"
              data-testid="element-color-picker"
              @change="setColor"
            >
            <span class="text-caption text-grey-6">{{ normalisedColor }}</span>
          </div>
        </template>
      </q-field>
      <q-input
        :model-value="itemScale"
        class="col"
        dense
        outlined
        type="number"
        min="0.2"
        max="5"
        step="0.1"
        :label="t('stagePlot.presets.scale')"
        data-testid="element-scale"
        @change="setScale"
      />
    </div>
    <StackOrderControl
      :order="itemStackOrder"
      @set="setStackOrder"
      @front="bringToFront"
      @back="sendToBack"
    />
    <RotationControl
      :rotation="Number(device.canvas_rotation) || 0"
      @set="(v) => save({ canvas_rotation: v })"
    />
    <q-select
      v-if="levels.length > 1 || device.canvas_level"
      :model-value="device.canvas_level || null"
      :options="levelOptions"
      emit-value
      map-options
      dense
      :label="t('workspace.level')"
      :hint="t('workspace.levelHint')"
      :disable="readonly"
      data-testid="device-level"
      @update:model-value="(v) => save({ canvas_level: v })"
    />
    <PlacementFields
      :device="device"
      :readonly="readonly"
      :headroom-cm="headroomCm"
      @save="save"
    />
    <!-- The item's channels (issues #322, #325), in order: the first is its main channel.
         Each can be moved, unlinked (it stays in the list) or deleted; channels are added by
         count or from the item's template, or an existing one is linked. A channel already on
         another item is shown with that item's name and cannot be linked here (unlink it there
         first). -->
    <div
      v-if="hasPlotLinks"
      class="q-mb-sm"
      data-testid="element-channels"
    >
      <div class="row items-center no-wrap">
        <div class="text-subtitle2 col">
          {{ t('stagePlot.itemChannels') }}
        </div>
        <q-toggle
          :model-value="channelListShown"
          dense
          :disable="readonly"
          :label="t('stagePlot.channelListUnder')"
          data-testid="element-channel-list-toggle"
          @update:model-value="(v) => save({ attributes: { channel_list: v } })"
        />
      </div>
      <q-list
        v-if="ownChannels.length"
        dense
        bordered
        separator
        class="rounded-borders q-mt-xs"
      >
        <q-item
          v-for="(ch, i) in ownChannels"
          :key="ch.id"
          data-testid="element-channel-row"
        >
          <q-item-section
            side
            class="text-weight-medium"
          >
            {{ ch.number ?? '–' }}
          </q-item-section>
          <q-item-section class="ellipsis">
            {{ ch.name || `Ch ${ch.number ?? ''}`.trim() }}
          </q-item-section>
          <q-item-section
            v-if="!readonly"
            side
          >
            <div class="row no-wrap">
              <q-btn
                flat
                dense
                round
                size="sm"
                icon="arrow_upward"
                data-edit
                class="tap-target"
                :disable="i === 0 || linkBusy"
                :aria-label="t('stagePlot.channelUp')"
                data-testid="element-channel-up"
                @click="moveChannel(i, -1)"
              />
              <q-btn
                flat
                dense
                round
                size="sm"
                icon="arrow_downward"
                data-edit
                class="tap-target"
                :disable="i === ownChannels.length - 1 || linkBusy"
                :aria-label="t('stagePlot.channelDown')"
                data-testid="element-channel-down"
                @click="moveChannel(i, 1)"
              />
              <q-btn
                flat
                dense
                round
                size="sm"
                icon="link_off"
                data-edit
                class="tap-target"
                :disable="linkBusy"
                :aria-label="t('stagePlot.channelUnlink')"
                data-testid="element-channel-unlink"
                @click="unlinkChannel(ch)"
              />
              <q-btn
                flat
                dense
                round
                size="sm"
                color="negative"
                icon="delete"
                data-edit
                class="tap-target"
                :aria-label="t('stagePlot.channelDelete')"
                data-testid="element-channel-delete"
                @click="deleteChannel(ch)"
              />
            </div>
          </q-item-section>
        </q-item>
      </q-list>
      <div
        v-else
        class="text-caption text-grey-6 q-mt-xs"
      >
        {{ t('stagePlot.itemNoChannels') }}
      </div>
      <div
        v-if="!readonly"
        class="row items-center q-col-gutter-sm q-mt-xs"
      >
        <div class="col-auto">
          <q-input
            v-model.number="addCount"
            dense
            outlined
            type="number"
            min="1"
            max="32"
            style="width: 76px"
            :label="t('stagePlot.itemChannelCount')"
            data-testid="element-add-count"
          />
        </div>
        <div class="col-auto">
          <q-btn
            dense
            flat
            no-caps
            icon="add"
            data-edit
            :label="t('stagePlot.addChannels')"
            :loading="adding"
            data-testid="element-add-channels"
            @click="addChannels"
          />
        </div>
        <div
          v-if="hasTemplate"
          class="col-auto"
        >
          <q-btn
            dense
            flat
            no-caps
            icon="playlist_add"
            data-edit
            :label="t('stagePlot.addFromTemplate')"
            data-testid="element-add-from-template"
            @click="emit('add-from-template', device)"
          />
        </div>
      </div>
      <q-select
        v-if="!readonly"
        :model-value="null"
        dense
        outlined
        emit-value
        map-options
        use-input
        input-debounce="0"
        class="q-mt-xs"
        :options="linkOptions"
        :label="t('stagePlot.linkExisting')"
        :disable="linkBusy"
        data-testid="element-channel"
        @filter="filterLinkOptions"
        @update:model-value="(v) => v && linkChannelIds([...ownIds, v])"
      />
    </div>
    <q-select
      v-if="hasPlotLinks"
      :model-value="elementLinks.linked_device_id"
      dense
      outlined
      clearable
      emit-value
      map-options
      :options="gearOptions"
      :label="t('workspace.linkMic')"
      data-testid="element-device"
      @update:model-value="(v) => linkElement({ linked_device_id: v || null })"
    />
    <OpticsFields
      v-if="hasPlotLinks && opticsKind"
      :kind="opticsKind"
      :linked-device="linkedDevice"
      :camera-spec="cameraSpecs[legacyId(device)] || null"
      :readonly="readonly"
      @save-linked="saveLinked"
    />
    <div
      v-if="isSpeaker"
      class="q-mt-sm"
      data-testid="speaker-section"
    >
      <div class="text-subtitle2">
        {{ t('stagePlot.speakerSection') }}
      </div>
      <div class="row q-col-gutter-sm q-mt-xs">
        <q-input
          :model-value="device.attributes?.coverage_angle_h ?? 0"
          class="col-6"
          dense
          outlined
          type="number"
          :label="t('stagePlot.coverageAngle')"
          data-testid="coverage-angle"
          @change="(v) => save({ attributes: { coverage_angle_h: Number(v) || 0 } })"
        />
        <q-input
          :model-value="device.attributes?.coverage_distance_m ?? 0"
          class="col-6"
          dense
          outlined
          type="number"
          :label="t('stagePlot.coverageDistance')"
          data-testid="coverage-distance"
          @change="(v) => save({ attributes: { coverage_distance_m: Number(v) || 0 } })"
        />
      </div>
      <!-- Inputs of the level map (api audio/acoustics.py); empty means a documented default
           is assumed and the result is flagged as such. Height and tilt are the placement
           fields above (elevation, pitch). -->
      <div class="row q-col-gutter-sm q-mt-xs">
        <q-input
          v-for="field in acousticFields"
          :key="field.key"
          :model-value="device.attributes?.[field.key] ?? 0"
          class="col-6"
          dense
          outlined
          type="number"
          :label="t(field.label)"
          :min="field.min"
          :max="field.max"
          :data-testid="field.testid"
          @change="(v) => save({ attributes: { [field.key]: clampField(field, v) } })"
        />
      </div>
      <q-select
        v-if="hasPlotLinks"
        :model-value="elementLinks.linked_output_point_id"
        dense
        outlined
        clearable
        emit-value
        map-options
        class="q-mt-sm"
        :options="outputPoints"
        :label="t('stagePlot.linkOutput')"
        data-testid="element-output-point"
        @update:model-value="(v) => linkElement({ linked_output_point_id: v || null })"
      />
    </div>
    <div
      v-if="isCameraOrProjector"
      class="q-mt-sm"
      data-testid="camera-section"
    >
      <q-select
        v-if="hasPlotLinks"
        :model-value="elementLinks.linked_video_input_id"
        dense
        outlined
        clearable
        emit-value
        map-options
        class="q-mb-sm"
        :options="videoInputOptions"
        :label="t('stagePlot.linkVideo')"
        data-testid="element-video-input"
        @update:model-value="(v) => linkElement({ linked_video_input_id: v || null })"
      />
      <q-select
        v-if="hasPlotLinks && device.attributes?.element_type === 'camera'"
        :model-value="elementLinks.linked_lens_device_id"
        dense
        outlined
        clearable
        emit-value
        map-options
        class="q-mb-sm"
        :options="lensOptions"
        :label="t('stagePlot.linkLens')"
        data-testid="element-lens"
        @update:model-value="(v) => linkElement({ linked_lens_device_id: v || null })"
      />
      <q-input
        v-if="device.attributes?.element_type === 'camera'"
        :model-value="device.attributes?.focal_mm"
        dense
        outlined
        type="number"
        :label="t('stagePlot.focalLength')"
        data-testid="element-focal"
        @change="(v) => save({ attributes: { focal_mm: v === '' ? null : Number(v) } })"
      />
    </div>
    <div
      v-if="isPowerable && hasPlotLinks"
      class="q-mt-sm"
    >
      <q-select
        v-if="linkedGear"
        :model-value="linkedGear.attributes?.power_inlet || 'iec_c13'"
        dense
        outlined
        emit-value
        map-options
        :options="POWER_INLETS"
        :label="t('workspace.powerInlet')"
        :hint="t('workspace.elementInletHint')"
        data-testid="element-inlet"
        @update:model-value="setLinkedInlet"
      />
      <q-btn
        v-else
        flat
        no-caps
        icon="add"
        data-edit
        :label="t('workspace.createDeviceFor')"
        data-testid="element-create-device"
        @click="createDeviceForElement"
      />
    </div>
  </div>
</template>

<script setup>
// The inspector's section for a stage-plot element: its preset and per-item overrides, linked gear/device and its channels.
// Split out of DeviceInspector.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import { inject } from 'vue';
import OpticsFields from '@/components/OpticsFields.vue';
import PlacementFields from '@/components/PlacementFields.vue';
import RotationControl from '@/components/RotationControl.vue';
import StackOrderControl from '@/components/StackOrderControl.vue';
import { DEVICE_INSPECTOR } from '@/components/inspector/context';

const {
  POWER_INLETS,
  acousticFields,
  addChannels,
  addCount,
  adding,
  bringToFront,
  cameraSpecs,
  channelListShown,
  clampField,
  createDeviceForElement,
  deleteChannel,
  device,
  elementLinks,
  emit,
  filterLinkOptions,
  gearOptions,
  hasPlotLinks,
  hasTemplate,
  headroomCm,
  isCameraOrProjector,
  isElement,
  isPowerable,
  isSpeaker,
  itemScale,
  itemStackOrder,
  legacyId,
  lensOptions,
  levelOptions,
  levels,
  linkBusy,
  linkChannelIds,
  linkElement,
  linkOptions,
  linkedDevice,
  linkedGear,
  moveChannel,
  normalisedColor,
  opticsKind,
  outputPoints,
  ownChannels,
  ownIds,
  presetId,
  presetOptions,
  readonly,
  save,
  saveLinked,
  sendToBack,
  setColor,
  setLinkedInlet,
  setPreset,
  setScale,
  setStackOrder,
  t,
  unlinkChannel,
  videoInputOptions,
} = inject(DEVICE_INSPECTOR);
</script>
