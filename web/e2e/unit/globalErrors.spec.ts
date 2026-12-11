import { test, expect } from '@playwright/test';
import { globalErrorMessage, makeRepeatFilter } from '../../src/utils/globalErrors';

const FALLBACK = 'Something went wrong';

test('an unhandled API error shows the server reason, a bug a generic message', () => {
  const apiErr = { isAxiosError: true, message: 'Request failed', response: { status: 400, data: { detail: 'Port is taken' } } };
  expect(globalErrorMessage(apiErr, FALLBACK)).toBe('Port is taken');
  // offline: no response, but still an API call; its own message beats a dump
  expect(globalErrorMessage({ isAxiosError: true, message: 'Network Error' }, FALLBACK)).toBe('Network Error');
  // a plain bug in our own code is not shown as its raw text
  expect(globalErrorMessage(new TypeError("Cannot read properties of undefined (reading 'id')"), FALLBACK)).toBe(FALLBACK);
});

test('errors the user must not get a toast for are left alone', () => {
  expect(globalErrorMessage(null, FALLBACK)).toBeNull();
  expect(globalErrorMessage({ name: 'CanceledError', message: 'canceled' }, FALLBACK)).toBeNull();
  expect(globalErrorMessage({ name: 'AbortError', message: 'aborted' }, FALLBACK)).toBeNull();
  // the api interceptor deals with an expired session
  expect(globalErrorMessage({ isAxiosError: true, response: { status: 401, data: {} } }, FALLBACK)).toBeNull();
  // the conflict dialog deals with a co-editor's change
  const conflict = { response: { status: 409, data: { detail: { code: 'revision_conflict', current: {} } } } };
  expect(globalErrorMessage(conflict, FALLBACK)).toBeNull();
  expect(globalErrorMessage(new Error('ResizeObserver loop completed with undelivered notifications.'), FALLBACK)).toBeNull();
});

test('the same message in quick succession is shown once', () => {
  let clock = 0;
  const fresh = makeRepeatFilter(4000, () => clock);
  expect(fresh('Port is taken')).toBe(true);
  clock = 1000;
  expect(fresh('Port is taken')).toBe(false);
  expect(fresh('Something else')).toBe(true);
  clock = 2000;
  expect(fresh('Port is taken')).toBe(true); // a different one came in between
  clock = 7000;
  expect(fresh('Port is taken')).toBe(true); // long enough later
});
