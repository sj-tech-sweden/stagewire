<template>
  <div data-testid="rigging-editor">
    <PowerPanel
      :job-id="jobId"
      :venue-id="venueId"
      @changed="onPowerChanged"
    />
    <div
      v-if="summary?.errors?.length"
      class="text-negative q-mb-md"
      data-testid="rigging-errors"
    >
      <div class="text-subtitle2">
        {{ t('workspace.errorsTitle') }}
      </div>
      <div
        v-for="e in summary.errors"
        :key="e"
      >
        {{ e }}
      </div>
    </div>

    <!-- trim heights above the roof over what hangs on a point (#269): the plan still works, so
         these are warnings, not errors -->
    <div
      v-if="summary?.warnings?.length"
      class="text-warning q-mb-md"
      data-testid="rigging-warnings"
    >
      <div
        v-for="w in summary.warnings"
        :key="w"
      >
        {{ w }}
      </div>
    </div>

    <div class="row q-col-gutter-md">
      <div class="col-12 col-md-5">
        <div class="row items-center q-mb-sm">
          <div class="text-subtitle1 col">
            {{ t('rigging.trusses') }}
          </div>
          <q-btn
            flat
            no-caps
            icon="add"
            data-edit
            :label="t('workspace.addTruss')"
            data-testid="add-truss"
            @click="addPoint"
          />
        </div>
        <div
          v-if="!points.length"
          class="text-grey-6"
        >
          {{ t('workspace.noTrusses2') }}
        </div>
        <q-card
          v-for="point in points"
          :key="point.id"
          flat
          bordered
          class="q-mb-sm"
          :class="{ 'truss-card--selected': point.id === graph.selectedDeviceId }"
          :data-selected="point.id === graph.selectedDeviceId ? 'true' : 'false'"
          data-testid="truss-card"
          @click="graph.selectedDeviceId = point.id"
        >
          <q-card-section class="q-pa-sm">
            <div class="row q-col-gutter-xs items-center">
              <q-input
                :model-value="point.name"
                class="col-12 col-sm-6"
                dense
                outlined
                :label="t('workspace.trussName')"
                data-testid="truss-name"
                @change="(v) => save(point, { name: v })"
              />
              <q-input
                :model-value="point.attributes.weight_capacity_kg"
                class="col-6 col-sm-3"
                dense
                outlined
                type="number"
                :label="t('workspace.capacity')"
                data-testid="truss-capacity"
                @change="(v) => saveAttr(point, 'weight_capacity_kg', v === '' ? null : Number(v))"
              />
              <q-input
                :model-value="point.attributes.trim_height_cm"
                class="col-6 col-sm-3"
                dense
                outlined
                type="number"
                :label="t('workspace.trimHeight')"
                :hint="summaryPoint(point.id)?.headroom_cm != null
                  ? t('rigging.headroom', { m: (summaryPoint(point.id).headroom_cm / 100).toFixed(2) })
                  : undefined"
                data-testid="truss-trim"
                @change="(v) => saveAttr(point, 'trim_height_cm', v === '' ? null : Number(v))"
              />
            </div>
            <div class="row items-center q-mt-xs">
              <q-linear-progress
                v-if="summaryPoint(point.id)?.percent != null"
                class="col"
                size="10px"
                :value="Math.min(1, summaryPoint(point.id).percent / 100)"
                :color="summaryPoint(point.id).over ? 'negative' : 'positive'"
              />
              <div
                class="text-caption q-ml-sm"
                :class="{ 'text-negative': summaryPoint(point.id)?.over }"
                data-testid="truss-load"
              >
                {{ t('workspace.loadKg') }}: {{ summaryPoint(point.id)?.load_kg ?? 0 }} kg
              </div>
              <!-- the same selection as the plot's (#383): open it there, drawing it first when it has
                   no shape yet (editors; a viewer can only look at one already drawn) -->
              <q-btn
                v-if="!venueId"
                flat
                dense
                round
                icon="map"
                :disable="!auth.canEdit && !shapeOf(point)"
                :aria-label="t('workspace.showOnPlot')"
                data-testid="truss-show-on-plot"
                @click.stop="emit('show-on-plot', point.id)"
              >
                <q-tooltip>{{ t('workspace.showOnPlot') }}</q-tooltip>
              </q-btn>
              <q-btn
                flat
                dense
                round
                color="negative"
                icon="delete"
                data-edit
                :aria-label="t('workspace.remove')"
                @click.stop="removeNode(point)"
              />
            </div>
          </q-card-section>
        </q-card>
      </div>

      <div class="col-12 col-md-7">
        <div class="row items-center q-mb-sm">
          <div class="text-subtitle1 col">
            {{ t('rigging.tree') }}
          </div>
          <q-btn
            flat
            no-caps
            icon="add"
            data-edit
            :label="t('workspace.addPowerNode')"
            data-testid="add-power-node"
            @click="openCreate"
          />
        </div>
        <div
          v-if="!tree.length"
          class="text-grey-6"
        >
          {{ t('workspace.noPower') }}
        </div>
        <q-list
          v-else
          bordered
          separator
          data-testid="power-tree"
        >
          <!-- a click on the row's text selects the node's graph node, the same selection as the
               stage plot (#324, #382): picked here it is picked there, and the other way round. Not
               the name field or the buttons: editing or deleting a node is not picking it. -->
          <q-item
            v-for="node in tree"
            :key="node.id"
            :active="!!graphNode(node.id) && graphNode(node.id).id === graph.selectedDeviceId"
            active-class="power-node--selected"
            data-testid="power-node"
            :data-selected="graphNode(node.id)?.id === graph.selectedDeviceId ? 'true' : 'false'"
            :style="{ paddingLeft: `${16 + node.depth * 20}px` }"
          >
            <q-item-section
              class="cursor-pointer"
              data-testid="power-node-pick"
              @click="graphNode(node.id) && (graph.selectedDeviceId = graphNode(node.id).id)"
            >
              <q-item-label>
                <q-input
                  :model-value="node.name"
                  dense
                  borderless
                  data-testid="power-name"
                  @click.stop
                  @change="(v) => saveByNodeId(node.id, { name: v })"
                />
              </q-item-label>
              <q-item-label caption>
                {{ kindLabel(node.kind) }}
                <span v-if="node.feed_connector">· {{ connectorLabel(node.feed_connector) }}</span>
                <span v-if="graphNode(node.id)?.attributes?.outputs?.length">
                  · {{ outputsLabel(graphNode(node.id).attributes.outputs, connectorLabel) }}
                </span>
                <span v-if="venueOutletsOf(node.id).length">
                  · {{ t('workspace.venueSourceOf', { outlets: venueOutletsOf(node.id).join(', ') }) }}
                </span>
                <span v-if="graphNode(node.id)?.attributes?.length_m">
                  · {{ graphNode(node.id).attributes.length_m }} m
                </span>
                <span v-if="node.percent != null">· {{ node.percent }}%</span>
              </q-item-label>
            </q-item-section>
            <q-item-section side>
              <q-badge
                :color="loadStatusColor(node.status)"
                :label="statusLabel(node.status)"
              />
            </q-item-section>
            <q-item-section side>
              <div class="row no-wrap">
                <!-- placing a node that is not on the plot yet is an edit; a viewer can still look -->
                <q-btn
                  v-if="graphNode(node.id) && !venueId"
                  flat
                  dense
                  round
                  icon="map"
                  :disable="!auth.canEdit && graphNode(node.id).canvas_x_cm == null"
                  :aria-label="t('workspace.showOnPlot')"
                  data-testid="power-show-on-plot"
                  @click.stop="emit('show-on-plot', graphNode(node.id).id)"
                >
                  <q-tooltip>{{ t('workspace.showOnPlot') }}</q-tooltip>
                </q-btn>
                <q-btn
                  flat
                  dense
                  round
                  icon="tune"
                  :aria-label="t('workspace.editNode')"
                  data-testid="power-edit"
                  @click="openEdit(node)"
                />
                <q-btn
                  v-if="node.kind !== 'source' && node.parent_id"
                  flat
                  dense
                  round
                  icon="cable"
                  :aria-label="t('workspace.addExtension')"
                  data-testid="power-add-extension"
                  @click="openExtension(node)"
                />
                <q-btn
                  v-if="node.kind !== 'source'"
                  flat
                  dense
                  round
                  icon="call_merge"
                  :aria-label="t('workspace.addFeed')"
                  @click="openFeed(node)"
                />
                <q-btn
                  flat
                  dense
                  round
                  color="negative"
                  icon="delete"
                  data-edit
                  :aria-label="t('workspace.remove')"
                  @click="removeById(node.id, node.name)"
                />
              </div>
            </q-item-section>
          </q-item>
        </q-list>
      </div>
    </div>

    <div
      v-if="feeds.length || thresholdTouched"
      class="q-mt-lg"
      data-testid="long-feeds"
    >
      <div class="row items-center q-gutter-sm q-mb-xs">
        <div class="text-subtitle1">
          {{ t('workspace.longFeeds') }}
        </div>
        <q-input
          v-model.number="threshold"
          dense
          outlined
          type="number"
          min="1"
          style="width: 130px"
          :label="t('workspace.feedThreshold')"
          @update:model-value="thresholdTouched = true"
        />
      </div>
      <div class="text-caption text-grey-6 q-mb-xs">
        {{ t('workspace.longFeedsHint') }}
      </div>
      <q-list
        bordered
        separator
      >
        <q-item
          v-for="feed in feeds"
          :key="feed.node.id"
          data-testid="long-feed"
        >
          <q-item-section>
            {{ feed.parent.name }} → {{ feed.node.name }}
            <q-item-label caption>
              {{ feed.metres }} m
            </q-item-label>
          </q-item-section>
          <q-item-section side>
            <q-btn
              no-caps
              color="primary"
              icon="cable"
              :label="t('workspace.suggestExtension', { n: feed.length })"
              @click="insertExtension(feed.node, { length_m: feed.length })"
            />
          </q-item-section>
        </q-item>
      </q-list>
    </div>

    <div class="text-subtitle1 q-mt-lg q-mb-sm">
      {{ t('workspace.loadsTitle') }}
    </div>
    <div
      v-if="unplugged.length"
      class="row items-center q-gutter-sm q-mb-sm"
      data-testid="plug-all"
    >
      <q-badge
        color="warning"
        text-color="black"
        :label="`${t('workspace.unplugged')}: ${unplugged.length}`"
      />
      <span class="text-caption">
        {{ t('workspace.cableC13') }}: {{ c13Needed }}
      </span>
      <q-select
        v-model="plugTarget"
        dense
        outlined
        emit-value
        map-options
        style="min-width: 200px"
        :options="plugNodeOptions"
        :label="t('workspace.plugAll')"
        data-testid="plug-all-node"
      />
      <q-btn
        color="primary"
        no-caps
        icon="power"
        :disable="!plugTarget"
        :label="t('workspace.save')"
        data-testid="plug-all-go"
        @click="plugAll"
      />
    </div>
    <div
      v-if="!loads.length"
      class="text-grey-6"
    >
      {{ t('workspace.noLoads') }}
    </div>
    <q-list
      v-else
      bordered
      separator
      data-testid="load-list"
    >
      <!-- On a phone a load is stacked: what it is and its cable first, then its status badges,
           then the three pickers one under the other at full width (the sections are reordered
           with `order`, since in a row they would squeeze the pickers to nothing). -->
      <q-item
        v-for="load in loads"
        :key="`${load.kind}:${load.load_id}`"
        :class="{ 'column items-stretch': $q.screen.lt.sm }"
        data-testid="load-row"
      >
        <q-item-section
          class="col-12 col-sm-3"
          :style="$q.screen.lt.sm ? { order: 1 } : null"
        >
          <q-item-label>{{ load.label }}</q-item-label>
          <q-item-label caption>
            {{ load.weight_kg ?? '–' }} kg · {{ load.power_w ?? '–' }} W
          </q-item-label>
          <q-item-label
            caption
            data-testid="load-cable"
          >
            {{ powerInletLabel(graphNode(load.id)?.attributes?.power_inlet) }}
            <template v-if="isPassive(load)" />
            <span v-else-if="load.power_node_id">· {{ cableFor(graphNode(load.id)?.attributes?.power_inlet, connectorLabel(load.power_connector)) }}</span>
            <span v-else>· {{ t('workspace.notPlugged') }}</span>
          </q-item-label>
        </q-item-section>
        <q-item-section :style="$q.screen.lt.sm ? { order: 3, paddingTop: '8px' } : null">
          <div class="row q-col-gutter-xs">
            <q-select
              :model-value="load.rigging_point_id"
              class="col-12 col-sm-4"
              dense
              outlined
              clearable
              emit-value
              map-options
              :options="pointOptions"
              :label="t('workspace.loadHang')"
              data-testid="load-point"
              @update:model-value="(v) => assign(load, { rigging_point_id: v || null })"
            />
            <q-select
              v-if="!isPassive(load)"
              :model-value="load.power_node_id"
              class="col-12 col-sm-4"
              dense
              outlined
              clearable
              emit-value
              map-options
              :options="parentOptions"
              :label="t('workspace.loadPlug')"
              data-testid="load-node"
              @update:model-value="(v) => assign(load, { power_node_id: v || null, power_connector: v ? load.power_connector || connectorsOf(v)[0]?.value || '' : '' })"
            />
            <q-select
              v-if="!isPassive(load)"
              :model-value="load.power_connector || null"
              class="col-12 col-sm-4"
              dense
              outlined
              emit-value
              map-options
              :disable="!load.power_node_id"
              :options="connectorsOf(load.power_node_id)"
              :label="t('workspace.loadConnector')"
              data-testid="load-connector"
              @update:model-value="(v) => assign(load, { power_connector: v })"
            />
          </div>
        </q-item-section>
        <q-item-section
          side
          :style="$q.screen.lt.sm ? { order: 2, paddingLeft: 0, alignItems: 'flex-start' } : null"
        >
          <div :class="$q.screen.lt.sm ? 'row q-gutter-xs' : 'column items-end q-gutter-xs'">
            <q-badge
              v-if="!isPassive(load)"
              :color="loadStatusColor(load.power_status)"
              :label="`${t('workspace.powerWord')}: ${statusLabel(load.power_status)}`"
              data-testid="load-power-status"
            />
            <q-badge
              v-if="load.weight_kg || load.rigging_point_id"
              :color="loadStatusColor(load.rigging_status === 'none' ? 'unpowered' : load.rigging_status)"
              :label="`${t('workspace.riggingWord')}: ${t(`workspace.riggingStatus.${load.rigging_status}`)}`"
              data-testid="load-rigging-status"
            />
          </div>
        </q-item-section>
      </q-item>
    </q-list>

    <q-dialog
      v-model="createOpen"
      :maximized="$q.screen.lt.sm"
    >
      <q-card style="width: 640px; max-width: 100vw">
        <q-card-section class="text-h6">
          {{ t('workspace.addPowerNode') }}
        </q-card-section>
        <q-card-section class="q-pt-none row q-col-gutter-sm">
          <q-input
            v-model="form.name"
            class="col-12 col-sm-6"
            dense
            outlined
            :label="t('workspace.trussName')"
            data-testid="new-power-name"
          />
          <q-select
            v-model="form.kind"
            class="col-12 col-sm-6"
            dense
            outlined
            emit-value
            map-options
            :options="kindOptions"
            :label="t('workspace.powerKind')"
            data-testid="new-power-kind"
          />
          <q-select
            v-if="form.kind === 'source' && outlets.length"
            v-model="form.venue_outlet_id"
            class="col-12"
            dense
            outlined
            clearable
            emit-value
            map-options
            :options="outletOptions"
            :label="t('workspace.sourceFromOutlet')"
            data-testid="new-power-outlet"
            @update:model-value="pickOutlet"
          />
          <q-input
            v-if="form.kind === 'extension'"
            v-model.number="form.length_m"
            class="col-12 col-sm-6"
            dense
            outlined
            type="number"
            min="0"
            :label="t('workspace.extensionLength')"
            data-testid="new-power-length"
          />
          <StockwireProductPicker
            v-if="form.kind === 'extension'"
            :model-value="null"
            class="col-12 col-sm-6"
            :label="t('workspace.extensionFrom')"
            @update:model-value="(p) => pickProduct(form, p)"
          />
          <q-select
            v-if="form.kind !== 'source'"
            v-model="form.parent_id"
            class="col-12 col-sm-6"
            dense
            outlined
            emit-value
            map-options
            :options="parentOptions"
            :label="t('workspace.powerParent')"
            data-testid="new-power-parent"
          />
          <ConnectorSelect
            v-if="form.kind === 'source'"
            v-model="form.feed_connector"
            power
            class="col-12 col-sm-6"
            :label="t('workspace.powerFeed')"
            data-testid="new-power-feed"
          />
          <q-select
            v-else
            v-model="form.feed_connector"
            class="col-12 col-sm-6"
            dense
            outlined
            emit-value
            map-options
            :options="connectorsOf(form.parent_id)"
            :label="t('workspace.powerFeed')"
            data-testid="new-power-feed"
          />
          <q-input
            v-model.number="form.rating_amps"
            class="col-6"
            dense
            outlined
            type="number"
            :label="t('workspace.powerRating')"
          />
          <q-select
            v-model="form.phase"
            class="col-6"
            dense
            outlined
            clearable
            emit-value
            :options="['L1', 'L2', 'L3']"
            :label="t('workspace.outputPhase')"
          />
          <div class="col-12">
            <OutputsField
              v-model="form.outputs"
              :connectors="allConnectors"
            />
          </div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            no-caps
            :label="t('common.cancel')"
          />
          <AsyncBtn
            color="primary"
            no-caps
            :label="t('workspace.save')"
            data-testid="create-power-save"
            :action="createNode"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog
      v-model="editOpen"
      :maximized="$q.screen.lt.sm"
    >
      <q-card style="width: 640px; max-width: 100vw">
        <q-card-section class="text-h6">
          {{ editing?.name }}
        </q-card-section>
        <q-card-section class="q-pt-none row q-col-gutter-sm">
          <q-input
            v-model="editForm.name"
            class="col-12 col-sm-6"
            dense
            outlined
            :label="t('workspace.trussName')"
            data-testid="edit-power-name"
          />
          <q-select
            v-model="editForm.kind"
            class="col-12 col-sm-6"
            dense
            outlined
            emit-value
            map-options
            :options="kindOptions"
            :label="t('workspace.powerKind')"
            data-testid="edit-power-kind"
          />
          <div class="col-12 row items-start q-gutter-xs">
            <NotesDisplay
              v-if="editForm.notes"
              class="col"
              :notes="editForm.notes"
              :rows="3"
            />
            <q-btn
              dense
              flat
              no-caps
              size="sm"
              :icon="editForm.notes ? 'edit' : 'add'"
              :label="editForm.notes ? undefined : t('workspace.nodeNotes')"
              :aria-label="t('workspace.editNotes')"
              data-testid="rigging-edit-notes"
              @click="riggingNotesOpen = true"
            />
          </div>
          <template v-if="editing?.kind !== 'source'">
            <q-select
              v-model="editForm.parent_id"
              class="col-12 col-sm-5"
              dense
              outlined
              emit-value
              map-options
              :options="parentOptions.filter((o) => o.value !== editing?.id)"
              :label="t('workspace.moveTo')"
              data-testid="edit-power-parent"
            />
            <q-select
              v-model="editForm.feed_connector"
              class="col-8 col-sm-4"
              dense
              outlined
              emit-value
              map-options
              :options="connectorsOf(editForm.parent_id)"
              :label="t('workspace.powerFeed')"
            />
            <q-select
              v-model="editForm.phase"
              class="col-4 col-sm-3"
              dense
              outlined
              clearable
              emit-value
              :options="['L1', 'L2', 'L3']"
              :label="t('workspace.outputPhase')"
            />
          </template>
          <div
            v-if="editing?.kind !== 'source' && feedEdges.length"
            class="col-12"
            data-testid="feed-list"
          >
            <div class="text-caption text-grey-6">
              {{ t('workspace.feedsOf') }}
            </div>
            <div
              v-for="feed in feedEdges"
              :key="feed.id"
              class="row items-center"
            >
              <div class="col">
                {{ nodeName(feed.src_device_id) }}
                <span class="text-caption text-grey-6">
                  {{ feed.attributes?.connector ? connectorLabel(feed.attributes.connector) : '' }}
                  <span v-if="feed.id === primaryFeedId">· {{ t('workspace.primaryFeed') }}</span>
                </span>
              </div>
              <q-btn
                flat
                dense
                no-caps
                color="negative"
                icon="link_off"
                data-edit
                :label="t('workspace.disconnect')"
                data-testid="feed-disconnect"
                @click="disconnect(feed)"
              />
            </div>
          </div>
          <q-input
            v-if="editForm.kind === 'extension'"
            v-model.number="editForm.length_m"
            class="col-6"
            dense
            outlined
            type="number"
            min="0"
            :label="t('workspace.extensionLength')"
          />
          <q-input
            v-model.number="editForm.rating_amps"
            class="col-6"
            dense
            outlined
            type="number"
            :label="t('workspace.powerRating')"
          />
          <q-toggle
            v-model="editForm.active"
            class="col-6"
            :label="t('workspace.powerActive')"
          />
          <div class="col-12">
            <OutputsField
              v-model="editForm.outputs"
              :connectors="allConnectors"
            />
          </div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            no-caps
            :label="t('common.cancel')"
          />
          <AsyncBtn
            color="primary"
            no-caps
            :label="t('workspace.save')"
            data-testid="edit-power-save"
            :action="saveEdit"
          />
        </q-card-actions>
      </q-card>

      <!-- Shared markdown editor for rigging node notes; nested inside the node edit dialog. -->
      <MarkdownEditorDialog
        v-model="riggingNotesOpen"
        :title="t('workspace.nodeNotes')"
        :value="editForm.notes || ''"
        @save="(text) => (editForm.notes = text)"
      />
    </q-dialog>

    <q-dialog v-model="extOpen">
      <q-card style="width: 480px; max-width: 100vw">
        <q-card-section class="text-h6">
          {{ t('workspace.addExtension') }}: {{ editing?.name }}
        </q-card-section>
        <q-card-section class="q-pt-none">
          <q-input
            v-model.number="extForm.length_m"
            dense
            outlined
            type="number"
            min="0"
            class="q-mb-sm"
            :label="t('workspace.extensionLength')"
            data-testid="ext-length"
          />
          <q-input
            v-model="extForm.name"
            dense
            outlined
            class="q-mb-sm"
            :label="t('workspace.trussName')"
          />
          <StockwireProductPicker
            :model-value="null"
            :label="t('workspace.extensionFrom')"
            @update:model-value="(p) => pickProduct(extForm, p)"
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            no-caps
            :label="t('common.cancel')"
          />
          <AsyncBtn
            color="primary"
            no-caps
            :label="t('workspace.save')"
            data-testid="ext-save"
            :action="() => insertExtension(editing)"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="feedOpen">
      <q-card style="width: 480px; max-width: 100vw">
        <q-card-section class="text-h6">
          {{ t('workspace.addFeed') }}: {{ editing?.name }}
        </q-card-section>
        <q-card-section class="q-pt-none">
          <q-select
            v-model="feedForm.parent_id"
            dense
            outlined
            emit-value
            map-options
            class="q-mb-sm"
            :options="parentOptions.filter((o) => o.value !== editing?.id)"
            :label="t('workspace.feedFrom')"
          />
          <q-select
            v-model="feedForm.feed_connector"
            dense
            outlined
            emit-value
            map-options
            :options="connectorsOf(feedForm.parent_id)"
            :label="t('workspace.powerFeed')"
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            no-caps
            :label="t('common.cancel')"
          />
          <AsyncBtn
            color="primary"
            no-caps
            :disable="!feedForm.parent_id || !feedForm.feed_connector"
            :label="t('workspace.save')"
            :action="addFeed"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </div>
</template>

<script setup>
import AsyncBtn from '@/components/AsyncBtn.vue';
import { apiErrorText } from '@/utils/errors';
import { isRevisionConflict } from '@/utils/graph';
import { computed, onMounted, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { api } from '@/boot/api';
import { useGraphStore } from '@/stores/graph';
import { useAuthStore } from '@/stores/auth';
import OutputsField from '@/components/OutputsField.vue';
import StockwireProductPicker from '@/components/StockwireProductPicker.vue';
import ConnectorSelect from '@/components/ConnectorSelect.vue';
import PowerPanel from '@/components/PowerPanel.vue';
import { onPowerChanged as onPowerChangedElsewhere } from '@/composables/usePowerRealtime';
import NotesDisplay from '@/components/NotesDisplay.vue';
import MarkdownEditorDialog from '@/components/MarkdownEditorDialog.vue';
import { cableFor, loadStatusColor, longFeeds, outputsLabel, powerInletLabel, powerTreeRows } from '@/utils/workspace';
import { shapeOf } from '@/utils/plotRigging';

// A rigging editor serves both a job and a venue's Standard Base Rig: pass `venueId` (and omit
// `jobId`) for a venue. The shared graph store is scoped to the venue by the parent page, so the
// store calls below route to `/venues/{id}/graph/...`; the id passed is only used for the few
// direct API reads that are not yet store-backed.
const props = defineProps({
  jobId: { type: String, default: null },
  venueId: { type: String, default: null },
});
const { t } = useI18n();
const $q = useQuasar();
const graph = useGraphStore();
const auth = useAuthStore();
const scopeId = computed(() => props.venueId || props.jobId);
// The shared power panel fires `changed` when the supply tree is edited. On the job page it is the
// only power panel; on the venue page the parent also needs that event to refresh the canvas outlet
// layer, so forward it alongside this editor's own outlet reload.
const emit = defineEmits(['changed', 'show-on-plot']);
function onPowerChanged() {
  loadOutlets();
  emit('changed');
}
const summary = ref(null);
const catalog = ref([]);
const createOpen = ref(false);
const editOpen = ref(false);
// Rigging node notes editor is the shared MarkdownEditorDialog, nested inside the edit dialog.
const riggingNotesOpen = ref(false);
const feedOpen = ref(false);
const editing = ref(null);
const form = reactive({});
const editForm = reactive({
  name: '',
  notes: '',
  kind: 'distro',
  parent_id: null,
  feed_connector: '',
  phase: null,
  length_m: null,
  rating_amps: null,
  active: true,
  outputs: [],
});
const extOpen = ref(false);
const extForm = reactive({ length_m: 5, name: '', stockwire_product_id: null, stockwire_product_name: null });
const outlets = ref([]);
const threshold = ref(5);
const thresholdTouched = ref(false);
const plugTarget = ref(null);

const outletOptions = computed(() =>
  outlets.value.map((o) => ({ value: o.id, label: `${o.name || o.connector}${o.connector ? ` (${connectorLabel(o.connector)})` : ''}` })),
);

// Where nodes and what feeds them sit on the plot, to suggest extension cords for long feeds.
const feeds = computed(() => {
  const nodes = (summary.value?.nodes || []).map((n) => {
    const g = graphNode(n.id);
    return { ...n, x_cm: g?.canvas_x_cm, y_cm: g?.canvas_y_cm, venue_outlet_id: g?.attributes?.venue_outlet_id };
  });
  return longFeeds(nodes, outlets.value, Number(threshold.value) || 5);
});

// Devices that draw power but are not plugged into a node, and how many IEC C13 cables they need
// (an empty inlet means the default, IEC C13; a fixed cable or powerCON needs no separate lead).
// A passive device (inlet "No power") has nothing to plug in: no node / connector pickers, no power
// status, and it never counts as unplugged. It still has a hang point and a weight.
const isPassive = (load) => load.kind === 'device' && graphNode(load.id)?.attributes?.power_inlet === 'none';
const unplugged = computed(() => loads.value.filter((l) => l.kind === 'device' && !l.power_node_id && !isPassive(l)));
const c13Needed = computed(
  () =>
    unplugged.value.filter((l) => {
      const inlet = graphNode(l.id)?.attributes?.power_inlet;
      return !inlet || inlet === 'iec_c13';
    }).length,
);
const plugNodeOptions = computed(() =>
  parentOptions.value.filter((o) => connectorsOf(o.value).length),
);
const feedForm = reactive({ parent_id: null, feed_connector: '' });

const points = computed(() =>
  graph.devices.filter((d) => d.kind === 'rigging_point').sort((a, b) => a.position - b.position),
);
const tree = computed(() => powerTreeRows(summary.value?.nodes || []));
const loads = computed(() => summary.value?.loads || []);
const kindOptions = ['source', 'distro', 'breakout', 'extension'].map((v) => ({
  value: v,
  label: t(`workspace.kind${v[0].toUpperCase()}${v.slice(1)}`),
}));
const kindLabel = (kind) => kindOptions.find((o) => o.value === kind)?.label || kind;
const allConnectors = computed(() => catalog.value.map((c) => ({ value: c.key, label: c.label })));
const connectorLabel = (key) => catalog.value.find((c) => c.key === key)?.label || key;
const pointOptions = computed(() => points.value.map((p) => ({ value: p.id, label: p.name })));
const nodeOptions = computed(() => tree.value.map((n) => ({ value: n.id, label: n.name })));
// Venue outlets can feed a node too: picking one brings its power group (or the outlet on its
// own) into the tree as a source and feeds from that (see resolveSource).
const outletParents = computed(() =>
  outlets.value
    .filter((o) => o.connector)
    .map((o) => ({
      value: `outlet:${o.id}`,
      label: `${t('workspace.venueOutlet')}: ${o.name || connectorLabel(o.connector)}${o.group_id ? ` · ${groupName(o.group_id)}` : ''}`,
    })),
);
const parentOptions = computed(() => [...nodeOptions.value, ...outletParents.value]);
const groupNames = ref({});
const groupName = (id) => groupNames.value[id] || '';
// The venue outlets a source node stands for: all outlets of its power group, or its one outlet.
const venueOutletsOf = (nodeId) => {
  const attrs = graphNode(nodeId)?.attributes || {};
  return outlets.value
    .filter((o) => (attrs.venue_group_id && o.group_id === attrs.venue_group_id) || (attrs.venue_outlet_id && o.id === attrs.venue_outlet_id))
    .map((o) => o.name || connectorLabel(o.connector));
};
const outletOf = (value) =>
  String(value || '').startsWith('outlet:') ? outlets.value.find((o) => `outlet:${o.id}` === value) : null;

// A parent chosen in a dialog is a node id or `outlet:<id>`; an outlet is turned into the source
// node that stands for it (made on first use) with the outlet's connector.
async function resolveSource(value, connector) {
  const outlet = outletOf(value);
  if (!outlet) return { id: value, connector };
  const { node } = await graph.outletSource(scopeId.value, outlet.id);
  return { id: node.id, connector: outlet.connector };
}
const graphNode = (id) => graph.devices.find((d) => d.id === id);
const summaryPoint = (id) => (summary.value?.points || []).find((p) => p.id === id);

function connectorsOf(nodeId) {
  const outlet = outletOf(nodeId);
  if (outlet) return [{ value: outlet.connector, label: connectorLabel(outlet.connector) }];
  const outputs = graphNode(nodeId)?.attributes?.outputs || [];
  return [...new Set(outputs.map((o) => o.connector))].map((value) => ({
    value,
    label: connectorLabel(value),
  }));
}

const statusLabel = (status) => t(`workspace.status.${status}`, status);

const failed = (err) =>
  $q.notify({
    type: 'negative',
    message: apiErrorText(err),
  });

async function refresh() {
  try {
    summary.value = await graph.fetchRiggingSummary(scopeId.value);
  } catch (err) {
    failed(err);
  }
}

// Only the newest load is applied (loads overlap once socket events reload too; see PowerPanel).
let outletsSeq = 0;
async function loadOutlets() {
  const seq = ++outletsSeq;
  try {
    // A venue's outlets live on the venue; a job resolves them through its assigned venue.
    let nextOutlets;
    let nextNames = null;
    if (props.venueId) {
      nextOutlets = (await api.get(`/venues/${props.venueId}/power-outlets`)).data;
      nextNames = (await api.get(`/venues/${props.venueId}/power-groups`)).data;
    } else {
      nextOutlets = (await api.get(`/jobs/${props.jobId}/power-outlets`)).data;
      const job = (await api.get(`/jobs/${props.jobId}`)).data;
      if (job.venue_id) nextNames = (await api.get(`/venues/${job.venue_id}/power-groups`)).data;
    }
    if (seq !== outletsSeq) return;
    outlets.value = nextOutlets;
    if (nextNames) groupNames.value = Object.fromEntries(nextNames.map((g) => [g.id, g.name]));
  } catch (err) {
    if (seq === outletsSeq) failed(err);
  }
}

onMounted(async () => {
  try {
    catalog.value = (await api.get('/power-connectors')).data;
  } catch (err) {
    failed(err);
  }
  await loadOutlets();
  await refresh();
});
watch(() => [graph.devices.length, graph.edges.length], refresh);
// another client changed the venue's groups or outlets (the page relays the socket event)
onPowerChangedElsewhere(async () => {
  await loadOutlets();
  await refresh();
});

// True when the change was saved; a refused change is reported (a revision conflict has its own
// dialog) and the caller can keep its form open.
async function save(node, changes) {
  try {
    await graph.updateDevice(scopeId.value, node.id, changes);
    await refresh();
    return true;
  } catch (err) {
    if (!isRevisionConflict(err)) failed(err);
    return false;
  }
}
const saveAttr = (node, key, value) => save(node, { attributes: { [key]: value } });
const saveByNodeId = (id, changes) => save(graphNode(id) || { id }, changes);

async function addPoint() {
  try {
    await graph.createRiggingPoint(scopeId.value, { name: `${t('rigging.trusses')} ${points.value.length + 1}` });
    await refresh();
  } catch (err) {
    failed(err);
  }
}

function openCreate() {
  Object.assign(form, {
    name: '',
    kind: tree.value.length ? 'distro' : 'source',
    parent_id: null,
    feed_connector: '',
    phase: null,
    rating_amps: null,
    outputs: [],
    venue_outlet_id: null,
    length_m: null,
    stockwire_product_id: null,
    stockwire_product_name: null,
  });
  createOpen.value = true;
}

async function createNode() {
  try {
    const parent =
      form.kind === 'source' ? { id: null, connector: form.feed_connector } : await resolveSource(form.parent_id, form.feed_connector);
    await graph.createPowerNode(scopeId.value, {
      name: form.name,
      kind: form.kind,
      parent_id: parent.id,
      feed_connector: parent.connector || '',
      phase: form.phase || null,
      rating_amps: form.rating_amps || null,
      outputs: form.outputs,
      venue_outlet_id: form.kind === 'source' ? form.venue_outlet_id || null : null,
      length_m: form.kind === 'extension' ? form.length_m || null : null,
      stockwire_product_id: form.stockwire_product_id,
      stockwire_product_name: form.stockwire_product_name,
    });
    createOpen.value = false;
    await refresh();
  } catch (err) {
    failed(err);
  }
}

function openEdit(node) {
  editing.value = node;
  const g = graphNode(node.id);
  const attrs = g?.attributes || {};
  Object.assign(editForm, {
    name: g?.name || node.name,
    notes: g?.notes || '',
    kind: node.kind,
    parent_id: node.parent_id || null,
    feed_connector: node.feed_connector || '',
    phase: g ? edgeToParent(node)?.phase || null : null,
    length_m: attrs.length_m ?? null,
    rating_amps: attrs.rating_amps ?? null,
    active: attrs.active ?? true,
    outputs: (attrs.outputs || []).map((o) => ({ ...o })),
  });
  editOpen.value = true;
}

// Every feed of the node being edited: its own (primary) feed and the merged extra ones. Cutting
// the primary feed leaves the node unpowered until it is hung somewhere again; extra feeds are
// plain links and are removed with their edge.
const feedEdges = computed(() =>
  editing.value
    ? graph.edges.filter((e) => e.signal === 'power' && e.dst_device_id === editing.value.id)
    : [],
);
const primaryFeedId = computed(() => (editing.value ? edgeToParent(editing.value)?.id : null));
const nodeName = (id) => graphNode(id)?.name || '?';
async function disconnect(edge) {
  try {
    if (edge.id === primaryFeedId.value) {
      await graph.movePowerNode(scopeId.value, editing.value.id, { parent_id: null });
    } else {
      await graph.deleteEdge(scopeId.value, edge.id);
    }
    await refresh();
  } catch (err) {
    failed(err);
  }
}

const edgeToParent = (node) =>
  graph.edges.find((e) => e.signal === 'power' && e.dst_device_id === node.id && e.src_device_id === node.parent_id);

// A node edit is a PATCH of the node (name, notes, kind, attributes); a changed parent,
// connector or phase is a separate call because the server checks the tree again for it.
async function saveEdit() {
  const node = graphNode(editing.value.id);
  if (!node) return;
  const saved = await save(node, {
    name: editForm.name || node.name,
    notes: editForm.notes,
    ...(editForm.kind !== editing.value.kind ? { kind: editForm.kind } : {}),
    attributes: {
      rating_amps: editForm.rating_amps || null,
      active: editForm.active,
      outputs: editForm.outputs,
      ...(editForm.kind === 'extension' ? { length_m: editForm.length_m || null } : {}),
    },
  });
  if (!saved) return;
  const moved =
    editing.value.kind !== 'source' &&
    (editForm.parent_id !== editing.value.parent_id ||
      editForm.feed_connector !== (editing.value.feed_connector || '') ||
      (editForm.phase || null) !== (edgeToParent(editing.value)?.phase || null));
  if (moved && editForm.parent_id) {
    try {
      const parent = await resolveSource(editForm.parent_id, editForm.feed_connector);
      await graph.movePowerNode(scopeId.value, editing.value.id, {
        parent_id: parent.id,
        feed_connector: parent.connector,
        phase: editForm.phase || null,
      });
    } catch (err) {
      failed(err);
      return;
    }
  }
  editOpen.value = false;
  await refresh();
}

function pickOutlet(id) {
  const outlet = outlets.value.find((o) => o.id === id);
  if (!outlet) return;
  form.feed_connector = outlet.connector || form.feed_connector;
  if (!form.name) form.name = outlet.name || '';
  if (outlet.rating_amps) form.rating_amps = outlet.rating_amps;
}

function pickProduct(target, product) {
  if (!product) return;
  target.stockwire_product_id = String(product.id ?? '');
  target.stockwire_product_name = product.name || '';
  if (!target.name) target.name = product.name || '';
}

function openExtension(node) {
  editing.value = node;
  Object.assign(extForm, { length_m: 5, name: '', stockwire_product_id: null, stockwire_product_name: null });
  extOpen.value = true;
}

async function insertExtension(node, extra = {}) {
  try {
    await graph.insertExtension(scopeId.value, node.id, { ...extForm, ...extra });
    extOpen.value = false;
    await refresh();
  } catch (err) {
    failed(err);
  }
}

async function plugAll() {
  const connector = connectorsOf(plugTarget.value)[0]?.value || '';
  let target;
  try {
    target = (await resolveSource(plugTarget.value, connector)).id;
  } catch (err) {
    failed(err);
    return;
  }
  let done = 0;
  for (const load of unplugged.value) {
    try {
      await graph.assignLoad(scopeId.value, load.id, { load_id: load.load_id, power_node_id: target, power_connector: connector });
      done += 1;
    } catch (err) {
      failed(err);
      break;
    }
  }
  if (done) $q.notify({ type: 'positive', message: t('workspace.plugAllDone', { n: done }) });
  await refresh();
}

function openFeed(node) {
  editing.value = node;
  Object.assign(feedForm, { parent_id: null, feed_connector: '' });
  feedOpen.value = true;
}

async function addFeed() {
  try {
    const parent = await resolveSource(feedForm.parent_id, feedForm.feed_connector);
    await graph.addPowerFeed(scopeId.value, editing.value.id, { ...feedForm, parent_id: parent.id, feed_connector: parent.connector });
    feedOpen.value = false;
    await refresh();
  } catch (err) {
    failed(err);
  }
}

async function assign(load, changes) {
  try {
    const body = { load_id: load.load_id, ...changes };
    if (outletOf(changes.power_node_id)) {
      const parent = await resolveSource(changes.power_node_id, null);
      body.power_node_id = parent.id;
      body.power_connector = parent.connector;
    }
    await graph.assignLoad(scopeId.value, load.id, body);
    await refresh();
  } catch (err) {
    failed(err);
    await refresh();
  }
}

function removeNode(node) {
  removeById(node.id, node.name);
}

function removeById(id, name) {
  $q.dialog({ title: t('workspace.remove'), message: name, cancel: true, persistent: true }).onOk(
    async () => {
      try {
        await graph.deleteDevice(scopeId.value, id);
        await refresh();
      } catch (err) {
        if (!isRevisionConflict(err)) failed(err);
      }
    },
  );
}
</script>

<style scoped>
.truss-card--selected {
  border-color: var(--q-primary);
}
.power-node--selected {
  background: rgba(63, 135, 63, 0.18);
}
</style>
