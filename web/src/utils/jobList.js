// The live job list (#381): a job made, copied, renamed or deleted by anyone shows up without a
// reload. The server sends these on the company-wide room (/ws/instance):
// - `job.create`: a new job (made or copied). The list is newest first, so it goes on top.
// - `job.upsert`: an edit. Only a row already shown changes; an older job that is not loaded stays
//   where the server's paging puts it, and is not counted again.
// - `job.delete`: the whole job, so one not loaded yet still lowers the count of hits.

// The server's search (title, venue, Stockwire id), for a job that arrives live.
export function matchesSearch(job, search) {
  const q = String(search || '').trim().toLowerCase();
  if (!q) return true;
  return [job.title, job.venue_name, job.stockwire_job_id].some((v) => String(v || '').toLowerCase().includes(q));
}

// list: { jobs, total, search } (the jobs store), changed in place
export function applyJobListEvent(list, event) {
  const job = event?.payload;
  if (!job?.id) return;
  const index = list.jobs.findIndex((j) => j.id === job.id);
  if (event.type === 'job.create') {
    if (index < 0 && matchesSearch(job, list.search)) {
      list.jobs.unshift(job);
      list.total += 1;
    }
  } else if (event.type === 'job.upsert') {
    if (index >= 0) list.jobs.splice(index, 1, job);
  } else if (event.type === 'job.delete') {
    if (index >= 0) list.jobs.splice(index, 1);
    if (index >= 0 || matchesSearch(job, list.search)) list.total = Math.max(0, list.total - 1);
  }
}
