/** What a video device does, as its utility reported it. */
export function deviceStatus(payload) {
  return payload?.transport || payload?.stream_status || '—';
}

/** Time left to record, such as "1 h 30 min", or an empty string when the device did not say. */
export function recordingTimeLeft(payload) {
  const seconds = payload?.remaining_seconds;
  if (!Number.isFinite(seconds)) return '';
  const minutes = Math.floor(seconds / 60);
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}
