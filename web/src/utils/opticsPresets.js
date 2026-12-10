// Presets for the optics a camera or projector view needs (#269 phase 4), so a device with no
// Stockwire specs can be given typical values in one pick instead of looking them up. They are
// generic classes of kit with typical numbers, not specific models: a real product's own specs
// (from Stockwire, or typed in) are always better. Applying a preset writes the device attributes
// the views read: sensor_width_mm / focal_min_mm / focal_max_mm / max_distance_m for a camera
// (utils/camera.js), throw_ratio_min / throw_ratio_max / image_aspect_ratio for a projector
// (utils/projection.js).

// sensor widths from utils/sensor.js SENSOR_PRESETS (1/2.8" is a common PTZ size not listed there)
export const CAMERA_PRESETS = [
  { id: 'ptz-20x', labelKey: 'optics.camera.ptz20', sensor_width_mm: 5.6, focal_min_mm: 4.4, focal_max_mm: 88, max_distance_m: 25 },
  { id: 'ptz-30x', labelKey: 'optics.camera.ptz30', sensor_width_mm: 5.6, focal_min_mm: 4.3, focal_max_mm: 129, max_distance_m: 40 },
  { id: 'broadcast-studio', labelKey: 'optics.camera.broadcastStudio', sensor_width_mm: 8.8, focal_min_mm: 7.6, focal_max_mm: 167, max_distance_m: 40 },
  { id: 'broadcast-box', labelKey: 'optics.camera.broadcastBox', sensor_width_mm: 8.8, focal_min_mm: 8.6, focal_max_mm: 740, max_distance_m: 150 },
  { id: 'camcorder-1in', labelKey: 'optics.camera.camcorder', sensor_width_mm: 13.2, focal_min_mm: 8.8, focal_max_mm: 176, max_distance_m: 30 },
  { id: 'cinema-s35', labelKey: 'optics.camera.cinemaS35', sensor_width_mm: 24.9, focal_min_mm: 18, focal_max_mm: 80, max_distance_m: 20 },
  { id: 'ff-24-70', labelKey: 'optics.camera.ff2470', sensor_width_mm: 36, focal_min_mm: 24, focal_max_mm: 70, max_distance_m: 20 },
  { id: 'ff-70-200', labelKey: 'optics.camera.ff70200', sensor_width_mm: 36, focal_min_mm: 70, focal_max_mm: 200, max_distance_m: 50 },
  { id: 'action-wide', labelKey: 'optics.camera.actionWide', sensor_width_mm: 6.17, focal_min_mm: 3, focal_max_mm: 3, max_distance_m: 10 },
];

// Lens shift (% of the image height / width, either way) and digital keystone (degrees, either
// way) are typical for the class: fixed short-throw and business lenses have no shift, install and
// large-venue lenses a lot. 0 = none.
export const PROJECTOR_PRESETS = [
  { id: 'ultra-short', labelKey: 'optics.projector.ultraShort', throw_ratio_min: 0.25, throw_ratio_max: 0.25, image_aspect_ratio: 16 / 9, lens_shift_v_max_pct: 0, lens_shift_h_max_pct: 0, keystone_v_max_deg: 15, keystone_h_max_deg: 15 },
  { id: 'short', labelKey: 'optics.projector.short', throw_ratio_min: 0.5, throw_ratio_max: 0.5, image_aspect_ratio: 16 / 9, lens_shift_v_max_pct: 0, lens_shift_h_max_pct: 0, keystone_v_max_deg: 30, keystone_h_max_deg: 30 },
  { id: 'short-zoom', labelKey: 'optics.projector.shortZoom', throw_ratio_min: 0.8, throw_ratio_max: 1.0, image_aspect_ratio: 16 / 10, lens_shift_v_max_pct: 10, lens_shift_h_max_pct: 5, keystone_v_max_deg: 30, keystone_h_max_deg: 30 },
  { id: 'standard', labelKey: 'optics.projector.standard', throw_ratio_min: 1.2, throw_ratio_max: 1.9, image_aspect_ratio: 16 / 9, lens_shift_v_max_pct: 15, lens_shift_h_max_pct: 0, keystone_v_max_deg: 30, keystone_h_max_deg: 30 },
  { id: 'standard-wuxga', labelKey: 'optics.projector.standardWuxga', throw_ratio_min: 1.39, throw_ratio_max: 2.22, image_aspect_ratio: 16 / 10, lens_shift_v_max_pct: 60, lens_shift_h_max_pct: 25, keystone_v_max_deg: 30, keystone_h_max_deg: 30 },
  { id: 'long', labelKey: 'optics.projector.long', throw_ratio_min: 2, throw_ratio_max: 4, image_aspect_ratio: 16 / 9, lens_shift_v_max_pct: 60, lens_shift_h_max_pct: 25, keystone_v_max_deg: 30, keystone_h_max_deg: 30 },
  { id: 'very-long', labelKey: 'optics.projector.veryLong', throw_ratio_min: 4, throw_ratio_max: 7.2, image_aspect_ratio: 16 / 9, lens_shift_v_max_pct: 60, lens_shift_h_max_pct: 30, keystone_v_max_deg: 20, keystone_h_max_deg: 20 },
];

