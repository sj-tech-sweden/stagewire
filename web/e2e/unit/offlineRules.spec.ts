import { test, expect } from '@playwright/test';
import {
  KEEP_RECENT,
  formatSavedAt,
  isJobItself,
  isKeptRequest,
  isNearDate,
  jobIdOfPath,
  jobsToKeep,
  keepReason,
  requestKey,
  warmPaths,
} from '../../src/utils/offline/rules';

// Offline show-day reading (issue #380): which requests and jobs the device keeps a copy of.
const JOB = '0b0c6a8e-6a55-4d39-9d43-2a6f1d5f4c11';
const NOW = new Date(2026, 11, 22, 12, 0).getTime(); // 22 Dec 2026, local noon

test('a request has one key whether its query is in the URL or in params, in any order', () => {
  expect(requestKey('/jobs/x/mic-plan', { token: 'a b', z: 1 })).toBe('/jobs/x/mic-plan?token=a%20b&z=1');
  expect(requestKey('/jobs/x/mic-plan?z=1', { token: 'a b' })).toBe('/jobs/x/mic-plan?token=a%20b&z=1');
  expect(requestKey('/jobs?limit=200&newest_first=true')).toBe('/jobs?limit=200&newest_first=true');
  expect(requestKey('/jobs', { search: undefined, newest_first: true })).toBe('/jobs?newest_first=true');
  expect(requestKey('/a')).toBe('/a');
});

test('the job of a page or API path', () => {
  expect(jobIdOfPath(`/jobs/${JOB}`)).toBe(JOB);
  expect(jobIdOfPath(`/jobs/${JOB.toUpperCase()}/view?token=x`)).toBe(JOB);
  expect(jobIdOfPath(`/jobs/${JOB}/channel-lists/abc/console`)).toBe(JOB);
  expect(jobIdOfPath('/jobs')).toBeNull();
  expect(jobIdOfPath('/venues/x')).toBeNull();
  expect(isJobItself(`/jobs/${JOB}`)).toBe(true);
  expect(isJobItself(`/jobs/${JOB}/graph`)).toBe(false);
});

test('sign-in plumbing, the server job list, outside systems and downloads are never kept', () => {
  expect(isKeptRequest('/auth/me')).toBe(true);
  expect(isKeptRequest('/auth/sso/providers')).toBe(false);
  expect(isKeptRequest('/jobs?newest_first=true')).toBe(false);
  expect(isKeptRequest('/stockwire/products/1/device-specs')).toBe(false);
  expect(isKeptRequest('/netbox/devices')).toBe(false);
  expect(isKeptRequest(`/jobs/${JOB}/history?limit=100`)).toBe(false);
  expect(isKeptRequest(`/jobs/${JOB}/graph/lists/x/export`)).toBe(false);
  expect(isKeptRequest(`/jobs/${JOB}/graph`)).toBe(true);
});

test('jobs within 10 days of their date, the last 5 opened and pinned ones are kept', () => {
  expect(isNearDate('2026-12-12', NOW)).toBe(true); // 10 days before
  expect(isNearDate('2027-01-01T20:00:00', NOW)).toBe(true); // 10 days after, with a time
  expect(isNearDate('2026-12-11', NOW)).toBe(false);
  expect(isNearDate('2027-01-02', NOW)).toBe(false);
  expect(isNearDate(null, NOW)).toBe(false);

  const old = (n: number, extra = {}) => ({ jobId: `old${n}`, eventDate: '2026-01-01', openedAt: n, pinned: false, ...extra });
  const jobs = [
    ...Array.from({ length: 8 }, (_, i) => old(i)),
    { jobId: 'soon', eventDate: '2026-12-28', openedAt: 0, pinned: false },
    old(-1, { jobId: 'pinned', pinned: true }),
  ];
  const keep = jobsToKeep(jobs, NOW);
  expect([...keep].sort()).toEqual(['old3', 'old4', 'old5', 'old6', 'old7', 'pinned', 'soon'].sort());
  expect(KEEP_RECENT).toBe(5);
  expect(keepReason(jobs[9], NOW)).toBe('pinned');
  expect(keepReason(jobs[8], NOW)).toBe('date');
  expect(keepReason(jobs[7], NOW)).toBe('recent');
});

test('the background fetch covers the read screens of each list, and the venue when there is one', () => {
  const paths = warmPaths({ id: JOB, venue_id: 'v1' }, [{ id: 'l1' }]);
  expect(paths[0]).toBe(`/jobs/${JOB}`);
  for (const p of [
    `/jobs/${JOB}/graph`,
    `/jobs/${JOB}/channel-lists`,
    `/jobs/${JOB}/channel-lists/l1/console`,
    `/jobs/${JOB}/channel-lists/l1/soft-patch`,
    `/jobs/${JOB}/mic-plan/l1`,
    '/venues/v1/power-outlets',
  ]) {
    expect(paths).toContain(p);
  }
  expect(warmPaths({ id: JOB }, []).some((p) => p.startsWith('/venues/'))).toBe(false);
});

test('the copy time reads as a time today and with the date otherwise', () => {
  expect(formatSavedAt(new Date(2026, 11, 22, 14, 32).getTime(), 'sv', NOW)).toBe('14:32');
  expect(formatSavedAt(new Date(2026, 11, 21, 9, 5).getTime(), 'sv', NOW)).toMatch(/21 dec\.? 09:05/);
  expect(formatSavedAt(new Date(2026, 11, 22, 19, 5).getTime(), 'en', NOW)).toBe('19:05');
  expect(formatSavedAt(null, 'en', NOW)).toBe('');
});
