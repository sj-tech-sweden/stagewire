<template>
  <q-layout view="hHh lpR fFf">
    <q-page-container>
      <!-- An invite or password reset link an admin passed on (Stagewire sends no email). The
           token is in the path; the page asks the API whose link it is, then sets the password
           and signs the person in. Reachable without a session (see router/index.js). -->
      <EcAuthPage
        :title="link?.purpose === 'reset' ? t('auth.invite.resetTitle') : t('auth.invite.title')"
        logo="/logo.png"
        image="/login-bg.jpeg"
        data-testid="invite-page"
      >
        <template
          v-if="link"
          #subtitle
        >
          <span data-testid="invite-email">{{ link.email }}</span>
        </template>
        <q-inner-loading :showing="loading" />

        <EcBanner
          v-if="invalid"
          tone="danger"
          class="q-mb-md"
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
        </EcBanner>
        <EcBanner
          v-if="error"
          tone="danger"
          class="q-mb-md"
          :text="error"
        />

        <template v-if="link">
          <div
            class="column no-wrap q-mb-lg"
            style="gap: 16px"
          >
            <div
              v-if="link.purpose === 'invite'"
              class="row no-wrap"
              style="gap: 8px"
            >
              <q-input
                v-model="form.first_name"
                outlined
                dense
                class="col"
                :label="t('auth.setup.firstName')"
                autofocus
                data-testid="invite-first-name"
              />
              <q-input
                v-model="form.last_name"
                outlined
                dense
                class="col"
                :label="t('auth.setup.lastName')"
              />
            </div>
            <q-input
              v-model="form.password"
              outlined
              dense
              :label="t('auth.login.password')"
              type="password"
              autocomplete="new-password"
              :hint="t('auth.setup.minLength')"
              :error="!!form.password && form.password.length < MIN_PASSWORD"
              data-testid="invite-password"
            />
            <q-input
              v-model="confirm"
              outlined
              dense
              :label="t('auth.setup.confirmPassword')"
              type="password"
              autocomplete="new-password"
              :error="!!confirm && confirm !== form.password"
              :error-message="t('auth.setup.passwordMismatch')"
              data-testid="invite-confirm"
            />
          </div>
          <q-btn
            color="primary"
            unelevated
            class="full-width"
            :label="link.purpose === 'reset' ? t('auth.invite.setPassword') : t('auth.invite.createAccount')"
            :loading="saving"
            :disable="!canSubmit"
            data-testid="invite-submit"
            @click="onSubmit"
          />
        </template>
      </EcAuthPage>
    </q-page-container>
  </q-layout>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue';
import EcAuthPage from '@sj-tech-sweden/ui/vue/EcAuthPage.vue'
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
