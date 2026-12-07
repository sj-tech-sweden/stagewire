import { test, expect } from '@playwright/test';
import Konva from 'konva';
import { GEAR_ELEMENTS, gearIconId } from '../../src/utils/plotObjects';
import { STAGE_PLOT_ICONS, stagePlotIcon } from '../../src/utils/stagePlotIcons';
import {
  OUTLET_PRESET_ID,
  addablePresetsByCategory,
  PRESET_CATEGORIES,
  STAGE_PLOT_PRESETS,
  categoryById,
  guessPresetId,
  presetById,
  presetColor,
  presetsByCategory,
  resolveStagePlotItem,
} from '../../src/utils/stagePlotPresets';

test('the starter catalogue covers every category with a distinct icon', () => {
  expect(STAGE_PLOT_PRESETS.length).toBeGreaterThanOrEqual(20);
  const ids = new Set(STAGE_PLOT_PRESETS.map((p) => p.id));
  expect(ids.size).toBe(STAGE_PLOT_PRESETS.length);
  for (const category of PRESET_CATEGORIES) {
    expect(presetsByCategory(category.id).length).toBeGreaterThan(0);
  }
  for (const p of STAGE_PLOT_PRESETS) {
    expect(p.icon, p.id).toBeTruthy();
    expect(STAGE_PLOT_ICONS[p.id], p.id).toBeTruthy();
    expect(p.w, p.id).toBeGreaterThan(0);
    expect(p.h, p.id).toBeGreaterThan(0);
    expect(presetColor(p)).toMatch(/^#[0-9a-fA-F]{6}$/);
  }
});

test('every icon is one 24x24 currentColor SVG path and unknown ids fall back', () => {
  for (const [id, path] of Object.entries(STAGE_PLOT_ICONS)) {
    expect(path.startsWith('M')).toBe(true);
    // no external references, no hardcoded colours: theming is done by the renderer
    expect(path).not.toMatch(/https?:|#[0-9a-fA-F]{3,6}/);
    // Actually parse it: a malformed path (e.g. "M4 L6 L20 ...") starts with M but renders
    // nothing in Chromium and drops its subpath in Konva. Guard the real renderer, not the shape.
    const segments = new Konva.Path({ data: path }).dataArray;
    expect(segments.length, id).toBeGreaterThanOrEqual(3);
    expect(segments[0].command, id).toBe('M');
    expect(segments.filter((s) => s.command === 'z').length, id).toBeGreaterThan(0);
  }
  expect(stagePlotIcon('not-a-real-preset')).toBe(STAGE_PLOT_ICONS.generic_item);
  expect(categoryById('nope').id).toBe('generic');
});

test('instrument names guess a sensible preset', () => {
  expect(guessPresetId('DXS15')).toBe('pa_speaker');
  expect(guessPresetId('speaker_main')).toBe('pa_speaker');
  expect(guessPresetId('Wireless handheld mic')).toBe('wireless_handheld');
  expect(guessPresetId('Acoustic guitar')).toBe('acoustic_guitar');
  expect(guessPresetId('grand piano')).toBe('grand_piano');
  expect(guessPresetId('Sample pad')).toBe('percussion_pad');
  expect(guessPresetId('SPD-SX')).toBe('percussion_pad');
  expect(guessPresetId('Power drop')).toBe('power_drop');
  expect(guessPresetId('Powered PA speaker')).toBe('pa_speaker');
  expect(guessPresetId('Main L')).toBe('pa_speaker');
  // broad substrings must not hijack unrelated names
  expect(guessPresetId('iPad')).toBe('generic_item');
  expect(guessPresetId('example')).toBe('generic_item');
  expect(guessPresetId('Wireless headamp')).not.toBe('guitar_amp');
  expect(guessPresetId('')).toBe('generic_item');
});

test('a placed item resolves its preset and keeps per-item overrides', () => {
  const node = {
    name: 'Keys L',
    canvas_rotation: 90,
    attributes: {
      preset_id: 'keyboard',
      label: 'Keys L',
      color: '#112233',
      width_cm: 240,
      height_cm: 90,
      scale: 2,
      stack_order: 4,
    },
  };
  const item = resolveStagePlotItem(node);
  expect(item.presetId).toBe('keyboard');
  expect(item.icon).toBe(STAGE_PLOT_ICONS.keyboard);
  expect(item.color).toBe('#112233'); // override wins over the category colour
  expect(item.label).toBe('Keys L');
  expect(item.w).toBe(240);
  expect(item.rotation).toBe(90);
  expect(item.scale).toBe(2);
  expect(item.stackOrder).toBe(4);
  // the catalogue is not mutated by any instance
  expect(presetById('keyboard').w).toBe(120);
});

test('legacy and unknown presets fall back without losing the old colour or label', () => {
  const legacy = {
    name: 'Vox mic',
    attributes: { element_type: 'microphone', label: 'Vox mic' },
  };
  const withLegacyColor = resolveStagePlotItem(legacy, '#AB47BC');
  expect(withLegacyColor.color).toBe('#AB47BC');
  expect(withLegacyColor.stackOrder).toBe(0);
  expect(withLegacyColor.explicit).toBe(false);

  // a legacy speaker guesses a directional PA icon but must NOT gain a front chevron: the PDF has
  // no stored `directional` for it, so canvas and print must stay in agreement
  const legacySpeaker = resolveStagePlotItem(
    { name: 'Main L', attributes: { element_type: 'speaker_main', label: 'Main L' } },
    '#FF7043', // speaker_main's old catalogue colour
  );
  expect(legacySpeaker.presetId).toBe('pa_speaker');
  expect(legacySpeaker.directional).toBe(false);
  expect(legacySpeaker.color).toBe('#FF7043');

  // a legacy element_type outside the old catalogue keeps the domain fill, not a category accent
  const legacyStagebox = resolveStagePlotItem(
    { name: 'Stagebox', attributes: { element_type: 'stagebox' } },
    '#455A64',
  );
  expect(legacyStagebox.color).toBe('#455A64');

  const broken = resolveStagePlotItem({
    name: 'Mystery',
    attributes: { preset_id: 'deleted-preset', element_type: 'amp' },
  });
  expect(broken.icon).toBeTruthy();
  expect(broken.presetId).toBeTruthy();
  expect(presetById('deleted-preset')).toBeNull();
  expect(resolveStagePlotItem(null).presetId).toBe('generic_item');
});

test('the string instruments each have their own icon, and there is one outlet icon for everything', () => {
  const strings = ['electric_guitar', 'acoustic_guitar', 'bass_guitar', 'upright_bass'];
  // the four used to be near-identical blobs: they must at least be four different drawings
  expect(new Set(strings.map((id) => STAGE_PLOT_ICONS[id])).size).toBe(strings.length);

  // the outlet preset, the map marker and the power lists all draw `outlet`; `power_drop` is only the
  // id saved plots already use for it
  expect(OUTLET_PRESET_ID).toBe('power_drop');
  expect(STAGE_PLOT_ICONS.outlet).toBeTruthy();
  expect(stagePlotIcon('power_drop')).toBe(stagePlotIcon('outlet'));
  expect(presetById(OUTLET_PRESET_ID)?.icon).toBe(stagePlotIcon('outlet'));
});

test('every gear type draws with an icon of its own, and the gear dropdown owns them', () => {
  const withIcon = GEAR_ELEMENTS.filter((g) => g.iconId);
  // each microphone, speaker, stage I/O and rack kind has an icon, and no two share one
  for (const g of withIcon) expect(STAGE_PLOT_ICONS[g.iconId], g.type).toBeTruthy();
  expect(new Set(withIcon.map((g) => g.iconId)).size).toBe(withIcon.length);
  for (const type of [
    'mic_condenser', 'mic_lavalier', 'mic_boundary', 'mic_clip',
    'speaker_side', 'speaker_column', 'stagebox', 'stagebox_digital', 'split',
    'iem_transmitter', 'amp_rack', 'power_distro', 'network_switch',
  ]) {
    expect(GEAR_ELEMENTS.some((g) => g.type === type), type).toBe(true);
  }
  // kinds sharing the generic `other` device type must not adopt an unrelated free device
  for (const g of GEAR_ELEMENTS.filter((g) => g.deviceType === 'other')) expect(g.reuse, g.type).toBe(false);

  // the plan draws a gear element with its own icon, not one guessed from its name
  const node = (element_type: string, name = 'Anything') => ({ name, attributes: { element_type } });
  expect(resolveStagePlotItem(node('mic_condenser')).icon).toBe(STAGE_PLOT_ICONS.mic_condenser);
  expect(resolveStagePlotItem(node('speaker_sub', 'Main L')).icon).toBe(STAGE_PLOT_ICONS.speaker_sub);
  expect(gearIconId('monitor')).toBe('speaker_wedge');
  expect(gearIconId('performer')).toBeUndefined();

  // "Add object" no longer repeats what the gear dropdown places, but those presets still resolve
  const offered = PRESET_CATEGORIES.flatMap((c) => addablePresetsByCategory(c.id).map((p) => p.id));
  for (const id of ['vocal_mic_stand', 'wireless_handheld', 'floor_wedge', 'iem_station', 'stagebox_drop', 'pa_speaker']) {
    expect(offered, id).not.toContain(id);
    expect(presetById(id), id).toBeTruthy();
  }
  expect(offered).toContain('drum_kit');
  expect(offered).toContain(OUTLET_PRESET_ID);
});
