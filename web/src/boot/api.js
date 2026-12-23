import axios from 'axios'
import { getApiBaseUrl } from '../utils/runtime-config'
import { useAuthStore } from '../stores/auth'
import { isShareViewLocation } from '../utils/shareView'
import { attachOfflineCache } from '../utils/offline/cache'
import { i18n } from '../i18n'

const baseURL = getApiBaseUrl() + '/api/v1'

// withCredentials: the API usually sits on another origin than the app, and a browser ignores the
// refresh cookie a cross-origin response sets (sign-in, setup, SSO exchange) and leaves it off a
// cross-origin request (refresh, sign-out) unless credentials are on. Without it the cookie was
// never stored, so every expired access token meant signing in again. The cookie is scoped to
// /api/v1/auth, and every other route authenticates by bearer token only.
const api = axios.create({
  baseURL,
  headers: { Accept: 'application/json' },
  withCredentials: true,
})

let isRefreshing = false
let refreshPromise = null
let proactiveRefreshTimer = null

// Refresh the access token this many seconds before it actually expires, so a
// request is never sent with a token the backend has already rejected.
const REFRESH_BUFFER_SECONDS = 60

function decodeJwtPayload(token) {
  if (!token) return null
  try {
    const payload = token.split('.')[1]
    if (!payload) return null
    const base64 = payload.replace(/-/g, '+').replace(/_/g, '/')
    const json = atob(base64)
    return JSON.parse(json)
  } catch {
    return null
  }
}

function getAccessTokenExpiry(token) {
  const payload = decodeJwtPayload(token)
  if (!payload || !payload.exp) return null
  return payload.exp * 1000
}

function msUntilExpiry(expiryMs) {
  if (!expiryMs) return null
  return expiryMs - Date.now()
}

// Auth endpoints where a 401 means bad credentials or no session at all, never a stale access
// token, so a refresh must not be tried. Every other /auth/ route (/auth/me, /auth/users, the SSO
// config) is an ordinary authenticated call and refreshes like the rest of the API.
const NO_REFRESH_PATHS = [
  '/auth/login',
  '/auth/refresh',
  '/auth/logout',
  '/auth/setup',
  '/auth/bootstrap-status',
  '/auth/invites/lookup',
  '/auth/invites/accept',
  '/auth/sso/providers',
  '/auth/sso/oidc/',
  '/auth/sso/saml/',
]

function skipsRefresh(url) {
  const path = url.split('?')[0]
  return NO_REFRESH_PATHS.some((p) => (p.endsWith('/') ? path.startsWith(p) : path === p))
}

// Retry a refresh that failed for a reason other than the server refusing the session (offline,
// a 5xx while the API restarts, a timeout) this long after the failure, or as soon as the
// device reports it is back online.
const RETRY_AFTER_FAILURE_MS = 30_000
let retryTimer = null

function clearSession() {
  // Local only: the server has already refused this refresh session, so there is nothing left to
  // revoke. Calling /auth/logout here used to delete a still-valid session after a mere network
  // blip, which is what signed people out of the PWA after every sleep or background.
  const auth = useAuthStore()
  auth.clearLocalSession()
}

// True when the refresh endpoint answered and refused the session. Anything else (no response,
// a 5xx, a 429) says nothing about the session, which stays.
function isSessionRejected(error) {
  return error?.response?.status === 401
}

function redirectToLogin() {
  // The router runs in history mode: the login page is /login (a "/#/login" URL would load "/"
  // and drop both the reason and the page to come back to).
  const path = window.location.pathname || ''
  // Avoid bouncing if we are already on an auth screen.
  if (path.startsWith('/login') || path.startsWith('/setup') || path.startsWith('/invite/')) return
  // The crew share view needs no session; a failed background refresh of a stale user token
  // must not hijack it (the caller has already cleared the stale session).
  if (isShareViewLocation(window.location)) return
  const currentPath = path + window.location.search + (window.location.hash || '')
  window.location.assign(`/login?reason=expired&redirect=${encodeURIComponent(currentPath)}`)
}

function scheduleRetry() {
  if (typeof window === 'undefined' || retryTimer) return
  retryTimer = setTimeout(() => {
    retryTimer = null
    refreshIfStale()
  }, RETRY_AFTER_FAILURE_MS)
}

