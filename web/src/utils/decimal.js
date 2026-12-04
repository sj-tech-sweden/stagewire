// Reading a number that arrived as text, from a catalog or a typed field, where the decimal
// separator can be a point ("45.5") or a comma ("45,5", the Swedish way). `Number("45,5")` is NaN,
// so such a value used to vanish silently.
//
// The rule: when both separators appear, the LAST one is the decimal mark and the other groups
// thousands ("1.234,5" and "1,234.5" are both 1234.5). A single kind of separator that appears
// several times is thousands grouping ("1.234.567"). A lone comma or point is a decimal mark
// ("45,5" is 45.5), because catalog sizes and weights are small numbers and a thousands comma in
// one ("1,234") is far rarer than a decimal comma. Spaces (also non-breaking and thin ones) and a
// trailing unit ("45,5 cm") are ignored. Anything that is not a finite number gives null.
export function parseDecimal(value) {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  if (value == null) return null;
  let text = String(value).replace(/[\s\u00a0\u202f]/g, '');
  const match = text.match(/^[-+]?[\d.,]*\d[\d.,]*/);
  if (!match) return null;
  text = match[0];
  const lastPoint = text.lastIndexOf('.');
  const lastComma = text.lastIndexOf(',');
  let decimalAt = -1;
  if (lastPoint >= 0 && lastComma >= 0) decimalAt = Math.max(lastPoint, lastComma);
  else if (lastPoint >= 0 && text.indexOf('.') === lastPoint) decimalAt = lastPoint;
  else if (lastComma >= 0 && text.indexOf(',') === lastComma) decimalAt = lastComma;
  const digits = (part) => part.replace(/[.,]/g, '');
  const sign = text.startsWith('-') ? '-' : '';
  const body = text.replace(/^[-+]/, '');
  const at = decimalAt - (text.length - body.length);
  const number =
    decimalAt < 0 ? Number(sign + digits(body)) : Number(`${sign}${digits(body.slice(0, at))}.${digits(body.slice(at + 1))}`);
  return Number.isFinite(number) ? number : null;
}

// A positive size or weight, or null when it is missing, zero ("unknown" in Stockwire) or not a number.
export function positiveDecimal(value) {
  const number = parseDecimal(value);
  return number != null && number > 0 ? number : null;
}
