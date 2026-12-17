// Workspace helpers: the built-in FX engines.
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// --- built-in FX engines -------------------------------------------------------------------------------

// Mirrors the server: an engine is "set up" when it has sends, a name other than the default
// "FX n", or a type other than 'other'. Anything else is a built-in placeholder.
export const fxIsConfigured = (engine) =>
  !!(engine?.sends || []).length || (!!engine?.name && !/^FX \d+$/.test(engine.name)) || (engine?.type || 'other') !== 'other';
export const fxConfiguredCount = (list) => (list || []).filter(fxIsConfigured).length;
// Back to the defaults of the engine at `position` (1-based): a built-in engine is reset, not deleted.
export const fxResetEngine = (engine, position) => ({
  ...engine,
  name: `FX ${position}`,
  type: 'other',
  stereo_return: true,
  send_mode: 'mono',
  sends: [],
});


// Everything the console panel shows that can change in ANOTHER browser, boiled down to a short
// string. The panel reloads (debounced) when it changes, so a fader dragged, a DCA renamed, a socket
// patched or a stagebox added elsewhere appears without a refresh. It must therefore cover the list's
// own console settings, each channel's patch and link state, each bus's mode and endpoints, and the
// job's gear (the soft patch offers every device's sockets). The input is the live graph store, which
// the realtime events keep current. A short hash keeps the prop small.
const LIST_CONSOLE_KEYS = [
  'mixer_profile',
  'fader_layout',
  'dca_config',
  'fx_config',
  'bus_sends',
  'expansion_installed',
  'bundled_accessories',
  'mixer_product_id',
  'mixer_inputs',
  'mixer_buses',
];
export function consoleSignatureOf(list, channels, outputs, devices) {
  const attrs = list?.attributes || {};
  const parts = [
    LIST_CONSOLE_KEYS.map((k) => attrs[k] ?? null),
    (outputs || []).map((o) => [
      o.id,
      o.name,
      o.position,
      o.attributes?.mode,
      o.attributes?.role,
      o.attributes?.tap_point ?? null,
      o.attributes?.out_endpoints ?? null,
    ]),
    (channels || []).map((c) => [
      c.id,
      c.name,
      c.attributes?.channel_number,
      c.attributes?.stereo_link_role,
      c.attributes?.is_stereo_linked,
      c.attributes?.stereo_partner_id,
      c.attributes?.instrument_group,
      c.attributes?.phantom_power,
      c.attributes?.dsp_source ?? null,
      c.attributes?.direct_out ?? null,
      c.attributes?.bus_tap_points ?? null,
    ]),
    (devices || [])
      .filter((d) => String(d.legacy_ref || '').startsWith('device:'))
      .map((d) => [d.id, d.name, d.ports ?? null]),
  ];
  const text = JSON.stringify(parts);
  let hash = 5381;
  for (let i = 0; i < text.length; i += 1) hash = ((hash << 5) + hash + text.charCodeAt(i)) | 0;
  return `${text.length}:${(hash >>> 0).toString(36)}`;
}
