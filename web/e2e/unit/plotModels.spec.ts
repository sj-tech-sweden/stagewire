import { test, expect } from '@playwright/test';
import { BASE_MODELS } from '@sj-tech-sweden/3d-models';
import { plotModelFor } from '../../src/utils/plotModels';
import { GEAR_ELEMENTS, OBJECT_TYPES } from '../../src/utils/plotObjects';
import { STAGE_PLOT_PRESETS } from '../../src/utils/stagePlotPresets';

// Which model an item on the plan gets in the 3D view when Stockwire has none for it.
const item = (attributes: Record<string, unknown>, name = '') => ({ kind: 'plot_element', name, attributes });

test('everything the plan offers is a model that exists, or a box on purpose', () => {
  const types = [...OBJECT_TYPES, ...GEAR_ELEMENTS].map((o) => o.type);
  const boxes = types.filter((type) => !plotModelFor(item({ element_type: type })));
  expect(boxes).toEqual(['performer', 'choir', 'instrument', 'screen', 'custom', 'multicore']);
  const presets = STAGE_PLOT_PRESETS.map((p) => p.id);
  const plain = presets.filter((id) => !plotModelFor(item({ element_type: id, preset_id: id })));
  expect(plain).toEqual(['percussion_pad', 'power_drop', 'generic_item']);

  const looks = [
    ...types.map((element_type) => ({ element_type })),
    ...presets.map((id) => ({ element_type: id, preset_id: id })),
  ].map((attrs) => ({ attrs, model: plotModelFor(item(attrs)) }));
  for (const { model } of looks.filter((l) => l.model)) expect(BASE_MODELS).toContain(model.base);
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
