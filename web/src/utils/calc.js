// A tiny arithmetic evaluator for the coordinate fields, so a position can be typed the way it was
// measured: "1200-350", "(420+60)/2" or "2m+35". It is a hand-written parser (no eval), supporting
// + - * /, parentheses, unary minus, decimals (point or comma) and the unit suffixes "m" (x100) and
// "cm" (x1). Numbers are centimetres throughout. Returns null for anything it cannot read.

export function evalExpression(input) {
  const src = String(input ?? '').trim().toLowerCase().replace(/,/g, '.').replace(/\s+/g, '');
  if (!src) return null;
  let i = 0;

  const peek = () => src[i];

  function number() {
    const m = /^(\d+\.?\d*|\.\d+)(cm|m)?/.exec(src.slice(i));
    if (!m) throw new Error('number expected');
    i += m[0].length;
    return Number(m[1]) * (m[2] === 'm' ? 100 : 1);
  }
  function factor() {
    if (peek() === '-') {
      i += 1;
      return -factor();
    }
    if (peek() === '+') {
      i += 1;
      return factor();
    }
    if (peek() === '(') {
      i += 1;
      const v = expr();
      if (peek() !== ')') throw new Error('")" expected');
      i += 1;
      return v;
    }
    return number();
  }
  function term() {
    let v = factor();
    while (peek() === '*' || peek() === '/') {
      const op = src[i];
      i += 1;
      const r = factor();
      v = op === '*' ? v * r : v / r;
    }
    return v;
  }
  function expr() {
    let v = term();
    while (peek() === '+' || peek() === '-') {
      const op = src[i];
      i += 1;
      const r = term();
      v = op === '+' ? v + r : v - r;
    }
    return v;
  }

  try {
    const v = expr();
    if (i !== src.length || !Number.isFinite(v)) return null;
    return Math.round(v * 100) / 100;
  } catch {
    return null;
  }
}
