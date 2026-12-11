import { apiErrorText } from './errors';
import { isRevisionConflict } from './graph';

// The last line of defence for errors no caller handled: a failed save in a click handler, a
// rejected promise nobody awaited. Before this they vanished into the console and the user saw
// nothing happen. Handled errors never reach here, so a specific message from the code that knows
// what went wrong is always preferred; this only says *something* failed.
//
// Returns the text to show, or null for errors the user must not see a toast for:
// - a cancelled request (navigation away, a superseded search);
// - 401: the api interceptor refreshes the session or sends the user to the login page;
// - a revision conflict: the graph store opens the conflict dialog for it;
// - a browser-internal ResizeObserver notice, which is harmless and very chatty.
export function globalErrorMessage(err, fallback) {
  if (!err) return null;
  const name = err.name || '';
  if (name === 'CanceledError' || name === 'AbortError' || err.code === 'ERR_CANCELED') return null;
  if (err.response?.status === 401) return null;
  if (isRevisionConflict(err)) return null;
  const text = String(err.message || err);
  if (/ResizeObserver loop/.test(text)) return null;
  // an API answer carries the server's own reason; anything else is a bug, so say it generically
  if (err.response || err.isAxiosError) return apiErrorText(err, fallback);
  return fallback;
}

// The same failure often surfaces several times in a row (a watcher retrying, several components
// reloading); one toast is enough. Returns false for a repeat of the last message within `windowMs`.
export function makeRepeatFilter(windowMs = 4000, now = () => Date.now()) {
  let last = '';
  let at = -Infinity;
  return (message) => {
    const t = now();
    if (message === last && t - at < windowMs) return false;
    last = message;
    at = t;
    return true;
  };
}
