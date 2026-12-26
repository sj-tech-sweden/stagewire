import { test, expect } from '@playwright/test';
import { LINK_LIFETIMES, defaultPicks, labelDeviceId, sortBoxes } from '../../src/utils/labels';
import { checkLabels, createDesign, labelPages, unprintableMm } from '@sj-tech-sweden/label-printing';
import {
  LABEL_KINDS,
  labelContent,
  labelEditorTexts,
  labelFields,
  labelItems,
  labelRepeats,
  labelWarnings,
  numbered,
  readyMadeLabels,
  usedFields,
} from '../../src/utils/labelEditor';

// The stagebox labels dialog's box list (issue #335). The labels are drawn on the server
// (api/tests/test_labels.py).

const boxes = [
  { id: 'mic', name: 'Mic Kick', used: 1, sockets: 1 },
  { id: 'spare', name: 'AB168', used: 0, sockets: 24 },
  { id: 'box', name: 'AR2412', used: 5, sockets: 48 },
];

test('boxes in use come first, then by name', () => {
  expect(sortBoxes(boxes).map((b) => b.id)).toEqual(['box', 'mic', 'spare']);
  expect(sortBoxes(undefined)).toEqual([]);
});

test('only multi-socket boxes in use are picked by default', () => {
  expect([...defaultPicks(boxes)]).toEqual(['box']);
});

test('the QR link lifetimes are the share link minutes, server default first', () => {
  expect(LINK_LIFETIMES[0]).toBeNull();
  expect(LINK_LIFETIMES).toContain(0);
});

test('a scanned box label names its box only for the crew view of its own job', () => {
  const link = 'https://stagewire.example/jobs/j1/view?token=abc&device=box1';
  expect(labelDeviceId(link, 'j1')).toBe('box1');
  expect(labelDeviceId(link, 'j2')).toBeNull();
  expect(labelDeviceId('https://stagewire.example/jobs/j1/view?token=abc', 'j1')).toBeNull();
  expect(labelDeviceId('ASSET-123', 'j1')).toBeNull();
  expect(labelDeviceId('', 'j1')).toBeNull();
});

// The label editor (src/utils/labelEditor.js)
const unwrap = (m: any) => (m.default?.common ? m.default : m.default?.default);
const translate = (messages: any) => (key: string) => {
  const text = key.split('.').reduce((from, part) => from?.[part], messages);
  if (typeof text !== 'string') throw new Error(`No text for ${key}`);
  return text;
};
const data = {
  job: { title: 'Summer tour', venue: 'City Hall', event_date: null, start_date: '2027-06-11', end_date: '2027-06-13' },
  devices: [
    {
      id: 'box',
      name: 'Stage box A',
      product: 'AR2412',
      type: 'analog_stagebox',
      size: '48 × 25 × 14 cm',
      weight_kg: 7,
      power_w: 45,
      asset: { tag: 'BOX-0007', serial: 'S16-0093', barcode: '' },
      network: { ip: '192.168.1.20', subnet: '255.255.255.0', mac: '00:00:5e:00:53:01' },
      light: { patch: '1.101', universe: 1, address: 101, type: '', mode: '24 channels', footprint: 24, purpose: '', gel: '', location: 'Truss 1' },
      rigging: { point: '', trim_cm: null },
      power: { from: 'Distro 1', connector: 'Schuko' },
      inside: [{ name: 'Spare power supply', product: '' }],
      sockets: [
        { number: 1, port: 'Inputs', channel: 'Ch 1 Kick' },
        { number: 2, port: 'Inputs', channel: '' },
      ],
    },
  ],
  cables: [
    {
      id: 'c',
      signal: 'audio',
      connector: 'XLR',
      carries: 'Ch 1 Kick',
      name: 'W1',
      from: { text: 'Mic Kick · XLR', device: 'Mic Kick' },
      to: { text: 'Stage box A · Inputs 1', device: 'Stage box A', socket: 1 },
    },
  ],
  channels: [
    {
      ...{ id: 'k', kind: 'channel', number: 1, name: 'Kick', text: 'Ch 1 Kick', mic: 'Beta 52', stand: 'Short stand' },
      ...{ performer_name: 'Kim', wireless_pack: 'Pack 1', wireless_frequency_mhz: '518.2', instrument_group: 'drums', socket: 'Stage box A In 1' },
    },
    { id: 'm', kind: 'output', number: 1, name: 'Main', text: 'Main', mode: 'stereo', role: 'main', socket: 'Stage box A Out 1 (L)' },
  ],
};
const link = (id: string) => `https://stagewire.example/jobs/j1/view?token=${'x'.repeat(291)}&device=${id}`;

