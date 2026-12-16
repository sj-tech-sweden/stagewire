<template>
  <q-page padding>
    <PlaceItemDialog
      v-model="placeAsk.open"
      :root="`/jobs/${jobId}`"
      :item-type="placeAsk.itemType"
      :item-name="placeAsk.itemName"
      :initial-variant="placeAsk.variant"
      :initial-list-id="placeAsk.listId"
      :lists="channelListOptions"
      @confirm="placeAnswered"
      @cancel="placeAnswered(null)"
    />
    <RipplePatchDialog
      v-if="placedPatch"
      v-model="placedPatchOpen"
      :root="`/jobs/${jobId}`"
      :list-id="placedPatch.list.id"
      kind="channel"
      :template="placedPatch.template"
      :rows="placedPatch.rows"
      :row-ids="placedPatch.rowIds"
      @done="graph.fetchGraph(jobId)"
    />
    <AcousticsDialog
      v-model="acousticsOpen"
      v-model:ear-cm="plotFrame.earCm.value"
      v-model:min-spl="plotFrame.minSpl.value"
      v-model:reflections="plotFrame.reflections.value"
      scope="jobs"
      :scope-id="jobId"
      :ceiling-cm="Number(plotFrame.job.value?.venue_ceiling_height_cm) || 0"
      :coverage="plotFrame.coverage.value"
      :plot-key="acousticsPlotKey"
      :surfaces="plotSurfaces"
      :modes-version="modesVersion"
      :level="plotFrame.level.value"
      :level-name="levelLabel(plotFrame.level.value)"
      @saved="plotFrame.load()"
      @select-mode="plotFrame.selectMode"
    />
    <Viewer3DDialog
      v-if="viewer3dOpen"
      v-model="viewer3dOpen"
      :has-walls="job?.venue_has_walls !== false"
      :views="viewer3dViews"
      :save-device="saveFrom3d"
      :surfaces="plotSurfaces"
      :devices="graph.devices"
      :frame="plotFrame.frame.value"
      :device-scale="deviceScale"
    />
    <ReportGenerationDialog
      v-model="reportDialog"
      :job-id="jobId"
    />
    <StageboxLabelsDialog
      v-model="labelsDialog"
      :job-id="jobId"
    />
    <JobDetailsDialog
      v-model="jobDialog"
      :job-id="jobId"
      :job="job"
      @saved="reloadJob"
    />
    <!-- Asked when the linked rental job's venue is not linked to a Stagewire venue yet (#293) -->
    <StockwireVenueQuestion
      v-model="venueQuestionOpen"
      :question="venueQuestion"
      @answered="(res) => onJobChanged(res)"
    />
    <StockwireAvailabilityPanel
      v-if="stockwireStore.isEnabled"
      v-model="availabilityOpen"
      :job-id="jobId"
      :job="job"
    />
    <PolygonPointsDialog
      v-model="audiencePointsOpen"
      :title="t('stagePlot.audienceEditPoints')"
      :polygon="plotFrame.frame.value?.audience || []"
      @save="saveAudience"
    />
    <StageVenueDialog
      v-model="stageVenueOpen"
      :job-id="jobId"
      :frame="plotFrame.frame.value"
      @saved="stageVenueSaved"
      @error="(err) => $q.notify({ type: 'negative', message: errorText(err) })"
    />
    <ConflictDialog
      :conflict="graph.conflict"
      @resolve="resolveConflict"
      @discard="graph.clearConflict()"
    />

    <q-banner
      v-if="job?.stockwire_job_id && job?.stockwire_status === 'cancelled'"
      dense
      rounded
      class="bg-negative text-white q-mb-sm"
      data-testid="stockwire-cancelled"
    >
      <template #avatar>
        <q-icon name="event_busy" />
      </template>
      {{ t('stockwire.cancelled') }}
    </q-banner>
    <!-- data-live: the job socket's state (connecting / open / closed). "open" means the server has
         put this page in the job's room, so a test waits for it before another client writes. -->
    <div
      class="job-header row items-center q-mb-md"
      :class="{ 'job-header--stacked': $q.screen.lt.lg }"
      :data-live="live.state.value"
      data-testid="job-header"
    >
      <q-btn
        flat
        round
        icon="arrow_back"
        :aria-label="t('workspace.back')"
        @click="router.push('/')"
      />
      <div class="job-header__title">
        <!-- The job's name is the title (it used to be the word "Workspace", with the name below);
             venue and date stay in the line under it. Long names ellipsize instead of widening the
             header on a phone. -->
        <div
          class="text-h6 ellipsis"
          data-testid="job-header-title"
        >
          {{ job?.title || t('workspace.title') }}
        </div>
        <div
          v-if="job"
          class="row items-center q-gutter-xs text-subtitle2 text-grey-7"
          data-testid="job-summary"
        >
          <span v-if="job.venue_name">{{ job.venue_name }}</span>
          <span v-if="job.venue_name && job.event_date">·</span>
          <span v-if="job.event_date">{{ formatEventDate(job.event_date) }}</span>
          <span
            v-if="job.company_name"
            data-testid="job-summary-company"
          >· {{ job.company_name }}</span>
          <q-chip
            v-if="stockwireStore.isEnabled"
            dense
            square
            :color="job.stockwire_job_id ? 'positive' : 'grey-7'"
            text-color="white"
            icon="link"
          >
            {{ job.stockwire_job_id ? t('stockwire.linkedAs', { id: job.stockwire_job_id }) : t('stockwire.notLinked') }}
          </q-chip>
        </div>
      </div>
      <div
        class="job-header__actions row items-center"
        data-testid="job-header-actions"
      >
        <LiveStatusChip :state="live.state.value" />
        <!-- undo/redo rewrites the job: hidden for a view-only account -->
        <HistoryControls
          v-if="auth.canEdit"
          kind="job"
          :scope-id="jobId"
          @restored="onHistoryRestore"
        />
        <q-btn
          flat
          no-caps
          icon="event_note"
          :label="$q.screen.lt.sm ? undefined : t('workspace.jobDetails')"
          :aria-label="t('workspace.jobDetails')"
          data-testid="open-job-details"
          @click="jobDialog = true"
        />
        <q-btn
          flat
          no-caps
          icon="tv"
          :label="$q.screen.lt.sm ? undefined : t('display.manage.title')"
          :aria-label="t('display.manage.title')"
          data-testid="open-displays"
          @click="router.push(`/jobs/${jobId}/displays`)"
        />
        <template v-if="!$q.screen.lt.sm">
          <q-btn
            v-if="job?.stockwire_job_id && stockwireStore.isEnabled"
            flat
            no-caps
            icon="open_in_new"
            :label="t('stockwire.openInStockwire')"
            data-testid="open-in-stockwire"
            @click="openInStockwire"
          />
          <q-btn
            v-if="stockwireStore.isEnabled"
            color="primary"
            no-caps
            icon="inventory_2"
            :label="t('workspace.catalog')"
            data-testid="open-catalog"
            @click="catalogOpen = true"
          />
          <q-btn
            v-if="stockwireStore.isEnabled"
            flat
            no-caps
            icon="inventory"
            :label="t('stockwire.availabilityTitle')"
            data-testid="open-availability"
            @click="availabilityOpen = true"
          />
          <q-btn-dropdown
            flat
            no-caps
            icon="file_upload"
            data-edit
            :label="t('workspace.import')"
            data-testid="import-menu"
          >
            <q-list>
              <q-item
                v-close-popup
                clickable
                data-testid="import-fixtures-file"
                @click="importInput.click()"
              >
                <q-item-section>
                  <q-item-label>{{ t('workspace.importFixtures') }}</q-item-label>
                  <q-item-label caption>
                    CSV, MVR
                  </q-item-label>
                </q-item-section>
              </q-item>
              <q-item
                v-close-popup
                clickable
                data-testid="import-wwb"
                @click="startWwbImport"
              >
                <q-item-section>
                  <q-item-label>{{ t('channels.importWirelessWorkbench') }}</q-item-label>
                  <q-item-label caption>
                    .shw — {{ t('workspace.importBaseHint') }}
                  </q-item-label>
                </q-item-section>
              </q-item>
              <q-item
                v-close-popup
                clickable
                data-testid="import-qu-base"
                @click="startBaseImport('qu')"
              >
                <q-item-section>
                  <q-item-label>{{ t('workspace.importQuBase') }}</q-item-label>
                  <q-item-label caption>
                    .DAT — {{ t('workspace.importBaseHint') }}
                  </q-item-label>
                </q-item-section>
              </q-item>
              <q-item
                v-close-popup
                clickable
                data-testid="import-ms-base"
                @click="startBaseImport('mixing_station')"
              >
                <q-item-section>
                  <q-item-label>{{ t('workspace.importMsBase') }}</q-item-label>
                  <q-item-label caption>
                    .msz — {{ t('workspace.importBaseHint') }}
                  </q-item-label>
                </q-item-section>
              </q-item>
            </q-list>
          </q-btn-dropdown>
          <input
            ref="importInput"
            type="file"
            accept=".csv,.mvr"
            class="hidden"
            data-testid="header-import-file"
            @change="importFixturesFile"
          >
          <input
            ref="baseFileInput"
            type="file"
            :accept="baseFileAccept"
            class="hidden"
            data-testid="base-file-input"
            @change="onBaseFile"
          >
          <input
            ref="wwbFileInput"
            type="file"
            accept=".shw,application/xml"
            class="hidden"
            data-testid="wwb-file"
            @change="onWwbFile"
          >
          <q-btn-dropdown
            v-if="graph.channelLists.length"
            flat
            no-caps
            icon="file_download"
            :label="t('workspace.export')"
            data-testid="export-menu"
            @before-show="loadPlugins"
          >
            <q-list>
              <template
                v-for="list in graph.channelLists"
                :key="list.id"
              >
                <q-item-label header>
                  {{ list.name }}
                </q-item-label>
                <q-item
                  v-for="plugin in plugins"
                  :key="`${list.id}-${plugin.key}`"
                  v-close-popup
                  clickable
                  :data-testid="`export-${plugin.key}`"
                  @click="exportList(list, plugin)"
                >
                  <q-item-section>
                    <q-item-label>{{ plugin.label }}</q-item-label>
                  </q-item-section>
                </q-item>
              </template>
            </q-list>
          </q-btn-dropdown>
          <q-btn
            v-if="stockwireStore.isEnabled"
            flat
            no-caps
            icon="sync"
            :label="t('workspace.stockwireSpecs')"
            :loading="specsBusy"
            data-testid="stockwire-specs"
            @click="updateFromStockwire"
          >
            <q-tooltip>{{ t('workspace.stockwireSpecsHint') }}</q-tooltip>
          </q-btn>
          <q-btn
            flat
            no-caps
            icon="picture_as_pdf"
            :label="t('workspace.pdfReports')"
            data-testid="open-reports"
            @click="reportDialog = true"
          />
          <q-btn
            flat
            no-caps
            icon="label"
            :label="t('labels.open')"
            data-testid="open-labels"
            @click="labelsDialog = true"
          />
          <q-btn
            flat
            no-caps
            icon="share"
            :label="t('workspace.share.openMobile')"
            data-testid="open-share"
            @click="shareOpen = true"
          />
        </template>
        <!-- Phones: the labelled buttons above do not fit, so every secondary action moves into one
             menu where each entry keeps its icon AND its text (icon-only buttons were not
             self-explanatory, and tooltips do not exist on touch). Same handlers/testids as the
             desktop buttons, so nothing is lost on mobile. -->
        <q-btn
          v-else
          flat
          round
          icon="more_vert"
          :aria-label="t('workspace.moreActions')"
          data-testid="header-more-menu"
        >
          <q-menu @before-show="loadPlugins">
            <q-list style="min-width: 220px">
              <q-item
                v-if="job?.stockwire_job_id && stockwireStore.isEnabled"
                v-close-popup
                clickable
                data-testid="more-open-in-stockwire"
                @click="openInStockwire"
              >
                <q-item-section avatar>
                  <q-icon name="open_in_new" />
                </q-item-section>
                <q-item-section>{{ t('stockwire.openInStockwire') }}</q-item-section>
              </q-item>
              <q-item
                v-if="stockwireStore.isEnabled"
                v-close-popup
                clickable
                data-testid="more-open-catalog"
                @click="catalogOpen = true"
              >
                <q-item-section avatar>
                  <q-icon name="inventory_2" />
                </q-item-section>
                <q-item-section>{{ t('workspace.catalog') }}</q-item-section>
              </q-item>
              <q-item
                v-if="stockwireStore.isEnabled"
                v-close-popup
                clickable
                data-testid="more-open-availability"
                @click="availabilityOpen = true"
              >
                <q-item-section avatar>
                  <q-icon name="inventory" />
                </q-item-section>
                <q-item-section>{{ t('stockwire.availabilityTitle') }}</q-item-section>
              </q-item>
              <q-item
                v-if="stockwireStore.isEnabled"
                v-close-popup
                clickable
                data-testid="more-stockwire-specs"
                @click="updateFromStockwire"
              >
                <q-item-section avatar>
                  <q-icon name="sync" />
                </q-item-section>
                <q-item-section>{{ t('workspace.stockwireSpecs') }}</q-item-section>
              </q-item>
              <q-item
                v-close-popup
                clickable
                data-testid="more-import"
                @click="importInput.click()"
              >
                <q-item-section avatar>
                  <q-icon name="file_upload" />
                </q-item-section>
                <q-item-section>{{ t('workspace.importFixtures') }}</q-item-section>
              </q-item>
              <template
                v-for="list in graph.channelLists"
                :key="`more-${list.id}`"
              >
                <q-item-label header>
                  {{ t('workspace.export') }} · {{ list.name }}
                </q-item-label>
                <q-item
                  v-for="plugin in plugins"
                  :key="`more-${list.id}-${plugin.key}`"
                  v-close-popup
                  clickable
                  :data-testid="`more-export-${plugin.key}`"
                  @click="exportList(list, plugin)"
                >
                  <q-item-section avatar>
                    <q-icon name="file_download" />
                  </q-item-section>
                  <q-item-section>{{ plugin.label }}</q-item-section>
                </q-item>
              </template>
              <q-separator />
              <q-item
                v-close-popup
                clickable
                data-testid="more-open-reports"
                @click="reportDialog = true"
              >
                <q-item-section avatar>
                  <q-icon name="picture_as_pdf" />
                </q-item-section>
                <q-item-section>{{ t('workspace.pdfReports') }}</q-item-section>
              </q-item>
              <q-item
                v-close-popup
                clickable
                data-testid="more-open-labels"
                @click="labelsDialog = true"
              >
                <q-item-section avatar>
                  <q-icon name="label" />
                </q-item-section>
                <q-item-section>{{ t('labels.open') }}</q-item-section>
              </q-item>
              <q-item
                v-close-popup
                clickable
                data-testid="more-open-share"
                @click="shareOpen = true"
              >
                <q-item-section avatar>
                  <q-icon name="share" />
                </q-item-section>
                <q-item-section>{{ t('workspace.share.openMobile') }}</q-item-section>
              </q-item>
            </q-list>
          </q-menu>
        </q-btn>
      </div>
    </div>

    <q-tabs
      :model-value="graph.mode"
      dense
      no-caps
      align="left"
      mobile-arrows
      active-color="primary"
      indicator-color="primary"
      class="q-mb-md workspace-tabs"
      data-testid="mode-toggle"
      @update:model-value="switchMode"
    >
      <q-tab
        v-for="tab in modeTabs"
        :key="tab.value"
        :name="tab.value"
        :icon="tab.icon"
        :label="tab.label"
      />
    </q-tabs>

    <div class="row items-center q-gutter-sm q-mb-md">
      <span class="text-caption text-grey-6">{{ t('workspace.layers') }}</span>
      <q-chip
        v-for="layer in LAYERS"
        :key="layer.key"
        clickable
        dense
        :color="layers[layer.key] ? 'primary' : 'grey-7'"
        text-color="white"
        :data-testid="`layer-${layer.key}`"
        @click="layers[layer.key] = !layers[layer.key]"
      >
        {{ t(layer.label) }}
      </q-chip>
      <q-space />
      <q-chip
        v-for="phase in ['L1', 'L2', 'L3']"
        :key="phase"
        dense
        :color="LEVEL_COLOR[phases[phase].level]"
        text-color="white"
        :data-testid="`phase-${phase}`"
      >
        {{ phase }} {{ Math.round(phases[phase].watts) }} W
      </q-chip>
      <q-chip
        v-if="phases.imbalanceLevel === 'warn'"
        dense
        color="warning"
        text-color="black"
        icon="warning"
      >
        {{ t('workspace.imbalance') }} {{ graph.loads.imbalance_pct }}%
      </q-chip>
    </div>

    <q-banner
      v-if="graph.error"
      class="bg-negative text-white q-mb-md"
      data-testid="graph-error"
    >
      {{ t('workspace.loadFailed') }}: {{ graph.error }}
      <template #action>
        <q-btn
          flat
          no-caps
          :label="t('workspace.retry')"
          @click="loadWorkspace"
        />
      </template>
    </q-banner>

    <div class="row q-col-gutter-md">
      <div
        class="col-12 col-md"
        data-testid="drop-zone"
        @dragover.prevent
        @drop.prevent="onProductDrop"
      >
        <q-banner
          v-if="!graph.devices.length && !graph.loading && graph.mode === 'list'"
          class="bg-grey-9 text-white rounded-borders"
        >
          {{ t('workspace.empty') }}
        </q-banner>
        <template v-else>
          <div
            v-if="graph.mode === 'canvas'"
            class="column items-stretch"
          >
            <div
              class="row items-center q-gutter-xs q-mb-xs canvas-toolbar"
              data-testid="canvas-toolbar"
            >
              <q-btn
                dense
                no-caps
                icon="cable"
                :color="connectMode ? 'primary' : undefined"
                data-edit
                :label="t('workspace.connectTool')"
                data-testid="connect-tool"
                @click="connectMode = !connectMode"
              />
              <q-btn
                dense
                icon="remove"
                aria-label="zoom out"
                @click="zoom = zoomOutStep(zoom)"
              />
              <q-btn
                dense
                icon="add"
                aria-label="zoom in"
                @click="zoom = zoomInStep(zoom)"
              />
              <q-btn
                dense
                icon="fit_screen"
                aria-label="fit"
                data-testid="canvas-fit"
                @click="fitCanvas"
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
              <q-separator
                vertical
                class="q-mx-xs"
              />
              <div
                v-show="!$q.screen.lt.sm || moreTools"
                class="canvas-toolbar__more"
                data-testid="canvas-tools-more-a"
              >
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
                        data-testid="gear-size"
                      />
                    </div>
                  </q-menu>
                </q-btn>
                <q-btn
                  dense
                  no-caps
                  icon="crop_free"
                  :label="t('workspace.stageVenue')"
                  data-testid="edit-stage-venue"
                  @click="stageVenueOpen = true"
                />
                <q-btn
                  dense
                  no-caps
                  icon="add_location_alt"
                  data-edit
                  :label="t('workspace.addOutletOnMap')"
                  data-testid="add-outlet-map"
                  @click="addOutletOnMap"
                />
                <q-btn-dropdown
                  dense
                  no-caps
                  icon="groups"
                  :label="t('stagePlot.audienceDraw')"
                  data-testid="audience-menu"
                >
                  <q-list>
                    <q-item
                      v-close-popup
                      clickable
                      data-testid="audience-draw"
                      @click="startAudience"
                    >
                      <q-item-section>{{ t('stagePlot.audienceDraw') }}</q-item-section>
                    </q-item>
                    <q-item
                      v-close-popup
                      clickable
                      data-testid="audience-edit-points"
                      @click="audiencePointsOpen = true"
                    >
                      <q-item-section>{{ t('stagePlot.audienceEditPoints') }}</q-item-section>
                    </q-item>
                    <q-item
                      v-if="plotFrame.frame.value.audience.length"
                      v-close-popup
                      clickable
                      data-testid="audience-clear"
                      @click="saveAudience([])"
                    >
                      <q-item-section>{{ t('stagePlot.audienceClear') }}</q-item-section>
                    </q-item>
                    <q-item
                      v-if="plotFrame.frame.value.audience.length && plotFrame.job.value?.venue_id"
                      v-close-popup
                      clickable
                      data-testid="audience-save-venue"
                      @click="saveAudienceToVenue"
                    >
                      <q-item-section>{{ t('stagePlot.audienceSaveVenue') }}</q-item-section>
                    </q-item>
                  </q-list>
                </q-btn-dropdown>
              </div>
              <q-btn-dropdown
                dense
                no-caps
                icon="speaker"
                data-edit
                :label="t('workspace.addGearElement')"
                data-testid="add-gear-element"
              >
                <q-list>
                  <template
                    v-for="group in ['audio', 'video', 'lighting']"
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
                      @click="addGearElement(gear)"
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
                data-edit
                :label="t('workspace.addObject')"
                data-testid="add-object"
              >
                <!-- Built-in presets grouped by category, then the original basic shapes. The
                     list scrolls so all categories stay reachable on a tablet or phone. -->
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
                      @click="addPreset(preset)"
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
                    @click="addObject(object)"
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
              <!-- On a phone the ~20 plot tools wrapped into seven rows and left the plot a third of the
                   screen. There the main tools (connect, zoom, fit, hand, add gear, add object) stay and
                   the rest (sizes, audience, layers, views) open with this toggle. The hidden groups are
                   `display: contents`, so on wider screens the toolbar is laid out exactly as before. -->
              <q-btn
                v-if="$q.screen.lt.sm"
                dense
                no-caps
                icon="tune"
                :color="moreTools ? 'primary' : undefined"
                :label="t('workspace.moreTools')"
                :aria-expanded="moreTools ? 'true' : 'false'"
                data-testid="more-tools"
                @click="moreTools = !moreTools"
              />
              <div
                v-show="!$q.screen.lt.sm || moreTools"
                class="canvas-toolbar__more"
                data-testid="canvas-tools-more-b"
              >
                <q-btn
                  dense
                  no-caps
                  icon="cable"
                  :color="plotFrame.show.cables.value ? 'primary' : undefined"
                  :label="t('cables.title')"
                  data-testid="layer-cables"
                  @click="plotFrame.show.cables.value = !plotFrame.show.cables.value"
                />
                <q-btn
                  dense
                  no-caps
                  :color="plotFrame.show.outlets.value ? 'primary' : undefined"
                  data-testid="layer-outlets"
                  @click="plotFrame.show.outlets.value = !plotFrame.show.outlets.value"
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
                  :color="plotFrame.show.audience.value ? 'primary' : undefined"
                  :label="t('workspace.layerAudience')"
                  data-testid="layer-audience"
                  @click="plotFrame.show.audience.value = !plotFrame.show.audience.value"
                />
                <q-btn
                  dense
                  no-caps
                  icon="surround_sound"
                  :color="plotFrame.show.coverage.value ? 'primary' : undefined"
                  :label="t('workspace.layerSpeakerCoverage')"
                  data-testid="layer-coverage"
                  @click="plotFrame.show.coverage.value = !plotFrame.show.coverage.value"
                />
                <q-btn
                  dense
                  no-caps
                  icon="graphic_eq"
                  :color="plotFrame.show.modes.value ? 'primary' : undefined"
                  :label="t('workspace.layerModes')"
                  data-testid="layer-modes"
                  @click="plotFrame.show.modes.value = !plotFrame.show.modes.value"
                />
                <q-chip
                  v-if="plotFrame.activeMode.value && plotFrame.show.modes.value"
                  dense
                  square
                  data-testid="mode-stats"
                >
                  {{ t('acoustics.modeOverlayChip', { mode: plotFrame.activeMode.value.replaceAll(',', ', ') }) }}
                </q-chip>
                <q-chip
                  v-if="plotFrame.show.coverage.value && plotFrame.coverage.value?.speaker_count"
                  dense
                  square
                  data-testid="coverage-stats"
                >
                  {{ t('acoustics.chip', {
                    avg: plotFrame.coverage.value.avg_db,
                    pct: plotFrame.coverage.value.covered_pct,
                    target: plotFrame.minSpl.value,
                  }) }}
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
                  icon="view_in_ar"
                  :label="t('placement.view3d')"
                  data-testid="open-3d"
                  @click="viewer3dOpen = true"
                />
                <q-btn
                  dense
                  no-caps
                  icon="videocam"
                  :color="plotFrame.show.camera.value ? 'primary' : undefined"
                  :label="t('workspace.layerCamera')"
                  data-testid="layer-camera"
                  @click="plotFrame.show.camera.value = !plotFrame.show.camera.value"
                />
                <q-btn
                  dense
                  no-caps
                  icon="cast"
                  :color="plotFrame.show.projector.value ? 'primary' : undefined"
                  :label="t('workspace.layerProjector')"
                  data-testid="layer-projector"
                  @click="plotFrame.show.projector.value = !plotFrame.show.projector.value"
                />
              </div>
            </div>
            <div
              v-if="rerouteRow"
              class="row items-center q-gutter-xs q-mb-xs"
              data-testid="reroute-bar"
            >
              <span class="text-caption text-grey-6">{{ t('cables.rerouteHint', { name: 'C' + rerouteRow.index }) }}</span>
              <q-btn
                flat
                dense
                no-caps
                icon="undo"
                :label="t('cables.undoWaypoint')"
                :disable="!rerouteWaypoints.length"
                data-testid="reroute-undo"
                @click="undoWaypoint"
              />
              <q-btn
                flat
                dense
                no-caps
                :label="t('cables.resetRoute')"
                @click="resetRoute(rerouteRow)"
              />
              <q-btn
                dense
                no-caps
                color="primary"
                icon="check"
                :label="t('cables.doneReroute')"
                data-testid="reroute-done"
                @click="rerouteKey = null"
              />
            </div>
            <div
              v-if="drawingAudience"
              class="row items-center q-gutter-xs q-mb-xs"
              data-testid="audience-bar"
            >
              <span class="text-caption text-grey-6">{{ t('stagePlot.audienceHint') }}</span>
              <q-btn
                dense
                no-caps
                color="primary"
                icon="check"
                :label="t('stagePlot.audienceFinish')"
                :disable="audiencePoints.length < 3"
                data-testid="audience-finish"
                @click="finishAudience"
              />
              <q-btn
                flat
                dense
                no-caps
                icon="undo"
                :label="t('cables.undoPoint')"
                :disable="!audiencePoints.length"
                @click="audiencePoints.pop()"
              />
              <q-btn
                flat
                dense
                no-caps
                :label="t('common.cancel')"
                @click="cancelAudience"
              />
            </div>
            <div
              v-if="plotFrame.show.camera.value"
              class="row items-center q-gutter-xs q-mb-xs"
              data-testid="camera-view-options"
            >
              <span class="text-caption text-grey-6">{{ t('workspace.layerCamera') }}</span>
              <q-btn-toggle
                v-model="plotFrame.cameraMode.value"
                data-view-ok
                dense
                no-caps
                unelevated
                toggle-color="primary"
                :options="[
                  { label: t('stagePlot.cameraViewRange'), value: 'range' },
                  { label: t('stagePlot.cameraViewChosen'), value: 'chosen' },
                ]"
              />
            </div>
            <div
              v-if="unplacedGear.length"
              class="row items-center q-gutter-xs q-mb-xs full-width"
              data-testid="unplaced-gear"
            >
              <span class="text-caption text-grey-6">{{ t('workspace.notOnPlot') }}</span>
              <q-chip
                v-for="gear in unplacedGear"
                :key="gear.id"
                dense
                clickable
                icon="add_location_alt"
                data-testid="place-gear"
                @click="placeGear(gear)"
              >
                {{ gear.name }}
              </q-chip>
            </div>
            <WorkspaceCanvas
              ref="workspaceCanvas"
              class="full-width"
              :readonly="!auth.canEdit"
              :devices="canvasDevices"
              :anchors="cableAnchors"
              :edges="canvasEdges"
              :device-hints="deviceHints"
              :selected-id="graph.selectedDeviceId"
              :hint-id="graph.selectedDeviceId ? null : selection.elementId"
              :channel-info="channelInfo"
              :zoom="zoom"
              :device-scale="deviceScale"
              :hand="handTool || spaceHeld"
              :frame="plotFrame.frame.value"
              :outlets="plotFrame.outlets.value"
              :show-outlets="plotFrame.show.outlets.value"
              :show-audience="plotFrame.show.audience.value"
              :coverage-image="plotFrame.coverageImage.value"
              :coverage="plotFrame.coverage.value"
              :pressure-image="plotFrame.pressureImage.value"
              :pressure="plotFrame.pressure.value"
              :shapes="viewShapes"
              :cables="plotFrame.show.cables.value ? visibleCableRows : []"
              :cableways="plotFrame.cablePlan.value.cableways"
              :draw-points="drawPoints"
              :drawing="drawingWay"
              :rerouting="!!rerouteKey"
              :reroute-waypoints="rerouteWaypoints"
              :active-cable-key="rerouteKey"
              :audience-draft="audiencePoints"
              :audience-drawing="drawingAudience"
              :connect-mode="connectMode"
              :surfaces="plotSurfaces"
              @view-level="(id) => (plotFrame.level.value = id)"
              @reroute-point="addWaypoint"
              @audience-point="(p) => audiencePoints.push(p)"
              @draw-point="(p) => drawPoints.push(p)"
              @pan="(p) => (pan = p)"
              @move-outlet="moveOutlet"
              @resize="onCanvasResize"
              @select-outlet="selectOutlet"
              @select="select"
              @move="move"
              @connect="connectDevices"
            />
          </div>
          <ChannelListEditor
            v-else-if="graph.mode === 'lists'"
            :job-id="jobId"
          />
          <DeviceEditor
            v-else-if="graph.mode === 'devices'"
            :job-id="jobId"
          />
          <LightsEditor
            v-else-if="graph.mode === 'lights'"
            :job-id="jobId"
          />
          <VideoEditor
            v-else-if="graph.mode === 'video'"
            :job-id="jobId"
          />
          <RiggingEditor
            v-else-if="graph.mode === 'power'"
            :job-id="jobId"
          />
          <WorkspaceTable
            v-else
            :job-id="jobId"
            :devices="listDevices"
            :selected-id="graph.selectedDeviceId"
            @select="select"
            @request-booking="requestBooking"
          />
        </template>

        <CableRoutingPanel
          v-if="graph.mode === 'canvas'"
          :rows="cableRows"
          :settings="plotFrame.cablePlan.value.settings"
          :cableways="plotFrame.cablePlan.value.cableways"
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

        <div class="q-mt-md">
          <MultiDomainPatchDrawer
            :graph="graph"
            :update-edge="(id, changes) => graph.updateEdge(jobId, id, changes)"
            :delete-edge="(id) => graph.deleteEdge(jobId, id)"
          />
          <NetworkPatchPanel :job-id="jobId" />
        </div>
      </div>

      <!-- The inspector only takes room while something is selected, so the map and the tables
           use the full width otherwise; its close button (or Esc) hands the width back. -->
      <div
        v-if="$q.screen.gt.sm && inspectorShown"
        class="col-md-4 col-lg-3"
        data-testid="inspector-panel"
      >
        <!-- The patch drawer sits under the map (left), so a tall inspector never leaves a gap
             between them; the inspector stays in view and scrolls on its own when it is long. -->
        <q-card
          flat
          bordered
          class="inspector-sticky"
        >
          <OutletInspector
            v-if="selectedOutlet"
            :outlet="selectedOutlet"
            :groups="plotFrame.groups.value"
            :venue-id="plotFrame.job.value.venue_id"
            :job-id="jobId"
            @close="selectedOutletId = null"
            @changed="plotFrame.load()"
          />
          <DeviceInspector
            v-else
            :job-id="jobId"
            :device="graph.selectedDevice"
            :levels="inspectorLevels"
            :headroom-cm="inspectorHeadroom"
            :camera-specs="plotFrame.cameraSpecs.value"
            @request-booking="requestBooking"
            @remove="removeDevice"
            @duplicate="duplicateDevice"
            @add-from-template="addChannelsFromTemplate"
            @select="(id) => (graph.selectedDeviceId = id)"
            @convert-speaker="openSpeakerConvert"
            @close="closeInspector"
          />
        </q-card>
      </div>
    </div>

    <q-dialog
      v-if="$q.screen.lt.md"
      :model-value="inspectorOpen"
      position="bottom"
      @update:model-value="(v) => !v && ((graph.selectedDeviceId = null), (selectedOutletId = null))"
    >
      <q-card style="width: 100%; max-height: 80vh; overflow: auto">
        <OutletInspector
          v-if="selectedOutlet"
          :outlet="selectedOutlet"
          :groups="plotFrame.groups.value"
          :venue-id="plotFrame.job.value.venue_id"
          :job-id="jobId"
          @close="selectedOutletId = null"
          @changed="plotFrame.load()"
        />
        <DeviceInspector
          v-else
          :job-id="jobId"
          :device="graph.selectedDevice"
          :levels="inspectorLevels"
          :headroom-cm="inspectorHeadroom"
          :camera-specs="plotFrame.cameraSpecs.value"
          @request-booking="requestBooking"
          @remove="removeDevice"
          @duplicate="duplicateDevice"
          @add-from-template="addChannelsFromTemplate"
          @select="(id) => (graph.selectedDeviceId = id)"
          @convert-speaker="openSpeakerConvert"
          @close="closeInspector"
        />
      </q-card>
    </q-dialog>

    <StockwireCatalogDrawer
      v-if="stockwireStore.isEnabled"
      v-model="catalogOpen"
      :job-id="jobId"
      :stockwire-job-id="job?.stockwire_job_id || null"
      :start-date="job?.start_date || null"
      :end-date="job?.end_date || null"
    />
    <ShareJobDialog
      v-model="shareOpen"
      :job-id="jobId"
    />
    <SpeakerConvertDialog
      v-model="convertOpen"
      :device="convertDevice"
      @convert="convertSpeaker"
    />

    <!-- Per-channel-list base scenes. The file is stored verbatim; the exporter
         patches only channel names/colours into a copy of it. -->
    <q-dialog v-model="baseImportOpen">
      <q-card style="min-width: 320px; max-width: 95vw">
        <q-card-section class="text-h6">
          {{ baseImportKind === 'qu' ? t('workspace.importQuBase') : t('workspace.importMsBase') }}
        </q-card-section>
        <q-card-section>
          <div class="text-caption text-grey-7 q-mb-sm">
            {{ t('workspace.importBaseHelp') }}
          </div>
          <q-select
            v-model="baseImportListId"
            :options="channelListOptions"
            emit-value
            map-options
            outlined
            dense
            :label="t('syncUtilities.channelList')"
            data-testid="base-list-select"
            @update:model-value="loadExistingBase"
          />
          <div class="q-mt-md row items-center q-gutter-sm">
            <q-btn
              outline
              color="primary"
              icon="attach_file"
              data-edit
              :label="t('workspace.chooseFile')"
              data-testid="base-choose-file"
              @click="baseFileInput.click()"
            />
            <span
              class="text-caption text-grey-7"
              data-testid="base-file-name"
            >
              {{ baseImportFile?.name || t('workspace.noFile') }}
            </span>
          </div>
          <div
            v-if="existingBaseFiles.length"
            class="q-mt-md"
          >
            <div class="text-caption text-grey-7">
              {{ t('workspace.currentBase') }}
            </div>
            <q-chip
              v-for="file in existingBaseFiles"
              :key="file.kind"
              color="secondary"
              text-color="white"
              :label="file.filename"
              removable
              data-testid="current-base-chip"
              @remove="removeBaseFile(file.kind)"
            />
          </div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            :label="t('syncUtilities.cancel')"
          />
          <q-btn
            color="primary"
            :label="t('workspace.import')"
            :disable="!baseImportListId || !baseImportFile || baseUploading"
            :loading="baseUploading"
            data-testid="base-upload"
            @click="uploadBaseFile"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- Pick the target channel list BEFORE parsing, so the backend suggests
         channels from the right list. -->
    <q-dialog v-model="wwbPickOpen">
      <q-card style="min-width: 320px; max-width: 95vw">
        <q-card-section class="text-h6">
          {{ t('channels.importWirelessWorkbench') }}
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
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            :label="t('syncUtilities.cancel')"
          />
          <q-btn
            color="primary"
            icon="attach_file"
            data-edit
            :label="t('workspace.chooseFile')"
            data-testid="wwb-choose-file"
            @click="chooseWwbFile"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- Two-step Wireless Workbench import, now started from the job-level Import
         dropdown rather than from inside a single channel list. -->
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
            icon="close"
            flat
            round
            dense
            @click="wwbParseOpen = false"
          />
        </q-card-section>
        <q-card-section>
          <div class="text-caption text-grey-7 q-mb-sm">
            {{ t('channels.wwbMapHint') }}
          </div>
          <q-banner
            v-if="wwbParseChannels.length === 0"
            dense
            class="bg-grey-2 text-grey-8 q-mb-sm"
          >
            {{ t('channels.wwbMapNoChannels') }}
          </q-banner>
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
            :label="t('channels.wwbMapCancel')"
            color="primary"
            @click="wwbParseOpen = false"
          />
          <q-btn
            :loading="wwbImporting"
            :label="t('channels.wwbMapConfirm')"
            color="primary"
            unelevated
            data-testid="wwb-map-confirm"
            @click="confirmWwbImport"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </q-page>
