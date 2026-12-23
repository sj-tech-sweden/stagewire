<template>
  <!-- `no-wrap`: Quasar's `.column` also sets `flex-wrap: wrap`, and a wrapping flex line is as wide
       as its widest child's content, so on a phone the page grew to the header's one-line width
       (808 px at 390) and nothing below could wrap. Without wrapping, children take the page width. -->
  <q-page
    padding
    class="column no-wrap"
  >
    <!-- a venue that cannot be opened (deleted, a bad link, offline) says so instead of a blank page -->
    <q-banner
      v-if="loadError && !venue"
      rounded
      class="bg-negative text-white q-mb-md"
      data-testid="venue-load-error"
    >
      {{ loadError }}
      <template #action>
        <q-btn
          flat
          no-caps
          :label="t('venues.backToList')"
          to="/venues"
        />
      </template>
    </q-banner>
    <ConflictDialog
      :conflict="graph.conflict"
      @resolve="resolveConflict"
      @discard="graph.clearConflict()"
    />
    <Viewer3DDialog
      v-if="viewer3dOpen"
      v-model="viewer3dOpen"
      :has-walls="venue?.has_walls !== false"
      :surfaces="venue?.effective_surfaces || []"
      :devices="graph.devices"
      :frame="frame"
      :device-scale="deviceScale"
    />
    <AcousticsDialog
      v-model="acousticsOpen"
      v-model:ear-cm="earCm"
      v-model:min-spl="minSpl"
      v-model:reflections="reflections"
      scope="venues"
      :scope-id="venueId"
      :ceiling-cm="Number(venue?.ceiling_height_cm) || 0"
      :coverage="coverage"
      :plot-key="acousticsPlotKey"
      :surfaces="venue?.effective_surfaces || []"
      :modes-version="modesVersion"
      :level="plotLevel"
      :level-name="levelLabel(plotLevel)"
      @saved="load()"
      @select-mode="selectMode"
    />
    <div class="row items-center q-col-gutter-sm q-mb-md">
      <q-btn
        flat
        round
        icon="arrow_back"
        :aria-label="t('venues.baseRig.back')"
        @click="goBack"
      />
      <!-- grows like the job header's title block: the actions wrap under it on a phone, and a long
           name ellipsizes instead of running under the undo buttons -->
      <div style="flex: 1 1 14rem; min-width: 0">
        <div class="text-h6 ellipsis">
          {{ venue ? venue.name : '' }}
        </div>
        <div class="text-caption">
          {{ t('venues.baseRig.title') }}
        </div>
      </div>
      <LiveStatusChip :state="live.state.value" />
      <HistoryControls
        kind="venue"
        :scope-id="venueId"
        @restored="load"
      />
      <q-btn-dropdown
        flat
        no-caps
        icon="file_upload"
        data-edit
        :label="t('workspace.import')"
        data-testid="venue-import-menu"
      >
        <q-list>
          <q-item
            v-close-popup
            clickable
            data-testid="import-wwb"
            @click="startVenueWwb"
          >
            <q-item-section>
              <q-item-label>{{ t('channels.importWirelessWorkbench') }}</q-item-label>
              <q-item-label caption>
                .shw
              </q-item-label>
            </q-item-section>
          </q-item>
        </q-list>
      </q-btn-dropdown>
      <input
        ref="wwbFileInput"
        type="file"
        accept=".shw,application/xml"
        class="hidden"
        data-testid="wwb-file"
        @change="onVenueWwbFile"
      >
      <q-btn
        flat
        no-caps
        icon="auto_awesome_motion"
        :label="t('workspace.library')"
        @click="libraryOpen = true"
      />
      <q-btn
        flat
        no-caps
        icon="summarize"
        :label="t('reports.openReports')"
        @click="reportsOpen = true"
      />
      <q-btn
        v-if="netbox.isEnabled"
        flat
        no-caps
        icon="sync"
        :label="t('netbox.syncVenue')"
        data-testid="venue-sync-netbox"
        :loading="pushingNetbox"
        @click="syncNetbox"
      />
    </div>

    <div
      v-if="netboxMessage"
      class="q-mb-md"
      :class="netboxError ? 'text-negative' : 'text-positive'"
    >
      {{ netboxMessage }}
    </div>

    <!-- The venue Standard Base Rig mirrors the job workspace's discipline tabs so a venue is set up
         exactly like a job: canvas (stage plot + cable raceways), channel lists, lights, video, power
         (rigging), devices and the flat table. The store scope is owned by this page (set in setup),
         so every editor drives the venue's graph. -->
    <q-tabs
      :model-value="graph.mode"
      dense
      no-caps
      align="left"
      mobile-arrows
      active-color="primary"
      indicator-color="primary"
      class="q-mb-md workspace-tabs"
      @update:model-value="graph.setMode"
    >
      <q-tab
        name="canvas"
        icon="map"
        :label="t('venues.baseRig.stage')"
      />
      <q-tab
        name="lists"
        icon="queue_music"
        :label="t('channels.lists')"
      />
      <q-tab
        name="lights"
        icon="lightbulb"
        :label="t('workspace.modeLights')"
      />
      <q-tab
        name="video"
        icon="videocam"
        :label="t('workspace.modeVideo')"
      />
      <q-tab
        name="power"
        icon="bolt"
        :label="t('workspace.modePower')"
      />
      <q-tab
        name="devices"
        icon="developer_board"
        :label="t('workspace.modeDevices')"
      />
      <q-tab
        name="list"
        icon="table_rows"
        :label="t('workspace.modeList')"
      />
    </q-tabs>

    <div
      v-if="graph.mode === 'canvas'"
      class="row q-col-gutter-md col-grow"
      :class="$q.screen.lt.sm ? 'column' : ''"
    >
      <div
        class="col-12"
        :class="$q.screen.lt.sm ? '' : 'col-9'"
      >
        <!-- The same one-row toolbar as the job's stage plot (WorkspaceCanvasMode.vue): how the mouse
             works, zoom, Add, Show, gear size, then the two big views. The actions on the selected
             item and the drawing controls sit in the row under it. -->
        <div
          class="row q-gutter-xs q-mb-xs items-center canvas-toolbar"
          data-testid="canvas-toolbar"
        >
          <q-btn-toggle
            v-model="pointerMode"
            data-view-ok
            dense
            no-caps
            clearable
            toggle-color="primary"
            data-testid="pointer-mode"
            :options="pointerModes"
          />
          <q-btn
            dense
            icon="remove"
            aria-label="zoom out"
            @click="zoomOut"
          />
          <q-btn
            dense
            icon="add"
            aria-label="zoom in"
            @click="zoomIn"
          />
          <q-btn
            dense
            icon="fit_screen"
            aria-label="fit"
            @click="fitCanvas"
          />
          <q-separator
            vertical
            class="q-mx-xs"
          />
          <q-btn-dropdown
            dense
            no-caps
            color="primary"
            icon="add_circle"
            :label="t('workspace.addMenu')"
            data-testid="add-menu"
          >
            <q-list style="min-width: 220px">
              <q-item
                clickable
                data-edit
                data-testid="add-gear-element"
              >
                <q-item-section avatar>
                  <q-icon name="speaker" />
                </q-item-section>
                <q-item-section>{{ t('workspace.addMenuGear') }}</q-item-section>
                <q-item-section side>
                  <q-icon name="chevron_right" />
                </q-item-section>
                <q-menu
                  :anchor="compact ? 'bottom start' : 'top end'"
                  self="top start"
                >
                  <q-list style="max-height: 60vh; min-width: 240px">
                    <template
                      v-for="group in gearGroups"
                      :key="group"
                    >
                      <q-item-label header>
                        {{ t(`workspace.gearGroup.${group}`) }}
                      </q-item-label>
                      <q-item
                        v-for="gear in GEAR_ELEMENTS.filter((g) => g.group === group)"
                        :key="gear.type"
                        v-close-popup="-1"
                        clickable
                        :data-testid="`add-gear-${gear.type}`"
                        @click="venueAddCatalog(gear)"
                      >
                        <q-item-section avatar>
                          <StagePlotIcon
                            v-if="gear.iconId"
                            :path="stagePlotIcon(gear.iconId)"
                            :color="gear.color"
                            :size="22"
                          />
                          <q-icon
                            v-else
                            :name="gear.icon"
                            :style="{ color: gear.color }"
                          />
                        </q-item-section>
                        <q-item-section>{{ objectLabel(gear) }}</q-item-section>
                      </q-item>
                    </template>
                  </q-list>
                </q-menu>
              </q-item>
              <q-item
                clickable
                data-edit
                data-testid="add-object"
              >
                <q-item-section avatar>
                  <q-icon name="category" />
                </q-item-section>
                <q-item-section>{{ t('workspace.addMenuObject') }}</q-item-section>
                <q-item-section side>
                  <q-icon name="chevron_right" />
                </q-item-section>
                <q-menu
                  :anchor="compact ? 'bottom start' : 'top end'"
                  self="top start"
                >
                  <q-list style="max-height: 60vh; min-width: 240px">
                    <template
                      v-for="category in PRESET_CATEGORIES"
                      :key="category.id"
                    >
                      <q-item-label header>
                        {{ t(category.labelKey) }}
                      </q-item-label>
                      <q-item
                        v-for="preset in addablePresetsByCategory(category.id)"
                        :key="preset.id"
                        v-close-popup="-1"
                        clickable
                        :data-testid="`add-preset-${preset.id}`"
                        @click="venueAddPreset(preset)"
                      >
                        <q-item-section avatar>
                          <StagePlotIcon
                            :path="preset.icon"
                            :color="category.color"
                          />
                        </q-item-section>
                        <q-item-section>{{ t(preset.labelKey) }}</q-item-section>
                      </q-item>
                    </template>
                    <q-item-label header>
                      {{ t('workspace.basicObjects') }}
                    </q-item-label>
                    <q-item
                      v-for="object in OBJECT_TYPES"
                      :key="object.type"
                      v-close-popup="-1"
                      clickable
                      :data-testid="`add-object-${object.type}`"
                      @click="venueAddCatalog(object)"
                    >
                      <q-item-section avatar>
                        <q-icon
                          :name="object.icon"
                          :style="{ color: object.color }"
                        />
                      </q-item-section>
                      <q-item-section>{{ objectLabel(object) }}</q-item-section>
                    </q-item>
                  </q-list>
                </q-menu>
              </q-item>
              <q-item
                v-close-popup
                clickable
                data-edit
                data-testid="draw-way"
                @click="startDrawWay"
              >
                <q-item-section avatar>
                  <q-icon name="timeline" />
                </q-item-section>
                <q-item-section>{{ t('cables.drawWay') }}</q-item-section>
              </q-item>
              <q-separator />
              <q-item-label header>
                {{ t('stagePlot.audienceDraw') }}
              </q-item-label>
              <q-item
                v-close-popup
                clickable
                data-testid="audience-draw"
                @click="startAudience"
              >
                <q-item-section avatar>
                  <q-icon name="groups" />
                </q-item-section>
                <q-item-section>{{ t('workspace.addMenuAudienceDraw') }}</q-item-section>
              </q-item>
              <q-item
                v-close-popup
                clickable
                data-testid="audience-edit-points"
                @click="audiencePointsOpen = true"
              >
                <q-item-section avatar>
                  <q-icon name="edit_location_alt" />
                </q-item-section>
                <q-item-section>{{ t('stagePlot.audienceEditPoints') }}</q-item-section>
              </q-item>
            </q-list>
          </q-btn-dropdown>
          <q-btn-dropdown
            dense
            no-caps
            icon="visibility"
            :label="t('workspace.showMenu')"
            data-testid="show-menu"
          >
            <template #label>
              <q-badge
                v-if="activeOverlays.length"
                color="primary"
                rounded
                class="q-ml-xs"
                data-testid="show-menu-count"
              >
                {{ activeOverlays.length }}
              </q-badge>
            </template>
            <q-list
              data-view-ok
              dense
              class="q-py-xs"
              style="min-width: 220px"
            >
              <template
                v-for="group in OVERLAY_GROUPS"
                :key="group.key"
              >
                <q-item-label header>
                  {{ t(group.label) }}
                </q-item-label>
                <q-item
                  v-for="overlay in OVERLAYS.filter((o) => o.group === group.key)"
                  :key="overlay.key"
                >
                  <q-checkbox
                    v-model="overlay.flag.value"
                    dense
                    :label="t(overlay.label)"
                    :data-testid="overlay.testid"
                  />
                </q-item>
              </template>
            </q-list>
          </q-btn-dropdown>
          <q-separator
            vertical
            class="q-mx-xs"
          />
          <q-btn-dropdown
            dense
            no-caps
            icon="aspect_ratio"
            :label="compact ? undefined : t('workspace.gearSize')"
            :aria-label="t('workspace.gearSize')"
            data-testid="gear-size-menu"
          >
            <div class="q-pa-md">
              <q-slider
                v-model="deviceScale"
                :min="0.4"
                :max="3"
                :step="0.1"
                style="width: 180px"
                label
              />
            </div>
          </q-btn-dropdown>
          <q-space v-if="!compact" />
          <q-btn
            dense
            no-caps
            icon="tune"
            :label="compact ? undefined : t('acoustics.open')"
            :aria-label="t('acoustics.open')"
            data-testid="open-acoustics"
            @click="acousticsOpen = true"
          />
          <q-btn
            dense
            no-caps
            icon="view_in_ar"
            :label="compact ? undefined : t('placement.view3d')"
            :aria-label="t('placement.view3d')"
            data-testid="open-3d"
            @click="viewer3dOpen = true"
          />
        </div>
        <div
          class="row q-gutter-xs q-mb-sm items-center"
          data-testid="active-overlays"
        >
          <template v-if="activeOverlays.length">
            <span class="text-caption text-grey-6">{{ t('workspace.showingOverlays') }}</span>
            <q-chip
              v-for="overlay in activeOverlays"
              :key="overlay.key"
              dense
              removable
              color="primary"
              text-color="white"
              :data-testid="`overlay-chip-${overlay.key}`"
              @remove="overlay.flag.value = false"
            >
              {{ t(overlay.label) }}
            </q-chip>
          </template>
          <q-chip
            v-if="showCoverage && coverage?.speaker_count"
            dense
            square
            data-testid="coverage-stats"
          >
            {{ t('acoustics.chip', { avg: coverage.avg_db, pct: coverage.covered_pct, target: minSpl }) }}
          </q-chip>
          <q-chip
            v-if="showModes && activeMode"
            dense
            square
            data-testid="mode-stats"
          >
            {{ t('acoustics.modeOverlayChip', { mode: activeMode.replaceAll(',', ', ') }) }}
          </q-chip>
          <template v-if="audienceDrawing">
            <q-btn
              dense
              no-caps
              icon="check"
              color="positive"
              :label="t('stagePlot.audienceFinish')"
              :disable="audienceDraft.length < 3"
              data-testid="audience-finish"
              @click="finishAudience"
            />
            <q-btn
              dense
              no-caps
              icon="clear"
              color="negative"
              :label="t('stagePlot.audienceClear')"
              @click="clearAudienceDraft"
            />
          </template>
          <q-btn
            v-if="drawingWay"
            dense
            no-caps
            flat
            :label="t('common.cancel')"
            data-testid="draw-way-cancel"
            @click="cancelDrawWay"
          />
          <q-space />
          <q-btn
            dense
            outline
            icon="content_copy"
            data-edit
            :disable="!duplicable"
            :label="t('workspace.duplicate')"
            data-testid="venue-duplicate"
            @click="duplicateSelected"
          />
          <q-btn
            dense
            outline
            icon="sync"
            :loading="specsBusy"
            :label="t('workspace.stockwireSpecs')"
            data-testid="venue-stockwire-specs"
            @click="updateFromStockwire"
          >
            <q-tooltip>{{ t('workspace.stockwireSpecsHint') }}</q-tooltip>
          </q-btn>
          <q-btn
            dense
            outline
            color="negative"
            icon="delete"
            data-edit
            :disable="!graph.selectedDeviceId"
            :label="t('venues.baseRig.deleteSelected')"
            @click="deleteSelected"
          />
        </div>

        <PolygonPointsDialog
          v-model="audiencePointsOpen"
          :title="t('stagePlot.audienceEditPoints')"
          :polygon="venue?.audience_polygon || []"
          @save="saveAudience"
        />
        <WorkspaceCanvas
          :frame="frame"
          :hand="handTool || spaceHeld"
          free-space
          :devices="graph.devices"
          :edges="canvasEdges"
          :device-hints="venueDeviceHints"
          :outlets="outlets"
          :selected-id="graph.selectedDeviceId"
          :zoom="zoom"
          :device-scale="deviceScale"
          :connect-mode="connectMode"
          :show-outlets="showOutlets"
          :show-audience="showAudience"
          :coverage-image="coverageImage"
          :coverage="coverage"
          :pressure-image="pressureImage"
          :pressure="pressure"
          :cables="showCables ? cableRows : []"
          :cableways="cablePlan.cableways"
          :draw-points="drawPoints"
          :drawing="drawingWay"
          :rerouting="!!rerouteKey"
          :reroute-waypoints="rerouteWaypoints"
          :active-cable-key="rerouteKey"
          :audience-draft="audienceDraft"
          :audience-drawing="audienceDrawing"
          :surfaces="venue?.effective_surfaces || []"
          @view-level="(id) => (plotLevel = id)"
          @resize="onCanvasResize"
          @select="onSelect"
          @move="onMove"
          @move-outlet="moveOutlet"
          @select-outlet="selectOutlet"
          @connect="onConnect"
          @audience-point="onAudiencePoint"
          @draw-point="(p) => drawPoints.push(p)"
          @reroute-point="addWaypoint"
        />
        <div
          v-if="connectMode"
          class="text-caption q-mt-xs text-grey-7"
        >
          {{ t('venues.baseRig.connecting') }}
        </div>
        <div
          v-else-if="drawingWay"
          class="text-caption q-mt-xs text-grey-7"
        >
          {{ t('cables.drawHint') }}
        </div>
        <div
          v-else-if="audienceDrawing"
          class="text-caption q-mt-xs text-grey-7"
        >
          {{ t('stagePlot.audienceHint') }}
        </div>
      </div>

      <div
        class="col-12"
        :class="$q.screen.lt.sm ? '' : 'col-3'"
      >
        <q-card
          flat
          bordered
        >
          <OutletInspector
            v-if="selectedOutlet"
            :outlet="selectedOutlet"
            :groups="powerGroups"
            :venue-id="venueId"
            @close="selectedOutletId = null"
            @changed="reloadOutlets"
          />
          <!-- The job workspace's inspector on the venue's graph (#267): name, details, notes,
               preset overrides, position / size / turn / stacking, Patch, connections, trace and
               NetBox are one implementation. Only the venue's outlet / group picker is the page's. -->
          <!-- an empty rig says how to start, rather than "select a device" -->
          <q-card-section v-else-if="!graph.devices.length">
            <div class="text-grey-7">
              {{ t('venues.baseRig.noDevices') }}
            </div>
          </q-card-section>
          <DeviceInspector
            v-else
            :venue-id="venueId"
            :device="graph.selectedDevice"
            :levels="inspectorLevels"
            :headroom-cm="inspectorHeadroom"
            @remove="deleteSelected"
            @duplicate="duplicateSelected"
            @select="(id) => (graph.selectedDeviceId = id)"
            @close="graph.selectedDeviceId = null"
          >
            <template #extra>
              <q-input
                dense
                outlined
                type="number"
                class="q-mb-sm"
                :label="t('workspace.powerWatts')"
                :model-value="graph.selectedDevice.attributes?.power_w"
                data-testid="venue-device-power"
                @update:model-value="(v) => updateDeviceAttr('power_w', v === '' ? null : Number(v))"
              />
              <q-select
                dense
                outlined
                clearable
                emit-value
                map-options
                class="q-mb-sm"
                :label="t('workspace.devicePowerConnection')"
                :options="powerTargets"
                :model-value="powerTarget"
                data-testid="venue-device-power-target"
                @update:model-value="setPowerTarget"
              />
            </template>
          </DeviceInspector>
        </q-card>

        <MultiDomainPatchDrawer
          class="q-mt-md"
          :graph="graph"
          :update-edge="(id, changes) => graph.updateEdge(venueId, id, changes)"
          :delete-edge="(id) => graph.deleteEdge(venueId, id)"
        />

        <RiggingEditor
          class="q-mt-md"
          :venue-id="venueId"
          @changed="reloadOutlets"
        />

        <CableRoutingPanel
          class="q-mt-md"
          :rows="cableRows"
          :settings="cablePlan.settings"
          :cableways="cablePlan.cableways"
          :drawing="drawingWay"
          :draw-points="drawPoints"
          :reroute-key="rerouteKey"
          @toggle-hidden="toggleCableHidden"
          @reroute="startReroute"
          @reset-route="resetRoute"
          @settings="saveCableSettings"
          @draw-start="startDrawWay"
          @draw-finish="finishDrawWay"
          @draw-undo="drawPoints.pop()"
          @draw-cancel="cancelDrawWay"
          @delete-way="removeCableway"
        />
      </div>
    </div>

    <ChannelListEditor
      v-else-if="graph.mode === 'lists'"
      :venue-id="venueId"
      class="col-grow"
    />
    <LightsEditor
      v-else-if="graph.mode === 'lights'"
      :venue-id="venueId"
    />
    <VideoEditor
      v-else-if="graph.mode === 'video'"
      :venue-id="venueId"
    />
    <RiggingEditor
      v-else-if="graph.mode === 'power'"
      :venue-id="venueId"
      @changed="reloadOutlets"
    />
    <DeviceEditor
      v-else-if="graph.mode === 'devices'"
      :venue-id="venueId"
    />
    <WorkspaceTable
      v-else
      :venue-id="venueId"
      :devices="listDevices"
      :selected-id="graph.selectedDeviceId"
      @select="onSelect"
      @request-booking="requestBooking"
    />

    <FixtureLibraryDialog
      v-model="libraryOpen"
      :venue-id="venueId"
    />
    <ReportGenerationDialog
      v-model="reportsOpen"
      :venue-id="venueId"
    />

    <q-dialog
      v-model="wwbParseOpen"
      persistent
    >
      <q-card style="width: 720px; max-width: 95vw">
        <q-card-section class="row items-center q-pb-none">
          <div class="text-h6">
            {{ t('channels.wwbMapTitle') }}
          </div>
          <q-space />
          <q-btn
            flat
            round
            dense
            icon="close"
            @click="wwbParseOpen = false"
          />
        </q-card-section>
        <q-card-section>
          <q-select
            v-model="wwbListId"
            :options="channelListOptions"
            emit-value
            map-options
            outlined
            dense
            :label="t('syncUtilities.channelList')"
            data-testid="wwb-list-select"
            class="q-mb-sm"
          />
          <div class="text-caption text-grey-7 q-mb-sm">
            {{ t('channels.wwbMapHint') }}
          </div>
          <q-list separator>
            <q-item
              v-for="(row, idx) in wwbParseRows"
              :key="row.index"
              data-testid="wwb-map-row"
            >
              <q-item-section>
                <div class="text-subtitle2">
                  {{ row.name || `row ${row.index + 1}` }}
                </div>
                <div class="text-caption text-grey-6">
                  {{ wwbRowHint(row) }}<span v-if="wwbRowGroup(row)">· {{ wwbRowGroup(row) }}</span>
                </div>
              </q-item-section>
              <q-item-section side>
                <q-select
                  :model-value="wwbMapping[idx]?.channelId"
                  :options="wwbChannelOptions(idx)"
                  :label="t('channels.wwbMapStagewireChannel')"
                  outlined
                  dense
                  clearable
                  emit-value
                  map-options
                  :data-testid="`wwb-map-select-${row.index}`"
                  @update:model-value="(v) => (wwbMapping[idx].channelId = v)"
                />
              </q-item-section>
            </q-item>
          </q-list>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            flat
            color="primary"
            :label="t('channels.wwbMapCancel')"
            @click="wwbParseOpen = false"
          />
          <q-btn
            color="primary"
            unelevated
            :loading="wwbImporting"
            :label="t('channels.wwbMapConfirm')"
            data-testid="wwb-map-confirm"
            @click="confirmVenueWwb"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </q-page>
</template>

<script setup>
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { notifySpecsFill } from '@/utils/stockwireSpecs';
import { duplicateDevicePayload, isVirtual, venueSpotOf } from '@/utils/workspace';
import { hasRoof, headroomAt, levelChoices, namedLevelsAt } from '@/utils/surfaces';
import {
  applyOutletEvent,
  FREE_SPACE_CM,
  fitWidthZoom,
  frameFromVenue,
  stageCentre,
  zoomInStep,
  zoomOutStep,
} from '@/utils/plotFrame';
import { GEAR_ELEMENTS, OBJECT_TYPES } from '@/utils/plotObjects';
import { buildCableRowsFromGraph, isCableEdge } from '@/utils/graphViews';
import { emptyCablePlan } from '@/utils/cables';
import { buildLevelCanvas, buildPressureCanvas } from '@/utils/acoustics';
import { useGraphStore } from '@/stores/graph';
import { useSelectionStore } from '@/stores/selection';
import { useHistoryStore } from '@/stores/history';
import { useNetboxStore } from '@/stores/netbox';
import { useAuthStore } from '@/stores/auth';
import { useVenueSocket } from '@/composables/useVenueSocket';
import HistoryControls from '@/components/HistoryControls.vue';
import LiveStatusChip from '@/components/LiveStatusChip.vue';
import { useLiveStatus } from '@/composables/useLiveStatus';
import WorkspaceCanvas from '@/components/WorkspaceCanvas.vue';
import AcousticsDialog from '@/components/AcousticsDialog.vue';
import StagePlotIcon from '@/components/StagePlotIcon.vue';
import { stagePlotIcon } from '@/utils/stagePlotIcons';
import {
  OUTLET_PRESET_ID,
  PRESET_CATEGORIES,
  presetColor,
  addablePresetsByCategory,
  presetsByCategory,
} from '@/utils/stagePlotPresets';
import ConflictDialog from '@/components/ConflictDialog.vue';
import OutletInspector from '@/components/OutletInspector.vue';
import { isRevisionConflict } from '@/utils/graph';
import PolygonPointsDialog from '@/components/PolygonPointsDialog.vue';
import ChannelListEditor from '@/components/ChannelListEditor.vue';
import DeviceInspector from '@/components/DeviceInspector.vue';
import MultiDomainPatchDrawer from '@/components/MultiDomainPatchDrawer.vue';
import RiggingEditor from '@/components/RiggingEditor.vue';
import FixtureLibraryDialog from '@/components/FixtureLibraryDialog.vue';
import ReportGenerationDialog from '@/components/ReportGenerationDialog.vue';
import LightsEditor from '@/components/LightsEditor.vue';
import VideoEditor from '@/components/VideoEditor.vue';
import DeviceEditor from '@/components/DeviceEditor.vue';
import WorkspaceTable from '@/components/WorkspaceTable.vue';
import CableRoutingPanel from '@/components/CableRoutingPanel.vue';
import { powerChanged } from '@/composables/usePowerRealtime';
import { useGoneNotice } from '@/composables/useGoneNotice';
const $q = useQuasar();
const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const { t } = useI18n();

const specsBusy = ref(false);

// Fill empty size / weight / power on this base rig's Stockwire gear from the catalog and report
// how many devices changed. The server publishes each change, so the canvas updates via the socket.
async function updateFromStockwire() {
  specsBusy.value = true;
  try {
    notifySpecsFill($q, t, await graph.fillStockwireSpecs(venueId.value));
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    specsBusy.value = false;
  }
}
// The venue Standard Base Rig reuses the job graph editing store, scoped to the venue: the same
// components (canvas, editors, power panel, patch drawer, cable routing) serve both, so a venue gets
// the identical rigging/power/lighting/video treatment a job does. Edits commit immediately through
// the incremental graph routes — there is no separate "save" step.
const graph = useGraphStore();
// The plot/list selection (issue #324) is a job's; a base rig has no plot items to link, so a pick
// carried in from a job must not light or scroll this rig's list.
useSelectionStore().clear();
const history = useHistoryStore();
// NetBox integration config (gates the "Sync base rig to NetBox" button and tells
// us whether the venue base rig can be mirrored into NetBox IPAM/DCIM).
const netbox = useNetboxStore();
const pushingNetbox = ref(false);
const netboxMessage = ref('');
const netboxError = ref(false);

// Mirror the venue's Standard Base Rig into NetBox, the venue counterpart to a
// job's "Sync to NetBox". The button is hidden unless NetBox is configured.
async function syncNetbox() {
  pushingNetbox.value = true;
  netboxMessage.value = '';
  netboxError.value = false;
  try {
    const { data } = await netbox.syncVenue(venueId.value);
    if (data?.ok) {
      netboxMessage.value = t('netbox.syncOk', {
        created: data.devices_created,
        updated: data.devices_updated,
      });
    } else {
      netboxError.value = true;
      netboxMessage.value = data?.message || t('netbox.syncFailed');
    }
  } catch (err) {
    netboxError.value = true;
    netboxMessage.value = apiErrorText(err) || t('netbox.syncFailed');
  } finally {
    pushingNetbox.value = false;
  }
}

const venueId = computed(() => route.params.venueId);

// Wireless Workbench import is started from this page's Import dropdown rather
// than from inside the channel-list editor.
const wwbFileInput = ref(null);
const wwbParseOpen = ref(false);
const wwbImporting = ref(false);
const wwbListId = ref(null);
const wwbParseRows = ref([]);
const wwbParseChannels = ref([]);
const wwbParseFile = ref(null);
const wwbMapping = ref([]);
const channelListOptions = computed(() =>
  graph.channelLists.map((list) => ({ label: list.name, value: list.id }))
);

function startVenueWwb() {
  wwbListId.value = wwbListId.value || channelListOptions.value[0]?.value || null;
  if (!wwbListId.value) {
    $q.notify({ type: 'warning', message: t('workspace.noChannelList') });
    return;
  }
  wwbFileInput.value?.click();
}

async function onVenueWwbFile(event) {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file || !wwbListId.value) return;
  wwbImporting.value = true;
  try {
    const data = await graph.parseWwb(wwbListId.value, file);
    wwbParseRows.value = data.rows;
    wwbParseChannels.value = data.channels;
    wwbParseFile.value = file;
    wwbMapping.value = data.rows.map((row) => ({
      row: row.index,
      channelId: row.suggested_channel_id || null,
    }));
    wwbParseOpen.value = true;
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err, t('channels.wwbParseFailed')) });
  } finally {
    wwbImporting.value = false;
  }
}

