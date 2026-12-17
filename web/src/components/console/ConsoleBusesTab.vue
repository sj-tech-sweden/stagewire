<template>
  <div
    v-if="budget?.enabled"
    data-testid="console-budget"
  >
    <div class="row items-center q-mb-xs">
      <div class="text-subtitle2 col">
        {{ t("console.budget") }}
      </div>
      <div data-testid="console-budget-text">
        {{ budget.used_slots }} / {{ budget.total_slots }} {{ t("console.slots") }}
      </div>
      <div
        v-if="budget.fx_send_slots"
        class="text-caption text-grey-7 full-width"
        data-testid="console-budget-fx"
      >
        {{ t("console.fxPoolNote") }} ({{ budget.fx_send_slots }})
      </div>
    </div>
    <q-linear-progress
      :value="budget.total_slots ? Math.min(budget.used_slots / budget.total_slots, 1) : 0"
      size="14px"
      rounded
      :color="budget.ok ? 'positive' : 'negative'"
      class="q-mb-sm"
    />
    <q-banner
      v-if="!budget.ok"
      dense
      rounded
      class="bg-warning text-black q-mb-sm"
      data-testid="console-budget-warning"
    >
      <div
        v-for="v in budget.violations"
        :key="v"
      >
        {{ v }}
      </div>
    </q-banner>
  </div>
  <div
    v-else
    class="text-grey-6 q-mb-sm"
    data-testid="console-no-budget"
  >
    {{ t("console.noBudget") }}
  </div>

  <div
    v-if="!venueId && buses.length"
    class="row items-center q-gutter-sm q-mb-xs"
  >
    <q-btn
      flat
      dense
      no-caps
      :icon="pickingBuses ? 'check' : 'checklist'"
      :label="pickingBuses ? t('bulkRows.selectDone') : t('bulkRows.select')"
      data-testid="select-buses"
      @click="togglePickingBuses"
    />
    <q-btn
      v-if="pickingBuses"
      color="primary"
      dense
      no-caps
      icon="drive_file_rename_outline"
      data-edit
      :label="t('bulkRows.open', { count: pickedBusIds.length })"
      :disable="!pickedBusIds.length"
      data-testid="bulk-buses-open"
      @click="bulkBusesOpen = true"
    />
  </div>
  <q-list
    bordered
    separator
    class="q-mb-sm"
  >
    <div
      v-for="bus in buses"
      :key="bus.id"
    >
      <q-item
        data-testid="console-bus"
        :class="{ 'bus-item--stack': stackBusRows }"
      >
        <q-item-section
          v-if="pickingBuses"
          side
        >
          <q-checkbox
            :model-value="pickedBuses.has(bus.id)"
            :aria-label="t('bulkRows.pick')"
            data-testid="bus-pick"
            @update:model-value="pickedBuses = togglePick(pickedBuses, bus.id)"
          />
        </q-item-section>
        <q-item-section>
          <div class="row items-center q-gutter-xs">
            <q-btn
              dense
              flat
              no-caps
              class="channel-swatch"
              :class="{ 'channel-swatch--unset': !bus.color_code }"
              :style="busSwatchStyle(bus.color_code)"
              :aria-label="t('workspace.colourPick')"
              data-testid="bus-colour"
            >
              <q-tooltip>
                {{ bus.color_code || t("workspace.colourUnset") }}
              </q-tooltip>
              <q-popup-proxy @hide="commitBusColour(bus)">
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
                      class="tap-target-dot"
                      :style="{ background: preset }"
                      :aria-label="preset"
                      @click="pickBusPreset(bus, preset)"
                    />
                  </div>
                  <q-color
                    :model-value="busColourDraft(bus)"
                    format-model="hex"
                    no-header
                    no-footer
                    default-view="spectrum"
                    flat
                    @update:model-value="(v) => (pendingBusColour = { id: bus.id, value: v })"
                    @change="(v) => setBusColour(bus, v)"
                  />
                  <q-btn
                    v-close-popup
                    flat
                    dense
                    no-caps
                    icon="format_color_reset"
                    data-edit
                    :label="t('workspace.colourClear')"
                    :disable="!bus.color_code"
                    @click="setBusColour(bus, null)"
                  />
                </q-card>
              </q-popup-proxy>
            </q-btn>
            <q-input
              :model-value="bus.name"
              dense
              borderless
              class="col"
              @change="(v) => updateBus(bus, { name: v })"
            />
            <!-- Bus notes: rendered as markdown (the common NotesDisplay, with a read-more
               toggle); editing opens the shared markdown editor (MarkdownEditorDialog). -->
            <div class="col-12 q-mt-xs row items-start q-gutter-xs">
              <NotesDisplay
                v-if="bus.notes"
                class="col"
                :notes="bus.notes"
                :rows="3"
              />
              <q-btn
                dense
                flat
                no-caps
                size="sm"
                :icon="bus.notes ? 'edit' : 'add'"
                :label="bus.notes ? undefined : t('console.busNotes')"
                :aria-label="t('app.actions.edit')"
                data-testid="console-bus-edit-notes"
                @click="openBusNotes(bus)"
              />
            </div>
          </div>
          <q-item-label
            v-if="slotLabel(bus)"
            caption
          >
            {{ slotLabel(bus) }}
          </q-item-label>
          <q-item-label
            v-if="talkbackForBus(bus.id).length"
            caption
            class="q-mt-xs text-grey-7"
          >
            <q-icon
              name="campaign"
              size="xs"
              class="q-mr-xs"
            />
            {{ t("console.talkbackFeeds", { names: talkbackForBus(bus.id).join(", ") }) }}
          </q-item-label>
        </q-item-section>
        <q-item-section
          side
          :style="stackBusRows ? { width: '100%' } : { minWidth: '110px' }"
        >
          <q-select
            :model-value="bus.mode"
            :options="busModes"
            dense
            outlined
            emit-value
            map-options
            :label="t('console.mode')"
            data-testid="console-bus-mode"
            @update:model-value="(v) => updateBus(bus, { mode: v })"
          />
        </q-item-section>
        <q-item-section
          v-if="!simple"
          side
          :style="stackBusRows ? { width: '100%' } : { minWidth: '120px' }"
        >
          <q-select
            :model-value="bus.role"
            :options="roles"
            dense
            outlined
            :label="t('console.role')"
            data-testid="console-bus-role"
            @update:model-value="(v) => updateBus(bus, { role: v })"
          />
        </q-item-section>
        <q-item-section
          side
          :style="stackBusRows ? { width: '100%' } : { minWidth: '140px' }"
        >
          <q-select
            :model-value="bus.tap_point"
            :options="tapPoints"
            dense
            outlined
            emit-value
            map-options
            :label="t('console.busTapPoint')"
            data-testid="console-bus-tap-point"
            @update:model-value="(v) => updateBus(bus, { tap_point: v })"
          />
        </q-item-section>
        <q-item-section side>
          <div class="row bus-actions">
            <q-btn
              flat
              dense
              round
              icon="route"
              :aria-label="t('workspace.editChain')"
              data-testid="console-bus-edit-chain"
              @click="openBusChain(bus)"
            />
            <q-btn
              flat
              dense
              round
              icon="account_tree"
              :aria-label="t('workspace.showFlow')"
              data-testid="console-bus-show-flow"
              @click="openBusFlow(bus)"
            />
            <q-btn
              v-if="canRippleBus(bus)"
              flat
              dense
              round
              icon="keyboard_double_arrow_down"
              data-edit
              :aria-label="t('ripple.open')"
              :title="t('ripple.open')"
              data-testid="console-bus-ripple"
              @click="openBusRipple(bus)"
            />
            <q-btn
              flat
              dense
              round
              color="negative"
              icon="delete"
              data-edit
              :aria-label="t('workspace.remove')"
              data-testid="console-bus-remove"
              @click="removeBus(bus)"
            />
          </div>
        </q-item-section>
      </q-item>
      <!-- Sends: who feeds this bus (channels), or which buses feed this matrix -->
      <q-expansion-item
        v-if="!simple && isSendTarget(bus)"
        dense
        dense-toggle
        class="bus-sends"
        :label="`${t('console.sendsTitle')} (${sendIds(bus.id).length})`"
        data-testid="console-bus-sends"
      >
        <div class="q-pa-sm">
          <div class="text-caption text-grey-7 q-mb-xs">
            {{ bus.role === "matrix" ? t("console.sendsMatrixHelp") : t("console.sendsHelp") }}
          </div>
          <StripPicker
            :model-value="sendIds(bus.id)"
            :items="bus.role === 'matrix' ? matrixSourceItems : inputItems"
            :label="bus.role === 'matrix' ? t('console.sendsFedBy') : t('console.sendsChannels')"
            :title="t('console.sendsPickTitle', { name: bus.name })"
            data-testid="console-send-sources"
            @update:model-value="(ids) => setSendIds(bus.id, ids)"
          />
          <!-- One tap point for the whole bus: setting it resets every channel on the bus to it.
             A single channel can still be changed afterwards (the rows below). -->
          <q-select
            v-if="bus.role !== 'matrix' && sendIds(bus.id).length"
            :model-value="allTap(bus.id)"
            :options="tapPoints"
            emit-value
            map-options
            dense
            outlined
            class="q-mt-sm"
            :label="t('console.sendsAllTap')"
            :placeholder="t('console.sendsMixed')"
            :disable="tapBusy"
            data-testid="console-send-tap-all"
            @update:model-value="(v) => setBusTap(bus.id, v)"
          />
          <template v-if="bus.role !== 'matrix'">
            <div
              v-for="cid in sendIds(bus.id)"
              :key="cid"
              class="row items-center q-mt-xs q-col-gutter-sm"
              data-testid="console-send-row"
            >
              <div class="col ellipsis">
                {{ sendLabel(cid) }}
              </div>
              <div class="col-6 col-sm-4">
                <q-select
                  :model-value="busTaps(bus.id)[cid] || bus.tap_point"
                  :options="tapPoints"
                  emit-value
                  map-options
                  dense
                  outlined
                  :disable="tapBusy"
                  data-testid="console-send-tap"
                  @update:model-value="(v) => setBusTap(bus.id, v, cid)"
                />
              </div>
            </div>
          </template>
        </div>
      </q-expansion-item>
    </div>
    <q-item v-if="!buses.length">
      <q-item-section class="text-grey-6">
        {{ t("workspace.noOutputs") }}
      </q-item-section>
    </q-item>
  </q-list>

  <div class="row q-col-gutter-sm items-center">
    <div class="col-12 col-sm">
      <q-input
        v-model="newBus.name"
        dense
        outlined
        :label="t('console.busName')"
        data-testid="console-new-bus-name"
      />
    </div>
    <div class="col-6 col-sm-2">
      <q-select
        v-model="newBus.mode"
        :options="busModes"
        dense
        outlined
        emit-value
        map-options
        :label="t('console.mode')"
        data-testid="console-new-bus-mode"
      />
    </div>
    <div
      v-if="!simple"
      class="col-6 col-sm-2"
    >
      <q-select
        v-model="newBus.role"
        :options="roles"
        dense
        outlined
        :label="t('console.role')"
      />
    </div>
    <div class="col-12 col-sm-auto">
      <q-btn
        color="primary"
        no-caps
        icon="add"
        data-edit
        :label="t('console.addBus')"
        data-testid="console-add-bus"
        @click="addBus"
      />
    </div>
    <div class="col-12 col-sm-auto">
      <q-btn
        flat
        no-caps
        icon="playlist_add"
        data-edit
        :label="t('console.bulkAddBuses')"
        data-testid="console-bulk-buses"
        @click="bulkBusOpen = true"
      />
    </div>
  </div>

  <!-- Talkback presets ---------------------------------------------------------------->
  <div class="q-mt-md">
    <div class="text-subtitle2 q-mb-xs">
      {{ t("console.talkbackPresets") }}
    </div>
    <div class="text-caption text-grey-6 q-mb-sm">
      {{ t("console.talkbackPresetsHelp") }}
    </div>
    <div
      v-for="(preset, pi) in talkbackPresets"
      :key="pi"
      class="row items-center q-gutter-sm q-mb-sm"
    >
      <q-input
        :model-value="preset.name"
        dense
        outlined
        class="col-12 col-sm-4"
        :label="t('console.talkbackPresetName')"
        data-testid="console-talkback-preset-name"
        @change="(v) => updateTalkbackPreset(pi, { name: v })"
      />
      <div class="col-12 col-sm">
        <StripPicker
          :model-value="preset.destinations || []"
          :items="talkbackDestinationItems"
          :label="t('console.talkbackPresetDestinations')"
          :title="t('console.talkbackPickTitle')"
          data-testid="console-talkback-preset-destinations"
          @update:model-value="(v) => updateTalkbackPreset(pi, { destinations: v })"
        />
      </div>
      <q-btn
        flat
        dense
        round
        color="negative"
        icon="delete"
        data-edit
        class="tap-target"
        :aria-label="t('workspace.remove')"
        @click="removeTalkbackPreset(pi)"
      />
    </div>
    <q-btn
      flat
      dense
      no-caps
      icon="add"
      data-edit
      color="primary"
      :label="t('console.talkbackPresetAdd')"
      data-testid="console-talkback-preset-add"
      @click="addTalkbackPreset"
    />
  </div>
