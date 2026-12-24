<template>
  <q-layout view="hHh lpR fFf">
    <q-page-container>
      <EcAuthPage
        :title="t('app.name')"
        :subtitle="t('auth.login.subtitle')"
        logo="/logo.png"
        image="/login-bg.jpeg"
      >
        <EcBanner
          v-if="authStore.error"
          tone="danger"
          class="q-mb-md"
          :text="authStore.error"
        />
        <EcBanner
          v-else-if="route.query.reason === 'expired'"
          tone="warning"
          class="q-mb-md"
          data-testid="session-expired"
          :text="t('auth.login.sessionExpired')"
        />

        <q-form @submit.prevent="onSubmit">
          <q-input
            v-model="email"
            :label="t('auth.login.email')"
            type="email"
            outlined
            dense
            autofocus
            autocomplete="username"
            class="q-mb-sm"
            :rules="[(v) => !!v || t('auth.login.required')]"
          />
          <q-input
            v-model="password"
            :label="t('auth.login.password')"
            type="password"
            outlined
            dense
            autocomplete="current-password"
            class="q-mb-md"
            :rules="[(v) => !!v || t('auth.login.required')]"
          />
          <q-btn
            type="submit"
            color="primary"
            unelevated
            class="full-width"
            :label="t('auth.login.signIn')"
            :loading="authStore.loading"
          />
        </q-form>

        <template v-if="providers.length">
          <q-separator class="q-my-md" />
          <div class="text-center text-caption q-mb-sm">
            {{ t('auth.login.sso') }}
          </div>
          <q-card-actions
            align="center"
            class="column q-gutter-sm"
          >
            <q-btn
              v-for="p in providers"
              :key="p.provider"
              outline
              color="primary"
              :label="t('auth.login.continueWith', { provider: p.display_name })"
              @click="startSso(p)"
            />
          </q-card-actions>
        </template>
      </EcAuthPage>
    </q-page-container>
  </q-layout>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue';
import EcAuthPage from '@sj-tech-sweden/ui/vue/EcAuthPage.vue'
import { api } from '@/boot/api'
import { useAuthStore } from '@/stores/auth'
import { getApiBaseUrl } from '../utils/runtime-config'
import { safeRedirect } from '../utils/loginRedirect'

const { t } = useI18n({ useScope: "global" })
const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const email = ref('')
const password = ref('')
const providers = ref([])

const apiBase = getApiBaseUrl()
// SSO leaves the app and comes back to /login without the query, so the page to return to
// is kept in sessionStorage across that round trip.
const SSO_REDIRECT_KEY = 'sso_redirect'
const afterLogin = () => router.replace(safeRedirect(route.query.redirect) || '/')
const frontendRedirect = `${window.location.origin}/login`

async function loadProviders() {
  try {
    const { data } = await api.get('/auth/sso/providers')
    providers.value = Array.isArray(data) ? data : []
  } catch {
    providers.value = []
  }
}

function startSso(provider) {
  sessionStorage.setItem('sso_provider', provider.provider)
  const back = safeRedirect(route.query.redirect)
  if (back) sessionStorage.setItem(SSO_REDIRECT_KEY, back)
  else sessionStorage.removeItem(SSO_REDIRECT_KEY)
  if (provider.kind === 'oidc') {
    window.location.assign(
      `${apiBase}/api/v1/auth/sso/oidc/authorize/${provider.provider}?redirect_uri=${encodeURIComponent(frontendRedirect)}`,
    )
  } else if (provider.kind === 'saml') {
    window.location.assign(`${apiBase}/api/v1/auth/sso/saml/redirect/${provider.provider}`)
  }
}

async function exchangeOidc(code, state, providerKey) {
  try {
    const { data } = await api.post('/auth/sso/oidc/exchange', {
      provider: providerKey,
      code,
      state,
      redirect_uri: frontendRedirect,
    })
    authStore.setSession(data)
    sessionStorage.removeItem('sso_provider')
    const back = safeRedirect(sessionStorage.getItem(SSO_REDIRECT_KEY))
    sessionStorage.removeItem(SSO_REDIRECT_KEY)
    await router.replace(back || '/')
  } catch (err) {
    authStore.error = err.response?.data?.detail || t('auth.login.loginFailed')
  }
}

async function onSubmit() {
  try {
    await authStore.login(email.value, password.value)
    await afterLogin()
  } catch {
    /* error already set in store */
  }
}

onMounted(async () => {
  await loadProviders()
  const code = route.query.code
  const state = route.query.state
  const provider = route.query.provider || sessionStorage.getItem('sso_provider')
  if (code && state && provider) {
    await exchangeOidc(code, state, provider)
  }
})
</script>
