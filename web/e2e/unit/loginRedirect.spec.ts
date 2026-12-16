import { test, expect } from '@playwright/test';
import { safeRedirect } from '../../src/utils/loginRedirect';

test('safeRedirect follows only paths inside the app, never another site or an auth page', () => {
  expect(safeRedirect('/jobs/42?tab=plot')).toBe('/jobs/42?tab=plot');
  expect(safeRedirect('/#/jobs/42')).toBe('/jobs/42'); // old hash-mode links
  for (const bad of [
    '',
    null,
    undefined,
    'https://evil.example',
    '//evil.example/x',
    '/\\evil.example',
    'jobs/42',
    '/login',
    '/login?reason=expired',
    '/setup',
  ]) {
    expect(safeRedirect(bad as string)).toBeNull();
  }
  expect(safeRedirect('/loginhelp')).toBe('/loginhelp');
});
