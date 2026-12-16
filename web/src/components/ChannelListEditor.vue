<template>
  <div data-testid="channel-list-editor">
    <div class="row items-center q-gutter-sm q-mb-md">
      <q-tabs
        v-model="listId"
        dense
        align="left"
        class="col"
        active-color="primary"
        indicator-color="primary"
        inline-label
        mobile-arrows
      >
        <q-tab
          v-for="entry in graph.channelLists"
          :key="entry.id"
          :name="entry.id"
          :label="entry.name"
          no-caps
          data-testid="list-tab"
        />
      </q-tabs>
      <q-btn
        flat
        no-caps
        icon="playlist_add"
        data-edit
        :label="t('workspace.addList')"
        data-testid="add-list"
        @click="addList"
      />
    </div>

    <div
      v-if="!list"
      class="text-grey-6"
    >
      {{ t("workspace.noLists") }}
    </div>

    <template v-else>
      <q-card
        flat
        bordered
        class="q-pa-sm q-mb-sm row items-center q-gutter-sm"
        data-testid="list-mixer"
      >
        <q-icon
          v-if="stockwire.isEnabled"
          name="tune"
          color="primary"
          size="sm"
        />
        <div
          v-if="stockwire.isEnabled"
          class="col"
        >
          <div class="text-caption text-grey-7">
            {{ t("stockwire.mixerOfList") }}
          </div>
          <div
            v-if="
              list.attributes.mixer_product_name ||
                list.attributes.mixer_inputs != null ||
                list.attributes.mixer_buses != null
            "
          >
            {{ list.attributes.mixer_product_name }}
            <span
              v-if="list.attributes.mixer_inputs != null"
              class="text-grey-7"
            >
              · {{ list.attributes.mixer_inputs }}
              {{ t("stockwire.inputsShort") }}</span>
            <span
              v-if="list.attributes.mixer_buses != null"
              class="text-grey-7"
            >
              · {{ list.attributes.mixer_buses }}
              {{ t("stockwire.busesShort") }}</span>
          </div>
          <div
            v-else
            class="text-grey-7"
          >
            {{ t("stockwire.mixerNotSet") }}
          </div>
        </div>
        <div
          v-if="stockwire.isEnabled && listMixers.length"
          class="row q-gutter-xs"
          data-testid="list-mixer-devices"
        >
          <q-chip
            v-for="mixer in listMixers"
            :key="mixer.id"
            dense
            clickable
            square
            icon="edit"
            data-testid="chain-device"
            @click="editDevice(mixer)"
          >
            {{ mixer.name }}
            <q-tooltip>{{ t("workspace.editDevice") }}</q-tooltip>
          </q-chip>
        </div>
        <q-btn
          v-if="stockwire.isEnabled"
          outline
          no-caps
          color="primary"
          icon="edit"
          :label="
            list.attributes.mixer_product_name ||
              list.attributes.mixer_inputs != null
              ? t('stockwire.changeMixer')
              : t('stockwire.setMixer')
          "
          data-testid="set-mixer"
          @click="mixerOpen = true"
        />
      </q-card>

      <!-- A venue's Standard Base Rig gets the same console (#267): its routes are served under
           /venues/:id/... by the same handlers, so only the URL root differs. -->
      <ConsolePanel
        v-if="jobId || venueId"
        ref="consolePanel"
        :job-id="venueId ? '' : jobId"
        :venue-id="venueId"
        :list-id="list.id"
        :refresh-key="consoleSignature"
        @changed="graph.fetchGraph(contextId, contextKind)"
        @profile-set="offerStereoInputs"
      >
        <template #inputs>
          <!-- The name and the primary actions are grouped so that, on narrower laptops where the
               row would overflow, the destructive delete button drops to its own line (pushed right by
               q-ml-auto) instead of being clipped at the right edge of the tab panel. -->
          <div class="row items-center q-gutter-sm q-mb-sm wrap">
            <q-input
              :model-value="list.name"
              dense
              outlined
              class="col-12 col-sm-4"
              :label="t('workspace.listName')"
              data-testid="list-name-input"
              @change="(v) => save(list, { name: v })"
            />
            <div class="row items-center q-gutter-sm">
              <q-btn
                color="primary"
                no-caps
                icon="add"
                data-edit
                :label="t('workspace.addChannel')"
                data-testid="add-channel"
                @click="addChannels(1)"
              />
              <!-- The console's native stereo inputs (GLD ST 1 / ST 2, CQ ST 1..3) at their fixed
                   numbers after the mono strips (issue #312) -->
              <q-btn
                v-if="stereoInputs.show"
                flat
                no-caps
                icon="settings_input_component"
                data-edit
                :label="t('workspace.addStereoInputs', { n: stereoInputs.missing })"
                data-testid="add-stereo-inputs"
                @click="addStereoInputs"
              />
              <q-btn
                flat
                no-caps
                icon="playlist_add"
                data-edit
                :label="t('workspace.bulkAdd')"
                data-testid="bulk-channels"
                @click="bulkChannels = true"
              />
              <q-btn
                flat
                no-caps
                icon="swap_vert"
                data-edit
                :label="t('workspace.moveChannels')"
                :disable="!channels.length"
                data-testid="move-channels"
                @click="moveOpen = true"
              />
              <!-- Follow the console's PAFL (issue #339): this tab only, off by default -->
              <q-toggle
                v-if="contextKind === 'job'"
                :model-value="consoleFollow.listId === list.id"
                data-view-ok
                dense
                icon="headphones"
                :label="t('workspace.followConsole')"
                data-testid="follow-console"
                @update:model-value="(on) => (on ? consoleFollow.start(list.id) : consoleFollow.stop())"
              >
                <q-tooltip max-width="320px">
                  {{ t("workspace.followConsoleHint") }}
                </q-tooltip>
              </q-toggle>
              <!-- Line-check checklist (issue #344): shared by everyone on the job, live -->
              <template v-if="contextKind === 'job'">
                <q-btn
                  v-if="!checkRunning && auth.canEdit"
                  flat
                  no-caps
                  icon="checklist"
                  :label="t('workspace.lineCheckStart')"
                  data-testid="line-check-start"
                  @click="runLineCheck('start')"
                >
                  <q-tooltip max-width="320px">
                    {{ t("workspace.lineCheckHint") }}
                  </q-tooltip>
                </q-btn>
                <template v-else>
                  <q-chip
                    dense
                    icon="checklist"
                    color="positive"
                    text-color="white"
                    data-testid="line-check-progress"
                  >
                    {{ t("workspace.lineCheckProgress", { heard: heardCount, total: channels.length }) }}
                  </q-chip>
                  <q-btn
                    v-if="auth.canEdit"
                    flat
                    dense
                    no-caps
                    icon="restart_alt"
                    :label="t('workspace.lineCheckRestart')"
                    data-testid="line-check-restart"
                    @click="runLineCheck('start')"
                  />
                  <q-btn
                    v-if="auth.canEdit"
                    flat
                    dense
                    no-caps
                    icon="stop"
                    :label="t('workspace.lineCheckEnd')"
                    data-testid="line-check-end"
                    @click="runLineCheck('end')"
                  />
                </template>
              </template>
              <q-btn
                v-if="contextKind === 'job'"
                flat
                no-caps
                :icon="picking ? 'check' : 'checklist'"
                :label="picking ? t('bulkRows.selectDone') : t('bulkRows.select')"
                :disable="!channels.length"
                data-testid="select-rows"
                @click="togglePicking"
              />
              <q-btn
                v-if="picking"
                color="primary"
                no-caps
                icon="drive_file_rename_outline"
                data-edit
                :label="t('bulkRows.open', { count: pickedIds.length })"
                :disable="!pickedIds.length"
                data-testid="bulk-edit-open"
                @click="bulkOpen = true"
              />
              <q-btn
                v-if="contextKind === 'job' && stockwire.isEnabled"
                flat
                no-caps
                icon="cloud_upload"
                data-edit
                :loading="syncing"
                :label="t('workspace.syncStockwire')"
                data-testid="sync-stockwire"
                @click="syncStockwire"
              />
            </div>
            <q-space />
            <q-btn
              flat
              dense
              no-caps
              color="negative"
              icon="delete"
              data-edit
              :label="t('workspace.deleteList')"
              class="q-ml-auto"
              @click="removeList"
            />
          </div>

          <div class="text-subtitle1 q-mt-md">
            {{ t("workspace.inputs") }}
          </div>
          <!-- Until the viewport can hold the table's default columns at their minimum widths
               (~1180px) every channel is a card with the same editors as the table row: the header
               has the number, name and actions, the summary says what is set, and "Details" opens
               kind, source, stand, mixer input, 48V, stereo, wireless and notes. A table any narrower
               would only scroll sideways, so cards replace it until there is room for a real one. -->
          <div
            v-if="$q.screen.width < 1180"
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
          <AdaptiveTable
            v-else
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
        </template>
      </ConsolePanel>
    </template>

    <BulkRowsDialog
      v-if="list"
      v-model="bulkOpen"
      :root="scopeRoot"
      :list-id="list.id"
      kind="channel"
      :ids="pickedIds"
      :set-source="setSourceOn"
      @done="graph.fetchGraph(contextId, contextKind)"
    />
    <RipplePatchDialog
      v-if="list && rippleTemplate"
      v-model="rippleOpen"
      :root="scopeRoot"
      :list-id="list.id"
      kind="channel"
      :template="rippleTemplate"
      :rows="rippleRows"
      @done="graph.fetchGraph(contextId, contextKind)"
    />
    <MoveChannelsDialog
      v-if="list"
      v-model="moveOpen"
      :channels="channels"
      :root="scopeRoot"
      :list-id="list.id"
      @moved="graph.fetchGraph(contextId, contextKind)"
    />
    <ListBulkDialog
      v-model="bulkChannels"
      :next-number="nextChannelNumber(channels)"
      :busy="bulkBusy"
      :devices="gear"
      @create="(items, opts) => bulkCreate('channels', items, opts)"
    />
    <MixerDialog
      v-model="mixerOpen"
      :list="list"
      :channel-count="channels.length"
      :job-id="venueId ? '' : jobId"
      :saving="saving"
      @save="saveMixer"
    />
    <ChainFlowDialog
      v-model="flowOpen"
      :title="`${t('workspace.showFlow')}: ${chainNode?.name || ''}`"
      :steps="flowSteps"
      @edit="editFromFlow"
      @device="(id) => editDevice({ id })"
    />
    <ChainDialog
      v-model="chainOpen"
      :job-id="jobId"
      :venue-id="venueId"
      :title="chainTitle"
      :initial="chainInitial"
      :lock="chainKind === 'channel' ? softPatchInfo(liveChainNode, graph.devices) : null"
      socket-mode="audio"
      :sockets="chainSockets"
      :owner-id="chainNode?.id || null"
      :direct="chainNode ? directLines(chainNode) : []"
      :devices="gear"
      :branching="chainKind === 'output'"
      :bus-channels="
        chainKind === 'output'
          ? busChannelsFor(chainNode?.attributes?.mode)
          : []
      "
      @save="saveChain"
      @open-soft-patch="openSoftPatch"
    />

    <q-dialog v-model="tapPointBusDialog">
      <q-card style="min-width: 360px">
        <q-card-section class="text-h6">
          {{ t("console.busTapPoints") }} — {{ tapPointBusChannel?.source_label || tapPointBusChannel?.attributes?.channel_number }}
        </q-card-section>
        <q-card-section>
          <div
            v-if="!busesForTapOf(tapPointBusChannel).length"
            class="text-grey-7"
            data-testid="channel-bus-tap-empty"
          >
            {{ t("console.busTapPointsEmpty") }}
          </div>
          <div
            v-for="b in busesForTapOf(tapPointBusChannel)"
            :key="b.id"
            class="row items-center q-gutter-sm q-mb-sm"
          >
            <div class="col">
              {{ b.name }}
            </div>
            <q-select
              :model-value="tapPointBusDraft[b.id]"
              :options="[{ value: 'pre_eq', label: t('console.tapPoint.pre_eq') }, { value: 'post_eq', label: t('console.tapPoint.post_eq') }, { value: 'post_fade', label: t('console.tapPoint.post_fade') }]"
              dense
              outlined
              emit-value
              map-options
              style="min-width: 120px"
              @update:model-value="(v) => (tapPointBusDraft[b.id] = v)"
            />
          </div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            :label="t('workspace.cancel')"
          />
          <AsyncBtn
            color="primary"
            unelevated
            :label="t('workspace.save')"
            :action="saveBusTapPoints"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- Reusable markdown editor for channel notes; opened from the card and table notes cells. -->
    <MarkdownEditorDialog
      v-model="notesOpen"
      :title="t('workspace.colNotes')"
      :value="notesTarget?.notes || ''"
      @save="(text) => notesTarget && save(notesTarget, { notes: text })"
    />

    <!-- Consolidated editor for one sound channel-list row: the full attribute set in one modal. -->
    <ChannelEditDialog
      v-model="channelEditOpen"
      :channel="editChannel"
      :gear-items="gearItems"
      :job-id="jobId"
      :list-id="listId || ''"
      data-testid="channel-edit-dialog"
      @save="(changes) => editChannel && save(editChannel, changes)"
      @set-stereo="(on) => editChannel && setStereo(editChannel, on)"
    />
  </div>
</template>

<script setup>
import AsyncBtn from '@/components/AsyncBtn.vue';
import { apiErrorText } from "@/utils/errors";
import { isRevisionConflict } from "@/utils/graph";
import {
  consoleSignatureOf,
  deviceCreateBody,
  deviceForm,
  fillFormFromSpecs,
  mixerGraphPorts,
  mixerImportPlan,
  nativeStereoPlan,
  sourceCapacity,
  sourceOutputs,
  sourcePorts,
} from "@/utils/workspace";
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useQuasar } from "quasar";
import { legacyId } from '@/utils/graphLegacy';
import { useGraphStore } from "@/stores/graph";
import { useSelectionStore } from "@/stores/selection";
import { useConsoleFollowStore } from "@/stores/consoleFollow";
import { useLineCheckStore } from "@/stores/lineCheck";
import { useAuthStore } from "@/stores/auth";
import { useStockwireStore } from "@/stores/stockwire";
import ChainDialog from "@/components/ChainDialog.vue";
import { usePatch } from "@/composables/usePatch";
import { isCancelled } from "@/utils/patching";
import ChannelEditDialog from "@/components/ChannelEditDialog.vue";
import StockwireProductPicker from "@/components/StockwireProductPicker.vue";
import NotesDisplay from "@/components/NotesDisplay.vue";
import MarkdownEditorDialog from "@/components/MarkdownEditorDialog.vue";
import { api } from "@/boot/api";
import { CHANNEL_COLUMNS } from "@/utils/columnLayout";
import { INSTRUMENT_GROUP_KEYS } from "@/utils/instrumentGroups";
import { PRESET_COLOURS, colourToHex, normalizeHex, readableTextColour } from "@/utils/colour";
import AdaptiveTable from "@/components/AdaptiveTable.vue";
import ListBulkDialog from "@/components/ListBulkDialog.vue";
import MoveChannelsDialog from "@/components/MoveChannelsDialog.vue";
import RipplePatchDialog from "@/components/RipplePatchDialog.vue";
import BulkRowsDialog from "@/components/BulkRowsDialog.vue";
import { INPUT_TYPES } from "@/utils/bulkRows";
import { togglePick } from "@/utils/bulkRows";
import { rowsAfter } from "@/utils/ripple";
import { elementOfChannel } from "@/utils/plotSelection";
import { useRowDrag } from "@/composables/useRowDrag";
import MixerDialog from "@/components/MixerDialog.vue";
import ConsolePanel from "@/components/ConsolePanel.vue";
import ChainFlowDialog from "@/components/ChainFlowDialog.vue";
import {
  chainForm,
  softPatchInfo,
  busChannelsFor,
  chainDevices,
  directConnections,
  shureReceiverHop,
  patchSummary,
  flowTree,
  channelFlowTree,
  channelsOf,
  isPlotElement,
  isOrphanedBySource,
  isVirtual,
  nextChannelNumber,
  outputsOf,
  stereoPairPlan,
  stereoView,
} from "@/utils/workspace";

const auth = useAuthStore();
const props = defineProps({
  // A job owns its own graph; a venue's Standard Base Rig reuses the same editor. When `venueId`
  // is set the editor talks to the venue graph routes instead of the job ones (see graph store
  // scope). `jobId` stays as the fallback so job callers are unaffected.
  jobId: { type: String, default: '' },
  venueId: { type: String, default: '' },
});
// The id the graph store should scope to: a venue id when present, otherwise the job id.
const contextId = computed(() => props.venueId || props.jobId);
const contextKind = computed(() => (props.venueId ? 'venue' : 'job'));
const { t } = useI18n();
const $q = useQuasar();
const graph = useGraphStore();
const selection = useSelectionStore();
const consoleFollow = useConsoleFollowStore();
const lineCheck = useLineCheckStore();
const patcher = usePatch();
const stockwire = useStockwireStore();
const listId = ref(null);
const chainOpen = ref(false);
const chainNode = ref(null);
const chainKind = ref("channel");
const chainInitial = ref([]);
const consolePanel = ref(null);
// "Change in Soft patch" from the chain editor: close it and show the console panel's soft patch tab.
// The console is always open in the lists view, so we only need to switch its tab.
async function openSoftPatch() {
  chainOpen.value = false;
  await nextTick();
  consolePanel.value?.openTab("patch");
}

const list = computed(
  () => graph.channelLists.find((l) => l.id === listId.value) || null,
);
const channels = computed(() => channelsOf(graph.devices, listId.value));
const outputs = computed(() => outputsOf(graph.devices, listId.value));
const gear = computed(() =>
  graph.devices.filter((d) => !isVirtual(d) && !isPlotElement(d)),
);
const chainTitle = computed(
  () => `${t("workspace.editChain")}: ${chainNode.value?.name || ""}`,
);
const inputTypes = INPUT_TYPES.map((v) => ({
  value: v,
  label: t(`channels.type.${v}`),
}));

// --- table columns ---------------------------------------------------------------------------------
// The layout (computed widths, hidden columns, dragged widths, floating header) is AdaptiveTable's;
// this only says what the columns are. The descriptors with their widths live in utils/columnLayout.js.
const columnLabels = computed(() => ({
  number: "#",
  name: t("workspace.colName"),
  input_type: t("workspace.colKind"),
  device: t("workspace.colDevice"),
  stand_type: t("workspace.colStand"),
  phantom_power: "48V",
  stereo: "ST",
  instrument_group: t("workspace.colInstrumentGroup"),
  color_code: t("workspace.colColour"),
  tap_point: t("workspace.colTapPoint"),
  performer_name: t("workspace.colPerformer"),
  notes: t("workspace.colNotes"),
  chain: t("workspace.chain"),
  actions: "",
}));
const ALIGN = { phantom_power: "center", stereo: "center", color_code: "center", tap_point: "center", actions: "right" };
const columns = computed(() =>
  CHANNEL_COLUMNS.map((c) => ({
    ...c,
    label: columnLabels.value[c.name],
    field: c.name === "name" || c.name === "notes" ? c.name : () => "",
    align: ALIGN[c.name] || "left",
  })),
);

watch(
  () => graph.channelLists.map((l) => l.id).join(),
  () => {
    if (!graph.channelLists.some((l) => l.id === listId.value)) {
      listId.value = graph.channelLists[0]?.id || null;
    }
  },
  { immediate: true },
);

// --- Selection shared with the stage plot (issue #324) ---------------------------------------------
// A tap on a row (or a card on a phone) picks that channel: it, its stereo partner and every other
// channel of the plot item it belongs to light up, and the item is the plot's selection when the
// plot is shown again (JobWorkspacePage). An item picked on the plot lights its rows here; when the
// list is shown after such a pick it opens the list that holds them and scrolls the first one into
// view. A pick made here never scrolls (the row is already under the pointer). The selection is
// this tab's own and never sent anywhere (stores/selection.js).
// A click on a row's own controls (buttons, ticks, the drag grip) is that control's action, not a
// pick: ticking 48V on one row must not move the selection, or close the inspector of the item the
// user is looking at. Clicking into a row's text or select fields does pick the row.
const NOT_A_PICK = "button, .q-btn, .q-checkbox, .q-toggle, .q-radio, [data-drag-handle], .q-menu";
function pickRow(event, channelId) {
  if (event?.target?.closest?.(NOT_A_PICK)) return;
  // a pick by hand ends following the console's PAFL, so the two never fight (issue #339)
  consoleFollow.stop();
  selection.selectChannel(channelId);
}
async function revealLit() {
  const first = selection.litChannelIds[0];
  if (!first) return;
  const owner = graph.devices.find((d) => d.id === first)?.attributes?.list_id;
  if (owner && owner !== listId.value && graph.channelLists.some((l) => l.id === owner)) listId.value = owner;
  await nextTick();
  // the grip carries the row's id in the table and on a card alike
  document
    .querySelector(`[data-drag-handle="${first}"]`)
    ?.closest("tr, [data-drag-row]")
    ?.scrollIntoView({ block: "center", behavior: "smooth" });
}
// --- Line-check checklist (issue #344) ------------------------------------------------------------
// The server keeps the check (and ends it after 2 hours); the store mirrors it, live over the job
// socket. A channel is "heard" once Link has reported signal on it since the check started.
const check = computed(() => lineCheck.byList[listId.value] || null);
const checkRunning = computed(() => !!check.value?.running);
const heardSet = computed(() => new Set(Object.keys(check.value?.seen || {})));
const heardCount = computed(
  () => channels.value.filter((c) => heardSet.value.has(String(c.attributes.channel_number))).length,
);
watch(
  listId,
  (id) => {
    if (props.jobId && !props.venueId && id) lineCheck.load(props.jobId, id).catch(() => {});
  },
  { immediate: true },
);
async function runLineCheck(action) {
  try {
    if (action === "end") await lineCheck.end(props.jobId, listId.value);
    else await lineCheck.start(props.jobId, listId.value);
  } catch (err) {
    $q.notify({ type: "negative", message: err?.response?.data?.detail || err.message });
  }
}

// Opening another list's tab by hand ends following the console's PAFL (issue #339): otherwise the
// next PAFL would pull the view back to the followed list. revealLit only ever opens the followed
// list for a console pick, so this never stops following by itself.
watch(listId, (id) => {
  if (consoleFollow.listId && id !== consoleFollow.listId) consoleFollow.stop();
});
// A channel in PAFL on the console (origin 'console', issue #339) is scrolled into view too: the
// person is at the desk, not at the row.
const REVEALED = new Set(["plot", "console"]);
onMounted(() => {
  if (REVEALED.has(selection.origin)) revealLit();
});
watch(
  () => selection.seq,
  () => {
    if (REVEALED.has(selection.origin)) revealLit();
  },
);

// Keep the graph store scoped to the right context. The page that mounts us usually fetches first,
// but we re-fetch only if the scope changed (job <-> venue) so we never clobber another view's data.
function ensureGraph() {
  if (graph.scopeId !== contextId.value || graph.scopeKind !== contextKind.value) {
    graph.fetchGraph(contextId.value, contextKind.value);
  }
}
watch([contextId, contextKind], ensureGraph, { immediate: true });

// One line saying what a channel has set, for the phone card: kind, source, stand, 48V and stereo,
// so the card shows the state without opening "Details". The connector is the device's, not the
// channel's, so it is not repeated here.
const channelSummary = (ch) => {
  const a = ch.attributes;
  const side = stereoView(ch, channels.value);
  return [
    a.input_type ? t(`channels.type.${a.input_type}`) : "",
    sourceOf(ch)?.name,
    a.stand_type,
    a.phantom_power ? "48V" : "",
    side.linked ? `${t("channels.fieldStereo")} ${side.isL ? "L" : "R"}` : "",
  ]
    .filter(Boolean)
    .join(" · ");
};
// The Patch column: the patch chain plus any cables made in the inspector (see patchSummary).
const chain = (node) => patchSummary(node, graph.edges, graph.devices);
// Cables to and from the node that are not in its patch chain, shown read-only in the chain dialog.
// A bound Shure receiver hop is a derived feed edge (not an editable step), so it is surfaced as
// the first read-only line here.
const directLines = (node) => {
  const lines = directConnections(node, graph.edges, graph.devices).map((d) => d.text);
  const hop = shureReceiverHop(node, graph.edges, graph.devices);
  if (hop) lines.unshift(hop);
  return lines;
};
const failed = (err) =>
  $q.notify({ type: "negative", message: apiErrorText(err) });

// What a stereo link binds (console.py SHARED_FIELDS): a change to one of these on the primary is
// copied onto the secondary by the server's graph sync.
const LINK_SHARED = ["phantom_power", "color_code", "instrument_group", "source_label", "tap_point"];
async function save(node, changes) {
  try {
    await graph.updateDevice(contextId.value, node.id, changes);
    // The secondary is changed by the server as a side effect and that change is not pushed to
    // this client, so re-read the graph to show it (48V, name, colour and group of the other leg).
    const touched = [...Object.keys(changes.attributes || {}), ...("name" in changes ? ["source_label"] : [])];
    if (node.attributes?.stereo_link_role === "primary" && touched.some((k) => LINK_SHARED.includes(k)))
      await graph.fetchGraph(contextId.value, contextKind.value);
  } catch (err) {
    if (!isRevisionConflict(err)) failed(err);
  }
}
const saveAttr = (node, key, value) =>
  save(node, { attributes: { [key]: value } });

// Channel notes open the shared markdown editor (MarkdownEditorDialog). notesTarget is the channel
// being edited; the dialog seeds itself from it and saves back through the normal channel save.
const notesOpen = ref(false);
const notesTarget = ref(null);
function openNotes(node) {
  notesTarget.value = node;
  notesOpen.value = true;
}

// The row edit dialog replaces the cramped inline card expansion with one modal exposing the
// channel's full attribute set; it emits a diff that save()/setStereo() apply (realtime-synced).
const channelEditOpen = ref(false);
const editChannel = ref(null);
function openChannelEdit(node) {
  editChannel.value = node;
  channelEditOpen.value = true;
}

// Per-channel -> bus tap point overrides
const tapPointBusDialog = ref(false);
const tapPointBusChannel = ref(null);
const tapPointBusDraft = ref({});
// A channel's tap points are only meaningful for the buses it sends to. Once the list has bus sends
// (Buses tab of the console) the dialog shows just those, so it always agrees with the Buses tab;
// a list without any (and a venue rig) keeps offering every bus, as before.
function busesForTapOf(row) {
  const sends = list.value?.attributes?.bus_sends;
  // ids as the API knows them (the legacy id of a migrated row), which is what bus_tap_points and
  // bus_sends are keyed by
  const all = (outputs.value || []).map((o) => ({ id: legacyId(o), name: o.name || legacyId(o) }));
  if (!sends || !Object.keys(sends).length) return all;
  // an earlier build stored {id, tap} objects instead of plain ids
  const own = (o) => (sends[o.id] || []).some((s) => (s?.id ?? s) === legacyId(row));
  return all.filter((o) => own(o));
}
function openBusTapPoints(row) {
  tapPointBusChannel.value = row;
  const existing = row.attributes?.bus_tap_points || {};
  const draft = {};
  for (const b of busesForTapOf(row)) {
    draft[b.id] = existing[b.id] || row.attributes?.tap_point || 'post_fade';
  }
  tapPointBusDraft.value = draft;
  tapPointBusDialog.value = true;
}
async function saveBusTapPoints() {
  const row = tapPointBusChannel.value;
  if (!row) return;
  // merged, not replaced: the dialog only shows the buses this channel sends to, and overrides for
  // any other bus must survive
  await saveAttr(row, 'bus_tap_points', { ...(row.attributes?.bus_tap_points || {}), ...tapPointBusDraft.value });
  tapPointBusDialog.value = false;
}

// --- optional columns: instrument group, colour, performer ----------------------------------------
const groupOptions = computed(() =>
  INSTRUMENT_GROUP_KEYS.map((v) => ({
    value: v,
    label: t(`channels.instrumentGroups.${v}`),
  })),
);
// The second leg of a stereo pair takes its name, colour and group from the first (the server
// mirrors them), so those editors are read-only there.
const isSecondaryLeg = (row) => row.attributes?.stereo_link_role === "secondary";
// A stored colour may be an old plain name ("red"): the swatch shows it best-effort, an unknown name
// gets a neutral swatch (the tooltip shows the text), and nothing is rewritten until the user picks.
function swatchStyle(value) {
  if (!value) return {};
  const hex = colourToHex(value);
  return hex
    ? { background: hex, color: readableTextColour(hex) }
    : { background: "#9e9e9e", color: "#000" };
}
// The picker's value follows the drag live, but is only saved once the user lets go (`change`) or
// closes the popup, so dragging does not write on every tick.
const pendingColour = ref(null);
const colourDraft = (row) =>
  (pendingColour.value?.id === row.id && normalizeHex(pendingColour.value.value)) ||
  colourToHex(row.attributes.color_code) ||
  "#ffffff";
function setColour(row, value) {
  pendingColour.value = null;
  const hex = value == null ? null : normalizeHex(value);
  if (value != null && !hex) return;
  if ((row.attributes.color_code || null) === hex) return;
  return saveAttr(row, "color_code", hex);
}
const pickPreset = (row, hex) => setColour(row, hex);
// closing the popup saves a drag that never got its release event (e.g. dismissed mid-drag)
function commitColour(row) {
  if (pendingColour.value?.id === row.id) setColour(row, pendingColour.value.value);
}

// Ticking "stereo" pairs the channel with its odd/even neighbour (see stereoPairPlan); unticking
// releases both.
function setStereo(node, on) {
  return setStereoLink(node, on);
}
// Job and venue lists alike (#267): the Stereo toggle and the digital console's stereo link are one concept, so the toggle
// goes through the validating link/unlink endpoints (pairing rules, DSP limits, 409 messages).
// The odd/even partner is created first when missing. A link binds the strip's name, colour, group
// and +48V: the server makes the secondary follow the primary (its name keeps its side, "Ch 1 L" ->
// "Ch 1 R"). Patch, socket, input type and mic stay per leg, so nothing of those is copied.
async function setStereoLink(node, on) {
  const root = props.venueId ? `/venues/${props.venueId}` : `/jobs/${props.jobId}`;
  const base = `${root}/channel-lists/${listId.value}/console`;
  try {
    if (!on) {
      await api.post(`${base}/unlink`, { primary_channel_id: node.id });
    } else {
      const plan = stereoPairPlan(node, channels.value, true);
      let partner = plan.partner;
      if (plan.partnerCreate) {
        const [created] = await graph.createChannels(contextId.value, listId.value, [
          { channel_number: plan.partnerNumber, source_label: plan.partnerCreate.source_label },
        ]);
        partner = created;
      }
      const lowerIsNode = Number(node.attributes.channel_number) < plan.partnerNumber;
      // the primary (lower number) carries the " L"; the server derives the secondary's " R"
      const primary = lowerIsNode ? node : partner;
      const primaryName = lowerIsNode
        ? plan.main.name
        : plan.partnerChanges?.name || plan.partnerCreate?.source_label;
      if (primaryName && primary?.id) {
        await graph.updateDevice(contextId.value, primary.id, { name: primaryName });
      }
      await api.post(`${base}/link`, {
        primary_channel_id: lowerIsNode ? node.id : partner.id,
        secondary_channel_id: lowerIsNode ? partner.id : node.id,
      });
    }
  } catch (err) {
    $q.notify({ type: "negative", message: apiErrorText(err, t("console.failed")) });
  }
  await graph.fetchGraph(graph.scopeId, graph.scopeKind);
}
const setNumber = (node, value) =>
  save(node, { position: value, attributes: { channel_number: value } });

async function addList() {
  try {
    const created = await graph.createList(contextId.value, {
      name: t("workspace.newList"),
    });
    listId.value = created.id;
  } catch (err) {
    failed(err);
  }
}

// The console's native stereo inputs (issue #312): a list only got them from a Stockwire mixer
// import, and a list padded before the GLD-80 had 44 mono + 2 stereo (48 mono) holds channels on
// their numbers. nativeStereoPlan says what is missing; an EMPTY row on an input's numbers is
// removed to make room, anything else blocks that input until the engineer moves it.
// Matches the server's place_service.is_empty: a placeholder label from an import ("Ch 45",
// "ST 1") is no name of its own; a patch, a mic, a source device or a plot item is content.
const IMPORT_LABEL = /^(?:ch|in|input|st)\s*\d+(?:\s*[lr])?$/i;
const placeholder = (v) => {
  const text = String(v || "").trim();
  return !text || IMPORT_LABEL.test(text);
};
function emptyChannel(c) {
  const a = c.attributes || {};
  return (
    placeholder(c.name) &&
    placeholder(a.source_label) &&
    !String(c.notes || "").trim() &&
    !a.stereo &&
    !a.is_stereo_linked &&
    !a.performer_name &&
    !a.points?.length &&
    !a.dsp_source &&
    !a.device &&
    !a.source_device_id &&
    !a.receiver_id &&
    !a.stockwire_product_id &&
    !c.stockwire_product_id &&
    !graph.edges.some((e) => e.src_device_id === c.id || e.dst_device_id === c.id) &&
    !elementOfChannel(c.id, graph.devices, graph.edges)
  );
}
const stereoPlan = computed(() =>
  nativeStereoPlan(channels.value, list.value?.attributes?.mixer_profile, emptyChannel),
);
const stereoInputs = computed(() => {
  const p = stereoPlan.value;
  const missing = p.create.length + p.move.length + p.blocked.length;
  return { show: missing > 0, missing };
});
const channelLabel = (c) =>
  `${c.attributes?.channel_number} ${c.name || c.attributes?.source_label || ""}`.trim();
// After a preset or a Stockwire profile is applied: open the same dialog when the console has
// stereo inputs the list does not hold yet, so nobody has to find the button.
async function offerStereoInputs() {
  await graph.fetchGraph(contextId.value, contextKind.value);
  if (stereoInputs.value.show) addStereoInputs();
}
function addStereoInputs() {
  const p = stereoPlan.value;
  const lines = [
    ...p.create.map((c) => t("workspace.stereoInputCreate", { label: c.source_label, a: c.channel_number, b: c.channel_number + 1 })),
    ...p.move.map((m) => t("workspace.stereoInputMove", { label: m.label, from: m.from, a: m.to, b: m.to + 1 })),
  ];
  if (p.remove.length) {
    const removed = channels.value.filter((c) => p.remove.includes(c.id)).map((c) => c.attributes?.channel_number);
    lines.push(t("workspace.stereoInputRemove", { n: removed.join(", ") }));
  }
  const blocked = p.blocked.map((b) =>
    t("workspace.stereoInputBlocked", { label: b.label, a: b.numbers[0], b: b.numbers[1], rows: b.rows.map(channelLabel).join(", ") }),
  );
  const canDo = p.create.length + p.move.length > 0;
  $q.dialog({
    title: t("workspace.addStereoInputsTitle"),
    message: [...lines, ...blocked].join("\n"),
    style: "white-space: pre-line",
    cancel: canDo,
    ok: canDo ? t("workspace.addStereoInputsOk") : t("common.close"),
    persistent: canDo,
  }).onOk(async () => {
    if (!canDo) return;
    // Add and move first, remove the empty rows last: a step that fails leaves at worst an empty
    // row too many, never a removed row with no stereo input in its place.
    try {
      for (const m of p.move) {
        await graph.updateDevice(contextId.value, m.id, { position: m.to, attributes: { channel_number: m.to } });
      }
      if (p.create.length) await graph.createChannels(contextId.value, list.value.id, p.create);
      for (const id of p.remove) await graph.deleteDevice(contextId.value, id);
    } catch (err) {
      failed(err);
      await graph.fetchGraph(contextId.value, contextKind.value);
    }
  });
}

async function addChannels(count) {
  try {
    await graph.createChannels(
      contextId.value,
      list.value.id,
      Array.from({ length: count }, () => ({})),
    );
  } catch (err) {
    failed(err);
  }
}

// The gear in a chain is edited from the signal flow or the chain dialog (an edit button on each
// device); the mixer card lists the mixers (consoles) the list's channels are patched into.
function editDevice(device) {
  flowOpen.value = false;
  graph.selectedDeviceId = device.id;
}
const listMixers = computed(() => {
  const seen = new Map();
  // The list's own auto-minted mixer device (linked by sound_list_id) is shown here even before any
  // channel is actually patched into it.
  const own = graph.devices.find(
    (d) => (d.kind === "mixer" || d.device_type === "mixer") && d.sound_list_id === list.value.id,
  );
  if (own) seen.set(own.id, own);
  for (const channel of channels.value) {
    for (const device of chainDevices(channel, graph.edges, graph.devices)) {
      if (device.kind === "mixer" || device.device_type === "mixer") seen.set(device.id, device);
    }
  }
  return [...seen.values()];
});

const mixerOpen = ref(false);
// The mixer is stored on the list, which the server mirrors to the legacy list the Stockwire sync
// reads. The list is then padded with empty inputs and outputs up to the mixer's size.
//
// We also keep a real, placeable mixer device in sync with that selection: setting a mixer mints one
// (linked back to the list via `sound_list_id`) so it shows up in the gear list and can be dragged
// onto the stage plot; clearing the mixer removes it again unless something is already patched to it.
// One save at a time: the dialog's Save shows `saving` and a second press is ignored.
const saving = ref(false);
async function saveMixer(...args) {
  if (saving.value) return;
  saving.value = true;
  try {
    await saveMixerNow(...args);
  } finally {
    saving.value = false;
  }
}
async function saveMixerNow({ product, inputs, buses }) {
  const wantInputs = Number(inputs) || 0;
  const wantBuses = Number(buses) || 0;
  try {
    await graph.updateDevice(contextId.value, list.value.id, {
      attributes: {
        mixer_product_id: product?.id || null,
        mixer_product_name: product?.name || null,
        mixer_inputs: inputs ?? null,
        mixer_buses: buses ?? null,
      },
    });
    // A job list tries to read the product's specs.mixer into the console profile first (a 422
    // just means the product has none, and the old flat padding applies). Venue lists have no
    // console routes and always use the flat padding.
    let summary = null;
    if (!props.venueId && product?.id && props.jobId) {
      try {
        summary = (
          await api.put(
            `/jobs/${props.jobId}/channel-lists/${list.value.id}/console-profile`,
            { from_stockwire: true },
          )
        ).data;
      } catch {
        summary = null;
      }
    }
    const add = mixerImportPlan(
      channels.value,
      outputs.value,
      { inputs: wantInputs, buses: wantBuses },
      summary,
    );
    if (add.channels.length)
      await graph.createChannels(contextId.value, list.value.id, add.channels);
    if (add.outputs.length)
      await graph.createOutputs(contextId.value, list.value.id, add.outputs);
    if (add.stereoSkipped) {
      $q.notify({ type: "warning", message: t("workspace.stereoInputsSkipped", { n: add.stereoSkipped }) });
    }
    if (add.busPool) {
      $q.notify({
        type: "positive",
        message: t("stockwire.mixerFilledPool", {
          inputs: add.channels.length,
          slots: add.slots,
        }),
      });
    } else if (add.channels.length || add.outputs.length) {
      $q.notify({
        type: "positive",
        message: t("stockwire.mixerFilled", {
          inputs: add.channels.length,
          buses: add.outputs.length,
        }),
      });
    }

    const existing = graph.devices.find(
      (d) =>
        (d.kind === "mixer" || d.device_type === "mixer") &&
        d.sound_list_id === list.value.id,
    );
    if (product) {
      const name = product?.name || `${list.value.name} · Mixer`;
      // The mixer device carries the product's inputs/outputs as ports so the stage plot shows
      // its I/O; if the product spec says nothing we leave it empty (the list still reflects the
      // channels/buses the user entered).
      let ports = [];
      if (product.id) {
        try {
          const { data: specs } = await api.get(`/stockwire/products/${product.id}/device-specs`);
          const form = deviceForm(null);
          form.device_type = "mixer";
          fillFormFromSpecs(form, product, specs || {});
          ports = form.ports;
        } catch {
          ports = [];
        }
      }
      if (existing) {
        const changes = { name };
        // `ports` are editor connector groups (direction in/out/both); the graph PATCH takes real
        // ports (an id and in|out only), so a 'both' group such as the GLD-80's etherCON must be
        // expanded the way the device dialog does, keeping the device's own generic ports.
        const graphPorts = mixerGraphPorts(ports, existing.ports);
        if (graphPorts.length) changes.ports = graphPorts;
        if (
          existing.name !== name ||
          (graphPorts.length && JSON.stringify(existing.ports) !== JSON.stringify(graphPorts))
        )
          await graph.updateDevice(contextId.value, existing.id, changes);
      } else {
        await graph.createAudioDevice(
          contextId.value,
          deviceCreateBody({
            name,
            device_type: "mixer",
            notes: "",
            ports,
            sound_list_id: list.value.id,
          }),
        );
      }
    } else if (existing) {
      const inUse = graph.edges.some(
        (e) => e.src_device_id === existing.id || e.dst_device_id === existing.id,
      );
      if (!inUse) await graph.deleteDevice(contextId.value, existing.id);
    }

    mixerOpen.value = false;
  } catch (err) {
    if (!isRevisionConflict(err)) failed(err);
  }
}

// "Move channels" (issue #322): the dialog plans the move on the server and applies it
const moveOpen = ref(false);
const scopeRoot = computed(() => (props.venueId ? `/venues/${props.venueId}` : `/jobs/${props.jobId}`));

// Drag a channel by its grip to another row's number (issue #322). The server plans the move with
// the same rules as the dialog (shift, pairs together, built-in stereo inputs stay); a refused
// move says why, and a gap a stereo pair needed is told afterwards.
const channelById = computed(() => new Map(channels.value.map((c) => [c.id, c])));
const rowDrag = useRowDrag({
  numberOf: (id) => Number(channelById.value.get(id)?.attributes?.channel_number) || 0,
  onDrop: dropChannel,
});
async function dropChannel(id, to) {
  const channel = channelById.value.get(id);
  if (!channel || !list.value) return;
  try {
    const { data } = await api.post(`${scopeRoot.value}/channel-lists/${list.value.id}/channels/move`, {
      channel_ids: [legacyId(channel)],
      to,
    });
    $q.notify({
      type: data.gaps?.length ? 'warning' : 'positive',
      message: data.gaps?.length
        ? t('workspace.moveGap', { pairs: data.gaps.join(', ') })
        : t('workspace.moveDone'),
    });
    await graph.fetchGraph(contextId.value, contextKind.value);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}
const bulkChannels = ref(false);
const bulkBusy = ref(false);

async function bulkCreate(kind, items, opts = {}) {
  bulkBusy.value = true;
  try {
    if (kind === "channels") {
      const created = await graph.createChannels(
        contextId.value,
        list.value.id,
        items,
      );
      if (opts.deviceId) {
        await graph.setChannelChains(
          contextId.value,
          created.map((c) => c.id),
          [{ device_id: opts.deviceId }],
        );
      }
    }
    bulkChannels.value = false;
  } catch (err) {
    failed(err);
  } finally {
    bulkBusy.value = false;
  }
}

// A stand is a Stockwire product (or a name typed in for something not in the catalog). The
// product is stored on the channel; stand_type keeps the name for lists and exports. "Sync to
// Stockwire" then adds the stands, mixers and gear to the linked Stockwire job.
const standOf = (node) =>
  node.attributes.stand_product_name || node.attributes.stand_type
    ? {
        id: node.attributes.stand_product_id || null,
        name: node.attributes.stand_product_name || node.attributes.stand_type,
      }
    : null;
const setStand = (node, product) =>
  save(node, {
    attributes: {
      stand_product_id: product?.id ? String(product.id) : null,
      stand_product_name: product?.name || null,
      stand_type: product?.name || "",
    },
  });

// The source of a channel (the device or microphone it comes from) is something already in the
// job, one of the company's own Stockwire products, or a name typed in.
const gearItems = computed(() =>
  graph.devices
    .filter((d) => !isVirtual(d) && !isPlotElement(d))
    // only devices with an output no channel of this list has yet: a mic once, a stereo DI or
    // linebox twice (L and R), so the picker offers what is still free
    .filter(
      (d) =>
        channels.value.filter((c) => c.attributes.source_device_id === d.id).length <
        sourceCapacity(d),
    )
    .map((d) => ({
      id: d.id,
      name: d.name,
      stockwire_product_id: d.stockwire_product_id,
    })),
);
// The source of a channel (the microphone, DI or other gear it comes from) is a real device in the
// job: picking a job device links it, picking one of the company's own Stockwire products makes a
// device from it (connectors and power from the product) and links that, and a name typed in that
// is not in the library makes a device with exactly that name (a plain source with the usual single
// XLR output) and links it - so the signal flow, patch chain and gear list all show the name the
// engineer typed. The link is `attributes.source_device_id`; `attributes.device` keeps the name for
// lists and exports. A linked device carries the Stockwire product (it counts once in the sync), so the
// channel's own product is cleared then; an unlinked own product stays on the channel as before.
const sourceDevice = (node) =>
  graph.devices.find((d) => d.id === node.attributes.source_device_id) || null;
// The output each channel leaves its source from (the server draws the cable from the same one),
// and the picker to change it, shown only for a source with more than one output.
const sourcePortMap = computed(() => sourcePorts(channels.value, graph.devices));
const sourcePortOptions = (node) =>
  sourceOutputs(sourceDevice(node)).map((p) => ({ value: p.id, label: p.label || p.id }));
async function setSourcePort(node, port) {
  try {
    await graph.updateDevice(contextId.value, node.id, { attributes: { source_port: port } });
  } catch (err) {
    if (!isRevisionConflict(err)) failed(err);
  }
}
const sourceOf = (node) => {
  const linked = sourceDevice(node);
  const name =
    linked?.name || node.attributes.device || node.stockwire_product_name;
  return name
    ? {
        id: linked ? null : node.stockwire_product_id || null,
        name,
        job_device_id: linked?.id || null,
      }
    : null;
};
// The bulk dialog's mic / device column: the same pick on every chosen row, one row at a time as
// the Mic / device picker does it (each channel gets its own device from a product or a typed name).
// Returns how many rows got it (a row that failed has already shown its error).
async function setSourceOn(ids, pick) {
  let done = 0;
  for (const id of ids) {
    const node = channels.value.find((c) => legacyId(c) === id);
    if (node && (await setSource(node, pick))) done += 1;
  }
  return done;
}
async function setSource(node, pick) {
  const previous = sourceDevice(node);
  let nextId = null;
  try {
    if (!pick) {
      await graph.updateDevice(contextId.value, node.id, {
        attributes: { device: "", source_device_id: null, source_port: null },
        stockwire_product_id: null,
        stockwire_product_name: null,
      });
    } else {
      let device = pick.job_device_id
        ? graph.devices.find((d) => d.id === pick.job_device_id)
        : null;
      // Venues don't mint Stockwire product devices (that's a job-rental concern), so when only a
      // product is picked we keep the source name but don't create a graph device.
      if (!device && pick.id && contextKind.value !== 'venue')
        device = await graph.createDeviceFromProduct(contextId.value, pick);
      // A typed name that is not in the library: make the device (one per channel, like picking a
      // catalog product does, since each channel has its own physical mic).
      if (!device && !pick.id && String(pick.name || '').trim())
        device = await graph.createDeviceFromProduct(contextId.value, {
          name: String(pick.name).trim(),
          id: null,
        });
      nextId = device?.id || null;
      await graph.updateDevice(contextId.value, node.id, {
        attributes: {
          device: device?.name || pick.name,
          source_device_id: device?.id || null,
          // the output picked for the previous source means nothing on this one
          source_port: null,
        },
        stockwire_product_id: !device && pick.id ? String(pick.id) : null,
        stockwire_product_name: !device && pick.id ? pick.name : null,
      });
    }
  } catch (err) {
    if (!isRevisionConflict(err)) failed(err);
    return false;
  }
  if (previous && previous.id !== nextId) {
    await clearSourceEdge(node, previous);
  }
  await removeOrphanedSource(node, previous, nextId);
  return true;
}

// Remove only a legacy frontend-owned source edge; current source edges are mirrored from the
// channel's source attribute and are reconciled by backend graph sync.
async function clearSourceEdge(channel, previous) {
  const stale = graph.edges.find(
    (e) =>
      e.signal === 'audio' &&
      e.src_device_id === previous.id &&
      e.dst_device_id === channel.id &&
      !(e.attributes || {}).legacy_ref,
  );
  if (!stale) return;
  try {
    await graph.deleteEdge(contextId.value, stale.id);
  } catch (err) {
    if (!isRevisionConflict(err)) failed(err);
  }
}

// The channel no longer points at its old source device, so that device goes too unless something
// else uses it (see isOrphanedBySource). The channel is updated first, so the link never dangles;
// a delete the server refuses (a patched device is a 409) just leaves the device in place.
async function removeOrphanedSource(node, previous, nextId) {
  if (!previous || previous.id === nextId) return;
  if (!isOrphanedBySource(previous.id, node.id, graph.devices, graph.edges))
    return;
  try {
    await graph.deleteDevice(contextId.value, previous.id);
    $q.notify({
      type: "info",
      message: t("workspace.sourceDeviceRemoved", { name: previous.name }),
    });
  } catch (err) {
    if (err.response?.status !== 409 && !isRevisionConflict(err)) failed(err);
  }
}

const syncing = ref(false);
async function syncStockwire() {
  // Stockwire sync is a job-only operation (it reconciles a job's rig against the rental
  // library); a venue base rig has no Stockwire job to sync against, so the button is hidden.
  if (contextKind.value === 'venue') return;
  syncing.value = true;
  try {
    const { data } = await api.post(`/jobs/${contextId.value}/sync-stockwire`);
    $q.notify({
      type: data.errors?.length ? "warning" : "positive",
      message: data.errors?.length
        ? `${t("workspace.stockwireSynced", { added: data.added.length, updated: data.updated.length, removed: data.removed.length })}. ${t("workspace.syncErrors", { n: data.errors.length })}: ${data.errors.slice(0, 3).join("; ")}`
        : t("workspace.stockwireSynced", {
            added: data.added.length,
            updated: data.updated.length,
            removed: data.removed.length,
          }),
    });
  } catch (err) {
    failed(err);
  } finally {
    syncing.value = false;
  }
}

// Changes made in another browser arrive through the realtime graph events, which update the store;
// this signature makes the channels table reload when anything it shows changed.
const consoleSignature = computed(() =>
  consoleSignatureOf(list.value, channels.value, outputs.value, graph.devices),
);

// --- Shure receiver read-only hints (issue #198) ----------------------------------------------
// Shure routing is a job-scoped, read-only view; ChannelEditDialog owns every edit. One routing
// snapshot is cached per list (keyed by graph list id) so switching tabs is instant, and it is
// refreshed whenever the active list or the realtime graph devices change: a co-editor binding a
// receiver publishes graph.device.upsert, which replaces graph.devices and keeps the hints live
// (AGENTS.md §11). A venue base rig has no job/Shure receivers, so it never fetches.
const shureRoutingByList = ref({});
const shureRouting = computed(() => shureRoutingByList.value[listId.value] || null);

async function loadShureRouting() {
  const id = listId.value;
  if (!props.jobId || props.venueId || !id) return;
  try {
    const { data } = await api.get(`/jobs/${props.jobId}/graph/lists/${id}/shure-routing`);
    shureRoutingByList.value = { ...shureRoutingByList.value, [id]: data };
  } catch {
    // Optional lookup (older API / missing list): never break the channel list; just show no hint.
    shureRoutingByList.value = { ...shureRoutingByList.value, [id]: null };
  }
}

function nameModeShortLabel(mode) {
  if (mode === "static_patch") return t("shure.nameModeStatic");
  if (mode === "dynamic_performer") return t("shure.nameModeDynamic");
  return t("shure.nameModeDisabled");
}

// A compact line for a wireless channel: receiver name, 1-based slot and CHAN_NAME mode. Empty
// when no receiver is bound or the routing lookup is unavailable, so neither the phone card nor
// the table cell shows a meaningless placeholder.
function shureHint(ch) {
  if (ch.attributes?.input_type !== "wireless") return "";
  const routing = shureRouting.value;
  if (!routing) return "";
  const row = (routing.channels || []).find(
    (c) => c.channel_id === ch.id || c.channel_number === ch.attributes?.channel_number,
  );
  if (!row || !row.receiver_id) return "";
  const receiver = (routing.receivers || []).find((r) => r.device_id === row.receiver_id);
  if (!receiver) return "";
  return t("shure.hintTemplate", {
    name: receiver.name,
    slot: row.receiver_channel,
    mode: nameModeShortLabel(row.name_mode),
  });
}

watch([listId, () => graph.devices], loadShureRouting, { immediate: true });

const flowOpen = ref(false);
// The chain as a diagram; its branches follow the parent of each step (outputs branch). Computed
// from the live graph store, so a soft patch or chain change made while the diagram is open (or
// arriving over the websocket) redraws it instead of leaving a stale copy.
const liveChainNode = computed(
  () => graph.devices.find((d) => d.id === chainNode.value?.id) || chainNode.value,
);
const flowSteps = computed(() => {
  const node = liveChainNode.value;
  if (!flowOpen.value || !node) return [];
  const steps = chainForm(node, graph.edges, graph.devices);
  // A channel's flow also shows what feeds it and the direct cables it was connected with in the
  // inspector, so the diagram matches the connections; outputs keep the patch chain only.
  return chainKind.value === "channel"
    ? channelFlowTree(node, graph.edges, graph.devices, node.name, steps)
    : flowTree(node.name, steps, graph.devices);
});
function openFlow(node, kind) {
  chainNode.value = node;
  chainKind.value = kind;
  flowOpen.value = true;
}
function editFromFlow() {
  flowOpen.value = false;
  openChain(chainNode.value, chainKind.value);
}

// Select rows, then rename them from a pattern or set one column on all (#334). A job route
// only, like ripple. Picks are public ids; leaving the mode, or switching list, drops them.
const picking = ref(false);
const picked = ref(new Set());
const bulkOpen = ref(false);
function togglePicking() {
  picking.value = !picking.value;
  picked.value = new Set();
}
const pick = (node) => {
  picked.value = togglePick(picked.value, legacyId(node));
};
watch(listId, () => {
  picking.value = false;
  picked.value = new Set();
});
// only rows still in the list (one deleted meanwhile, by anyone, drops out)
const pickedIds = computed(() => channels.value.map(legacyId).filter((id) => picked.value.has(id)));

// Ripple patch (#331): copy a hand-patched channel's chain onto the channels after it. A job
// route only (the venue rig has no ripple endpoint), offered once the channel has a chain.
const rippleOpen = ref(false);
const rippleTemplate = ref(null);
const rippleRow = (node) => ({
  id: legacyId(node),
  number: Number(node.attributes?.channel_number) || 0,
  label: `${node.attributes?.channel_number ?? '–'} ${node.name || ''}`.trim(),
});
const rippleRows = computed(() => (channels.value || []).map(rippleRow));
// offered once the channel has a chain and there is a numbered channel after it to step onto
const canRipple = (node) =>
  contextKind.value === "job" &&
  (node.attributes?.points || []).length > 0 &&
  rowsAfter(rippleRows.value, rippleRow(node)).length > 0;
function openRipple(node) {
  rippleTemplate.value = rippleRow(node);
  rippleOpen.value = true;
}

// The chain is read from its own points, sockets included (issue #263). The soft-patched hop is an
// ordinary step with a badge; the server keeps it at the strip end.

function openChain(node, kind) {
  chainNode.value = node;
  chainKind.value = kind;
  chainInitial.value = chainForm(node, graph.edges, graph.devices);
  chainOpen.value = true;
  loadChainSockets();
}

// the sockets of the job's (or venue rig's, #267) gear for the step pickers
const chainSockets = ref([]);
async function loadChainSockets() {
  chainSockets.value = [];
  if (!contextId.value) return;
  try {
    chainSockets.value = await patcher.loadSockets(contextId.value, null, { scope: contextKind.value });
  } catch {
    chainSockets.value = [];
  }
}

// A taken socket asks "move it here?" and saves again with move (the same dialog as every surface).
async function saveChain(steps) {
  try {
    const result = await patcher.withMove((move) =>
      graph.replaceChain(contextId.value, chainKind.value, chainNode.value.id, steps, { move }),
    );
    if (isCancelled(result)) return;
    chainOpen.value = false;
  } catch (err) {
    failed(err);
  }
}

function removeNode(node) {
  $q.dialog({
    title: t("workspace.remove"),
    message: node.name,
    cancel: true,
    persistent: true,
  }).onOk(async () => {
    try {
      await graph.deleteDevice(contextId.value, node.id);
    } catch (err) {
      if (!isRevisionConflict(err)) failed(err);
    }
  });
}

const removeList = () => removeNode(list.value);
</script>

<style scoped>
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

<style>
/* drag markers (useRowDrag sets these on a table row or card, outside this component's scope) */
.row-dragging,
.row-dragging * {
  cursor: grabbing !important;
}
.row-drag-source {
  opacity: 0.45;
}
.row-drag-before {
  box-shadow: inset 0 3px 0 var(--q-primary);
}
.row-drag-after {
  box-shadow: inset 0 -3px 0 var(--q-primary);
}
/* a channel of the item selected on the stage plot (issue #324); a table row is rendered by
   AdaptiveTable's q-table, outside this component's scope, so this is not scoped */
.q-card.channel-row--lit,
.channel-table tr.channel-row--lit > td {
  background: rgba(63, 135, 63, 0.18);
}
/* the bar on the leading edge: a <tr> paints no box-shadow, so the table's goes on its first cell */
.q-card.channel-row--lit,
.channel-table tr.channel-row--lit > td:first-child {
  box-shadow: inset 3px 0 0 var(--q-primary);
}
</style>
