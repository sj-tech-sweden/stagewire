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
        data-edit
        :label="t('workspace.addVideoList')"
        data-testid="add-video-list"
        @click="addList"
      />
    </div>

    <!-- Graph-derived video I/O overview (issue #195). It reads the live graph store, so it is
         realtime for free: graph.device.upsert / graph.edge.* arrive on the job socket. No extra
         endpoint and no polling. On phones the dense table becomes tappable cards. -->
    <q-card
      flat
      bordered
      class="q-mb-md"
      data-testid="video-io-summary"
    >
      <q-card-section>
        <div class="text-subtitle1">
          {{ t('video.ioSummary.title') }}
        </div>
        <div class="text-caption text-grey-6 q-mb-xs">
          {{ t('video.ioSummary.hint') }}
        </div>
        <div
          v-if="!ioRows.length"
          class="text-caption text-grey-6"
        >
          {{ t('video.ioSummary.empty') }}
        </div>
        <template v-else-if="$q.screen.lt.sm">
          <q-card
            v-for="(row, index) in ioRows"
            :key="`${row.deviceId}-${row.portId}-${index}`"
            flat
            bordered
            class="q-mt-sm q-pa-sm"
            :data-testid="`video-io-row-${index}`"
          >
            <div class="text-subtitle2">
              {{ row.deviceName }}
            </div>
            <div class="text-caption">
              {{ row.direction }} · {{ row.connector }} · {{ row.protocol || '–' }} · {{ row.videoRole || '–' }}
            </div>
            <div class="text-caption text-grey-6">
              {{ t('video.ioSummary.connections', { n: row.connections }) }}
            </div>
          </q-card>
        </template>
        <q-markup-table
          v-else
          flat
          dense
        >
          <thead>
            <tr>
              <th class="text-left">
                {{ t('devices.name') }}
              </th>
              <th class="text-left">
                {{ t('devices.direction') }}
              </th>
              <th class="text-left">
                {{ t('video.protocol') }}
              </th>
              <th class="text-left">
                {{ t('video.ioSummary.role') }}
              </th>
              <th class="text-right">
                {{ t('video.ioSummary.connectionsShort') }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(row, index) in ioRows"
              :key="`${row.deviceId}-${row.portId}-${index}`"
            >
              <td class="text-left">
                {{ row.deviceName }} · {{ row.connector }}
              </td>
              <td class="text-left">
                {{ row.direction }}
              </td>
              <td class="text-left">
                {{ row.protocol || '–' }} {{ row.resolution }}
              </td>
              <td class="text-left">
                {{ row.videoRole || '–' }}
              </td>
              <td class="text-right">
                {{ row.connections }}
              </td>
            </tr>
          </tbody>
        </q-markup-table>
      </q-card-section>
    </q-card>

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
          data-edit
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
          data-edit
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
            <VideoSectionTab :section="section" />
          </q-tab-panel>

          <q-tab-panel name="switcher">
            <VideoSwitcherTab />
          </q-tab-panel>

          <q-tab-panel name="multiview">
            <VideoMultiviewTab />
          </q-tab-panel>

          <q-tab-panel name="streaming">
            <VideoStreamingTab />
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
            <LinkPanel
              mode="video"
              :job-id="props.jobId"
            />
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
          <NumberField
            v-model="multiviewForm.windows"
            live
            nullable
            integer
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
          <AsyncBtn
            color="primary"
            no-caps
            :label="t('video.createMultiview')"
            data-testid="video-create-multiview"
            :action="addMultiview"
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
            data-view-ok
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
          <AsyncBtn
            color="primary"
            no-caps
            :label="t('workspace.save')"
            data-testid="video-picker-save"
            :action="saveWindowPicker"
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
      socket-mode="video"
      :sockets="chainSockets"
      :owner-id="chainNode?.id || null"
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
      :saving="saving"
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
import AsyncBtn from '@/components/AsyncBtn.vue';
import MarkdownEditorDialog from '@/components/MarkdownEditorDialog.vue';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { isRevisionConflict } from '@/utils/graph';
import { computed, onBeforeUnmount, provide, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useGraphStore } from '@/stores/graph';
import { videoIoSummary } from '@/utils/videoDeviceTemplates';
import LinkPanel from '@/components/LinkPanel.vue';
import ChainDialog from '@/components/ChainDialog.vue';
import { usePatch } from '@/composables/usePatch';
import { isCancelled } from '@/utils/patching';
import ChainFlowDialog from '@/components/ChainFlowDialog.vue';
import VideoBulkDialog from '@/components/VideoBulkDialog.vue';
import SwitcherDialog from '@/components/SwitcherDialog.vue';
import VideoRowEditDialog from '@/components/VideoRowEditDialog.vue';
import VideoSectionTab from '@/components/video/VideoSectionTab.vue';
import VideoSwitcherTab from '@/components/video/VideoSwitcherTab.vue';
import VideoMultiviewTab from '@/components/video/VideoMultiviewTab.vue';
import VideoStreamingTab from '@/components/video/VideoStreamingTab.vue';
import NumberField from '@/components/NumberField.vue';
import { VIDEO_EDITOR } from '@/components/video/context';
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
const patcher = usePatch();
const listId = ref(null);

// Graph-derived (see videoIoSummary): the store is already realtime, so this recomputes whenever
// a graph.device.upsert / graph.edge.* event lands — no endpoint, no polling.
const ioRows = computed(() => videoIoSummary(graph.devices, graph.edges));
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
        { label: t('video.busProgram'), value: 'program', icon: 'live_tv' },
        { label: t('video.busPreview'), value: 'preview', icon: 'visibility' },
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

// Another client changed this device's video settings or streaming profiles: the API sends the
// device row (graph.device.upsert), whose attributes.video changes. Reload, unless a local edit is
// waiting to be saved or a save is in flight: our own save goes out (or lands) next and wins, as it
// would on the server anyway. Our own saves echo back here too, so without that guard the echo of
// an earlier save reloaded the older value over a newer edit (seen in the MultiView e2e test).
watch(
  () => [configDeviceId.value, JSON.stringify(graph.devices.find((d) => d.id === configDeviceId.value)?.attributes?.video ?? null)],
  ([id, video], before) => {
    if (!before || id !== before[0] || video === before[1]) return; // first run, or another device picked
    if (configSaveTimer || configSavesInFlight) return;
    loadVideoConfig({ live: true });
  },
);

async function loadVideoConfig(options = {}) {
  if (!configDeviceId.value || !props.jobId) return;
  const editsBefore = configEdits;
  try {
    const { data } = await api.get(
      `/jobs/${props.jobId}/video/devices/${configDeviceId.value}/config`
    );
    // a live reload that an edit overtook would undo that edit: keep the screen, the save follows
    if (options.live && configEdits !== editsBefore) return;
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
// Edits started and saves not yet answered; the live reload above stays out of their way.
let configEdits = 0;
let configSavesInFlight = 0;
function scheduleConfigSave() {
  if (!configDeviceId.value || !props.jobId) return;
  configEdits += 1;
  clearTimeout(configSaveTimer);
  configSaveTimer = setTimeout(() => saveVideoConfig({ silent: true }), 400);
}
onBeforeUnmount(() => clearTimeout(configSaveTimer));

async function saveVideoConfig(options = {}) {
  if (!configDeviceId.value || !props.jobId) return;
  clearTimeout(configSaveTimer);
  configSaveTimer = null;
  configEdits += 1;
  configSavesInFlight += 1;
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
  } finally {
    configSavesInFlight -= 1;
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
    // A reload (our own save, or another client's change) keeps what is only on this screen: rows
    // added but not saved yet, and a secret typed into a row but not saved.
    const local = new Map(streamProfiles.value.map((p) => [p.slot, p]));
    const onServer = new Set(data.map((p) => p.slot));
    streamProfiles.value = [
      ...data.map((profile) => ({ ...profile, secret: local.get(profile.slot)?.secret || '' })),
      ...streamProfiles.value.filter((p) => p.unsaved && !onServer.has(p.slot)),
    ];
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
    unsaved: true,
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
    profile.unsaved = false;
    profile.secret = '';
    await loadProfiles();
    $q.notify({ type: 'positive', message: t('video.profileSaved') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function deleteProfile(profile) {
  if (!configDeviceId.value || !props.jobId) return;
  if (profile.unsaved) {
    // never saved: nothing on the server to delete
    streamProfiles.value = streamProfiles.value.filter((p) => p !== profile);
    return;
  }
  try {
    await api.delete(
      `/jobs/${props.jobId}/video/devices/${configDeviceId.value}/streaming/${encodeURIComponent(profile.slot)}`
    );
    await loadProfiles();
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

// On a job the ports are picked as exact sockets (issue #263: ChainDialog's video socket pickers);
// a venue base rig has no socket list, so it keeps typing the port names.
const chainFields = computed(() => [
  { key: 'connector', label: 'workspace.stepConnector' },
  { key: 'patch_label', label: 'workspace.stepLabel' },
  ...(props.venueId
    ? [
        { key: 'source_port', label: 'workspace.stepSourcePort' },
        { key: 'input_port', label: 'workspace.stepInputPort' },
      ]
    : []),
]);
const chainSockets = ref([]);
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
// One save at a time: the dialog's Save shows `saving` and a second press is ignored.
const saving = ref(false);
async function saveSwitcher(...args) {
  if (saving.value) return;
  saving.value = true;
  try {
    await saveSwitcherNow(...args);
  } finally {
    saving.value = false;
  }
}
async function saveSwitcherNow({ product, inputs, outputs }) {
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

// In signal order (#263, section 8): an input is the source of one line of devices ending at the
// switcher; an output starts at the switcher, one branch per step without a parent, and every
// branch ends at the output row, which is named after its destination ("Front LED wall"); the
// graph draws leaf -> output node the same way.
function openFlow(node, kind) {
  chainNode.value = node;
  chainKind.value = kind;
  const output = kind === 'video_output';
  flowSteps.value = flowTree(output ? null : node.name, videoChainForm(node, graph.edges, graph.devices), graph.devices, {
    separateRoots: output,
    sinkLabel: output ? node.name : null,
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
  chainSockets.value = [];
  // the job's, or the venue rig's (#267), sockets for the step pickers
  patcher
    .loadSockets(scopeId.value, null, { scope: props.venueId ? 'venue' : 'job' })
    .then((rows) => (chainSockets.value = rows))
    .catch(() => (chainSockets.value = []));
}

// A taken socket asks "move it here?" and saves again with move (the same dialog as every surface).
async function saveChain(steps) {
  try {
    const result = await patcher.withMove((move) =>
      graph.replaceChain(scopeId.value, chainKind.value, chainNode.value.id, steps, { move }),
    );
    if (isCancelled(result)) return;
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

// The row, switcher, multiview and streaming tabs live in components/video/ (#378) and inject what they use.
provide(VIDEO_EDITOR, {
  addProfile,
  addRows,
  applySpecs,
  autofillSources,
  chain,
  configDeviceId,
  deleteProfile,
  gearItems,
  layoutOptions,
  loadVideoConfig,
  openAddMultiview,
  openBulk,
  openChain,
  openFlow,
  openVideoNotes,
  openVideoRowEdit,
  openWindowPicker,
  presetOf,
  quadrantWindowIndices,
  removeMultiview,
  removeNode,
  save,
  saveAttr,
  saveProfile,
  saveVideoConfig,
  scheduleConfigSave,
  selectedWindow,
  setLayout,
  setNumber,
  setSource,
  setWindowCount,
  sourceLabel,
  sourceOf,
  sourceTypes,
  standardOptions,
  streamProfiles,
  t,
  videoConfig,
  videoDeviceOptions,
  videoSummary,
  windowTitle,
});
</script>
