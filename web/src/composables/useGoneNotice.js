import { useQuasar } from 'quasar';
import { useI18n } from 'vue-i18n';
import { useRouter } from 'vue-router';

// The job or venue open on this page was deleted elsewhere (`job.delete` / `venue.delete` over the
// socket). Before, the page stayed open and every later edit failed with a 404. Now a dialog says
// so and leads back to the list. It cannot be dismissed into the dead page, and it shows once even
// if the event arrives twice (two tabs of the same user share nothing, but a reconnect can resend).
export function useGoneNotice() {
  const $q = useQuasar();
  const { t } = useI18n();
  const router = useRouter();
  let shown = false;
  return function notifyGone(messageKey, to, buttonKey) {
    if (shown) return;
    shown = true;
    $q.dialog({
      title: t('live.goneTitle'),
      message: t(messageKey),
      persistent: true,
      ok: { label: t(buttonKey), color: 'primary', 'data-testid': 'gone-leave' },
    }).onOk(() => router.push(to));
  };
}
