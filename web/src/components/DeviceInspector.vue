<template>
  <div
    class="q-pa-md"
    :class="{ 'inspector-readonly': readonly }"
  >
    <div class="row items-center q-mb-sm">
      <div class="text-subtitle1 col">
        {{ t('workspace.inspector') }}
      </div>
      <!-- Closing the inspector (deselecting) gives its width back to the map and the tables. -->
      <q-btn
        flat
        dense
        round
        icon="close"
        :aria-label="t('workspace.closeInspector')"
        data-testid="inspector-close"
        @click="emit('close')"
      >
        <q-tooltip>{{ t('workspace.closeInspector') }} (Esc)</q-tooltip>
      </q-btn>
    </div>
    <div
      v-if="!device"
      class="text-grey-6"
    >
      {{ t('workspace.selectHint') }}
    </div>
    <template v-else>
      <q-input
        :model-value="device.name"
        dense
        outlined
        :label="t('workspace.colName')"
        class="q-mb-sm"
        data-testid="inspector-name"
        @change="(v) => save({ name: v })"
      />
      <q-btn
        v-if="canEditDetails"
        flat
        dense
        no-caps
        icon="tune"
        class="q-mb-sm"
        :label="t('workspace.editDetails')"
        data-testid="inspector-edit-details"
        @click="detailsOpen = true"
      />
      <!-- A Stockwire "Speakers" device is gear, not a plot element, so the acoustic model
           ignores it until it is converted into a linked speaker element. -->
      <q-btn
        v-if="canEditDetails && !venueId && isSpeakerLike(device) && !alreadyConverted"
        flat
        dense
        no-caps
        icon="speaker"
        class="q-mb-sm"
        :label="t('workspace.convertSpeaker')"
        data-testid="inspector-convert-speaker"
        @click="emit('convert-speaker', device)"
      />
      <div class="row items-start q-gutter-xs">
        <NotesDisplay
          v-if="device.notes"
          class="col"
          :notes="device.notes"
          :rows="3"
        />
        <q-btn
          dense
          flat
          no-caps
          size="sm"
          :icon="device.notes ? 'edit' : 'add'"
          :label="device.notes ? undefined : t('workspace.colNotes')"
          :aria-label="t('workspace.editNotes')"
          data-testid="inspector-edit-notes"
          @click="notesOpen = true"
        />
      </div>
      <div
        v-if="pluggedNode"
        class="row items-center q-mb-sm"
        data-testid="plugged-into"
      >
        <div class="col text-caption">
          {{ t('workspace.pluggedIntoLabel') }}: <strong>{{ pluggedNode.name }}</strong>
          <span v-if="device.attributes.power_connector">({{ device.attributes.power_connector }})</span>
        </div>
        <q-btn
          flat
          dense
          no-caps
          color="negative"
          icon="power_off"
          :label="t('workspace.unplug')"
          data-testid="unplug"
          @click="unplug"
        />
      </div>
      <!-- Gear on the plan turns and stacks like the objects do, so it gets the same two controls
           (objects have theirs in the element block below). -->
      <template v-if="!isElement && device.canvas_x_cm != null">
        <RotationControl
          :rotation="Number(device.canvas_rotation) || 0"
          testid-prefix="gear"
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
        <StackOrderControl
          :order="itemStackOrder"
          testid-prefix="gear"
          @set="setStackOrder"
          @front="bringToFront"
          @back="sendToBack"
        />
      </template>
      <!-- Gear drawn on the plan takes the look of the "Add gear" preset it matches; this picks a
           different one (a microphone, say) or goes back to the automatic match. -->
      <q-select
        v-if="!isElement && device.canvas_x_cm != null"
        :model-value="device.attributes?.gear_type || ''"
        dense
        outlined
        emit-value
        map-options
        class="q-mb-sm"
        :options="gearLookOptions"
        :label="t('workspace.gearLook')"
        data-testid="gear-look"
        @update:model-value="(v) => save({ attributes: { gear_type: v || '' } })"
      />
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
      <q-select
        v-if="!isElement && !isVirtual(device) && !isPowerNode(device)"
        :model-value="device.attributes?.power_inlet || 'iec_c13'"
        dense
        outlined
        emit-value
        map-options
        class="q-mb-sm"
        :options="POWER_INLETS"
        :label="t('workspace.powerInlet')"
        data-testid="inspector-inlet"
        @update:model-value="(v) => save({ attributes: { power_inlet: v } })"
      />
      <div
        v-if="device.canvas_x_cm != null && device.canvas_y_cm != null"
        class="row q-col-gutter-sm q-mb-sm"
      >
        <CalcInput
          :model-value="device.canvas_x_cm"
          class="col-6"
          outlined
          :label="t('workspace.positionX')"
          data-testid="inspector-pos-x"
          @update:model-value="(v) => save({ canvas_x_cm: Math.round(v) })"
        />
        <CalcInput
          :model-value="device.canvas_y_cm"
          class="col-6"
          outlined
          :label="t('workspace.positionY')"
          data-testid="inspector-pos-y"
          @update:model-value="(v) => save({ canvas_y_cm: Math.round(v) })"
        />
      </div>
      <div class="row q-col-gutter-sm q-mb-sm">
        <CalcInput
          :model-value="device.attributes?.width_cm"
          class="col-6"
          outlined
          clearable
          :label="t('workspace.plotWidth')"
          :placeholder="String(defaultBoxCm(device).w)"
          data-testid="inspector-width"
          @update:model-value="(v) => save({ attributes: { width_cm: v } })"
        />
        <CalcInput
          :model-value="device.attributes?.depth_cm"
          class="col-6"
          outlined
          clearable
          :label="t('workspace.plotHeight')"
          :placeholder="String(defaultBoxCm(device).h)"
          data-testid="inspector-height"
          @update:model-value="(v) => save({ attributes: { depth_cm: v } })"
        />
      </div>
      <!-- What only the page knows (a venue rig's outlet / group picker): placed here, with the
           device's own fields, rather than in a second card. -->
      <slot
        name="extra"
        :device="device"
      />
      <div class="text-caption text-grey-6 q-mb-sm">
        {{ device.domain }} · {{ device.kind || '—' }}
      </div>

      <!-- Shure wireless receiver (issue #198, phase 6): show the configured unit plus the
           transient shure.status report and the last saved observed snapshot. -->
      <q-card
        v-if="device.kind === 'wireless_receiver' && !venueId"
        flat
        bordered
        class="q-mb-md"
        data-testid="inspector-shure"
      >
        <q-card-section>
          <div class="text-subtitle2">
            {{ t('shure.title') }}
          </div>
          <div class="text-caption text-grey-7 q-mb-xs">
            {{ shureAttrs.model || '—' }}
            <template v-if="shureAttrs.rf_band">
              · {{ shureAttrs.rf_band }}
            </template>
            <template v-if="shureAttrs.ip">
              · {{ shureAttrs.ip }}
            </template>
            · {{ shureAttrs.channel_count || 1 }} ch
          </div>
          <q-chip
            v-if="shureLive"
            dense
            :color="shureLive.reachable ? 'positive' : 'negative'"
            text-color="white"
            data-testid="inspector-shure-live"
          >
            {{ shureLive.reachable ? t('shure.reachable') : t('shure.offline') }}
          </q-chip>
          <q-chip
            v-else
            dense
            outline
            class="text-grey-7"
            data-testid="inspector-shure-waiting"
          >
            {{ t('shure.noLiveReading') }}
          </q-chip>
          <div
            v-if="shureLive?.firmware"
            class="text-caption text-grey-7 q-mt-xs"
          >
            {{ shureLive.firmware }}
          </div>
          <div
            v-if="shureLive?.error"
            class="text-caption text-negative"
          >
            {{ shureLive.error }}
          </div>
          <q-list
            v-if="shureLive?.channels?.length"
            separator
            dense
            class="q-mt-xs"
          >
            <q-item
              v-for="ch in shureLive.channels"
              :key="ch.channel"
              :data-testid="`inspector-shure-channel-${ch.channel}`"
            >
              <q-item-section>
                <q-item-label>
                  {{ t('shure.slotN', { n: ch.channel }) }} ·
                  {{ ch.frequency_mhz != null ? `${ch.frequency_mhz} MHz` : '—' }}
                </q-item-label>
                <q-item-label caption>
                  {{ t('shure.colGroup') }} {{ ch.group || '—' }} ·
                  {{ t('shure.colChannel') }} {{ ch.channel_number || '—' }}
                </q-item-label>
              </q-item-section>
            </q-item>
          </q-list>
          <div
            v-if="shureAttrs.observed?.observed_at"
            class="text-caption text-grey-7 q-mt-xs"
            data-testid="inspector-shure-observed"
          >
            {{ t('shure.lastSaved', { time: shureAttrs.observed.observed_at }) }}
          </div>
        </q-card-section>
      </q-card>

      <PortUsage
        :device="device"
        :sockets="canPatch ? jobSockets : null"
        class="q-mb-md"
      />

      <!-- A mixer's channels are their own entities (subdevices), not ports on the mixer. List them so
           tapping one opens that channel's own inspector (cable flow, source, ports) — consistent with
           the crew/patch views, which already treat a channel as its own device. -->
      <div
        v-if="mixerChannels.length"
        class="q-mb-md"
        data-testid="mixer-channels"
      >
        <div class="text-caption text-grey-5 text-uppercase q-mb-xs">
          {{ t('workspace.channelsOfMixer') }}
        </div>
        <q-list
          bordered
          separator
        >
          <q-item
            v-for="ch in mixerChannels"
            :key="ch.id"
            clickable
            :data-testid="`mixer-channel-${ch.id}`"
            @click="emit('select', ch.id)"
          >
            <q-item-section>
              <q-item-label>{{ ch.name }}</q-item-label>
              <q-item-label
                v-if="ch.attributes?.source_label || ch.attributes?.device"
                caption
              >
                {{ ch.attributes.source_label || ch.attributes.device }}
              </q-item-label>
            </q-item-section>
            <q-item-section side>
              <q-icon name="open_in_new" />
            </q-item-section>
          </q-item>
        </q-list>
      </div>

      <div
        v-if="!venueId && (needsBookingRequest(device) || device.stockwire_request_status) && stockwire.isEnabled"
        class="q-mb-md"
      >
        <q-btn
          v-if="needsBookingRequest(device)"
          color="warning"
          text-color="black"
          no-caps
          icon="add_shopping_cart"
          data-edit
          :label="t('workspace.requestAdd')"
          data-testid="request-add"
          @click="emit('request-booking', device)"
        />
        <q-badge
          v-else
          :color="device.stockwire_request_status === 'failed' ? 'negative' : 'positive'"
          :label="statusLabel"
        />
      </div>

      <div
        v-if="canShowAssetPanel"
        class="q-mb-md"
        data-testid="stockwire-asset-panel"
      >
        <div class="text-caption text-grey-5 text-uppercase q-mb-xs">
          {{ t('workspace.bind.title') }}
        </div>
        <StockwireAssetSummary :asset="boundAsset" />
        <div class="row q-gutter-sm">
          <q-btn
            v-if="canManageAssetLink"
            color="primary"
            no-caps
            icon="link"
            :label="boundAsset.isBound ? t('workspace.bind.change') : t('workspace.bind.bind')"
            data-testid="bind-open"
            data-readonly-allowed
            @click="bindOpen = true"
          />
          <q-btn
            v-if="boundAsset.isBound && canManageAssetLink"
            flat
            color="negative"
            no-caps
            icon="link_off"
            data-edit
            :label="t('workspace.bind.unbind')"
            data-testid="bind-unbind"
            data-readonly-allowed
            @click="unbind"
          />
        </div>
      </div>

      <!-- Patch (issue #263): one exact socket on each end, in either direction, written into the
           chosen channel's or bus's chain (or a plain cable). A taken socket asks to move it here. -->
      <q-expansion-item
        v-if="canPatch && !readonly"
        dense
        default-opened
        icon="settings_input_component"
        :label="t('patching.section')"
        data-testid="inspector-patch-section"
      >
        <div class="q-gutter-sm q-pa-sm">
          <q-btn-toggle
            v-model="patchForm.way"
            spread
            no-caps
            dense
            toggle-color="primary"
            :options="[
              { label: t('patching.fromThis'), value: 'from' },
              { label: t('patching.intoThis'), value: 'into' },
            ]"
            data-testid="patch-direction"
          />
          <!-- written in signal order: the sending end first, the receiving end second -->
          <div class="text-caption text-grey-6">
            {{ patchForm.way === 'from' ? t('patching.fromSocketOf', { name: device.name }) : t('patching.fromOther') }}
          </div>
          <SocketPicker
            v-if="patchForm.way === 'from'"
            v-model="patchForm.mine"
            :sockets="jobSockets"
            direction="out"
            :fixed-device="device.id"
            :owner-id="patchForm.owner?.id || null"
            data-testid="patch-this-side"
          />
          <SocketPicker
            v-else
            v-model="patchForm.other"
            :sockets="jobSockets"
            direction="out"
            :device-ids="otherSocketDevices"
            :owner-id="patchForm.owner?.id || null"
            data-testid="patch-other-side"
          />
          <q-icon
            name="south"
            size="sm"
            class="block q-mx-auto text-grey-6"
          />
          <div class="text-caption text-grey-6">
            {{ patchForm.way === 'into' ? t('patching.intoSocketOf', { name: device.name }) : t('patching.intoOther') }}
          </div>
          <SocketPicker
            v-if="patchForm.way === 'into'"
            v-model="patchForm.mine"
            :sockets="jobSockets"
            direction="in"
            :fixed-device="device.id"
            :owner-id="patchForm.owner?.id || null"
            data-testid="patch-this-side"
          />
          <SocketPicker
            v-else
            v-model="patchForm.other"
            :sockets="jobSockets"
            direction="in"
            :device-ids="otherSocketDevices"
            :owner-id="patchForm.owner?.id || null"
            data-testid="patch-other-side"
          />
          <q-select
            v-model="patchForm.owner"
            dense
            outlined
            :options="ownerOptions"
            option-value="id"
            option-label="label"
            :label="t('patching.forOwner')"
            :hint="t('patching.forOwnerHint')"
            data-testid="patch-owner"
          />
          <q-btn
            color="primary"
            no-caps
            :disable="!patchForm.mine || !patchForm.other"
            :loading="patching"
            :label="t('patching.patchAction')"
            data-testid="patch-submit"
            @click="submitPatch"
          />
        </div>
      </q-expansion-item>

      <q-expansion-item
        dense
        :default-opened="!canPatch"
        icon="cable"
        :label="canPatch ? t('patching.otherCable') : t('workspace.connect')"
        data-testid="inspector-connect-section"
      >
        <div class="q-gutter-sm q-pa-sm">
          <q-select
            v-model="form.srcPort"
            dense
            outlined
            emit-value
            map-options
            :options="sourcePortOptions"
            :label="t('workspace.fromPort')"
          />
          <q-select
            v-model="form.dstId"
            dense
            outlined
            emit-value
            map-options
            :options="otherDevices"
            :label="t('workspace.toDevice')"
            data-testid="connect-to-device"
          />
          <q-select
            v-model="form.dstPort"
            dense
            outlined
            emit-value
            map-options
            :disable="!form.dstId"
            :options="dstPortOptions"
            :label="t('workspace.toPort')"
          />
          <q-input
            v-model.number="form.channels"
            dense
            outlined
            type="number"
            min="1"
            :label="t('workspace.channels')"
          />
          <q-banner
            v-if="rejected.length"
            dense
            class="bg-negative text-white"
          >
            <div>{{ t('workspace.connectFailed') }}</div>
            <div
              v-for="issue in rejected"
              :key="issue.message"
              class="text-caption"
            >
              {{ issue.message }}
            </div>
            <template #action>
              <q-btn
                flat
                no-caps
                color="white"
                :label="t('workspace.connectForce')"
                @click="connect(true)"
              />
            </template>
          </q-banner>
          <q-btn
            color="primary"
            no-caps
            :disable="!form.srcPort || !form.dstId || !form.dstPort"
            :label="t('workspace.connectAction')"
            data-testid="connect"
            @click="connect(false)"
          />
          <div
            v-if="deviceConnections.length"
            class="q-mt-sm"
            data-testid="inspector-connections"
          >
            <div class="text-caption text-grey-6 q-mb-xs">
              {{ t('workspace.existingConnections') }}
            </div>
            <q-list
              dense
              bordered
              separator
            >
              <q-item
                v-for="c in deviceConnections"
                :key="c.id"
                :data-direction="c.direction"
                data-testid="inspector-connection"
              >
                <q-item-section
                  side
                  class="q-pr-xs"
                >
                  <q-icon
                    :name="c.direction === 'in' ? 'login' : 'logout'"
                    size="xs"
                    :title="c.direction === 'in' ? t('patching.incoming') : t('patching.outgoing')"
                  />
                </q-item-section>
                <q-item-section>
                  <div class="text-caption">
                    {{ c.fromName }}
                    <span class="text-grey-6">{{ c.fromPort }}</span>
                    → {{ c.toName }}
                    <span class="text-grey-6">{{ c.toPort }}</span>
                  </div>
                  <div
                    v-if="c.patchLabel || c.connector"
                    class="text-caption text-grey-5"
                  >
                    {{ [c.patchLabel, c.connector].filter(Boolean).join(' · ') }}
                  </div>
                </q-item-section>
                <q-item-section side>
                  <q-btn
                    v-if="!readonly"
                    flat
                    dense
                    round
                    icon="link_off"
                    data-edit
                    color="negative"
                    :aria-label="t('workspace.removeConnection')"
                    data-testid="remove-connection"
                    @click="removeConnection(c)"
                  />
                </q-item-section>
              </q-item>
            </q-list>
          </div>
        </div>
      </q-expansion-item>

      <q-expansion-item
        v-if="readonly && graphData"
        dense
        default-opened
        icon="timeline"
        :label="t('workspace.signalFlow')"
        data-testid="inspector-signal-flow"
      >
        <div class="q-pa-sm">
          <SignalFlowDiagram
            :devices="graphDevices"
            :edges="graphEdges"
            :focus-id="device.id"
          />
        </div>
      </q-expansion-item>
      <template v-else>
        <q-expansion-item
          v-for="dir in ['upstream', 'downstream']"
          :key="dir"
          dense
          icon="timeline"
          :label="dir === 'upstream' ? t('workspace.traceUp') : t('workspace.traceDown')"
          @show="loadTrace(dir)"
        >
          <div class="q-pa-sm">
            <div
              v-if="!traces[dir] || !traces[dir].hops.length"
              class="text-grey-6"
            >
              {{ t('workspace.traceEmpty') }}
            </div>
            <q-list
              v-else
              dense
            >
              <q-item
                v-for="hop in traces[dir].hops"
                :key="hop.edge.id"
              >
                <q-item-section>
                  {{ '→ '.repeat(hop.depth) }}{{ devicesById.get(hop.device_id)?.name || '?' }}
                </q-item-section>
              </q-item>
            </q-list>
            <div
              v-if="traces[dir]?.issues.length"
              class="text-negative text-caption"
            >
              {{ t('workspace.traceIssues', { n: traces[dir].issues.length }) }}
            </div>
          </div>
        </q-expansion-item>
      </template>

      <q-expansion-item
        v-if="isNetworkedDomain"
        dense
        icon="router"
        :label="t('workspace.network.title')"
        data-testid="network-panel"
      >
        <div class="q-gutter-sm q-pa-sm">
          <div class="text-caption text-grey-6">
            {{ t('workspace.network.hint') }}
          </div>
          <q-input
            :model-value="attrs.network_ip || ''"
            dense
            outlined
            placeholder="192.168.1.10"
            :label="t('workspace.network.ip')"
            data-testid="network-ip"
            @change="(v) => save({ attributes: { network_ip: v || null } })"
          />
          <q-btn
            v-if="deviceIpWebUi"
            dense
            flat
            no-caps
            icon="open_in_new"
            color="primary"
            class="q-mb-xs"
            :label="t('workspace.network.openWebUi')"
            :href="deviceIpWebUi"
            target="_blank"
            rel="noopener"
            data-testid="network-open-webui"
          >
            <q-tooltip>{{ t('workspace.network.webUiHint') }}</q-tooltip>
          </q-btn>
          <q-input
            :model-value="attrs.network_subnet || ''"
            dense
            outlined
            placeholder="255.255.255.0"
            :label="t('workspace.network.subnet')"
            data-testid="network-subnet"
            @change="(v) => save({ attributes: { network_subnet: v || null } })"
          />
          <q-input
            :model-value="attrs.network_vlan"
            dense
            outlined
            type="number"
            min="0"
            max="4095"
            :label="t('workspace.network.vlan')"
            data-testid="network-vlan"
            @change="(v) => save({ attributes: { network_vlan: v === '' || v === null ? null : Number(v) } })"
          />
          <q-select
            :model-value="attrs.network_protocols || []"
            dense
            outlined
            multiple
            use-chips
            emit-value
            map-options
            :options="networkProtocols"
            :label="t('workspace.network.protocols')"
            data-testid="network-protocols"
            @update:model-value="(v) => save({ attributes: { network_protocols: v || [] } })"
          />
        </div>
        <template v-if="netbox.isEnabled">
          <q-separator class="q-my-sm" />
          <div class="text-caption text-grey-7 q-mb-xs">
            {{ t('workspace.network.netboxTitle') }}
          </div>
          <div class="row q-gutter-xs items-center q-mb-xs">
            <q-chip
              v-if="attrs.netbox_sync_status"
              :color="netboxStatusColor"
              text-color="white"
              dense
            >
              {{ t(`workspace.network.netboxStatus.${attrs.netbox_sync_status}`) }}
            </q-chip>
            <q-btn
              v-if="attrs.netbox_url"
              dense
              flat
              no-caps
              icon="open_in_new"
              color="primary"
              :label="t('workspace.network.netboxOpen')"
              :href="attrs.netbox_url"
              target="_blank"
              rel="noopener"
            />
          </div>
          <q-banner
            v-if="attrs.netbox_sync_status === 'conflict'"
            dense
            rounded
            class="bg-negative text-white q-mb-sm"
          >
            <template #avatar>
              <q-icon name="warning" />
            </template>
            {{ t('workspace.network.netboxConflict') }}
          </q-banner>
          <!-- VLAN → subnet picker: choose a NetBox VLAN, then a prefix/subnet
               inside it. Selecting the subnet sets the device's NetBox prefix
               and draws available IPs from it. The manual CIDR input below is
               kept as a fallback for subnets not tied to a VLAN. -->
          <q-select
            v-if="!readonly"
            :model-value="selectedVlanId"
            dense
            outlined
            emit-value
            map-options
            clearable
            :options="netboxVlanOptions"
            :label="t('workspace.network.netboxVlan')"
            data-testid="network-netbox-vlan"
            :loading="netboxVlansLoading"
            @focus="loadNetboxVlans"
            @update:model-value="onNetboxVlanChange"
          />
          <q-select
            v-if="!readonly && selectedVlanId"
            :model-value="selectedPrefixId"
            dense
            outlined
            emit-value
            map-options
            clearable
            :options="netboxPrefixOptions"
            :label="t('workspace.network.netboxSubnet')"
            data-testid="network-netbox-subnet"
            :loading="netboxPrefixesLoading"
            @update:model-value="onNetboxPrefixChange"
          />
          <q-input
            v-if="!readonly"
            :model-value="attrs.network_prefix || ''"
            dense
            outlined
            placeholder="10.0.0.0/24"
            :label="t('workspace.network.netboxPrefix')"
            data-testid="network-netbox-prefix"
            @change="(v) => save({ attributes: { network_prefix: v || null } })"
          />
          <div
            v-if="!readonly"
            class="row q-gutter-xs items-center"
          >
            <q-btn
              dense
              outline
              no-caps
              icon="search"
              :label="t('workspace.network.netboxQuery')"
              :loading="netboxQuerying"
              @click="queryNetboxIps()"
            />
            <q-select
              v-if="netbox.availableIps.length"
              v-model="netboxSelectedIp"
              class="col"
              dense
              outlined
              emit-value
              map-options
              :options="netboxIpOptions"
              :label="t('workspace.network.netboxAvailable')"
              data-testid="network-netbox-ip"
            />
            <q-btn
              dense
              flat
              no-caps
              color="primary"
              icon="check"
              :label="t('workspace.network.netboxAssign')"
              :disable="!netboxSelectedIp"
              :loading="netboxAssigning"
              @click="assignNetboxIp"
            />
          </div>
        </template>
      </q-expansion-item>

      <q-btn
        v-if="canDuplicate"
        flat
        no-caps
        icon="content_copy"
        data-edit
        class="q-mt-md q-mr-sm"
        :label="t('workspace.duplicate')"
        data-testid="device-duplicate"
        @click="emit('duplicate', device)"
      />
      <q-btn
        flat
        color="negative"
        no-caps
        icon="delete"
        data-edit
        class="q-mt-md"
        :label="t('workspace.remove')"
        data-testid="device-remove"
        @click="emit('remove', device)"
      />
    </template>
  </div>
  <DeviceEditDialog
    v-model="detailsOpen"
    :device="device"
    :job-id="jobId"
    :venue-id="venueId"
  />
  <BindStockwireDialog
    v-model="bindOpen"
    :job-id="jobId"
    :device="device"
    :share-token="shareToken"
    :stockwire-product-id="stockwireProductId"
    @bound="onAssetBound"
  />

  <!-- Reusable markdown editor for device notes; opened from the inspector. -->
  <MarkdownEditorDialog
    v-model="notesOpen"
    :title="t('workspace.colNotes')"
    :value="device?.notes || ''"
    @save="(text) => save({ notes: text })"
  />
</template>

<script setup>
import { apiErrorText } from '@/utils/errors';
import { isRevisionConflict } from '@/utils/graph';
import { computed, reactive, ref, watch } from 'vue';
import axios from 'axios';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useGraphStore } from '@/stores/graph';
import { useStagePlotStore } from '@/stores/stageplot';
import { useStockwireStore } from '@/stores/stockwire';
import { useNetboxStore } from '@/stores/netbox';
import { useShureStatusStore } from '@/stores/shureStatus';
import { getApiBaseUrl } from '@/utils/runtime-config';
import { elementChannelIds, legacyId } from '@/utils/graphLegacy';
import { showsList } from '@/utils/channelBadge';
import { useChannelTemplatesStore } from '@/stores/channelTemplates';
import {
  isPlotElement,
  isPowerNode,
  isVirtual,
  isGear,
  outputPointOptions,
  channelsOf,
  outputsOf,
  socketOptions,
  splitSocket,
  portLabelOf,
} from '@/utils/workspace';
import PortUsage from '@/components/PortUsage.vue';
import SocketPicker from '@/components/SocketPicker.vue';
import { usePatch } from '@/composables/usePatch';
import { connectionRows, isCancelled, obviousOwner, patchOwners } from '@/utils/patching';
import RotationControl from '@/components/RotationControl.vue';
import PlacementFields from '@/components/PlacementFields.vue';
import OpticsFields from '@/components/OpticsFields.vue';
import StackOrderControl from '@/components/StackOrderControl.vue';
import CalcInput from '@/components/CalcInput.vue';
import DeviceEditDialog from '@/components/DeviceEditDialog.vue';
import BindStockwireDialog from '@/components/BindStockwireDialog.vue';
import StockwireAssetSummary from '@/components/StockwireAssetSummary.vue';
import SignalFlowDiagram from '@/components/SignalFlowDiagram.vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import MarkdownEditorDialog from '@/components/MarkdownEditorDialog.vue';
import { GEAR_ELEMENTS, gearPresetForDevice, isSpeakerType, objectColor } from '@/utils/plotObjects';
import { isSpeakerLike } from '@/utils/speakerClassify';
import {
  PRESET_CATEGORIES,
  STAGE_PLOT_PRESETS,
  presetById,
  presetColor,
  resolveStagePlotItem,
} from '@/utils/stagePlotPresets';
import {
  defaultBoxCm,
  DOMAIN_SIGNAL,
  POWER_INLETS,
  needsBookingRequest,
  stockwireAssetOf,
} from '@/utils/workspace';

const props = defineProps({
  jobId: { type: String, default: '' },
  // A venue's Standard Base Rig (#267): the same inspector on the venue's graph. Set instead of
  // `jobId`; the job-only parts (stage-plot links, Shure live status, Stockwire booking and asset
  // binding, speaker conversion) are hidden, and the page adds its own bits in the `extra` slot.
  venueId: { type: String, default: '' },
  device: { type: Object, default: null },
  // Read-only views disable editors; a share token may separately authorize asset binding.
  readonly: { type: Boolean, default: false },
  shareToken: { type: String, default: '' },
  canBindAssets: { type: Boolean, default: false },
  graphData: { type: Object, default: null },
  // The floors the item can stand on at its spot ([{ id, name }], lowest first; utils/surfaces
  // levelsAt), from the page that knows the venue's surfaces. With more than one (under a balcony)
  // the item's level can be picked; "Auto" is the lowest, so the deck on stage, the ground elsewhere.
  levels: { type: Array, default: () => [] },
  // roof minus floor (cm) over the item at its level (#269), null when no roof is known there:
  // a speaker mounted higher than this is warned about
  headroomCm: { type: Number, default: null },
  // the job's /camera-specs answer by element id, for a camera's optics hint (#269 phase 4)
  cameraSpecs: { type: Object, default: () => ({}) },
});
const levelOptions = computed(() => [
  { value: null, label: t('workspace.levelAuto') },
  ...props.levels.map((l) => ({ value: l.id, label: l.name })),
]);
const emit = defineEmits(['request-booking', 'remove', 'duplicate', 'select', 'asset-bound', 'close', 'convert-speaker', 'add-from-template']);
// only placeable objects are copied; channels, lists and buses are rows of a list, not map objects
const canDuplicate = computed(() => !isVirtual(props.device));

const { t } = useI18n();
const $q = useQuasar();
const graph = useGraphStore();
const stagePlot = useStagePlotStore();
// the item types that have a channel template ("Add from template…"); a failed load hides it
const channelTemplates = useChannelTemplatesStore();
if (!props.readonly) channelTemplates.ensureLoaded().catch(() => {});
const stockwire = useStockwireStore();
const shureStatus = useShureStatusStore();
const shareApi = axios.create({ baseURL: `${getApiBaseUrl()}/api/v1` });
const graphDevices = computed(() => props.graphData?.devices || graph.devices);
// The graph the writes go to: the job's, or the venue rig's (the store routes both by `scopeKind`).
const scopeId = computed(() => props.venueId || props.jobId);
const scopeKind = computed(() => (props.venueId ? 'venue' : 'job'));
// A stage-plot object. On a job that is a `plot_element` node; a venue rig stores its placed presets
// as plain devices carrying `element_type` (VenueBaseRigPage.venueAddPreset), so those count too.
const isElement = computed(
  () =>
    props.device?.kind === 'plot_element' ||
    (!!props.venueId && !!props.device?.attributes?.element_type),
);
// Links to a channel, gear, output, video input or lens are kept by the job's stage plot store, so
// they exist on a job's plot elements only.
const hasPlotLinks = computed(() => props.device?.kind === 'plot_element' && !props.venueId);
const graphEdges = computed(() => props.graphData?.edges || graph.edges);
// Shure wireless receiver (issue #198, phase 6): live Link telemetry (realtime-only store) and
// the saved snapshot, both keyed off the graph device row.
const shureAttrs = computed(() => props.device?.attributes?.shure || {});
const shureLive = computed(
  () =>
    (shureStatus.forJob(props.jobId)?.receivers || []).find(
      (r) => r.device_id === String(props.device?.id),
    ) || null,
);

// A plot object links to a channel (a performer's name goes onto it) and to a device (the
// microphone or other gear they use). Links are set by legacy id, through the plot store.
const elementLinks = computed(() => {
  if (props.device?.kind !== 'plot_element') return {};
  return stagePlot.elements.find((e) => e.id === legacyId(props.device)) || {};
});
// Which other item owns each channel: a channel belongs to one item only (the server refuses a
// second), so those are listed but disabled, with the owner's name.
const channelOwners = computed(() => {
  const mine = legacyId(props.device);
  const owners = new Map();
  for (const element of stagePlot.elements) {
    if (element.id === mine) continue;
    for (const id of element.linked_channel_ids || []) owners.set(id, element.label || element.element_type);
  }
  return owners;
});
const channelOptions = computed(() =>
  graphDevices.value
    .filter((d) => d.kind === 'channel')
    .sort((a, b) => (a.attributes.channel_number || 0) - (b.attributes.channel_number || 0))
    .map((d) => {
      const owner = channelOwners.value.get(legacyId(d));
      const label = `${d.attributes.channel_number || ''} ${d.name}`.trim();
      return {
        value: legacyId(d),
        label: owner ? `${label} (${t('stagePlot.channelOnItem', { item: owner })})` : label,
        disable: Boolean(owner),
      };
    }),
);
// --- The item's channels (issue #325) ----------------------------------------------------------
// `ownIds` are the legacy ids the element stores; `ownChannels` the channel nodes they name, in the
// element's order (an id whose channel is gone, deleted live, drops out).
// The share view passes its own graph (`graphData`), which the plot store does not read, so the ids
// then come from the node itself.
const ownIds = computed(() =>
  props.graphData ? elementChannelIds(props.device?.attributes) : elementLinks.value.linked_channel_ids || [],
);
const ownChannels = computed(() => {
  const byLegacy = new Map(graphDevices.value.filter((d) => d.kind === 'channel').map((d) => [String(legacyId(d)), d]));
  return ownIds.value
    .map((id) => byLegacy.get(String(id)))
    .filter(Boolean)
    .map((d) => ({ id: d.id, legacyId: String(legacyId(d)), number: d.attributes?.channel_number ?? null, name: d.name, listId: d.attributes?.list_id || null }));
});
// The list under the item on the plot: its own choice, else on from two channels (channelBadge.js)
const channelListShown = computed(() => showsList(props.device?.attributes?.channel_list, ownChannels.value.length));
const hasTemplate = computed(() => {
  const type = props.device?.attributes?.element_type || props.device?.attributes?.preset_id;
  return Boolean(type && channelTemplates.item(type));
});
// Link an existing channel: every channel not already the item's; one on another item is listed,
// disabled, with that item's name. Typing filters by number or name.
const linkFilter = ref('');
const linkOptions = computed(() => {
  const own = new Set(ownIds.value.map(String));
  const needle = linkFilter.value.trim().toLowerCase();
  return channelOptions.value.filter((o) => !own.has(String(o.value)) && (!needle || o.label.toLowerCase().includes(needle)));
});
function filterLinkOptions(value, update) {
  update(() => {
    linkFilter.value = value || '';
  });
}
// Each change sends the whole ordered list, built from the store; the store only catches up after
// the write's refetch, so a second click before then would send a list without the first change
// (unlinking B then C quickly would link B again). The buttons wait while a write is out.
const linkBusy = ref(false);
async function linkChannelIds(ids) {
  if (linkBusy.value) return;
  linkBusy.value = true;
  try {
    await linkElement({ linked_channel_ids: ids });
  } finally {
    linkBusy.value = false;
  }
}
function moveChannel(index, step) {
  const ids = ownChannels.value.map((c) => c.legacyId);
  const [moved] = ids.splice(index, 1);
  ids.splice(index + step, 0, moved);
  linkChannelIds(ids);
}
function unlinkChannel(channel) {
  linkChannelIds(ownChannels.value.filter((c) => c.id !== channel.id).map((c) => c.legacyId));
}
// Deleting a channel unlinks it from the item on the server at once (issue #322), so only the
// channel itself is deleted here.
function deleteChannel(channel) {
  $q.dialog({
    title: t('stagePlot.channelDelete'),
    message: t('stagePlot.channelDeleteAsk', { name: `${channel.number ?? ''} ${channel.name || ''}`.trim() }),
    cancel: true,
    persistent: true,
  }).onOk(async () => {
    try {
      await graph.deleteDevice(scopeId.value, channel.id);
    } catch (err) {
      if (!isRevisionConflict(err)) $q.notify({ type: 'negative', message: apiErrorText(err) });
    }
  });
}
// Add N new channels named after the item ("Keys 2", "Keys 3" ... after the ones it has), placed by
// the template rules (empty rows of the list first) in one request; the list is the one its main
// channel is in, else the server's choice (the job's first list, or a new one).
const addCount = ref(1);
const adding = ref(false);
async function addChannels() {
  const count = Math.min(32, Math.max(1, Math.round(Number(addCount.value) || 1)));
  const base = (props.device?.attributes?.label || props.device?.name || t('stagePlot.channelDefaultName')).trim();
  const have = ownChannels.value.length;
  const channels = Array.from({ length: count }, (_, i) => ({
    name: have + count > 1 ? `${base} ${have + i + 1}` : base,
  }));
  adding.value = true;
  try {
    await graph.placeItem(scopeId.value, {
      element_id: legacyId(props.device),
      list_id: ownChannels.value[0]?.listId || undefined,
      channels,
    });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    adding.value = false;
  }
}

const gearOptions = computed(() =>
  graphDevices.value
    .filter((d) => !isVirtual(d) && !isPlotElement(d))
    .map((d) => ({ value: legacyId(d), label: d.name })),
);
// The look choices for gear on the plan: automatic (what gearPresetForDevice guesses) plus every
// "Add gear" preset, grouped by audio / video / lighting in the label like the dropdown.
const gearLookOptions = computed(() => {
  const auto = gearPresetForDevice({
    ...props.device,
    attributes: { ...props.device?.attributes, gear_type: '' },
  });
  return [
    { value: '', label: `${t('workspace.gearLookAuto')}${auto ? ` (${gearLabel(auto)})` : ''}` },
    ...GEAR_ELEMENTS.map((g) => ({
      value: g.type,
      label: `${t(`workspace.gearGroup.${g.group}`)} · ${gearLabel(g)}`,
    })),
  ];
});
const gearLabel = (g) => (g.labelKey ? t(g.labelKey, g.label || g.type) : g.label);
// --- stageplot preset instance -----------------------------------------------------------------
// A placed item stores preset_id plus overrides; the catalogue stays untouched. A legacy item with
// no preset_id shows the auto-guessed one but is not rewritten until the user actually picks it.
const presetId = computed(() => {
  const explicit = presetById(props.device?.attributes?.preset_id);
  if (explicit) return explicit.id;
  const item = resolveStagePlotItem(props.device);
  return item.presetId;
});
// The picker groups by category; the inspector's select is a flat list in that same category
// order, with the category in the label so a long catalogue is still scannable.
const presetOptions = PRESET_CATEGORIES.flatMap((c) =>
  STAGE_PLOT_PRESETS.filter((p) => p.category === c.id).map((p) => ({
    value: p.id,
    label: `${t(c.labelKey)} · ${t(p.labelKey)}`,
  })),
);
const itemColor = computed(() => props.device?.attributes?.color || '');
const presetDefaultColor = computed(() => presetColor(presetById(presetId.value)));
const HEX = /^#[0-9a-fA-F]{6}$/;
// Show the colour the canvas actually draws. A legacy item keeps objectColor()/the domain fill,
// not the category accent of the preset whose icon it merely guessed.
const resolvedColor = computed(() =>
  resolveStagePlotItem(props.device, objectColor(props.device) || '#455A64').color,
);
const normalisedColor = computed(() =>
  HEX.test(itemColor.value)
    ? itemColor.value
    : HEX.test(resolvedColor.value)
      ? resolvedColor.value
      : presetDefaultColor.value,
);
function setColor(event) {
  const value = String(event?.target?.value || event || '');
  if (HEX.test(value)) save({ attributes: { color: value } });
}
const itemScale = computed(() => Number(props.device?.attributes?.scale) || 1);
const itemStackOrder = computed(() => Number(props.device?.attributes?.stack_order) || 0);

function setPreset(id) {
  const p = presetById(id);
  if (!p) return;
  // Switching the preset resets the icon/size/colour defaults. Rotation is deliberately left
  // alone: changing an icon must not silently turn a placed item around.
  // A preset-created item keeps element_type in step with preset_id. A legacy item (e.g.
  // speaker_main) keeps its element_type: acoustics, cable routing and PDF wedges key on it, so
  // only its appearance changes.
  const createdAsPreset = !!presetById(props.device?.attributes?.element_type);
  save({
    attributes: {
      preset_id: id,
      ...(createdAsPreset ? { element_type: id } : {}),
      color: presetColor(p),
      directional: p.directional,
      width_cm: p.w,
      depth_cm: p.h,
      scale: 1,
    },
  });
}

function setScale(value) {
  const attrs = props.device?.attributes || {};
  const p = presetById(presetId.value);
  const scale = Math.min(5, Math.max(0.2, Number(value) || 1));
  // Scale the dimensions the item ACTUALLY has, not the (possibly guessed) preset default: a
  // legacy 160x80 table must not become a square 90x90 just because its icon guessed generic.
  // Undo the current scale first so manual width/height edits are preserved too.
  const from = Number(attrs.scale) || 1;
  const baseW = (Number(attrs.width_cm) || p?.w || 60) / from;
  const baseH = (Number(attrs.depth_cm) || p?.h || 60) / from;
  save({ attributes: { scale, width_cm: baseW * scale, depth_cm: baseH * scale } });
}

const setStackOrder = (value) => save({ attributes: { stack_order: value } });
const stackValues = () => graphDevices.value.map((d) => Number(d.attributes?.stack_order) || 0);
function bringToFront() {
  save({ attributes: { stack_order: Math.max(0, ...stackValues()) + 1 } });
}
function sendToBack() {
  save({ attributes: { stack_order: Math.min(0, ...stackValues()) - 1 } });
}

// Elements that can draw power (an active speaker, a screen, a rack ...) take their power inlet
// from the device they are linked to; people, tables and risers do not.
const isSpeaker = computed(() => isSpeakerType(props.device?.attributes?.element_type));
// A camera or projector on the plot: its optics live on the device it is linked to.
const opticsKind = computed(() => {
  const type = props.device?.attributes?.element_type;
  if (type === 'camera' || type === 'ptz_camera') return 'camera';
  return type === 'projector' ? 'projector' : null;
});
const linkedDevice = computed(() => {
  const id = elementLinks.value.linked_device_id;
  return id ? graphDevices.value.find((d) => legacyId(d) === id) || null : null;
});
async function saveLinked(changes) {
  if (props.readonly || !linkedDevice.value) return;
  try {
    await graph.updateDevice(scopeId.value, linkedDevice.value.id, changes);
  } catch (err) {
    if (!isRevisionConflict(err)) $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}
// A speaker device only needs one plot element. Converting it twice would draw two boxes and
// double-count the emitter in the level map, so hide the action once it is linked.
const alreadyConverted = computed(() => {
  const id = props.device ? legacyId(props.device) : null;
  return !!id && stagePlot.elements.some((e) => e.linked_device_id === id);
});
const acousticFields = [
  // height and tilt are the placement fields now (PlacementFields: elevation and pitch, #269 4e)
  { key: 'coverage_angle_v', label: 'stagePlot.coverageAngleV', testid: 'speaker-angle-v', min: 0, max: 360 },
  { key: 'sensitivity_db', label: 'stagePlot.sensitivity', testid: 'speaker-sensitivity', min: 0, max: 140 },
  { key: 'rated_power_w', label: 'stagePlot.ratedPower', testid: 'speaker-power', min: 0, max: 1000000 },
];
// The inspector writes graph attributes directly, so the limits the plot-element API enforces on
// writes are applied here: a typed 120 degree downtilt becomes 90 instead of an invalid value.
const clampField = (field, raw) => Math.min(field.max, Math.max(field.min, Number(raw) || 0));
const isCameraOrProjector = computed(() =>
  ['camera', 'projector'].includes(props.device?.attributes?.element_type),
);
const outputPoints = computed(() => outputPointOptions(graphDevices.value, graphEdges.value));
// A mixer owns a channel list: its channels are their own entities (subdevices of the mixer), not
// buried ports. List them so the crew/editor can open a channel's own inspector from the mixer.
const mixerChannels = computed(() =>
  props.device?.sound_list_id
    ? channelsOf(graphDevices.value, props.device.sound_list_id)
    : [],
);
const videoInputOptions = computed(() =>
  graphDevices.value
    .filter((d) => d.kind === 'video_input')
    .map((d) => ({ value: legacyId(d), label: `${d.attributes.input_number || ''} ${d.name}`.trim() })),
);
const lensOptions = computed(() =>
  graphDevices.value
    .filter((d) => d.kind === 'lens')
    .map((d) => ({ value: legacyId(d), label: d.name })),
);
const NO_POWER_ELEMENTS = new Set([
  'performer',
  'instrument',
  'table',
  'chair',
  'riser',
  'dais',
  'custom',
  'microphone',
  'mic_condenser',
  'mic_lavalier',
  'mic_boundary',
  'mic_clip',
]);
const isPowerable = computed(
  () => props.device?.kind === 'plot_element' && !NO_POWER_ELEMENTS.has(props.device.attributes?.element_type),
);
const linkedGear = computed(() =>
  elementLinks.value.linked_device_id
    ? graphDevices.value.find((d) => d.legacy_ref === `device:${elementLinks.value.linked_device_id}`) || null
    : null,
);
async function setLinkedInlet(value) {
  try {
    await graph.updateDevice(scopeId.value, linkedGear.value.id, { attributes: { power_inlet: value } });
  } catch (err) {
    if (!isRevisionConflict(err)) $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

// A speaker or screen without a device gets one (named after it) so its power can be set.
async function createDeviceForElement() {
  let created = null;
  try {
    created = await graph.createAudioDevice(scopeId.value, { name: props.device.name, device_type: 'other' });
    await stagePlot.updateElement(props.jobId, legacyId(props.device), { linked_device_id: legacyId(created) });
  } catch (err) {
    // a device made but not linked would be left behind (and made again on the next try)
    if (created) await graph.deleteDevice(scopeId.value, created.id).catch(() => {});
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}
// Gear plugged into a power node shows where, and can be unplugged (the node keeps its other loads).
const pluggedNode = computed(() =>
  props.device?.attributes?.power_node_id
    ? graphDevices.value.find((d) => d.id === props.device.attributes.power_node_id) || null
    : null,
);
async function unplug() {
  try {
    await graph.assignLoad(scopeId.value, props.device.id, { power_node_id: null });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

// Unbinding clears both the bound asset and its mirrored Stockwire device ID; no rental allocation is released.
async function unbind() {
  try {
    const updated = props.shareToken
      ? (
          await shareApi.delete(
            `/jobs/${props.jobId}/devices/${props.device.id}/asset-binding`,
            {
              params: {
                token: props.shareToken,
                expected_revision: props.device.revision,
              },
            },
          )
        ).data
      : await graph.unbindStockwireAsset(scopeId.value, props.device.id);
    emit('asset-bound', updated);
  } catch (err) {
    if (props.shareToken || !isRevisionConflict(err)) {
      $q.notify({ type: 'negative', message: apiErrorText(err) });
    }
  }
}

async function linkElement(links) {
  try {
    await stagePlot.updateElement(props.jobId, legacyId(props.device), links);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}
const form = reactive({ srcPort: null, dstId: null, dstPort: null, channels: 1 });
const rejected = ref([]);
const traces = reactive({ upstream: null, downstream: null });
// The device's own connections, so the connect section shows what is already patched to it (a
// freshly made connection appears here immediately, without opening the trace). Listed in signal
// order, what comes in before what goes out, with the socket on both ends (issue #263).
const deviceConnections = computed(() =>
  connectionRows(graphEdges.value, props.device, devicesById.value, portLabelOf),
);

// --- patching (issue #263) ----------------------------------------------------------------------
// The job's sockets and who holds them (GET /graph/sockets): the pickers, the port usage and the
// "For" pre-fill all read them. Reloaded when the device changes, after a patch, and when the graph
// changes under us (another client patched: the realtime events update the store).
const patcher = usePatch();
const jobSockets = ref([]);
const patching = ref(false);
const patchForm = reactive({ way: 'from', mine: null, other: null, owner: null });
const canPatch = computed(
  () => !!props.device && jobSockets.value.some((r) => r.device_id === props.device.id),
);
const otherSocketDevices = computed(() => [
  ...new Set(jobSockets.value.map((r) => r.device_id).filter((id) => id !== props.device?.id)),
]);
const plainCable = computed(() => ({ kind: null, id: null, label: t('patching.plainCable') }));
const ownerOptions = computed(() => [
  plainCable.value,
  ...patchOwners(graphDevices.value, [props.device?.id, patchForm.other?.device_id]),
]);
async function loadJobSockets() {
  if (props.readonly || !scopeId.value || !props.device || isVirtual(props.device)) {
    jobSockets.value = [];
    return;
  }
  try {
    jobSockets.value = await patcher.loadSockets(scopeId.value, null, { scope: scopeKind.value });
  } catch {
    jobSockets.value = []; // the section just stays hidden; the old connect form still works
  }
}
let socketTimer = null;
const graphSignature = computed(() =>
  [...graphEdges.value.map((e) => `${e.id}:${e.revision}`), ...graphDevices.value.map((d) => `${d.id}:${d.revision}`)].join(','),
);
watch(graphSignature, () => {
  clearTimeout(socketTimer);
  socketTimer = setTimeout(loadJobSockets, 300);
});
watch(
  () => props.device?.id,
  () => {
    Object.assign(patchForm, { way: 'from', mine: null, other: null, owner: plainCable.value });
    loadJobSockets();
  },
  { immediate: true },
);
watch(
  () => patchForm.way,
  () => Object.assign(patchForm, { mine: null, other: null }),
);
// "For" follows the other device: the channel that device feeds (its mic), or the only channel or
// bus running through the two, is the obvious owner; a choice that no longer applies falls back to
// a plain cable. Clearing the other side (as a finished patch does) is not a new choice: "For" is
// kept. Re-deriving it then raced the graph update of the patch itself: until the channel's new
// route arrived, it did not yet run through this device, so "For" fell back to a plain cable and
// the socket just patched for that channel read as taken.
watch(
  () => patchForm.other?.device_id,
  (otherId) => {
    if (!otherId) return;
    const owners = ownerOptions.value.filter((o) => o.id);
    const obvious = obviousOwner(owners);
    if (obvious) patchForm.owner = obvious;
    else if (!owners.some((o) => o.id === patchForm.owner?.id)) patchForm.owner = plainCable.value;
  },
);
async function submitPatch() {
  const fromThis = patchForm.way === 'from';
  const src = fromThis ? patchForm.mine : patchForm.other;
  const dst = fromThis ? patchForm.other : patchForm.mine;
  if (!src || !dst) return;
  const port = (props.device.ports || []).find((p) => p.id === patchForm.mine.port_id);
  const signal = port?.signal || DOMAIN_SIGNAL[props.device.domain];
  const owner = patchForm.owner?.id ? { kind: patchForm.owner.kind, id: patchForm.owner.id } : null;
  patching.value = true;
  try {
    const result = await patcher.patch(
      scopeId.value,
      { src, dst, signal: signal === 'video' ? 'video' : 'audio', owner },
      { scope: scopeKind.value },
    );
    if (isCancelled(result)) return;
    $q.notify({ type: 'positive', message: t('patching.patched') });
    patchForm.other = null;
    await loadJobSockets();
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    patching.value = false;
  }
}

// AVL signal domains (audio/video/lighting) carry IP-networked control gear; power and
// rigging nodes don't, so the Network & Control panel is hidden for them.
const NETWORK_PROTOCOLS = [
  { label: 'Dante', value: 'dante' },
  { label: 'NDI', value: 'ndi' },
  { label: 'ArtNet', value: 'artnet' },
  { label: 'sACN', value: 'sacn' },
];
const networkProtocols = NETWORK_PROTOCOLS;
const isNetworkedDomain = computed(() =>
  ['audio', 'video', 'lighting'].includes(props.device?.domain),
);
// Snapshot of the device's attribute bag; new keys (network_*) are merged in by the
// shallow-merge update path, so sibling keys are never clobbered by a single-field edit.
const attrs = computed(() => props.device?.attributes || {});
const deviceIpWebUi = computed(() => {
  const ip = props.device?.attributes?.network_ip;
  return ip ? `http://${ip}` : null;
});

// --- NetBox integration (IPAM/DCIM) -------------------------------------
// When enabled, technicians can pull available IPs from NetBox and assign them
// directly to this device, and conflicts pushed from NetBox surface here. The
// whole block is hidden unless the integration is enabled (see netbox store).
const netbox = useNetboxStore();
const netboxQuerying = ref(false);
const netboxAssigning = ref(false);
const netboxSelectedIp = ref(null);
const selectedVlanId = ref(null);
const selectedPrefixId = ref(null);
const netboxVlansLoading = ref(false);
const netboxPrefixesLoading = ref(false);

const netboxIpOptions = computed(() =>
  (netbox.availableIps || []).map((ip) => ({ label: ip.address, value: ip.address })),
);

const netboxVlanOptions = computed(() =>
  (netbox.vlans || []).map((v) => ({
    label: v.vid != null ? `${v.vid} — ${v.name || v.slug}` : (v.name || v.slug),
    value: v.id,
  })),
);

const netboxPrefixOptions = computed(() =>
  (netbox.prefixes || []).map((p) => ({
    label: p.prefix + (p.description ? ` (${p.description})` : ''),
    value: p.id,
    prefix: p.prefix,
  })),
);

async function loadNetboxVlans() {
  if (netbox.vlans.length) return;
  netboxVlansLoading.value = true;
  try {
    await netbox.loadVlans();
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    netboxVlansLoading.value = false;
  }
}

async function onNetboxVlanChange(vlanId) {
  selectedVlanId.value = vlanId;
  selectedPrefixId.value = null;
  netbox.prefixes = [];
  if (!vlanId) return;
  netboxPrefixesLoading.value = true;
  try {
    await netbox.loadPrefixes(vlanId);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    netboxPrefixesLoading.value = false;
  }
}

async function onNetboxPrefixChange(prefixId) {
  selectedPrefixId.value = prefixId;
  const opt = netboxPrefixOptions.value.find((o) => o.value === prefixId);
  if (!opt) return;
  // Persist the chosen subnet as the device's NetBox prefix, then draw available
  // IPs from it so the rest of the assignment flow is unchanged.
  await save({ attributes: { network_prefix: opt.prefix } });
  await queryNetboxIps(opt.prefix);
}
const netboxStatusColor = computed(() => {
  const s = props.device?.attributes?.netbox_sync_status;
  return { ok: 'positive', conflict: 'negative', error: 'negative', pending: 'warning' }[s] || 'grey';
});

async function queryNetboxIps(prefixOverride) {
  const prefix = prefixOverride || props.device?.attributes?.network_prefix;
  if (!prefix) {
    $q.notify({ type: 'warning', message: t('workspace.network.netboxNeedsSubnet') });
    return;
  }
  netboxQuerying.value = true;
  try {
    await netbox.queryIps(prefix);
    netboxSelectedIp.value = null;
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    netboxQuerying.value = false;
  }
}

async function assignNetboxIp() {
  if (!netboxSelectedIp.value) return;
  netboxAssigning.value = true;
  try {
    const res = await netbox.assignIp({
      device_id: props.device.id,
      prefix: props.device?.attributes?.network_prefix || undefined,
      address: netboxSelectedIp.value,
    });
    if (res?.ok) {
      $q.notify({
        type: 'positive',
        message: t('workspace.network.netboxAssigned', { ip: res.ip }),
      });
    } else {
      $q.notify({ type: 'warning', message: res?.message || 'NetBox assignment failed' });
    }
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    netboxAssigning.value = false;
  }
}

// Gear (not plot elements, power nodes or virtual list nodes) has a full dialog: ports, weight,
// power, camera specs. It opens from here so any device reached through the inspector can use it.
const detailsOpen = ref(false);
const bindOpen = ref(false);
// Device-notes editor is the shared MarkdownEditorDialog.
const notesOpen = ref(false);
const stockwireProductId = computed(
  () => props.device?.stockwire_product_id || props.device?.attributes?.stockwire_product_id || null,
);
// The bound Stockwire inventory asset, if any, surfaced from the device's attribute bag.
const boundAsset = computed(() => {
  // Show the scanned/typed code (stockwire_asset_code) to the user, not the resolved
  // Stockwire DB id — that's what a crew member will scan to locate this device.
  return stockwireAssetOf(props.device);
});
const canEditDetails = computed(
  () =>
    props.device &&
    !props.readonly &&
    !isPlotElement(props.device) &&
    !isElement.value &&
    !isPowerNode(props.device) &&
    !isVirtual(props.device),
);
// asset binding is a rental (job) thing: a venue's house gear is not booked or bound
const canShowAssetPanel = computed(() => Boolean(props.device && isGear(props.device) && !props.venueId));
const canManageAssetLink = computed(
  () => canEditDetails.value || (props.readonly && props.canBindAssets && canShowAssetPanel.value),
);
function onAssetBound(device) {
  emit('asset-bound', device);
}
const devicesById = computed(() => new Map(graphDevices.value.map((d) => [d.id, d])));
const isMixer = (d) => d && (d.kind === 'mixer' || d.device_type === 'mixer');
// Connection targets are real gear only: channels, buses (channel lists), outputs, DMX/video
// virtual nodes, plot elements and power nodes are not endpoints you patch *into*, so offering
// them in the "to device" picker would let a user wire a cable to a non-device (a channel appears
// as its own entity elsewhere, but it is never a connection target).
const otherDevices = computed(() =>
  graphDevices.value
    .filter((d) => d.id !== props.device?.id && isGear(d))
    .map((d) => ({ label: d.name, value: d.id })),
);
// Source ("from") ports: the device's own out-ports, plus — when this device is a mixer — each of
// its channels and output buses as a selectable source. A `node:<id>` value means the edge leaves
// that sub-node's `out` port (so you can send from a specific channel, not just the mixer's jack).
const sourcePortOptions = computed(() => {
  const base = portOptions(props.device, 'out');
  if (!isMixer(props.device)) return base;
  const listId = props.device.sound_list_id;
  const subs = [
    ...channelsOf(graphDevices.value, listId).map((ch) => ({
      // the physical mixer input a channel is fed from is part of the signal flow, so surface it
      label: `${ch.name}${ch.attributes?.mixer_input ? ` (${ch.attributes.mixer_input})` : ""} · channel out`,
      value: `node:${ch.id}`,
    })),
    ...outputsOf(graphDevices.value, listId).map((o) => ({
      label: `${o.name} · bus out`,
      value: `node:${o.id}`,
    })),
  ];
  return [...base, ...subs];
});
// Destination ("to") ports: when the chosen gear is a mixer, offer its channels as the targets —
// each ends on the channel's `in` port, which is the *true end of the signal chain* (a mic or a
// digital stagebox terminates on the channel, not on the mixer's physical jack). Generic in-ports
// of the mixer are still offered for the rare direct-to-jack case.
const dstDevice = computed(() => devicesById.value.get(form.dstId));
const dstPortOptions = computed(() => {
  const d = dstDevice.value;
  if (!d) return [];
  if (!isMixer(d)) return socketOptions(d, 'in');
  const listId = d.sound_list_id;
  const subs = channelsOf(graphDevices.value, listId).map((ch) => ({
    // the physical mixer input a channel is fed from is part of the signal flow, so surface it
    label: `${ch.name}${ch.attributes?.mixer_input ? ` (${ch.attributes.mixer_input})` : ""} · channel in`,
    value: `node:${ch.id}`,
  }));
  return [...subs, ...socketOptions(d, 'in')];
});
function resolveNodeRef(ref) {
  // `node:<id>` selects a sub-node (channel/bus) of a mixer; plain ids stay as the device/port.
  if (typeof ref === 'string' && ref.startsWith('node:')) return { id: ref.slice(5), port: null };
  return { id: null, port: ref };
}
const statusLabel = computed(() => {
  const status = props.device?.stockwire_request_status;
  if (status === 'failed') return t('workspace.requestFailed');
  if (status === 'pending') return t('workspace.pending');
  return props.device?.stockwire_booked ? t('workspace.booked') : t('workspace.requested');
});

function portOptions(device, direction) {
  return (device?.ports || [])
    .filter((p) => p.direction === direction)
    .map((p) => ({ label: `${p.id}${p.connector ? ` (${p.connector})` : ''}`, value: p.id }));
}

watch(
  () => props.device?.id,
  () => {
    Object.assign(form, { srcPort: null, dstId: null, dstPort: null, channels: 1 });
    rejected.value = [];
    traces.upstream = null;
    traces.downstream = null;
    // The VLAN/subnet picks are local to the device being edited; clear them so
    // a freshly opened device doesn't show the previous device's selection. The
    // stored `network_prefix` (the real source of truth) is untouched.
    selectedVlanId.value = null;
    selectedPrefixId.value = null;
    netbox.prefixes = [];
  },
);

async function loadTrace(direction) {
  if (props.graphData) {
    const visited = new Set([props.device.id]);
    const queue = [{ id: props.device.id, depth: 0 }];
    const hops = [];
    while (queue.length) {
      const current = queue.shift();
      const adjacent = graphEdges.value.filter((edge) =>
        direction === 'upstream'
          ? edge.dst_device_id === current.id
          : edge.src_device_id === current.id,
      );
      for (const edge of adjacent) {
        const deviceId =
          direction === 'upstream' ? edge.src_device_id : edge.dst_device_id;
        if (visited.has(deviceId)) continue;
        visited.add(deviceId);
        const depth = current.depth + 1;
        hops.push({ edge, depth, device_id: deviceId });
        queue.push({ id: deviceId, depth });
      }
    }
    traces[direction] = { hops, issues: [] };
    return;
  }
  traces[direction] = await graph.trace(scopeId.value, props.device.id, direction);
}

async function save(changes) {
  if (props.readonly) return;
  try {
    await graph.updateDevice(scopeId.value, props.device.id, changes);
  } catch (err) {
    if (!isRevisionConflict(err)) {
      $q.notify({ type: 'negative', message: apiErrorText(err) });
    }
  }
}

async function connect(force) {
  const src = props.device;
  // A `node:<id>` source/destination means the edge terminates on a mixer sub-node (a channel or
  // output bus) rather than the mixer itself — the channel being the true endpoint of the chain.
  const srcRef = resolveNodeRef(form.srcPort);
  const dstRef = resolveNodeRef(form.dstPort);
  // A socket ("in-xlr3#5") lands on one physical input of a multi-channel port: the port is the
  // id before the `#`, and the socket travels on the edge so validation can check it.
  const dstSplit = dstRef.port ? splitSocket(dstRef.port) : { port: null, socket: null };
  const srcDeviceId = srcRef.id ?? src.id;
  const srcPortId = srcRef.port ?? 'out';
  const dstDeviceId = dstRef.id ?? form.dstId;
  const dstPortId = dstSplit.port ?? 'in';
  const port =
    (devicesById.value.get(srcDeviceId)?.ports || []).find((p) => p.id === srcPortId) ||
    (src.ports || []).find((p) => p.id === srcPortId);
  try {
    // a socket another chain or cable holds is a structured 409 (socket_in_use, #263): ask to move
    // it, as every patch surface does, instead of showing a bare "status code 409"
    const result = await patcher.withMove((move) =>
      graph.createEdge(
        scopeId.value,
        {
          signal: port?.signal || DOMAIN_SIGNAL[src.domain] || 'audio',
          src_device_id: srcDeviceId,
          src_port: srcPortId,
          dst_device_id: dstDeviceId,
          dst_port: dstPortId,
          channels: form.channels || 1,
          attributes: dstSplit.socket ? { dst_socket: dstSplit.socket } : {},
        },
        { force, move },
      ),
    );
    if (isCancelled(result)) return;
    rejected.value = [];
    // reset the form so the new edge shows in the connection list below rather than lingering
    Object.assign(form, { srcPort: null, dstId: null, dstPort: null, channels: 1 });
  } catch (err) {
    const detail = err.response?.data?.detail;
    if (detail?.code === 'invalid_connection') rejected.value = detail.issues;
    else $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

// A connection drawn from a chain is redrawn by the next sync if only its row is deleted, so it is
// removed by freeing this device's socket in the chain (unpatch); a hand-made cable is deleted.
async function removeConnection(row) {
  if (props.readonly) return;
  try {
    if (row.derived && row.mine.socket) await patcher.unpatch(scopeId.value, row.mine, { scope: scopeKind.value });
    else await graph.deleteEdge(scopeId.value, row.id);
    await loadJobSockets();
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}
</script>

<style scoped>
/* Read-only crew view keeps editors inert and hides actions except those explicitly authorized
   by the share token, such as Stockwire asset binding. */
.inspector-readonly :deep(.q-field) {
  pointer-events: none;
}
.inspector-readonly :deep(.q-btn:not([data-readonly-allowed])) {
  display: none !important;
}
</style>

