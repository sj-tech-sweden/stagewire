<template>
  <div data-testid="video-editor">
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
          v-for="entry in graph.videoLists"
          :key="entry.id"
          :name="entry.id"
          :label="entry.name"
          no-caps
          data-testid="video-list-tab"
        />
      </q-tabs>
      <q-btn
        flat
        no-caps
        icon="playlist_add"
        :label="t('workspace.addVideoList')"
        data-testid="add-video-list"
        @click="addList"
      />
    </div>

    <div
      v-if="!list"
      class="text-grey-6"
    >
      {{ t('workspace.noVideoLists') }}
    </div>

    <template v-else>
      <div class="row items-center q-gutter-sm q-mb-sm">
        <q-input
          :model-value="list.name"
          dense
          outlined
          class="col-12 col-sm-4"
          :label="t('workspace.listName')"
          @change="(v) => save(list, { name: v })"
        />
        <q-btn
          flat
          no-caps
          icon="tune"
          :label="hasSwitcher ? t('video.changeSwitcher') : t('video.setSwitcher')"
          data-testid="set-switcher"
          @click="switcherOpen = true"
        />
        <q-btn
          flat
          no-caps
          icon="router"
          :label="t('video.setup')"
          data-testid="video-setup-open"
          @click="openSetup"
        />
        <div
          v-if="listSwitchers.length || hasSwitcher"
          class="row q-gutter-xs items-center"
          data-testid="list-switcher-devices"
        >
          <q-chip
            v-for="device in listSwitchers"
            :key="device.id"
            dense
            clickable
            square
            icon="edit"
            data-testid="chain-device"
            @click="editDevice(device)"
          >
            {{ device.name }}
            <q-tooltip>{{ t('workspace.editDevice') }}</q-tooltip>
          </q-chip>
        </div>
        <div
          v-if="hasSwitcher"
          class="text-caption text-grey-7 q-mt-xs"
        >
          {{ t('video.switcherSummary', { name: list.attributes.switcher_product_name, inputs: list.attributes.switcher_inputs ?? '–', outputs: list.attributes.switcher_outputs ?? '–' }) }}
        </div>
        <q-btn
          v-if="hasSwitcher"
          flat
          no-caps
          icon="auto_fix_high"
          :label="t('workspace.fillFromSwitcher')"
          data-testid="fill-from-switcher"
          @click="fill"
        />
        <q-space />
        <q-btn
          flat
          dense
          no-caps
          color="negative"
          icon="delete"
          :label="t('workspace.deleteList')"
          @click="removeNode(list)"
        />
      </div>

      <!-- Match the sound channel list's console view: the inputs/outputs tabs live inside a card
           with icons (like the console's profile/inputs/buses tabs), so the two editors read as
           one product. -->
      <q-card
        flat
        bordered
        class="q-mb-md"
        data-testid="video-io-card"
      >
        <q-tabs
          v-model="videoTab"
          dense
          align="left"
          active-color="primary"
          indicator-color="primary"
          inline-label
          mobile-arrows
          data-testid="video-io-tabs"
        >
          <q-tab
            name="video_input"
            icon="input"
            :label="t('workspace.videoInputs')"
            no-caps
            data-testid="video-tab-inputs"
          />
          <q-tab
            name="video_output"
            icon="output"
            :label="t('workspace.videoOutputs')"
            no-caps
            data-testid="video-tab-outputs"
          />
          <q-tab
            name="switcher"
            icon="tune"
            :label="t('video.switcherTab')"
            no-caps
            data-testid="video-tab-switcher"
            @click="loadVideoConfig"
          />
          <q-tab
            name="multiview"
            icon="grid_view"
            :label="t('video.multiviewTab')"
            no-caps
            data-testid="video-tab-multiview"
            @click="loadVideoConfig"
          />
          <q-tab
            name="streaming"
            icon="live_tv"
            :label="t('video.streamingTab')"
            no-caps
            data-testid="video-tab-streaming"
            @click="loadVideoConfig"
          />
          <q-tab
            name="validate"
            icon="rule"
            :label="t('video.validateTab')"
            no-caps
            data-testid="video-tab-validate"
            @click="loadValidation"
          />
          <q-tab
            name="link"
            icon="cloud_sync"
            :label="t('video.linkTab')"
            no-caps
            data-testid="video-tab-link"
            @click="loadVideoLink"
          />
        </q-tabs>
        <q-separator />
        <q-tab-panels
          v-model="videoTab"
          animated
        >
          <q-tab-panel
            v-for="section in sections"
            :key="section.kind"
            :name="section.kind"
          >
            <div class="row items-center q-gutter-sm">
              <div class="text-subtitle1">
                {{ section.title }}
              </div>
              <q-space />
              <q-btn
                flat
                dense
                no-caps
                icon="add"
                :label="section.kind === 'video_input' ? t('workspace.addVideoInput') : t('workspace.addVideoOutput')"
                :data-testid="section.kind === 'video_input' ? 'add-video-input' : 'add-video-output'"
                @click="addRows(section.kind === 'video_input' ? 'inputs' : 'outputs', 1)"
              />
              <q-btn
                flat
                dense
                no-caps
                icon="playlist_add"
                :label="section.kind === 'video_input' ? t('video.bulkInputs') : t('video.bulkOutputs')"
                :data-testid="`bulk-${section.kind === 'video_input' ? 'inputs' : 'outputs'}`"
                @click="openBulk(section.kind)"
              />
            </div>
            <!-- Phones get one card per row with the same editors as the table: number, name and the
             chain actions in the header, a summary line, and the rest under "Details". -->
            <!-- Match the sound channel list: below 1180px the table's minimum column widths
                 no longer fit, so cards replace it instead of forcing sideways scrolling. -->
            <div
              v-if="$q.screen.width < 1180"
              class="column q-gutter-sm"
              :data-testid="`video-${section.kind}-cards`"
            >
              <q-card
                v-for="row in section.rows"
                :key="row.id"
                flat
                bordered
                data-testid="video-card"
              >
                <q-card-section class="q-pa-sm">
                  <div class="row items-center no-wrap">
                    <div class="text-subtitle2 q-pr-sm">
                      {{ row.position }}
                    </div>
                    <q-input
                      :model-value="row.name"
                      dense
                      borderless
                      class="col"
                      @change="(v) => save(row, { name: v })"
                    />
                    <q-btn
                      flat
                      dense
                      round
                      icon="route"
                      :aria-label="t('workspace.editChain')"
                      @click="openChain(row, section.kind)"
                    />
                    <q-btn
                      flat
                      dense
                      round
                      icon="edit"
                      :aria-label="t('workspace.editVideoInput')"
                      data-testid="video-edit-open"
                      @click="openVideoRowEdit(row, section.kind)"
                    />
                    <q-btn
                      flat
                      dense
                      round
                      icon="account_tree"
                      :aria-label="t('workspace.showFlow')"
                      @click="openFlow(row, section.kind)"
                    />
                    <q-btn
                      flat
                      dense
                      round
                      color="negative"
                      icon="delete"
                      :aria-label="t('workspace.remove')"
                      @click="removeNode(row)"
                    />
                  </div>
                  <div class="text-caption text-grey-6">
                    {{ videoSummary(row, section.kind) || t('workspace.chainEmpty') }}
                  </div>
                  <div class="text-caption text-grey-6">
                    {{ chain(row) || t('workspace.chainEmpty') }}
                  </div>
                </q-card-section>
                <q-expansion-item
                  dense
                  :label="t('workspace.details')"
                  header-class="text-caption"
                >
                  <div class="q-pa-sm q-gutter-sm">
                    <template v-if="section.kind === 'video_input'">
                      <StockwireProductPicker
                        :model-value="sourceOf(row)"
                        own
                        :local-items="gearItems"
                        gear-type="video"
                        :label="t('workspace.videoSource')"
                        :hint="''"
                        @update:model-value="(p) => setSource(row, p)"
                      />
                      <q-select
                        :model-value="row.attributes.source_type"
                        :options="sourceTypes"
                        emit-value
                        map-options
                        dense
                        outlined
                        :label="t('workspace.colSourceType')"
                        @update:model-value="(v) => saveAttr(row, 'source_type', v)"
                      />
                    </template>
                    <q-input
                      v-else
                      :model-value="row.attributes.name"
                      dense
                      outlined
                      :label="t('workspace.colName')"
                      @change="(v) => saveAttr(row, 'name', v)"
                    />
                    <ConnectorSelect
                      :model-value="row.attributes.connector || ''"
                      @update:model-value="(v) => saveAttr(row, 'connector', v)"
                    />
                    <div class="row items-start q-gutter-xs">
                      <NotesDisplay
                        v-if="row.notes"
                        class="col"
                        :notes="row.notes"
                        :rows="3"
                      />
                      <q-btn
                        dense
                        flat
                        no-caps
                        size="sm"
                        :icon="row.notes ? 'edit' : 'add'"
                        :label="row.notes ? undefined : t('workspace.colNotes')"
                        :aria-label="t('workspace.editNotes')"
                        data-testid="video-edit-notes"
                        @click="openVideoNotes(row)"
                      />
                    </div>
                  </div>
                </q-expansion-item>
              </q-card>
            </div>
            <AdaptiveTable
              v-else
              :table-id="section.kind === 'video_input' ? 'video-inputs' : 'video-outputs'"
              test-prefix="video"
              flat
              dense
              bordered
              :rows="section.rows"
              :columns="section.columns"
              row-key="id"
              :rows-per-page-options="[0]"
              hide-bottom
              class="channel-table"
              :data-testid="`video-${section.kind}-table`"
            >
              <template #body-cell-number="slot">
                <q-td :props="slot">
                  <q-input
                    :model-value="slot.row.position"
                    type="number"
                    dense
                    borderless
                    style="width: 56px"
                    @change="(v) => setNumber(slot.row, section.kind, Number(v))"
                  />
                </q-td>
              </template>
              <template #body-cell-name="slot">
                <q-td :props="slot">
                  <q-input
                    :model-value="slot.row.name"
                    dense
                    borderless
                    data-testid="video-name"
                    @change="(v) => save(slot.row, { name: v })"
                  />
                </q-td>
              </template>
              <template #body-cell-source="slot">
                <q-td
                  :props="slot"
                  style="min-width: 170px; max-width: 220px"
                >
                  <StockwireProductPicker
                    :model-value="sourceOf(slot.row)"
                    own
                    :local-items="gearItems"
                    gear-type="video"
                    :label="t('workspace.videoSource')"
                    :hint="''"
                    borderless
                    data-testid="video-source-picker"
                    @update:model-value="(p) => setSource(slot.row, p)"
                  />
                </q-td>
              </template>
              <template #body-cell-source_type="slot">
                <q-td :props="slot">
                  <q-select
                    :model-value="slot.row.attributes.source_type"
                    :options="sourceTypes"
                    emit-value
                    map-options
                    dense
                    borderless
                    @update:model-value="(v) => saveAttr(slot.row, 'source_type', v)"
                  />
                </q-td>
              </template>
              <template #body-cell-connector="slot">
                <q-td :props="slot">
                  <ConnectorSelect
                    :model-value="slot.row.attributes.connector || ''"
                    borderless
                    @update:model-value="(v) => saveAttr(slot.row, 'connector', v)"
                  />
                </q-td>
              </template>
              <template #body-cell-output_name="slot">
                <q-td :props="slot">
                  <q-input
                    :model-value="slot.row.attributes.name"
                    dense
                    borderless
                    @change="(v) => saveAttr(slot.row, 'name', v)"
                  />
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
                      data-testid="video-edit-notes"
                      @click="openVideoNotes(slot.row)"
                    />
                  </div>
                </q-td>
              </template>
              <template #body-cell-chain="slot">
                <q-td :props="slot">
                  <!-- a long chain shortens its label instead of pushing the flow button under the
                   next column, where it cannot be clicked -->
                  <div class="row no-wrap items-center video-chain-cell">
                    <q-btn
                      flat
                      dense
                      no-caps
                      icon="route"
                      class="video-chain-btn"
                      :label="chain(slot.row) || t('workspace.chainEmpty')"
                      :title="chain(slot.row)"
                      data-testid="edit-video-chain"
                      @click="openChain(slot.row, section.kind)"
                    />
                    <q-btn
                      flat
                      dense
                      round
                      icon="account_tree"
                      class="col-auto"
                      :aria-label="t('workspace.showFlow')"
                      data-testid="show-video-flow"
                      @click="openFlow(slot.row, section.kind)"
                    />
                  </div>
                </q-td>
              </template>
              <template #body-cell-actions="slot">
                <q-td
                  :props="slot"
                  class="text-right"
                >
                  <q-btn
                    flat
                    dense
                    round
                    icon="edit"
                    :aria-label="t('workspace.editVideoInput')"
                    data-testid="video-edit-open"
                    @click="openVideoRowEdit(slot.row, section.kind)"
                  />
                  <q-btn
                    flat
                    dense
                    round
                    color="negative"
                    icon="delete"
                    :aria-label="t('workspace.remove')"
                    @click="removeNode(slot.row)"
                  />
                </q-td>
              </template>
            </AdaptiveTable>
          </q-tab-panel>

          <q-tab-panel name="switcher">
            <div class="row q-col-gutter-sm items-center">
              <div class="col-12 col-sm-4">
                <q-select
                  v-model="configDeviceId"
                  :options="videoDeviceOptions"
                  emit-value
                  map-options
                  outlined
                  dense
                  :label="t('video.configDevice')"
                  data-testid="video-config-device"
                  @update:model-value="loadVideoConfig"
                />
              </div>
              <div class="col-12 col-sm-3">
                <q-select
                  v-model="videoConfig.system_standard"
                  :options="standardOptions"
                  outlined
                  dense
                  clearable
                  :label="t('video.systemStandard')"
                  data-testid="video-system-standard"
                  @update:model-value="scheduleConfigSave"
                />
              </div>
              <div class="col-12 col-sm-3">
                <q-toggle
                  v-model="videoConfig.per_input_scalers"
                  :label="t('video.perInputScalers')"
                  data-testid="video-per-input-scalers"
                  @update:model-value="scheduleConfigSave"
                />
              </div>
              <div class="col-12 col-sm-auto row q-gutter-sm">
                <q-btn
                  flat
                  no-caps
                  icon="download"
                  :label="t('video.applySpecs')"
                  :disable="!configDeviceId"
                  data-testid="video-apply-specs"
                  @click="applySpecs"
                />
                <q-btn
                  color="primary"
                  no-caps
                  icon="save"
                  :label="t('workspace.save')"
                  :disable="!configDeviceId"
                  data-testid="video-config-save"
                  @click="saveVideoConfig"
                />
              </div>
            </div>
            <div class="text-caption text-grey-7 q-mt-sm">
              {{ t('video.portCount', { n: videoConfig.ports.length }) }} ·
              {{ t('video.busCount', { n: videoConfig.buses.length }) }}
            </div>
            <q-list
              v-if="videoConfig.buses.length"
              separator
              class="q-mt-sm"
            >
              <q-item
                v-for="(bus, index) in videoConfig.buses"
                :key="bus.id"
                data-testid="video-bus-row"
              >
                <q-item-section>
                  <q-item-label>{{ bus.name || `${bus.kind} ${bus.index}` }}</q-item-label>
                  <q-item-label caption>
                    {{ bus.kind }}
                  </q-item-label>
                </q-item-section>
                <q-item-section side>
                  <q-input
                    v-model="bus.source"
                    dense
                    outlined
                    :label="t('video.busSource')"
                    :data-testid="`video-bus-source-${index}`"
                    @change="scheduleConfigSave"
                  />
                </q-item-section>
              </q-item>
            </q-list>
            <div
              v-else
              class="text-caption text-grey-6 q-mt-sm"
            >
              {{ t('video.noBuses') }}
            </div>
          </q-tab-panel>

          <q-tab-panel name="multiview">
            <div class="row q-col-gutter-sm items-center q-mb-md wrap">
              <div class="col-12 col-sm-5">
                <q-select
                  v-model="configDeviceId"
                  :options="videoDeviceOptions"
                  emit-value
                  map-options
                  outlined
                  dense
                  :label="t('video.configDevice')"
                  data-testid="video-multiview-device"
                  @update:model-value="loadVideoConfig"
                />
              </div>
              <div class="col-12 col-sm-auto row q-gutter-sm">
                <q-btn
                  flat
                  no-caps
                  icon="download"
                  :label="t('video.applySpecs')"
                  :disable="!configDeviceId"
                  data-testid="video-multiview-apply-specs"
                  @click="applySpecs"
                />
                <q-btn
                  flat
                  no-caps
                  icon="add"
                  :label="t('video.addMultiview')"
                  :disable="!configDeviceId"
                  data-testid="video-multiview-add"
                  @click="openAddMultiview"
                />
                <q-btn
                  color="primary"
                  no-caps
                  icon="save"
                  :label="t('workspace.save')"
                  :disable="!configDeviceId"
                  data-testid="video-multiview-save"
                  @click="saveVideoConfig"
                />
              </div>
            </div>
            <div
              v-if="!videoConfig.multiviews.length"
              class="text-caption text-grey-6"
            >
              {{ t('video.noMultiviews') }}
            </div>
            <q-card
              v-for="(view, vi) in videoConfig.multiviews"
              :key="view.id"
              flat
              bordered
              class="q-mb-md"
              data-testid="video-multiview-card"
            >
              <q-card-section class="row q-col-gutter-sm items-center wrap">
                <div class="col-12 col-sm-4">
                  <q-input
                    v-model="view.name"
                    dense
                    outlined
                    :label="t('video.multiviewName')"
                    :data-testid="`video-multiview-name-${vi}`"
                  />
                </div>
                <div class="col-12 col-sm-3">
                  <q-select
                    :model-value="view.layout"
                    :options="layoutOptions"
                    emit-value
                    map-options
                    outlined
                    dense
                    :label="t('video.layout')"
                    :data-testid="`video-layout-${vi}`"
                    @update:model-value="setLayout(view, $event)"
                  />
                </div>
                <div class="col-8 col-sm-3">
                  <q-input
                    :model-value="view.windows.length"
                    type="number"
                    dense
                    outlined
                    :label="t('video.windows')"
                    :data-testid="`video-window-count-${vi}`"
                    @change="(v) => setWindowCount(view, v)"
                  />
                </div>
                <div class="col-4 col-sm-2 row justify-end q-gutter-sm">
                  <q-btn
                    flat
                    dense
                    round
                    icon="auto_fix_high"
                    :aria-label="t('video.autofillSources')"
                    :data-testid="`video-multiview-autofill-${vi}`"
                    @click="autofillSources(view)"
                  />
                  <q-btn
                    flat
                    dense
                    round
                    color="negative"
                    icon="delete"
                    :aria-label="t('workspace.remove')"
                    :data-testid="`video-multiview-delete-${vi}`"
                    @click="removeMultiview(vi)"
                  />
                </div>
              </q-card-section>
              <q-separator />
              <q-card-section class="q-pb-none">
                <div class="text-caption text-grey-7 q-mb-xs">
                  {{ presetOf(view).label }}
                </div>
                <div
                  class="mv-preview q-mb-sm"
                  :data-testid="`video-multiview-preview-${vi}`"
                >
                  <div
                    v-for="(indices, quadrant) in quadrantWindowIndices(view)"
                    :key="quadrant"
                    class="mv-quad"
                    :class="{ 'mv-quad-split': indices.length > 1 }"
                    :data-testid="`video-multiview-quadrant-${vi}-${quadrant}`"
                  >
                    <div
                      v-for="windowIndex in quadrantWindowIndices(view)[quadrant] || []"
                      :key="windowIndex"
                      class="mv-preview-cell"
                      :class="{ 'mv-preview-selected': selectedWindow?.viewIndex === vi && selectedWindow?.windowIndex === windowIndex }"
                      :title="windowTitle(view, windowIndex)"
                      :data-testid="`video-preview-window-${vi}-${windowIndex}`"
                      @click="openWindowPicker(view, vi, windowIndex)"
                    >
                      <span class="mv-cell-number">{{ windowIndex + 1 }}</span>
                    </div>
                  </div>
                </div>
              </q-card-section>
              <q-card-section>
                <div class="row q-col-gutter-sm">
                  <div
                    v-for="(window, wi) in view.windows"
                    :key="window.index"
                    class="col-12 col-sm-6 col-md-3"
                  >
                    <q-card
                      flat
                      bordered
                      data-testid="video-multiview-window"
                    >
                      <q-card-section class="q-pa-sm">
                        <div class="text-caption row items-center justify-between">
                          <span>#{{ window.index + 1 }}</span>
                          <q-btn
                            flat
                            dense
                            no-caps
                            size="sm"
                            icon="tune"
                            :label="t('video.chooseSource')"
                            :data-testid="`video-window-source-${vi}-${wi}`"
                            @click="openWindowPicker(view, vi, window.index)"
                          />
                        </div>
                        <div
                          class="text-caption text-grey-7 q-mt-xs ellipsis"
                          :title="sourceLabel(window.source)"
                          :data-testid="`video-window-source-label-${vi}-${wi}`"
                        >
                          {{ sourceLabel(window.source) }}
                        </div>
                        <q-input
                          :model-value="window.label"
                          dense
                          outlined
                          class="q-mt-xs"
                          :label="t('video.windowLabel')"
                          :data-testid="`video-window-label-${vi}-${wi}`"
                          @change="(value) => { window.label = value; window.label_follow = false; scheduleConfigSave(); }"
                        />
                      </q-card-section>
                    </q-card>
                  </div>
                </div>
              </q-card-section>
            </q-card>
          </q-tab-panel>

          <q-tab-panel name="streaming">
            <div class="row q-col-gutter-sm items-center q-mb-md">
              <div class="col-12 col-sm-6">
                <q-select
                  v-model="configDeviceId"
                  :options="videoDeviceOptions"
                  emit-value
                  map-options
                  outlined
                  dense
                  :label="t('video.configDevice')"
                  @update:model-value="loadVideoConfig"
                />
              </div>
              <q-btn
                flat
                no-caps
                icon="add"
                :label="t('video.addProfile')"
                :disable="!configDeviceId"
                data-testid="video-add-profile"
                @click="addProfile"
              />
            </div>
            <q-card
              v-for="(profile, pi) in streamProfiles"
              :key="profile.slot"
              flat
              bordered
              class="q-mb-md"
              data-testid="video-stream-profile"
            >
              <q-card-section class="row q-col-gutter-sm">
                <div class="col-12 col-sm-3">
                  <q-input
                    v-model="profile.slot"
                    dense
                    outlined
                    :label="t('video.slot')"
                  />
                </div>
                <div class="col-12 col-sm-3">
                  <q-input
                    v-model="profile.platform"
                    dense
                    outlined
                    :label="t('video.platform')"
                  />
                </div>
                <div class="col-12 col-sm-3">
                  <q-select
                    v-model="profile.protocol"
                    :options="['rtmp', 'rtmps', 'srt']"
                    dense
                    outlined
                    :label="t('video.protocol')"
                  />
                </div>
                <div class="col-12 col-sm-3">
                  <q-toggle
                    v-model="profile.active"
                    :label="t('video.active')"
                  />
                </div>
                <div class="col-12 col-sm-6">
                  <q-input
                    v-model="profile.primary_url"
                    dense
                    outlined
                    :label="t('video.primaryUrl')"
                  />
                </div>
                <div class="col-12 col-sm-6">
                  <q-input
                    v-model="profile.backup_url"
                    dense
                    outlined
                    :label="t('video.backupUrl')"
                  />
                </div>
                <div class="col-12 col-sm-6">
                  <q-input
                    v-model="profile.secret"
                    dense
                    outlined
                    type="password"
                    :label="profile.has_secret ? t('video.secretKeep') : t('video.secret')"
                    :data-testid="`video-profile-secret-${pi}`"
                  />
                </div>
                <div class="col-12 col-sm-6 row q-gutter-sm items-center">
                  <q-btn
                    color="primary"
                    no-caps
                    :label="t('workspace.save')"
                    :data-testid="`video-profile-save-${pi}`"
                    @click="saveProfile(profile)"
                  />
                  <q-btn
                    flat
                    color="negative"
                    icon="delete"
                    :aria-label="t('workspace.remove')"
                    :data-testid="`video-profile-delete-${pi}`"
                    @click="deleteProfile(profile)"
                  />
                </div>
              </q-card-section>
            </q-card>
            <div
              v-if="!streamProfiles.length"
              class="text-caption text-grey-6"
            >
              {{ t('video.noProfiles') }}
            </div>
          </q-tab-panel>

          <q-tab-panel name="validate">
            <div class="row items-center q-gutter-sm q-mb-md">
              <div class="text-subtitle1">
                {{ t('video.validation') }}
              </div>
              <q-space />
              <q-btn
                flat
                no-caps
                icon="refresh"
                :label="t('video.refresh')"
                data-testid="video-validate-refresh"
                @click="loadValidation"
              />
            </div>
            <div
              v-if="!validation.issues.length"
              class="text-caption text-positive"
            >
              {{ t('video.noIssues') }}
            </div>
            <q-list
              v-else
              separator
            >
              <q-item
                v-for="(issue, index) in validation.issues"
                :key="index"
                data-testid="video-format-issue"
              >
                <q-item-section avatar>
                  <q-icon
                    :name="issue.severity === 'warning' ? 'warning' : 'info'"
                    :color="issue.severity === 'warning' ? 'warning' : 'info'"
                  />
                </q-item-section>
                <q-item-section>
                  <q-item-label>{{ issue.message }}</q-item-label>
                  <q-item-label caption>
                    {{ issue.actual || '–' }} → {{ issue.expected || '–' }}
                  </q-item-label>
                </q-item-section>
              </q-item>
            </q-list>
          </q-tab-panel>

          <q-tab-panel name="link">
            <q-card
              flat
              bordered
              class="q-mb-md"
              data-testid="video-link-status"
            >
              <q-card-section class="row q-col-gutter-sm items-center">
                <div class="col-12 col-sm-4 text-subtitle2">
                  {{ linkUtilityName(linkUtilityId) || '—' }}
                </div>
                <div class="col-12 col-sm-4">
                  <q-badge
                    :color="linkedUtility?.connected ? 'positive' : 'grey'"
                    :label="linkedUtility?.connected ? t('syncUtilities.connected') : t('syncUtilities.disconnected')"
                    data-testid="video-link-status-badge"
                  />
                </div>
                <div class="col-12 col-sm-4 text-caption text-grey-7">
                  {{ linkedUtility?.platform || '—' }}
                  <span v-if="linkedUtility?.version"> · {{ linkedUtility.version }}</span>
                  <span v-if="linkedUtility?.last_seen_at"> · {{ t('syncUtilities.lastSeen') }}: {{ formatLinkDate(linkedUtility.last_seen_at) }}</span>
                </div>
              </q-card-section>
            </q-card>
            <div class="row q-col-gutter-sm items-end wrap q-mb-md">
              <div class="col-12 col-sm-5">
                <q-select
                  v-model="linkUtilityId"
                  :options="linkUtilityOptions"
                  emit-value
                  map-options
                  outlined
                  dense
                  clearable
                  :label="t('video.linkUtility')"
                  data-testid="video-link-utility"
                />
              </div>
              <div class="col-12 col-sm-auto row q-gutter-sm">
                <q-btn
                  color="primary"
                  no-caps
                  icon="cloud_upload"
                  :label="t('video.linkPush')"
                  :disable="!linkUtilityId || !props.jobId || linkPushing"
                  :loading="linkPushing"
                  data-testid="video-link-push"
                  @click="pushVideoLink"
                />
                <q-btn
                  flat
                  no-caps
                  icon="refresh"
                  :label="t('video.refresh')"
                  data-testid="video-link-refresh"
                  @click="loadVideoLink"
                />
              </div>
            </div>

            <div class="text-subtitle2 q-mb-sm">
              {{ t('video.linkAssignments') }}
            </div>
            <q-list
              v-if="linkAssignments.length"
              separator
            >
              <q-item
                v-for="assignment in linkAssignments"
                :key="assignment.id"
                :data-testid="`video-link-assignment-${assignment.id}`"
              >
                <q-item-section>
                  <q-item-label>{{ linkUtilityName(assignment.utility_id) }}</q-item-label>
                  <q-item-label caption>
                    {{ t('syncUtilities.videoDeviceCount', { n: assignment.device_count }) }} ·
                    {{ t('syncUtilities.appliedRevision') }}: {{ assignment.applied_revision }}
                    <span
                      v-if="assignment.last_error"
                      class="text-negative"
                    > · {{ assignment.last_error }}</span>
                  </q-item-label>
                </q-item-section>
                <q-item-section side>
                  <q-btn
                    flat
                    dense
                    round
                    color="negative"
                    icon="link_off"
                    :aria-label="t('console.syncUnlink')"
                    :data-testid="`video-link-unassign-${assignment.id}`"
                    @click="unassignVideoLink(assignment.id)"
                  />
                </q-item-section>
              </q-item>
            </q-list>
            <div
              v-else
              class="text-caption text-grey-7"
              data-testid="video-link-no-assignments"
            >
              {{ t('video.linkNoAssignments') }}
            </div>

            <q-separator class="q-mt-md q-mb-sm" />
            <div class="text-subtitle2 q-mb-sm">
              {{ t('syncUtilities.videoTelemetry') }}
            </div>
            <div
              v-if="!linkTelemetry.length"
              class="text-caption text-grey-7"
            >
              {{ t('syncUtilities.videoNoTelemetry') }}
            </div>
            <q-list
              v-else
              separator
            >
              <q-item
                v-for="item in linkTelemetry"
                :key="`${item.utility_id}-${item.identifier}`"
                :data-testid="`video-link-telemetry-${item.identifier}`"
              >
                <q-item-section>
                  <q-item-label>{{ item.identifier }}</q-item-label>
                  <q-item-label caption>
                    {{ item.payload?.transport_state || item.payload?.stream_status || '—' }}
                  </q-item-label>
                </q-item-section>
              </q-item>
            </q-list>

            <q-separator class="q-mt-md q-mb-sm" />
            <div class="text-subtitle2 q-mb-sm">
              {{ t('syncUtilities.videoProposals') }}
            </div>
            <div
              v-if="!linkProposals.length"
              class="text-caption text-positive"
              data-testid="video-link-no-proposals"
            >
              {{ t('syncUtilities.videoNoProposals') }}
            </div>
            <q-list
              v-else
              separator
            >
              <q-item
                v-for="proposal in linkProposals"
                :key="proposal.id"
                :data-testid="`video-link-proposal-${proposal.id}`"
              >
                <q-item-section>
                  <q-item-label>
                    {{ t('syncUtilities.videoProposalLabel', { kind: proposal.kind, path: proposal.path }) }}
                  </q-item-label>
                  <q-item-label caption>
                    {{ proposal.identifier }}
                  </q-item-label>
                </q-item-section>
                <q-item-section side>
                  <div class="row q-gutter-sm">
                    <q-btn
                      flat
                      dense
                      color="positive"
                      icon="check"
                      :aria-label="t('syncUtilities.videoApprove')"
                      :data-testid="`video-link-approve-${proposal.id}`"
                      @click="resolveVideoLink(proposal, true)"
                    />
                    <q-btn
                      flat
                      dense
                      color="negative"
                      icon="close"
                      :aria-label="t('syncUtilities.videoReject')"
                      :data-testid="`video-link-reject-${proposal.id}`"
                      @click="resolveVideoLink(proposal, false)"
                    />
                  </div>
                </q-item-section>
              </q-item>
            </q-list>
          </q-tab-panel>
        </q-tab-panels>
      </q-card>
    </template>

    <q-dialog
      v-model="multiviewDialogOpen"
      :maximized="$q.screen.lt.sm"
    >
      <q-card style="min-width: min(360px, 90vw)">
        <q-card-section class="text-h6">
          {{ t('video.addMultiview') }}
        </q-card-section>
        <q-card-section class="q-pt-none">
          <q-input
            v-model="multiviewForm.name"
            dense
            outlined
            autofocus
            :label="t('video.multiviewName')"
            data-testid="video-new-multiview-name"
          />
          <q-select
            :model-value="multiviewForm.layout"
            :options="layoutOptions"
            emit-value
            map-options
            dense
            outlined
            class="q-mt-sm"
            :label="t('video.layout')"
            data-testid="video-new-multiview-layout"
            @update:model-value="onPresetPicked"
          />
          <q-input
            v-model.number="multiviewForm.windows"
            type="number"
            dense
            outlined
            class="q-mt-sm"
            :label="t('video.windows')"
            data-testid="video-new-multiview-windows"
          />
          <div class="text-caption text-grey-7 q-mt-sm">
            {{ t('video.multiviewHint') }}
          </div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            no-caps
            :label="t('workspace.cancel')"
          />
          <q-btn
            color="primary"
            no-caps
            :label="t('video.createMultiview')"
            data-testid="video-create-multiview"
            @click="addMultiview"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog
      v-model="setupOpen"
      :maximized="$q.screen.lt.sm"
    >
      <q-card style="width: min(600px, 95vw)">
        <q-card-section class="text-h6">
          {{ t('video.setupTitle') }}
        </q-card-section>
        <q-card-section class="q-pt-none">
          <div class="row q-col-gutter-sm items-center q-mb-sm">
            <div class="col-12 col-sm-6">
              <q-select
                v-model="setupUtilityId"
                :options="linkUtilityOptions"
                emit-value
                map-options
                outlined
                dense
                clearable
                :label="t('video.setupUtility')"
                data-testid="video-setup-utility"
              />
            </div>
            <div class="col-12 col-sm-6 text-caption text-grey-7">
              {{ t('video.setupHint') }}
            </div>
          </div>
          <q-tabs
            v-model="setupTab"
            dense
            align="justify"
            active-color="primary"
            indicator-color="primary"
            no-caps
            data-testid="video-setup-tabs"
          >
            <q-tab
              name="video"
              :label="t('syncUtilities.domainVideo')"
              data-testid="video-setup-tab-video"
            />
            <q-tab
              name="hyperdeck"
              :label="t('video.setupHyperdeckTab')"
              data-testid="video-setup-tab-hyperdeck"
            />
            <q-tab
              name="lighting"
              :label="t('syncUtilities.domainLighting')"
              data-testid="video-setup-tab-lighting"
            />
          </q-tabs>
          <q-separator />
          <q-tab-panels
            v-model="setupTab"
            animated
            class="bg-transparent"
          >
            <q-tab-panel
              name="video"
              class="q-pa-none"
            >
              <q-input
                v-model="setupHost"
                outlined
                dense
                :label="t('video.atemHost')"
                hint="192.168.1.50 or switcher.local"
                data-testid="video-setup-host"
                class="q-mb-sm"
              />
              <q-input
                v-model="setupModel"
                outlined
                dense
                :label="t('video.atemModel')"
                data-testid="video-setup-model"
              />
              <div class="row items-center q-gutter-sm q-mt-md">
                <q-btn
                  flat
                  no-caps
                  icon="search"
                  :label="t('video.setupDiscover')"
                  :loading="setupDiscovering"
                  :disable="!setupUtilityId"
                  data-testid="video-setup-discover"
                  @click="runDiscover"
                />
                <q-btn
                  flat
                  no-caps
                  icon="refresh"
                  :label="t('video.refresh')"
                  :disable="!setupUtilityId"
                  data-testid="video-setup-refresh"
                  @click="loadDiscoveryResults"
                />
              </div>
              <div
                v-if="!setupResults.length"
                class="text-caption text-grey-7 q-mt-sm"
              >
                {{ t('video.setupNoResults') }}
              </div>
              <q-list
                v-else
                separator
                class="q-mt-sm"
              >
                <q-item
                  v-for="device in setupResults"
                  :key="device.identifier"
                  clickable
                  :data-testid="`video-setup-result-${device.identifier}`"
                  @click="chooseDiscoveryResult(device)"
                >
                  <q-item-section>
                    <q-item-label>{{ discoveryField(device, 'hostname') || device.identifier }}</q-item-label>
                    <q-item-label caption>
                      {{ discoveryField(device, 'model') || discoveryField(device, 'ip') || device.identifier }}
                      <span v-if="discoveryField(device, 'source')"> · {{ discoveryField(device, 'source') }}</span>
                    </q-item-label>
                  </q-item-section>
                  <q-item-section side>
                    <q-icon
                      name="check"
                      color="primary"
                    />
                  </q-item-section>
                </q-item>
              </q-list>
            </q-tab-panel>
            <q-tab-panel
              name="hyperdeck"
              class="q-pa-none"
            >
              <q-input
                v-model="setupHyperdeckUrl"
                outlined
                dense
                :label="t('syncUtilities.videoBaseUrl')"
                data-testid="video-setup-hyperdeck-url"
                class="q-mb-sm"
              />
              <q-input
                v-model="setupHyperdeckToken"
                outlined
                dense
                type="password"
                :label="t('syncUtilities.videoToken')"
                hint="Leave blank to keep the stored token"
                data-testid="video-setup-hyperdeck-token"
              />
              <div class="text-caption text-grey-7 q-mt-sm">
                {{ t('video.setupHyperdeckHint') }}
              </div>
            </q-tab-panel>
            <q-tab-panel
              name="lighting"
              class="q-pa-none"
            >
              <div class="text-caption text-grey-7">
                {{ t('syncUtilities.lightingSoon') }}
              </div>
            </q-tab-panel>
          </q-tab-panels>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            no-caps
            :label="t('syncUtilities.cancel')"
          />
          <q-btn
            color="primary"
            no-caps
            :label="t('workspace.save')"
            :disable="!setupUtilityId"
            data-testid="video-setup-save"
            @click="saveSetup"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog
      v-model="windowPickerOpen"
      :maximized="$q.screen.lt.sm"
    >
      <q-card
        style="width: min(520px, 95vw)"
        data-testid="windowPickerDialog"
      >
        <q-card-section class="text-h6">
          {{ t('video.windowPickerTitle') }}
          <div class="text-caption text-grey-7">
            {{ t('video.windowPickerFor', { n: (selectedWindow?.windowIndex ?? 0) + 1 }) }}
          </div>
        </q-card-section>
        <q-card-section class="q-pt-none">
          <q-input
            v-model="sourceSearch"
            dense
            outlined
            clearable
            :placeholder="t('video.searchSources')"
            data-testid="video-source-search"
          >
            <template #prepend>
              <q-icon name="search" />
            </template>
          </q-input>
          <q-checkbox
            v-model="pickerFollow"
            dense
            :label="t('video.followSource')"
            data-testid="video-picker-follow"
            @update:model-value="onFollowChange"
          />
          <q-input
            v-model="pickerLabel"
            dense
            outlined
            class="q-mt-sm"
            :label="t('video.windowLabel')"
            :disable="pickerFollow"
            data-testid="video-picker-label"
            @change="pickerFollow = false"
          />
          <q-tabs
            v-model="sourceTab"
            dense
            align="justify"
            active-color="primary"
            indicator-color="primary"
            no-caps
            class="q-mt-sm"
            data-testid="video-source-tabs"
          >
            <q-tab
              v-for="tab in sourceTabs"
              :key="tab.name"
              :name="tab.name"
              :label="tab.label"
              :data-testid="`video-source-tab-${tab.name}`"
            />
          </q-tabs>
          <q-separator />
          <q-tab-panels
            v-model="sourceTab"
            animated
            class="bg-transparent"
          >
            <q-tab-panel
              v-for="(tab, index) in sourceTabs"
              :key="tab.name"
              :name="tab.name"
              class="q-pa-none"
            >
              <q-item
                v-for="option in filteredSourceGroups[index]?.options || []"
                :key="option.value"
                clickable
                :active="pickerSource === option.value"
                :data-testid="index === 0 ? `video-pick-${option.value}` : `video-pick-${index}-${option.value}`"
                @click="chooseSource(option.value)"
              >
                <q-item-section
                  v-if="index === 0"
                  avatar
                >
                  <q-icon :name="option.icon" />
                </q-item-section>
                <q-item-section>{{ option.label }}</q-item-section>
              </q-item>
              <div
                v-if="!(filteredSourceGroups[index]?.options || []).length"
                class="text-caption text-grey-6 q-pa-md"
              >
                {{ t('video.noSourcesInGroup') }}
              </div>
            </q-tab-panel>
          </q-tab-panels>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            flat
            no-caps
            :label="t('video.clearSource')"
            data-testid="video-picker-clear"
            @click="chooseSource(null)"
          />
          <q-btn
            v-close-popup
            flat
            no-caps
            :label="t('workspace.cancel')"
          />
          <q-btn
            color="primary"
            no-caps
            :label="t('workspace.save')"
            data-testid="video-picker-save"
            @click="saveWindowPicker"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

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
      :title="chainTitle"
      :initial="chainInitial"
      :devices="gear"
      :fields="chainFields"
      :branching="chainKind === 'video_output'"
      @save="saveChain"
    />

    <!-- Shared markdown editor for video (input/output) notes; opened from the card and table. -->
    <MarkdownEditorDialog
      v-model="videoNotesOpen"
      :title="t('workspace.colNotes')"
      :value="videoNotesTarget?.notes || ''"
      @save="(text) => videoNotesTarget && save(videoNotesTarget, { notes: text })"
    />

    <VideoBulkDialog
      v-model="bulkVideoOpen"
      :kind="bulkVideoKind"
      :next-number="nextVideoNumber(bulkVideoKind)"
      :busy="bulkBusy"
      @create="(items) => bulkCreate(bulkVideoKind, items)"
    />

    <SwitcherDialog
      v-model="switcherOpen"
      :list="list"
      @save="saveSwitcher"
    />

    <!-- Consolidated editor for one video row: source, connector and signal metadata in one modal. -->
    <VideoRowEditDialog
      v-model="videoRowEditOpen"
      :row="editRow"
      :kind="editKind"
      :gear-items="gearItems"
      data-testid="video-edit-dialog"
      @save="(changes) => editRow && save(editRow, changes)"
    />
  </div>
</template>

<script setup>
import AdaptiveTable from '@/components/AdaptiveTable.vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import MarkdownEditorDialog from '@/components/MarkdownEditorDialog.vue';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { isRevisionConflict } from '@/utils/graph';
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useGraphStore } from '@/stores/graph';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';
import { useSyncUtilitiesSocket } from '@/composables/useSyncUtilitiesSocket';
import ChainDialog from '@/components/ChainDialog.vue';
import ChainFlowDialog from '@/components/ChainFlowDialog.vue';
import ConnectorSelect from '@/components/ConnectorSelect.vue';
import StockwireProductPicker from '@/components/StockwireProductPicker.vue';
import VideoBulkDialog from '@/components/VideoBulkDialog.vue';
import SwitcherDialog from '@/components/SwitcherDialog.vue';
import VideoRowEditDialog from '@/components/VideoRowEditDialog.vue';
import {
  flowTree,
  isPlotElement,
  isVirtual,
  videoChainDevices,
  videoChainForm,
  videoChainNames,
  videoRowsOf,
} from '@/utils/workspace';