export const CAMERA_FIELDS = ['sensor_width_mm', 'focal_min_mm', 'focal_max_mm', 'max_distance_m'];
export const PROJECTOR_FIELDS = [
  'throw_ratio_min',
  'throw_ratio_max',
  'image_aspect_ratio',
  'lens_shift_v_max_pct',
  'lens_shift_h_max_pct',
  'keystone_v_max_deg',
  'keystone_h_max_deg',
];

// The image shape is stored as one number (width ÷ height, 1.78 for 16:9) but read and typed as
// the usual "16:9". These are the common ones; anything else can be typed as W:H or a number.
export const ASPECTS = [
  { label: '16:9', value: 1.78 },
  { label: '16:10', value: 1.6 },
  { label: '4:3', value: 1.33 },
  { label: '21:9', value: 2.33 },
  { label: '1:1', value: 1 },
];

// "16:9", "16/9", "1.78" or "1,78" -> 1.78 (2 decimals); null when it is not a positive shape.
export function parseAspect(text) {
  if (text == null || text === '') return null;
  if (typeof text === 'number') return text > 0 ? Math.round(text * 100) / 100 : null;
  const ratio = String(text).trim().match(/^(\d+(?:[.,]\d+)?)\s*[:/x×]\s*(\d+(?:[.,]\d+)?)$/i);
  const value = ratio
    ? Number(ratio[1].replace(',', '.')) / Number(ratio[2].replace(',', '.'))
    : Number(String(text).trim().replace(',', '.'));
  return Number.isFinite(value) && value > 0 ? Math.round(value * 100) / 100 : null;
}

// 1.78 -> "16:9" for a common shape, else the number as is.
export function formatAspect(value) {
  const n = Number(value);
  if (!(n > 0)) return '';
  const known = ASPECTS.find((a) => Math.abs(a.value - n) < 0.015);
  return known ? known.label : String(n);
}

// The attributes a preset sets (aspect rounded so the field shows 1.78, not 1.7777...).
export function presetValues(preset, fields) {
  if (!preset) return {};
  return Object.fromEntries(
    fields.map((key) => [key, key === 'image_aspect_ratio' ? Math.round(preset[key] * 100) / 100 : preset[key]]),
  );
}

export const cameraPreset = (id) => CAMERA_PRESETS.find((p) => p.id === id) || null;
export const projectorPreset = (id) => PROJECTOR_PRESETS.find((p) => p.id === id) || null;

// What a camera still needs before its view can be drawn (`spec` is its /camera-specs entry, which
// already merges the camera, its lens and their Stockwire products). An empty list = ready.
export function missingCameraSpecs(spec) {
  const missing = [];
  if (!(Number(spec?.sensor_width_mm) > 0)) missing.push('sensor_width_mm');
  if (!(Number(spec?.focal_min_mm) > 0)) missing.push('focal_min_mm');
  return missing;
}

// The same for a projector, from its linked device's attributes.
export function missingProjectorSpecs(attrs) {
  return Number(attrs?.throw_ratio_min) > 0 ? [] : ['throw_ratio_min'];
}