for (const language of ['en', 'sv']) {
  test(`every ready-made label shows something, is whole and uses fields that have a name (${language})`, async () => {
    const t = translate(unwrap(await import(`../../src/i18n/locales/${language}.js`)));
    const content = labelContent(t, () => true);
    const items: any = labelItems(data as any, link);
    for (const kind of LABEL_KINDS) {
      const fields = labelFields(kind, [], t);
      const names = fields.map(({ group, label }: any) => `${group}: ${label}`);
      expect(new Set(names).size).toBe(names.length);
      const keys = [...fields, ...labelRepeats(kind, t).flatMap((repeat: any) => repeat.fields)].map(({ key }: any) => key);
      for (const { label, design } of readyMadeLabels(kind, t, items[kind])) {
        const pages = labelPages(design, numbered(items[kind])[0], content);
        expect(pages[0].parts.length, label).toBeGreaterThan(1);
        expect(checkLabels(pages, unprintableMm(design)), label).toEqual([]);
        expect(usedFields(design).filter((key: string) => !keys.includes(key)), label).toEqual([]);
      }
    }
    expect(labelEditorTexts(t).problems['small-code']).toBeTruthy();
  });
}

test('a design for something that no item has is not offered, and every word for a value exists', async () => {
  const messages = unwrap(await import('../../src/i18n/locales/en.js'));
  const names = (items: object[]) => readyMadeLabels('device', (key: string) => key, items).map(({ label }) => label);
  expect(names([{ light: { patch: '' } }])).not.toContain('labels.readyFixture');
  expect(names([{ light: { patch: '' } }, { light: { patch: '1.101' } }])).toContain('labels.readyFixture');
  const content = labelContent(translate(messages), () => true);
  const word = (source: string, value: string) => content.value({ source }, { [source]: value });
  expect(word('type', 'camera')).toBe('Camera');
  expect(word('mode', 'stereo')).toContain('Stereo');
  expect(word('instrument_group', 'drums')).toBe('Drums');
  expect(word('role', 'fx_send')).toBe('FX send');
  expect(word('kind', 'output')).toBe('Output');
});

test('a label shows the job, both ends of a cable, and the used sockets of a box', () => {
  const content = labelContent((key: string) => key, () => true);
  const items: any = labelItems(data as any, link);
  const show = (kind: string, source: string) => content.value({ source }, items[kind][0]);
  expect(show('cable', 'from.device')).toBe('Mic Kick');
  expect(show('cable', 'to.socket')).toBe(1);
  expect(show('cable', 'signal')).toBe('labels.signals.audio');
  expect(show('cable', 'job.dates')).toBe('2027-06-11 – 2027-06-13');
  expect(show('device', 'job.date')).toBe('2027-06-11');
  expect(show('channel', 'performer_name')).toBe('Kim');
  expect(show('channel', 'instrument_group')).toBe('channels.instrumentGroups.drums');
  expect(content.items({ source: 'outputs' }, items.job[0]).map(({ name }: any) => name)).toEqual(['Main']);
  const box = items.device[0];
  expect([box.used_text, box.free, box.inside_names]).toEqual(['1: Ch 1 Kick', 1, 'Spare power supply']);
  expect(numbered([box, box], 'Kim').map(({ print }: any) => `${print.number}/${print.count} ${print.user}`)).toEqual(['1/2 Kim', '2/2 Kim']);
  expect(content.items({ source: 'sockets', onlyUsed: true }, box)).toHaveLength(1);
  const [, empty] = content.items({ source: 'sockets' }, box);
  expect(content.value({ source: 'channel' }, empty, box)).toBe('');
  expect(content.value({ source: 'name' }, empty, box)).toBe('Stage box A');
});

test('the user is told what is wrong before labels are printed, with the first names', () => {
  const design = createDesign({
    widthMm: 62,
    heightMm: 29,
    elements: [{ id: 'a', kind: 'text', text: '{name}', x: 5, y: 5, w: 20, h: 4 }],
  });
  const items = ['A', ...['B', 'C', 'D', 'E'].map((name) => name.repeat(60))].map((name) => ({ name }));
  const content = { value: (_field: object, item: any) => item.name };
  const t = (key: string, values?: object) => (values ? `${key} ${JSON.stringify(values)}` : key);
  const warned = labelWarnings(design, items, content, true, (item: any) => item.name[0], t);
  expect(warned).toHaveLength(1);
  expect(warned[0]).toContain('labels.editor.problems.text-cut');
  expect(warned[0]).toContain('B, C, D');
  expect(warned[0]).toContain('"count\\":1');
  expect(labelWarnings(design, items.slice(0, 1), content, true, (item: any) => item.name, t)).toEqual([]);
});
