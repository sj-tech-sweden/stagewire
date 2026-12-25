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
      <!-- One writer only. The field sends nothing but a valid #rrggbb (or null when it is emptied, which
           is ignored here), which both Konva and the PDF renderer accept. A plain text field could
           persist "red" and make the printed plan silently fall back to the legacy colour. -->
      <ColourField
        :model-value="normalisedColor"
        class="col"
        :label="t('stagePlot.presets.color')"
        data-testid="element-color-picker"
        @update:model-value="setColor"
      />
      <NumberField
        :model-value="itemScale"
        class="col"
        :min="0.2"
        :max="5"
        :step="0.1"
        :label="t('stagePlot.presets.scale')"
        data-testid="element-scale"
        @update:model-value="setScale"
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
    <!-- A performer's role: how the 3D view poses them and what they hold (utils/performerFigure.js).
         Saved on the item's graph attributes, so it is realtime like any other edit. -->
    <q-select
      v-if="device.attributes?.element_type === 'performer'"
      :model-value="roleOf(device)"
      dense
      outlined
      emit-value
      map-options
      class="q-mb-sm"
      :options="PERFORMER_ROLES.map((r) => ({ value: r, label: t(`stagePlot.performerRole.${r}`) }))"
      :label="t('stagePlot.performerRoleLabel')"
      :hint="t('stagePlot.performerRoleHint')"
      :readonly="readonly"
      data-edit
      data-testid="performer-role"
      @update:model-value="(v) => save({ attributes: { performer_role: v } })"
    />
    <!-- A choir is one item (Samuel, 2026-12-25): how many singers and in how many rows, which the
         3D view draws (utils/choir.js). Its area mics are its channels below. -->
    <div
      v-if="device.attributes?.element_type === 'choir'"
      class="row q-col-gutter-sm q-mb-sm"
      data-testid="choir-fields"
    >
      <NumberField
        :model-value="choirSize(device).count"
        class="col-6"
        integer
        :min="1"
        :max="CHOIR_MAX"
        :label="t('stagePlot.choir.count')"
        :readonly="readonly"
        data-testid="choir-count"
        @update:model-value="(v) => v && save({ attributes: { choir_count: v } })"
      />
      <NumberField
        :model-value="choirSize(device).rows"
        class="col-6"
        integer
        :min="1"
        :max="CHOIR_MAX_ROWS"
        :label="t('stagePlot.choir.rows')"
        :readonly="readonly"
        data-testid="choir-rows"
        @update:model-value="(v) => v && save({ attributes: { choir_rows: v } })"
      />
      <q-toggle
        v-if="choirSize(device).rows > 1"
        :model-value="device.attributes?.choir_steps !== false"
        class="col-12"
        dense
        :disable="readonly"
        :label="t('stagePlot.choir.steps')"
        data-edit
        data-testid="choir-steps"
        @update:model-value="(v) => save({ attributes: { choir_steps: v } })"
      >
        <q-tooltip>{{ t('stagePlot.choir.stepsHint') }}</q-tooltip>
      </q-toggle>
    </div>
    <!-- The item's channels (issues #322, #325), in order: the first is its main channel.
         Each can be moved, unlinked (it stays in the list) or deleted; channels are added by
         count or from the item's template, or an existing one is linked. A channel already on
         another item is shown with that item's name and cannot be linked here (unlink it there
         first). Shown high up, right after the item's turn and role: for a performer or a mic
         this is what the item is for. -->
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
                class="ec-tap"
                :disable="i === 0 || linkBusy"
                :aria-label="t('stagePlot.channelUp')"
                :title="t('stagePlot.channelUp')"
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
                class="ec-tap"
                :disable="i === ownChannels.length - 1 || linkBusy"
                :aria-label="t('stagePlot.channelDown')"
                :title="t('stagePlot.channelDown')"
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
                class="ec-tap"
                :disable="linkBusy"
                :aria-label="t('stagePlot.channelUnlink')"
                :title="t('stagePlot.channelUnlink')"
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
                class="ec-tap"
                :aria-label="t('stagePlot.channelDelete')"
                :title="t('stagePlot.channelDelete')"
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
          <NumberField
            v-model="addCount"
            live
            nullable
            integer
            :min="1"
            :max="32"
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
      <SearchSelect
        v-if="!readonly"
        :fill-input="false"
        :hide-selected="false"
        :model-value="null"
        class="q-mt-xs"
        :options="linkOptions"
        :label="t('stagePlot.linkExisting')"
        :disable="linkBusy"
        data-testid="element-channel"
        @update:model-value="(v) => v && linkChannelIds([...ownIds, v])"
      />
      <!-- a performer's person in the mic plan sits with their channels: the same sound side -->
      <PerformerMicPlanLink
        v-if="device.attributes?.element_type === 'performer'"
        class="q-mt-sm"
      />
    </div>
    <!-- How the performer looks in 3D, to tell who is who (utils/performerFigure.js lookOf):
         every field starts at the default look and is saved in attributes.performer_look. -->
    <q-expansion-item
      v-if="device.attributes?.element_type === 'performer'"
      dense
      dense-toggle
      icon="face"
      class="q-mb-sm"
      :label="t('stagePlot.performerLook.title')"
      data-view-ok
      data-testid="performer-look"
    >
      <div class="q-pt-xs q-gutter-y-sm">
        <div class="row q-col-gutter-sm">
          <ColourField
            :model-value="look.shirt"
            class="col-6"
            :label="t('stagePlot.performerLook.shirt')"
            :readonly="readonly"
            data-testid="performer-look-shirt"
            @update:model-value="(v) => v && setLook('shirt', v)"
          />
          <ColourField
            :model-value="look.trousers"
            class="col-6"
            :label="t('stagePlot.performerLook.trousers')"
            :readonly="readonly"
            data-testid="performer-look-trousers"
            @update:model-value="(v) => v && setLook('trousers', v)"
          />
        </div>
        <div class="row q-col-gutter-sm">
          <q-select
            v-for="f in lookSelects"
            :key="f.key"
            :model-value="look[f.key]"
            class="col-6"
            dense
            outlined
            emit-value
            map-options
            :options="f.options"
            :label="t(`stagePlot.performerLook.${f.key}`)"
            :readonly="readonly"
            data-edit
            :data-testid="`performer-look-${f.key}`"
            @update:model-value="(v) => setLook(f.key, v)"
          />
        </div>
        <div class="row">
          <q-toggle
            :model-value="look.beard"
            dense
            class="q-mr-md"
            :label="t('stagePlot.performerLook.beard')"
            :disable="readonly"
            data-edit
            data-testid="performer-look-beard"
            @update:model-value="(v) => setLook('beard', v)"
          />
          <q-toggle
            :model-value="look.glasses"
            dense
            :label="t('stagePlot.performerLook.glasses')"
            :disable="readonly"
            data-edit
            data-testid="performer-look-glasses"
            @update:model-value="(v) => setLook('glasses', v)"
          />
        </div>
        <div class="text-caption text-grey-6">
          {{ t('stagePlot.performerLook.hint') }}
        </div>
      </div>
    </q-expansion-item>
    <q-select
      v-if="levels.length > 1 || device.canvas_level"
      :model-value="device.canvas_level || null"
      :options="levelOptions"
      emit-value
      map-options
      dense
      outlined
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
        <NumberField
          :model-value="device.attributes?.coverage_angle_h ?? 0"
          nullable
          class="col-6"
          :label="t('stagePlot.coverageAngle')"
          data-testid="coverage-angle"
          @update:model-value="(v) => save({ attributes: { coverage_angle_h: v ?? 0 } })"
        />
        <NumberField
          :model-value="device.attributes?.coverage_distance_m ?? 0"
          nullable
          class="col-6"
          :label="t('stagePlot.coverageDistance')"
          data-testid="coverage-distance"
          @update:model-value="(v) => save({ attributes: { coverage_distance_m: v ?? 0 } })"
        />
      </div>
      <!-- Inputs of the level map (api audio/acoustics.py); empty means a documented default
           is assumed and the result is flagged as such. Height and tilt are the placement
           fields above (elevation, pitch). -->
      <div class="row q-col-gutter-sm q-mt-xs">
        <NumberField
          v-for="field in acousticFields"
          :key="field.key"
          :model-value="device.attributes?.[field.key] ?? 0"
          nullable
          class="col-6"
          :label="t(field.label)"
          :min="field.min"
          :max="field.max"
          :data-testid="field.testid"
          @update:model-value="(v) => save({ attributes: { [field.key]: clampField(field, v) } })"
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
      <NumberField
        v-if="device.attributes?.element_type === 'camera'"
        :model-value="device.attributes?.focal_mm"
        nullable
        :label="t('stagePlot.focalLength')"
        data-testid="element-focal"
        @update:model-value="(v) => save({ attributes: { focal_mm: v } })"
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
import { computed, inject } from 'vue';
import ColourField from '@/components/ColourField.vue';
import OpticsFields from '@/components/OpticsFields.vue';
import PlacementFields from '@/components/PlacementFields.vue';
import PerformerMicPlanLink from '@/components/inspector/PerformerMicPlanLink.vue';
import { CHOIR_MAX, CHOIR_MAX_ROWS, choirSize } from '@/utils/choir';
import RotationControl from '@/components/RotationControl.vue';
import StackOrderControl from '@/components/StackOrderControl.vue';
import NumberField from '@/components/NumberField.vue';
import { DEVICE_INSPECTOR } from '@/components/inspector/context';
import { BUILDS, HAIR_COLOURS, HAIR_STYLES, PERFORMER_ROLES, SKIN_TONES, lookOf, roleOf } from '@/utils/performerFigure';
import SearchSelect from '@/components/SearchSelect.vue';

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

// A performer's look in 3D: the whole look is written each time (attributes merge one level deep),
// keeping what was set before.
const look = computed(() => lookOf(device.value));
function setLook(key, value) {
  save({ attributes: { performer_look: { ...(device.value?.attributes?.performer_look || {}), [key]: value } } });
}
const options = (keys, group) => keys.map((k) => ({ value: k, label: t(`stagePlot.performerLook.${group}.${k}`) }));
const lookSelects = computed(() => [
  { key: 'skin', options: options(Object.keys(SKIN_TONES), 'skins') },
  { key: 'build', options: options(Object.keys(BUILDS), 'builds') },
  { key: 'hair_style', options: options(HAIR_STYLES, 'hairStyles') },
  { key: 'hair_colour', options: options(Object.keys(HAIR_COLOURS), 'hairColours') },
]);
</script>
