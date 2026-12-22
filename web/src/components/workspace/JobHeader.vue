<template>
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
        <q-btn
          v-if="auth.canEdit"
          flat
          no-caps
          icon="content_copy"
          :label="t('jobCopy.action')"
          data-testid="open-copy-job"
          @click="copyJobOpen = true"
        />
        <KeepOfflineToggle :job-id="jobId" />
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
            <KeepOfflineToggle
              :job-id="jobId"
              as-item
            />
            <q-item
              v-if="auth.canEdit"
              v-close-popup
              clickable
              data-testid="more-copy-job"
              @click="copyJobOpen = true"
            >
              <q-item-section avatar>
                <q-icon name="content_copy" />
              </q-item-section>
              <q-item-section>{{ t('jobCopy.action') }}</q-item-section>
            </q-item>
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
</template>

<script setup>
// The job page's header: title, dates, status, the job menu (import, export, share, reports) and its hidden file inputs.
// Split out of JobWorkspacePage.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import { inject } from 'vue';
import HistoryControls from '@/components/HistoryControls.vue';
import LiveStatusChip from '@/components/LiveStatusChip.vue';
import KeepOfflineToggle from '@/components/offline/KeepOfflineToggle.vue';
import { WORKSPACE_PAGE } from '@/components/workspace/context';

const {
  auth,
  availabilityOpen,
  baseFileAccept,
  baseFileInput,
  catalogOpen,
  copyJobOpen,
  exportList,
  formatEventDate,
  graph,
  importFixturesFile,
  importInput,
  job,
  jobDialog,
  jobId,
  labelsDialog,
  live,
  loadPlugins,
  onBaseFile,
  onHistoryRestore,
  onWwbFile,
  openInStockwire,
  plugins,
  reportDialog,
  router,
  shareOpen,
  specsBusy,
  startBaseImport,
  startWwbImport,
  stockwireStore,
  t,
  updateFromStockwire,
  wwbFileInput,
} = inject(WORKSPACE_PAGE);
</script>

<style scoped>
/* moved from JobWorkspacePage.vue with this markup */
/* Header layout. The title block used to be a bare `.col` (flex-basis 0) beside ~9 action buttons
   in one wrapping row, so at tablet/narrow-desktop widths the buttons claimed the line and the
   title was squeezed into a one-word-per-line column. Now the title has a real minimum basis
   (18rem): when the actions no longer fit beside it, the actions row wraps onto its own line
   under the title instead of crushing it. Both blocks wrap internally, so nothing scrolls
   horizontally. */
.job-header {
  gap: 8px 12px;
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
</style>
