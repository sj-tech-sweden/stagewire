<template>
  <div class="row items-center q-gutter-sm q-mb-sm wrap">
    <q-input
      :model-value="list.name"
      dense
      outlined
      class="col-12 col-sm-4"
      :label="t('workspace.listName')"
      data-testid="list-name-input"
      @change="(v) => save(list, { name: v })"
    />
    <div class="row items-center q-gutter-sm">
      <q-btn
        color="primary"
        no-caps
        icon="add"
        data-edit
        :label="t('workspace.addChannel')"
        data-testid="add-channel"
        @click="addChannels(1)"
      />
      <!-- The console's native stereo inputs (GLD ST 1 / ST 2, CQ ST 1..3) at their fixed
           numbers after the mono strips (issue #312) -->
      <q-btn
        v-if="stereoInputs.show"
        flat
        no-caps
        icon="settings_input_component"
        data-edit
        :label="t('workspace.addStereoInputs', { n: stereoInputs.missing })"
        data-testid="add-stereo-inputs"
        @click="addStereoInputs"
      />
      <q-btn
        flat
        no-caps
        icon="playlist_add"
        data-edit
        :label="t('workspace.bulkAdd')"
        data-testid="bulk-channels"
        @click="bulkChannels = true"
      />
      <q-btn
        flat
        no-caps
        icon="swap_vert"
        data-edit
        :label="t('workspace.moveChannels')"
        :disable="!channels.length"
        data-testid="move-channels"
        @click="moveOpen = true"
      />
      <!-- Follow the console's PAFL (issue #339): this tab only, off by default -->
      <q-toggle
        v-if="contextKind === 'job'"
        :model-value="consoleFollow.listId === list.id"
        data-view-ok
        dense
        icon="headphones"
        :label="t('workspace.followConsole')"
        data-testid="follow-console"
        @update:model-value="(on) => (on ? consoleFollow.start(list.id) : consoleFollow.stop())"
      >
        <q-tooltip max-width="320px">
          {{ t("workspace.followConsoleHint") }}
        </q-tooltip>
      </q-toggle>
      <!-- Line-check checklist (issue #344): shared by everyone on the job, live -->
      <template v-if="contextKind === 'job'">
        <q-btn
          v-if="!checkRunning && auth.canEdit"
          flat
          no-caps
          icon="checklist"
          :label="t('workspace.lineCheckStart')"
          data-testid="line-check-start"
          @click="runLineCheck('start')"
        >
          <q-tooltip max-width="320px">
            {{ t("workspace.lineCheckHint") }}
          </q-tooltip>
        </q-btn>
        <template v-else>
          <EcStatusChip
            icon="checklist"
            tone="success"
            data-testid="line-check-progress"
          >
            {{ t("workspace.lineCheckProgress", { heard: heardCount, total: channels.length }) }}
          </EcStatusChip>
          <q-btn
            v-if="auth.canEdit"
            flat
            dense
            no-caps
            icon="restart_alt"
            :label="t('workspace.lineCheckRestart')"
            data-testid="line-check-restart"
            @click="runLineCheck('start')"
          />
          <q-btn
            v-if="auth.canEdit"
            flat
            dense
            no-caps
            icon="stop"
            :label="t('workspace.lineCheckEnd')"
            data-testid="line-check-end"
            @click="runLineCheck('end')"
          />
        </template>
      </template>
      <q-btn
        v-if="contextKind === 'job'"
        flat
        no-caps
        :icon="picking ? 'check' : 'checklist'"
        :label="picking ? t('bulkRows.selectDone') : t('bulkRows.select')"
        :disable="!channels.length"
        data-testid="select-rows"
        @click="togglePicking"
      />
      <q-btn
        v-if="picking"
        color="primary"
        no-caps
        icon="drive_file_rename_outline"
        data-edit
        :label="t('bulkRows.open', { count: pickedIds.length })"
        :disable="!pickedIds.length"
        data-testid="bulk-edit-open"
        @click="bulkOpen = true"
      />
      <q-btn
        v-if="contextKind === 'job' && stockwire.isEnabled"
        flat
        no-caps
        icon="cloud_upload"
        data-edit
        :loading="syncing"
        :label="t('workspace.syncStockwire')"
        data-testid="sync-stockwire"
        @click="syncStockwire"
      />
    </div>
    <q-space />
    <q-btn
      flat
      dense
      no-caps
      color="negative"
      icon="delete"
      data-edit
      :label="t('workspace.deleteList')"
      class="q-ml-auto"
      @click="removeList"
    />
  </div>
</template>

<script setup>
// The channel list's toolbar: list name, add channels/stereo inputs, pick mode, bulk actions, presets, Stockwire sync and delete list.
// Split out of ChannelListEditor.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import { inject } from 'vue';
import { CHANNEL_LIST } from '@/components/channels/context';

const {
  addChannels,
  addStereoInputs,
  auth,
  bulkChannels,
  bulkOpen,
  channels,
  checkRunning,
  consoleFollow,
  contextKind,
  heardCount,
  list,
  moveOpen,
  pickedIds,
  picking,
  removeList,
  runLineCheck,
  save,
  stereoInputs,
  stockwire,
  syncStockwire,
  syncing,
  t,
  togglePicking,
} = inject(CHANNEL_LIST);
</script>
