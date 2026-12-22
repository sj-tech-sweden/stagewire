import { defineStore } from 'pinia'
import { api } from '@/boot/api'
import { setLocale, setUserLocalePreference } from '../i18n'
import { clearOfflineData, noteUser } from '@/utils/offline/cache'

const TOKEN_KEY = 'sw_access_token'
const USER_KEY = 'sw_user'

function readUser() {
  const raw = localStorage.getItem(USER_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw)
  } catch {
    return null
  }
}

export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: localStorage.getItem(TOKEN_KEY) || null,
    user: readUser(),
    loading: false,
    error: null,
  }),
  getters: {
    isAuthenticated: (state) => !!state.token,
    // A viewer is read-only across the app: the API refuses every change from one (see
    // api/app/domains/auth/deps.py). This is the single place the UI asks "may I edit?".
    canEdit: (state) => ['admin', 'manager'].includes(state.user?.role),
    isAdmin: (state) => state.user?.role === 'admin',
  },
  actions: {
    persist() {
      if (this.token) localStorage.setItem(TOKEN_KEY, this.token)
      else localStorage.removeItem(TOKEN_KEY)
      if (this.user) localStorage.setItem(USER_KEY, JSON.stringify(this.user))
      else localStorage.removeItem(USER_KEY)
      // the offline copy (issue #380) belongs to one user: another user signing in drops it
      if (this.user?.id) noteUser(this.user.id)
    },
    async login(email, password) {
      this.loading = true
      this.error = null
      try {
        const { data } = await api.post('/auth/login', { email, password })
        this.token = data.access_token
        this.user = data.user
        this.persist()
        return data
      } catch (err) {
        this.error = err.response?.data?.detail || 'Login failed'
        throw err
      } finally {
        this.loading = false
      }
    },
    async setup(payload) {
      this.loading = true
      this.error = null
      try {
        const { data } = await api.post('/auth/setup', payload)
        this.token = data.access_token
        this.user = data.user
        this.persist()
        return data
      } catch (err) {
        this.error = err.response?.data?.detail || 'Setup failed'
        throw err
      } finally {
        this.loading = false
      }
    },
    setSession(data) {
      this.token = data.access_token
      this.user = data.user
      this.persist()
      const lang = data.user?.preferred_language
      if (lang) {
        setUserLocalePreference(this.user.id, lang)
        setLocale(lang)
      }
      return data
    },
    async setLanguage(lang) {
      const normalized = setUserLocalePreference(this.user?.id, lang)
      setLocale(normalized)
      if (this.user) this.user.preferred_language = normalized
      if (this.user?.id) {
        try {
          // the user's own profile: the admin-only user endpoint refused everyone else
          await api.put('/auth/me', { preferred_language: normalized })
        } catch {
          /* ignore */
        }
      }
    },
    async fetchMe() {
      if (!this.token) return null
      try {
        const { data } = await api.get('/auth/me')
        this.user = data
        this.persist()
        const lang = data.preferred_language
        if (lang) {
          setUserLocalePreference(data.id, lang)
          setLocale(lang)
        }
        return data
      } catch {
        return null
      }
    },
    // Mirror the access token + user after a silent refresh. The refresh token
    // itself lives only in the backend's httpOnly cookie (see boot/api.js), so it
    // is never exposed to JS or written to localStorage.
    setRefreshedTokens(data) {
      this.token = data.access_token
      if (data.user) this.user = data.user
      this.persist()
    },
    // Forget the session in this browser only. Used when the server has already refused the
    // refresh session; a failed refresh must never revoke a session that may still be valid.
    clearLocalSession() {
      this.token = null
      this.user = null
      this.persist()
      // every offline copy on this device goes with the session (issue #380)
      return clearOfflineData()
    },
    // The Sign out button. Revoke the server-side refresh session and clear the httpOnly cookie
    // so a logout actually ends the session (otherwise the cookie would re-auth later). Awaited
    // so the next page cannot refresh the session again before it is revoked.
    async logout() {
      await this.clearLocalSession()
      try {
        await api.post('/auth/logout')
      } catch {
        /* offline: the local session is gone; the server one expires on its own */
      }
    },
  },
})
