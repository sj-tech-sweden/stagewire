<template>
  <q-layout view="hHh lpR fFf">
    <q-page-container>
      <EcAuthPage
        :title="t('auth.setup.title')"
        :subtitle="t('auth.setup.subtitle')"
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
          v-if="alreadySetup"
          class="q-mb-md"
        >
          {{ t('auth.setup.alreadySetup') }}
          <q-btn
            flat
            :label="t('auth.setup.goToLogin')"
            @click="goLogin"
          />
        </EcBanner>

        <div
          v-if="!alreadySetup"
          class="column no-wrap q-mb-lg"
          style="gap: 16px"
        >
          <q-input
            v-model="form.email"
            outlined
            dense
            :label="t('auth.setup.email')"
            type="email"
            autofocus
          />
          <div
            class="row no-wrap"
            style="gap: 8px"
          >
            <q-input
              v-model="form.first_name"
              outlined
              dense
              class="col"
              :label="t('auth.setup.firstName')"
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
            :hint="t('auth.setup.minLength')"
          />
          <q-input
            v-model="confirm"
            outlined
            dense
            :label="t('auth.setup.confirmPassword')"
            type="password"
          />
        </div>

        <q-btn
          v-if="!alreadySetup"
          color="primary"
          unelevated
          class="full-width"
          :label="t('auth.setup.createAdmin')"
          :loading="authStore.loading"
          :disable="!canSubmit"
          @click="onSubmit"
        />
      </EcAuthPage>
    </q-page-container>
  </q-layout>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue';
import EcAuthPage from '@sj-tech-sweden/ui/vue/EcAuthPage.vue'
import { api } from '@/boot/api'
import { useAuthStore } from '@/stores/auth'

const { t } = useI18n({ useScope: "global" })
const router = useRouter()
const authStore = useAuthStore()

const alreadySetup = ref(false)
const confirm = ref('')
const form = ref({ email: '', first_name: '', last_name: '', password: '' })

const canSubmit = computed(
  () =>
    form.value.email &&
    form.value.password.length >= 8 && // MIN_PASSWORD_LENGTH in api/app/domains/auth/router.py
    form.value.password === confirm.value,
)

async function checkStatus() {
  try {
    const { data } = await api.get('/auth/bootstrap-status')
    alreadySetup.value = !data.setup_needed
  } catch {
    alreadySetup.value = false
  }
}

function goLogin() {
  router.replace('/login')
}

async function onSubmit() {
  if (!canSubmit.value) return
  try {
    await authStore.setup({ ...form.value })
    await router.replace('/')
  } catch {
    /* error in store */
  }
}

onMounted(checkStatus)
</script>