</template>

<script setup>
import { apiErrorText } from '@/utils/errors';
import { usePatch } from '@/composables/usePatch';
import { formatDateTime } from '@/utils/datetime';
import { isRevisionConflict } from '@/utils/graph';
import OutletInspector from '@/components/OutletInspector.vue';
import CableRoutingPanel from '@/components/CableRoutingPanel.vue';
import { buildCableRowsFromGraph, channelEndpoint, isCableEdge } from '@/utils/graphLegacy';
import JobDetailsDialog from '@/components/JobDetailsDialog.vue';
import StockwireAvailabilityPanel from '@/components/StockwireAvailabilityPanel.vue';
import { useStockwireStore } from '@/stores/stockwire';
import StockwireVenueQuestion from '@/components/StockwireVenueQuestion.vue';
import StageVenueDialog from '@/components/StageVenueDialog.vue';
import PolygonPointsDialog from '@/components/PolygonPointsDialog.vue';
import ReportGenerationDialog from '@/components/ReportGenerationDialog.vue';
import StageboxLabelsDialog from '@/components/StageboxLabelsDialog.vue';
import AcousticsDialog from '@/components/AcousticsDialog.vue';
import PlaceItemDialog from '@/components/PlaceItemDialog.vue';
import RipplePatchDialog from '@/components/RipplePatchDialog.vue';
import { placedRipple } from '@/utils/ripple';
import { useChannelTemplatesStore } from '@/stores/channelTemplates';
import StagePlotIcon from '@/components/StagePlotIcon.vue';
import { stagePlotIcon } from '@/utils/stagePlotIcons';
import {
  OUTLET_PRESET_ID,
  PRESET_CATEGORIES,
  presetColor,
  addablePresetsByCategory,
} from '@/utils/stagePlotPresets';
import { elementChannelIds, elementsFromGraph, legacyId } from '@/utils/graphLegacy';
import { opticalViews } from '@/utils/opticalViews';
import { usePlotFrame } from '@/composables/usePlotFrame';
import { GEAR_ELEMENTS, OBJECT_TYPES, objectType } from '@/utils/plotObjects';
import { useStagePlotStore } from '@/stores/stageplot';
import {
  applyOutletEvent,
  fitWidthZoom,
  stageCentre,
  stagePosition,
  zoomInStep,
  zoomOutStep,
} from '@/utils/plotFrame';
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch, reactive } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { notifySpecsFill } from '@/utils/stockwireSpecs';
import { api } from '@/boot/api';
import { useGraphStore } from '@/stores/graph';
import { useSelectionStore } from '@/stores/selection';
import { useConsoleFollowStore } from '@/stores/consoleFollow';
import { useLineCheckStore } from '@/stores/lineCheck';
import { elementChannelInfo } from '@/utils/channelBadge';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';
import { useMicPlanStore } from '@/stores/micplan';
import { useHistoryStore } from '@/stores/history';
import { useAuthStore } from '@/stores/auth';
import { useFreeshowStore } from '@/stores/freeshow';
import { useShureReceiverPresetsStore } from '@/stores/shureReceiverPresets';
import { useShureStatusStore } from '@/stores/shureStatus';
import { useLightingNetworkStore } from '@/stores/lightingNetwork';
import { useJobSocket } from '@/composables/useJobSocket';
import HistoryControls from '@/components/HistoryControls.vue';
import LiveStatusChip from '@/components/LiveStatusChip.vue';
import { useLiveStatus } from '@/composables/useLiveStatus';
import { useMixerLevelsStore } from '@/stores/mixerLevels';
import {
  PRODUCT_MIME,
  channelsOf,
  deviceFromProduct,
  convertedElementPlacement,
  duplicateDevicePayload,
  devicesShownAsElements,
  deviceHintsFor,
  plotDevicesFor,
  cableAnchorsFor,
  isPlotElement,
  isVirtual,
  linkRoleFor,
  phaseStatus,
  suggestPorts,
  visibleOnLayers,
  venueSpotOf,
} from '@/utils/workspace';
import { headroomAt, levelChoices, namedLevelsAt } from '@/utils/surfaces';
import ConflictDialog from '@/components/ConflictDialog.vue';
import DeviceInspector from '@/components/DeviceInspector.vue';
import MultiDomainPatchDrawer from '@/components/MultiDomainPatchDrawer.vue';
import NetworkPatchPanel from '@/components/NetworkPatchPanel.vue';
import StockwireCatalogDrawer from '@/components/StockwireCatalogDrawer.vue';
import SpeakerConvertDialog from '@/components/SpeakerConvertDialog.vue';
import ChannelListEditor from '@/components/ChannelListEditor.vue';
import DeviceEditor from '@/components/DeviceEditor.vue';
import LightsEditor from '@/components/LightsEditor.vue';
import VideoEditor from '@/components/VideoEditor.vue';
import RiggingEditor from '@/components/RiggingEditor.vue';
import ShareJobDialog from '@/components/ShareJobDialog.vue';
import WorkspaceCanvas from '@/components/WorkspaceCanvas.vue';
import WorkspaceTable from '@/components/WorkspaceTable.vue';
import { powerChanged } from '@/composables/usePowerRealtime';
import { useGoneNotice } from '@/composables/useGoneNotice';