// A venue's Standard Base Rig reuses this editor, so it accepts an optional `venueId`; store calls
// route by the active graph scope, so passing the right id (venue when present, else job) is enough.
const props = defineProps({
  jobId: { type: String, default: null },
  venueId: { type: String, default: null },
});
const scopeId = computed(() => props.venueId || props.jobId);
const { t } = useI18n();
const $q = useQuasar();
const graph = useGraphStore();
const syncStore = useSyncUtilitiesStore();
const linkUtilityId = ref(null);
const linkPushing = ref(false);
const linkUtilityOptions = computed(() =>
  syncStore.utilities.map((utility) => ({ label: utility.name, value: utility.id }))
);
const linkAssignments = computed(() =>
  syncStore.videoAssignments.filter((assignment) => assignment.job_id === props.jobId)
);
const linkTelemetry = computed(() =>
  syncStore.videoTelemetry.filter((item) => item.job_id === props.jobId)
);
const linkProposals = computed(() =>
  syncStore.videoProposals.filter(
    (proposal) => proposal.job_id === props.jobId && proposal.status === 'pending'
  )
);
const listId = ref(null);
// Inputs and outputs live on their own tabs (like the sound channel list), so only the active
// section's rows are in the DOM — the bulk/add controls for each live in that tab's header.
const videoTab = ref('video_input');

