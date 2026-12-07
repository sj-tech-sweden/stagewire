// Shure receiver presets (issue #198). A preset is a set of STARTING DEFAULTS for the
// "Add receiver" form: model, RF band and the per-unit defaults the operator would
// otherwise type every time. They are deliberately not an authoritative hardware
// database — the operator can still edit every field after picking one.
//
// Built-ins live here (like CONNECTOR_CHOICES / videoDeviceTemplates). User-added
// presets live in the global DB and are fetched by stores/shureReceiverPresets.js,
// so one catalog is shared by every job and venue.

export const BUILTIN_SHURE_RECEIVER_PRESETS = [
  { id: 'builtin:ulxd4-g50', model: 'ULXD4', rf_band: 'G50', channel_count: 1, dante: false, encryption: false },
  { id: 'builtin:ulxd4d-g50', model: 'ULXD4D', rf_band: 'G50', channel_count: 2, dante: false, encryption: false },
  { id: 'builtin:ulxd4q-g50', model: 'ULXD4Q', rf_band: 'G50', channel_count: 4, dante: false, encryption: false },
  { id: 'builtin:ulxd4q-h50', model: 'ULXD4Q', rf_band: 'H50', channel_count: 4, dante: false, encryption: false },
  { id: 'builtin:qlxd4-h50', model: 'QLXD4', rf_band: 'H50', channel_count: 1, dante: false, encryption: false },
  { id: 'builtin:ad4q-g57', model: 'AD4Q', rf_band: 'G57', channel_count: 4, dante: false, encryption: false },
  { id: 'builtin:slxd4-g59', model: 'SLXD4', rf_band: 'G59', channel_count: 1, dante: false, encryption: false },
];

// A preset is uniquely a (model, band) pair. Built-ins win over a user-added row
// that duplicates one, so typing "ULXD4Q / G50" again does not grow the catalog.
export function shurePresetKey(preset) {
  return `${String(preset?.model || '').trim().toLowerCase()}|${String(preset?.rf_band || '').trim().toLowerCase()}`;
}

export function shurePresetLabel(preset) {
  const model = String(preset?.model || '').trim();
  const band = String(preset?.rf_band || '').trim();
  const base = band ? `${model} · ${band}` : model;
  const channels = Number(preset?.channel_count) || 0;
  return channels > 0 ? `${base} · ${channels} ch` : base;
}

export function shurePresetOptions(customRows = []) {
  const seen = new Set();
  const out = [];
  for (const preset of [...BUILTIN_SHURE_RECEIVER_PRESETS, ...customRows]) {
    const key = shurePresetKey(preset);
    if (!key || key === '|' || seen.has(key)) continue;
    seen.add(key);
    out.push({ ...preset, key, label: shurePresetLabel(preset) });
  }
  return out;
}

// Apply a picked preset to the "Add receiver" form. Only the preset's own fields
// are overwritten: name, IP and any per-install toggles the operator already set
// stay as they are.
export function applyShurePreset(form, preset) {
  if (!preset) return form;
  return {
    ...form,
    model: String(preset.model || '').trim(),
    rf_band: String(preset.rf_band || '').trim(),
    channel_count: Number(preset.channel_count) || form.channel_count || 2,
    dante: !!preset.dante,
    encryption: !!preset.encryption,
  };
}

// "Add receiver from Stockwire": Stockwire products have no dedicated model/band
// columns, only a free-form `specs` object. The canonical wireless shape is
// specs.shure_receiver = { model, rf_band, channel_count, dante, encryption };
// flat specs.shure_* keys are accepted as a tolerant fallback for catalogs that
// have not been migrated yet. Anything missing stays at the form's current value
// so picking a product is always non-destructive.
export function receiverFromStockwireProduct(product, current = {}) {
  const specs = product?.specs && typeof product.specs === 'object' ? product.specs : {};
  const wireless =
    specs.shure_receiver && typeof specs.shure_receiver === 'object'
      ? specs.shure_receiver
      : specs.wireless_receiver && typeof specs.wireless_receiver === 'object'
        ? specs.wireless_receiver
        : {};
  const pick = (...keys) => {
    for (const key of keys) {
      const value = wireless[key] ?? specs[key];
      if (value !== undefined && value !== null && value !== '') return value;
    }
    return undefined;
  };
  const chosen = (value, fallback) => (value === undefined ? fallback : value);
  const model = pick('shure_model', 'model', 'wireless_model');
  const band = pick('shure_rf_band', 'rf_band', 'wireless_band', 'band');
  const channels = pick('channel_count', 'channels', 'num_channels');
  return {
    ...current,
    name: String(product?.name || current.name || '').trim(),
    model: chosen(model === undefined ? undefined : String(model).trim(), current.model || ''),
    rf_band: chosen(band === undefined ? undefined : String(band).trim(), current.rf_band || ''),
    channel_count: channels === undefined ? current.channel_count || 2 : Number(channels) || 2,
    dante: chosen(pick('dante'), current.dante || false),
    encryption: chosen(pick('encryption'), current.encryption || false),
    stockwire_product_id: product?.id == null ? null : String(product.id),
    stockwire_product_name: String(product?.name || '').trim(),
  };
}
