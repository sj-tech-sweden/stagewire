// What this app gives to the shared label editor (EcLabelEditor in @sj-tech-sweden/ui): what a label can be for, the
// fields it can show, the ready-made designs and the texts. The data comes from the server
// (api/app/domains/reports/label_items.py), and the drawing and printing are in @sj-tech-sweden/label-printing.
import { createDesign, fieldsIn, readyDesigns } from '@sj-tech-sweden/label-printing';
import { numberLabels } from '../composables/numberLabels';
import { formatDateOnly } from './datetime';

export const LABEL_KINDS = ['device', 'cable'];

// Fields as [key, text, group]. Those of something else than the item itself are behind the name of the group.
const group = (name, prefix, fields) =>
  Object.entries(fields).map(([key, text]) => [`${prefix}${key}`, `labels.fields.${text}`, name && `labels.fields.${name}`]);
const JOB = group('job', 'job.', {
  title: 'name',
  venue: 'venue',
  place: 'placeInVenue',
  date: 'date',
  dates: 'dates',
  customer: 'customer',
  contact: 'contact',
  notes: 'notes',
});
const END = { text: 'whole', device: 'device', port: 'port', socket: 'socket' };
const FIELDS = {
  device: [
    ...group('', '', { name: 'name', product: 'product', case: 'case', notes: 'notes', link: 'link' }),
    ...JOB,
  ],
  cable: [
    ...group('', '', { carries: 'carries', name: 'cableName', signal: 'signal', connector: 'connector' }),
    ...group('from', 'from.', END),
    ...group('to', 'to.', END),
    ...JOB,
  ],
};
const SOCKET = group('', '', { number: 'socket', channel: 'channel', port: 'port' });

const named = (fields, t) =>
  fields.map(([key, text, inGroup]) => ({
    key,
    label: t(text),
    ...(inGroup && { group: t(inGroup) }),
    code: key === 'link',
  }));
/** `used` are the keys in a design: one that is not in the list, from a newer version, is shown by its key. */
export function labelFields(kind, used, t) {
  const fields = named(FIELDS[kind], t);
  return [...fields, ...used.filter((key) => !fields.some((field) => field.key === key)).map((key) => ({ key, label: key }))];
}
export const labelRepeats = (kind, t) =>
  kind === 'device'
    ? [{ key: 'sockets', label: t('labels.fields.socket'), fieldsTitle: t('labels.fieldsOfSocket'), fields: named(SOCKET, t) }]
    : [];

/** All that a design shows, also in its repeated parts */
export const usedFields = (design) => [
  ...new Set(design.elements.flatMap((each) => (each.elements ? usedFields(each) : fieldsIn(each.text)))),
];

/** The items of a job by kind, from what the server gives. `link(id)` gives what a QR code of a device opens. */
export function labelItems({ job, devices, cables }, link) {
  const [first, last] = [job.start_date, job.end_date];
  const shown = {
    ...job,
    date: formatDateOnly(job.event_date) || first || '',
    dates: [...new Set([first, last].filter(Boolean))].join(' – '),
  };
  return {
    device: devices.map((device) => ({ ...device, link: link(device.id), job: shown })),
    cable: cables.map((cable) => ({ ...cable, job: shown })),
  };
}

const find = (item, key) => String(key).split('.').reduce((from, part) => from?.[part], item);
/** What the elements of a design show, for the shared package and its editor. */
export const labelContent = (t, te) => ({
  value({ source }, item, whole) {
    // In a repeated part `item` is a socket, and `whole` the device.
    const has = !whole || String(source).split('.')[0] in item;
    const value = find(has ? item : whole, source) ?? '';
    if (source === 'signal' && te(`labels.signals.${value}`)) return t(`labels.signals.${value}`);
    return value;
  },
  items: ({ source, onlyUsed }, item) => (item?.[source] ?? []).filter((each) => !onlyUsed || each.channel),
});

const text = (value, x, y, w, h, size, more) => ({ kind: 'text', text: value, x, y, w, h, size, ...more });
const bold = { bold: true };
const center = { align: 'center' };
const list = (more) => ({ kind: 'repeat', source: 'sockets', ...more });

