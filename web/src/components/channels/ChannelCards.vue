<template>
  <div
    class="column q-gutter-sm"
    data-testid="channel-cards"
  >
    <q-card
      v-for="ch in channels"
      :key="ch.id"
      flat
      bordered
      data-drag-row
      data-testid="channel-card"
      :class="{ 'channel-row--lit': selection.litSet.has(ch.id) }"
      @click="(e) => pickRow(e, ch.id)"
    >
      <div class="row items-start">
        <div class="col-12 col-sm-5">
          <q-card-section class="q-pa-sm">
            <div class="row items-center no-wrap">
              <q-checkbox
                v-if="picking"
                :model-value="picked.has(legacyId(ch))"
                class="tap-target"
                :aria-label="t('bulkRows.pick')"
                data-testid="row-pick"
                @update:model-value="pick(ch)"
              />
              <!-- drag to another number (issue #322); a held finger on a phone, see
                   useRowDrag: scrolling the cards never moves one -->
              <div
                class="channel-drag-handle channel-drag-handle--card tap-target"
                role="button"
                :aria-label="t('workspace.dragChannel')"
                :title="t('workspace.dragChannel')"
                :data-drag-handle="ch.id"
                data-testid="channel-drag-handle"
                @pointerdown="(e) => rowDrag.start(e, ch.id)"
                @contextmenu.prevent
              >
                <q-icon
                  name="drag_indicator"
                  size="20px"
                />
              </div>
              <div class="text-subtitle2 q-pr-sm">
                {{ ch.attributes.channel_number }}
              </div>
              <q-icon
                v-if="checkRunning"
                :name="heardSet.has(String(ch.attributes.channel_number)) ? 'check_circle' : 'radio_button_unchecked'"
                :color="heardSet.has(String(ch.attributes.channel_number)) ? 'positive' : 'grey-6'"
                size="18px"
                data-testid="line-check-mark"
                :data-heard="String(heardSet.has(String(ch.attributes.channel_number)))"
              >
                <q-tooltip>{{ t("workspace.lineCheckHeard") }}</q-tooltip>
              </q-icon>

              <q-input
                :model-value="ch.name"
                dense
                borderless
                class="col"
                data-testid="channel-card-label"
                @change="(v) => save(ch, { name: v })"
              />
              <q-btn
                flat
                dense
                round
                class="tap-target"
                icon="route"
                :aria-label="t('workspace.editChain')"
                @click="openChain(ch, 'channel')"
              />
              <q-btn
                v-if="canRipple(ch)"
                flat
                dense
                round
                class="tap-target"
                icon="keyboard_double_arrow_down"
                data-edit
                :aria-label="t('ripple.open')"
                data-testid="ripple-open"
                @click="openRipple(ch)"
              />
              <q-btn
                flat
                dense
                round
                icon="edit"
                :aria-label="t('channels.editChannel')"
                class="tap-target"
                data-testid="channel-edit-open"
                @click="openChannelEdit(ch)"
              />
              <q-btn
                flat
                dense
                round
                icon="account_tree"
                :aria-label="t('workspace.showFlow')"
                class="tap-target"
                @click="openFlow(ch, 'channel')"
              />
              <q-btn
                flat
                dense
                round
                color="negative"
                icon="delete"
                data-edit
                :aria-label="t('workspace.remove')"
                class="tap-target"
                @click="removeNode(ch)"
              />
            </div>
            <div class="text-caption text-grey-6">
              {{ channelSummary(ch) || t("workspace.chainEmpty") }}
            </div>
            <div class="text-caption text-grey-6">
              {{ chain(ch) || t("workspace.chainEmpty") }}
            </div>
            <!-- Read-only Shure receiver hint; editing happens in ChannelEditDialog. -->
            <div
              v-if="shureHint(ch)"
              class="text-caption text-grey-6"
              :data-testid="`shure-receiver-hint-${ch.attributes.channel_number}`"
            >
              {{ shureHint(ch) }}
            </div>
          </q-card-section>
        </div>
        <div class="col-12 col-sm-7">
          <q-expansion-item
            dense
            :label="t('workspace.details')"
            header-class="text-caption"
            data-testid="channel-card-details"
          >
            <div class="q-pa-sm q-gutter-sm">
              <q-select
                :model-value="ch.attributes.input_type"
                dense
                outlined
                clearable
                emit-value
                map-options
                :options="inputTypes"
                :label="t('workspace.colKind')"
                @update:model-value="(v) => saveAttr(ch, 'input_type', v)"
              />
              <div
                v-if="ch.attributes.input_type === 'wireless'"
                class="row q-col-gutter-sm"
              >
                <q-input
                  :model-value="ch.attributes.wireless_pack"
                  class="col-12 col-sm-6"
                  dense
                  outlined
                  :label="t('channels.fieldWirelessPack')"
                  @change="(v) => saveAttr(ch, 'wireless_pack', v)"
                />
                <q-input
                  :model-value="ch.attributes.wireless_frequency_mhz"
                  class="col-6"
                  dense
                  outlined
                  type="number"
                  step="0.001"
                  :label="t('channels.fieldWirelessFrequencyMhz')"
                  @change="
                    (v) =>
                      saveAttr(
                        ch,
                        'wireless_frequency_mhz',
                        v === '' || v === null ? null : Number(v),
                      )
                  "
                />
                <q-input
                  :model-value="ch.attributes.wireless_group"
                  class="col-3"
                  dense
                  outlined
                  :label="t('channels.fieldWirelessGroup')"
                  @change="(v) => saveAttr(ch, 'wireless_group', v || null)"
                />
                <q-input
                  :model-value="ch.attributes.wireless_channel"
                  class="col-3"
                  dense
                  outlined
                  :label="t('channels.fieldWirelessChannel')"
                  @change="(v) => saveAttr(ch, 'wireless_channel', v || null)"
                />
              </div>
              <StockwireProductPicker
                :model-value="sourceOf(ch)"
                own
                :local-items="gearItems"
                :label="t('channels.fieldDevice')"
                :hint="''"
                @update:model-value="(p) => setSource(ch, p)"
              />
              <q-btn
                v-if="sourceDevice(ch)"
                flat
                dense
                no-caps
                icon="edit"
                :label="t('workspace.editSource')"
                @click="editDevice(sourceDevice(ch))"
              />
              <q-select
                v-if="sourcePortOptions(ch).length > 1"
                :model-value="sourcePortMap[ch.id]"
                :options="sourcePortOptions(ch)"
                emit-value
                map-options
                dense
                options-dense
                outlined
                :label="t('channels.sourceOutput')"
                data-testid="source-output"
                @update:model-value="(p) => setSourcePort(ch, p)"
              />
              <StockwireProductPicker
                :model-value="standOf(ch)"
                gear-type="stand"
                own
                :label="t('stockwire.selectStand')"
                :hint="''"
                @update:model-value="(p) => setStand(ch, p)"
              />
              <div class="row items-center">
                <q-checkbox
                  :model-value="!!ch.attributes.phantom_power"
                  :disable="ch.attributes.stereo_link_role === 'secondary'"
                  label="48V"
                  @update:model-value="(v) => saveAttr(ch, 'phantom_power', v)"
                />
                <q-checkbox
                  :model-value="!!ch.attributes.stereo"
                  :label="t('channels.fieldStereo')"
                  @update:model-value="(v) => setStereo(ch, v)"
                />
                <q-chip
                  v-if="stereoView(ch, channels).linked"
                  dense
                  color="primary"
                  text-color="white"
                  size="sm"
                >
                  {{ stereoView(ch, channels).isL ? "L" : "R" }}
                </q-chip>
              </div>
              <div class="row items-start q-gutter-xs">
                <NotesDisplay
                  v-if="ch.notes"
                  class="col"
                  :notes="ch.notes"
                  :rows="3"
                />
                <q-btn
                  dense
                  flat
                  no-caps
                  size="sm"
                  :icon="ch.notes ? 'edit' : 'add'"
                  :label="ch.notes ? undefined : t('workspace.colNotes')"
                  :aria-label="t('workspace.editNotes')"
                  data-testid="channel-edit-notes"
                  @click="openNotes(ch)"
                />
              </div>
            </div>
          </q-expansion-item>
        </div>
      </div>
    </q-card>
  </div>
</template>

<script setup>
// The channel list as cards, used until the viewport can hold the table's default columns (~1180px).
// Split out of ChannelListEditor.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import { inject } from 'vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import StockwireProductPicker from '@/components/StockwireProductPicker.vue';
import { CHANNEL_LIST } from '@/components/channels/context';

const {
  canRipple,
  chain,
  channelSummary,
  channels,
  checkRunning,
  editDevice,
  gearItems,
  heardSet,
  inputTypes,
  legacyId,
  openChain,
  openChannelEdit,
  openFlow,
  openNotes,
  openRipple,
  pick,
  pickRow,
  picked,
  picking,
  removeNode,
  rowDrag,
  save,
  saveAttr,
  selection,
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
/* on a card it is a full touch target, like the card's other buttons */
.channel-drag-handle--card {
  min-width: 40px;
  min-height: 40px;
}
.channel-drag-handle:hover {
  opacity: 1;
}
</style>
