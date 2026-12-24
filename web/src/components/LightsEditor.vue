<template>
  <div data-testid="lights-editor">
    <div class="row items-center q-mb-md q-gutter-sm">
      <div class="text-subtitle1 col">
        {{ t('lights.title') }}
      </div>
      <q-btn
        color="primary"
        no-caps
        icon="add"
        data-edit
        :label="t('workspace.addFixture')"
        data-testid="add-fixture"
        @click="addFixtures(1)"
      />
      <q-btn
        flat
        no-caps
        icon="playlist_add"
        data-edit
        :label="t('workspace.bulkFixtures')"
        data-testid="bulk-fixtures"
        @click="bulkOpen = true"
      />
      <q-btn
        flat
        no-caps
        icon="inventory"
        :label="t('workspace.library')"
        data-testid="open-library"
        @click="libraryOpen = true"
      />
      <q-btn
        flat
        no-caps
        icon="upload_file"
        data-edit
        :label="t('workspace.importFixtures')"
        data-testid="import-fixtures"
        @click="fileInput.click()"
      />
      <input
        ref="fileInput"
        type="file"
        accept=".csv,.mvr"
        class="hidden"
        data-testid="import-file"
        @change="importFile"
      >
    </div>

    <!-- Identify (Link protocol 37): job only, like the network check. -->
    <LightingIdentifyBar
      v-if="jobId && !venueId"
      :job-id="jobId"
      :fixtures="fixtures"
    />

    <!-- Live DMX monitor (#399, Link protocol 39): job only, through the linked Link. -->
    <LightingDmxMonitor
      v-if="jobId && !venueId"
      :job-id="jobId"
      :fixtures="fixtures"
      :universes="universeNumbers"
    />

    <!-- Lamp check (#398): job only; works without Link. -->
    <LightingLampCheck
      v-if="jobId && !venueId"
      :job-id="jobId"
      :fixtures="fixtures"
    />

    <div
      v-if="!fixtures.length"
      class="text-grey-6"
    >
      {{ t('workspace.noFixtures') }}
    </div>

    <!-- Phones: one card per fixture with the same editors as the table row. The header has the
         name and delete, the summary says universe, address and status, "Details" has the rest. -->
    <div
      v-else-if="$q.screen.lt.sm"
      class="column q-gutter-sm"
      data-testid="fixture-cards"
    >
      <q-card
        v-for="fixture in fixtures"
        :key="fixture.id"
        flat
        bordered
        data-testid="fixture-card"
      >
        <q-card-section class="q-pa-sm">
          <div class="row items-center no-wrap">
            <q-input
              :model-value="fixture.name"
              dense
              borderless
              class="col"
              @change="(v) => save(fixture, { name: v })"
            />
            <q-btn
              v-if="identifyArmed && fixture.attributes.fixture_id"
              flat
              dense
              round
              color="warning"
              icon="flare"
              data-edit
              :aria-label="t('lightingIdentify.flash')"
              :data-testid="`identify-${fixture.attributes.fixture_id}`"
              @click="identify(fixture)"
            />
            <q-btn
              flat
              dense
              round
              color="negative"
              icon="delete"
              data-edit
              :aria-label="t('workspace.remove')"
              @click="remove(fixture)"
            />
          </div>
          <div class="text-caption text-grey-6">
            U{{ fixture.attributes.universe ?? '–' }} · {{ fixture.attributes.dmx_address ?? '–' }}
            · {{ fixture.attributes.footprint ?? 1 }} ch
            <span v-if="fixture.attributes.fixture_type">· {{ fixture.attributes.fixture_type }}</span>
            <span v-if="fixture.attributes.channel_mode">· {{ fixture.attributes.channel_mode }}</span>
          </div>
          <div
            v-if="flagsOf(fixture).conflict || flagsOf(fixture).overflow"
            class="text-negative text-caption"
          >
            {{ flagsOf(fixture).conflict ? t('lights.conflict') : t('lights.overflow') }}
          </div>
        </q-card-section>
        <q-expansion-item
          dense
          :label="t('workspace.details')"
          header-class="text-caption"
        >
          <div class="q-pa-sm">
            <div class="row q-col-gutter-sm">
              <NumberField
                v-for="field in numberFields"
                :key="field"
                :model-value="fixture.attributes[field]"
                nullable
                integer
                class="col-4"
                :label="t(`lights.col${{ universe: 'Universe', dmx_address: 'Address', footprint: 'Footprint' }[field]}`)"
                @update:model-value="(v) => saveAttr(fixture, field, v)"
              />
              <q-select
                :model-value="fixture.attributes.fixture_type"
                class="col-12"
                dense
                outlined
                use-input
                hide-dropdown-icon
                input-debounce="0"
                new-value-mode="add-unique"
                :options="typeOptions"
                :label="t('lights.colFixtureType')"
                @filter="filterTypes"
                @update:model-value="(v) => saveAttr(fixture, 'fixture_type', v || null)"
              />
              <q-select
                :model-value="fixture.attributes.channel_mode"
                class="col-12"
                dense
                outlined
                use-input
                hide-dropdown-icon
                input-debounce="0"
                new-value-mode="add-unique"
                :options="modeOptions"
                :label="t('lights.colChannelMode')"
                @filter="(v, update) => filterModes(fixture, v, update)"
                @update:model-value="(v) => chooseMode(fixture, v)"
              />
              <q-input
                v-for="field in textFields"
                :key="field"
                :model-value="fixture.attributes[field]"
                class="col-12"
                dense
                outlined
                :label="t(`lights.col${{ location: 'Location', gel: 'Gel', purpose: 'Purpose' }[field]}`)"
                @change="(v) => saveAttr(fixture, field, v || null)"
              />
            </div>
          </div>
        </q-expansion-item>
      </q-card>
    </div>

    <AdaptiveTable
      v-else
      table-id="lights"
      flat
      dense
      bordered
      virtual-scroll
      :virtual-scroll-item-size="44"
      :rows="fixtures"
      :columns="columns"
      row-key="id"
      :rows-per-page-options="[0]"
      hide-bottom
      class="sticky-header-table"
      style="max-height: 70vh"
      data-testid="fixture-table"
    >
      <template
        v-for="field in numberFields"
        #[`body-cell-${field}`]="slot"
        :key="field"
      >
        <q-td :props="slot">
          <NumberField
            :model-value="slot.row.attributes[field]"
            integer
            nullable
            borderless
            :data-testid="`fixture-${field}`"
            @update:model-value="(v) => saveAttr(slot.row, field, v)"
          />
        </q-td>
      </template>
      <template
        v-for="field in textFields"
        #[`body-cell-${field}`]="slot"
        :key="field"
      >
        <q-td :props="slot">
          <q-input
            :model-value="slot.row.attributes[field]"
            dense
            borderless
            @change="(v) => saveAttr(slot.row, field, v || null)"
          />
        </q-td>
      </template>
      <template #body-cell-fixture_type="slot">
        <q-td :props="slot">
          <q-select
            :model-value="slot.row.attributes.fixture_type"
            dense
            borderless
            use-input
            hide-dropdown-icon
            input-debounce="0"
            new-value-mode="add-unique"
            :options="typeOptions"
            data-testid="fixture-fixture_type"
            @filter="filterTypes"
            @update:model-value="(v) => saveAttr(slot.row, 'fixture_type', v || null)"
          />
        </q-td>
      </template>
      <template #body-cell-channel_mode="slot">
        <q-td :props="slot">
          <q-select
            :model-value="slot.row.attributes.channel_mode"
            dense
            borderless
            use-input
            hide-dropdown-icon
            input-debounce="0"
            new-value-mode="add-unique"
            :options="modeOptions"
            data-testid="fixture-channel_mode"
            @filter="(v, update) => filterModes(slot.row, v, update)"
            @update:model-value="(v) => chooseMode(slot.row, v)"
          />
        </q-td>
      </template>
      <template #body-cell-check="slot">
        <q-td :props="slot">
          <q-icon
            v-if="flagsOf(slot.row).conflict"
            name="warning"
            color="negative"
            data-testid="dmx-conflict"
          >
            <q-tooltip>{{ t('lights.conflict') }}</q-tooltip>
          </q-icon>
          <q-icon
            v-if="flagsOf(slot.row).overflow"
            name="error"
            color="negative"
            data-testid="dmx-overflow"
          >
            <q-tooltip>{{ t('lights.overflow') }}</q-tooltip>
          </q-icon>
        </q-td>
      </template>
      <template #body-cell-actions="slot">
        <q-td :props="slot">
          <q-btn
            v-if="identifyArmed && slot.row.attributes.fixture_id"
            flat
            dense
            round
            color="warning"
            icon="flare"
            data-edit
            :aria-label="t('lightingIdentify.flash')"
            :data-testid="`identify-${slot.row.attributes.fixture_id}`"
            @click="identify(slot.row)"
          >
            <q-tooltip>{{ t('lightingIdentify.flash') }}</q-tooltip>
          </q-btn>
          <q-btn
            flat
            dense
            round
            color="negative"
            icon="delete"
            data-edit
            :aria-label="t('workspace.remove')"
            @click="remove(slot.row)"
          />
        </q-td>
      </template>
    </AdaptiveTable>

    <div class="row items-center q-mt-xl q-mb-sm">
      <div class="text-subtitle1 col">
        {{ t('workspace.universes') }}
      </div>
      <q-btn
        flat
        no-caps
        icon="add"
        data-edit
        :label="t('workspace.addUniverse')"
        data-testid="add-universe"
        @click="addUniverse"
      />
    </div>
    <q-list
      bordered
      separator
    >
      <q-item
        v-for="uni in universes"
        :key="uni.id"
        class="column"
        data-testid="universe-row"
      >
        <div class="row items-center q-col-gutter-sm full-width">
          <div class="col-auto text-weight-bold">
            U{{ uni.attributes.number }}
          </div>
          <q-input
            :model-value="uni.name"
            class="col"
            dense
            borderless
            @change="(v) => save(uni, { name: v })"
          />
          <q-select
            :model-value="sourceOf(uni)"
            class="col-12 col-sm-3"
            dense
            outlined
            clearable
            emit-value
            map-options
            :options="gearOptions"
            :label="t('workspace.universeSource')"
            data-testid="universe-source"
            @update:model-value="(v) => setSource(uni, v)"
          />
          <q-input
            :model-value="uni.attributes.source_port"
            class="col-6 col-sm-2"
            dense
            outlined
            :label="t('workspace.sourcePort')"
            @change="(v) => saveAttr(uni, 'source_port', v)"
          />
          <q-btn
            flat
            dense
            no-caps
            icon="route"
            :label="t('workspace.editChain')"
            data-testid="edit-universe-chain"
            @click="openChain(uni)"
          />
          <q-btn
            flat
            dense
            round
            color="negative"
            icon="delete"
            data-edit
            :aria-label="t('workspace.remove')"
            @click="remove(uni)"
          />
        </div>
        <div class="text-caption text-grey-6">
          {{ chainText(uni) || t('workspace.chainEmpty') }}
        </div>
        <q-expansion-item
          v-if="treeOf(uni).length"
          dense
          icon="account_tree"
          :label="t('workspace.flowDiagram')"
          class="full-width"
        >
          <DmxFlowDiagram
            :steps="treeOf(uni)"
            :universe-number="uni.attributes.number"
          />
        </q-expansion-item>
      </q-item>
      <q-item v-if="!universes.length">
        <q-item-section class="text-grey-6">
          {{ t('workspace.noUniverses') }}
        </q-item-section>
      </q-item>
    </q-list>

    <!-- Only on a job: a venue's base rig has no Link on site to listen with. -->
    <LightingNetworkCheck
      v-if="jobId && !venueId"
      :job-id="jobId"
    />

    <!-- The patch as a console file (MVR for grandMA3, a QLC+ 5 workspace). Job only: a venue's
         base rig is not what a show is programmed from. -->
    <LightingConsoleExport
      v-if="jobId && !venueId"
      :job-id="jobId"
    />

    <FixtureBulkDialog
      v-model="bulkOpen"
      :job-id="jobId"
      @created="(nodes) => $q.notify({ type: 'positive', message: t('workspace.bulkDone', { n: nodes.length }) })"
      @error="failed"
    />
    <FixtureLibraryDialog
      v-model="libraryOpen"
      :job-id="jobId"
    />
    <ChainDialog
      v-model="chainOpen"
      :job-id="jobId"
      :title="`${t('workspace.editChain')}: ${chainNode?.name || ''}`"
      :initial="chainInitial"
      :devices="chainDevices"
      :fields="dmxFields"
      branching
      @save="saveChain"
    />
  </div>
</template>

<script setup>
import { useConfirm } from '@/composables/useConfirm';
import AdaptiveTable from '@/components/AdaptiveTable.vue';
import { apiErrorText } from '@/utils/errors';
import { isRevisionConflict } from '@/utils/graph';
import { computed, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useGraphStore } from '@/stores/graph';
import ChainDialog from '@/components/ChainDialog.vue';
import DmxFlowDiagram from '@/components/DmxFlowDiagram.vue';
import FixtureBulkDialog from '@/components/FixtureBulkDialog.vue';
import FixtureLibraryDialog from '@/components/FixtureLibraryDialog.vue';
import LightingNetworkCheck from '@/components/LightingNetworkCheck.vue';
import LightingConsoleExport from '@/components/LightingConsoleExport.vue';
import LightingIdentifyBar from '@/components/LightingIdentifyBar.vue';
import LightingLampCheck from '@/components/LightingLampCheck.vue';
import LightingDmxMonitor from '@/components/LightingDmxMonitor.vue';
import NumberField from '@/components/NumberField.vue';
import { useLightingIdentify } from '@/composables/useLightingIdentify';
import { useFixtureLibraryStore } from '@/stores/fixtureLibrary';
import { dmxFlags } from '@/utils/dmx';
import {
  chainForm,
  chainSteps,
  dmxTree,
  fixtureView,
  fixturesOf,
  isGear,
  modeAttributes,
  modesForType,
  universeSource,
  universesOf,
} from '@/utils/workspace';

// A venue's Standard Base Rig reuses this editor, so it accepts an optional `venueId`. Store calls
// route by the active graph scope, so passing the right id (venue when present, else job) is enough;
// the fixture library context additionally carries the kind so it hits /venues/.../fixture-types.
const props = defineProps({
  jobId: { type: String, default: null },
  venueId: { type: String, default: null },
});
const scopeId = computed(() => props.venueId || props.jobId);
// Identify flash buttons on the rows, only while this browser has identify on (never on a venue).
const identifyJob = computed(() => (props.venueId ? null : props.jobId));
const { armed: identifyArmedRaw, identify } = useLightingIdentify(identifyJob);
const identifyArmed = computed(() => !!identifyJob.value && identifyArmedRaw.value);
const context = computed(() =>
  props.venueId ? { kind: 'venue', id: props.venueId } : { kind: 'job', id: props.jobId },
);
const { t } = useI18n();
const $q = useQuasar();
const confirm = useConfirm();
const graph = useGraphStore();

const library = useFixtureLibraryStore();
const libraryOpen = ref(false);
const typeOptions = ref([]);
const fileInput = ref(null);
const chainOpen = ref(false);
const chainNode = ref(null);
const chainInitial = ref([]);
const dmxFields = [
  { key: 'connector', label: 'workspace.stepConnector' },
  { key: 'in_port', label: 'workspace.stepIn' },
  { key: 'out_port', label: 'workspace.stepOut' },
];
const numberFields = ['universe', 'dmx_address', 'footprint'];
const textFields = ['location', 'gel', 'purpose'];
const fixtures = computed(() => fixturesOf(graph.devices));
const universes = computed(() => universesOf(graph.devices));
// Universe numbers in the patch (universe nodes and fixtures' own), for the live DMX view.
const universeNumbers = computed(() => [
  ...new Set([
    ...universes.value.map((u) => u.attributes?.number),
    ...fixtures.value.map((f) => f.attributes?.universe),
  ].filter((n) => Number.isInteger(n))),
]);
const chainDevices = computed(() => graph.devices.filter(isGear));
const gearOptions = computed(() =>
  chainDevices.value.map((d) => ({ label: d.name, value: d.id })),
);
const sourceOf = (uni) => universeSource(uni, graph.edges);
const treeOf = (uni) => dmxTree(uni, graph.edges, graph.devices);
const chainText = (uni) => chainSteps(uni, graph.edges, graph.devices).join(' → ');
const flags = computed(() => dmxFlags(fixtures.value.map(fixtureView)));
const flagsOf = (fixture) => flags.value.get(fixture.id) || { conflict: false, overflow: false };

const columns = computed(() => [
  { name: 'name', label: t('workspace.colName'), field: 'name', align: 'left', min: 140, width: 180, grow: 3, required: true },
  { name: 'universe', label: t('lights.colUniverse'), field: () => '', align: 'left', min: 90, width: 100, grow: 0 },
  { name: 'dmx_address', label: t('lights.colAddress'), field: () => '', align: 'left', min: 90, width: 100, grow: 0 },
  { name: 'fixture_type', label: t('lights.colFixtureType'), field: () => '', align: 'left', min: 140, width: 180, grow: 2 },
  { name: 'channel_mode', label: t('lights.colChannelMode'), field: () => '', align: 'left', min: 110, width: 140, grow: 1 },
  { name: 'footprint', label: t('lights.colFootprint'), field: () => '', align: 'left', min: 90, width: 100, grow: 0 },
  { name: 'location', label: t('lights.colLocation'), field: () => '', align: 'left', min: 110, width: 150, grow: 1.5 },
  { name: 'gel', label: t('lights.colGel'), field: () => '', align: 'left', min: 80, width: 110, grow: 0.5 },
  { name: 'purpose', label: t('lights.colPurpose'), field: () => '', align: 'left', min: 110, width: 150, grow: 1.5 },
  { name: 'check', label: t('lights.colStatus'), field: () => '', align: 'center', min: 72, width: 80, grow: 0 },
  { name: 'actions', label: '', field: () => '', align: 'right', min: 100, width: 100, grow: 0 },
]);

const failed = (err) =>
  $q.notify({ type: 'negative', message: apiErrorText(err) });

async function saveAttr(node, key, value) {
  try {
    await graph.updateDevice(scopeId.value, node.id, { attributes: { [key]: value } });
  } catch (err) {
    if (!isRevisionConflict(err)) failed(err);
  }
}

function filterTypes(value, update) {
  update(() => {
    const needle = value.toLowerCase();
    typeOptions.value = library.types.map((t_) => t_.name).filter((n) => n.toLowerCase().includes(needle));
  });
}

const modeOptions = ref([]);
function filterModes(fixture, value, update) {
  update(() => {
    const needle = value.toLowerCase();
    const current = graph.devices.find((d) => d.id === fixture.id) || fixture;
    modeOptions.value = modesForType(library.types, current.attributes.fixture_type)
      .map((m) => m.name)
      .filter((n) => n.toLowerCase().includes(needle));
  });
}

// A library mode brings its footprint; a name typed in for the first time is created in the
// library with the row's current footprint.
async function chooseMode(row, name) {
  const fixture = graph.devices.find((d) => d.id === row.id) || row;
  const mode = modesForType(library.types, fixture.attributes.fixture_type).find((m) => m.name === name);
  await save(fixture, {
    attributes: mode ? modeAttributes(mode) : { channel_mode: name || null },
  });
  library.fetch(context.value).catch(() => {});
}

async function save(node, changes) {
  try {
    await graph.updateDevice(scopeId.value, node.id, changes);
  } catch (err) {
    if (!isRevisionConflict(err)) failed(err);
  }
}

async function addUniverse() {
  try {
    await graph.createUniverse(scopeId.value, {});
  } catch (err) {
    failed(err);
  }
}

async function setSource(uni, deviceId) {
  try {
    await graph.setUniverseSource(scopeId.value, uni.id, deviceId || null, uni.attributes.source_port || '');
  } catch (err) {
    failed(err);
  }
}

function openChain(uni) {
  chainNode.value = uni;
  chainInitial.value = chainForm(uni, graph.edges, graph.devices);
  chainOpen.value = true;
}

async function saveChain(steps) {
  try {
    await graph.replaceChain(scopeId.value, 'universe', chainNode.value.id, steps);
    chainOpen.value = false;
  } catch (err) {
    failed(err);
  }
}

async function importFile(event) {
  const file = event.target.files?.[0];
  event.target.value = '';
  // Fixture file import is job-only (no venue import route); venues build their rig in-app.
  if (!file || !props.jobId) return;
  try {
    const result = await graph.importFixtures(props.jobId, file);
    $q.notify({
      type: result.errors?.length ? 'warning' : 'positive',
      message: t('workspace.imported', { n: result.created }),
    });
  } catch (err) {
    failed(err);
  }
}

const bulkOpen = ref(false);

async function addFixtures(count) {
  try {
    for (let i = 0; i < count; i += 1) {
      await graph.createFixture(scopeId.value, { footprint: 1 });
    }
  } catch (err) {
    failed(err);
  }
}

onMounted(() => library.fetch(context.value).catch(() => {}));

function remove(fixture) {
  confirm({ title: t('workspace.remove'), message: fixture.name, okLabel: t('workspace.remove'), danger: true }).onOk(
    async () => {
      try {
        await graph.deleteDevice(scopeId.value, fixture.id);
      } catch (err) {
        if (!isRevisionConflict(err)) failed(err);
      }
    },
  );
}
</script>