function wwbChannelOptions(rowIndex) {
  const taken = new Set(
    wwbMapping.value.filter((item, i) => i !== rowIndex && item.channelId).map((item) => item.channelId)
  );
  return wwbParseChannels.value.map((channel) => ({
    value: channel.id,
    label: `#${channel.channel_number} ${channel.source_label || channel.wireless_pack || t('channels.channel')}`,
    disable: taken.has(channel.id),
  }));
}

const wwbRowHint = (row) =>
  row.wireless_frequency_mhz != null
    ? `${t('channels.wwbMapFrequency')} ${row.wireless_frequency_mhz} MHz`
    : '';
const wwbRowGroup = (row) =>
  row.wireless_group && row.wireless_channel ? `${row.wireless_group}/${row.wireless_channel}` : '';

async function confirmVenueWwb() {
  if (!wwbParseFile.value || !wwbListId.value) return;
  wwbImporting.value = true;
  try {
    const mapping = wwbMapping.value
      .filter((item) => item.channelId)
      .map((item) => ({ row: item.row, channel_id: item.channelId }));
    const data = await graph.importWwb(wwbListId.value, wwbParseFile.value, mapping);
    $q.notify({
      type: 'positive',
      message: t('channels.wwbImportedUpdated', { count: data.updated, total: data.rows }),
    });
    wwbParseOpen.value = false;
    await graph.fetchGraph(venueId.value);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    wwbImporting.value = false;
    wwbParseFile.value = null;
  }
}
// Realtime NetBox events (IP assigned / conflict resolved) for this venue's base rig. Declared here
// (after `venueId`) because useVenueSocket reads venueId.value during setup and `const` is in the
// temporal dead zone until this line — calling it earlier would throw and abort the whole component.
// connect() is invoked further down once the venue graph has loaded.
// Live-sync status: a badge while the socket is down, and a reload when it is back (useLiveStatus).
const live = useLiveStatus(() => load());
const notifyGone = useGoneNotice();
const venueSocket = useVenueSocket(venueId.value, (event) => {
  if (event.type === 'venue.delete') {
    // deleted elsewhere: say so and lead back to the venue list, instead of letting edits 404
    notifyGone('live.venueDeleted', '/venues', 'live.toVenues');
    return;
  }
  if (event.type === 'history.restore') load(); // an undo / restore changed many rows: reload
  else if (event.type === 'acoustics.ready') {
    // a numerical room-mode solve for this room finished (api audio/mode_cache.py)
    modesVersion.value += 1;
    loadPressure();
  } else if (event.type === 'venue.update') {
    // another client changed the venue itself (size, stage, audience, cable plan); also our own save
    const { cable_plan: plan, ...rest } = event.payload || {};
    venue.value = { ...venue.value, ...rest, ...(planSaves > 0 ? {} : { cable_plan: plan }) };
  } else if (event.type === 'outlet.upsert' || event.type === 'outlet.delete') {
    // another client placed, moved or removed an outlet (also our own move, echoed back)
    outlets.value = applyOutletEvent(outlets.value, event, true);
    powerOutlets.value = applyOutletEvent(powerOutlets.value, event);
    powerChanged();
  } else if (event.type === 'power_group.upsert' || event.type === 'power_group.delete') {
    // another client changed the venue's boards and circuits
    reloadOutlets();
    powerChanged();
  } else graph.applyRealtimeEvent(event);
  // other people's writes change what can be undone: keep the undo / redo state current (console
  // tab writes arrive as list.* / channel.* since the base rig got the console, #267)
  if (/^(graph\.|venue\.|history\.|list\.|channel\.)/.test(event.type || '')) history.scheduleRefresh(800);
}, live.onStatus);
// Scope the graph store to this venue synchronously, in setup and therefore before child components
// mount. Child components (e.g. RiggingEditor) fire venue-scoped API calls on mount; without this the
// store's default job/null scope would send those requests to /jobs/null/... and fail UUID validation.
// This mirrors how the job workspace owns the store scope while it is mounted.
graph.setScope('venue', venueId.value);
const libraryOpen = ref(false);
const reportsOpen = ref(false);
const venue = ref(null);
const outlets = ref([]);
const powerOutlets = ref([]);
const powerGroups = ref([]);
const zoom = ref(0.5);
const deviceScale = ref(1);
const connectMode = ref(false);
const showOutlets = ref(true);
const showAudience = ref(true);
const showCables = ref(false);
// Drawing an audience area: clicks on the canvas (in venue cm) accumulate in audienceDraft until
// the area is finished and saved onto the venue's audience_polygon.
const audienceDrawing = ref(false);
const audienceDraft = ref([]);

