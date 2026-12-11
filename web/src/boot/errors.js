import { Notify } from 'quasar';
import { i18n } from '../i18n';
import { globalErrorMessage, makeRepeatFilter } from '@/utils/globalErrors';

// A message for any error no code handled (see utils/globalErrors.js for what is shown and what
// is left alone). Vue routes errors from components, watchers and the promises click handlers
// return to `errorHandler`; anything else rejected and never awaited ends up in
// `unhandledrejection`. Both still log the error, so nothing is hidden from the console.
export default ({ app }) => {
  const fresh = makeRepeatFilter();
  const show = (err) => {
    const message = globalErrorMessage(err, i18n.global.t('common.unexpectedError'));
    if (message && fresh(message)) Notify.create({ type: 'negative', message });
  };
  app.config.errorHandler = (err) => {
    console.error(err);
    show(err);
  };
  window.addEventListener('unhandledrejection', (event) => show(event.reason));
};
