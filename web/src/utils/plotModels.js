// Which built-in 3D model an item on the plan is drawn with when it has no Stockwire product with a
// model. The package has the list (@sj-tech-sweden/3d-models/items), by the plan's own types and preset
// ids, so a new version of it can give more items a model without a change here. This only finds out
// what kind of thing an item is. What the package has no model for stays a box.
import { modelOfItem } from '@sj-tech-sweden/3d-models/items';
import { gearPresetForDevice } from './plotObjects';
import { guessPresetId, presetById } from './stagePlotPresets';
import { isPlotElement } from './workspace/core';

// People are drawn as figures, and a projection screen is the flat picture that a projector's image
// has to fit, whatever the package says.
const OWN_DRAWING = new Set(['performer', 'choir', 'screen']);

// The model for an item, as { base, turn, hangs? }, or null for a box. Most specific first: the look
// picked by hand, the item's type, and then the same guess from its name that gives it its icon on
// the plan.
export function plotModelFor(device) {
  const attrs = device?.attributes || {};
  if (!isPlotElement(device || {})) {
    return modelOfItem(gearPresetForDevice(device)?.type) || modelOfItem(device?.kind);
  }
  if (OWN_DRAWING.has(attrs.element_type)) return null;
  if (presetById(attrs.preset_id)) return modelOfItem(attrs.preset_id);
  return modelOfItem(attrs.element_type) || modelOfItem(guessPresetId([device.name, attrs.label].filter(Boolean).join(' ')));
}
