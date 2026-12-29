import { applyOutletEvent } from '@/utils/plotFrame';
import { useMicPlanStore } from '@/stores/micplan';
import { useShureReceiverPresetsStore } from '@/stores/shureReceiverPresets';
import { useShureStatusStore } from '@/stores/shureStatus';
import { useLightingChecksStore } from '@/stores/lightingChecks';
import { useLightingLooksStore } from '@/stores/lightingLooks';
import { useLightingNetworkStore } from '@/stores/lightingNetwork';
import { useFixtureLibraryStore } from '@/stores/fixtureLibrary';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';
import { powerChanged } from '@/composables/usePowerRealtime';

// The job workspace's realtime event routing (#378), moved out of JobWorkspacePage.vue: which
// store or page action each event of the job's socket (useJobSocket) goes to. The page passes in
// what it owns (its stores, the plot frame, its reload and check hooks); the stores that only
// this routing touches are looked up here.
const DATA_EVENTS = /^(graph\.|job\.|list\.|channel\.|device\.)/;

export function useWorkspaceEvents({
  jobId,
  graph,
  history,
  lineCheck,
  syncStore,
  consoleFollow,
  mixerLevels,
  plotFrame,
  modesVersion,
  notifyGone,
  scheduleChecks,
  scheduleUnsentCheck,
  onHistoryRestore,
  onJobChanged,
}) {
  return (event) => {
    if (event.type === 'line_check.update') {
      // the line-check checklist ticked, started or ended (issue #344), from any tab or from Link
      lineCheck.apply(event.payload);
      return;
    }
    if (event.type === 'sync.assignment.update') {
      // a pushed list's options changed in another tab (issue #343: mixer data without a mic plan)
      syncStore.applyAssignment(event.payload);
      return;
    }
    if (event.type === 'mixer.selection') {
      // the input in PAFL on the console (issue #339); only followed when this tab asked for it
      consoleFollow.apply(event.payload);
      return;
    }
    if (event.type === 'mixer.levels') {
      // live meters for the mic plan views (issue #342); only sent to tabs that asked for them
      mixerLevels.apply(event.payload);
      return;
    }
    if (event.type === 'job.delete') {
      // deleted elsewhere: say so and lead back to the job list, instead of letting edits 404
      notifyGone('live.jobDeleted', '/', 'live.toJobs');
      return;
    }
    if (event.type?.startsWith('graph.')) {
      graph.applyRealtimeEvent(event);
      scheduleChecks();
    } else if (event.type === 'history.restore' || event.type === 'job.filled') {
      // job.filled: the job was filled from an earlier job (#381), all of it is new
      onHistoryRestore();
    } else if (event.type === 'acoustics.ready') {
      // a numerical room-mode solve for this room finished (api audio/mode_cache.py)
      modesVersion.value += 1;
      plotFrame.loadPressure();
    } else if (event.type === 'job.update' || event.type === 'stockwire.job.upsert') {
      // stockwire.job.upsert: the job changed through its Stockwire link (link, refresh on open,
      // venue answer); it carries the whole job like job.update (api stockwire/router.py)
      onJobChanged(event.payload);
    } else if (event.type === 'outlet.upsert' || event.type === 'outlet.delete') {
      // the venue's outlets changed (placed, moved, removed) in another client or the base-rig editor
      plotFrame.outlets.value = applyOutletEvent(plotFrame.outlets.value, event, true);
      powerChanged();
    } else if (event.type === 'power_group.upsert' || event.type === 'power_group.delete') {
      // the venue's boards and circuits changed: the map's group list and every power view reload
      plotFrame.loadGroups();
      powerChanged();
    } else if (event.type === 'micplan.upsert') {
      // A co-editor (or Link) changed a mic plan. The event carries ids only; the store re-reads
      // the plan through the authenticated GET if this client has that list open.
      useMicPlanStore().onRealtime(event.payload, jobId);
    } else if (event.type === 'video.sync.proposal') {
      // The video Link tab reads the shared store; keep its approval prompts live.
      useSyncUtilitiesStore().loadVideo(jobId);
    } else if (event.type === 'shure.status') {
      // Transient receiver telemetry from Link (issue #198, phase 4). Realtime only: there is
      // no persisted REST form, so applying it to the store is the whole sync path.
      useShureStatusStore().apply(event, jobId);
    } else if (event.type === 'lighting.network.result') {
      // The Lights tab's network check (Link protocol 34). Realtime only: the report is not stored,
      // so applying it to the store is the whole sync path.
      useLightingNetworkStore().apply(event, jobId);
    } else if (event.type === 'lighting.rdm.progress' || event.type === 'lighting.rdm.result') {
      // The RDM patch check (Link protocol 35), realtime only like the network report.
      useLightingNetworkStore().applyRdm(event, jobId);
    } else if (event.type === 'lighting.rdm.set.pending' || event.type === 'lighting.rdm.set.result') {
      // One RDM address change (Link protocol 36): who started it and how it ended, for everyone.
      useLightingNetworkStore().applyRdmSet(event, jobId);
    } else if (event.type === 'lighting.identify.status') {
      // Identify (Link protocol 37): what Link is flashing now, for everyone on the job.
      useLightingNetworkStore().applyIdentify(event, jobId);
    } else if (event.type === 'lighting.monitor.frame') {
      // Live DMX monitor (Link protocol 39): levels as the console sends them, realtime only.
      useLightingNetworkStore().applyMonitor(event, jobId);
    } else if (event.type === 'lighting.console.status') {
      // A lighting console connected to the job, or left: the 3D view takes its levels straight.
      useLightingNetworkStore().applyConsole(event, jobId);
    } else if (/^lighting\.fixture_(type|mode)\.(upsert|delete)$/.test(event.type)) {
      // A co-editor changed the fixture library (a mode's 3D layout, a QLC+ or GDTF fill).
      useFixtureLibraryStore().applyEvent({ kind: 'job', id: jobId });
    } else if (/^lighting\.(look|recording)\.(upsert|delete)$/.test(event.type)) {
      // The 3D view's looks and DMX recordings, saved or deleted by a co-editor.
      useLightingLooksStore().applyEvent(event, jobId);
    } else if (/^lighting\.check\.(upsert|delete|reset)$/.test(event.type)) {
      // The lamp check (#398): a co-editor marked a fixture, cleared it or started over.
      useLightingChecksStore().applyEvent(event, jobId);
    } else if (event.type === 'lighting.link.upsert' || event.type === 'lighting.link.delete') {
      // Which Link serves this job's lighting (one job per Link), from a co-editor.
      useLightingNetworkStore().applyLink(event);
    } else if (event.type === 'shure.preset.upsert' || event.type === 'shure.preset.delete') {
      // A co-editor added/removed a global receiver preset. The catalog is global but the room is
      // job-scoped (§11): keeping this job's Add-receiver picker live is the exact acceptance case;
      // other jobs pick the change up when their dialog opens.
      useShureReceiverPresetsStore().applyEvent(event);
    } else if (
      // Semantic list/channel/device events: apply them to the graph store so the channel-list
      // editor and the digital console follow co-editors live, not just the activity feed.
      event.type === 'list.upsert' ||
      event.type === 'list.delete' ||
      event.type === 'channel.upsert' ||
      event.type === 'channel.delete' ||
      event.type === 'device.upsert' ||
      event.type === 'device.delete'
    ) {
      graph.applyRealtimeEvent(event);
    }
    if (DATA_EVENTS.test(event.type || '') || ['history.restore', 'job.filled'].includes(event.type)) history.scheduleRefresh(800);
    // Skip the check for a job nothing is sent from (the assignments are loaded by the first check).
    if (
      (DATA_EVENTS.test(event.type || '') || event.type === 'history.restore') &&
      syncStore.assignments.some((a) => a.job_id === jobId)
    ) {
      scheduleUnsentCheck();
    }
  };
}
