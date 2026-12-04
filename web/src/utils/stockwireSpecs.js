// Tell the user what "Update from Stockwire" did: how many devices gained size / weight / power,
// and (separately) how many products Stockwire could not return. Shared by the job and venue pages.
export function notifySpecsFill($q, t, result) {
  const { updated = 0, failed_products: failed = 0 } = result || {};
  $q.notify({
    type: updated ? 'positive' : 'info',
    message: updated ? t('workspace.stockwireSpecsDone', { n: updated }) : t('workspace.stockwireSpecsNone'),
  });
  if (failed) $q.notify({ type: 'warning', message: t('workspace.stockwireSpecsFailed', { n: failed }) });
}