// Edges a routed cable stands for are not drawn as straight lines (the cables replace them and obey
// Show cables); other edges keep theirs.
const canvasEdges = computed(() => {
  const nodesById = new Map(graph.devices.map((d) => [d.id, d]));
  return graph.edges.filter((e) => !isCableEdge(e, nodesById));
});

// --- Cable raceways & routing ----------------------------------------------------------------
// Cableways and routing settings live on the venue (cable_plan), the same shape a job uses. A job
// clones these as its starting point and adds its own runs, so the venue owns the fixed infrastructure
// (trays, conduits). Cables are derived from the signal chains and routed along the cableways.
const drawingWay = ref(false);
const drawPoints = ref([]);
const rerouteKey = ref(null);
const cablePlan = computed(() => emptyCablePlan(venue.value?.cable_plan));
const cableRows = computed(() => {
  // `frame` is null until the venue has loaded, and the gear can arrive first (the graph loads on
  // its own, or is still in the store from a previous visit): wait for the venue rather than crash.
  const f = frame.value;
  if (!graph.devices.length || !f) return [];
  return buildCableRowsFromGraph({
    devices: graph.devices,
    edges: graph.edges,
    plan: venue.value?.cable_plan,
    audience: f.audience,
    stageOffset: [f.stageX, f.stageY],
  });
});
const rerouteWaypoints = computed(() => cablePlan.value.routes[rerouteKey.value]?.waypoints || []);
// The plan is saved as a whole, so it is applied to the screen first (like the job map): two quick
// waypoint clicks then each build on the one before instead of the second one reading the
// not-yet-saved plan and dropping the first. A counter keeps a save that finishes late from bringing
// back an older plan, and a failed save shows what is really stored again, with the reason.
let planSeq = 0;
let planSaves = 0; // saves in flight: while any is, an incoming venue.update must not replace the plan
async function savePlan(next) {
  const seq = ++planSeq;
  planSaves += 1;
  const previous = venue.value?.cable_plan;
  venue.value = { ...venue.value, cable_plan: next };
  try {
    const { data } = await api.patch(`/venues/${venueId.value}`, { cable_plan: next });
    if (seq === planSeq) venue.value = { ...venue.value, cable_plan: data.cable_plan };
  } catch (err) {
    if (seq === planSeq) venue.value = { ...venue.value, cable_plan: previous };
    $q.notify({ type: 'negative', message: `${t('cables.saveFailed')}: ${apiErrorText(err)}` });
  } finally {
    planSaves -= 1;
  }
}
function startDrawWay() {
  rerouteKey.value = null;
  drawPoints.value = [];
  drawingWay.value = true;
}
function cancelDrawWay() {
  drawingWay.value = false;
  drawPoints.value = [];
}
function finishDrawWay() {
  if (drawPoints.value.length < 2) return;
  const plan = cablePlan.value;
  savePlan({ ...plan, cableways: [...plan.cableways, { id: crypto.randomUUID(), points: drawPoints.value }] });
  cancelDrawWay();
}
function removeCableway(id) {
  const plan = cablePlan.value;
  savePlan({ ...plan, cableways: plan.cableways.filter((w) => w.id !== id) });
}
// A cable's route is stored per cable key in cable_plan.routes: { mode: 'auto'|'manual', waypoints,
// hidden }. The key is derived from the chain (utils/cables.js), so it survives a reload.
function updateRoute(key, patch) {
  const plan = cablePlan.value;
  const current = plan.routes[key] || { mode: 'auto', waypoints: [], hidden: false };
  savePlan({ ...plan, routes: { ...plan.routes, [key]: { ...current, ...patch } } });
}
const toggleCableHidden = (row) => updateRoute(row.key, { hidden: !row.hidden });
function startReroute(row) {
  cancelDrawWay();
  rerouteKey.value = row.key;
  updateRoute(row.key, { mode: 'manual', waypoints: row.requestedMode === 'manual' ? row.waypoints : [] });
}
function resetRoute(row) {
  updateRoute(row.key, { mode: 'auto', waypoints: [] });
  if (rerouteKey.value === row.key) rerouteKey.value = null;
}
function addWaypoint(cm) {
  if (!rerouteKey.value) return;
  updateRoute(rerouteKey.value, { mode: 'manual', waypoints: [...rerouteWaypoints.value, cm] });
}
const saveCableSettings = (patch) => {
  const plan = cablePlan.value;
  savePlan({ ...plan, settings: { ...plan.settings, ...patch } });
};

