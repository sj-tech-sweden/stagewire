<template>
  <div class="text-caption text-grey-6 q-mb-sm">
    {{ t("console.patchHelp") }}
  </div>
  <div
    v-if="!soft"
    class="text-grey-6"
  >
    …
  </div>
  <template v-else>
    <!-- Quick-connect: link a stagebox into the console over its dSnake/Dante port. Every
         stagebox that carries a network connector is listed with its link state. Unlinked ones
         let you pick exactly which stagebox output and console input to wire (so a console
         with several interfaces — dSnake base + expander, or dSnake and Dante — links the
         port you intend); linked ones read "Linked". -->
    <q-card
      v-if="stageboxLinkRows.length"
      flat
      bordered
      class="q-mb-md"
      data-testid="console-unconnected-stageboxes"
    >
      <q-card-section class="q-py-sm">
        <div class="text-subtitle2">
          {{ t('console.linkStageboxTitle') }}
        </div>
        <div class="text-caption text-grey-6">
          {{ t('console.linkStageboxHint') }}
        </div>
        <div class="column q-gutter-xs q-mt-xs">
          <div
            v-for="row in stageboxLinkRows"
            :key="row.device.id"
            class="row q-gutter-xs items-center wrap"
          >
            <q-chip
              v-if="row.connected"
              :icon="'link'"
              :label="`${row.device.name} — ${t('console.stageboxLinked')}`"
              color="positive"
              text-color="white"
              data-testid="console-stagebox-linked"
            />
            <template v-else>
              <span class="text-body2 q-mr-xs">{{ row.device.name }}</span>
              <q-select
                v-model="linkSelections[row.device.id].src"
                :options="stageboxOutPorts(row.device)"
                :label="t('console.fromPort')"
                dense
                emit-value
                map-options
                class="col-12 col-sm-3"
                data-testid="console-stagebox-src-port"
              />
              <q-select
                v-model="linkSelections[row.device.id].target"
                :options="targetOptions(row.device.id)"
                :label="t('console.linkTarget')"
                dense
                emit-value
                map-options
                clearable
                class="col-12 col-sm-3"
                data-testid="console-stagebox-target"
                @update:model-value="(v) => onTargetChange(row.device, v)"
              />
              <q-select
                v-model="linkSelections[row.device.id].dst"
                :options="targetInPorts(linkSelections[row.device.id].target)"
                :label="t('console.toPort')"
                dense
                emit-value
                map-options
                class="col-12 col-sm-3"
                data-testid="console-stagebox-dst-port"
              />
              <q-btn
                :disable="
                  !!connectingId ||
                    !linkSelections[row.device.id].src ||
                    !linkSelections[row.device.id].target ||
                    !linkSelections[row.device.id].dst
                "
                :icon="connectingId === row.device.id ? 'loop' : 'cable'"
                :label="t('console.connect')"
                color="primary"
                dense
                data-testid="console-connect-stagebox"
                @click="connectStagebox(row.device.id)"
              />
            </template>
          </div>
        </div>
      </q-card-section>
    </q-card>
    <!-- The resolved dSnake chain(s): each box's slice of the dSnake stream, warnings, cables. -->
    <DsnakeChains
      :job-id="jobId"
      :venue-id="venueId"
      @changed="load"
    />
    <div class="row items-center q-gutter-sm q-mb-sm">
      <q-btn-toggle
        v-model="patchMode"
        data-view-ok
        no-caps
        dense
        unelevated
        toggle-color="primary"
        class="console-btn-toggle-wrap"
        :options="[
          { label: t('console.inputSocket'), value: 'in' },
          { label: t('console.directOut'), value: 'out' },
          { label: t('console.busOutputs'), value: 'bus' },
        ]"
        data-testid="console-patch-mode"
        @update:model-value="onModeChange"
      />
      <q-btn
        outline
        no-caps
        dense
        icon="auto_fix_high"
        data-edit
        :label="t('console.autoPatch')"
        data-testid="console-auto-patch"
        @click="openAuto(selIds)"
      />
      <q-btn
        flat
        no-caps
        dense
        color="negative"
        icon="layers_clear"
        :label="t('console.bulkClear')"
        data-testid="console-bulk-clear"
        @click="openBulkClear"
      />
    </div>
    <div class="text-caption text-grey-6 q-mb-sm">
      {{ patchMode === "out" ? t("console.directOutHint") : patchMode === "bus" ? t("console.busOutHint") : t("console.patchSyncNote") }}
    </div>
    <div
      v-if="patchMode === 'in'"
      class="text-caption text-grey-6 q-mb-sm"
      data-testid="console-split-tab-hint"
    >
      {{ t("console.splitTabHint") }}
    </div>

    <div class="row q-col-gutter-md">
      <!-- ports: one entry per source port, however many sockets it has -->
      <div class="col-12 col-md-4">
        <q-list
          v-if="portGroups.length"
          bordered
          separator
          dense
          data-testid="console-port-list"
        >
          <template
            v-for="g in portGroups"
            :key="g.device_id"
          >
            <q-item-label
              header
              class="text-weight-medium"
            >
              {{ g.device_name }}
            </q-item-label>
            <q-item
              v-for="p in g.ports"
              :key="p.port_id"
              clickable
              :active="selPortKey === portKey(p)"
              active-class="bg-primary text-white"
              data-testid="console-port"
              @click="selectPort(p)"
            >
              <q-item-section>
                <q-item-label>{{ p.label || p.connector || p.port_id }}</q-item-label>
                <q-item-label caption>
                  {{ p.label ? `${p.connector || p.port_id}` : p.port_id }}
                </q-item-label>
              </q-item-section>
              <q-item-section side>
                <q-badge
                  :color="portUsed(p) >= p.channels ? 'negative' : 'grey-7'"
                  text-color="white"
                >
                  {{ portUsed(p) }} / {{ p.channels }}
                </q-badge>
              </q-item-section>
            </q-item>
          </template>
        </q-list>
        <div
          v-else
          class="text-grey-6"
          data-testid="console-no-ports"
        >
          {{ t("console.noPorts") }}
        </div>
      </div>

      <div class="col-12 col-md-8">
        <q-select
          v-model="selChannelId"
          data-view-ok
          :options="channelOptions"
          use-input
          input-debounce="0"
          emit-value
          map-options
          clearable
          dense
          outlined
          :label="t('console.patchChannel')"
          data-testid="console-patch-channel"
          @filter="filterChannels"
        />
        <div
          v-if="selChannel"
          class="row items-center q-gutter-sm q-mt-xs"
        >
          <q-chip
            dense
            square
            :color="selRef ? 'primary' : 'grey-7'"
            text-color="white"
            data-testid="console-patch-current"
          >
            {{ selRef ? refLabel(selRef) : t("console.unpatched") }}
          </q-chip>
          <span
            v-if="selOrphaned"
            class="text-negative text-caption"
          >{{ t("console.orphaned") }}</span>
          <q-btn
            v-if="selRef"
            flat
            dense
            no-caps
            color="negative"
            icon="link_off"
            data-edit
            :label="t('console.clearSocket')"
            data-testid="console-patch-clear"
            @click="assignSocket(selChannel, null)"
          />
        </div>

        <!-- a bus can leave from several places: one chip per endpoint (a stereo one has L and R) -->
        <div
          v-if="patchMode === 'bus' && selChannel"
          class="q-mt-xs"
          data-testid="console-bus-endpoints"
        >
          <div class="text-caption text-grey-6">
            {{ t("console.busEndpoints") }} · {{ selChannel.mode }}
          </div>
          <div class="row items-center q-gutter-xs">
            <q-chip
              v-for="ep in selChannel.out_endpoints"
              :key="ep.id"
              dense
              square
              removable
              color="primary"
              text-color="white"
              data-testid="console-bus-endpoint"
              @remove="removeEndpoint(selChannel, ep)"
            >
              {{ endpointText(selChannel, ep) }}
            </q-chip>
            <span
              v-if="!selChannel.out_endpoints.length"
              class="text-grey-6 text-caption"
            >{{ t("console.busNoEndpoints") }}</span>
            <q-chip
              v-for="(sh, i) in selShortages"
              :key="`short-${i}`"
              dense
              square
              color="warning"
              text-color="black"
              icon="warning"
              data-testid="console-endpoint-shortage"
            >
              {{ t("console.endpointNeeds", { need: sh.need, have: sh.have }) }}
            </q-chip>
          </div>
          <!-- a stereo / LCR bus can leave from all its sides (default) or just one of them -->
          <q-btn-toggle
            v-if="['stereo', 'lcr'].includes(selChannel.mode)"
            v-model="busSide"
            data-view-ok
            dense
            no-caps
            unelevated
            toggle-color="primary"
            class="q-mt-xs console-btn-toggle-wrap"
            :options="[
              { label: selChannel.mode === 'lcr' ? t('console.sideAll') : t('console.sideBoth'), value: 'both' },
              { label: t('console.sideLeft'), value: 'L' },
              ...(selChannel.mode === 'lcr' ? [{ label: t('console.sideCenter'), value: 'C' }] : []),
              { label: t('console.sideRight'), value: 'R' },
            ]"
            data-testid="console-bus-side"
          />
          <q-toggle
            v-model="addEndpoint"
            dense
            :label="t('console.addEndpoint')"
            data-testid="console-add-endpoint"
          />
          <div
            v-if="addEndpoint"
            class="text-caption text-grey-6"
          >
            {{ t("console.addEndpointHint") }}
          </div>
        </div>

        <div
          v-if="selPort"
          class="q-mt-sm"
        >
          <div class="row items-center q-gutter-sm q-mb-xs">
            <span class="text-subtitle2">{{ selPort.device_name }} · {{ selPort.connector || selPort.port_id }}</span>
            <q-space />
            <q-pagination
              v-if="socketPages > 1"
              v-model="gridPage"
              :max="socketPages"
              :max-pages="5"
              boundary-numbers
              direction-links
              dense
              data-testid="console-socket-pager"
            />
          </div>
          <div
            class="socket-grid"
            data-testid="console-socket-grid"
          >
            <q-btn
              v-for="sk in pagedSockets"
              :key="sk.key"
              dense
              no-caps
              unelevated
              size="sm"
              class="socket-btn"
              :outline="!sk.owner"
              :color="sk.owner ? ((sk.owners || [sk.owner]).includes(selChannelId) ? 'primary' : 'grey-8') : undefined"
              :data-testid="`console-socket-${sk.socket}`"
              :title="sk.owner ? [sk.ownerLabel, sk.ownerName].filter(Boolean).join(' · ') : undefined"
              @click="clickSocket(sk)"
            >
              <div class="column items-center no-wrap">
                <span>{{ sk.socket }}</span>
                <span
                  v-if="sk.owner"
                  class="text-caption"
                >{{ sk.ownerLabel || "?" }}</span>
                <span
                  v-if="sk.owner && sk.ownerName"
                  class="socket-name text-caption"
                  data-testid="console-socket-name"
                >{{ sk.ownerName }}</span>
              </div>
              <q-badge
                v-if="sk.shared"
                floating
                color="warning"
                text-color="black"
                data-testid="console-socket-shared"
              >
                {{ t("console.splitBadge", { n: sk.owners.length }) }}
              </q-badge>
            </q-btn>
          </div>
          <div class="text-caption text-grey-6 q-mt-xs">
            {{ t("console.socketHint") }}
          </div>
          <!-- the per-channel picker only exists while open and lists just this port -->
          <q-expansion-item
            dense
            class="q-mt-sm"
            :label="t('console.quickPick')"
            @show="quickOpen = true"
            @hide="quickOpen = false"
          >
            <q-select
              v-if="quickOpen && selChannel"
              :model-value="selRef ? refKey(selRef) : null"
              :options="quickOptions"
              emit-value
              map-options
              clearable
              dense
              outlined
              :label="t('console.socketOf', { ch: selChannel.channel_number })"
              data-testid="console-quick-pick"
              @update:model-value="quickAssign"
            />
          </q-expansion-item>
        </div>
        <div
          v-else
          class="text-grey-6 q-mt-sm"
        >
          {{ t("console.pickPort") }}
        </div>
      </div>
    </div>

    <!-- overview: which socket each channel is on, with multi-select for auto patch -->
    <div class="row items-center q-gutter-sm q-mt-md">
      <div class="text-subtitle2">
        {{ t("console.channelsOverview") }}
      </div>
      <q-chip
        dense
        :color="selIds.length ? 'primary' : 'grey-7'"
        text-color="white"
        data-testid="console-select-count"
      >
        {{ t("console.nSelected", { n: selIds.length }) }}
      </q-chip>
      <q-space />
      <q-btn-toggle
        :model-value="overviewView"
        data-view-ok
        dense
        no-caps
        unelevated
        toggle-color="primary"
        :options="overviewViewOptions"
        class="console-btn-toggle-wrap"
        data-testid="console-overview-view"
        @update:model-value="setOverviewView"
      >
        <template #grid>
          <q-tooltip>{{ t("console.viewGrid") }}</q-tooltip>
        </template>
        <template #list>
          <q-tooltip>{{ t("console.viewList") }}</q-tooltip>
        </template>
      </q-btn-toggle>
    </div>
    <div class="row items-center q-col-gutter-xs q-mb-xs">
      <div class="col-12 col-sm-4">
        <q-input
          v-model="overviewQuery"
          data-view-ok
          dense
          outlined
          clearable
          :label="t('common.search')"
          data-testid="console-overview-search"
        />
      </div>
      <div class="col-12 col-sm-4">
        <q-input
          v-model="rangeText"
          dense
          outlined
          :label="t('console.rangeLabel')"
          data-testid="console-select-range"
          @keyup.enter="applyRange"
        >
          <template #append>
            <q-btn
              flat
              dense
              no-caps
              :label="t('console.rangeApply')"
              data-testid="console-select-range-apply"
              @click="applyRange"
            />
          </template>
        </q-input>
      </div>
      <div class="col-12 col-sm-4 row q-gutter-xs">
        <q-btn
          flat
          dense
          no-caps
          :label="t('console.selAll')"
          data-testid="console-select-all"
          @click="selectAllVisible"
        />
        <q-btn
          flat
          dense
          no-caps
          :label="t('console.selNone')"
          data-testid="console-select-none"
          @click="selectNoneVisible"
        />
        <q-btn
          flat
          dense
          no-caps
          :label="t('console.selInvert')"
          data-testid="console-select-invert"
          @click="selectInvertVisible"
        />
      </div>
    </div>
    <div
      v-if="selIds.length"
      class="row items-center q-gutter-sm q-mb-xs"
      data-testid="console-select-bar"
    >
      <q-btn
        color="primary"
        dense
        no-caps
        icon="auto_fix_high"
        data-edit
        :label="t('console.autoPatchSel', { n: selIds.length })"
        data-testid="console-select-auto"
        @click="openAuto(selIds)"
      />
      <q-btn
        flat
        dense
        no-caps
        color="negative"
        icon="link_off"
        data-edit
        :label="t('console.clearSel', { n: selPatched.length })"
        :disable="!selPatched.length"
        data-testid="console-select-clear"
        @click="clearSelected"
      />
      <q-btn
        flat
        dense
        no-caps
        icon="close"
        :label="t('console.deselect')"
        data-testid="console-select-deselect"
        @click="selIds = []"
      />
      <span
        v-if="selIds.length > 1"
        class="text-caption text-grey-6"
      >{{ t("console.multiTapHint", { n: selIds.length }) }}</span>
    </div>
    <PatchTileGrid
      v-if="visibleStrips.length && overviewView === 'grid'"
      :tiles="patchTiles"
      :selected="selIds"
      :active-id="selChannelId"
      :lit="litTiles"
      :prefix="targetPrefix"
      :aria-label="t('console.channelsOverview')"
      :empty="t('console.noMatch')"
      @tile="onTile2"
    />
    <!-- A plain list, not a virtual scroller in a fixed-height box: the page scrolls, so a long
         channel list is never squeezed into a small window of its own. -->
    <q-list
      v-else-if="visibleStrips.length"
      separator
      class="rounded-borders"
      data-testid="console-patch-overview"
    >
      <template
        v-for="ch in visibleStrips"
        :key="ch.id"
      >
        <q-item
          dense
          clickable
          :active="ch.id === selChannelId"
          active-class="bg-primary text-white"
          :class="{ 'console-lit': patchMode !== 'bus' && litChannels.has(ch.id) }"
          data-testid="console-patch-card"
          @click="selChannelId = ch.id"
        >
          <q-item-section avatar>
            <q-checkbox
              :model-value="selIds.includes(ch.id)"
              dense
              data-testid="console-patch-check"
              @click.stop
              @update:model-value="(v, evt) => onCheck(ch.id, evt, true)"
            />
          </q-item-section>
          <q-item-section>
            {{ numberedLabel(targetPrefix, ch.channel_number, ch.source_label) }}
            <q-chip
              v-if="patchMode === 'in' && ch.shared_with && ch.shared_with.length"
              dense
              square
              color="warning"
              text-color="black"
              data-testid="console-shares-chip"
            >
              {{ t("console.sharesSocket", { who: sharedChannelsText(ch.shared_with) }) }}
            </q-chip>
            <q-chip
              v-if="patchMode === 'bus' && endpointShortages(ch).length"
              dense
              square
              color="warning"
              text-color="black"
              icon="warning"
            >
              {{ t("console.endpointNeeds", { need: endpointShortages(ch)[0].need, have: endpointShortages(ch)[0].have }) }}
            </q-chip>
            <q-chip
              v-if="ch.is_stereo_linked"
              dense
              square
              color="primary"
              text-color="white"
            >
              {{ t("console.stereo") }} {{ ch.stereo_link_role === "primary" ? "L" : "R" }}
            </q-chip>
          </q-item-section>
          <q-item-section side>
            <span
              :class="{ 'text-negative': ch[`${modeField}_orphaned`] }"
              class="patch-endpoint-text"
            >
              {{ patchMode === "bus" ? (ch.out_endpoints.length ? ch.out_endpoints.map((e) => endpointText(ch, e)).join("  ·  ") : "—") : ch[modeField] ? refLabel(ch[modeField]) : "—" }}
            </span>
          </q-item-section>
        </q-item>
      </template>
    </q-list>
    <div
      v-else
      class="text-grey-6"
    >
      {{ targetStrips.length ? t("console.noMatch") : patchMode === "bus" ? t("console.noBuses") : t("console.noChannels") }}
    </div>
  </template>
