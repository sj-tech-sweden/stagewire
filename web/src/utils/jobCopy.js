// Start a new job from an earlier one (#381): the parts the copy dialog offers, and the request it
// sends to POST /jobs/{id}/copy (api/app/domains/audio/job_copy.py). Pinned by
// e2e/unit/jobCopy.spec.ts.

// In the order the dialog lists them; all are on by default.
export const COPY_PARTS = ['sound', 'plot', 'lights', 'video', 'power', 'micplan', 'notes', 'displays'];

// The dialog's form -> the request body. `intoJobId` fills that (Stockwire-linked, untouched) job
// instead: it keeps its own title, dates and venue, so only the parts are sent.
export function copyPayload(form, intoJobId = null) {
  // the mic plan belongs to a channel list: without sound there is nothing for it to hang on
  const parts = COPY_PARTS.filter((p) => form.parts.includes(p) && (p !== 'micplan' || form.parts.includes('sound')));
  if (intoJobId) return { into_job_id: intoJobId, parts };
  const body = {
    title: String(form.title || '').trim(),
    event_date: form.event_date || null,
    parts,
    keep_venue: form.venueMode === 'keep',
  };
  if (form.venueMode === 'other') body.venue_id = form.venue_id;
  return body;
}