// Switcher / MultiView / streaming settings live on the video card alongside the
// input/output tabs, mirroring the sound channel list's console card without
// pretending video and audio have the same internals.
const configDeviceId = ref(null);
const videoConfig = ref({
  role: 'switcher',
  system_standard: null,
  per_input_scalers: false,
  ports: [],
  buses: [],
  multiviews: [],
  streaming: [],
});
const streamProfiles = ref([]);
const validation = ref({ standard: null, per_input_scalers: false, issues: [] });
const standardOptions = ['1080i50', '1080p50', '1080p59.94', '1080p60', '2160p50', '2160p59.94'];
// Real ATEM MultiView layouts (per the Blackmagic manual): the screen is a 2x2
// grid of quadrants, and each quadrant is either one large view or four small
// ones. So: 4 = 4 large, 7 = 3 large + 4 small, 10 = 2 large + 8 small
// (the hardware default: two large on top, 4x2 small beneath), 13 = 1 large +
// 12 small, 16 = all four quadrants split into four.
const MULTIVIEW_PRESETS = [
  { value: 'atem-4', label: t('video.layoutAtem4'), windows: 4, quadrants: ['large', 'large', 'large', 'large'] },
  { value: 'atem-7', label: t('video.layoutAtem7'), windows: 7, quadrants: ['large', 'large', 'large', 'split'] },
  { value: 'atem-10', label: t('video.layoutAtem10'), windows: 10, quadrants: ['large', 'large', 'split', 'split'] },
  { value: 'atem-13', label: t('video.layoutAtem13'), windows: 13, quadrants: ['large', 'split', 'split', 'split'] },
  { value: 'atem-16', label: t('video.layoutAtem16'), windows: 16, quadrants: ['split', 'split', 'split', 'split'] },
  { value: 'custom', label: t('video.layoutCustom'), windows: null, quadrants: ['split', 'split', 'split', 'split'] },
];
const layoutOptions = MULTIVIEW_PRESETS.map((preset) => ({ label: preset.label, value: preset.value }));

