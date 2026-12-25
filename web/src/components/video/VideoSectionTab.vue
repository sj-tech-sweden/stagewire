<template>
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
      data-edit
      :label="section.kind === 'video_input' ? t('workspace.addVideoInput') : t('workspace.addVideoOutput')"
      :data-testid="section.kind === 'video_input' ? 'add-video-input' : 'add-video-output'"
      @click="addRows(section.kind === 'video_input' ? 'inputs' : 'outputs', 1)"
    />
    <q-btn
      flat
      dense
      no-caps
      icon="playlist_add"
      data-edit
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
            :aria-label="t('workspace.colName')"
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
            data-edit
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
        <NumberField
          :aria-label="slot.col.label"
          :model-value="slot.row.position"
          integer
          borderless
          style="width: 56px"
          @update:model-value="(v) => setNumber(slot.row, section.kind, v)"
        />
      </q-td>
    </template>
    <template #body-cell-name="slot">
      <q-td :props="slot">
        <q-input
          :aria-label="slot.col.label"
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
          :aria-label="slot.col.label"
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
          :aria-label="slot.col.label"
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
          data-edit
          :aria-label="t('workspace.remove')"
          @click="removeNode(slot.row)"
        />
      </q-td>
    </template>
  </AdaptiveTable>
</template>

<script setup>
// One of the video plan's row tabs (sources, displays, cameras ...): its toolbar and its table of rows.
// Split out of VideoEditor.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import { inject } from 'vue';
import AdaptiveTable from '@/components/AdaptiveTable.vue';
import ConnectorSelect from '@/components/ConnectorSelect.vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import StockwireProductPicker from '@/components/StockwireProductPicker.vue';
import NumberField from '@/components/NumberField.vue';
import { VIDEO_EDITOR } from '@/components/video/context';

const {
  addRows,
  chain,
  gearItems,
  openBulk,
  openChain,
  openFlow,
  openVideoNotes,
  openVideoRowEdit,
  removeNode,
  save,
  saveAttr,
  setNumber,
  setSource,
  sourceOf,
  sourceTypes,
  t,
  videoSummary,
} = inject(VIDEO_EDITOR);
defineProps({
  section: { type: Object, required: true },
});
</script>

<style scoped>
/* moved from VideoEditor.vue: a parent's scoped styles do not reach a child */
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
</style>
