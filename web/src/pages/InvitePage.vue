<template>
  <q-layout view="hHh lpR fFf">
    <q-page-container>
      <q-page class="flex flex-center bg-grey-2 auth-page">
        <!-- An invite or password reset link an admin passed on (Stagewire sends no email). The
             token is in the path; the page asks the API whose link it is, then sets the password
             and signs the person in. Reachable without a session (see router/index.js). -->
        <q-card
          class="auth-card q-pa-lg"
          style="width: 420px; max-width: 92vw"
          data-testid="invite-page"
        >
          <q-card-section class="text-center">
            <img
              src="/logo.png"
              alt="Stagewire"
              class="sw-logo q-mb-sm"
            >
            <div class="text-h5">
              {{ link?.purpose === 'reset' ? t('auth.invite.resetTitle') : t('auth.invite.title') }}
            </div>
            <div
              v-if="link"
              class="text-subtitle2 text-grey-7"
              data-testid="invite-email"
            >
              {{ link.email }}
            </div>
          </q-card-section>

          <q-inner-loading :showing="loading" />

          <q-banner
            v-if="invalid"
            class="bg-negative text-white q-mb-md"
            data-testid="invite-invalid"
          >
            {{ t('auth.invite.invalid') }}
            <template #action>
              <q-btn
                flat
                :label="t('auth.setup.goToLogin')"
                @click="router.replace('/login')"
              />
            </template>
          </q-banner>
          <q-banner
            v-if="error"
            class="bg-negative text-white q-mb-md"
          >
            {{ error }}
          </q-banner>

          <template v-if="link">
            <q-card-section class="q-gutter-md">
              <div
                v-if="link.purpose === 'invite'"
                class="row q-gutter-sm"
              >
                <q-input
                  v-model="form.first_name"
                  class="col"
                  :label="t('auth.setup.firstName')"
                  autofocus
                  data-testid="invite-first-name"
                />
                <q-input
                  v-model="form.last_name"
                  class="col"
                  :label="t('auth.setup.lastName')"
                />
              </div>
              <q-input
                v-model="form.password"
                :label="t('auth.login.password')"
                type="password"
                autocomplete="new-password"
                :hint="t('auth.setup.minLength')"
                :error="!!form.password && form.password.length < MIN_PASSWORD"
                data-testid="invite-password"
              />
              <q-input
                v-model="confirm"
                :label="t('auth.setup.confirmPassword')"
                type="password"
                autocomplete="new-password"
                :error="!!confirm && confirm !== form.password"
                :error-message="t('auth.setup.passwordMismatch')"
                data-testid="invite-confirm"
              />
            </q-card-section>
            <q-card-actions align="center">
              <q-btn
                color="primary"
                :label="link.purpose === 'reset' ? t('auth.invite.setPassword') : t('auth.invite.createAccount')"
                :loading="saving"
                :disable="!canSubmit"
                data-testid="invite-submit"
                @click="onSubmit"
              />
            </q-card-actions>
          </template>
        </q-card>
      </q-page>
    </q-page-container>
  </q-layout>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { api } from '@/boot/api'
import { useAuthStore } from '@/stores/auth'
import { apiErrorText } from '@/utils/errors'

// Mirrors MIN_PASSWORD_LENGTH in api/app/domains/auth/router.py; the server is the real check.
const MIN_PASSWORD = 8

const { t } = useI18n({ useScope: 'global' })
const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const token = String(route.params.token || '')
const link = ref(null)
const invalid = ref(false)
const loading = ref(true)
const saving = ref(false)
const error = ref('')
const confirm = ref('')
const form = ref({ first_name: '', last_name: '', password: '' })

const canSubmit = computed(
  () => form.value.password.length >= MIN_PASSWORD && form.value.password === confirm.value,
)

async function load() {
  try {
    const { data } = await api.get('/auth/invites/lookup', { params: { token } })
    link.value = data
  } catch {
    invalid.value = true
  } finally {
    loading.value = false
  }
}

async function onSubmit() {
  if (!canSubmit.value) return
  saving.value = true
  error.value = ''
  try {
    const { data } = await api.post('/auth/invites/accept', { token, ...form.value })
    authStore.setSession(data)
    await router.replace('/')
  } catch (err) {
    if (err?.response?.status === 404) {
      link.value = null
      invalid.value = true
    } else {
      error.value = apiErrorText(err, t('auth.setup.failed'))
    }
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.sw-logo {
  height: 56px;
  width: auto;
  object-fit: contain;
}
</style>
