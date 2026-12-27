import { test, expect } from '@playwright/test';
import { ITEM_KINDS } from '@sj-tech-sweden/3d-models/items';
import { ownModelColour, paintedModel, plotModelFor } from '../../src/utils/plotModels';
import { GEAR_ELEMENTS, OBJECT_TYPES } from '../../src/utils/plotObjects';
import { STAGE_PLOT_PRESETS } from '../../src/utils/stagePlotPresets';

// Which model an item on the plan gets in the 3D view when Stockwire has none for it.
const item = (attributes: Record<string, unknown>, name = '') => ({ kind: 'plot_element', name, attributes });

test('the plan and the package mean the same things', () => {
  // the package lists its models by the plan's types and preset ids. Which of them have a model is up
  // to the package, so a new version of it can't fail here; a kind that the plan doesn't have is a typo
  const types = [...OBJECT_TYPES, ...GEAR_ELEMENTS].map((o) => o.type);
  const known = new Set([...types, ...STAGE_PLOT_PRESETS.map((p) => p.id), 'speaker']); // speaker: a device's kind
  expect(ITEM_KINDS.filter((kind) => !known.has(kind))).toEqual([]);
  expect(plotModelFor(item({ element_type: 'table' }))?.base).toBe('table');
  expect(plotModelFor(item({ element_type: 'drum_kit', preset_id: 'drum_kit' }))).toMatchObject({ base: 'drum_kit', turn: 180 });
  for (const element_type of ['performer', 'choir', 'screen', 'custom']) expect(plotModelFor(item({ element_type }))).toBeNull();
});

test('the look is the one the plan shows', () => {
  // the look picked by hand beats the type; a guess from the name is only for what has no type of its own
  expect(plotModelFor(item({ element_type: 'speaker_main', preset_id: 'floor_wedge' }))?.base).toBe('stage_monitor');
  expect(plotModelFor(item({ element_type: 'custom', preset_id: 'generic_item' }, 'Drum kit'))).toBeNull();
  expect(plotModelFor(item({ element_type: 'instrument', label: 'Flygel' }))?.base).toBe('grand_piano');
  expect(plotModelFor(item({ element_type: 'performer', label: 'Drums' }))).toBeNull();
  // devices, by their kind, their name or the look picked for them
  const device = (kind: string, name = '', attributes = {}) => plotModelFor({ kind, name, domain: 'audio', attributes })?.base;
  expect(device('digital_stagebox')).toBe('stage_box');
  expect(device('speaker', 'Sub')).toBe('subwoofer');
  expect(device('speaker', 'Left')).toBe('speaker');
  expect(device('other', 'Rack', { gear_type: 'amp_rack' })).toBe('rack_case');
  expect(device('other', 'Something')).toBeUndefined();
  expect(plotModelFor(null)).toBeNull();
});

test('a colour picked for an item beats its product, and only cloth and lacquer have one', () => {
  const drums = item({ element_type: 'drum_kit', preset_id: 'drum_kit' });
  const own = ownModelColour(drums);
  expect(own).toMatch(/^#[0-9a-f]{6}$/);
  expect(ownModelColour(item({ element_type: 'speaker_main' }))).toBeNull();
  expect(ownModelColour(drums, { base: 'sofa', paint: '#7a2633' })).toBe('#7a2633');
  expect(ownModelColour(drums, { base: null, file_id: 3 })).toBeNull();
  const picked = item({ element_type: 'drum_kit', model_color: '#1f4f7a' });
  expect(paintedModel({ base: 'sofa', paint: '#7a2633' }, picked)).toEqual({ base: 'sofa', paint: '#1f4f7a' });
  expect(paintedModel({ base: 'sofa', paint: '#7a2633' }, drums)).toEqual({ base: 'sofa', paint: '#7a2633' });
  expect(paintedModel(null, picked)).toBeNull();
});