const auth = useAuthStore();
const LAYERS = [
  { key: 'audio', label: 'workspace.layerAudio' },
  { key: 'lighting', label: 'workspace.layerLighting' },
  { key: 'video', label: 'workspace.layerVideo' },
  { key: 'power', label: 'workspace.layerPower' },
];
const SIGNAL_LAYER = { audio: 'audio', dmx: 'lighting', video: 'video', power: 'power' };
const LEVEL_COLOR = { ok: 'positive', warn: 'warning', over: 'negative' };

const route = useRoute();
const router = useRouter();
const { t } = useI18n();
const $q = useQuasar();
const graph = useGraphStore();
const selection = useSelectionStore();
const consoleFollow = useConsoleFollowStore();
const lineCheck = useLineCheckStore();
const history = useHistoryStore();
const jobId = String(route.params.jobId);
// Own the store scope now (in setup, before child components mount) so mount-time venue/job-scoped
// calls use the right prefix instead of the store's default job/null scope. load() re-asserts it.
graph.setScope('job', jobId);

const job = ref(null);
const catalogOpen = ref(false);
const availabilityOpen = ref(false);
const importing = ref(false);
// The order follows how a job is built: the plan, then each discipline (sound, lights, video,
// power and rigging), then the cross-cutting gear views.
const modeTabs = computed(() => [
  { label: t('workspace.modeCanvas'), value: 'canvas', icon: 'map' },
  { label: t('workspace.modeLists'), value: 'lists', icon: 'queue_music' },
  { label: t('workspace.modeLights'), value: 'lights', icon: 'lightbulb' },
  { label: t('workspace.modeVideo'), value: 'video', icon: 'videocam' },
  { label: t('workspace.modePower'), value: 'power', icon: 'bolt' },
  { label: t('workspace.modeDevices'), value: 'devices', icon: 'developer_board' },
  { label: t('workspace.modeList'), value: 'list', icon: 'table_rows' },
]);
const zoom = ref(0.3);
const deviceScale = ref(1);
// The job's roofs and floors (#269): the canvas's level picker, and the floors the selected item can
// stand on at its spot for the inspector's level picker.
const plotSurfaces = computed(() => plotFrame.job.value?.effective_surfaces || []);
// The read-only 3D view (#269, phase 4a): its own chunk, so three.js is only fetched when opened.
const Viewer3DDialog = defineAsyncComponent(() => import('@/components/Viewer3DDialog.vue'));
const viewer3dOpen = ref(false);
// Cameras and projectors for the 3D view's frustums (utils/opticalViews.js). A camera's specs come
// from the server (camera + lens + their Stockwire products), so they are loaded when the view
// opens and again when anything they are made of changes: an optics attribute, a lens or device
// link, or a co-editor's edit of the same (the graph store applies those events live).
const viewer3dViews = computed(() =>
  viewer3dOpen.value ? opticalViews(graph.devices, graph.edges, plotFrame.cameraSpecs.value) : [],
);
const OPTICS_KEYS = ['sensor_width_mm', 'focal_min_mm', 'focal_max_mm', 'max_distance_m', 'focal_mm'];
// a selected camera element needs them too, for its optics hint in the inspector
const needOptics = computed(() => {
  if (viewer3dOpen.value) return true;
  const selected = graph.devices.find((d) => d.id === graph.selectedDeviceId);
  return ['camera', 'ptz_camera'].includes(selected?.attributes?.element_type);
});
const opticsKey = computed(() =>
  needOptics.value
    ? JSON.stringify([
        graph.devices.map((d) => [d.id, d.stockwire_product_id, ...OPTICS_KEYS.map((k) => d.attributes?.[k] ?? null)]),
        // a camera's device and lens are link edges, not attributes: linking one changes its specs
        graph.edges.filter((e) => e.signal === 'link').map((e) => [e.src_device_id, e.attributes?.role, e.attributes?.legacy_target]),
      ])
    : '',
);
let opticsReload = null;
// Opening the 3D view always reloads: the specs may have been loaded long before, for the plan.
watch(viewer3dOpen, (open) => open && plotFrame.loadCameraSpecs(true));
watch([needOptics, opticsKey], ([need], [wasNeeded]) => {
  // (just opened the 3D view: the watch above has loaded already)
  if (!need || (!wasNeeded && viewer3dOpen.value)) return;
  clearTimeout(opticsReload);
  opticsReload = setTimeout(() => plotFrame.loadCameraSpecs(true), 300);
});
onBeforeUnmount(() => clearTimeout(opticsReload));
// The 3D view's aim panel saves like any placement edit: through the graph store, so it is
// versioned and published to co-editors.
async function saveFrom3d(id, changes) {
  try {
    await graph.updateDevice(jobId, id, changes);
  } catch (err) {
    if (!isRevisionConflict(err)) $q.notify({ type: 'negative', message: errorText(err) });
  }
}
// bumped by an acoustics.ready event: the acoustics dialog loads its modes again
const modesVersion = ref(0);
const levelLabel = (id) => (id ? levelChoices(plotSurfaces.value).find((l) => l.id === id)?.name || id : '');
const inspectorLevels = computed(() => {
  const d = graph.selectedDevice;
  const f = plotFrame.frame.value;
  if (!d || d.canvas_x_cm == null || !f) return [];
  return namedLevelsAt(plotSurfaces.value, ...venueSpotOf(d, f, deviceScale.value));
});
const inspectorHeadroom = computed(() => {
  const d = graph.selectedDevice;
  const f = plotFrame.frame.value;
  if (!d || d.canvas_x_cm == null || !f) return null;
  return headroomAt(plotSurfaces.value, ...venueSpotOf(d, f, deviceScale.value), d.canvas_level);
});
// The hand tool pans a zoomed-in map by dragging; holding Space does the same until released.
const handTool = ref(false);
// phones only: shows the plot tools that are folded away to keep the plot large (see the toolbar)
const moreTools = ref(false);
const spaceHeld = ref(false);
const pan = ref({ x: 0, y: 0 });
const typing = (event) => ['INPUT', 'TEXTAREA', 'SELECT'].includes(event.target?.tagName) || event.target?.isContentEditable;
// Fixed YYYY-MM-DD HH:mm (24h) display so the date matches what the picker edits and is not
// reformatted by the browser locale (which previously showed 12h in Swedish).
function formatEventDate(value) {
  return formatDateTime(value);
}

