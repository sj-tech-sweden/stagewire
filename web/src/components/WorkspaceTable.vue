<template>
  <div>
    <q-list
      v-if="$q.screen.lt.sm"
      separator
    >
      <q-item
        v-for="device in devices"
        :key="device.id"
        clickable
        :active="device.id === selectedId"
        @click="emit('select', device.id)"
      >
        <q-item-section>
          <q-item-label>{{ device.name }}</q-item-label>
          <q-item-label caption>
            {{ device.domain }} · {{ device.kind || '—' }}
          </q-item-label>
          <q-item-label
            v-if="device.notes"
            caption
          >
            <NotesDisplay
              :notes="device.notes"
              :rows="2"
            />
          </q-item-label>
        </q-item-section>
        <q-item-section side>
          <EcStatusChip
            v-if="needsBookingRequest(device) && stockwire.isEnabled"
            :label="t('workspace.unbooked')"
            tone="warning"
          />
          <EcStatusChip
            v-else-if="device.stockwire_booked && stockwire.isEnabled"
            :label="t('workspace.booked')"
            tone="success"
          />
        </q-item-section>
      </q-item>
    </q-list>

    <AdaptiveTable
      v-else
      table-id="gear"
      flat
      dense
      virtual-scroll
      :virtual-scroll-item-size="44"
      :rows="devices"
      :columns="columns"
      row-key="id"
      :rows-per-page-options="[0]"
      hide-bottom
      class="ec-sticky-header"
      style="max-height: 70vh"
      data-testid="workspace-table"
      @row-click="(_, row) => emit('select', row.id)"
    >
      <template #body-cell-name="slot">
        <q-td
          :props="slot"
          :style="slot.row.id === selectedId ? 'background: var(--ec-tint-success)' : undefined"
        >
          <q-input
            :aria-label="slot.col.label"
            :model-value="slot.row.name"
            dense
            borderless
            @click.stop
            @change="(v) => save(slot.row, { name: v })"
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
              data-testid="workspace-table-edit-notes"
              @click="openNotes(slot.row)"
            />
          </div>
        </q-td>
      </template>
      <template
        v-if="stockwire.isEnabled"
        #body-cell-stockwire="slot"
      >
        <q-td :props="slot">
          <q-btn
            v-if="needsBookingRequest(slot.row)"
            dense
            no-caps
            color="warning"
            text-color="black"
            icon="add_shopping_cart"
            data-edit
            :label="t('workspace.requestAdd')"
            @click.stop="emit('request-booking', slot.row)"
          />
          <EcStatusChip
            v-else-if="slot.row.stockwire_booked"
            :label="t('workspace.booked')"
            tone="success"
          />
          <span
            v-else-if="slot.row.stockwire_product_name"
            class="text-grey-6"
          >{{ slot.row.stockwire_product_name }}</span>
        </q-td>
      </template>
    </AdaptiveTable>

    <!-- Shared markdown editor for table-row notes; opened from each row's notes cell. -->
    <MarkdownEditorDialog
      v-model="notesOpen"
      :title="t('workspace.colNotes')"
      :value="notesTarget?.notes || ''"
      @save="(text) => notesTarget && save(notesTarget, { notes: text })"
    />
  </div>
</template>

<script setup>
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import AdaptiveTable from '@/components/AdaptiveTable.vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import MarkdownEditorDialog from '@/components/MarkdownEditorDialog.vue';
import { apiErrorText } from '@/utils/errors';
import { isRevisionConflict } from '@/utils/graph';
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useGraphStore } from '@/stores/graph';
import { useStockwireStore } from '@/stores/stockwire';
import { isPowerNode, needsBookingRequest, powerInletLabel } from '@/utils/workspace';

// A venue's Standard Base Rig reuses this table, so it accepts an optional `venueId`; store calls
// route by the active graph scope, so passing the right id (venue when present, else job) is enough.
const props = defineProps({
  jobId: { type: String, default: null },
  venueId: { type: String, default: null },
  devices: { type: Array, default: () => [] },
  selectedId: { type: String, default: null },
});
const emit = defineEmits(['select', 'request-booking']);

const { t } = useI18n();
const $q = useQuasar();
const graph = useGraphStore();
const stockwire = useStockwireStore();
const scopeId = computed(() => props.venueId || props.jobId);

const columns = computed(() => {
  const cols = [
    { name: 'name', label: t('workspace.colName'), field: 'name', align: 'left', min: 150, width: 200, grow: 3, required: true },
    { name: 'domain', label: t('workspace.colDomain'), field: 'domain', align: 'left', min: 80, width: 100, grow: 0 },
    { name: 'kind', label: t('workspace.colKind'), field: 'kind', align: 'left', min: 110, width: 150, grow: 1 },
    { name: 'inlet', label: t('workspace.colInlet'), field: (row) => (isPowerNode(row) ? '' : powerInletLabel(row.attributes?.power_inlet)), align: 'left', min: 100, width: 140, grow: 1 },
    { name: 'stockwire', label: t('workspace.colStockwire'), field: 'stockwire_product_name', align: 'left', min: 150, width: 200, grow: 1.5 },
    { name: 'notes', label: t('workspace.colNotes'), field: 'notes', align: 'left', min: 140, width: 200, grow: 2 },
  ];
  // The stockwire column (booking status / linked product) is an integration concern; drop it when
  // the integration is disabled so no stockwire data is surfaced.
  return stockwire.isEnabled ? cols : cols.filter((c) => c.name !== 'stockwire');
});

// Table-row notes open the shared MarkdownEditorDialog; the dialog seeds from the row and saves back
// through the normal device save.
const notesOpen = ref(false);
const notesTarget = ref(null);
function openNotes(row) {
  notesTarget.value = row;
  notesOpen.value = true;
}

async function save(row, changes) {
  try {
    await graph.updateDevice(scopeId.value, row.id, changes);
  } catch (err) {
    if (!isRevisionConflict(err)) {
      $q.notify({ type: 'negative', message: apiErrorText(err) });
    }
  }
}
</script>
