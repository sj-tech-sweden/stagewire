import { defineStore } from 'pinia';
import { Notify } from 'quasar';
import { api } from '@/boot/api';
import { i18n } from '@/i18n';

// One plan per channel list. The state is read through the authenticated GET only: the realtime
// `micplan.upsert` event carries ids, never plan data (the job room also reaches read-only crew
// sockets), so a co-editor's change arrives as "re-read list X".
const RELOAD_MS = 150;

export const useMicPlanStore = defineStore('micplan', {
  state: () => ({
    // listId -> plan read model (see api/app/domains/micplan/service.py read_state)
    plans: {},
    // listId -> a request is in flight (disables the buttons that would double-submit)
    busy: {},
    // listId -> last error text to show inline
    errors: {},
    // listId -> job id it was loaded for; a realtime event only reloads lists we hold
    jobs: {},
    timers: {},
    // proposal ids already announced, so one suggestion raises one toast however often it reloads
    announced: {},
  }),
  actions: {
    _path(jobId, listId) {
      return `/jobs/${jobId}/mic-plan/${listId}`;
    },
    async _run(jobId, listId, call) {
      this.busy[listId] = true;
      this.errors[listId] = '';
      try {
        const { data } = await call();
        return data;
      } catch (err) {
        this.errors[listId] = err?.response?.data?.detail || err.message || 'Request failed';
        throw err;
      } finally {
        this.busy[listId] = false;
      }
    },
    // `announce` is true only for a reload caused by a realtime event: a plan that changed while
    // the user was elsewhere on the job. A plain load (opening the page or the tab) shows the same
    // state through the banner and the tab badge but must not pop a toast for old news.
    async load(jobId, listId, { announce = false } = {}) {
      this.jobs[listId] = jobId;
      const { data } = await api.get(this._path(jobId, listId));
      const proposal = data.proposal;
      if (proposal?.reason === 'rundown' && !this.announced[proposal.id]) {
        this.announced[proposal.id] = true;
        if (announce) {
          // The rundown changed under a plan that was already accepted: ask for another look.
          Notify.create({
            type: 'warning',
            icon: 'mic',
            timeout: 15000,
            message: i18n.global.t('micplan.rundownChanged', { list: data.list_name || '' }),
            actions: [{ label: i18n.global.t('micplan.close'), color: 'white' }],
          });
        }
      }
      this.plans[listId] = data;
      return data;
    },
    async _mutate(jobId, listId, call) {
      const data = await this._run(jobId, listId, call);
      // Every mutating endpoint answers with the fresh read model.
      if (data && data.list_id) this.plans[listId] = data;
      return data;
    },
    saveConfig(jobId, listId, config) {
      return this._mutate(jobId, listId, () =>
        api.put(`${this._path(jobId, listId)}/config`, config),
      );
    },
    async fetchRundown(jobId, listId) {
      // 202 + request id; the rundown itself arrives over the Link socket and shows up through
      // the realtime event, so this only flags the fetch as pending.
      const data = await this._run(jobId, listId, () =>
        api.post(`${this._path(jobId, listId)}/fetch`),
      );
      await this.load(jobId, listId);
      return data;
    },
    suggest(jobId, listId) {
      return this._mutate(jobId, listId, () => api.post(`${this._path(jobId, listId)}/suggest`));
    },
    accept(jobId, listId, proposalId) {
      return this._mutate(jobId, listId, () =>
        api.post(`${this._path(jobId, listId)}/accept`, { proposal_id: proposalId }),
      );
    },
    decline(jobId, listId, proposalId) {
      return this._mutate(jobId, listId, () =>
        api.post(`${this._path(jobId, listId)}/decline`, { proposal_id: proposalId }),
      );
    },
    // The manual plan: person key -> mic channel id (several people on one mic = a group that
    // shares it), null releases a person. Like every plan change it only builds a proposal.
    setManual(jobId, listId, assignments) {
      return this._mutate(jobId, listId, () =>
        api.put(`${this._path(jobId, listId)}/manual`, { assignments }),
      );
    },
    // Locked: the solver never moves anyone who already has an accepted mic.
    setLocked(jobId, listId, locked) {
      return this._mutate(jobId, listId, () =>
        api.put(`${this._path(jobId, listId)}/lock`, { locked }),
      );
    },
    // Saved plans: store the accepted plan under a name; restoring only builds a proposal.
    saveVersion(jobId, listId, name) {
      return this._mutate(jobId, listId, () =>
        api.post(`${this._path(jobId, listId)}/versions`, { name }),
      );
    },
    deleteVersion(jobId, listId, versionId) {
      return this._mutate(jobId, listId, () =>
        api.delete(`${this._path(jobId, listId)}/versions/${versionId}`),
      );
    },
    restoreVersion(jobId, listId, versionId) {
      return this._mutate(jobId, listId, () =>
        api.post(`${this._path(jobId, listId)}/versions/${versionId}/restore`),
      );
    },
    // Person presets: ask Link to READ a channel from the console (kind: person | baseline |
    // common), and forget a captured preset / baseline. The answer arrives over the Link socket and
    // reaches every client through the usual micplan.upsert re-read.
    capturePreset(jobId, listId, body) {
      return this._mutate(jobId, listId, () =>
        api.post(`${this._path(jobId, listId)}/presets/capture`, body),
      );
    },
    deletePreset(jobId, listId, kind, key) {
      const path =
        kind === 'common'
          ? '/presets/common'
          : kind === 'baseline'
            ? `/presets/baselines/${key}`
            : `/presets/people/${encodeURIComponent(key)}`;
      return this._mutate(jobId, listId, () => api.delete(`${this._path(jobId, listId)}${path}`));
    },
    // The preset editor. Values are the editable scalars only (never the whole console blob) and
    // definitions are the console's own ranges/units, read through Link and cached on the server.
    loadPresetValues(jobId, listId, kind, key) {
      return this._run(jobId, listId, () =>
        api.get(`${this._path(jobId, listId)}/presets/values`, { params: { kind, key } }),
      );
    },
    savePresetValues(jobId, listId, kind, key, values) {
      return this._run(jobId, listId, () =>
        api.put(`${this._path(jobId, listId)}/presets/values`, { kind, key, values }),
      );
    },
    describePresets(jobId, listId, channelId) {
      return this._mutate(jobId, listId, () =>
        api.post(`${this._path(jobId, listId)}/presets/describe`, { channel_id: channelId }),
      );
    },
    // Undo what the show changed in a person's preset (back to the version before the show).
    revertPreset(jobId, listId, key) {
      return this._mutate(jobId, listId, () =>
        api.post(`${this._path(jobId, listId)}/presets/people/${encodeURIComponent(key)}/revert`),
      );
    },
    retryWrite(jobId, listId) {
      return this._mutate(jobId, listId, () =>
        api.post(`${this._path(jobId, listId)}/retry-write`),
      );
    },
    // A co-editor (or Link) changed a plan: re-read it, coalescing a burst into one request.
    // `jobId` lets a list this client has not opened yet be read too: the toast and the tab badge
    // must work from anywhere on the job, not only after the Mic plan tab was visited.
    onRealtime(payload, jobId) {
      const listId = payload?.list_id;
      const job = this.jobs[listId] || jobId;
      if (!listId || !job) return;
      clearTimeout(this.timers[listId]);
      this.timers[listId] = setTimeout(() => {
        this.load(job, listId, { announce: true }).catch(() => {});
      }, RELOAD_MS);
    },
  },
});
