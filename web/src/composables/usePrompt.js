// A question that is answered with a value: a number, or one of a few choices. It opens the shared dialog
// from @sj-tech-sweden/ui with the texts of this app, and gives what $q.dialog gives:
//   const prompt = usePrompt();
//   prompt({ title, message, type: 'number', initial: 16, field: { min: 0 } }).onOk((value) => …)
//   prompt({ title, message, options: [{ label, value }], initial: 'keep' }).onOk((value) => …)
// - `type` is 'text' (without it), 'password' or 'number', and `field` holds more props for that field.
// - `check(value)` gives a message about what is wrong with the value; the question then stays open.
// - `danger` and `okLabel` work as in useConfirm.js. `persistent` is on, so a click outside does not
//   close it.
import { useQuasar } from 'quasar';
import { useI18n } from 'vue-i18n';
import EcPromptDialog from '@sj-tech-sweden/ui/vue/EcPromptDialog.vue';
import { numberLabels } from './numberLabels';

export function usePrompt() {
  const $q = useQuasar();
  const { t } = useI18n({ useScope: 'global' });
  const labels = (type) => {
    if (type === 'number') return { labels: numberLabels(t) };
    if (type === 'password') return { labels: { show: t('common.showPassword'), hide: t('common.hidePassword') } };
    return {};
  };
  return ({ type = 'text', field, okLabel, ...rest }) =>
    $q.dialog({
      component: EcPromptDialog,
      componentProps: {
        persistent: true,
        type,
        okLabel: okLabel || t('app.actions.ok'),
        cancelLabel: t('common.cancel'),
        field: { ...labels(type), ...field },
        ...rest,
      },
    });
}
