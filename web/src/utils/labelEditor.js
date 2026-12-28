// What this app gives to the shared label editor (EcLabelEditor in @sj-tech-sweden/ui): what a label can be for, the
// fields it can show, the ready-made designs and the texts. The data comes from the server
// (api/app/domains/reports/label_items.py), and the drawing and printing are in @sj-tech-sweden/label-printing.
import { checkItems, createDesign, fieldsIn, readyDesigns } from '@sj-tech-sweden/label-printing';
import { numberLabels } from '../composables/numberLabels';
import { formatDateOnly } from './datetime';

export const LABEL_KINDS = ['device', 'cable', 'channel', 'job'];

// Fields as [key, text, group]. Those of something else than the item itself are behind the name of the group.
const group = (name, prefix, fields) =>
  Object.entries(fields).map(([key, text]) => [`${prefix}${key}`, `labels.fields.${text}`, name && `labels.fields.${name}`]);
const jobFields = (name) => group(name, 'job.', {
  title: 'name',
  venue: 'venue',
  place: 'placeInVenue',
  date: 'date',
  dates: 'dates',
  customer: 'customer',
  contact: 'contact',
  start: 'startDate',
  end: 'endDate',
  notes: 'notes',
});
const JOB = jobFields('job');
// The label itself, whatever it is for
const PRINT = group('thisLabel', 'print.', {
  date: 'today',
  time: 'time',
  user: 'printedBy',
  number: 'labelNumber',
  count: 'labelCount',
});
const END = { text: 'whole', device: 'device', port: 'port', socket: 'socket' };
const DEVICE = [
  ...group('', '', {
    name: 'name',
    product: 'product',
    type: 'type',
    case: 'case',
    size: 'size',
    weight_kg: 'weight',
    notes: 'notes',
  }),
  ...group('asset', 'asset.', { tag: 'assetTag', serial: 'serial', barcode: 'barcode' }),
  ...group('network', 'network.', { ip: 'ip', subnet: 'subnet', mac: 'mac' }),
  ...group('light', 'light.', {
    patch: 'lightPatch',
    universe: 'universe',
    address: 'address',
    type: 'type',
    mode: 'mode',
    footprint: 'footprint',
    purpose: 'purpose',
    gel: 'gel',
    location: 'position',
  }),
  ...group('rigging', 'rigging.', { point: 'riggingPoint', trim_cm: 'trim' }),
  ...group('power', 'power.', { from: 'poweredFrom', connector: 'connector' }),
  ...group('power', '', { power_w: 'watts' }),
];
const CABLE = [
  ...group('', '', {
    carries: 'carries',
    name: 'cableName',
    signal: 'signal',
    connector: 'connector',
    phase: 'phase',
    length_m: 'length',
    notes: 'notes',
  }),
  ...group('from', 'from.', END),
  ...group('to', 'to.', END),
];
const CHANNEL = [
  ...group('', '', {
    text: 'numberAndName',
    number: 'number',
    name: 'name',
    kind: 'channelKind',
    mic: 'mic',
    stand: 'stand',
    phantom: 'phantom',
    performer_name: 'performer',
    instrument_group: 'instrumentGroup',
    input_type: 'inputType',
    side: 'side',
    socket: 'pluggedInto',
    path: 'path',
    mode: 'busMode',
    role: 'busRole',
    list: 'channelList',
    notes: 'notes',
  }),
  ...group('wireless', '', {
    wireless_pack: 'pack',
    receiver: 'receiver',
    wireless_frequency_mhz: 'frequency',
    wireless_group: 'wirelessGroup',
    wireless_channel: 'channel',
  }),
];
const FIELDS = {
  device: [
    ...DEVICE,
    ...group('', '', { link: 'link' }),
    ...group('contents', '', { inside_names: 'insideNames', inside_count: 'insideCount' }),
    ...group('sockets', '', { used_text: 'usedText', used: 'usedCount', free: 'freeCount' }),
    ...JOB,
    ...PRINT,
  ],
  cable: [...CABLE, ...JOB, ...PRINT],
  channel: [...CHANNEL, ...JOB, ...PRINT],
  job: [...jobFields(''), ...PRINT],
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
const REPEATS = {
  device: [
    ['sockets', 'fields.socket', 'fieldsOfSocket', SOCKET],
    ['inside', 'repeatInside', 'fieldsOf.device', group('', '', { name: 'name', product: 'product' })],
  ],
  job: [
    ['channels', 'repeatChannels', 'fieldsOf.channel', CHANNEL],
    ['outputs', 'repeatOutputs', 'fieldsOf.channel', CHANNEL],
    ['devices', 'kinds.device', 'fieldsOf.device', DEVICE],
    ['cables', 'kinds.cable', 'fieldsOf.cable', CABLE],
  ],
};
export const labelRepeats = (kind, t) =>
  (REPEATS[kind] ?? []).map(([key, label, title, fields]) => ({
    key,
    label: t(`labels.${label}`),
    fieldsTitle: t(`labels.${title}`),
    fields: named(fields, t),
  }));

/** All that a design shows, also in its repeated parts */
export const usedFields = (design) => [
  ...new Set(design.elements.flatMap((each) => (each.elements ? usedFields(each) : fieldsIn(each.text)))),
];

/**
 * What the labels page previews with when no job is open: the shape of the server's items (`labelItems`), with a
 * few made-up ones, so a design can be made and saved without a job. They are only for looking at; printing needs
 * a real job.
 */
export const exampleLabelData = () => {
  const job = {
    title: 'Summer festival',
    venue: 'City Park',
    place: 'Main stage',
    customer: 'Example Events',
    contact: 'Alex Example',
    notes: '',
    status: '',
    event_date: '2026-07-18',
    start_date: '2026-07-17',
    end_date: '2026-07-19',
  };
  const sockets = Array.from({ length: 8 }, (_, index) => ({
    number: index + 1,
    port: 'Inputs',
    channel: ['Ch 1 Kick', 'Ch 2 Snare', 'Ch 3 Hi-hat', 'Ch 4 Tom 1', '', 'Ch 6 Bass', '', ''][index],
  }));
  const end = (device, port, socket) => ({
    text: `${device} · ${port} ${socket}`,
    device,
    port,
    socket,
  });
  const devices = [
    {
      id: 'example-stagebox',
      name: 'Stage box 1',
      product: 'Midas DL32',
      case: 'Case 4',
      notes: '',
      inside: [],
      sockets,
    },
    {
      id: 'example-amp',
      name: 'Guitar amp',
      product: 'Fender Twin',
      case: '',
      notes: '',
      inside: [{ name: 'Spare tube', product: '' }],
      sockets: [],
    },
  ];
  const cables = [
    {
      id: 'example-cable',
      signal: 'audio',
      name: 'Multi 1',
      carries: 'Ch 1 Kick / Ch 2 Snare',
      connector: 'xlr3',
      phase: '',
      length_m: 25,
      notes: '',
      from: end('Drum box', 'Outputs', 1),
      to: end('Stage box 1', 'Inputs', 1),
    },
  ];
  const channels = [
    { id: 'example-ch1', kind: 'channel', number: 1, text: 'Ch 1 Kick', mic: 'Beta 91A', stand: 'Short boom', phantom: '', socket: 'Stage box 1 In 1', list: 'FOH' },
    { id: 'example-ch2', kind: 'channel', number: 2, text: 'Ch 2 Snare', mic: 'SM57', stand: 'Clip', phantom: '', socket: 'Stage box 1 In 2', list: 'FOH' },
  ];
  return { job, devices, cables, channels };
};

/** The items of a job by kind, from what the server gives. `link(id)` gives what a QR code of a device opens. */
export function labelItems({ job, devices, cables, channels = [] }, link) {
  const [first, last] = [job.start_date, job.end_date];
  const shown = {
    ...job,
    date: formatDateOnly(job.event_date) || first || '',
    dates: [...new Set([first, last].filter(Boolean))].join(' – '),
    start: first ?? '',
    end: last ?? '',
  };
  const ofJob = (items) => items.map((item) => ({ ...item, job: shown }));
  const outputs = channels.filter(({ kind }) => kind === 'output');
  return {
    device: ofJob(devices).map((device) => {
      const { inside = [], sockets } = device;
      const used = sockets.filter(({ channel }) => channel);
      return {
        ...device,
        inside,
        inside_names: inside.map(({ name }) => name).join(', '),
        inside_count: inside.length,
        used: used.length,
        free: sockets.length - used.length,
        used_text: used.map(({ number, channel }) => `${number}: ${channel}`).join(', '),
        link: link(device.id),
      };
    }),
    cable: ofJob(cables),
    channel: ofJob(channels),
    job: [{ id: 'job', job: shown, channels: channels.filter((each) => !outputs.includes(each)), outputs, devices, cables }],
  };
}
/** The items as they are printed together: each knows which label it is, and of how many. */
export const numbered = (items, user = '') => {
  const now = new Date();
  const print = {
    date: formatDateOnly(now.toISOString()),
    time: now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    user,
    count: items.length,
  };
  return items.map((item, index) => ({ ...item, print: { ...print, number: index + 1 } }));
};

const find = (item, key) => String(key).split('.').reduce((from, part) => from?.[part], item);
// Values of a fixed set, which have a text
const WORDS = {
  signal: 'labels.signals',
  type: 'devices.types',
  kind: 'labels.channelKinds',
  mode: 'workspace.busMode',
  role: 'labels.busRoles',
  instrument_group: 'channels.instrumentGroups',
};
/** What the elements of a design show, for the shared package and its editor. */
export const labelContent = (t, te) => ({
  value({ source }, item, whole) {
    // In a repeated part `item` is a socket, and `whole` the device.
    const has = !whole || String(source).split('.')[0] in item;
    const value = find(has ? item : whole, source) ?? '';
    const word = `${WORDS[source]}.${value}`;
    return WORDS[source] && value && te(word) ? t(word) : value;
  },
  items: ({ source, onlyUsed }, item) => (item?.[source] ?? []).filter((each) => !onlyUsed || each.channel),
});

const text = (value, x, y, w, h, size, more) => ({ kind: 'text', text: value, x, y, w, h, size, ...more });
const bold = { bold: true };
const center = { align: 'center' };
const list = (more) => ({ kind: 'repeat', source: 'sockets', ...more });
const line = (x, y, w) => ({ kind: 'line', x, y, w, h: 0.4 });
/** A list below the name of the job, as long as it needs to be */
const listOfJob = (source, h, elements) => ({
  widthMm: 62,
  heightMm: 30,
  grow: 'height',
  elements: [
    text('{job.title}', 3, 3, 56, 7, 5, bold),
    text('{job.venue} · {job.dates}', 3, 10.5, 56, 4, 3),
    list({ source, x: 3, y: 16, w: 56, h, direction: 'down', line: true, elements }),
  ],
});
/** The same on both halves, to fold around a cable or a stand */
const folded = (first, second) => ({
  widthMm: 90,
  heightMm: 29,
  elements: [
    ...[0, 180].flatMap((rotate) => {
      const x = rotate ? 53 : 5;
      return [
        text(first, x, rotate ? 13.5 : 3.5, 32, 12, 7, { ...bold, ...center, lines: 2, rotate }),
        text(second, x, rotate ? 4 : 16.5, 32, 8.5, 3.6, { ...center, lines: 2, rotate }),
      ];
    }),
    { kind: 'line', x: 45, y: 4, w: 0.2, h: 21 },
  ],
});

// The names of the ready-made designs of the shared package that suit a device: it has a name but no number, and the link in
// its QR code is too long for a small label.
const SHARED = { standard: 'readyStandard', large: 'readyLarge', sign: 'readySign', long: 'readyLong', banner: 'readyBanner', framed: 'readyFramed' };
// The third is a field that at least one of the items must have for the design to be of use.
const OWN = {
  device: [
    ['readyFixture', {
      widthMm: 62,
      heightMm: 29,
      elements: [
        text('{light.patch}', 3, 3.5, 56, 11, 11, { ...bold, ...center }),
        text('{name}', 3, 15, 56, 5, 4.2, { ...bold, ...center }),
        text('{light.mode} · {light.location}', 3, 21, 56, 4, 3.2, center),
      ],
    }, 'light.patch'],
    ['readyNetwork', {
      widthMm: 62,
      heightMm: 29,
      elements: [
        text('{name}', 3, 3.5, 56, 6, 5, bold),
        text('{network.ip}', 3, 10, 56, 8, 7.5, bold),
        text('{network.mac}', 3, 19, 56, 5, 3.6),
      ],
    }, 'network.ip'],
    ['readyAsset', {
      widthMm: 62,
      heightMm: 29,
      elements: [
        text('{name}', 3, 3.5, 56, 5, 4.4, bold),
        text('{product}', 3, 9, 56, 3.5, 3),
        { kind: 'barcode', text: '{asset.tag}', x: 3, y: 13, w: 56, h: 8 },
        text('{asset.tag}', 3, 21.5, 56, 4, 3.6, center),
      ],
    }, 'asset.tag'],
    ['readyInside', {
      widthMm: 62,
      heightMm: 30,
      grow: 'height',
      elements: [
        text('{name}', 3, 3, 56, 7, 5.5, bold),
        text('{job.title} · {job.dates}', 3, 10.5, 56, 4, 3),
        list({ source: 'inside', x: 3, y: 16, w: 56, h: 6, direction: 'down', line: true, elements: [text('{name}', 0, 1, 56, 4, 3.6)] }),
      ],
    }, 'inside_names'],
    ['readyPower', {
      widthMm: 62,
      heightMm: 29,
      elements: [
        text('{name}', 3, 3.5, 56, 7, 5.5, bold),
        text('{power.from} · {power.connector}', 3, 11.5, 56, 6, 4.6),
        text('{power_w} W', 3, 18.5, 56, 6.5, 5.5, bold),
      ],
    }, 'power.from'],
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
  channel: [
    ['readyChannel', {
      widthMm: 62,
      heightMm: 29,
      elements: [
        text('{number}', 3, 3.5, 18, 15, 14, { ...bold, ...center }),
        text('{name}', 23, 3.5, 36, 8, 6.5, bold),
        text('{mic}', 23, 12, 36, 5, 4),
        text('{stand}', 23, 17, 36, 4, 3.2),
        text('{socket}', 3, 21.5, 56, 4, 3.4),
      ],
    }],
    ['readyChannelStrip', {
      widthMm: 25,
      heightMm: 12,
      grow: 'width',
      elements: [text('{number}', 2, 1.5, 9, 9, 7, { ...bold, ...center }), text('{name}', 12, 1.5, 120, 9, 6, bold)],
    }],
    ['readyChannelFlag', folded('{number} {name}', '{socket}')],
    ['readyPerformer', {
      widthMm: 62,
      heightMm: 29,
      elements: [
        text('{performer_name}', 3, 3.5, 56, 9, 8, bold),
        text('{name} · {mic}', 3, 13, 56, 5, 4),
        text('{wireless_pack} · {wireless_frequency_mhz}', 3, 19, 56, 6, 4.6, bold),
      ],
    }, 'performer_name'],
    ['readySocket', {
      widthMm: 62,
      heightMm: 29,
      elements: [
        text('{socket}', 3, 3.5, 56, 11, 9, { ...bold, ...center }),
        text('{text}', 3, 16, 56, 8, 6, center),
      ],
    }, 'socket'],
  ],
  job: [
    ['readyJobSign', {
      widthMm: 100,
      heightMm: 62,
      elements: [
        text('{job.title}', 4, 4, 92, 24, 12, { ...bold, ...center, lines: 2 }),
        line(4, 30, 92),
        text('{job.venue}', 4, 32, 92, 8, 7, { ...bold, ...center }),
        text('{job.place}', 4, 41, 92, 6, 5, center),
        text('{job.dates}', 4, 48, 92, 7, 5.5, center),
      ],
    }],
    ['readyJobSmall', {
      widthMm: 62,
      heightMm: 29,
      elements: [
        text('{job.title}', 3, 3.5, 56, 11, 6, { ...bold, lines: 2 }),
        text('{job.venue}', 3, 15, 56, 5, 4),
        text('{job.dates}', 3, 20.5, 56, 5, 4),
      ],
    }],
    ...[['readyConsole', 'channels'], ['readyConsoleOutputs', 'outputs']].map(([name, source]) => [name, {
      widthMm: 30,
      heightMm: 12,
      grow: 'width',
      elements: [
        list({
          source,
          x: 2,
          y: 1.5,
          w: 25,
          h: 9,
          line: true,
          elements: [text('{number}', 0.8, 0, 23.4, 3.5, 3, center), text('{name}', 0.8, 3.6, 23.4, 5.4, 4.4, { ...bold, ...center })],
        }),
      ],
    }, source]),
    ['readyChannelList', listOfJob('channels', 8.5, [
      text('{number}', 0, 1, 9, 6, 5, bold),
      text('{name}', 10, 0.8, 46, 4, 3.7, bold),
      text('{mic} · {stand}', 10, 4.8, 46, 3.2, 2.8),
    ]), 'channels'],
    ['readyDeviceList', listOfJob('devices', 6, [text('{name}', 0, 1, 56, 4, 3.6)]), 'devices'],
    ['readyCableList', listOfJob('cables', 9, [
      text('{from.text}', 0, 0.8, 56, 3.8, 3.4, bold),
      text('{to.text}', 0, 4.7, 56, 3.6, 3.2),
    ]), 'cables'],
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
    ['readyCableName', folded('{name}', '{carries}'), 'name'],
    ['readyCableNumber', {
      widthMm: 62,
      heightMm: 29,
      elements: [
        text('{print.number}', 3, 3.5, 18, 15, 14, { ...bold, ...center }),
        text('{from.text}', 23, 4, 36, 7, 4.2, { ...bold, lines: 2 }),
        text('{to.text}', 23, 12, 36, 7, 4.2, { lines: 2 }),
        text('{signal} · {connector}', 3, 21, 56, 4, 3.4),
      ],
    }],
  ],
};

/** The designs that come with the app. The first one is what a new label starts with. */
export function readyMadeLabels(kind, t, items = []) {
  const has = (field) => !field || items.some((item) => String(find(item, field) ?? ''));
  const shared =
    kind === 'device'
      ? readyDesigns({ title: '{name}', code: '{product}', link: '{link}', details: '{job.title}', more: '{job.venue} · {job.dates}' })
      : [];
  return [
    ...shared.filter(({ key }) => SHARED[key]).map(({ key, design }) => ({ label: t(`labels.${SHARED[key]}`), design })),
    ...OWN[kind].filter(([, , field]) => has(field)).map(([key, design]) => ({ label: t(`labels.${key}`), design: createDesign(design) })),
  ];
}

const PROBLEMS = ['bad-barcode', 'bad-qrcode', 'small-code', 'close-code', 'no-value', 'hidden', 'text-cut', 'outside'];
const MOST_NAMES = 3;

/** What the user should know before the labels are printed: a sentence for each problem, with the names of the first items. */
export function labelWarnings(design, items, content, onLabelPrinter, nameOf, t) {
  const all = design.elements.flatMap((element) => [element, ...(element.elements ?? [])]);
  // Another printer reaches the edges, or says itself that it doesn't.
  const margin = onLabelPrinter ? undefined : { x: 0, y: 0 };
  return checkItems(design, items, content, margin).map(({ id, code, items: at }) => {
    const names = at.slice(0, MOST_NAMES).map((index) => nameOf(items[index])).join(', ');
    return t('labels.warning', {
      what: t(`labels.editor.kinds.${all.find((element) => element.id === id).kind}`),
      problem: t(`labels.editor.problems.${code}`),
      names: at.length > MOST_NAMES ? t('labels.andMore', { names, count: at.length - MOST_NAMES }) : names,
    });
  });
}

export function labelEditorTexts(t) {
  const own = (key, values) => t(`labels.editor.${key}`, values);
  const keys = [
    'undo', 'redo', 'readyMade', 'readyMadeHelp', 'addToRepeat', 'inRepeat', 'oneForEach', 'direction', 'toTheRight',
    'downwards', 'spacing', 'lineBetween', 'onlyUsed', 'fitContent', 'ownSize', 'tight', 'newText', 'searchFields', 'stage',
    'zoomIn', 'zoomOut', 'zoomFit', 'previousItem', 'nextItem', 'anyLength', 'label', 'labelSize', 'atLeast', 'turnLabel', 'help', 'shows',
    'insertField', 'unknownField', 'size', 'look', 'bold', 'left', 'center', 'right', 'fit', 'lines', 'whichLogo', 'place',
    'fromLeft', 'fromTop', 'width', 'height', 'turn', 'copy', 'remove', 'top', 'middle', 'bottom', 'previousLabel', 'nextLabel',
    'invert', 'fill', 'stroke', 'radius', 'otherPicture', 'photo', 'badPicture', 'several', 'severalHelp', 'lineUp', 'alignLeft', 'alignCenter',
    'alignRight', 'alignTop', 'alignMiddle', 'alignBottom', 'spreadAcross', 'spreadDown',
  ];
  const texts = (names, from) => Object.fromEntries(names.map((name) => [name, t(`labels.editor.${from}${name}`)]));
  return {
    ...texts(keys, ''),
    close: t('app.actions.close'),
    add: t('app.actions.add'),
    severalLabels: (count) => own('severalLabels', { count }),
    chosen: (count) => own('chosen', { count }),
    kinds: texts(['text', 'qrcode', 'barcode', 'logo', 'picture', 'line', 'box', 'repeat'], 'kinds.'),
    problems: texts(PROBLEMS, 'problems.'),
    number: numberLabels(t),
  };
}