// The names of the ready-made designs of the shared package that suit a device: it has a name but no number, and the link in
// its QR code is too long for a small label.
const SHARED = { standard: 'readyStandard', large: 'readyLarge', sign: 'readySign', long: 'readyLong' };
const OWN = {
  device: [
    ['readyCase', {
      widthMm: 100,
      heightMm: 62,
      elements: [
        text('{job.title}', 4, 4, 92, 17, 9, { ...bold, lines: 2 }),
        text('{job.venue}', 4, 23, 92, 6, 5),
        text('{job.dates}', 4, 30, 92, 6, 5),
        { kind: 'line', x: 4, y: 38, w: 92, h: 0.4 },
        text('{name}', 4, 40, 92, 17, 10, { ...bold, lines: 2 }),
      ],
    }],
    ['readyPorts', {
      widthMm: 25,
      heightMm: 29,
      grow: 'width',
      elements: [
        text('{name}', 2.5, 2.5, 5, 24, 3.5, { ...bold, ...center, rotate: 270 }),
        list({
          x: 8.5,
          y: 2.5,
          w: 20,
          h: 24,
          line: true,
          elements: [text('{number}', 1, 1, 18, 10, 8, { ...bold, ...center }), text('{channel}', 1, 12, 18, 10, 3, { ...center, lines: 2 })],
        }),
      ],
    }],
    ['readySockets', {
      widthMm: 62,
      heightMm: 25,
      grow: 'height',
      elements: [
        text('{name}', 3, 3, 56, 7, 5, bold),
        { kind: 'line', x: 3, y: 11, w: 56, h: 0.4 },
        list({
          x: 3,
          y: 12,
          w: 56,
          h: 8,
          direction: 'down',
          line: true,
          onlyUsed: true,
          elements: [text('{number}', 0, 1, 10, 6, 5, bold), text('{channel}', 12, 1, 44, 6, 4.5)],
        }),
      ],
    }],
  ],
  cable: [
    ['readyEnds', {
      widthMm: 62,
      heightMm: 29,
      elements: [
        text('{from.text}', 3, 3.5, 56, 6, 5, bold),
        text('{to.text}', 3, 10.5, 56, 6, 5, bold),
        text('{carries}', 3, 18, 56, 4, 3.5),
        text('{job.title}', 3, 22, 56, 3.5, 2.8),
      ],
    }],
    ['readyEndsFlag', {
      widthMm: 90,
      heightMm: 29,
      elements: [
        text('{from.text}', 5, 3.5, 32, 10, 4.5, { ...bold, ...center, lines: 2 }),
        text('{to.text}', 5, 15.5, 32, 10, 4.5, { ...center, lines: 2 }),
        text('{to.text}', 53, 15.5, 32, 10, 4.5, { ...bold, ...center, lines: 2, rotate: 180 }),
        text('{from.text}', 53, 3.5, 32, 10, 4.5, { ...center, lines: 2, rotate: 180 }),
        { kind: 'line', x: 45, y: 4, w: 0.2, h: 21 },
      ],
    }],
    ['readyStrip', {
      widthMm: 25,
      heightMm: 12,
      grow: 'width',
      elements: [text('{from.text}', 2, 1.5, 120, 4.2, 3.7, bold), text('{to.text}', 2, 6.2, 120, 4.2, 3.7)],
    }],
    ['readyCarries', {
      widthMm: 62,
      heightMm: 29,
      elements: [
        text('{carries}', 3, 3.5, 56, 13, 9, { ...bold, ...center, lines: 2 }),
        text('{from.text}', 3, 17, 56, 4, 3.2, center),
        text('{to.text}', 3, 21.5, 56, 4, 3.2, center),
      ],
    }],
  ],
};

/** The designs that come with the app. The first one is what a new label starts with. */
export function readyMadeLabels(kind, t) {
  const shared =
    kind === 'device'
      ? readyDesigns({ title: '{name}', code: '{product}', link: '{link}', details: '{job.title}', more: '{job.venue} · {job.dates}' })
      : [];
  return [
    ...shared.filter(({ key }) => SHARED[key]).map(({ key, design }) => ({ label: t(`labels.${SHARED[key]}`), design })),
    ...OWN[kind].map(([key, design]) => ({ label: t(`labels.${key}`), design: createDesign(design) })),
  ];
}

export function labelEditorTexts(t) {
  const own = (key, values) => t(`labels.editor.${key}`, values);
  const keys = [
    'undo', 'redo', 'readyMade', 'readyMadeHelp', 'addToRepeat', 'inRepeat', 'oneForEach', 'direction', 'toTheRight',
    'downwards', 'spacing', 'lineBetween', 'onlyUsed', 'fitContent', 'ownSize', 'tight', 'newText', 'searchFields', 'stage',
    'zoomIn', 'zoomOut', 'zoomFit', 'previousItem', 'nextItem', 'anyLength', 'label', 'labelSize', 'atLeast', 'turnLabel', 'help', 'shows',
    'insertField', 'unknownField', 'size', 'look', 'bold', 'left', 'center', 'right', 'fit', 'lines', 'whichLogo', 'place',
    'fromLeft', 'fromTop', 'width', 'height', 'turn', 'copy', 'remove',
  ];
  const texts = (names, from) => Object.fromEntries(names.map((name) => [name, t(`labels.editor.${from}${name}`)]));
  return {
    ...texts(keys, ''),
    close: t('app.actions.close'),
    add: t('app.actions.add'),
    severalLabels: (count) => own('severalLabels', { count }),
    kinds: texts(['text', 'qrcode', 'barcode', 'logo', 'line', 'repeat'], 'kinds.'),
    problems: texts(['bad-barcode', 'small-code', 'text-cut', 'outside'], 'problems.'),
    number: numberLabels(t),
  };
}
