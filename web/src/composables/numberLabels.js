// The texts of the shared number field (EcNumberField): the help about sums and what is wrong with a number.
// `cm`: the field also takes metres ("2m+35").
export function numberLabels(t, cm = false) {
  return {
    help: cm ? t('app.calcHintCm') : t('app.calcHint'),
    invalid: t('app.calcInvalid'),
    range: ({ min, max }) => {
      if (max === Infinity) return t('app.numberMin', { min });
      return min === -Infinity ? t('app.numberMax', { max }) : t('app.numberBetween', { min, max });
    },
  };
}