function onKey(event) {
  // Ctrl/Cmd+D duplicates the selected object (the browser would bookmark the page otherwise)
  if (event.type === 'keydown' && event.code === 'KeyD' && (event.ctrlKey || event.metaKey) && !typing(event)) {
    if (graph.selectedDevice) {
      event.preventDefault();
      duplicateDevice(graph.selectedDevice);
    }
    return;
  }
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
const plotFrame = usePlotFrame(jobId);
const connectMode = ref(false);
const plugins = ref([]);
const layers = reactive({ audio: true, lighting: true, video: true, power: true });

const phases = computed(() => phaseStatus(graph.loads));
const listDevices = computed(() =>
  graph.devices
    .filter((d) => !isVirtual(d) && !isPlotElement(d) && visibleOnLayers(d, layers))
    .sort((a, b) => (a.domain === b.domain ? a.position - b.position : a.domain.localeCompare(b.domain))),
);
const shownAsElements = computed(() => devicesShownAsElements(graph.edges));
// Icon hints for legacy items and cable-end anchors for devices drawn through their element; both
// are shared with the crew view (utils/workspace.js) so the two maps cannot drift apart.
const deviceHints = computed(() => deviceHintsFor(graph.devices, graph.edges));
const canvasDevices = computed(() =>
  plotDevicesFor(graph.devices, graph.edges).filter((d) => visibleOnLayers(d, layers)),
);
const cableAnchors = computed(() => cableAnchorsFor(graph.devices, graph.edges));
// Gear is on the stage plot once it has a position. Anything else is offered as a chip to place,
// so the canvas never shows gear that is not part of the plot.
const unplacedGear = computed(() =>
  graph.devices.filter(
    (d) =>
      visibleOnLayers(d, layers) &&
      !isVirtual(d) &&
      !isPlotElement(d) &&
      !shownAsElements.value.has(d.id) &&
      (d.canvas_x_cm == null || d.canvas_y_cm == null),
  ),
);
// Camera and projector views of the placed plot elements (see utils/plotViews.js).
const viewShapes = computed(() => {
  const elements = elementsFromGraph(graph.devices, graph.edges);
  const byLegacy = new Map(graph.devices.map((d) => [legacyId(d), d]));
  return plotFrame.viewShapes(elements, (el) => byLegacy.get(el.linked_device_id)?.attributes || null);
});
// Channels are virtual nodes (no stage position) and are the true endpoint of a source signal, but
// on the stage plot the physical connection lands on the mixer. So any edge that terminates on a
// channel is drawn to the channel's parent mixer instead — a mic into channel 3 reads as mic -> mixer.
const channelToMixer = computed(() => {
  const listToMixer = new Map();
  for (const d of graph.devices) {
    if ((d.kind === 'mixer' || d.device_type === 'mixer') && d.sound_list_id) {
      listToMixer.set(d.sound_list_id, d.id);
    }
  }
  const map = new Map();
  for (const d of graph.devices) {
    if (d.kind !== 'channel') continue;
    const listId = d.attributes?.list_id;
    const mixerId = listId && listToMixer.get(listId);
    if (mixerId) map.set(d.id, mixerId);
  }
  return map;
});
const canvasEdges = computed(() => {
  // Edges a routed cable stands for (chain hops, sources, every device-to-device run) are never
  // drawn as straight lines: they show as cables under Show cables, and with it off nothing is
  // drawn for them. What is left are edges to a virtual node (a channel, a universe), which keep
  // their line and layer toggle.
  const map = channelToMixer.value;
  const nodesById = new Map(graph.devices.map((d) => [d.id, d]));
  const out = [];
  for (const e of graph.edges) {
    if (e.signal === 'link') continue;
    if (isCableEdge(e, nodesById)) continue;
    if (layers[SIGNAL_LAYER[e.signal]] === false) continue;
    const src = map.get(e.src_device_id) ?? e.src_device_id;
    // a source feeding a soft-patched strip is drawn to the stagebox it is patched to, not the mixer
    const dstChannel = nodesById.get(e.dst_device_id);
    const dst = map.has(e.dst_device_id)
      ? channelEndpoint(dstChannel, e.src_device_id, map.get(e.dst_device_id), nodesById)
      : e.dst_device_id;
    if (src === dst) continue; // a resolved self-loop (channel->channel of one mixer) is not drawn
    out.push({ ...e, src_device_id: src, dst_device_id: dst });
  }
  return out;
});
const inspectorOpen = computed(() => Boolean(graph.selectedDevice) || Boolean(selectedOutlet.value));

// Closing the inspector deselects what it shows; the column then disappears and the map / tables
// take the full width again. Esc does the same unless the user is typing or a dialog is open.
function closeInspector() {
  graph.selectedDeviceId = null;
  selectedOutletId.value = null;
}
function onEscape(event) {
  if (event.key !== 'Escape' || !inspectorOpen.value || event.defaultPrevented) return;
  const el = event.target;
  const typing = el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable);
  if (typing || document.querySelector('.q-dialog, .q-menu')) return;
  closeInspector();
}
onMounted(() => window.addEventListener('keydown', onEscape));
onBeforeUnmount(() => window.removeEventListener('keydown', onEscape));