const frame = computed(() => (venue.value ? frameFromVenue(venue.value) : null));
// the floors the selected item can stand on at its spot, for the inspector's level picker (#269)
const inspectorLevels = computed(() => {
  const d = graph.selectedDevice;
  if (!d || d.canvas_x_cm == null || !frame.value) return [];
  return namedLevelsAt(venue.value?.effective_surfaces || [], ...venueSpotOf(d, frame.value, deviceScale.value));
});
const inspectorHeadroom = computed(() => {
  const d = graph.selectedDevice;
  if (!d || d.canvas_x_cm == null || !frame.value) return null;
  const spot = venueSpotOf(d, frame.value, deviceScale.value);
  return headroomAt(venue.value?.effective_surfaces || [], ...spot, d.canvas_level);
});

// --- Speaker level map & room modes ------------------------------------------------------------
// The same layer and dialog as a job's workspace, computed on the server from the base rig's
// speakers (api audio/acoustics.py). The listening height and target level are the venue's own
// settings (PATCH /venues), so the venue PDF, the jobs that copy them and co-editors agree.
const showCoverage = ref(false);
const coverage = ref(null);
const acousticsOpen = ref(false);
// One room mode's pressure pattern, painted over the same venue frame as the level map. The mode
// is picked in the acoustics dialog; `activeMode` is what is painted (the lowest mode when none
// was picked). Keeping it separate from the pick avoids retriggering the load watcher.
const showModes = ref(false);
const pressureMode = ref('');
const activeMode = ref('');
const pressure = ref(null);
const earCm = computed({
  get: () => venue.value?.listening_height_cm ?? 170,
  set: (value) => saveAcoustic('listening_height_cm', value),
});
const minSpl = computed({
  get: () => venue.value?.target_spl_db ?? 95,
  set: (value) => saveAcoustic('target_spl_db', value),
});
const coverageImage = computed(() =>
  showCoverage.value && coverage.value?.cols ? buildLevelCanvas(coverage.value, minSpl.value) : null,
);
const pressureImage = computed(() =>
  showModes.value && pressure.value?.pressure?.length ? buildPressureCanvas(pressure.value) : null,
);
async function saveAcoustic(key, value) {
  const previous = venue.value?.[key];
  venue.value = { ...venue.value, [key]: value };
  try {
    const { data } = await api.patch(`/venues/${venueId.value}`, { [key]: value });
    venue.value = { ...venue.value, [key]: data[key] };
    // both maps are computed from the stored values; the mode grid is sampled at ear height too
    await Promise.all([loadCoverage(), loadPressure()]);
  } catch (err) {
    venue.value = { ...venue.value, [key]: previous };
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}
// Only requested while the layer is on or the dialog is open, and once the venue has a size.
async function loadCoverage() {
  if (!(showCoverage.value || acousticsOpen.value) || !frame.value?.hasVenue) {
    coverage.value = null;
    return;
  }
  try {
    // no ear / target params: the server uses the venue's stored ones
    coverage.value = (
      await api.get(`/venues/${venueId.value}/coverage-level`, { params: { cell_cm: 50, ...mapParams() } })
    ).data;
  } catch (err) {
    $q.notify({ type: 'warning', message: `${t('workspace.coverageFailed')}: ${apiErrorText(err)}` });
  }
}
async function loadPressure() {
  // Modes need a venue size and a roof; without them there is nothing to paint (no 422 spam).
  if (!showModes.value || !frame.value?.hasVenue || !hasRoof(venue.value, false)) {
    pressure.value = null;
    activeMode.value = '';
    return;
  }
  try {
    // only ids the room has now (a box mode picked before the room was redrawn is not one), and
    // nothing while a numerical solve runs: its acoustics.ready event loads this again
    const modes = (await api.get(`/venues/${venueId.value}/room-modes`, { params: { max_hz: 200 } })).data;
    const ids = (modes.modes || []).map((m) => m.id);
    const mode = ids.includes(pressureMode.value) ? pressureMode.value : ids[0] || '';
    activeMode.value = mode;
    if (!mode) {
      pressure.value = null;
      return;
    }
    pressure.value = (
      await api.get(`/venues/${venueId.value}/room-modes/pressure`, {
        params: { mode, cell_cm: 50, ear_cm: earCm.value, ...(plotLevel.value ? { level: plotLevel.value } : {}) },
      })
    ).data;
  } catch (err) {
    pressure.value = null;
    $q.notify({ type: 'warning', message: `${t('workspace.modesFailed')}: ${apiErrorText(err)}` });
  }
}

function selectMode(mode) {
  pressureMode.value = mode;
  showModes.value = true;
}

watch([showModes, pressureMode], loadPressure);
// The level both maps are drawn for is the canvas level picker's (#269), null = the lowest floor
// at each spot; reflections off the roofs and floors are a view option of this browser.
const plotLevel = ref(null);
// guarded like the write below: where storage access throws (blocked storage, some private modes)
// an unguarded read here would stop the whole page from mounting
function savedReflections() {
  try {
    return localStorage.getItem('sw_ws_reflections') === 'true';
  } catch {
    return false;
  }
}
const reflections = ref(savedReflections());
watch(reflections, (value) => {
  try {
    localStorage.setItem('sw_ws_reflections', JSON.stringify(value));
  } catch {
    // storage can be blocked; the toggle still works for this visit
  }
});
const mapParams = () => ({
  ...(plotLevel.value ? { level: plotLevel.value } : {}),
  ...(reflections.value ? { reflections: true } : {}),
});
watch(plotLevel, () => Promise.all([loadCoverage(), loadPressure()]));
watch(reflections, loadCoverage);
// a numerical mode solve finished (acoustics.ready): the dialog and the overlay load again
const modesVersion = ref(0);
// the read-only 3D view (#269, phase 4a), its own chunk so three.js loads only when opened
const Viewer3DDialog = defineAsyncComponent(() => import('@/components/Viewer3DDialog.vue'));
const viewer3dOpen = ref(false);
const levelLabel = (id) =>
  id ? levelChoices(venue.value?.effective_surfaces || []).find((l) => l.id === id)?.name || id : '';

// What the level map depends on besides the two settings: where the speakers stand and aim (our
// edits and a co-editor's both arrive through the graph store) and the room's size, stage and
// audience area. Debounced so dragging a speaker is one request, not one per move.
let coverageTimer = null;
watch(
  () => [
    showCoverage.value,
    acousticsOpen.value,
    JSON.stringify([
      venue.value?.venue_width_cm,
      venue.value?.venue_height_cm,
      venue.value?.stage_x_cm,
      venue.value?.stage_y_cm,
      venue.value?.ceiling_height_cm,
      venue.value?.surfaces,
      // the outline and its walls: walls reflect in the level map (with reflections on)
      venue.value?.footprint_shape,
      venue.value?.footprint_polygon,
      venue.value?.has_walls,
      venue.value?.wall_sides,
      venue.value?.audience_polygon,
      venue.value?.target_spl_db,
      venue.value?.listening_height_cm,
    ]),
    graph.devices
      .filter((d) => d.canvas_x_cm != null)
      .map((d) => [d.id, d.canvas_x_cm, d.canvas_y_cm, d.canvas_rotation, d.canvas_level, d.revision].join(':'))
      .join('|'),
  ],
  () => {
    clearTimeout(coverageTimer);
    // a co-editor's ceiling or listening-height change moves the nodal planes too
    coverageTimer = setTimeout(() => {
      loadCoverage();
      loadPressure();
    }, 400);
  },
);
// the sub coupling in the dialog follows where the subs stand
const acousticsPlotKey = computed(() =>
  graph.devices
    .filter((d) => d.attributes?.element_type === 'speaker_sub')
    .map((d) => [d.id, d.canvas_x_cm, d.canvas_y_cm, d.canvas_elevation_cm, d.size_z_cm, d.canvas_pitch, d.canvas_roll].join(':'))
    .join('|'),
);

const gearGroups = ['audio', 'video', 'lighting'];

// The signal a new canvas connection carries, derived from the source device's domain (matches the
// job workspace so power/audio/lighting/video links are typed the same way).
const DOMAIN_SIGNAL = { audio: 'audio', lighting: 'dmx', video: 'video', power: 'power' };

const listDevices = computed(() => graph.devices);

const objectLabel = (object) =>
  object.labelKey ? t(object.labelKey, object.label || object.type) : object.label;

let fittedOnce = false;
// Why the venue could not be opened, for the banner; empty once it has loaded.
const loadError = ref('');

async function load() {
  let venueRes, outletRes, powerRes;
  try {
    [venueRes, outletRes, powerRes] = await Promise.all([
      api.get(`/venues/${venueId.value}`),
      api.get(`/venues/${venueId.value}/power-outlets`),
      api.get(`/venues/${venueId.value}/power-groups`),
    ]);
  } catch (err) {
    // The first load failing used to leave a blank page. Then the banner explains it; a later reload
    // (a reconnect, an undo) keeps what is on screen and says so in a toast.
    const message =
      err?.response?.status === 404 ? t('venues.notFound') : apiErrorText(err, t('common.unexpectedError'));
    if (venue.value) $q.notify({ type: 'negative', message });
    else loadError.value = message;
    return;
  }
  loadError.value = '';
  venue.value = venueRes.data;
  outlets.value = (outletRes.data || []).filter((o) => o.x_cm != null && o.y_cm != null);
  powerOutlets.value = outletRes.data || [];
  powerGroups.value = powerRes.data || [];
  // Scope the graph store to this venue so every incremental graph call (devices, edges, rigging,
  // power) routes to /venues/{venueId}/graph and edits commit straight to the venue's rig.
  await graph.fetchGraph(venueId.value, 'venue');
  // Refresh NetBox integration state so the "Sync base rig to NetBox" button shows
  // only when the integration is configured (mirrors how job views gate it).
  try {
    await netbox.loadIntegration();
  } catch {
    /* netbox state stays default (disabled) if the request fails */
  }
  // Open the venue realtime room so NetBox IP-assignment / conflict events update the
  // selected device live, matching the job workspace's behaviour.
  venueSocket.connect();
  // @saved (a ceiling just set) and a fresh load both need the mode overlay recomputed.
  await loadPressure();
  // fit once, on the first load; later reloads keep the zoom the user has
  if (!fittedOnce) {
    fittedOnce = true;
    await nextTick();
    fitCanvas();
  }
}

// An outlet dragged on the map is saved on the venue (stage-relative cm, like the job workspace).
// The canvas already moved the marker, so the local copy follows at once; a failed save puts the
// stored position back instead of leaving a spot on screen that was never saved.
async function moveOutlet({ id, x, y }) {
  const moved = (list) => list.map((o) => (o.id === id ? { ...o, x_cm: x, y_cm: y } : o));
  outlets.value = moved(outlets.value);
  powerOutlets.value = moved(powerOutlets.value); // the open outlet inspector reads this list
  try {
    await api.patch(`/venues/${venueId.value}/power-outlets/${id}`, { x_cm: x, y_cm: y });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
    await reloadOutlets();
  }
}

// The power panel mutates the venue's circuits/outlets; refresh the canvas layer and the
// inlet/outlet assignment pickers to match.
async function reloadOutlets() {
  try {
    const [{ data: outletData }, { data: groupData }] = await Promise.all([
      api.get(`/venues/${venueId.value}/power-outlets`),
      api.get(`/venues/${venueId.value}/power-groups`),
    ]);
    outlets.value = (outletData || []).filter((o) => o.x_cm != null && o.y_cm != null);
    powerOutlets.value = outletData || [];
    powerGroups.value = groupData || [];
  } catch {
    /* leave the previous outlets in place */
  }
}

// Add a real piece of equipment from the shared catalog rather than a generic box. The catalog
// carries the domain, an icon/colour and true dimensions, so the rig shows correctly-sized,
// colour-coded gear just like the job workspace plot.
// Adding to the venue map: the graph store does not report errors, so say when an add failed (it
// used to do nothing visible).
async function venueCreate(devices) {
  try {
    await graph.createDevices(venueId.value, devices);
    return true;
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err, t('common.unexpectedError')) });
    return false;
  }
}

