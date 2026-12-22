import { test, expect } from '@playwright/test';
import { applyJobListEvent } from '../../src/utils/jobList';

// #381: the live job list. A new job goes on top (if it is a hit of the search), an edit only
// changes a row already shown, a delete lowers the count even for a job not loaded yet.
const job = (id: string, title: string) => ({ id, title, venue_name: '', stockwire_job_id: null });

test('job list events: create, edit and delete keep rows and count right', () => {
  const list = { jobs: [job('a', 'Tour'), job('b', 'Club')], total: 120, search: '' };
  applyJobListEvent(list, { type: 'job.create', payload: job('n', 'New') });
  expect(list.jobs.map((j) => j.id)).toEqual(['n', 'a', 'b']);
  expect(list.total).toBe(121);
  // the same job again (a copy announced twice) is not added twice
  applyJobListEvent(list, { type: 'job.create', payload: job('n', 'New') });
  expect(list.total).toBe(121);
  // an edit of an older job that is not loaded does not jump to the top
  applyJobListEvent(list, { type: 'job.upsert', payload: job('old', 'Renamed') });
  expect(list.jobs.map((j) => j.id)).toEqual(['n', 'a', 'b']);
  expect(list.total).toBe(121);
  applyJobListEvent(list, { type: 'job.upsert', payload: job('a', 'Tour 2') });
  expect(list.jobs[1].title).toBe('Tour 2');
  // deleting a loaded job, then one further down the server's pages
  applyJobListEvent(list, { type: 'job.delete', payload: job('b', 'Club') });
  applyJobListEvent(list, { type: 'job.delete', payload: job('far', 'Far away') });
  expect(list.jobs.map((j) => j.id)).toEqual(['n', 'a']);
  expect(list.total).toBe(119);
});

test('job list events follow the search', () => {
  const list = { jobs: [job('a', 'Tour')], total: 1, search: 'tour' };
  applyJobListEvent(list, { type: 'job.create', payload: job('c', 'Club night') });
  applyJobListEvent(list, { type: 'job.delete', payload: job('d', 'Club day') });
  expect(list).toEqual({ jobs: [job('a', 'Tour')], total: 1, search: 'tour' });
  applyJobListEvent(list, { type: 'job.create', payload: job('t', 'Tour copy') });
  expect(list.total).toBe(2);
});