// `redirect: false` is for a caller that decides where to go itself (the router guard).
async function refreshAccessToken({ redirect = true } = {}) {
  // The refresh token lives in the httpOnly cookie the backend sets (path
  // /api/v1/auth). We just send the request with credentials so the browser
  // attaches it; it is never read from JS or localStorage.
  if (isRefreshing && refreshPromise) {
    return refreshPromise
  }
  isRefreshing = true
  refreshPromise = api
    .post('/auth/refresh')
    .then(({ data }) => {
      const auth = useAuthStore()
      auth.setRefreshedTokens(data)
      api.defaults.headers.common['Authorization'] = `Bearer ${data.access_token}`
      if (retryTimer) {
        clearTimeout(retryTimer)
        retryTimer = null
      }
      scheduleProactiveRefresh()
      return data.access_token
    })
    .catch((refreshError) => {
      if (isSessionRejected(refreshError)) {
        clearSession()
        if (redirect && typeof window !== 'undefined') redirectToLogin()
      } else {
        // Offline or the API is briefly down: keep the session and try again shortly.
        scheduleRetry()
      }
      throw refreshError
    })
    .finally(() => {
      isRefreshing = false
      refreshPromise = null
    })
  return refreshPromise
}

// Refresh when the stored access token is missing an expiry, expired or about to expire.
function refreshIfStale() {
  const t = localStorage.getItem('sw_access_token')
  if (!t) return
  const msLeft = msUntilExpiry(getAccessTokenExpiry(t))
  if (msLeft == null || msLeft <= REFRESH_BUFFER_SECONDS * 1000) {
    refreshAccessToken().catch(() => {})
  } else {
    scheduleProactiveRefresh()
  }
}

// The app was opened without an access token (never signed in, or the token was lost while the
// refresh cookie survived): try the cookie once per page load before showing the login page.
let silentRefreshTried = false
async function trySilentRefresh() {
  if (silentRefreshTried) return false
  silentRefreshTried = true
  try {
    await refreshAccessToken({ redirect: false })
    return true
  } catch {
    return false
  }
}

function scheduleProactiveRefresh() {
  if (proactiveRefreshTimer) {
    clearTimeout(proactiveRefreshTimer)
    proactiveRefreshTimer = null
  }
  const token = localStorage.getItem('sw_access_token')
  if (!token) return
  const msLeft = msUntilExpiry(getAccessTokenExpiry(token))
  if (msLeft == null) return
  // Refresh just before expiry so the next request already has a fresh token.
  const refreshIn = Math.max(1000, msLeft - REFRESH_BUFFER_SECONDS * 1000)
  proactiveRefreshTimer = setTimeout(() => {
    refreshAccessToken().catch(() => {})
  }, refreshIn)
}

function setupProactiveRefresh() {
  if (typeof window === 'undefined') return

  // On startup, refresh immediately if the access token is already expired or
  // about to be; otherwise schedule a proactive refresh before it lapses.
  refreshIfStale()

  // A phone PWA brought back from the background, or a laptop waking from sleep, may hold an
  // expired token, and its network is often not up yet. Check again on each of these, so a
  // refresh that failed while offline is retried as soon as it can work.
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') refreshIfStale()
  })
  window.addEventListener('online', refreshIfStale)
  window.addEventListener('pageshow', refreshIfStale)
}

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('sw_access_token')
  if (token) {
    config.headers = config.headers || {}
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const status = error.response?.status
    const url = String(error?.config?.url || '')
    if (status === 401 && !skipsRefresh(url)) {
      const original = error.config
      if (original._retry) {
        clearSession()
        if (typeof window !== 'undefined') redirectToLogin()
        return Promise.reject(error)
      }
      original._retry = true
      try {
        const newToken = await refreshAccessToken()
        original.headers.Authorization = `Bearer ${newToken}`
        return api(original)
      } catch {
        return Promise.reject(error)
      }
    }
    return Promise.reject(error)
  },
)

// Offline show-day reading (issue #380, utils/offline/cache.js): registered after the refresh
// handler above, so a GET that fails for lack of network is answered from the saved copy only
// after the 401 handling had its turn. Only while signed in: nothing is stored or served without
// a session, and sign-out clears the copy (stores/auth.js). The crew view's own client keeps its
// copy by its link's token (JobShareViewPage.vue).
attachOfflineCache(api, {
  scope: 'app',
  canStore: () => !!localStorage.getItem('sw_access_token'),
  offlineMessage: () => i18n.global.t('offline.noChanges'),
})

export { api, refreshAccessToken, scheduleProactiveRefresh, trySilentRefresh }

export default ({ app }) => {
  setupProactiveRefresh()
  app.config.globalProperties.$api = api
}