</template>

<script setup>
// The "buses" tab of the console panel, split out of ConsolePanel.vue (#378). The panel keeps
// the state, drafts and savers (other tabs share them) and provides them; this file is only
// the tab's markup, so its template is unchanged from when it lived in the panel.
import { inject } from 'vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import StripPicker from '@/components/StripPicker.vue';
import { CONSOLE_PANEL } from '@/components/console/context';

const {
  PRESET_COLOURS,
  addBus,
  addTalkbackPreset,
  allTap,
  budget,
  bulkBusOpen,
  bulkBusesOpen,
  busColourDraft,
  busModes,
  busSwatchStyle,
  busTaps,
  buses,
  canRippleBus,
  commitBusColour,
  inputItems,
  isSendTarget,
  matrixSourceItems,
  newBus,
  openBusChain,
  openBusFlow,
  openBusNotes,
  openBusRipple,
  pendingBusColour,
  pickBusPreset,
  pickedBusIds,
  pickedBuses,
  pickingBuses,
  removeBus,
  removeTalkbackPreset,
  roles,
  sendIds,
  sendLabel,
  setBusColour,
  setBusTap,
  setSendIds,
  simple,
  slotLabel,
  stackBusRows,
  t,
  talkbackDestinationItems,
  talkbackForBus,
  talkbackPresets,
  tapBusy,
  tapPoints,
  togglePick,
  togglePickingBuses,
  updateBus,
  updateTalkbackPreset,
  venueId,
} = inject(CONSOLE_PANEL);
</script>

<style scoped>
/* copied from ConsolePanel.vue: the panel's scoped styles do not reach a child */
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
/* Phone: the bus row's name + three selects + actions would otherwise sit in one flex row with
   fixed min-widths, squeezing the name to a few pixels and pushing the action buttons off screen.
   Stack them instead (same editors and handlers, just vertical) so every field is full width and
   every action is reachable by tap. */
.bus-item--stack {
  flex-direction: column;
  align-items: stretch;
}
.bus-item--stack :deep(.q-item__section),
.bus-item--stack :deep(.q-item__section--side) {
  width: 100%;
  min-width: 0;
  padding-left: 0;
  padding-top: 6px;
  align-items: stretch;
}
.bus-item--stack :deep(.q-item__section--side) .q-btn {
  min-width: 40px;
  min-height: 40px;
}
.bus-item--stack :deep(.bus-actions) {
  justify-content: flex-start;
  flex-wrap: wrap;
  gap: 4px;
}
</style>