const modeKey = `sw_ws_mode_${jobId}`;
const errorText = (err) => apiErrorText(err);
// the one patch dialog (#263): a connection drawn onto a taken socket asks to move it
const patcher = usePatch();

let checkTimer = null;
function scheduleChecks() {
  clearTimeout(checkTimer);
  checkTimer = setTimeout(() => graph.refreshChecks(jobId).catch(() => {}), 400);
}

// After an undo / redo / restore (this tab's own, or another tab's announced over the socket) a lot
// of rows can have changed at once: reload the graph, the stage frame and the job instead of
// patching. The channel lists and the console panel read the graph store, so they follow.
let restoreTimer = null;
function onHistoryRestore() {
  clearTimeout(restoreTimer);
  restoreTimer = setTimeout(async () => {
    await Promise.all([loadWorkspace(), reloadJob()]);
    scheduleChecks();
  }, 150);
}

// Changes other people make arrive here. The graph events keep the store (and so the channel lists,
// the console panel and the canvas) current; `job.update` changes the job itself (title, dates,
// venue, notes), which lives outside the graph, so the header and plot frame are reloaded; and every
// data event refreshes the undo / redo state, which is also affected by other people's writes.
// Fields of the job that change what the stage plot draws. Only a change in one of these (and not
// the echo of this browser's own write, which changes nothing) reloads the plot frame; reloading it
// on every `job.update` would redraw the canvas under the user's mouse.
const PLOT_JOB_KEYS = [
  'venue_id',
  'stage_width_cm',
  'stage_height_cm',
  'stage_x_cm',
  'stage_y_cm',
  'venue_width_cm',
  'venue_height_cm',
  'venue_footprint_shape',
  'venue_stage_shape',
  'cable_plan',
  'audience_polygon',
  'venue_footprint_polygon',
  'venue_stage_polygon',
  'venue_stage_deck_height_cm',
  'venue_stage_stairs',
  'venue_ceiling_height_cm',
  'venue_surfaces',
  // the walls reflect in the level map, so a change to them redraws it too
  'venue_has_walls',
  'venue_wall_sides',
  'target_spl_db',
  'listening_height_cm',
];
let plotTimer = null;
// "Refresh when the job opens" (#293): stockwire-rental has no webhook, so a linked job copies the
// fields rental owns (dates, customer, location, status, venue) each time it is opened. Changes
// come back through the socket as stockwire.job.upsert (and are applied here too, for the case the
// socket is not open yet). Runs in the background; an unreachable Stockwire only logs.
const venueQuestion = ref(null);
const venueQuestionOpen = ref(false);
async function refreshFromStockwire() {
  if (!job.value?.stockwire_job_id) return;
  try {
    const result = await stockwireStore.refreshJob(jobId);
    if (result.changed) {
      const { data } = await api.get(`/jobs/${jobId}`);
      onJobChanged(data);
    }
    if (result.venue_question) {
      venueQuestion.value = {
        direction: 'fromStockwire',
        jobId,
        name: result.venue_question.name,
        options: result.venue_question.candidates || [],
      };
      venueQuestionOpen.value = true;
    }
  } catch (err) {
    console.warn('Could not refresh the job from Stockwire', err);
  }
}
function onJobChanged(payload) {
  if (!payload || !job.value) return;
  const before = job.value;
  const plotChanged = PLOT_JOB_KEYS.some(
    (k) => k in payload && JSON.stringify(payload[k]) !== JSON.stringify(before[k]),
  );
  job.value = { ...before, ...payload };
  if (plotChanged) {
    clearTimeout(plotTimer);
    plotTimer = setTimeout(() => plotFrame.load(), 300);
  }
}
// "Send to utility" is manual, so tell people when a change (theirs or a co-editor's) means a
// linked Link/Mixing Station is out of date. The server decides what counts: only the scopes that
// utility writes (names and colours always; 48V, patch, DCA, sends, stereo only when switched on).
// Debounced so a burst of edits is one check, and toasted once per newly unsent kind of change.
const syncStore = useSyncUtilitiesStore();
// FreeShow readiness is delivered on the job socket only (no REST); route it into the store that
// the Video tab's readiness card reads.
const freeshowStore = useFreeshowStore();
let unsentTimer = null;
function scheduleUnsentCheck(delay = 1500) {
  clearTimeout(unsentTimer);
  unsentTimer = setTimeout(async () => {
    try {
      if (!syncStore.utilities.length) await syncStore.load();
      for (const item of await syncStore.refreshUnsent(jobId)) {
        const utility = syncStore.utilities.find((u) => u.id === item.utilityId);
        $q.notify({
          type: 'warning',
          icon: 'cloud_sync',
          timeout: 8000,
          message: t('console.syncUnsent', {
            utility: utility?.name || '',
            scopes: item.scopes.map((scope) => t(`console.syncScope.${scope}`)).join(', '),
          }),
        });
      }
    } catch {
      /* a failed check only means no hint this time */
    }
  }, delay);
}
onMounted(() => scheduleUnsentCheck(500));
onBeforeUnmount(() => clearTimeout(unsentTimer));

const DATA_EVENTS = /^(graph\.|job\.|list\.|channel\.|device\.)/;
// Live-sync status: a badge while the socket is down, and a full reload when it comes back, since
// what others changed in the meantime was never delivered (useLiveStatus).
const live = useLiveStatus(onHistoryRestore);
const notifyGone = useGoneNotice();
const socket = useJobSocket(jobId, (event) => {
  if (event.type === 'line_check.update') {
    // the line-check checklist ticked, started or ended (issue #344), from any tab or from Link
    lineCheck.apply(event.payload);
    return;
  }
  if (event.type === 'sync.assignment.update') {
    // a pushed list's options changed in another tab (issue #343: mixer data without a mic plan)
    syncStore.applyAssignment(event.payload);
    return;
  }
  if (event.type === 'mixer.selection') {
    // the input in PAFL on the console (issue #339); only followed when this tab asked for it
    consoleFollow.apply(event.payload);
    return;
  }
  if (event.type === 'mixer.levels') {
    // live meters for the mic plan views (issue #342); only sent to tabs that asked for them
    mixerLevels.apply(event.payload);
    return;
  }
  if (event.type === 'job.delete') {
    // deleted elsewhere: say so and lead back to the job list, instead of letting edits 404
    notifyGone('live.jobDeleted', '/', 'live.toJobs');
    return;
  }
  if (event.type?.startsWith('graph.')) {
    graph.applyRealtimeEvent(event);
    scheduleChecks();
  } else if (event.type === 'history.restore') {
    onHistoryRestore();
  } else if (event.type === 'acoustics.ready') {
    // a numerical room-mode solve for this room finished (api audio/mode_cache.py)
    modesVersion.value += 1;
    plotFrame.loadPressure();
  } else if (event.type === 'job.update' || event.type === 'stockwire.job.upsert') {
    // stockwire.job.upsert: the job changed through its Stockwire link (link, refresh on open,
    // venue answer); it carries the whole job like job.update (api stockwire/router.py)
    onJobChanged(event.payload);
  } else if (event.type === 'outlet.upsert' || event.type === 'outlet.delete') {
    // the venue's outlets changed (placed, moved, removed) in another client or the base-rig editor
    plotFrame.outlets.value = applyOutletEvent(plotFrame.outlets.value, event, true);
    powerChanged();
  } else if (event.type === 'power_group.upsert' || event.type === 'power_group.delete') {
    // the venue's boards and circuits changed: the map's group list and every power view reload
    plotFrame.loadGroups();
    powerChanged();
  } else if (event.type === 'micplan.upsert') {
    // A co-editor (or Link) changed a mic plan. The event carries ids only; the store re-reads
    // the plan through the authenticated GET if this client has that list open.
    useMicPlanStore().onRealtime(event.payload, jobId);
  } else if (event.type === 'video.sync.proposal') {
    // The video Link tab reads the shared store; keep its approval prompts live.
    useSyncUtilitiesStore().loadVideo(jobId);
  } else if (event.type === 'freeshow.readiness') {
    // Realtime only (issue #195): Link's readiness report has no persisted/REST form. Applying it
    // straight to the store is the whole sync path — never schedule a graph refetch for it.
    freeshowStore.apply(event);
  } else if (event.type === 'shure.status') {
    // Transient receiver telemetry from Link (issue #198, phase 4). Realtime only: there is
    // no persisted REST form, so applying it to the store is the whole sync path.
    useShureStatusStore().apply(event, jobId);
  } else if (event.type === 'lighting.network.result') {
    // The Lights tab's network check (Link protocol 34). Realtime only: the report is not stored,
    // so applying it to the store is the whole sync path.
    useLightingNetworkStore().apply(event, jobId);
  } else if (event.type === 'lighting.rdm.progress' || event.type === 'lighting.rdm.result') {
    // The RDM patch check (Link protocol 35), realtime only like the network report.
    useLightingNetworkStore().applyRdm(event, jobId);
  } else if (event.type === 'lighting.link.upsert' || event.type === 'lighting.link.delete') {
    // Which Link serves this job's lighting (one job per Link), from a co-editor.
    useLightingNetworkStore().applyLink(event);
  } else if (event.type === 'shure.preset.upsert' || event.type === 'shure.preset.delete') {
    // A co-editor added/removed a global receiver preset. The catalog is global but the room is
    // job-scoped (§11): keeping this job's Add-receiver picker live is the exact acceptance case;
    // other jobs pick the change up when their dialog opens.
    useShureReceiverPresetsStore().applyEvent(event);
  } else if (event.type.startsWith('graph.')) {
    // Graph edits (e.g. renaming an input another client uses as a MultiView
    // source) must reach the store live, not only on the next manual refetch.
    graph.applyRealtimeEvent(event);
  } else if (
    // Semantic list/channel/device events: apply them to the graph store so the channel-list
    // editor and the digital console follow co-editors live, not just the activity feed.
    event.type === 'list.upsert' ||
    event.type === 'list.delete' ||
    event.type === 'channel.upsert' ||
    event.type === 'channel.delete' ||
    event.type === 'device.upsert' ||
    event.type === 'device.delete'
  ) {
    graph.applyRealtimeEvent(event);
  }
  if (DATA_EVENTS.test(event.type || '') || event.type === 'history.restore') history.scheduleRefresh(800);
  // Skip the check for a job nothing is sent from (the assignments are loaded by the first check).
  if (
    (DATA_EVENTS.test(event.type || '') || event.type === 'history.restore') &&
    syncStore.assignments.some((a) => a.job_id === jobId)
  ) {
    scheduleUnsentCheck();
  }
}, null, (status) => {
  live.onStatus(status);
  if (status === 'open') {
    mixerLevels.opened();
    // ticks sent while the socket was down were missed: read the checks shown again (issue #344)
    lineCheck.reload(jobId);
  }
});
const mixerLevels = useMixerLevelsStore();
mixerLevels.setSender(socket.send);

// The user's own changes after a conflict are sent again; if that fails they are told why (the
// dialog has already closed, so the draft is part of the message).
async function resolveConflict(resolution) {
  try {
    await graph.resolveConflict(resolution);
  } catch (err) {
    if (!isRevisionConflict(err)) {
      $q.notify({ type: 'negative', message: `${t('workspace.conflictFailed')}: ${errorText(err)}` });
    }
  }
}