async function venueAddCatalog(item) {
  const centre = frame.value ? stageCentre(frame.value) : { x: 0, y: 0 };
  const added = await venueCreate([
    {
      domain: item.group || 'other',
      kind: item.type,
      name: objectLabel(item),
      canvas_x_cm: Math.round(centre.x + (Math.random() - 0.5) * 80),
      canvas_y_cm: Math.round(centre.y + (Math.random() - 0.5) * 80),
      attributes: {
        element_type: item.type,
        width_cm: item.w,
        depth_cm: item.h,
      },
    },
  ]);
  if (added) connectMode.value = false;
}

// A venue base rig stores its items as plain devices (no plot_element node), so a preset instance
// carries its id and overrides directly in attributes. Same preset definition as the job workspace.
const venueNextStackOrder = () =>
  Math.max(0, ...graph.devices.map((d) => Number(d.attributes?.stack_order) || 0)) + 1;

// Same icon auto-guess as the job workspace: a linked device's kind/name beats a generic type.
const venueDeviceHints = computed(() => {
  const byId = new Map(graph.devices.map((d) => [d.id, d]));
  const hints = {};
  for (const e of graph.edges) {
    if (e.signal !== 'link' || e.attributes?.role !== 'device') continue;
    const d = byId.get(e.dst_device_id);
    if (d) hints[e.src_device_id] = `${d.kind || ''} ${d.name || ''}`.trim();
  }
  return hints;
});

