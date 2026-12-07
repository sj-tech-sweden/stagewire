import { test, expect } from '@playwright/test';
import {
  SPEAKER_TARGET_TYPES,
  isSpeakerLike,
  suggestSpeakerType,
} from '../../src/utils/speakerClassify';

// A Stockwire catalog import carries a product id; that is what qualifies a name-based guess.
const device = (over = {}) => ({
  kind: 'Speakers',
  name: '',
  attributes: {},
  stockwire_product_id: '9001',
  ...over,
});

test('a Stockwire "Speakers" DXS15 is recognised and guessed as a sub', () => {
  const dxs15 = device({ name: 'DXS15', stockwire_product_name: 'DXS15' });
  expect(isSpeakerLike(dxs15)).toBe(true);
  expect(suggestSpeakerType(dxs15)).toBe('speaker_sub');
});

test('a plain cabinet in the Speakers category is a main, and delay fills are delays', () => {
  expect(suggestSpeakerType(device({ name: 'L-Acoustics KARA' }))).toBe('speaker_main');
  expect(suggestSpeakerType(device({ name: 'Front fill X8' }))).toBe('speaker_delay');
  expect(suggestSpeakerType(device({ name: 'Subwoofer stack' }))).toBe('speaker_sub');
  expect(suggestSpeakerType(device({ name: 'Side fill wedge' }))).toBe('speaker_side');
  expect(suggestSpeakerType(device({ name: 'Column array' }))).toBe('speaker_column');
});

test('a monitor or a plot element is not offered for conversion', () => {
  expect(isSpeakerLike(device({ kind: 'plot_element', name: 'speaker_sub' }))).toBe(false);
  expect(isSpeakerLike(device({ kind: 'channel', name: 'Ch 1' }))).toBe(false);
  expect(isSpeakerLike(device({ kind: 'Subwoofer' }))).toBe(true);
  // a cable with "speaker" in its name is not a cabinet unless it is catalog gear
  expect(isSpeakerLike(device({ kind: 'Cables', name: 'Speaker cable', stockwire_product_id: null }))).toBe(false);
  expect(isSpeakerLike(device({ kind: 'Speakers', name: 'Anything' }))).toBe(true);
});

test('every convert target is a type the acoustic model counts as an emitter', () => {
  expect(SPEAKER_TARGET_TYPES).toEqual([
    'speaker_main',
    'speaker_sub',
    'speaker_delay',
    'speaker_side',
    'speaker_column',
  ]);
});
