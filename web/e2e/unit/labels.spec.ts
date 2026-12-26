import { test, expect } from '@playwright/test';
import { LINK_LIFETIMES, defaultPicks, labelDeviceId, sortBoxes } from '../../src/utils/labels';
import { checkLabels, labelPages, unprintableMm } from '@sj-tech-sweden/label-printing';
import {
  LABEL_KINDS,
  labelContent,
  labelEditorTexts,
  labelFields,
  labelItems,
  labelRepeats,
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
      carries: 'Ch 1 Kick',
      name: '',
      from: { text: 'Mic Kick · XLR', device: 'Mic Kick' },
      to: { text: 'Stage box A · Inputs 1', device: 'Stage box A', socket: 1 },
    },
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
      for (const { label, design } of readyMadeLabels(kind, t)) {
        const pages = labelPages(design, items[kind][0], content);
        expect(pages[0].parts.length, label).toBeGreaterThan(1);
        expect(checkLabels(pages, unprintableMm(design)), label).toEqual([]);
        expect(usedFields(design).filter((key: string) => !keys.includes(key)), label).toEqual([]);
      }
    }
    expect(labelEditorTexts(t).problems['small-code']).toBeTruthy();
  });
}

test('a label shows the job, both ends of a cable, and the used sockets of a box', () => {
  const content = labelContent((key: string) => key, () => true);
  const items: any = labelItems(data as any, link);
  const show = (kind: string, source: string) => content.value({ source }, items[kind][0]);
  expect(show('cable', 'from.device')).toBe('Mic Kick');
  expect(show('cable', 'to.socket')).toBe(1);
  expect(show('cable', 'signal')).toBe('labels.signals.audio');
  expect(show('cable', 'job.dates')).toBe('2027-06-11 – 2027-06-13');
  expect(show('device', 'job.date')).toBe('2027-06-11');
  const box = items.device[0];
  expect(content.items({ source: 'sockets', onlyUsed: true }, box)).toHaveLength(1);
  const [, empty] = content.items({ source: 'sockets' }, box);
  expect(content.value({ source: 'channel' }, empty, box)).toBe('');
  expect(content.value({ source: 'name' }, empty, box)).toBe('Stage box A');
});
