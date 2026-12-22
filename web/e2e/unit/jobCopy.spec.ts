import { test, expect } from '@playwright/test';
import { COPY_PARTS, copyPayload } from '../../src/utils/jobCopy';

// #381: what the copy dialog sends.
test('a new job keeps the venue by default and sends every part', () => {
  const form = { title: '  Tour 2027 ', event_date: '', venueMode: 'keep', venue_id: null, parts: [...COPY_PARTS] };
  expect(copyPayload(form)).toEqual({ title: 'Tour 2027', event_date: null, parts: COPY_PARTS, keep_venue: true });
});

test('another venue is sent with its id, no venue without one', () => {
  const base = { title: 'X', event_date: '2027-01-02 18:00', parts: ['sound'] };
  expect(copyPayload({ ...base, venueMode: 'other', venue_id: 'v1' })).toMatchObject({ keep_venue: false, venue_id: 'v1' });
  const none = copyPayload({ ...base, venueMode: 'none', venue_id: 'v1' });
  expect(none.keep_venue).toBe(false);
  expect(none).not.toHaveProperty('venue_id');
});

test('the mic plan needs sound, and filling a job sends only the parts', () => {
  const form = { title: 'X', venueMode: 'keep', parts: ['micplan', 'plot'] };
  expect(copyPayload(form).parts).toEqual(['plot']);
  expect(copyPayload({ ...form, parts: ['plot', 'sound', 'micplan'] }, 'j1')).toEqual({
    into_job_id: 'j1',
    parts: ['sound', 'plot', 'micplan'],
  });
});
