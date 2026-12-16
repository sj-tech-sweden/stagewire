<template>
  <div data-testid="device-editor">
    <div class="row items-center q-mb-md">
      <div class="text-subtitle1 col">
        {{ t('devices.title') }}
      </div>
      <q-btn
        outline
        no-caps
        icon="video_library"
        :label="t('devices.videoTemplates')"
        class="q-mr-sm"
        data-testid="video-template-picker"
      >
        <!-- A menu of tappable items (not a hover-only dropdown): on phones the whole list is
             reachable by tap, and each item closes the menu before the device is created. -->
        <q-menu>
          <q-list style="min-width: 260px">
            <q-item
              v-for="template in VIDEO_DEVICE_TEMPLATES"
              :key="template.id"
              v-close-popup
              clickable
              :data-testid="`video-template-${template.id}`"
              @click="addTemplate(template)"
            >
              <q-item-section avatar>
                <q-icon :name="template.icon" />
              </q-item-section>
              <q-item-section>
                <q-item-label>{{ t(template.nameKey) }}</q-item-label>
              </q-item-section>
            </q-item>
          </q-list>
        </q-menu>
      </q-btn>
      <q-btn
        color="primary"
        no-caps
        icon="add"
        data-edit
        :label="t('devices.createDevice')"
        data-testid="new-device"
        @click="openDialog(null)"
      />
    </div>

    <div
      v-if="!gear.length"
      class="text-grey-6"
    >
      {{ t('workspace.noGear') }}
    </div>

    <q-list
      v-else-if="$q.screen.lt.sm"
      bordered
      separator
    >
      <q-item
        v-for="device in gear"
        :key="device.id"
        clickable
        @click="openDialog(device)"
      >
        <q-item-section>
          <q-item-label>{{ device.name }}</q-item-label>
          <q-item-label caption>
            {{ typeLabel(device) }} · {{ portsLabel(device) }}
          </q-item-label>
        </q-item-section>
        <q-item-section side>
          <q-btn
            flat
            dense
            round
            icon="visibility"
            :aria-label="t('app.actions.inspect')"
            data-testid="inspect-device"
            @click.stop="inspect(device)"
          />
          <q-btn
            flat
            dense
            round
            icon="edit"
            :aria-label="t('app.actions.edit')"
            data-testid="edit-device"
            @click.stop="openDialog(device)"
          />
          <q-btn
            flat
            dense
            round
            color="negative"
            icon="delete"
            data-edit
            :aria-label="t('workspace.remove')"
            data-testid="delete-device"
            @click.stop="remove(device)"
          />
        </q-item-section>
      </q-item>
    </q-list>

    <AdaptiveTable
      v-else
      table-id="devices"
      flat
      dense
      bordered
      virtual-scroll
      :virtual-scroll-item-size="44"
      :rows="gear"
      :columns="columns"
      row-key="id"
      :rows-per-page-options="[0]"
      hide-bottom
      class="sticky-header-table"
      style="max-height: 70vh"
      data-testid="device-table"
    >
      <template #body-cell-name="slot">
        <q-td :props="slot">
          <q-input
            :model-value="slot.row.name"
            dense
            borderless
            @change="(v) => quickSave(slot.row, { name: v })"
          />
        </q-td>
      </template>
      <template #body-cell-type="slot">
        <q-td :props="slot">
          {{ typeLabel(slot.row) }}
        </q-td>
      </template>
      <template #body-cell-ports="slot">
        <q-td :props="slot">
          {{ portsLabel(slot.row) }}
        </q-td>
      </template>
      <template #body-cell-io="slot">
        <q-td :props="slot">
          <span v-if="effective(slot.row)">
            {{ effective(slot.row).input_count ?? '–' }} / {{ effective(slot.row).output_count ?? '–' }}
          </span>
        </q-td>
      </template>
      <template #body-cell-weight="slot">
        <q-td :props="slot">
          {{ effective(slot.row)?.weight_kg_effective ?? '' }}
          <q-badge
            v-if="effective(slot.row)?.weight_source === 'stockwire' && stockwire.isEnabled"
            color="teal"
            label="SW"
          />
        </q-td>
      </template>
      <template #body-cell-power="slot">
        <q-td :props="slot">
          {{ effective(slot.row)?.power_watts_effective ?? '' }}
          <q-badge
            v-if="effective(slot.row)?.power_source === 'stockwire' && stockwire.isEnabled"
            color="teal"
            label="SW"
          />
        </q-td>
      </template>
      <template #body-cell-inlet="slot">
        <q-td :props="slot">
          <q-select
            :model-value="slot.row.attributes?.power_inlet || 'iec_c13'"
            :options="POWER_INLETS"
            emit-value
            map-options
            dense
            borderless
            data-testid="device-inlet"
            @update:model-value="(v) => saveInlet(slot.row, v)"
          />
          <div
            v-if="pluggedInto(slot.row)"
            class="text-caption text-grey-6"
          >
            → {{ pluggedInto(slot.row) }}
          </div>
        </q-td>
      </template>
      <template #body-cell-patched="slot">
        <q-td :props="slot">
          {{ effective(slot.row)?.patch_point_count || '' }}
        </q-td>
      </template>
      <template #body-cell-actions="slot">
        <q-td :props="slot">
          <q-btn
            flat
            dense
            round
            icon="visibility"
            :aria-label="t('app.actions.inspect')"
            data-testid="inspect-device"
            @click="inspect(slot.row)"
          />
          <q-btn
            flat
            dense
            round
            icon="edit"
            :aria-label="t('app.actions.edit')"
            data-testid="edit-device"
            @click="openDialog(slot.row)"
          />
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

    <DeviceDialog
      v-model="dialogOpen"
      :node="editing"
      :effective="editing ? graph.effective[editing.id] : null"
      :job-id="props.jobId"
      :saving="saving"
      @save="save"
    />
  </div>