function presetOf(view) {
  return MULTIVIEW_PRESETS.find((preset) => preset.value === view.layout) || MULTIVIEW_PRESETS[5];
}



function setLayout(view, value) {
  view.layout = value;
  const preset = MULTIVIEW_PRESETS.find((item) => item.value === value);
  if (preset?.windows) setWindowCount(view, preset.windows);
  scheduleConfigSave();
}

function onPresetPicked(value) {
  multiviewForm.value.layout = value;
  const preset = MULTIVIEW_PRESETS.find((item) => item.value === value);
  if (preset?.windows) multiviewForm.value.windows = preset.windows;
}

const videoDeviceOptions = computed(() =>
  graph.devices
    .filter((device) => device.domain === 'video' && !String(device.kind || '').startsWith('video_'))
    .map((device) => ({ label: device.name, value: device.id }))
);
// A MultiView window can point at a camera, but also at Program/Preview or any
// output on the job. The picker groups these so an operator never has to guess
// what the switcher calls a given source.
const allSourceGroups = computed(() => {
  const ofRows = (kind) =>
    graph.devices
      .filter((device) => device.kind === kind && (device.attributes?.list_id || null) === listId.value)
      .map((device) => ({
        // Stable id as the value: renaming the row changes the label, not the
        // window's source, so derived labels can follow the rename.
        label: device.attributes?.source_label || device.name,
        value: `device:${device.id}`,
      }));
  const buses = (videoConfig.value.buses || [])
    .filter((bus) => ['aux', 'me', 'program', 'preview', 'media'].includes(bus.kind))
    .map((bus) => ({
      label: bus.name || `${bus.kind.toUpperCase()} ${bus.index + 1}`,
      value: `bus:${bus.id}`,
    }));
  return [
    {
      label: t('video.sourceGroupSpecial'),
      options: [
        { label: 'Program', value: 'program', icon: 'live_tv' },
        { label: 'Preview', value: 'preview', icon: 'visibility' },
      ],
    },
    { label: t('video.sourceGroupInputs'), options: ofRows('video_input') },
    { label: t('video.sourceGroupOutputs'), options: [...ofRows('video_destination'), ...buses] },
  ];
});
const filteredSourceGroups = computed(() => {
  const needle = String(sourceSearch.value || '').trim().toLowerCase();
  if (!needle) return allSourceGroups.value;
  return allSourceGroups.value
    .map((group) => ({ ...group, options: group.options.filter((option) => option.label.toLowerCase().includes(needle)) }))
    .filter((group) => group.options.length || group === allSourceGroups.value[0]);
});

