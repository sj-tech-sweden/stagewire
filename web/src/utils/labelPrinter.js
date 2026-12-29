// What went wrong with the label printer or a label, in the user's language: the shared package
// (@sj-tech-sweden/label-printing) throws a code. '' for any other error.
const ERRORS = {
  'not-connected': 'labels.noPrinter',
  'unsupported-printer': 'labels.unsupportedPrinter',
  'unknown-media': 'labels.unknownRoll',
  'wrong-media': 'labels.wrongRoll',
  'too-large': 'labels.tooLarge',
  'bad-barcode': 'labels.badBarcode',
  'bad-qrcode': 'labels.badQrcode',
  stopped: 'labels.stopped',
  'popup-blocked': 'labels.popupBlocked',
};
export function printerErrorText(error, t) {
  const { loaded, ...details } = error?.details || {};
  return ERRORS[error?.code] ? t(ERRORS[error.code], { ...details, loaded: loaded?.name ?? '' }) : '';
}

/** Tells what the printer complains about, such as an open cover: the labels were sent, but may not come out. */
export function printedMessages({ count, errors }, t) {
  const messages = [{ type: 'positive', message: t('labels.printed', { count }, count) }];
  if (errors.length) {
    const reported = errors.map((item) => item.message).join(', ');
    messages.push({ type: 'warning', timeout: 8000, message: t('labels.printerReports', { errors: reported }) });
  }
  return messages;
}