function select(id) {
  selectedOutletId.value = null;
  // a pick by hand on the plot ends following the console's PAFL (issue #339)
  consoleFollow.stop();
  graph.selectedDeviceId = id;
  // also when the id is unchanged (a tap on empty plot clears a selection carried over from the
  // list, which never set selectedDeviceId; see the watchers below)
  selection.selectElement(id);
}

// --- Selection shared with the channel list (issue #324) -------------------------------------------
// The plot and the list are separate modes (on every screen size), so "shared" means the pick
// carries over when switching. stores/selection.js holds it; this page keeps it in step with
// graph.selectedDeviceId (the canvas outline and the inspector):
// - on the plot, whatever selects a device (a tap, a new or duplicated item, the inspector's own
//   links) is mirrored into the shared selection, which lights the item's rows in the list;
// - a row picked in the list names the item; it becomes the plot's selection when the plot is shown
//   again and is scrolled into view. With the side inspector (gt.sm) it opens the inspector, as a
//   tap on the plot would. Below that (phones, tablets) the inspector is a bottom sheet that would
//   cover the item just brought into view, so there the item only gets the canvas's hint outline
//   (`hint-id`, not a selection: delete, duplicate and nudge still act on selectedDeviceId only) and a
//   tap selects it and opens it.
// - while the list is shown with an item's inspector open, picking another row switches
//   the inspector to that row's item (closes it below gt.sm), so it never shows an item the list no
//   longer has selected.
const workspaceCanvas = ref(null);
// each plot item's channel badge and list (issue #325), from the live graph
const channelInfo = computed(() => elementChannelInfo(graph.devices, graph.edges));
// The selection belongs to one job: cleared now, in setup, so nothing mounted while the job loads
// (the list, when Sound is the saved mode) sees the previous job's pick, and again on leaving.
selection.clear();
consoleFollow.stop();
lineCheck.clear();
onBeforeUnmount(() => {
  selection.clear();
  consoleFollow.stop();
  lineCheck.clear();
});
// Off the plot (the list with the inspector beside it), following one of the inspector's links to
// another item moves the shared selection too, so the lit rows always match the inspector's item.
watch(
  () => graph.selectedDeviceId,
  (id) => {
    if (graph.mode === 'canvas') selection.selectElement(id);
    else if (id && id !== selection.elementId && graph.selectedDevice?.kind === 'plot_element') selection.selectElement(id);
  },
);
watch(
  () => selection.seq,
  () => {
    // a channel in PAFL on the console (issue #339) acts like a row picked in the list
    if (!['list', 'console'].includes(selection.origin) || graph.selectedDevice?.kind !== 'plot_element') return;
    graph.selectedDeviceId = $q.screen.gt.sm ? selection.elementId : null;
  },
);
watch(
  () => graph.mode,
  async (mode) => {
    if (mode !== 'canvas' || !['list', 'console'].includes(selection.origin)) return;
    const id = selection.elementId;
    // gear opened from a chain in the list (not a plot item) keeps its inspector when the row picked
    // has no item
    const showsItem = graph.selectedDevice?.kind === 'plot_element';
    if ($q.screen.gt.sm && (id || showsItem)) graph.selectedDeviceId = id;
    else if (!$q.screen.gt.sm && showsItem) graph.selectedDeviceId = null;
    if (!id) return;
    // the canvas mounts with the mode (v-if), and measures its host width on mount
    await nextTick();
    requestAnimationFrame(() => workspaceCanvas.value?.bringIntoView(id));
  },
);

async function switchMode(mode) {
  graph.setMode(mode);
  try {
    localStorage.setItem(modeKey, graph.mode);
  } catch {
    /* storage unavailable */
  }
}

