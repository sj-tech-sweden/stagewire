<template>
  <q-page
    padding
    class="column"
  >
    <ConflictDialog
      :conflict="graph.conflict"
      @resolve="resolveConflict"
      @discard="graph.clearConflict()"
    />
    <AcousticsDialog
      v-model="acousticsOpen"
      v-model:ear-cm="earCm"
      v-model:min-spl="minSpl"
      scope="venues"
      :scope-id="venueId"
      :ceiling-cm="Number(venue?.ceiling_height_cm) || 0"
      :coverage="coverage"
      :plot-key="acousticsPlotKey"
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
      <div class="col">
        <div class="text-h6">
          {{ venue ? venue.name : '' }}
        </div>
        <div class="text-caption">
          {{ t('venues.baseRig.title') }}
        </div>
      </div>
      <HistoryControls
        kind="venue"
        :scope-id="venueId"
        @restored="load"
      />
      <q-btn-dropdown
        flat
        no-caps
        icon="file_upload"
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
        <div
          class="row q-gutter-sm q-mb-sm items-center wrap canvas-toolbar"
        >
          <q-btn
            dense
            no-caps
            icon="cable"
            :color="connectMode ? 'primary' : undefined"
            :label="t('workspace.connectTool')"
            @click="connectMode = !connectMode"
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
            no-caps
            icon="pan_tool"
            :color="handTool ? 'primary' : undefined"
            :label="t('workspace.handTool')"
            data-testid="hand-tool"
            @click="handTool = !handTool"
          >
            <q-tooltip>{{ t('workspace.handToolHint') }}</q-tooltip>
          </q-btn>
          <q-btn
            dense
            icon="fit_screen"
            aria-label="fit"
            @click="fitCanvas"
          />
          <q-btn
            dense
            no-caps
            icon="aspect_ratio"
            :label="t('workspace.gearSize')"
          >
            <q-menu>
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
            </q-menu>
          </q-btn>
          <q-separator
            vertical
            class="q-mx-xs"
          />
          <q-btn-dropdown
            dense
            no-caps
            icon="speaker"
            :label="t('workspace.addGearElement')"
          >
            <q-list>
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
                  v-close-popup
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
          </q-btn-dropdown>
          <q-btn-dropdown
            dense
            no-caps
            icon="category"
            :label="t('workspace.addObject')"
            data-testid="add-object"
          >
            <q-list style="max-height: 60vh">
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
                  v-close-popup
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
                v-close-popup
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
          </q-btn-dropdown>
          <q-separator
            vertical
            class="q-mx-xs"
          />
          <q-btn
            dense
            no-caps
            :color="showOutlets ? 'primary' : undefined"
            @click="showOutlets = !showOutlets"
          >
            <StagePlotIcon
              :path="OUTLET_ICON"
              :size="18"
              class="q-mr-xs"
            />
            {{ t('workspace.layerOutlets') }}
          </q-btn>
          <q-btn
            dense
            no-caps
            icon="groups"
            :color="showAudience ? 'primary' : undefined"
            :label="t('workspace.layerAudience')"
            @click="showAudience = !showAudience"
          />
          <q-btn
            dense
            no-caps
            icon="surround_sound"
            :color="showCoverage ? 'primary' : undefined"
            :label="t('workspace.layerSpeakerCoverage')"
            data-testid="layer-coverage"
            @click="showCoverage = !showCoverage"
          />
          <q-chip
            v-if="showCoverage && coverage?.speaker_count"
            dense
            square
            data-testid="coverage-stats"
          >
            {{ t('acoustics.chip', { avg: coverage.avg_db, pct: coverage.covered_pct, target: minSpl }) }}
          </q-chip>
          <q-btn
            dense
            no-caps
            icon="graphic_eq"
            :color="showModes ? 'primary' : undefined"
            :label="t('workspace.layerModes')"
            data-testid="layer-modes"
            @click="showModes = !showModes"
          />
          <q-chip
            v-if="showModes && activeMode"
            dense
            square
            data-testid="mode-stats"
          >
            {{ t('acoustics.modeOverlayChip', { mode: activeMode.replaceAll(',', ', ') }) }}
          </q-chip>
          <q-btn
            dense
            no-caps
            icon="tune"
            :label="t('acoustics.open')"
            data-testid="open-acoustics"
            @click="acousticsOpen = true"
          />
          <q-btn
            dense
            no-caps
            icon="cable"
            :color="showCables ? 'primary' : undefined"
            :label="t('workspace.layerCables')"
            @click="showCables = !showCables"
          />
          <q-btn
            dense
            no-caps
            icon="timeline"
            :color="drawingWay ? 'primary' : undefined"
            :label="t('cables.drawWay')"
            @click="drawingWay ? cancelDrawWay() : startDrawWay()"
          />
          <q-btn
            dense
            no-caps
            icon="edit"
            :color="audienceDrawing ? 'primary' : undefined"
            :label="t('stagePlot.audienceDraw')"
            @click="startAudience"
          />
          <q-btn
            dense
            no-caps
            icon="pin_drop"
            :label="t('stagePlot.audienceEditPoints')"
            data-testid="audience-edit-points"
            @click="audiencePointsOpen = true"
          />
          <template v-if="audienceDrawing">
            <q-btn
              dense
              no-caps
              icon="check"
              color="positive"
              :label="t('stagePlot.audienceFinish')"
              :disable="audienceDraft.length < 3"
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
            dense
            outline
            icon="content_copy"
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
          <q-card-section v-else-if="graph.selectedDevice">
            <div class="text-subtitle2">
              {{ t('venues.baseRig.name') }}
            </div>
            <q-input
              dense
              :model-value="graph.selectedDevice.name"
              @update:model-value="(v) => graph.updateDevice(venueId, graph.selectedDeviceId, { name: v })"
            />
            <div class="text-caption q-mt-sm text-grey-7">
              {{ graph.selectedDevice.domain }} / {{ graph.selectedDevice.kind || '—' }}
            </div>
            <!-- Preset instance overrides. Venue items are plain device nodes, so they need their
                 own editor: DeviceInspector's preset block is gated on plot_element nodes. -->
            <template v-if="selectedDeviceAttrs.element_type">
              <q-select
                dense
                outlined
                emit-value
                map-options
                class="q-mt-sm"
                :label="t('stagePlot.presets.preset')"
                :model-value="venuePresetId"
                :options="venuePresetOptions"
                data-testid="device-preset"
                @update:model-value="venueSetPreset"
              />
              <div class="row items-center q-gutter-xs q-mt-sm">
                <input
                  type="color"
                  :value="venueColor"
                  :aria-label="t('stagePlot.presets.color')"
                  data-testid="device-color-picker"
                  @change="(e) => updateDeviceAttr('color', e.target.value)"
                >
                <q-input
                  dense
                  type="number"
                  class="col"
                  min="0.2"
                  max="5"
                  step="0.1"
                  :label="t('stagePlot.presets.scale')"
                  :model-value="selectedDeviceAttrs.scale ?? 1"
                  data-testid="device-scale"
                  @update:model-value="venueSetScale"
                />
              </div>
            </template>
            <div class="row q-gutter-xs q-mt-sm">
              <CalcInput
                class="col"
                :label="t('workspace.positionX')"
                :model-value="graph.selectedDevice.canvas_x_cm"
                data-testid="device-pos-x"
                @update:model-value="(v) => moveSelected('canvas_x_cm', v)"
              />
              <CalcInput
                class="col"
                :label="t('workspace.positionY')"
                :model-value="graph.selectedDevice.canvas_y_cm"
                data-testid="device-pos-y"
                @update:model-value="(v) => moveSelected('canvas_y_cm', v)"
              />
            </div>
            <div class="row q-gutter-xs q-mt-sm">
              <CalcInput
                class="col"
                :label="t('workspace.plotWidth')"
                :model-value="graph.selectedDevice.attributes?.width_cm"
                @update:model-value="(v) => updateDeviceSize('width_cm', v)"
              />
              <CalcInput
                class="col"
                :label="t('workspace.plotHeight')"
                :model-value="graph.selectedDevice.attributes?.height_cm"
                @update:model-value="(v) => updateDeviceSize('height_cm', v)"
              />
            </div>
            <RotationControl
              class="q-mt-sm"
              :rotation="Number(graph.selectedDevice.canvas_rotation) || 0"
              testid-prefix="device"
              @set="(v) => moveSelected('canvas_rotation', v)"
            />
            <div class="row items-center q-gutter-xs q-mt-sm">
              <q-input
                dense
                type="number"
                class="col"
                :label="t('stagePlot.presets.stackOrder')"
                :model-value="selectedDeviceAttrs.stack_order ?? 0"
                data-testid="device-stack-order"
                @update:model-value="(v) => updateDeviceAttr('stack_order', Number(v) || 0)"
              />
              <q-btn
                dense
                no-caps
                icon="flip_to_front"
                :label="t('stagePlot.presets.bringToFront')"
                data-testid="device-bring-to-front"
                @click="venueBringToFront"
              />
              <q-btn
                dense
                no-caps
                icon="flip_to_back"
                :label="t('stagePlot.presets.sendToBack')"
                data-testid="device-send-to-back"
                @click="venueSendToBack"
              />
            </div>
            <q-input
              dense
              type="number"
              class="q-mt-sm"
              :label="t('workspace.powerWatts')"
              :model-value="graph.selectedDevice.attributes?.power_w"
              @update:model-value="(v) => updateDeviceAttr('power_w', v === '' ? null : Number(v))"
            />
            <q-select
              dense
              clearable
              emit-value
              map-options
              class="q-mt-sm"
              :label="t('workspace.devicePowerConnection')"
              :options="powerTargets"
              :model-value="powerTarget"
              @update:model-value="setPowerTarget"
            />
            <!-- NetBox panel: status chip, link-out, conflict banner and the VLAN →
                 subnet → IP picker, mirroring the job inspector's NetBox block. A venue
                 base-rig device is edited through graph.updateDevice, so persistence goes
                 through netboxSave rather than the job inspector's save(). -->
            <template v-if="netbox.isEnabled">
              <q-separator class="q-my-sm" />
              <div class="text-caption text-grey-7 q-mb-xs">
                {{ t('workspace.network.netboxTitle') }}
              </div>
              <div class="row q-gutter-xs items-center q-mb-xs">
                <q-chip
                  v-if="selectedDeviceAttrs.netbox_sync_status"
                  :color="netboxStatusColor"
                  text-color="white"
                  dense
                >
                  {{ t(`workspace.network.netboxStatus.${selectedDeviceAttrs.netbox_sync_status}`) }}
                </q-chip>
                <q-btn
                  v-if="selectedDeviceAttrs.netbox_url"
                  dense
                  flat
                  no-caps
                  icon="open_in_new"
                  color="primary"
                  :label="t('workspace.network.netboxOpen')"
                  :href="selectedDeviceAttrs.netbox_url"
                  target="_blank"
                  rel="noopener"
                />
              </div>
              <q-banner
                v-if="selectedDeviceAttrs.netbox_sync_status === 'conflict'"
                dense
                rounded
                class="bg-negative text-white q-mb-sm"
              >
                <template #avatar>
                  <q-icon name="warning" />
                </template>
                {{ t('workspace.network.netboxConflict') }}
              </q-banner>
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
                :model-value="selectedDeviceAttrs.network_prefix || ''"
                dense
                outlined
                placeholder="10.0.0.0/24"
                :label="t('workspace.network.netboxPrefix')"
                data-testid="network-netbox-prefix"
                @change="(v) => netboxSave({ network_prefix: v || null })"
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
            <q-btn
              class="q-mt-sm"
              dense
              flat
              color="negative"
              icon="delete"
              :label="t('venues.baseRig.deleteSelected')"
              @click="deleteSelected"
            />
          </q-card-section>
          <q-card-section v-else>
            <div class="text-grey-7">
              {{ t('venues.baseRig.noDevices') }}
            </div>
          </q-card-section>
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
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { notifySpecsFill } from '@/utils/stockwireSpecs';
import { duplicateDevicePayload, isVirtual } from '@/utils/workspace';
import { applyOutletEvent, frameFromVenue, stageCentre } from '@/utils/plotFrame';
import { GEAR_ELEMENTS, OBJECT_TYPES } from '@/utils/plotObjects';
import { buildCableRowsFromGraph, isCableEdge } from '@/utils/graphLegacy';
import { emptyCablePlan } from '@/utils/cables';
import { buildLevelCanvas, buildPressureCanvas } from '@/utils/acoustics';
import { useGraphStore } from '@/stores/graph';
import { useHistoryStore } from '@/stores/history';
import { useNetboxStore } from '@/stores/netbox';
import { useVenueSocket } from '@/composables/useVenueSocket';
import HistoryControls from '@/components/HistoryControls.vue';
import WorkspaceCanvas from '@/components/WorkspaceCanvas.vue';
import CalcInput from '@/components/CalcInput.vue';
import AcousticsDialog from '@/components/AcousticsDialog.vue';
import RotationControl from '@/components/RotationControl.vue';
import StagePlotIcon from '@/components/StagePlotIcon.vue';
import { stagePlotIcon } from '@/utils/stagePlotIcons';
import {
  OUTLET_PRESET_ID,
  PRESET_CATEGORIES,
  STAGE_PLOT_PRESETS,
  presetById,
  presetColor,
  addablePresetsByCategory,
  presetsByCategory,
  resolveStagePlotItem,
} from '@/utils/stagePlotPresets';
import { objectColor } from '@/utils/plotObjects';
import ConflictDialog from '@/components/ConflictDialog.vue';
import OutletInspector from '@/components/OutletInspector.vue';
import { isRevisionConflict } from '@/utils/graph';
import PolygonPointsDialog from '@/components/PolygonPointsDialog.vue';
import ChannelListEditor from '@/components/ChannelListEditor.vue';
import MultiDomainPatchDrawer from '@/components/MultiDomainPatchDrawer.vue';
import RiggingEditor from '@/components/RiggingEditor.vue';
import FixtureLibraryDialog from '@/components/FixtureLibraryDialog.vue';
import ReportGenerationDialog from '@/components/ReportGenerationDialog.vue';
import LightsEditor from '@/components/LightsEditor.vue';
import VideoEditor from '@/components/VideoEditor.vue';
import DeviceEditor from '@/components/DeviceEditor.vue';
import WorkspaceTable from '@/components/WorkspaceTable.vue';
import CableRoutingPanel from '@/components/CableRoutingPanel.vue';
const $q = useQuasar();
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

