import { test, expect } from '@playwright/test';
import { connectorShort, powerOverlay } from '../../src/utils/plotPower';

// #382: the stage plot's power layer. A source feeds two distros; one distro is over its rating
// and feeds two amps, the other is fed on L2 through a merged feed; the source is tied to an outlet.
const connectors = [
  { key: 'cee32_3p', label: 'CEE 32 A, 3-phase', amps: 32, phases: 3 },
  { key: 'cee16', label: 'CEE 16 A, 1-phase', amps: 16, phases: 1 },
  { key: 'install_3p', label: 'Fixed installation', amps: 0, phases: 3 },
];
const dev = (id: string, name: string, attributes: object = {}) => ({ id, name, kind: 'distro', domain: 'power', attributes });

test('power nodes get the power tree status; feeds, loads and the outlet link are told apart', () => {
  const devices = [
    dev('src', 'Mains', { power_id: 'p-src', venue_outlet_id: 'out-1' }),
    dev('sl', 'Distro SL', { power_id: 'p-sl', phase: 'L1' }),
    dev('sr', 'Distro SR', { power_id: 'p-sr', phase: 'L3', power_feeds: [{ feed_id: 'f2', phase: 'L2' }] }),
    { id: 'amp1', name: 'Amp 1', kind: 'other', domain: 'audio', attributes: {} },
    { id: 'amp2', name: 'Amp 2', kind: 'other', domain: 'audio', attributes: {} },
  ];
  const edges = [
    { id: 'e1', signal: 'power', src_device_id: 'src', dst_device_id: 'sl', attributes: { power_feed: 'primary', connector: 'cee32_3p' } },
    { id: 'e2', signal: 'power', src_device_id: 'src', dst_device_id: 'sr', attributes: { power_feed: 'f2', connector: 'cee16' } },
    { id: 'e3', signal: 'power', src_device_id: 'sl', dst_device_id: 'amp1', attributes: { connector: 'schuko' } },
    { id: 'e4', signal: 'power', src_device_id: 'sl', dst_device_id: 'amp2', attributes: { connector: 'schuko' } },
    { id: 'e5', signal: 'audio', src_device_id: 'amp1', dst_device_id: 'amp2', attributes: {} },
  ];
  const summary = {
    nodes: [
      { id: 'p-src', name: 'Mains', status: 'ok', percent: 40 },
      { id: 'p-sl', name: 'Distro SL', status: 'over', percent: 112 },
    ],
  };
  const out = powerOverlay({ devices, edges, summary, connectors });
  expect([...out.nodes.entries()].map(([id, n]) => [id, n.status, n.percent])).toEqual([
    ['src', 'ok', 40],
    ['sl', 'over', 112],
    // not in the evaluation (yet): shown as without power rather than as fine
    ['sr', 'unpowered', null],
  ]);
  expect(out.runs).toEqual([
    { id: 'e1', src: 'src', dst: 'sl', label: '32A 3P · L1', status: 'over' },
    { id: 'e2', src: 'src', dst: 'sr', label: '16A 1P · L2', status: 'unpowered' },
  ]);
  // loads take their distro's colour: they are what overloads it
  expect(out.loads.map((l) => [l.dst, l.status])).toEqual([
    ['amp1', 'over'],
    ['amp2', 'over'],
  ]);
  expect(out.outletLinks).toEqual([{ id: 'outlet:out-1:src', outletId: 'out-1', dst: 'src' }]);
  // the graph summary (what the job page reads since #383) keys its nodes by graph id: the same
  const byGraphId = { nodes: summary.nodes.map((n) => ({ ...n, id: n.id.replace('p-', '') })) };
  expect([...powerOverlay({ devices, edges, summary: byGraphId, connectors }).nodes.values()].map((n) => n.status)).toEqual([
    'ok',
    'over',
    'unpowered',
  ]);
});

test('connector labels: rated connectors read as amps and phases', () => {
  expect(connectorShort('cee32_3p', connectors)).toBe('32A 3P');
  expect(connectorShort('install_3p', connectors)).toBe('Fixed installation');
  expect(connectorShort('mystery', connectors)).toBe('mystery');
  expect(connectorShort('', connectors)).toBe('');
});
