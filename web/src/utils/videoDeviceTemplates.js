// Quick-add video device templates for issue #195 (the FreeShow bridge).
//
// These are frontend constants. The graph `Port` schema already accepts the typed fields below
// (protocol / resolution / frame_rate / video_role / freeshow_output_id / stage_layout) and the
// device-level binding lives in `attributes.freeshow` (free-form JSON), so no migration is needed.
// A template is posted verbatim as a `GraphDeviceCreate` through /graph/devices/batch; that route
// publishes `graph.device.upsert`, so the live graph store follows the quick-add without a refetch.

// The video-only fields a Port may carry beyond the legacy connector/direction shape. Kept in one
// exported list so `workspace.js` can round-trip exactly these keys through the DeviceDialog's
// connector groups without dropping them when a template device is opened and saved again.
export const VIDEO_PORT_FIELDS = [
  'protocol',
  'resolution',
  'frame_rate',
  'video_role',
  'freeshow_output_id',
  'stage_layout',
];

// A single physical connector. `id` is stable and unique so the graph can address the port before
// it has ever been saved; the DirectionEditor regenerates ids only after a round-trip (see
// portsFromGroups in workspace.js), which is fine because the metadata below is what must survive.
const p = (id, direction, connector, label, extra = {}) => ({
  id,
  direction,
  signal: 'video',
  connector,
  channels: 1,
  label,
  ...extra,
});

export const VIDEO_DEVICE_TEMPLATES = [
  {
    id: 'freeshow-playback',
    nameKey: 'video.templates.freeshowPlayback',
    icon: 'play_circle',
    kind: 'computer',
    // The planned endpoint Link verifies against the venue's FreeShow instance (get_output /
    // get_shows). output_id + stage_layout are the two bindings the bridge checks on showday.
    freeshow: { output_id: 'PGM', stage_layout: 'Stage' },
    ports: [
      p('freeshow-playback-ndi', 'out', 'ndi', 'PGM over NDI', {
        protocol: 'NDI',
        resolution: '1080p',
        frame_rate: '50',
        video_role: 'playback',
        freeshow_output_id: 'PGM',
        stage_layout: 'Stage',
      }),
      p('freeshow-playback-hdmi', 'out', 'hdmi', 'Program HDMI', {
        protocol: 'HDMI',
        resolution: '1080p',
        frame_rate: '50',
        video_role: 'pgm',
      }),
      p('freeshow-playback-srt', 'in', 'srt', 'Return feed (SRT)', {
        protocol: 'SRT',
        resolution: '1080p',
        video_role: 'aux',
      }),
    ],
  },
  {
    id: 'video-switcher',
    nameKey: 'video.templates.videoSwitcher',
    icon: 'tune',
    kind: 'switcher',
    ports: [
      ...[1, 2, 3, 4].map((n) =>
        p(`video-switcher-sdi-in-${n}`, 'in', 'sdi', `SDI input ${n}`, {
          protocol: 'SDI',
          resolution: '1080p',
          frame_rate: '50',
          video_role: 'camera',
        }),
      ),
      p('video-switcher-sdi-pgm', 'out', 'sdi', 'Program out', {
        protocol: 'SDI',
        resolution: '1080p',
        frame_rate: '50',
        video_role: 'pgm',
      }),
      p('video-switcher-sdi-aux', 'out', 'sdi', 'Aux out', {
        protocol: 'SDI',
        resolution: '1080p',
        frame_rate: '50',
        video_role: 'aux',
      }),
      p('video-switcher-srt-in', 'in', 'srt', 'Stream input (SRT)', {
        protocol: 'SRT',
        resolution: '1080p',
        video_role: 'playback',
      }),
    ],
  },
  {
    id: 'stage-confidence',
    nameKey: 'video.templates.stageConfidence',
    icon: 'tv',
    kind: 'screen',
    ports: [
      p('stage-confidence-hdmi', 'in', 'hdmi', 'Confidence HDMI', {
        protocol: 'HDMI',
        resolution: '1080p',
        frame_rate: '50',
        video_role: 'confidence',
      }),
      p('stage-confidence-sdi', 'in', 'sdi', 'Confidence SDI', {
        protocol: 'SDI',
        resolution: '1080p',
        frame_rate: '50',
        video_role: 'confidence',
      }),
    ],
  },
  {
    id: 'foh-display',
    nameKey: 'video.templates.fohDisplay',
    icon: 'monitor',
    kind: 'screen',
    ports: [
      p('foh-display-hdmi', 'in', 'hdmi', 'Program HDMI', {
        protocol: 'HDMI',
        resolution: '1080p',
        frame_rate: '50',
        video_role: 'pgm',
      }),
      p('foh-display-sdi', 'in', 'sdi', 'Program SDI', {
        protocol: 'SDI',
        resolution: '1080p',
        frame_rate: '50',
        video_role: 'pgm',
      }),
    ],
  },
  {
    id: 'camera',
    nameKey: 'video.templates.camera',
    icon: 'videocam',
    kind: 'camera',
    ports: [
      p('camera-sdi', 'out', 'sdi', 'Camera SDI', {
        protocol: 'SDI',
        resolution: '2160p',
        frame_rate: '50',
        video_role: 'camera',
      }),
    ],
  },
  {
    id: 'presenter-laptop',
    nameKey: 'video.templates.presenterLaptop',
    icon: 'laptop',
    kind: 'computer',
    ports: [
      p('presenter-laptop-hdmi', 'out', 'hdmi', 'Slides HDMI', {
        protocol: 'HDMI',
        resolution: '1080p',
        frame_rate: '60',
        video_role: 'playback',
      }),
      // USB-C is a bidirectional dock/DisplayPort-alt-mode link, so exercise a `both` port.
      p('presenter-laptop-usbc', 'both', 'usb-c', 'USB-C dock', {
        protocol: 'USB-C',
        resolution: '1080p',
        video_role: 'playback',
      }),
    ],
  },
];

