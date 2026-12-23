import { test, expect } from '@playwright/test';
import { safeHttpUrl } from '../../src/utils/safeUrl';

test('only http and https links get through', () => {
  expect(safeHttpUrl('https://netbox.example/dcim/devices/7/')).toBe('https://netbox.example/dcim/devices/7/');
  expect(safeHttpUrl('http://10.0.0.5')).toBe('http://10.0.0.5/');
  expect(safeHttpUrl('javascript:alert(1)')).toBeNull();
  expect(safeHttpUrl('data:text/html,hi')).toBeNull();
  expect(safeHttpUrl('not a url')).toBeNull();
  expect(safeHttpUrl(null)).toBeNull();
});