</template>

<script setup>
import AdaptiveTable from '@/components/AdaptiveTable.vue';
import { apiErrorText } from '@/utils/errors';
import { isRevisionConflict } from '@/utils/graph';
import { computed, onMounted, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useGraphStore } from '@/stores/graph';
import { useStockwireStore } from '@/stores/stockwire';
import DeviceDialog from '@/components/DeviceDialog.vue';
import { POWER_INLETS, connectorLabel, deviceCreateBody, devicePatch, freeshowBinding, isGear, portGroups, shureReceiverConfig, shureReceiverPorts } from '@/utils/workspace';
import { VIDEO_DEVICE_TEMPLATES, instantiateTemplate } from '@/utils/videoDeviceTemplates';

// A venue's Standard Base Rig reuses this editor, so it accepts an optional `venueId`; store calls
// route by the active graph scope, so passing the right id (venue when present, else job) is enough.
const props = defineProps({
  jobId: { type: String, default: null },
  venueId: { type: String, default: null },
});
const scopeId = computed(() => props.venueId || props.jobId);
const { t, te } = useI18n();
const $q = useQuasar();
const graph = useGraphStore();
const stockwire = useStockwireStore();
const dialogOpen = ref(false);
const editing = ref(null);

const gear = computed(() =>
  graph.devices.filter((d) => isGear(d) && d.kind !== 'case').sort((a, b) => a.name.localeCompare(b.name)),
);
const columns = computed(() => [
  { name: 'name', label: t('devices.name'), field: 'name', align: 'left', min: 150, width: 200, grow: 3, required: true },
  { name: 'type', label: t('devices.type'), field: 'kind', align: 'left', min: 110, width: 150, grow: 1 },
  { name: 'ports', label: t('devices.ports'), field: () => '', align: 'left', min: 140, width: 220, grow: 2 },
  { name: 'io', label: `${t('devices.inputs')} / ${t('devices.outputs')}`, field: () => '', align: 'left', min: 90, width: 110, grow: 0 },
  { name: 'weight', label: t('devices.weight'), field: () => '', align: 'right', min: 90, width: 110, grow: 0 },
  { name: 'power', label: t('devices.power'), field: () => '', align: 'right', min: 90, width: 110, grow: 0 },
  { name: 'inlet', label: t('workspace.colInlet'), field: () => '', align: 'left', min: 120, width: 160, grow: 1 },
  { name: 'patched', label: t('workspace.chain'), field: () => '', align: 'right', min: 80, width: 100, grow: 0 },
  { name: 'actions', label: '', field: () => '', align: 'right', min: 90, width: 110, grow: 0 },
]);

