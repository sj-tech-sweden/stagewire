// An http(s) URL to put in an href, or null. Values that come from data (a device attribute, a
// synced record) could hold a javascript: or data: URL; the CSP blocks those too, this is the
// second line.
export function safeHttpUrl(value) {
  if (typeof value !== 'string' || !value.trim()) return null;
  try {
    const url = new URL(value.trim());
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
}
