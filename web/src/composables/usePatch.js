import { useQuasar } from 'quasar';
import { useI18n } from 'vue-i18n';
import { api } from '@/boot/api';
import { graphBase, isCancelled, retryWithMove } from '@/utils/patching';

// Patching from any surface (issue #263): the inspector, the chain editor and the soft patch grid
// all write through here, so a taken socket is asked about the same way everywhere ("AR2412 · XLR
// in 3 is used by Ch 5 Kick. Move it here?") and the retry frees it on the server (`move`).
//
// Every call resolves to the server's answer, or to `{ cancelled: true }` when the user kept the
// socket where it was (test with `isCancelled`); other errors are thrown for the caller's toast.
export function usePatch() {
  const $q = useQuasar();
  const { t } = useI18n();

  // The one move dialog. `persistent` so a stray tap outside does not count as "no".
  function confirmMove(conflict) {
    return new Promise((resolve) => {
      $q.dialog({
        title: t('patching.moveTitle'),
        message: t('patching.moveQuestion', {
          place: conflict.places.join(', ') || t('patching.thisSocket'),
          holder: conflict.holders.join(', ') || '?',
        }),
        ok: { label: t('patching.moveOk'), color: 'primary', 'data-testid': 'patch-move-ok' },
        cancel: { label: t('common.cancel'), flat: true, 'data-testid': 'patch-move-cancel' },
        persistent: true,
      })
        .onOk(() => resolve(true))
        .onCancel(() => resolve(false));
    });
  }

  // Any write that takes `move`: `run(move)` returns its promise.
  const withMove = (run) => retryWithMove(run, confirmMove);

  // POST /graph/patch: src (an output socket) -> dst (an input socket), with an optional owner
  // ({ kind: 'channel' | 'output', id }); without one it is a plain cable. `scope` 'venue' patches a
  // venue's base rig (the same routes under /venues/:id/graph, issue #267).
  async function patch(jobId, body, { scope = 'job' } = {}) {
    const res = await withMove((move) => api.post(`${graphBase(jobId, scope)}/patch`, { ...body, move }));
    return isCancelled(res) ? res : res.data;
  }

  // Free one socket: whatever holds it lets go, or (with `ref.owner_id`, the chain a connection
  // belongs to) only that owner, so one strip of a split input is removed without the others.
  async function unpatch(jobId, ref, { scope = 'job' } = {}) {
    const { data } = await api.delete(`${graphBase(jobId, scope)}/patch`, {
      params: {
        device_id: ref.device_id,
        port_id: ref.port_id,
        socket: ref.socket || undefined,
        owner_id: ref.owner_id || undefined,
      },
    });
    return data;
  }

  // Every socket of the job's (or venue rig's) gear, or of one device, and who uses it: the
  // picker's rows.
  async function loadSockets(jobId, deviceId = null, { scope = 'job' } = {}) {
    const { data } = await api.get(`${graphBase(jobId, scope)}/sockets`, {
      params: deviceId ? { device_id: deviceId } : {},
    });
    return data;
  }

  return { patch, unpatch, loadSockets, withMove, confirmMove };
}
