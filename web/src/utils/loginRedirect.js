// Where to go after signing in. The router guard and the expired-session handler send the user to
// /login?redirect=<the page they were on>; this checks that value before it is followed.
//
// Only a path inside this app is accepted: it must start with one "/" (not "//host" or "/\host",
// which browsers treat as another site), so a crafted link cannot bounce a fresh login to a
// look-alike site. Auth pages are refused so a login cannot loop back to itself. Older links
// carried hash-mode paths ("/#/jobs/1"); the router runs in history mode, so the "#" is dropped.
export function safeRedirect(raw) {
  if (typeof raw !== 'string' || !raw) return null
  let path = raw.startsWith('/#/') ? raw.slice(2) : raw
  if (!path.startsWith('/') || path.startsWith('//') || path.startsWith('/\\')) return null
  if (/^\/(login|setup)(?:[/?#]|$)/.test(path)) return null
  return path
}