// The outlet preset creates a real venue outlet (power management), drawn on the map with the
// shared outlet icon, instead of a plot item.
const OUTLET_ICON = stagePlotIcon('outlet');

async function addVenueOutlet() {
  try {
    const centre = frame.value ? stageCentre(frame.value, 20) : { x: 0, y: 0 };
    const { data: outlet } = await api.post(`/venues/${venueId.value}/power-outlets`, {
      name: `${t('workspace.venueOutlet')} ${powerOutlets.value.length + 1}`,
      connector: 'schuko',
      x_cm: Math.round(centre.x),
      y_cm: Math.round(centre.y),
    });
    await reloadOutlets();
    showOutlets.value = true;
    $q.notify({ type: 'positive', message: t('workspace.outletAdded', { name: outlet.name }) });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function venueAddPreset(p) {
  if (p.id === OUTLET_PRESET_ID) return addVenueOutlet();
  const centre = frame.value ? stageCentre(frame.value, Math.max(p.w, p.h)) : { x: 0, y: 0 };
  const added = await venueCreate([
    {
      domain: 'other',
      kind: p.id,
      name: t(p.labelKey),
      canvas_x_cm: Math.round(centre.x + (Math.random() - 0.5) * 80),
      canvas_y_cm: Math.round(centre.y + (Math.random() - 0.5) * 80),
      canvas_rotation: p.rotation,
      attributes: {
        element_type: p.id,
        preset_id: p.id,
        width_cm: p.w,
        depth_cm: p.h,
        color: presetColor(p),
        directional: p.directional,
        scale: 1,
        stack_order: venueNextStackOrder(),
      },
    },
  ]);
  if (added) connectMode.value = false;
}

function zoomIn() {
  zoom.value = zoomInStep(zoom.value);
}
function zoomOut() {
  zoom.value = zoomOutStep(zoom.value);
}
// Fit the whole map (the venue plus the empty free-space border this editor keeps on every side) to
// the column the map really has. The inspector sits beside it, so the column is narrower than the
// page; fitting a fixed width left the walls cropped. While the zoom is still the one this chose, a
// new width (the window resized) refits it; a zoom the user picked is left alone.
let fittedZoom = null;
function fitCanvas() {
  if (!frame.value) return;
  const width = document.querySelector('[data-testid="workspace-canvas"]')?.clientWidth || 800;
  zoom.value = fitWidthZoom({ width: frame.value.width + 2 * FREE_SPACE_CM }, width, 4);
  fittedZoom = zoom.value;
}
watch(zoom, (value) => {
  if (value !== fittedZoom) fittedZoom = null;
});
function onCanvasResize() {
  if (fittedZoom !== null && frame.value) fitCanvas();
}

// Assign a base-rig device the power rating (watts) it draws, into the device's attributes so it
// drives the venue's server-side over-limit check just like a job device does.
function updateDeviceAttr(key, value) {
  if (!graph.selectedDeviceId) return;
  guarded(() =>
    graph.updateDevice(venueId.value, graph.selectedDeviceId, {
      attributes: { [key]: value },
    }),
  );
}

// The outlet/group a device is plugged into. Stored in attributes so the device-driven load
// (power_w) is attributed to the right supply element on the server.
const powerTarget = computed(() => {
  const device = graph.selectedDevice;
  if (!device) return null;
  return (
    device.attributes?.venue_outlet_id ||
    device.attributes?.venue_group_id ||
    null
  );
});

// Outlets and groups as a single picker so a device can hang from either a socket or a panel.
const powerTargets = computed(() => {
  const outletOpts = powerOutlets.value.map((o) => ({
    value: o.id,
    label: `${t('workspace.venueOutlet')}: ${o.name || o.connector || o.id.slice(0, 8)}`,
    type: 'outlet',
  }));
  const groupOpts = powerGroups.value.map((g) => ({
    value: g.id,
    label: `${t('workspace.venueGroup')}: ${g.name || g.id.slice(0, 8)}${g.kind === 'incoming' ? ' ⚡' : ''}`,
    type: 'group',
  }));
  return [...outletOpts, ...groupOpts];
});

// Setting the inlet clears the other side: a device is on an outlet OR a group, never both.
// Every edit here is saved straight away, so a failed one must say so: without this a move that
// the server refused stayed where it was dropped (and was gone after a reload) with no message. A
// revision conflict is not an error toast: the store keeps it in graph.conflict and the dialog above
// lets the user settle it.
async function guarded(action) {
  try {
    return await action();
  } catch (err) {
    if (!isRevisionConflict(err)) $q.notify({ type: 'negative', message: apiErrorText(err) });
    return undefined;
  }
}
// The user's own changes after a conflict are sent again; if that fails they are told why.
async function resolveConflict(resolution) {
  await guarded(() => graph.resolveConflict(resolution));
}

function setPowerTarget(targetId) {
  if (!graph.selectedDeviceId) return;
  const attributes = { ...(graph.selectedDevice.attributes || {}) };
  delete attributes.venue_outlet_id;
  delete attributes.venue_group_id;
  if (targetId) {
    const target = powerTargets.value.find((t) => t.value === targetId);
    if (target?.type === 'group') {
      attributes.venue_group_id = targetId;
    } else {
      attributes.venue_outlet_id = targetId;
    }
  }
  return guarded(() => graph.updateDevice(venueId.value, graph.selectedDeviceId, { attributes }));
}

// An outlet picked on the map opens its inspector in place of a device's (one selection at a time,
// like the job map). The outlet is read from the list the map draws, so a move or edit made by
// someone else (outlet.upsert) shows in the open inspector too.
const selectedOutletId = ref(null);
const selectedOutlet = computed(
  () => powerOutlets.value.find((o) => o.id === selectedOutletId.value) || null,
);
function selectOutlet(id) {
  selectedOutletId.value = id;
  graph.selectedDeviceId = null;
}
function onSelect(id) {
  graph.selectedDeviceId = id;
  if (id) selectedOutletId.value = null;
}
// `level` comes only when the drop took the item off its floor (WorkspaceCanvas.onDrop)
function onMove({ id, x, y, level }) {
  return guarded(() =>
    graph.updateDevice(venueId.value, id, {
      canvas_x_cm: x,
      canvas_y_cm: y,
      ...(level === undefined ? {} : { canvas_level: level }),
    }),
  );
}
function onConnect({ srcId, dstId }) {
  if (srcId === dstId) return;
  const src = graph.devices.find((d) => d.id === srcId);
  guarded(() =>
    graph.createEdge(venueId.value, {
      signal: DOMAIN_SIGNAL[src?.domain] || 'audio',
      src_device_id: srcId,
      src_port: '',
      dst_device_id: dstId,
      dst_port: '',
      channels: 1,
      phase: null,
    }),
  );
  connectMode.value = false;
}

// --- Audience area ---------------------------------------------------------------------------
// typed-in corner coordinates (see PolygonPointsDialog)
const audiencePointsOpen = ref(false);
function startAudience() {
  audienceDrawing.value = true;
  connectMode.value = false;
  drawingWay.value = false;
  audienceDraft.value = [];
}
function onAudiencePoint(point) {
  audienceDraft.value.push(point);
}
// Persist the drawn outline as the venue's audience polygon (venue coordinates, no stage offset).
// Returns whether it was saved. A failed save keeps the drawing on screen so the corners are not lost
// and the user can finish again, and it says why instead of staying silent.
async function saveAudience(polygon) {
  try {
    const { data } = await api.patch(`/venues/${venueId.value}`, { audience_polygon: polygon });
    venue.value = { ...venue.value, audience_polygon: data.audience_polygon ?? polygon };
    return true;
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
    return false;
  }
}
async function finishAudience() {
  if (audienceDraft.value.length < 3) return;
  if (!(await saveAudience(audienceDraft.value))) return;
  audienceDrawing.value = false;
  audienceDraft.value = [];
}
async function clearAudienceDraft() {
  if (venue.value?.audience_polygon?.length && !(await saveAudience([]))) return;
  audienceDraft.value = [];
  audienceDrawing.value = false;
}
function deleteSelected() {
  if (graph.selectedDeviceId) guarded(() => graph.deleteDevice(venueId.value, graph.selectedDeviceId));
}
// Copy the selected object next to the original (same rules as the job map: see
// duplicateDevicePayload) and select the copy. Goes through the venue-scoped batch create.
const duplicable = computed(() => !!graph.selectedDevice && !isVirtual(graph.selectedDevice));
async function duplicateSelected() {
  const device = graph.selectedDevice;
  if (!device || isVirtual(device)) return;
  try {
    const [created] = await graph.createDevices(venueId.value, [
      duplicateDevicePayload(device, t('workspace.duplicateName', { name: device.name })),
    ]);
    graph.selectedDeviceId = created.id;
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}
// Ctrl/Cmd+D, like the job map; ignored while typing in a field
function onDuplicateKey(event) {
  const field = ['INPUT', 'TEXTAREA', 'SELECT'].includes(event.target?.tagName) || event.target?.isContentEditable;
  if (event.code !== 'KeyD' || !(event.ctrlKey || event.metaKey) || field || !duplicable.value) return;
  event.preventDefault();
  duplicateSelected();
}
onMounted(() => window.addEventListener('keydown', onDuplicateKey));
onBeforeUnmount(() => window.removeEventListener('keydown', onDuplicateKey));
// Venues have no Stockwire integration, so requesting gear from Stockwire is unavailable here.
function requestBooking() {
  $q.notify({ type: 'info', message: t('venues.baseRig.noStockwire') });
}
function goBack() {
  router.push({ path: '/venues' });
}

// The hand tool pans the map by dragging; holding Space does the same until released. Dragging the
// empty background pans too (free-space canvas), so this is the explicit way, e.g. when the
// background is covered by an item.
const handTool = ref(false);
// phones only: shows the plot tools that are folded away to keep the plot large (see the toolbar)
// The plot toolbar (same layout as the job's stage plot): Select / Hand / Connect is one choice,
// and the Show menu lists the overlays; see WorkspaceCanvasMode.vue.
const compact = computed(() => $q.screen.lt.sm);
const pointerMode = computed({
  get: () => (connectMode.value ? 'connect' : handTool.value ? 'hand' : 'select'),
  set: (mode) => {
    connectMode.value = mode === 'connect';
    handTool.value = mode === 'hand';
  },
});
const pointerModes = computed(() => [
  {
    value: 'select',
    icon: 'near_me',
    label: compact.value ? undefined : t('workspace.toolSelect'),
    attrs: { 'data-testid': 'select-tool', 'aria-label': t('workspace.toolSelect') },
  },
  {
    value: 'hand',
    icon: 'pan_tool',
    label: compact.value ? undefined : t('workspace.handTool'),
    attrs: { 'data-testid': 'hand-tool', title: t('workspace.handToolHint'), 'aria-label': t('workspace.handTool') },
  },
  {
    value: 'connect',
    icon: 'cable',
    label: compact.value ? undefined : t('workspace.toolConnect'),
    disable: !auth.canEdit,
    attrs: { 'data-testid': 'connect-tool', title: t('workspace.toolConnectHint'), 'aria-label': t('workspace.toolConnect') },
  },
]);
const OVERLAY_GROUPS = [
  { key: 'plot', label: 'workspace.showMenuPlot' },
  { key: 'sight', label: 'workspace.showMenuSight' },
];
const OVERLAYS = [
  { key: 'cables', group: 'plot', label: 'workspace.layerCables', testid: 'layer-cables', flag: showCables },
  { key: 'outlets', group: 'plot', label: 'workspace.layerOutlets', testid: 'layer-outlets', flag: showOutlets },
  { key: 'audience', group: 'plot', label: 'workspace.layerAudience', testid: 'layer-audience', flag: showAudience },
  { key: 'coverage', group: 'sight', label: 'workspace.layerSpeakerCoverage', testid: 'layer-coverage', flag: showCoverage },
  { key: 'modes', group: 'sight', label: 'workspace.layerModes', testid: 'layer-modes', flag: showModes },
];
const activeOverlays = computed(() => OVERLAYS.filter((o) => o.flag.value));
const spaceHeld = ref(false);
const typing = (event) =>
  ['INPUT', 'TEXTAREA', 'SELECT'].includes(event.target?.tagName) || event.target?.isContentEditable;
function onKey(event) {
  if (event.code !== 'Space') return;
  // Releasing Space must always clear the hand, even if focus moved into a field or the mode
  // changed while it was held; otherwise the pan sticks on (or the next press is eaten).
  if (event.type === 'keyup') {
    // still swallow the release of a Space we claimed: on a focused button it would click it
    if (spaceHeld.value) event.preventDefault();
    spaceHeld.value = false;
    return;
  }
  if (typing(event) || graph.mode !== 'canvas') return;
  event.preventDefault();
  spaceHeld.value = true;
}
// A keyup never arrives if the window loses focus while Space is held (alt-tab, devtools).
const releaseSpace = () => {
  spaceHeld.value = false;
};
onMounted(() => {
  // capture phase: Quasar buttons stop Space from bubbling when one has focus
  window.addEventListener('keydown', onKey, true);
  window.addEventListener('keyup', onKey, true);
  window.addEventListener('blur', releaseSpace);
});
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey, true);
  window.removeEventListener('keyup', onKey, true);
  window.removeEventListener('blur', releaseSpace);
});
onMounted(load);
</script>
