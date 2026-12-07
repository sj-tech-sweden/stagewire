import { test, expect } from '@playwright/test';
import {
  BUILTIN_SHURE_RECEIVER_PRESETS,
  shurePresetKey,
  shurePresetOptions,
  applyShurePreset,
  receiverFromStockwireProduct,
} from '../../src/utils/shureReceiverPresets';

// Phase 2 (issue #198): built-in + user-added receiver presets and the Stockwire
// prefill mapping are pure functions, so they are pinned here without a browser.

const form = {
  name: 'Vox rack',
  model: '',
  ip: '192.168.10.50',
  rf_band: '',
  channel_count: 2,
  dante: false,
  encryption: false,
};

test('built-in presets are offered and a duplicate custom row is suppressed', () => {
  const options = shurePresetOptions([
    { id: 'db-1', model: 'ULXD4Q', rf_band: 'G50', channel_count: 4, dante: false, encryption: false },
    { id: 'db-2', model: 'MY-RX', rf_band: 'X1', channel_count: 8, dante: true, encryption: true },
  ]);
  expect(options.length).toBe(BUILTIN_SHURE_RECEIVER_PRESETS.length + 1);
  expect(options.filter((o) => shurePresetKey(o) === 'ulxd4q|g50')).toHaveLength(1);
  expect(options.find((o) => o.id === 'db-2').label).toContain('8 ch');
  expect(options.find((o) => o.id === 'db-1')).toBeUndefined(); // built-in won
});

test('applying a preset fills only model/band/count/flags', () => {
  const preset = { model: 'AD4Q', rf_band: 'G57', channel_count: 4, dante: true, encryption: false };
  const next = applyShurePreset(form, preset);
  expect(next.model).toBe('AD4Q');
  expect(next.rf_band).toBe('G57');
  expect(next.channel_count).toBe(4);
  expect(next.dante).toBe(true);
  // Untouched operator edits survive.
  expect(next.name).toBe('Vox rack');
  expect(next.ip).toBe('192.168.10.50');
});

test('a Stockwire product with the canonical shure_receiver spec prefills the form', () => {
  const product = {
    id: 4711,
    name: 'Shure ULXD4Q G50 rack',
    specs: {
      shure_receiver: {
        model: 'ULXD4Q',
        rf_band: 'G50',
        channel_count: 4,
        dante: true,
        encryption: false,
      },
    },
  };
  const next = receiverFromStockwireProduct(product, form);
  expect(next.name).toBe('Shure ULXD4Q G50 rack');
  expect(next.model).toBe('ULXD4Q');
  expect(next.rf_band).toBe('G50');
  expect(next.channel_count).toBe(4);
  expect(next.dante).toBe(true);
  expect(next.ip).toBe('192.168.10.50');
  expect(next.stockwire_product_id).toBe('4711');
  expect(next.stockwire_product_name).toBe('Shure ULXD4Q G50 rack');
});

test('flat shure_* spec keys are a tolerant fallback and missing values stay put', () => {
  const product = {
    id: 'A-9',
    name: 'QLXD4',
    specs: { shure_model: 'QLXD4', shure_rf_band: 'H50' },
  };
  const next = receiverFromStockwireProduct(product, form);
  expect(next.model).toBe('QLXD4');
  expect(next.rf_band).toBe('H50');
  expect(next.channel_count).toBe(2); // form default kept
  expect(next.stockwire_product_id).toBe('A-9');
});

test('a product without wireless specs only supplies name and provenance', () => {
  const product = { id: 5, name: 'Generic rack', specs: {} };
  const next = receiverFromStockwireProduct(product, { ...form, model: 'ULXD4' });
  expect(next.model).toBe('ULXD4');
  expect(next.rf_band).toBe('');
  expect(next.name).toBe('Generic rack');
  expect(next.stockwire_product_id).toBe('5');
});