// `level` comes only when the drop took the item off its floor (WorkspaceCanvas.onDrop)
async function move({ id, x, y, level }) {
  try {
    await graph.updateDevice(jobId, id, {
      canvas_x_cm: x,
      canvas_y_cm: y,
      ...(level === undefined ? {} : { canvas_level: level }),
    });
  } catch (err) {
    if (!isRevisionConflict(err)) $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// Dropping a connection on a venue outlet marker plugs the gear into that outlet: the outlet's
// power group (or the outlet alone) becomes a source in the power tree and the gear is plugged
// into it. A speaker or screen element needs a device to take power; the server says if not.
async function plugIntoOutlet(srcId, outletId) {
  const gear = graph.devices.find((d) => d.id === srcId);
  try {
    const { node, connector } = await graph.outletSource(jobId, outletId);
    await graph.assignLoad(jobId, srcId, { power_node_id: node.id, power_connector: connector });
    $q.notify({ type: 'positive', message: t('workspace.pluggedInto', { name: gear?.name || '', outlet: node.name }) });
    plotFrame.load();
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// Outlets belong to the venue; moving one on the map saves its place for every job in that venue.
async function moveOutlet({ id, x, y }) {
  const venueId = plotFrame.job.value?.venue_id;
  if (!venueId) return;
  try {
    await api.patch(`/venues/${venueId}/power-outlets/${id}`, { x_cm: x, y_cm: y });
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
  await plotFrame.load();
}

async function connectDevices({ srcId, dstId }) {
  if (String(dstId).startsWith('outlet:')) {
    await plugIntoOutlet(srcId, dstId.slice('outlet:'.length));
    return;
  }
  const src = graph.devices.find((d) => d.id === srcId);
  const dst = graph.devices.find((d) => d.id === dstId);
  if (isPlotElement(src)) {
    try {
      await graph.createEdge(jobId, {
        signal: 'link',
        src_device_id: srcId,
        src_port: 'link',
        dst_device_id: dstId,
        dst_port: linkRoleFor(dst),
      });
    } catch (err) {
      $q.notify({ type: 'negative', message: errorText(err) });
    }
    return;
  }
  const fit = suggestPorts(src, dst);
  if (!fit) {
    $q.notify({ type: 'negative', message: t('workspace.noFreePorts', { from: src.name, to: dst.name }) });
    return;
  }
  // When the destination is a mixer, terminate the edge on its first channel rather than the
  // mixer's physical jack — the channel is the true end of the signal chain (a mic or a digital
  // stagebox lands on the channel). Downstream the channel feeds the bus/PA as before.
  let dstDeviceId = dstId;
  let dstPortId = fit.dstPort;
  if (fit.signal === 'audio' && dst && (dst.kind === 'mixer' || dst.device_type === 'mixer')) {
    const chs = channelsOf(graph.devices, dst.sound_list_id);
    if (chs.length) {
      dstDeviceId = chs[0].id;
      dstPortId = 'in';
    }
  }
  const payload = {
    signal: fit.signal,
    src_device_id: srcId,
    src_port: fit.srcPort,
    dst_device_id: dstDeviceId,
    dst_port: dstPortId,
    channels: 1,
  };
  // A socket another chain or cable holds answers a structured 409 (socket_in_use, #263): the
  // same "Move it here?" question as every other patch surface, then a retry with move.
  const create = (force) => patcher.withMove((move) => graph.createEdge(jobId, payload, { force, move }));
  try {
    await create(false);
  } catch (err) {
    const detail = err.response?.data?.detail;
    if (detail?.code === 'invalid_connection') {
      $q.notify({
        type: 'negative',
        message: `${t('workspace.connectFailed')}: ${detail.issues.map((i) => i.message).join('; ')}`,
        actions: [
          {
            label: t('workspace.connectForce'),
            color: 'white',
            handler: () => create(true).catch((e) => $q.notify({ type: 'negative', message: errorText(e) })),
          },
        ],
      });
    } else {
      $q.notify({ type: 'negative', message: errorText(err) });
    }
  }
}

const specsBusy = ref(false);

// Fill empty size / weight / power on this job's Stockwire gear from the catalog, then say how
// many devices changed. Realtime events update the canvas; nothing is overwritten server-side.
async function updateFromStockwire() {
  specsBusy.value = true;
  try {
    notifySpecsFill($q, t, await graph.fillStockwireSpecs(jobId));
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  } finally {
    specsBusy.value = false;
  }
}

async function onProductDrop(event) {
  const raw = event.dataTransfer?.getData(PRODUCT_MIME);
  if (!raw) return;
  const products = JSON.parse(raw);
  const canvas = event.target.closest?.('[data-testid="workspace-canvas"]');
  const rect = canvas?.getBoundingClientRect();
  try {
    const payloads = products.map((product, index) => {
      const device = deviceFromProduct(product);
      if (rect && graph.mode === 'canvas') {
        const at = stagePosition(
          event.clientX + index * 20 - rect.left,
          event.clientY + index * 20 - rect.top,
          zoom.value,
          plotFrame.frame.value,
          pan.value,
        );
        device.canvas_x_cm = at.x;
        device.canvas_y_cm = at.y;
      }
      return device;
    });
    const created = await graph.createDevices(jobId, payloads);
    $q.notify({ type: 'positive', message: t('workspace.added', { n: created.length }) });
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// The map's column changes width when the inspector opens or closes (and on a window resize). A
// map that was showing the whole venue at the fitted zoom would otherwise end up wider than its
// column, so the canvas switches to a panned viewport pinned to the top-left corner and shows only
// the stage. So while the zoom is still the one fitCanvas chose, a new width refits it; a zoom the
// user chose themselves is left alone.
let fittedZoom = null;
function fitCanvas() {
  const width = document.querySelector('[data-testid="workspace-canvas"]')?.clientWidth || 800;
  zoom.value = fitWidthZoom(plotFrame.frame.value, width);
  fittedZoom = zoom.value;
}
watch(zoom, (value) => {
  if (value !== fittedZoom) fittedZoom = null;
});
function onCanvasResize() {
  if (fittedZoom !== null && plotFrame.frame.value) fitCanvas();
}

async function placeGear(device) {
  const centre = stageCentre(plotFrame.frame.value);
  const offset = (graph.devices.filter((d) => d.canvas_x_cm != null).length % 5) * 20;
  try {
    await graph.updateDevice(jobId, device.id, {
      canvas_x_cm: centre.x + offset,
      canvas_y_cm: centre.y + offset,
    });
  } catch (err) {
    if (!isRevisionConflict(err)) $q.notify({ type: 'negative', message: errorText(err) });
  }
}

async function loadPlugins() {
  if (plugins.value.length) return;
  plugins.value = await graph.exportPlugins(jobId).catch(() => []);
}

async function exportList(list, plugin) {
  try {
    const { blob, filename } = await graph.exportList(jobId, list.id, plugin.key);
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(url);
  } catch (err) {
    $q.notify({ type: 'negative', message: t('workspace.exportFailed') });
  }
}

const importInput = ref(null);
// Import dropdown: per-channel-list base scenes and Wireless Workbench.
const baseFileInput = ref(null);
const baseImportOpen = ref(false);
const baseImportKind = ref('qu');
const baseImportListId = ref(null);
const baseImportFile = ref(null);
const baseUploading = ref(false);
const existingBaseFiles = ref([]);
const baseFileAccept = computed(() =>
  baseImportKind.value === 'qu' ? '.dat' : '.msz,application/zip'
);
const channelListOptions = computed(() =>
  graph.channelLists.map((list) => ({ label: list.name, value: list.id }))
);
const wwbFileInput = ref(null);
const wwbPickOpen = ref(false);
const wwbImporting = ref(false);
const wwbParseOpen = ref(false);
const wwbParseRows = ref([]);
const wwbParseChannels = ref([]);
const wwbListId = ref(null);
const wwbParseFile = ref(null);
const wwbMapping = ref([]);
const reportDialog = ref(false);
const labelsDialog = ref(false);
const shareOpen = ref(false);
const stageVenueOpen = ref(false);

// Outlets belong to the venue. A job without a venue gets one (after a confirmation) made from its
// current stage and venue sizes, so adding an outlet here needs no detour through the venues.
async function ensureVenue() {
  // Tapped before the plot frame has loaded the job, `job` is still null and the job would look
  // venue-less: the user was asked to create a new venue for a job that already has one.
  if (!plotFrame.job.value) await plotFrame.load();
  const current = plotFrame.job.value;
  if (current?.venue_id) return current.venue_id;
  const name = current?.venue_name || current?.title || t('workspace.newVenue');
  const confirmed = await new Promise((resolve) => {
    $q.dialog({
      title: t('workspace.addOutletOnMap'),
      message: t('workspace.createVenueConfirm', { name }),
      cancel: true,
      persistent: true,
    })
      .onOk(() => resolve(true))
      .onCancel(() => resolve(false))
      .onDismiss(() => resolve(false));
  });
  if (!confirmed) return null;
  const frame = plotFrame.frame.value;
  const { data: venue } = await api.post('/venues', {
    name,
    venue_width_cm: frame.venueW,
    venue_height_cm: frame.venueH,
    stage_x_cm: frame.stageX,
    stage_y_cm: frame.stageY,
    stage_width_cm: frame.stageW,
    stage_height_cm: frame.stageH,
    audience_polygon: frame.audience,
  });
  await api.put(`/jobs/${jobId}/venue`, { venue_id: venue.id });
  await reloadJob();
  return venue.id;
}

async function addOutletOnMap() {
  try {
    const venueId = await ensureVenue();
    if (!venueId) return;
    const centre = stageCentre(plotFrame.frame.value, 20);
    const { data: outlet } = await api.post(`/venues/${venueId}/power-outlets`, {
      name: `${t('workspace.venueOutlet')} ${plotFrame.outlets.value.length + 1}`,
      connector: 'schuko',
      x_cm: centre.x,
      y_cm: centre.y,
    });
    await plotFrame.load();
    plotFrame.show.outlets.value = true;
    selectOutlet(outlet.id);
    $q.notify({ type: 'positive', message: t('workspace.outletAdded', { name: outlet.name }) });
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// A venue outlet picked on the map is shown in the inspector in place of a device.
const selectedOutletId = ref(null);
const selectedOutlet = computed(
  () => plotFrame.outlets.value.find((o) => o.id === selectedOutletId.value) || null,
);
function selectOutlet(id) {
  selectedOutletId.value = id;
  graph.selectedDeviceId = null;
}

// The column opens only once the pointer is released. Pressing on a device selects it at once, and
// opening the column then would resize the map under the pointer in the middle of the drag; closing
// is immediate. (Keyboard and programmatic selections have no pointer down, so they open at once.)
const pointerDown = ref(false);
const inspectorShown = ref(false);
watch([inspectorOpen, pointerDown], ([open, down]) => {
  if (!open) inspectorShown.value = false;
  else if (!down) inspectorShown.value = true;
});
function onPointerDown() {
  pointerDown.value = true;
}
function onPointerUp() {
  // after the click that ends the gesture has been handled
  setTimeout(() => {
    pointerDown.value = false;
  }, 0);
}
onMounted(() => {
  window.addEventListener('pointerdown', onPointerDown, true);
  window.addEventListener('pointerup', onPointerUp, true);
  window.addEventListener('pointercancel', onPointerUp, true);
});
onBeforeUnmount(() => {
  window.removeEventListener('pointerdown', onPointerDown, true);
  window.removeEventListener('pointerup', onPointerUp, true);
  window.removeEventListener('pointercancel', onPointerUp, true);
});

// Cables are derived from the chains and routed along the cableways (utils/cables.js); only the
// settings and the cableways are stored, on the job. Drawing a cableway adds points with a click
// on the map and saves the way when finished.
const drawingWay = ref(false);

// The audience area (venue cm) is outlined with clicks on the map and saved on the job; cables
// avoid it. "Save as the venue's area" keeps it for the next job in that venue.
const drawingAudience = ref(false);
const audiencePoints = ref([]);
const startAudience = () => {
  cancelDrawWay();
  rerouteKey.value = null;
  audiencePoints.value = [];
  drawingAudience.value = true;
};
const cancelAudience = () => {
  drawingAudience.value = false;
  audiencePoints.value = [];
};
// typed-in corner coordinates for the audience area (see PolygonPointsDialog)
const audiencePointsOpen = ref(false);

async function saveAudience(polygon) {
  try {
    await api.patch(`/jobs/${jobId}`, { audience_polygon: polygon });
    await plotFrame.load();
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}
async function finishAudience() {
  if (audiencePoints.value.length < 3) return;
  const polygon = audiencePoints.value;
  cancelAudience();
  await saveAudience(polygon);
}
async function saveAudienceToVenue() {
  try {
    await api.patch(`/venues/${plotFrame.job.value.venue_id}`, {
      audience_polygon: plotFrame.frame.value.audience,
    });
    $q.notify({ type: 'positive', message: t('workspace.audienceSavedToVenue') });
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}
const drawPoints = ref([]);
const cableRows = computed(() => {
  if (!graph.devices.length) return [];
  const frame = plotFrame.frame.value;
  return buildCableRowsFromGraph({
    devices: graph.devices,
    edges: graph.edges,
    plan: plotFrame.job.value?.cable_plan,
    audience: frame.audience,
    stageOffset: [frame.stageX, frame.stageY],
  });
});
// Device-to-device runs follow the layer toggles of the signal they carry (hide Power and the power
// cables go); patch cables have no signal of their own and stay.
const visibleCableRows = computed(() =>
  cableRows.value.filter((row) => !row.signal || layers[SIGNAL_LAYER[row.signal]] !== false),
);
const startDrawWay = () => {
  cancelAudience();
  rerouteKey.value = null;
  drawPoints.value = [];
  drawingWay.value = true;
};
const cancelDrawWay = () => {
  drawingWay.value = false;
  drawPoints.value = [];
};
function finishDrawWay() {
  if (drawPoints.value.length < 2) return;
  const plan = plotFrame.cablePlan.value;
  plotFrame.savePlan({
    ...plan,
    cableways: [...plan.cableways, { id: crypto.randomUUID(), points: drawPoints.value }],
  });
  cancelDrawWay();
}
const removeCableway = (id) => {
  const plan = plotFrame.cablePlan.value;
  plotFrame.savePlan({ ...plan, cableways: plan.cableways.filter((w) => w.id !== id) });
};
// A cable's route is stored per cable key in cable_plan.routes: { mode: 'auto'|'manual', waypoints,
// hidden }. The key is derived from the chain (utils/cables.js), so it survives a reload. Starting
// a reroute keeps the existing waypoints of a manual route; hiding is independent of the mode.
const rerouteKey = ref(null);
const rerouteRow = computed(() => cableRows.value.find((r) => r.key === rerouteKey.value) || null);
const rerouteWaypoints = computed(() => plotFrame.cablePlan.value.routes[rerouteKey.value]?.waypoints || []);
function updateRoute(key, patch) {
  const plan = plotFrame.cablePlan.value;
  const current = plan.routes[key] || { mode: 'auto', waypoints: [], hidden: false };
  plotFrame.savePlan({ ...plan, routes: { ...plan.routes, [key]: { ...current, ...patch } } });
}
const toggleCableHidden = (row) => updateRoute(row.key, { hidden: !row.hidden });
function startReroute(row) {
  cancelDrawWay();
  cancelAudience();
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
function undoWaypoint() {
  if (!rerouteKey.value) return;
  updateRoute(rerouteKey.value, { mode: 'manual', waypoints: rerouteWaypoints.value.slice(0, -1) });
}
const saveCableSettings = (patch) => {
  const plan = plotFrame.cablePlan.value;
  plotFrame.savePlan({ ...plan, settings: { ...plan.settings, ...patch } });
};
const jobDialog = ref(false);
const stockwireStore = useStockwireStore();

async function reloadJob() {
  try {
    job.value = (await api.get(`/jobs/${jobId}`)).data;
    await plotFrame.load();
  } catch {
    /* the header keeps what it had */
  }
}

// The tab is opened first and pointed at the link once it is known: a window opened after the
// wait would be blocked as a popup by iOS Safari and installed apps.
async function openInStockwire() {
  const tab = window.open('', '_blank');
  try {
    const url = await stockwireStore.jobDeeplink(jobId);
    if (tab) tab.location.href = url;
    else window.location.href = url;
  } catch (err) {
    tab?.close();
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}
const stagePlot = useStagePlotStore();
const objectLabel = (object) => (object.labelKey ? t(object.labelKey, object.label || object.type) : object.label);

async function stageVenueSaved() {
  await plotFrame.load();
  fitCanvas();
}

// Channel templates (issue #323). An item whose type has a template (a drum kit, a mic, a DI, a
// performer ...) asks which channels it brings before it is made: `askChannels` opens the place
// dialog and resolves with the place endpoint's `{ list_id, channels, template }`, with `null` for
// "add it without channels" (no template, "No channels", or the templates could not be read), or
// with CANCELLED when the user closed the dialog (then nothing is added).
const CANCELLED = Symbol('cancelled');
const templates = useChannelTemplatesStore();
const placeAsk = ref({ open: false, itemType: '', itemName: '', variant: null, listId: null });
// the list the last item went into, per job, so the next one defaults to it
const placeListKey = `sw_place_list_${jobId}`;
let placeResolve = null;
async function askChannels(itemType, itemName, variant = null) {
  try {
    await templates.ensureLoaded();
  } catch {
    return null;
  }
  if (!templates.item(itemType)) return null;
  let listId = null;
  try {
    listId = localStorage.getItem(placeListKey);
  } catch {
    /* storage unavailable */
  }
  placeResolve?.(CANCELLED);
  const answer = await new Promise((resolve) => {
    placeResolve = resolve;
    placeAsk.value = { open: true, itemType, itemName, variant, listId };
  });
  if (answer === CANCELLED || answer === null) return CANCELLED;
  if (!answer.channels.length) return null;
  try {
    if (answer.listId) localStorage.setItem(placeListKey, answer.listId);
  } catch {
    /* storage unavailable */
  }
  return {
    list_id: answer.listId,
    channels: answer.channels,
    template: { item_type: itemType, variant_id: answer.variantId },
  };
}
// "Patch these N channels…" (#333): once the add dialog has made channels, offer to ripple-patch
// them from the nearest patched channel before them (see placedRipple). Offered in a toast with
// one button, so adding an item is never held up by it; nothing is patched without the dialog.
const placedPatch = ref(null);
const placedPatchOpen = ref(false);
const rippleRowOf = (node) => ({
  id: legacyId(node),
  number: Number(node.attributes?.channel_number) || 0,
  label: `${node.attributes?.channel_number ?? '–'} ${node.name || ''}`.trim(),
});
const placedOffer = (placed) => {
  const found = placedRipple(placed, graph.devices, legacyId);
  return found
    ? {
        list: found.list,
        template: rippleRowOf(found.template),
        rows: found.channels.map(rippleRowOf),
        rowIds: found.rowIds,
      }
    : null;
};
watch(
  () => graph.lastPlaced,
  (placed) => {
    const offer = placedOffer(placed);
    if (!offer) return;
    const count = offer.rowIds.length;
    $q.notify({
      message: t('ripple.placedOffer', { count, name: offer.template.label }, count),
      timeout: 15000,
      actions: [
        {
          label: t('ripple.patchThese', { count }, count),
          color: 'white',
          noCaps: true,
          'data-testid': 'ripple-placed-offer',
          // worked out again on the graph as it is now: the item may have been deleted or its
          // channels patched while the toast was up
          handler: () => {
            const now = placedOffer(placed);
            if (!now) return;
            placedPatch.value = now;
            placedPatchOpen.value = true;
          },
        },
      ],
    });
  },
);

function placeAnswered(answer) {
  const resolve = placeResolve;
  placeResolve = null;
  resolve?.(answer ?? CANCELLED);
}

// "Add channels from template…" in the inspector (issue #325): the same dialog as adding an item,
// on the item's own variant, and the picked channels are appended to the item in one request.
async function addChannelsFromTemplate(device) {
  if (device?.kind !== 'plot_element') return;
  const itemType = device.attributes?.element_type || device.attributes?.preset_id;
  const place = await askChannels(itemType, device.name, device.attributes?.channel_template?.variant_id);
  if (!place || place === CANCELLED) return;
  try {
    await graph.placeItem(jobId, { ...place, element_id: legacyId(device) });
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// A plot object (performer, table, riser, ...) is a plot element: it has a position and size and
// can be linked to a channel or device, but it is not gear. It is placed in the middle of the stage.
// Gear on the plot (speakers, cameras, projectors, lights, mixers ...) is an element linked to a
// device: an unplaced device of the type is taken, else one is made for types that need it. A
// speaker also gets the coverage it throws, which feeds the sound coverage layer.
async function addGearElement(gear) {
  const centre = stageCentre(plotFrame.frame.value, Math.max(gear.w, gear.h));
  // a mic or DI asks for its channel(s) first; closing the dialog adds nothing
  const place = await askChannels(gear.type, objectLabel(gear));
  if (place === CANCELLED) return;
  try {
    const placed = new Set(stagePlot.elements.map((e) => e.linked_device_id).filter(Boolean));
    // `reuse: false` kinds (several share the generic `other` type) always get a device of their own
    let device = gear.deviceType && gear.reuse !== false
      ? graph.devices.find((d) => d.kind === gear.deviceType && d.legacy_ref?.startsWith('device:') && !placed.has(legacyId(d)))
      : null;
    if (!device && gear.createDevice) {
      const count = graph.devices.filter((d) => d.kind === gear.deviceType).length;
      device = await graph.createAudioDevice(jobId, {
        name: `${objectLabel(gear)} ${count + 1}`,
        device_type: gear.deviceType,
      });
    }
    const created = await stagePlot.createElement(jobId, {
      element_type: gear.type,
      label: device?.name || objectLabel(gear),
      position_x: centre.x,
      position_y: centre.y,
      rotation: gear.rotation ?? 0,
      width_cm: gear.w,
      depth_cm: gear.h,
      linked_device_id: device ? legacyId(device) : null,
      stack_order: nextStackOrder(),
      ...(gear.coverageAngle ? { coverage_angle_h: gear.coverageAngle, coverage_distance_m: gear.coverageDistance } : {}),
    }, place);
    graph.selectedDeviceId = stagePlot.nodeOf(created.id)?.id || null;
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// A Stockwire catalog device (e.g. a DXS15 in the "Speakers" category) is gear with no plot
// presence, so the acoustic model cannot see it. Converting it makes a speaker element linked to
// the device: the element carries the classification and any data the user filled in, while the
// server reads the rest from the device's Stockwire product.
const convertOpen = ref(false);
const convertDevice = ref(null);
function openSpeakerConvert(device) {
  convertDevice.value = device;
  convertOpen.value = true;
}

async function convertSpeaker(payload) {
  const device = convertDevice.value;
  if (!device) return;
  const { element_type, ...specs } = payload;
  const gear = objectType(element_type) || {};
  const centre = stageCentre(plotFrame.frame.value, Math.max(gear.w || 60, gear.h || 60));
  try {
    const created = await stagePlot.createElement(jobId, {
      element_type,
      label: device.name,
      // keep where the device already is on the plan, its turn and size; only fill in what is missing
      ...convertedElementPlacement(device, gear, centre),
      linked_device_id: legacyId(device),
      ...specs,
    });
    graph.selectedDeviceId = stagePlot.nodeOf(created.id)?.id || null;
    await plotFrame.loadCoverage();
    // close only on success: a failed save leaves the dialog open with the entered values
    convertOpen.value = false;
    convertDevice.value = null;
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

async function addObject(object) {
  const centre = stageCentre(plotFrame.frame.value, Math.max(object.w, object.h));
  // a performer brings a vocal channel by default (its template); other objects have none
  const place = await askChannels(object.type, objectLabel(object));
  if (place === CANCELLED) return;
  try {
    const created = await stagePlot.createElement(jobId, {
      element_type: object.type,
      label: objectLabel(object),
      position_x: centre.x,
      position_y: centre.y,
      width_cm: object.w,
      depth_cm: object.h,
      stack_order: nextStackOrder(),
    }, place);
    graph.selectedDeviceId = stagePlot.nodeOf(created.id)?.id || null;
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

const OUTLET_ICON = stagePlotIcon('outlet');

// A preset instance stores only its id plus overrides; the definition (icon, default colour and
// size) stays in the catalogue, so editing this item never changes any other one. New items go on
// top of the current stack so a laptop placed "on" a desk is visible immediately.
const nextStackOrder = () =>
  Math.max(0, ...graph.devices.map((d) => Number(d.attributes?.stack_order) || 0)) + 1;

async function addPreset(p) {
  // the outlet is a real venue outlet (power management), not a plot item
  if (p.id === OUTLET_PRESET_ID) return addOutletOnMap();
  const centre = stageCentre(plotFrame.frame.value, Math.max(p.w, p.h));
  const place = await askChannels(p.id, t(p.labelKey));
  if (place === CANCELLED) return;
  try {
    const created = await stagePlot.createElement(jobId, {
      element_type: p.id,
      preset_id: p.id,
      label: t(p.labelKey),
      position_x: centre.x,
      position_y: centre.y,
      rotation: p.rotation,
      width_cm: p.w,
      depth_cm: p.h,
      color: presetColor(p),
      directional: p.directional,
      scale: 1,
      stack_order: nextStackOrder(),
    }, place);
    graph.selectedDeviceId = stagePlot.nodeOf(created.id)?.id || null;
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// Import brings in what was made elsewhere: today a fixture patch (CSV, or an MVR export from
// Capture, MA, Vectorworks or WYSIWYG). Fixtures land in the lights editor like added ones.
async function importFixturesFile(event) {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file) return;
  importing.value = true;
  try {
    const result = await graph.importFixtures(jobId, file);
    $q.notify({
      type: result.errors?.length ? 'warning' : 'positive',
      message: result.errors?.length
        ? `${t('workspace.imported', { n: result.created })} ${t('workspace.importSkipped', { n: result.errors.length, why: result.errors.slice(0, 3).map((e) => e.message || e.error || e).join('; ') })}`
        : t('workspace.imported', { n: result.created }),
    });
    scheduleChecks();
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  } finally {
    importing.value = false;
  }
}

function startBaseImport(kind) {
  baseImportKind.value = kind;
  baseImportListId.value = channelListOptions.value[0]?.value || null;
  baseImportFile.value = null;
  existingBaseFiles.value = [];
  baseImportOpen.value = true;
  loadExistingBase();
}

function onBaseFile(event) {
  baseImportFile.value = event.target.files?.[0] || null;
  event.target.value = '';
}

async function loadExistingBase() {
  if (!baseImportListId.value) {
    existingBaseFiles.value = [];
    return;
  }
  try {
    existingBaseFiles.value = await graph.listBaseFiles(baseImportListId.value);
  } catch {
    existingBaseFiles.value = [];
  }
}

async function uploadBaseFile() {
  if (!baseImportListId.value || !baseImportFile.value) return;
  baseUploading.value = true;
  try {
    await graph.uploadBaseFile(baseImportListId.value, baseImportKind.value, baseImportFile.value);
    $q.notify({ type: 'positive', message: t('workspace.baseImported') });
    baseImportOpen.value = false;
    await loadExistingBase();
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    baseUploading.value = false;
  }
}

async function removeBaseFile(kind) {
  if (!baseImportListId.value) return;
  try {
    await graph.deleteBaseFile(baseImportListId.value, kind);
    await loadExistingBase();
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

function startWwbImport() {
  wwbListId.value = wwbListId.value || channelListOptions.value[0]?.value || null;
  if (!wwbListId.value) {
    $q.notify({ type: 'warning', message: t('workspace.noChannelList') });
    return;
  }
  wwbPickOpen.value = true;
}

function chooseWwbFile() {
  wwbFileInput.value?.click();
}

async function onWwbFile(event) {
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
    wwbPickOpen.value = false;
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

async function confirmWwbImport() {
  if (!wwbParseFile.value || !wwbListId.value) return;
  wwbImporting.value = true;
  try {
    const mapping = wwbMapping.value
      .filter((item) => item.channelId)
      .map((item) => ({ row: item.row, channel_id: item.channelId }));
    const data = await graph.importWwb(wwbListId.value, wwbParseFile.value, mapping);
    const parts = [
      t('channels.wwbImportedUpdated', { count: data.updated, total: data.rows }),
    ];
    if (data.unmatched?.length) {
      parts.push(t('channels.wwbImportUnmatched', { count: data.unmatched.length }));
    }
    $q.notify({ type: 'positive', message: parts.join(' · ') });
    wwbParseOpen.value = false;
    graph.fetchGraph(jobId);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    wwbImporting.value = false;
    wwbParseFile.value = null;
  }
}

async function requestBooking(device) {
  try {
    await graph.requestStockwireBooking(jobId, device.id);
    $q.notify({ type: 'positive', message: t('workspace.requestSent', { name: device.name }) });
  } catch (err) {
    const message =
      err.response?.status === 409
        ? t('workspace.requestNoJob')
        : `${t('workspace.requestFailed')}: ${errorText(err)}`;
    $q.notify({ type: 'negative', message });
  }
}

// Copy a placeable object (gear, stage plot element) next to the original and select the copy. The
// create goes through the same batch route as adding gear, so the copy is realtime-synced to other
// clients like any new device.
// A plot item with a channel template asks like an add, starting on the original's variant: the copy
// is a second set of inputs (its own new or empty channels), never the original's channels.
async function duplicateDevice(device) {
  if (!device || isVirtual(device)) return;
  const body = duplicateDevicePayload(device, t('workspace.duplicateName', { name: device.name }));
  let place = null;
  if (device.kind === 'plot_element') {
    const itemType = device.attributes?.element_type || device.attributes?.preset_id;
    place = await askChannels(itemType, device.name, device.attributes?.channel_template?.variant_id);
    if (place === CANCELLED) return;
    // a copy with no channels has no variant (the place endpoint sets it when channels are made)
    if (!place) delete body.attributes.channel_template;
  }
  try {
    const created = place
      ? await graph.placeItem(jobId, { ...place, element: body })
      : (await graph.createDevices(jobId, [body]))[0];
    graph.selectedDeviceId = created.id;
    scheduleChecks();
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// A plot item with channels asks what happens to them (issue #323): delete them too (the default:
// the item brought them) or keep them in the list, on no item. Either way it is one request.
function removeDevice(device) {
  const owned = device.kind === 'plot_element' ? elementChannelIds(device.attributes) : [];
  const count = owned.length
    ? graph.devices.filter((d) => d.kind === 'channel' && owned.includes(legacyId(d))).length
    : 0;
  $q.dialog({
    title: t('workspace.remove'),
    message: count ? t('placeItem.deleteQuestion', { name: device.name, n: count }) : device.name,
    ...(count
      ? {
          options: {
            type: 'radio',
            model: 'delete',
            items: [
              { label: t('placeItem.deleteChannels'), value: 'delete' },
              { label: t('placeItem.keepChannels'), value: 'keep' },
            ],
          },
        }
      : {}),
    cancel: true,
    persistent: true,
  }).onOk(async (choice) => {
    try {
      await graph.deleteDevice(jobId, device.id, { channels: count ? choice : 'keep' });
      graph.selectedDeviceId = null;
      scheduleChecks();
    } catch (err) {
      if (!isRevisionConflict(err)) {
        $q.notify({ type: 'negative', message: t('workspace.removeFail') });
      }
    }
  });
}

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey, true);
  window.removeEventListener('keyup', onKey, true);
  window.removeEventListener('blur', releaseSpace);
});

watch(
  () => graph.edges.length,
  () => scheduleChecks(),
);

// The acoustics dialog needs the level result (its summary) while it is open, even with the layer
// off; its sub coupling follows where the subs stand.
const acousticsOpen = ref(false);
watch(acousticsOpen, (open) => {
  plotFrame.needCoverage.value = open;
});
const acousticsPlotKey = computed(() =>
  graph.devices
    .filter((d) => d.attributes?.element_type === 'speaker_sub')
    .map((d) => [d.id, d.canvas_x_cm, d.canvas_y_cm, d.canvas_elevation_cm, d.size_z_cm, d.canvas_pitch, d.canvas_roll].join(':'))
    .join('|'),
);

// Coverage comes from the placed speakers and cameras, so it is recomputed when they change.
let coverageTimer = null;
watch(
  () =>
    graph.devices
      .filter((d) => d.canvas_x_cm != null)
      .map((d) => [d.id, d.canvas_x_cm, d.canvas_y_cm, d.canvas_rotation, d.revision].join(':'))
      .join('|'),
  () => {
    clearTimeout(coverageTimer);
    coverageTimer = setTimeout(() => {
      plotFrame.loadCoverage();
      plotFrame.loadCameraSpecs();
    }, 400);
  },
);

// fetchGraph reports its own failure in graph.error (shown as a banner with a retry); the stage
// frame reports its own too.
async function loadWorkspace() {
  await Promise.all([graph.fetchGraph(jobId), plotFrame.load()]);
}

onMounted(async () => {
  // capture phase: Quasar buttons stop Space from bubbling when one has focus
  window.addEventListener('keydown', onKey, true);
  window.addEventListener('keyup', onKey, true);
  window.addEventListener('blur', releaseSpace);
  try {
    const { data } = await api.get(`/jobs/${jobId}`);
    job.value = data;
  } catch (err) {
    $q.notify({ type: 'warning', message: `${t('workspace.jobLoadFailed')}: ${errorText(err)}` });
  }
  refreshFromStockwire();
  // ?view= opens a mode directly (the old page URLs redirect here with it); otherwise the mode
  // this browser used last
  const wanted = modeTabs.value.find((m) => m.value === route.query.view)?.value;
  try {
    graph.setMode(wanted || localStorage.getItem(modeKey) || 'canvas');
  } catch {
    graph.setMode(wanted || 'canvas');
  }
  graph.selectedDeviceId = null;
  await loadWorkspace();
  fitCanvas();
  scheduleChecks();
  socket.connect();
});
</script>

<style scoped>
/* Header layout. The title block used to be a bare `.col` (flex-basis 0) beside ~9 action buttons
   in one wrapping row, so at tablet/narrow-desktop widths the buttons claimed the line and the
   title was squeezed into a one-word-per-line column. Now the title has a real minimum basis
   (18rem): when the actions no longer fit beside it, the actions row wraps onto its own line
   under the title instead of crushing it. Both blocks wrap internally, so nothing scrolls
   horizontally. */
.job-header {
  gap: 8px 12px;
}
/* the plot tools folded away on phones; elsewhere they are plain toolbar items */
.canvas-toolbar__more {
  display: contents;
}
.job-header__title {
  flex: 1 1 18rem;
  min-width: 0;
}
.job-header__actions {
  flex: 0 1 auto;
  flex-wrap: wrap;
  gap: 4px;
}
/* Stacked below Quasar's lg breakpoint (1440px; AGENTS §10 prefers $q.screen over px media
   queries): the actions take the full row under the title. */
.job-header--stacked .job-header__actions {
  flex: 1 1 100%;
}
.inspector-sticky {
  position: sticky;
  top: 8px;
  max-height: calc(100vh - 16px);
  overflow-y: auto;
}
</style>
