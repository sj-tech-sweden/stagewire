// Display helpers for the lighting network check report (see stores/lightingNetwork.js).

// Status -> Quasar colour. `not_heard` is grey, not red: the laptop cannot hear Art-Net that a
// console unicasts to its nodes, so silence here is a hint, never a fault.
export const STATUS_COLOR = {
  ok: 'positive',
  short: 'warning',
  conflict: 'warning',
  not_heard: 'grey-6',
};

// "1/101-116": universe/first-last, the way lighting people write a patch.
export function patchLabel(fixture) {
  const first = fixture.address;
  const last = fixture.last ?? first + (fixture.footprint || 1) - 1;
  return last > first ? `${fixture.universe}/${first}-${last}` : `${fixture.universe}/${first}`;
}

// One line per sender: "MA3 10.0.0.9 · sACN prio 100 · 44 fps".
export function sourceLabel(source) {
  const parts = [[source.name, source.ip].filter(Boolean).join(' ')];
  parts.push(source.protocol === 'sacn' ? `sACN prio ${source.priority ?? '?'}` : 'Art-Net');
  if (source.fps) parts.push(`${Math.round(source.fps)} fps`);
  if (source.preview) parts.push('preview');
  return parts.join(' · ');
}

// Art-Net port-address as Net:Sub-Net:Universe, the form node web pages and consoles show.
export function artnetLabel(portAddress) {
  if (portAddress == null) return '';
  const net = (portAddress >> 8) & 0x7f;
  const sub = (portAddress >> 4) & 0x0f;
  const uni = portAddress & 0x0f;
  return `${net}:${sub}:${uni}`;
}

// The fixtures worth pointing at: past the slots the sender sends first, then (only on a universe
// that is heard) the ones that showed no level while Link listened.
export function fixtureNotes(universe) {
  if (universe.status === 'not_heard') return { beyond: [], quiet: [] };
  const fixtures = universe.fixtures || [];
  return {
    beyond: fixtures.filter((f) => f.beyond_slots),
    quiet: fixtures.filter((f) => !f.beyond_slots && !f.levels_seen),
  };
}
