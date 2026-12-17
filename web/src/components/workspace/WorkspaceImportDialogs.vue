<template>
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
</template>

<script setup>
// The job page's import dialogs: base scenes per channel list and the two-step Wireless Workbench import.
// Split out of JobWorkspacePage.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import { inject } from 'vue';
import { WORKSPACE_PAGE } from '@/components/workspace/context';

const {
  baseFileInput,
  baseImportFile,
  baseImportKind,
  baseImportListId,
  baseImportOpen,
  baseUploading,
  channelListOptions,
  chooseWwbFile,
  confirmWwbImport,
  existingBaseFiles,
  loadExistingBase,
  removeBaseFile,
  t,
  uploadBaseFile,
  wwbChannelOptions,
  wwbImporting,
  wwbListId,
  wwbMapping,
  wwbParseChannels,
  wwbParseOpen,
  wwbParseRows,
  wwbPickOpen,
  wwbRowGroup,
  wwbRowHint,
} = inject(WORKSPACE_PAGE);
</script>