// Fresh copies of a template's ports. `instantiateTemplate` must never hand out the catalogue's
// own objects: a later edit in DeviceDialog mutates the form in place, which would otherwise
// change the template for every device made from it afterwards.
export function templatePorts(template) {
  return (template?.ports || []).map((port) => ({ ...port }));
}

// The `GraphDeviceCreate` body the batch endpoint accepts. `video_template` records which preset
// minted the device (handy when reading the graph back); `freeshow` is only present for templates
// that plan a FreeShow endpoint.
export function instantiateTemplate(template, name) {
  return {
    domain: 'video',
    kind: template.kind,
    name: name || template.id,
    ports: templatePorts(template),
    attributes: {
      ...(template.freeshow ? { freeshow: { ...template.freeshow } } : {}),
      video_template: template.id,
    },
  };
}

// Per-port video I/O rows for the compact summary card. Derived purely from the live graph store
// (graph.devices + graph.edges, filtered to signal === 'video'), so it is realtime for free: the
// store already applies graph.device.upsert / graph.edge.* from the job socket. No extra endpoint
// and no polling. `connections` counts video edges touching this exact port.
export function videoIoSummary(devices = [], edges = []) {
  const videoEdges = (edges || []).filter((edge) => edge.signal === 'video');
  const rows = [];
  for (const device of devices || []) {
    const ports = (device.ports || []).filter((port) => port.signal === 'video');
    for (const port of ports) {
      const connections = videoEdges.filter(
        (edge) =>
          (edge.src_device_id === device.id && edge.src_port === port.id) ||
          (edge.dst_device_id === device.id && edge.dst_port === port.id),
      ).length;
      rows.push({
        deviceId: device.id,
        deviceName: device.name,
        portId: port.id,
        direction: port.direction,
        connector: port.connector || '',
        protocol: port.protocol || '',
        videoRole: port.video_role || '',
        resolution: port.resolution || '',
        connections,
      });
    }
  }
  return rows;
}
