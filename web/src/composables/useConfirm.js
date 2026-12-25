// The question before something is done: "Delete this?". It opens the shared dialog from
// @sj-tech-sweden/ui with the texts of this app, and gives what $q.dialog gives:
//   const confirm = useConfirm();
//   confirm({ title, message, danger: true }).onOk(() => …)
// - `danger` is for what removes something: a red button, and Enter cancels.
// - `okLabel` names what happens ("Move to trash"); without it the button says Delete or OK.
// - `cancelLabel: ''` leaves one button, for something to know rather than to choose.
// - `persistent` is on, so a click outside does not close it. Everything else, such as a
//   `data-testid`, ends up on the dialog.
import { useQuasar } from 'quasar';
import { useI18n } from 'vue-i18n';
import EcConfirmDialog from '@sj-tech-sweden/ui/vue/EcConfirmDialog.vue';

export function useConfirm() {
  const $q = useQuasar();
  const { t } = useI18n({ useScope: 'global' });
  return ({ danger = false, okLabel, ...rest }) =>
    $q.dialog({
      component: EcConfirmDialog,
      componentProps: {
        persistent: true,
        danger,
        okLabel: okLabel || (danger ? t('common.delete') : t('app.actions.ok')),
        cancelLabel: t('common.cancel'),
        ...rest,
      },
    });
}
