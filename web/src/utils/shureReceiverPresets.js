// Shure receiver presets (issue #198). Models and RF bands are picked SEPARATELY:
// a model supplies the channel count and Dante/encryption defaults, a band supplies only
// the RF band code. Built-ins live here (like CONNECTOR_CHOICES / videoDeviceTemplates);
// operator-added rows live in two global DB catalogs, fetched by
// stores/shureReceiverPresets.js. These are STARTING DEFAULTS, not an authoritative
// hardware database -- every field stays editable after picking one.

// One-, two- and four-channel SLX-D / SLX-D+ receivers. The original SLX-D has a single
// (SLXD4) and a dual (SLXD4D) receiver but no quad; the four-channel version exists only
// in SLX-D+ (SLXD4Q+). Channel count is the per-unit default for the Add-receiver form.
export const BUILTIN_SHURE_RECEIVER_MODELS = [
  { id: 'builtin:ulxd4', model: 'ULXD4', channel_count: 1, dante: false, encryption: false },
  { id: 'builtin:ulxd4d', model: 'ULXD4D', channel_count: 2, dante: false, encryption: false },
  { id: 'builtin:ulxd4q', model: 'ULXD4Q', channel_count: 4, dante: false, encryption: false },
  { id: 'builtin:qlxd4', model: 'QLXD4', channel_count: 1, dante: false, encryption: false },
  { id: 'builtin:ad4q', model: 'AD4Q', channel_count: 4, dante: false, encryption: false },
  { id: 'builtin:slxd4', model: 'SLXD4', channel_count: 1, dante: false, encryption: false },
  { id: 'builtin:slxd4d', model: 'SLXD4D', channel_count: 2, dante: false, encryption: false },
  { id: 'builtin:slxd4-plus', model: 'SLXD4+', channel_count: 1, dante: false, encryption: false },
  { id: 'builtin:slxd4d-plus', model: 'SLXD4D+', channel_count: 2, dante: false, encryption: false },
  { id: 'builtin:slxd4q-plus', model: 'SLXD4Q+', channel_count: 4, dante: false, encryption: false },
];

// Common Shure RF band codes. Offered for every model; operators can add a missing band.
export const BUILTIN_SHURE_RF_BANDS = [
  { id: 'builtin:g50', code: 'G50' },
  { id: 'builtin:h50', code: 'H50' },
  { id: 'builtin:j50', code: 'J50' },
  { id: 'builtin:l50', code: 'L50' },
  { id: 'builtin:g57', code: 'G57' },
  { id: 'builtin:h57', code: 'H57' },
  { id: 'builtin:k59', code: 'K59' },
  { id: 'builtin:g59', code: 'G59' },
];

const norm = (value) => String(value ?? '').trim().toLowerCase();

function mergeUnique(builtins, customRows, key) {
  const seen = new Set();
  const out = [];
  for (const row of [...builtins, ...customRows]) {
    const value = norm(row[key]);
    if (!value || seen.has(value)) continue;
    seen.add(value);
    out.push({ ...row, label: String(row[key]).trim() });
  }
  return out;
}

export function shureModelOptions(customRows = []) {
  return mergeUnique(BUILTIN_SHURE_RECEIVER_MODELS, customRows, 'model');
}

export function shureBandOptions(customRows = []) {
  return mergeUnique(BUILTIN_SHURE_RF_BANDS, customRows, 'code');
}

// A model preset fills model + channel count + flags, but never the RF band (separate picker).
export function applyShureModel(form, model) {
  if (!model) return form;
  return {
    ...form,
    model: String(model.model || '').trim(),
    channel_count: Number(model.channel_count) || form.channel_count || 2,
    dante: !!model.dante,
    encryption: !!model.encryption,
  };
}

// A band preset fills only the RF band.
export function applyShureBand(form, band) {
  if (!band) return form;
  return { ...form, rf_band: String(band.code || '').trim() };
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