// ATEM's default: window 1 Preview, window 2 Program, then the job's inputs in
// order. It is a starting point, not a lock — every cell stays editable.
function autofillSources(view) {
  const inputs = allSourceGroups.value[1]?.options || [];
  view.windows.forEach((window, index) => {
    const source = index === 0 ? 'preview' : index === 1 ? 'program' : (inputs[index - 2]?.value || null);
    window.source = source;
    window.label = sourceLabel(source);
    window.label_follow = true;
  });
  scheduleConfigSave();
}

function sourceLabel(value) {
  if (!value) return t('video.blankSource');
  for (const group of allSourceGroups.value) {
    const option = group.options.find((item) => item.value === value);
    if (option) return option.label;
  }
  return String(value).replace(/^(bus|device):/, '');
}

// Map flat window indices onto the hardware's quadrants so the number shown in
// each preview cell is the number used by the window editors below it.
function quadrantWindowIndices(view) {
  const preset = presetOf(view);
  const groups = [];
  if (preset.value === 'custom') {
    for (let start = 0; start < view.windows.length; start += 4) {
      groups.push(
        Array.from({ length: Math.min(4, view.windows.length - start) }, (_, offset) => start + offset),
      );
    }
    while (groups.length < 4) groups.push([]);
    return groups.slice(0, 4);
  }
  let next = 0;
  for (const mode of preset.quadrants) {
    const count = mode === 'split' ? 4 : 1;
    groups.push(Array.from({ length: count }, () => next++).filter((index) => index < view.windows.length));
  }
  return groups;
}

