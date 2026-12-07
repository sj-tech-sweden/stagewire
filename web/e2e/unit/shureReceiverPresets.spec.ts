import { test, expect } from '@playwright/test';
import {
  BUILTIN_SHURE_RECEIVER_MODELS,
  BUILTIN_SHURE_RF_BANDS,
  shureModelOptions,
  shureBandOptions,
  applyShureModel,
  applyShureBand,
  receiverFromStockwireProduct,
} from '../../src/utils/shureReceiverPresets';

// Two SEPARATE built-in catalogs: models (channel count + flags) and RF bands (just the code).

const form = {
  name: 'Vox rack',
  model: '',
  ip: '192.168.10.50',
  rf_band: '',
  channel_count: 2,
  dante: false,
  encryption: false,
};

test('the SLX-D and SLX-D+ 1/2/4-channel models are built in', () => {
  const byModel = Object.fromEntries(
    BUILTIN_SHURE_RECEIVER_MODELS.map((m) => [m.model, m.channel_count]),
  );
  expect(byModel.SLXD4).toBe(1);
  expect(byModel.SLXD4D).toBe(2); // 2-channel SLX-D, no SLX-D quad
  expect(byModel['SLXD4+']).toBe(1);
  expect(byModel['SLXD4D+']).toBe(2);
  expect(byModel['SLXD4Q+']).toBe(4); // four inputs: SLX-D+ only
  expect(byModel.SLXD4Q).toBeUndefined();
  // Existing families are still offered.
  expect(byModel.ULXD4).toBe(1);
  expect(byModel.ULXD4Q).toBe(4);
  expect(byModel.AD4Q).toBe(4);
});

test('common RF bands are offered and custom rows are deduped against built-ins', () => {
  const codes = BUILTIN_SHURE_RF_BANDS.map((b) => b.code);
  expect(codes).toContain('G50');
  expect(codes).toContain('G57');
  expect(codes).toContain('G59');
  const options = shureBandOptions([
    { id: 'db-1', code: 'g50' }, // duplicate of a built-in (case-insensitive)
    { id: 'db-2', code: 'Z9' },
  ]);
  expect(options.filter((o) => o.code.toLowerCase() === 'g50')).toHaveLength(1);
  expect(options.find((o) => o.id === 'db-2').code).toBe('Z9');

  const models = shureModelOptions([
    { id: 'db-3', model: 'ulxd4q', channel_count: 4, dante: false, encryption: false },
    { id: 'db-4', model: 'MY-RX', channel_count: 8, dante: true, encryption: true },
  ]);
  expect(models.filter((o) => o.model.toLowerCase() === 'ulxd4q')).toHaveLength(1);
  expect(models.find((o) => o.id === 'db-4').label).toBe('MY-RX');
});

test('a model preset fills model/channel count/flags but never the RF band', () => {
  const next = applyShureModel(form, {
    model: 'SLXD4Q+',
    channel_count: 4,
    dante: true,
    encryption: false,
  });
  expect(next.model).toBe('SLXD4Q+');
  expect(next.channel_count).toBe(4);
  expect(next.dante).toBe(true);
  expect(next.rf_band).toBe(''); // untouched: the band picker owns it
  expect(next.name).toBe('Vox rack');
  expect(next.ip).toBe('192.168.10.50');
});

test('a band preset fills only the RF band', () => {
  const next = applyShureBand({ ...form, model: 'ULXD4Q', channel_count: 4 }, { code: 'G57' });
  expect(next.rf_band).toBe('G57');
  expect(next.model).toBe('ULXD4Q');
  expect(next.channel_count).toBe(4);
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
  expect(next.channel_count).toBe(2);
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