const effective = (device) => graph.effective[device.id];
// A device's kind is one of our types or, for gear imported from Stockwire, the free-text category
// it came with ("Microphones"), which has no translation: show it as it is instead of a missing key.
const typeLabel = (device) => {
  if (!device.kind) return '';
  const key = `devices.types.${device.kind}`;
  return te(key) ? t(key) : device.kind;
};
const portsLabel = (device) =>
  portGroups(device.ports)
    .map((g) => `${{ in: '↓', out: '↑', both: '↕' }[g.direction]}${g.count || ''} ${connectorLabel(g.connector)}`.trim())
    .join(', ');

// A device's power inlet is edited in the table; where it is plugged in comes from its node.
const pluggedInto = (device) =>
  graph.devices.find((d) => d.id === device.attributes?.power_node_id)?.name || '';
async function saveInlet(device, value) {
  try {
    await graph.updateDevice(scopeId.value, device.id, { attributes: { power_inlet: value } });
  } catch (err) {
    if (!isRevisionConflict(err)) failed(err);
  }
}

const refresh = () => graph.fetchEffective(scopeId.value).catch(() => {});
onMounted(refresh);
watch(() => graph.devices.length, refresh);

const failed = (err) =>
  $q.notify({ type: 'negative', message: apiErrorText(err) });

function openDialog(device) {
  editing.value = device;
  dialogOpen.value = true;
}

// Open the DeviceInspector for a device. In the job workspace this selects the device so the
// inspector renders (as a bottom dialog on phones); in the venue base-rig it drives the inline
// inspector. Setting the shared store id keeps a single source of truth across pages.
function inspect(device) {
  graph.selectedDeviceId = device.id;
}

// Quick-add a typed video device from a template. `createDevices` posts to /graph/devices/batch,
// which already publishes `graph.device.upsert`, so selecting the new id is all the refresh the
// live graph needs (no separate fetch of the whole graph).
async function addTemplate(template) {
  try {
    const created = await graph.createDevices(scopeId.value, [instantiateTemplate(template, t(template.nameKey))]);
    if (created[0]?.id) graph.selectedDeviceId = created[0].id;
    refresh();
  } catch (err) {
    failed(err);
  }
}

async function quickSave(device, changes) {
  try {
    await graph.updateDevice(scopeId.value, device.id, changes);
  } catch (err) {
    if (!isRevisionConflict(err)) failed(err);
  }
}

// One save at a time: the dialog's Save shows `saving` and a second press is ignored.
const saving = ref(false);
async function save(...args) {
  if (saving.value) return;
  saving.value = true;
  try {
    await saveNow(...args);
  } finally {
    saving.value = false;
  }
}
async function saveNow(form) {
  try {
    if (editing.value) {
      await graph.updateDevice(scopeId.value, editing.value.id, devicePatch(editing.value, form));
    } else {
      const created = await graph.createAudioDevice(scopeId.value, deviceCreateBody(form));
      // The legacy create route ignores the free-form `attributes` bag, so a FreeShow binding
      // typed on a brand-new device is written with a follow-up graph PATCH (which merges
      // attributes) instead of being silently dropped.
      const freeshow = freeshowBinding(form);
      if (created?.id && freeshow) {
        await graph.updateDevice(scopeId.value, created.id, { attributes: { freeshow } });
      }
      // The legacy create endpoint ignores the free-form attributes bag. Write the Shure
      // receiver config and its derived out{n}/rf{n} ports with a follow-up PATCH so a
      // receiver created from the Device Editor is a *valid* Shure row (not half-valid).
      if (created?.id && form.device_type === 'wireless_receiver') {
        const shure = shureReceiverConfig(form);
        await graph.updateDevice(scopeId.value, created.id, {
          attributes: { shure },
          ports: shureReceiverPorts(shure.channel_count),
        });
      }
    }
    dialogOpen.value = false;
    refresh();
  } catch (err) {
    if (!isRevisionConflict(err)) failed(err);
  }
}

function remove(device) {
  $q.dialog({ title: t('workspace.remove'), message: device.name, cancel: true, persistent: true }).onOk(
    async () => {
      try {
        await graph.deleteDevice(scopeId.value, device.id);
      } catch (err) {
        if (err.response?.status === 409) {
          $q.notify({ type: 'warning', message: t('workspace.deviceInUse') });
        } else {
          failed(err);
        }
      }
    },
  );
}
</script>