// --- Per-device NetBox panel (venue parity with the job inspector) ----------------------------
// Mirrors DeviceInspector's NetBox block: status chip, link-out, conflict banner and the
// VLAN → subnet → IP picker. A venue base-rig device is edited through graph.updateDevice
// (scope-aware) instead of the job inspector's save(), so the persistence call differs only
// in which store action commits the attribute patch.
const readonly = false;
const selectedDeviceAttrs = computed(() => graph.selectedDevice?.attributes || {});
const netboxQuerying = ref(false);
const netboxAssigning = ref(false);
const netboxSelectedIp = ref(null);
const selectedVlanId = ref(null);
const selectedPrefixId = ref(null);
const netboxVlansLoading = ref(false);
const netboxPrefixesLoading = ref(false);

// A venue rig is edited by admins, so the panel is always interactive here (no read-only mode).
const netboxStatusColor = computed(() => {
  const s = selectedDeviceAttrs.value.netbox_sync_status;
  return { ok: 'positive', conflict: 'negative', error: 'negative', pending: 'warning' }[s] || 'grey';
});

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

async function netboxSave(attrPatch) {
  if (!graph.selectedDeviceId) return;
  await graph.updateDevice(venueId.value, graph.selectedDeviceId, {
    attributes: { ...(graph.selectedDevice?.attributes || {}), ...attrPatch },
  });
}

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
  // Persist the chosen subnet as the device's NetBox prefix, then draw available IPs from it.
  await netboxSave({ network_prefix: opt.prefix });
  await queryNetboxIps(opt.prefix);
}