</template>

<script setup>
// The "patch" tab of the console panel, split out of ConsolePanel.vue (#378). The panel keeps
// the state, drafts and savers (other tabs share them) and provides them; this file is only
// the tab's markup, so its template is unchanged from when it lived in the panel.
import { inject } from 'vue';
import DsnakeChains from '@/components/DsnakeChains.vue';
import PatchTileGrid from '@/components/PatchTileGrid.vue';
import { CONSOLE_PANEL } from '@/components/console/context';

const {
  addEndpoint,
  applyRange,
  assignSocket,
  busSide,
  channelOptions,
  clearSelected,
  clickSocket,
  connectStagebox,
  connectingId,
  endpointShortages,
  endpointText,
  filterChannels,
  gridPage,
  jobId,
  linkSelections,
  litChannels,
  litTiles,
  load,
  modeField,
  numberedLabel,
  onCheck,
  onModeChange,
  onTargetChange,
  onTile2,
  openAuto,
  openBulkClear,
  overviewQuery,
  overviewView,
  overviewViewOptions,
  pagedSockets,
  patchMode,
  patchTiles,
  portGroups,
  portKey,
  portUsed,
  quickAssign,
  quickOpen,
  quickOptions,
  rangeText,
  refKey,
  refLabel,
  removeEndpoint,
  selChannel,
  selChannelId,
  selIds,
  selOrphaned,
  selPatched,
  selPort,
  selPortKey,
  selRef,
  selShortages,
  selectAllVisible,
  selectInvertVisible,
  selectNoneVisible,
  selectPort,
  setOverviewView,
  sharedChannelsText,
  socketPages,
  soft,
  stageboxLinkRows,
  stageboxOutPorts,
  t,
  targetInPorts,
  targetOptions,
  targetPrefix,
  targetStrips,
  venueId,
  visibleStrips,
} = inject(CONSOLE_PANEL);
</script>

<style scoped>
/* A q-btn-toggle is one non-wrapping group; three or four labelled options overflow a phone.
   Let them wrap onto a second line instead of forcing the whole tab sideways. */
.console-btn-toggle-wrap {
  /* an inline-flex flex item keeps its max-content width unless constrained: clamp it to the
     row so the options actually wrap instead of pushing the card sideways */
  max-width: 100%;
  min-width: 0;
  flex-wrap: wrap;
  row-gap: 2px;
}
.console-btn-toggle-wrap :deep(.q-btn) {
  min-height: 36px;
}
/* A bus endpoint list can be much longer than the phone is wide; wrap instead of widening the row. */
.patch-endpoint-text {
  display: block;
  max-width: 100%;
  overflow-wrap: anywhere;
  word-break: break-word;
  white-space: normal;
  text-align: right;
}
.socket-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(84px, 1fr));
  gap: 4px;
}
.socket-btn { min-height: 40px; }
/* the routed strip's name under its number: one truncated line, the full text in the button tooltip */
.socket-name { max-width: 7.5em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; opacity: 0.85; }
/* the item selected on the stage plot: a ring that leaves the strip's own fill and kind colour */
.console-lit { outline: 3px solid var(--q-secondary); outline-offset: -3px; }
</style>