function windowTitle(view, index) {
  const window = view.windows[index];
  return `#${index + 1} · ${window ? sourceLabel(window.source) : t('video.blankSource')}`;
}

function openWindowPicker(view, viewIndex, windowIndex) {
  const window = view.windows[windowIndex];
  if (!window) return;
  selectedWindow.value = { view, viewIndex, windowIndex, window };
  pickerSource.value = window.source || null;
  pickerLabel.value = window.label || '';
  pickerFollow.value = window.label_follow !== false;
  sourceSearch.value = '';
  sourceTab.value = 'special';
  windowPickerOpen.value = true;
}

function chooseSource(value) {
  pickerSource.value = value;
  if (pickerFollow.value) pickerLabel.value = sourceLabel(value);
}

function onFollowChange(follow) {
  if (follow) pickerLabel.value = sourceLabel(pickerSource.value);
}

function saveWindowPicker() {
  const target = selectedWindow.value;
  if (!target) return;
  target.window.source = pickerSource.value || null;
  target.window.label_follow = pickerFollow.value;
  target.window.label = pickerFollow.value ? sourceLabel(pickerSource.value) : (pickerLabel.value || '');
  windowPickerOpen.value = false;
  scheduleConfigSave();
}

// Derived labels follow the source, including renames made in the channel list.
// Hand-typed labels are never touched. The graph store updates live over the job
// socket, so this watcher keeps MultiView labels live as well.
watch(allSourceGroups, () => {
  for (const view of videoConfig.value.multiviews) {
    for (const window of view.windows) {
      if (window.label_follow && window.source) {
        const derived = sourceLabel(window.source);
        if (window.label !== derived) {
          window.label = derived;
          scheduleConfigSave();
        }
      }
    }
  }
}, { deep: true });

watch(
  listId,
  (id) => {
    if (!id || !videoDeviceOptions.value.length) return;
    if (!configDeviceId.value) {
      // Prefer the switcher when the job has one; cameras rarely carry a config.
      const switcher = videoDeviceOptions.value.find((option) => {
        const device = graph.devices.find((entry) => entry.id === option.value);
        return device?.attributes?.video?.role === 'switcher' || device?.kind === 'switcher';
      });
      configDeviceId.value = (switcher || videoDeviceOptions.value[0]).value;
    }
    loadVideoConfig();
  },
  { immediate: true },
);