async function queryNetboxIps(prefixOverride) {
  const prefix = prefixOverride || selectedDeviceAttrs.value.network_prefix;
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
  if (!netboxSelectedIp.value || !graph.selectedDevice) return;
  netboxAssigning.value = true;
  try {
    const res = await netbox.assignIp({
      device_id: graph.selectedDevice.id,
      prefix: selectedDeviceAttrs.value.network_prefix || undefined,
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
const venueSocket = useVenueSocket(venueId.value, (event) => {
  if (event.type === 'history.restore') load(); // an undo / restore changed many rows: reload
  else if (event.type === 'venue.update') {
    // another client changed the venue itself (size, stage, audience, cable plan); also our own save
    const { cable_plan: plan, ...rest } = event.payload || {};
    venue.value = { ...venue.value, ...rest, ...(planSaves > 0 ? {} : { cable_plan: plan }) };
  } else if (event.type === 'outlet.upsert' || event.type === 'outlet.delete') {
    // another client placed, moved or removed an outlet (also our own move, echoed back)
    outlets.value = applyOutletEvent(outlets.value, event, true);
    powerOutlets.value = applyOutletEvent(powerOutlets.value, event);
  } else graph.applyRealtimeEvent(event);
  // other people's writes change what can be undone: keep the undo / redo state current
  if (/^(graph\.|venue\.|history\.)/.test(event.type || '')) history.scheduleRefresh(800);
});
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
    coverage.value = (await api.get(`/venues/${venueId.value}/coverage-level`, { params: { cell_cm: 50 } })).data;
  } catch (err) {
    $q.notify({ type: 'warning', message: `${t('workspace.coverageFailed')}: ${apiErrorText(err)}` });
  }
}
async function loadPressure() {
  // Modes need a venue size and a ceiling; without them there is nothing to paint (no 422 spam).
  if (!showModes.value || !frame.value?.hasVenue || !(Number(venue.value?.ceiling_height_cm) > 0)) {
    pressure.value = null;
    activeMode.value = '';
    return;
  }
  try {
    let mode = pressureMode.value;
    if (!mode) {
      const modes = (await api.get(`/venues/${venueId.value}/room-modes`, { params: { max_hz: 200 } })).data;
      mode = (modes.modes || [])[0]?.index?.join(',') || '';
    }
    activeMode.value = mode;
    if (!mode) {
      pressure.value = null;
      return;
    }
    pressure.value = (
      await api.get(`/venues/${venueId.value}/room-modes/pressure`, {
        params: { mode, cell_cm: 50, ear_cm: earCm.value },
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
      venue.value?.audience_polygon,
      venue.value?.target_spl_db,
      venue.value?.listening_height_cm,
    ]),
    graph.devices
      .filter((d) => d.canvas_x_cm != null)
      .map((d) => [d.id, d.canvas_x_cm, d.canvas_y_cm, d.canvas_rotation, d.revision].join(':'))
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
    .map((d) => [d.id, d.canvas_x_cm, d.canvas_y_cm, d.attributes?.mount_height_cm].join(':'))
    .join('|'),
);

const gearGroups = ['audio', 'video', 'lighting'];

// The signal a new canvas connection carries, derived from the source device's domain (matches the
// job workspace so power/audio/lighting/video links are typed the same way).
const DOMAIN_SIGNAL = { audio: 'audio', lighting: 'dmx', video: 'video', power: 'power' };

const listDevices = computed(() => graph.devices);

const objectLabel = (object) =>
  object.labelKey ? t(object.labelKey, object.label || object.type) : object.label;

async function load() {
  const [venueRes, outletRes, powerRes] = await Promise.all([
    api.get(`/venues/${venueId.value}`),
    api.get(`/venues/${venueId.value}/power-outlets`),
    api.get(`/venues/${venueId.value}/power-groups`),
  ]);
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
async function venueAddCatalog(item) {
  const centre = frame.value ? stageCentre(frame.value) : { x: 0, y: 0 };
  await graph.createDevices(venueId.value, [
    {
      domain: item.group || 'other',
      kind: item.type,
      name: objectLabel(item),
      canvas_x_cm: Math.round(centre.x + (Math.random() - 0.5) * 80),
      canvas_y_cm: Math.round(centre.y + (Math.random() - 0.5) * 80),
      attributes: {
        element_type: item.type,
        width_cm: item.w,
        height_cm: item.h,
      },
    },
  ]);
  connectMode.value = false;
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
  await graph.createDevices(venueId.value, [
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
        height_cm: p.h,
        color: presetColor(p),
        directional: p.directional,
        scale: 1,
        stack_order: venueNextStackOrder(),
      },
    },
  ]);
  connectMode.value = false;
}

function zoomIn() {
  zoom.value = Math.min(2, zoom.value * 1.2);
}
function zoomOut() {
  zoom.value = Math.max(0.05, zoom.value / 1.2);
}
function fitCanvas() {
  if (!frame.value) return;
  zoom.value = Math.min(2, Math.max(0.05, 700 / Math.max(1, frame.value.width)));
}

// Per-device dimensions can be overridden precisely (e.g. an unusual box) without losing the
// catalog colour/type carried in the rest of the attributes object.
// Typed-in position (stage-relative cm), the same fields a drag writes.
function moveSelected(key, value) {
  if (!graph.selectedDeviceId || value === '' || !Number.isFinite(Number(value))) return;
  guarded(() => graph.updateDevice(venueId.value, graph.selectedDeviceId, { [key]: Math.round(Number(value)) }));
}

function updateDeviceSize(key, value) {
  if (!graph.selectedDeviceId) return;
  guarded(() =>
    graph.updateDevice(venueId.value, graph.selectedDeviceId, {
      attributes: { [key]: Number(value) || 0 },
    }),
  );
}

// Per-item preset overrides for the venue's own inline inspector (job items use DeviceInspector).
const venuePresetId = computed(() => {
  const explicit = presetById(selectedDeviceAttrs.value.preset_id);
  if (explicit) return explicit.id;
  return resolveStagePlotItem(graph.selectedDevice).presetId;
});
const venuePresetOptions = PRESET_CATEGORIES.flatMap((c) =>
  STAGE_PLOT_PRESETS.filter((p) => p.category === c.id).map((p) => ({
    value: p.id,
    label: `${t(c.labelKey)} · ${t(p.labelKey)}`,
  })),
);
const venueColor = computed(() => {
  const raw = selectedDeviceAttrs.value.color || '';
  if (/^#[0-9a-fA-F]{6}$/.test(raw)) return raw;
  // mirror the canvas colour for legacy items instead of showing a guessed preset's accent
  const resolved = resolveStagePlotItem(
    graph.selectedDevice,
    objectColor(graph.selectedDevice) || '#455A64',
  ).color;
  return /^#[0-9a-fA-F]{6}$/.test(resolved) ? resolved : presetColor(presetById(venuePresetId.value));
});
function venueSetPreset(id) {
  const p = presetById(id);
  if (!p) return;
  guarded(() =>
    graph.updateDevice(venueId.value, graph.selectedDeviceId, {
      attributes: {
        preset_id: id,
        color: presetColor(p),
        directional: p.directional,
        width_cm: p.w,
        height_cm: p.h,
        scale: 1,
      },
    }),
  );
}
function venueSetScale(value) {
  const attrs = selectedDeviceAttrs.value;
  const p = presetById(venuePresetId.value);
  const scale = Math.min(5, Math.max(0.2, Number(value) || 1));
  // Keep the item's own proportions: undo the current scale before applying the new one.
  const from = Number(attrs.scale) || 1;
  const baseW = (Number(attrs.width_cm) || p?.w || 60) / from;
  const baseH = (Number(attrs.height_cm) || p?.h || 60) / from;
  guarded(() =>
    graph.updateDevice(venueId.value, graph.selectedDeviceId, {
      attributes: { scale, width_cm: baseW * scale, height_cm: baseH * scale },
    }),
  );
}

// Visual stacking: raise or lower the selected item so a laptop can be shown "on" a desk. The
// order lives on the item only; positions stay independent (issue #241).
const venueStackValues = () => graph.devices.map((d) => Number(d.attributes?.stack_order) || 0);
function venueBringToFront() {
  updateDeviceAttr('stack_order', Math.max(0, ...venueStackValues()) + 1);
}
function venueSendToBack() {
  updateDeviceAttr('stack_order', Math.min(0, ...venueStackValues()) - 1);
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
function onMove({ id, x, y }) {
  return guarded(() => graph.updateDevice(venueId.value, id, { canvas_x_cm: x, canvas_y_cm: y }));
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
