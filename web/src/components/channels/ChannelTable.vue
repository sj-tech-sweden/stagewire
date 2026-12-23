<template>
  <AdaptiveTable
    table-id="channels"
    test-prefix="channel"
    :columns="columns"
    flat
    dense
    bordered
    :rows="channels"
    row-key="id"
    :rows-per-page-options="[0]"
    hide-bottom
    class="channel-table"
    data-testid="channel-table"
    :table-row-class-fn="(row) => (selection.litSet.has(row.id) ? 'channel-row--lit' : '')"
    @row-click="(evt, row) => pickRow(evt, row.id)"
  >
    <template #body-cell-number="slot">
      <q-td :props="slot">
        <div class="row items-center no-wrap">
          <q-checkbox
            v-if="picking"
            :model-value="picked.has(legacyId(slot.row))"
            dense
            :aria-label="t('bulkRows.pick')"
            data-testid="row-pick"
            @update:model-value="pick(slot.row)"
          />
          <div
            class="channel-drag-handle"
            role="button"
            :aria-label="t('workspace.dragChannel')"
            :title="t('workspace.dragChannel')"
            :data-drag-handle="slot.row.id"
            data-testid="channel-drag-handle"
            @pointerdown="(e) => rowDrag.start(e, slot.row.id)"
            @contextmenu.prevent
          >
            <q-icon
              name="drag_indicator"
              size="18px"
            />
          </div>
          <!-- line check (issue #344): heard yet? only while a check runs -->
          <q-icon
            v-if="checkRunning"
            :name="heardSet.has(String(slot.row.attributes.channel_number)) ? 'check_circle' : 'radio_button_unchecked'"
            :color="heardSet.has(String(slot.row.attributes.channel_number)) ? 'positive' : 'grey-6'"
            size="18px"
            data-testid="line-check-mark"
            :data-heard="String(heardSet.has(String(slot.row.attributes.channel_number)))"
          >
            <q-tooltip>{{ t("workspace.lineCheckHeard") }}</q-tooltip>
          </q-icon>
          <q-input
            :model-value="slot.row.attributes.channel_number"
            dense
            borderless
            type="number"
            class="col"
            @change="(v) => setNumber(slot.row, Number(v))"
          />
        </div>
      </q-td>
    </template>
    <template #body-cell-name="slot">
      <q-td :props="slot">
        <q-input
          :model-value="slot.row.name"
          dense
          borderless
          data-testid="channel-label"
          @change="(v) => save(slot.row, { name: v })"
        />
      </q-td>
    </template>
    <template #body-cell-input_type="slot">
      <q-td :props="slot">
        <div class="row items-center q-gutter-x-xs no-wrap">
          <q-select
            :model-value="slot.row.attributes.input_type"
            dense
            borderless
            clearable
            emit-value
            map-options
            :options="inputTypes"
            class="col"
            style="min-width: 0"
            @update:model-value="(v) => saveAttr(slot.row, 'input_type', v)"
          />
          <q-input
            v-if="slot.row.attributes.input_type === 'wireless'"
            :model-value="slot.row.attributes.wireless_pack"
            dense
            borderless
            class="col"
            style="min-width: 0"
            :placeholder="t('channels.fieldWirelessPack')"
            data-testid="wireless-pack"
            @change="(v) => saveAttr(slot.row, 'wireless_pack', v)"
          />
        </div>
        <div
          v-if="slot.row.attributes.input_type === 'wireless'"
          class="row items-start q-gutter-x-xs q-mt-xs"
          style="flex-wrap: wrap"
        >
          <q-input
            :model-value="slot.row.attributes.wireless_frequency_mhz"
            dense
            borderless
            type="number"
            step="0.001"
            class="col"
            style="min-width: 90px"
            :placeholder="t('channels.fieldWirelessFrequencyMhz')"
            data-testid="wireless-frequency-mhz"
            @change="
              (v) =>
                saveAttr(
                  slot.row,
                  'wireless_frequency_mhz',
                  v === '' || v === null ? null : Number(v),
                )
            "
          />
          <q-input
            :model-value="slot.row.attributes.wireless_group"
            dense
            borderless
            style="width: 56px; flex: 0 0 56px"
            :placeholder="t('channels.fieldWirelessGroup')"
            data-testid="wireless-group"
            @change="(v) => saveAttr(slot.row, 'wireless_group', v || null)"
          />
          <q-input
            :model-value="slot.row.attributes.wireless_channel"
            dense
            borderless
            style="width: 56px; flex: 0 0 56px"
            :placeholder="t('channels.fieldWirelessChannel')"
            data-testid="wireless-channel"
            @change="
              (v) => saveAttr(slot.row, 'wireless_channel', v || null)
            "
          />
        </div>
        <!-- Read-only Shure receiver hint; editing happens in ChannelEditDialog. -->
        <div
          v-if="shureHint(slot.row)"
          class="text-caption text-grey-6 q-mt-xs"
          :data-testid="`shure-receiver-hint-${slot.row.attributes.channel_number}`"
        >
          {{ shureHint(slot.row) }}
        </div>
      </q-td>
    </template>
    <template #body-cell-device="slot">
      <q-td :props="slot">
        <StockwireProductPicker
          :model-value="sourceOf(slot.row)"
          own
          :local-items="gearItems"
          :label="t('channels.fieldDevice')"
          :hint="''"
          borderless
          data-testid="source-picker"
          @update:model-value="(p) => setSource(slot.row, p)"
        />
        <q-btn
          v-if="sourceDevice(slot.row)"
          flat
          dense
          no-caps
          size="sm"
          icon="edit"
          :label="t('workspace.editSource')"
          data-testid="open-source-device"
          @click="editDevice(sourceDevice(slot.row))"
        />
        <q-select
          v-if="sourcePortOptions(slot.row).length > 1"
          :model-value="sourcePortMap[slot.row.id]"
          :options="sourcePortOptions(slot.row)"
          emit-value
          map-options
          dense
          options-dense
          borderless
          :label="t('channels.sourceOutput')"
          data-testid="source-output"
          @update:model-value="(p) => setSourcePort(slot.row, p)"
        />
      </q-td>
    </template>
    <template #body-cell-stand_type="slot">
      <q-td :props="slot">
        <StockwireProductPicker
          :model-value="standOf(slot.row)"
          gear-type="stand"
          own
          :label="t('stockwire.selectStand')"
          :hint="''"
          borderless
          data-testid="stand-picker"
          @update:model-value="(p) => setStand(slot.row, p)"
        />
      </q-td>
    </template>
    <template #body-cell-stereo="slot">
      <q-td :props="slot">
        <q-checkbox
          :model-value="!!slot.row.attributes.stereo"
          dense
          data-testid="channel-stereo"
          @update:model-value="(v) => setStereo(slot.row, v)"
        />
        <q-chip
          v-if="stereoView(slot.row, channels).linked"
          dense
          color="primary"
          text-color="white"
          size="sm"
          data-testid="stereo-side"
        >
          {{ stereoView(slot.row, channels).isL ? "L" : "R" }}
          <q-tooltip>
            {{
              t("channels.stereoLinkedTo", {
                ch: slot.row.attributes.stereo_channel,
              })
            }}
          </q-tooltip>
        </q-chip>
      </q-td>
    </template>
    <template
      v-for="flag in ['phantom_power']"
      #[`body-cell-${flag}`]="slot"
      :key="flag"
    >
      <q-td :props="slot">
        <q-checkbox
          :model-value="!!slot.row.attributes[flag]"
          dense
          :disable="
            flag === 'phantom_power' &&
              slot.row.attributes.stereo_link_role === 'secondary'
          "
          @update:model-value="(v) => saveAttr(slot.row, flag, v)"
        />
      </q-td>
    </template>
    <template #body-cell-instrument_group="slot">
      <q-td :props="slot">
        <q-select
          :model-value="slot.row.attributes.instrument_group || 'other'"
          :options="groupOptions"
          emit-value
          map-options
          dense
          borderless
          :disable="isSecondaryLeg(slot.row)"
          data-testid="channel-group"
          @update:model-value="(v) => saveAttr(slot.row, 'instrument_group', v)"
        >
          <q-tooltip v-if="isSecondaryLeg(slot.row)">
            {{ t("workspace.colourFollowsPrimary") }}
          </q-tooltip>
        </q-select>
      </q-td>
    </template>
    <template #body-cell-color_code="slot">
      <q-td :props="slot">
        <q-btn
          dense
          flat
          no-caps
          class="channel-swatch"
          :class="{ 'channel-swatch--unset': !slot.row.attributes.color_code }"
          :style="swatchStyle(slot.row.attributes.color_code)"
          :disable="isSecondaryLeg(slot.row)"
          :aria-label="t('workspace.colourPick')"
          data-testid="channel-colour"
        >
          <q-tooltip>
            {{
              isSecondaryLeg(slot.row)
                ? t("workspace.colourFollowsPrimary")
                : slot.row.attributes.color_code || t("workspace.colourUnset")
            }}
          </q-tooltip>
          <q-popup-proxy
            v-if="!isSecondaryLeg(slot.row)"
            @hide="commitColour(slot.row)"
          >
            <q-card
              class="q-pa-sm"
              style="width: 260px"
            >
              <div class="row q-gutter-xs q-mb-sm">
                <q-btn
                  v-for="preset in PRESET_COLOURS"
                  :key="preset"
                  dense
                  unelevated
                  round
                  size="sm"
                  :style="{ background: preset }"
                  :aria-label="preset"
                  :data-testid="`channel-colour-preset-${preset.slice(1)}`"
                  @click="pickPreset(slot.row, preset)"
                />
              </div>
              <q-color
                :model-value="colourDraft(slot.row)"
                format-model="hex"
                no-header
                no-footer
                default-view="spectrum"
                flat
                @update:model-value="(v) => (pendingColour = { id: slot.row.id, value: v })"
                @change="(v) => setColour(slot.row, v)"
              />
              <q-btn
                v-close-popup
                flat
                dense
                no-caps
                icon="format_color_reset"
                data-edit
                :label="t('workspace.colourClear')"
                :disable="!slot.row.attributes.color_code"
                data-testid="channel-colour-clear"
                @click="setColour(slot.row, null)"
              />
            </q-card>
          </q-popup-proxy>
        </q-btn>
      </q-td>
    </template>
    <template #body-cell-performer_name="slot">
      <q-td :props="slot">
        <q-input
          :model-value="slot.row.attributes.performer_name || ''"
          dense
          borderless
          data-testid="channel-performer"
          @change="(v) => saveAttr(slot.row, 'performer_name', String(v || '').trim() || null)"
        />
      </q-td>
    </template>
    <template #body-cell-tap_point="slot">
      <q-td :props="slot">
        <q-btn
          flat
          dense
          round
          size="sm"
          icon="tune"
          :aria-label="t('console.busTapPoints')"
          data-testid="channel-bus-tap-points"
          @click="openBusTapPoints(slot.row)"
        >
          <q-tooltip>{{ t("console.busTapPoints") }}</q-tooltip>
        </q-btn>
      </q-td>
    </template>
    <template #body-cell-notes="slot">
      <q-td :props="slot">
        <div class="row items-start q-gutter-xs">
          <NotesDisplay
            v-if="slot.row.notes"
            class="col"
            :notes="slot.row.notes"
            :rows="2"
          />
          <q-btn
            dense
            flat
            no-caps
            size="sm"
            :icon="slot.row.notes ? 'edit' : 'add'"
            :label="slot.row.notes ? undefined : t('workspace.colNotes')"
            :aria-label="t('workspace.editNotes')"
            data-testid="channel-edit-notes"
            @click="openNotes(slot.row)"
          />
        </div>
      </q-td>
    </template>
    <template #body-cell-chain="slot">
      <q-td
        :props="slot"
        class="chain-cell"
      >
        <q-btn
          flat
          dense
          round
          icon="route"
          :title="chain(slot.row) || t('workspace.chainEmpty')"
          class="chain-main"
          data-testid="edit-chain"
          @click="openChain(slot.row, 'channel')"
        />
        <q-btn
          flat
          dense
          round
          icon="account_tree"
          :aria-label="t('workspace.showFlow')"
          data-testid="show-flow"
          @click="openFlow(slot.row, 'channel')"
        />
        <q-btn
          v-if="canRipple(slot.row)"
          flat
          dense
          round
          icon="keyboard_double_arrow_down"
          data-edit
          :aria-label="t('ripple.open')"
          :title="t('ripple.open')"
          data-testid="ripple-open"
          @click="openRipple(slot.row)"
        />
      </q-td>
    </template>
    <template #body-cell-actions="slot">
      <q-td :props="slot">
        <q-btn
          flat
          dense
          round
          icon="edit"
          :aria-label="t('channels.editChannel')"
          data-testid="channel-edit-open"
          @click="openChannelEdit(slot.row)"
        />
        <q-btn
          flat
          dense
          round
          icon="open_in_new"
          :aria-label="t('workspace.openDevice')"
          data-testid="open-channel-device"
          @click="editDevice(slot.row)"
        />
        <q-btn
          flat
          dense
          round
          color="negative"
          icon="delete"
          data-edit
          :aria-label="t('workspace.remove')"
          @click="removeNode(slot.row)"
        />
      </q-td>
    </template>
  </AdaptiveTable>
  <div
    v-if="!channels.length"
    class="text-caption text-grey-6 q-pa-md"
    data-testid="channel-table-empty"
  >
    {{ t('console.noChannelsHint') }}
  </div>
</template>

<script setup>
// The channel list as a table: one row per channel with its inline editors per column.
// Split out of ChannelListEditor.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import { inject } from 'vue';
import AdaptiveTable from '@/components/AdaptiveTable.vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import StockwireProductPicker from '@/components/StockwireProductPicker.vue';
import { CHANNEL_LIST } from '@/components/channels/context';

const {
  PRESET_COLOURS,
  canRipple,
  chain,
  channels,
  checkRunning,
  colourDraft,
  columns,
  commitColour,
  editDevice,
  gearItems,
  groupOptions,
  heardSet,
  inputTypes,
  isSecondaryLeg,
  legacyId,
  openBusTapPoints,
  openChain,
  openChannelEdit,
  openFlow,
  openNotes,
  openRipple,
  pendingColour,
  pick,
  pickPreset,
  pickRow,
  picked,
  picking,
  removeNode,
  rowDrag,
  save,
  saveAttr,
  selection,
  setColour,
  setNumber,
  setSource,
  setSourcePort,
  setStand,
  setStereo,
  shureHint,
  sourceDevice,
  sourceOf,
  sourcePortMap,
  sourcePortOptions,
  standOf,
  stereoView,
  swatchStyle,
  t,
} = inject(CHANNEL_LIST);
</script>

<style scoped>
/* moved from ChannelListEditor.vue: a parent's scoped styles do not reach a child */
/* the grip a channel is dragged by: only it starts a drag, and touch-action: none keeps the
   browser from scrolling while a held finger drags (the rest of the row scrolls as usual) */
.channel-drag-handle {
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 28px;
  cursor: grab;
  opacity: 0.6;
  touch-action: none;
  user-select: none;
  -webkit-user-select: none;
  -webkit-touch-callout: none;
}
.channel-drag-handle:hover {
  opacity: 1;
}
/* the colour column: a round swatch, dashed and empty while no colour is set */
.channel-swatch {
  width: 28px;
  height: 28px;
  min-height: 28px;
  padding: 0;
  border-radius: 50%;
  border: 1px solid rgba(128, 128, 128, 0.6);
}
.channel-swatch--unset {
  border-style: dashed;
}
/* The chain button shows the whole chain and sits next to the flow button, so the cell must be
   wide enough for both or the next column would cover the flow button. */
.chain-cell {
  white-space: nowrap;
  overflow: hidden;
}
/* the patch summary shortens with an ellipsis; the flow button next to it keeps its place */
.chain-cell .chain-main {
  max-width: calc(100% - 40px);
  overflow: hidden;
}
.chain-cell .chain-main :deep(.q-btn__content) {
  flex-wrap: nowrap;
  min-width: 0;
}
.chain-cell .chain-main :deep(.q-btn__content > .block) {
  overflow: hidden;
  text-overflow: ellipsis;
}
</style>