async function loadVideoConfig() {
  if (!configDeviceId.value || !props.jobId) return;
  try {
    const { data } = await api.get(
      `/jobs/${props.jobId}/video/devices/${configDeviceId.value}/config`
    );
    videoConfig.value = data;
    await loadProfiles();
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

// Like the rest of Stagewire, config edits save themselves. Debounce bursts
// (typing a label, dragging a window count) and keep local state on autosave so
// a response cannot overwrite an edit made while the request was in flight.
let configSaveTimer = null;
function scheduleConfigSave() {
  if (!configDeviceId.value || !props.jobId) return;
  clearTimeout(configSaveTimer);
  configSaveTimer = setTimeout(() => saveVideoConfig({ silent: true }), 400);
}
onBeforeUnmount(() => clearTimeout(configSaveTimer));

async function saveVideoConfig(options = {}) {
  if (!configDeviceId.value || !props.jobId) return;
  clearTimeout(configSaveTimer);
  try {
    const { buses, multiviews, ports, role, system_standard, per_input_scalers, atem_host, atem_model } = videoConfig.value;
    const { data } = await api.patch(
      `/jobs/${props.jobId}/video/devices/${configDeviceId.value}/config`,
      { buses, multiviews, ports, role, system_standard, per_input_scalers, atem_host, atem_model },
    );
    if (!options.silent) {
      videoConfig.value = data;
      $q.notify({ type: 'positive', message: t('video.configSaved') });
    }
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

// MultiViews can come from the rental product spec, or be created here for a
// house setup with no catalog entry. Either way they are plain config on the
// compound device, so the same Save button persists them.
const multiviewDialogOpen = ref(false);
const multiviewForm = ref({ name: '', layout: 'atem-4', windows: 4 });
const windowPickerOpen = ref(false);
const selectedWindow = ref(null);
const sourceSearch = ref('');
const sourceTab = ref('special');
const sourceTabs = [
  { name: 'special', label: t('video.sourceGroupSpecial') },
  { name: 'inputs', label: t('video.sourceGroupInputs') },
  { name: 'outputs', label: t('video.sourceGroupOutputs') },
];
const pickerSource = ref(null);
const pickerLabel = ref('');
const pickerFollow = ref(true);

function openAddMultiview() {
  multiviewForm.value = { name: '', layout: 'atem-4', windows: 4 };
  multiviewDialogOpen.value = true;
}

function addMultiview() {
  const used = videoConfig.value.multiviews
    .map((view) => Number(view.id))
    .filter((value) => Number.isFinite(value));
  const id = String(used.length ? Math.max(...used) + 1 : videoConfig.value.multiviews.length + 1);
  const count = Math.max(1, Math.min(64, Number(multiviewForm.value.windows) || 4));
  videoConfig.value.multiviews.push({
    id,
    name: String(multiviewForm.value.name || t('video.defaultMultiviewName', { n: id })),
    layout: String(multiviewForm.value.layout || '2x2'),
    configurable_layout: true,
    windows: Array.from({ length: count }, (_, index) => ({
      index,
      source: null,
      label: '',
      tally: false,
      audio_meter: false,
    })),
  });
  multiviewDialogOpen.value = false;
  scheduleConfigSave();
}

function removeMultiview(index) {
  videoConfig.value.multiviews.splice(index, 1);
  scheduleConfigSave();
}

function setWindowCount(view, value) {
  const count = Math.max(0, Math.min(64, Number(value) || 0));
  const windows = [...view.windows];
  if (count > windows.length) {
    for (let index = windows.length; index < count; index += 1) {
      windows.push({ index, source: null, label: '', tally: false, audio_meter: false });
    }
  } else {
    windows.length = count;
  }
  view.windows = windows;
  scheduleConfigSave();
}

async function applySpecs() {
  if (!configDeviceId.value || !props.jobId) return;
  try {
    const { data } = await api.post(
      `/jobs/${props.jobId}/video/devices/${configDeviceId.value}/specs`
    );
    videoConfig.value = data;
    $q.notify({ type: 'positive', message: t('video.specsApplied') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function loadProfiles() {
  if (!configDeviceId.value || !props.jobId) return;
  try {
    const { data } = await api.get(
      `/jobs/${props.jobId}/video/devices/${configDeviceId.value}/streaming`
    );
    streamProfiles.value = data.map((profile) => ({ ...profile, secret: '' }));
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

function addProfile() {
  streamProfiles.value.push({
    slot: `slot-${streamProfiles.value.length + 1}`,
    platform: '',
    protocol: 'rtmp',
    primary_url: '',
    backup_url: '',
    active: false,
    has_secret: false,
    secret: '',
  });
}

async function saveProfile(profile) {
  if (!configDeviceId.value || !props.jobId) return;
  try {
    const { slot, platform, protocol, primary_url, backup_url, active, secret } = profile;
    await api.put(
      `/jobs/${props.jobId}/video/devices/${configDeviceId.value}/streaming/${encodeURIComponent(slot)}`,
      { platform, protocol, primary_url, backup_url, active, secret: secret || null },
    );
    await loadProfiles();
    $q.notify({ type: 'positive', message: t('video.profileSaved') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function deleteProfile(profile) {
  if (!configDeviceId.value || !props.jobId) return;
  try {
    await api.delete(
      `/jobs/${props.jobId}/video/devices/${configDeviceId.value}/streaming/${encodeURIComponent(profile.slot)}`
    );
    await loadProfiles();
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

function linkUtilityName(id) {
  return syncStore.utilities.find((utility) => utility.id === id)?.name || id;
}

const linkedUtility = computed(
  () => syncStore.utilities.find((utility) => utility.id === linkUtilityId.value) || null
);

function formatLinkDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

// The setup dialog listens on the utility observer socket for discovery replies;
// the utility probes the ATEM directly on its own LAN.
const setupSocket = useSyncUtilitiesSocket((event) => {
  if (
    event.type === 'video.discovery.result' &&
    event.payload?.request_id === setupRequestId.value
  ) {
    setupResults.value = event.payload.devices || [];
    setupDiscovering.value = false;
  }
  syncStore.applyEvent(event);
});

const setupOpen = ref(false);
const setupTab = ref('video');
const setupUtilityId = ref(null);
const setupHost = ref('');
const setupModel = ref('');
const setupDiscovering = ref(false);
const setupResults = ref([]);
const setupRequestId = ref(null);
const setupHyperdeckUrl = ref('');
const setupHyperdeckToken = ref('');

function openSetup() {
  setupTab.value = 'video';
  setupUtilityId.value = linkUtilityId.value || linkUtilityOptions.value[0]?.value || null;
  setupHost.value = videoConfig.value.atem_host || '';
  setupModel.value = videoConfig.value.atem_model || '';
  const utility = syncStore.utilities.find((item) => item.id === setupUtilityId.value);
  setupHyperdeckUrl.value = utility?.settings?.video_base_url || '';
  setupHyperdeckToken.value = '';
  setupRequestId.value = null;
  setupResults.value = [];
  setupOpen.value = true;
  setupSocket.connect();
}

async function loadDiscoveryResults() {
  if (!setupUtilityId.value) return;
  try {
    const { data } = await api.get('/sync/video/discovery', {
      params: { utility_id: setupUtilityId.value, kind: 'atem' },
    });
    setupResults.value = data;
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function runDiscover() {
  if (!setupUtilityId.value) return;
  setupDiscovering.value = true;
  setupResults.value = [];
  try {
    const { data } = await api.post('/sync/video/discover', {
      utility_id: setupUtilityId.value,
      kind: 'atem',
    });
    setupRequestId.value = data.request_id;
    await loadDiscoveryResults();
    // The socket reply normally arrives in a couple of seconds; clear the busy
    // state if the utility is offline so the dialog never sticks.
    setTimeout(() => { setupDiscovering.value = false; }, 8000);
  } catch (err) {
    setupDiscovering.value = false;
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

function discoveryField(device, key) {
  return (device.payload || device)?.[key] || '';
}

function chooseDiscoveryResult(device) {
  // Discovery results are stored as rows with the device fields in `payload`.
  const details = device.payload || device;
  setupHost.value = details.ip || device.identifier;
  setupModel.value = details.model || details.hostname || device.name || '';
}

async function saveSetup() {
  if (!setupUtilityId.value) return;
  try {
    if (props.jobId) {
      if (!configDeviceId.value) configDeviceId.value = videoDeviceOptions.value[0]?.value || null;
      if (configDeviceId.value) {
        videoConfig.value.atem_host = setupHost.value || null;
        videoConfig.value.atem_model = setupModel.value || null;
        await saveVideoConfig();
      }
    }
    const utility = syncStore.utilities.find((item) => item.id === setupUtilityId.value);
    const domains = [...(utility?.settings?.domains || ['audio'])];
    if (!domains.includes('video')) domains.push('video');
    await syncStore.updateSettings(setupUtilityId.value, {
      domains,
      video_base_url: setupHyperdeckUrl.value,
      video_token: setupHyperdeckToken.value,
    });
    setupOpen.value = false;
    $q.notify({ type: 'positive', message: t('video.setupSaved') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function loadVideoLink() {
  try {
    await syncStore.load();
    await syncStore.loadVideo(props.jobId);
    if (!linkUtilityId.value) linkUtilityId.value = linkUtilityOptions.value[0]?.value || null;
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function pushVideoLink() {
  if (!linkUtilityId.value || !props.jobId) return;
  linkPushing.value = true;
  try {
    await syncStore.pushVideo({ utilityId: linkUtilityId.value, jobId: props.jobId });
    $q.notify({ type: 'positive', message: t('syncUtilities.videoPushed') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    linkPushing.value = false;
  }
}

async function unassignVideoLink(assignmentId) {
  try {
    await syncStore.unassignVideo(assignmentId);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function resolveVideoLink(proposal, approve) {
  try {
    await syncStore.resolveVideoProposal(proposal.id, approve);
    $q.notify({
      type: 'positive',
      message: t(approve ? 'syncUtilities.videoApproved' : 'syncUtilities.videoRejected'),
    });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function loadValidation() {
  if (!props.jobId) return;
  try {
    const { data } = await api.get(`/jobs/${props.jobId}/video/validate`);
    validation.value = data;
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

const chainOpen = ref(false);
const chainNode = ref(null);
const chainKind = ref('video_input');
const chainInitial = ref([]);

const chainFields = [
  { key: 'connector', label: 'workspace.stepConnector' },
  { key: 'patch_label', label: 'workspace.stepLabel' },
  { key: 'source_port', label: 'workspace.stepSourcePort' },
  { key: 'input_port', label: 'workspace.stepInputPort' },
];
const sourceTypes = ['camera', 'computer', 'other'].map((v) => ({
  value: v,
  label: t(`workspace.source${v[0].toUpperCase()}${v.slice(1)}`),
}));

const list = computed(() => graph.videoLists.find((l) => l.id === listId.value) || null);
// A switcher is "set" either by picking a catalog product or by entering manual
// input/output counts on a house switcher. Both must reveal the summary and the
// fill action — and both should fill the list when set (parity with the sound
// mixer, which pads its channels on set).
const hasSwitcher = computed(
  () =>
    !!list.value?.attributes?.switcher_product_id ||
    list.value?.attributes?.switcher_inputs != null ||
    list.value?.attributes?.switcher_outputs != null,
);
const gear = computed(() => graph.devices.filter((d) => !isVirtual(d) && !isPlotElement(d)));

// The gear in a chain is edited from the signal flow or the chain dialog (an edit button on each
// device); the toolbar lists the switchers and routers the list's inputs and outputs use.
function editDevice(device) {
  flowOpen.value = false;
  graph.selectedDeviceId = device.id;
}
const listSwitchers = computed(() => {
  const seen = new Map();
  const nodes = graph.devices.filter(
    (d) => ['video_input', 'video_destination'].includes(d.kind) && d.attributes?.list_id === listId.value,
  );
  for (const node of nodes) {
    for (const device of videoChainDevices(node, graph.edges, graph.devices)) {
      if (['switcher', 'router'].includes(device.kind)) seen.set(device.id, device);
    }
  }
  return [...seen.values()];
});
const chainTitle = computed(() => `${t('workspace.editChain')}: ${chainNode.value?.name || ''}`);

// Layout meta per column (see utils/columnLayout.js): the number and actions are compact, the
// descriptive columns share the space by weight.
const number = { name: 'number', label: '#', field: () => '', align: 'left', min: 56, width: 64, grow: 0, required: true };
const col = (name, label, meta = {}) => ({ name, label, field: () => '', align: 'left', min: 120, width: 180, grow: 1.5, ...meta });
const tail = [
  col('notes', t('workspace.colNotes'), { min: 120, width: 180, grow: 1.5 }),
  // Like the sound channel list, the chain cell only holds the edit/flow actions;
  // its label ellipsizes, so it must not reserve a wide column.
  col('chain', t('workspace.chain'), { min: 140, width: 180, grow: 1 }),
  { name: 'actions', label: '', field: () => '', align: 'right', min: 96, width: 96, grow: 0 },
];
const sections = computed(() => [
  {
    kind: 'video_input',
    title: t('workspace.videoInputs'),
    rows: videoRowsOf(graph.devices, listId.value, 'video_input'),
    columns: [
      number,
      col('name', t('workspace.colSource'), { min: 150, width: 200, grow: 3, required: true }),
      col('source', t('workspace.videoSource')),
      col('source_type', t('workspace.colSourceType')),
      col('connector', t('workspace.stepConnector'), { min: 110, width: 130, grow: 0.5 }),
      ...tail,
    ],
  },
  {
    kind: 'video_output',
    title: t('workspace.videoOutputs'),
    rows: videoRowsOf(graph.devices, listId.value, 'video_destination'),
    columns: [
      number,
      col('name', t('workspace.colDestination'), { min: 150, width: 200, grow: 3, required: true }),
      col('output_name', t('workspace.colName'), { min: 130, width: 180, grow: 2 }),
      col('connector', t('workspace.stepConnector'), { min: 110, width: 130, grow: 0.5 }),
      ...tail,
    ],
  },
]);

watch(
  () => graph.videoLists.map((l) => l.id).join(),
  () => {
    if (!graph.videoLists.some((l) => l.id === listId.value)) {
      listId.value = graph.videoLists[0]?.id || null;
    }
  },
  { immediate: true },
);

// One line saying what a video row has set, for the phone card.
const videoSummary = (row, kind) =>
  [
    kind === 'video_input' ? sourceOf(row)?.name : row.attributes.name,
    kind === 'video_input' ? sourceTypes.find((o) => o.value === row.attributes.source_type)?.label : '',
    row.attributes.connector,
  ]
    .filter(Boolean)
    .join(' · ');
const chain = (node) => videoChainNames(node, graph.edges, graph.devices).join(' → ');
const failed = (err) =>
  $q.notify({ type: 'negative', message: apiErrorText(err) });

async function save(node, changes) {
  try {
    await graph.updateDevice(scopeId.value, node.id, changes);
  } catch (err) {
    if (!isRevisionConflict(err)) failed(err);
  }
}
const saveAttr = (node, key, value) => save(node, { attributes: { [key]: value } });

// Video (input/output) notes open the shared MarkdownEditorDialog; the dialog seeds from the row and
// saves back through the normal video-device save.
const videoNotesOpen = ref(false);
const videoNotesTarget = ref(null);
function openVideoNotes(row) {
  videoNotesTarget.value = row;
  videoNotesOpen.value = true;
}

// The row edit dialog replaces the cramped inline card expansion with one modal exposing the row's
// source, connector and signal metadata; it emits a diff that save() applies (realtime-synced).
const videoRowEditOpen = ref(false);
const editRow = ref(null);
const editKind = ref('video_input');
function openVideoRowEdit(row, kind) {
  editRow.value = row;
  editKind.value = kind;
  videoRowEditOpen.value = true;
}
const setNumber = (node, kind, value) =>
  save(node, {
    position: value,
    attributes: { [kind === 'video_input' ? 'input_number' : 'output_number']: value },
  });

async function addList() {
  try {
    const created = await graph.createVideoList(scopeId.value, { name: t('workspace.newVideoList') });
    listId.value = created.id;
  } catch (err) {
    failed(err);
  }
}

async function addRows(kind, count) {
  try {
    await graph.createVideoRows(
      scopeId.value,
      list.value.id,
      kind,
      Array.from({ length: count }, () => ({})),
    );
  } catch (err) {
    failed(err);
  }
}

async function fill() {
  try {
    await graph.fillVideoFromSwitcher(scopeId.value, list.value.id);
  } catch (err) {
    failed(err);
  }
}

// Bulk-add many inputs or outputs at once through the existing batch endpoint
// (graph.createVideoRows already publishes a graph.device.upsert per row, so the
// other client updates live). The dialog builds the item bodies; we only map the
// section kind to the endpoint's `inputs`/`outputs` vocabulary and persist.
const bulkVideoOpen = ref(false);
const bulkVideoKind = ref('inputs'); // 'inputs' | 'outputs' for dialog + endpoint
const bulkBusy = ref(false);
function openBulk(sectionKind) {
  bulkVideoKind.value = sectionKind === 'video_input' ? 'inputs' : 'outputs';
  bulkVideoOpen.value = true;
}
// Continue the existing numbering for the list so bulk rows don't collide with
// what's already there. Input rows are stored as `video_input`, outputs as
// `video_destination`; the number lives in `input_number` / `output_number`.
function nextVideoNumber(kind) {
  const rowKind = kind === 'inputs' ? 'video_input' : 'video_destination';
  const numberKey = kind === 'inputs' ? 'input_number' : 'output_number';
  let max = 0;
  for (const row of videoRowsOf(graph.devices, listId.value, rowKind)) {
    const n = Number(row.attributes?.[numberKey]);
    if (Number.isFinite(n)) max = Math.max(max, n);
  }
  return max + 1;
}
async function bulkCreate(kind, items) {
  bulkBusy.value = true;
  try {
    await graph.createVideoRows(scopeId.value, list.value.id, kind, items);
    bulkVideoOpen.value = false;
  } catch (err) {
    failed(err);
  } finally {
    bulkBusy.value = false;
  }
}

// Set (or clear) the list's switcher. Stored on the list node's attributes, then —
// like the sound mixer, which pads its channels the moment a mixer is chosen — the
// list is filled up to the switcher's size (manual counts or product-derived).
// Saving through updateDevice publishes a graph.device.upsert so the summary
// updates live; fillVideoFromSwitcher wires the rows to the switcher device too.
const switcherOpen = ref(false);
async function saveSwitcher({ product, inputs, outputs }) {
  const setting = !!product || inputs != null || outputs != null;
  try {
    await graph.updateDevice(scopeId.value, list.value.id, {
      attributes: {
        switcher_product_id: product?.id ? String(product.id) : null,
        switcher_product_name: product?.name || null,
        switcher_inputs: inputs ?? null,
        switcher_outputs: outputs ?? null,
      },
    });
    // Only fill when actually setting a switcher; clearing (all null) just removes it.
    if (setting) await graph.fillVideoFromSwitcher(scopeId.value, list.value.id);
    switcherOpen.value = false;
  } catch (err) {
    if (!isRevisionConflict(err)) failed(err);
  }
}

// The source of a video input (a camera, a computer ...) is picked like a microphone's: gear
// already in the job, the company's own Stockwire products, or a typed name. A product is
// requested on the linked Stockwire job (one per input using it) by "Sync gear to Stockwire".
const gearItems = computed(() =>
  graph.devices
    .filter((d) => !isVirtual(d) && !isPlotElement(d))
    .map((d) => ({ id: d.id, name: d.name, stockwire_product_id: d.stockwire_product_id })),
);
const sourceOf = (node) =>
  node.attributes.stockwire_product_name
    ? { id: node.attributes.stockwire_product_id || null, name: node.attributes.stockwire_product_name }
    : null;
const setSource = (node, pick) =>
  save(node, {
    attributes: {
      stockwire_product_id: pick?.id ? String(pick.id) : null,
      stockwire_product_name: pick?.name || null,
      ...(pick?.name && !node.attributes.source_label ? { source_label: pick.name } : {}),
    },
  });

const flowOpen = ref(false);
const flowSteps = ref([]);

// A video output starts one branch per step without a parent; an input is one line of devices.
function openFlow(node, kind) {
  chainNode.value = node;
  chainKind.value = kind;
  flowSteps.value = flowTree(node.name, videoChainForm(node, graph.edges, graph.devices), graph.devices, {
    separateRoots: kind === 'video_output',
  });
  flowOpen.value = true;
}
function editFromFlow() {
  flowOpen.value = false;
  openChain(chainNode.value, chainKind.value);
}

function openChain(node, kind) {
  chainNode.value = node;
  chainKind.value = kind;
  chainInitial.value = videoChainForm(node, graph.edges, graph.devices);
  chainOpen.value = true;
}

async function saveChain(steps) {
  try {
    await graph.replaceChain(scopeId.value, chainKind.value, chainNode.value.id, steps);
    chainOpen.value = false;
  } catch (err) {
    failed(err);
  }
}

function removeNode(node) {
  $q.dialog({ title: t('workspace.remove'), message: node.name, cancel: true, persistent: true }).onOk(
    async () => {
      try {
        await graph.deleteDevice(scopeId.value, node.id);
      } catch (err) {
        if (!isRevisionConflict(err)) failed(err);
      }
    },
  );
}
</script>

<style scoped>
.video-chain-cell {
  min-width: 0;
  max-width: 100%;
}
.video-chain-btn {
  min-width: 0;
  flex: 0 1 auto;
}
.video-chain-btn :deep(.q-btn__content) {
  min-width: 0;
  flex-wrap: nowrap;
}
.video-chain-btn :deep(.block) {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* The hardware draws a 2x2 quadrant grid; each quadrant is either one large
   view or a 2x2 of small ones. The preview mirrors that exactly. */
.mv-preview {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px;
  max-width: 460px;
}
.mv-quad {
  display: grid;
  gap: 3px;
}
.mv-quad-split {
  grid-template-columns: 1fr 1fr;
}
.mv-preview-cell {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 44px;
  border-radius: 4px;
  background: var(--ec-primary, #3f873f);
  cursor: pointer;
  transition: outline-color 120ms ease;
  outline: 2px solid transparent;
}
.mv-quad-split .mv-preview-cell {
  height: 20px;
  background: var(--ec-surface-500, #40574a);
}
.mv-preview-cell:hover {
  filter: brightness(1.2);
}
.mv-preview-selected {
  outline-color: var(--ec-accent, #35a853);
}
.mv-cell-number {
  font-size: 11px;
  font-weight: 600;
  color: #fff;
  line-height: 1;
}
@media (max-width: 599px) {
  .mv-preview { max-width: 100%; }
  .mv-preview-cell { height: 52px; }
  .mv-quad-split .mv-preview-cell { height: 30px; }
}
</style>
