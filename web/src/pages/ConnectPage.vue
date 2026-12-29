<template>
  <q-layout view="hHh lpR fFf">
    <q-page-container>
      <!-- A program (Stagewire Console) asked to use this account: it opened this page with its code
           (api auth/devices.py). Whoever is signed in compares the code with the one the program
           shows and allows it, so the program never sees a password. -->
      <EcAuthPage
        :title="title"
        logo="/logo.png"
        image="/login-bg.jpeg"
        data-testid="connect-page"
      >
        <q-inner-loading :showing="loading" />
        <EcBanner
          v-if="error"
          tone="danger"
          class="q-mb-md"
          data-testid="connect-error"
          :text="error"
        />

        <template v-if="done">
          <p data-testid="connect-done">
            {{ t(`auth.connect.${done}Help`, { name: found.name }) }}
          </p>
        </template>
        <template v-else-if="found">
          <p>{{ t('auth.connect.ask', { who: who }) }}</p>
          <p
            class="text-h4 text-center q-my-md"
            data-testid="connect-code"
          >
            {{ found.user_code }}
          </p>
          <p>{{ t('auth.connect.codeHelp', { name: found.name }) }}</p>
          <div class="row q-gutter-sm justify-end">
            <q-btn
              flat
              :label="t('auth.connect.refuse')"
              :disable="saving"
              data-testid="connect-refuse"
              @click="answer('refuse')"
            />
            <q-btn
              unelevated
              color="primary"
              :label="t('auth.connect.allow')"
              :loading="saving"
              data-testid="connect-allow"
              @click="answer('allow')"
            />
          </div>
        </template>
        <q-form
          v-else
          class="column no-wrap"
          style="gap: 16px"
          @submit="load"
        >
          <p class="q-mb-none">
            {{ t('auth.connect.enterHelp') }}
          </p>
          <q-input
            v-model="code"
            outlined
            dense
            autofocus
            autocomplete="off"
            :label="t('auth.connect.code')"
            data-testid="connect-code-input"
          />
          <q-btn
            type="submit"
            unelevated
            color="primary"
            :label="t('auth.connect.find')"
            :disable="!code.trim()"
          />
        </q-form>
      </EcAuthPage>
    </q-page-container>
  </q-layout>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useRoute } from 'vue-router';
import EcAuthPage from '@sj-tech-sweden/ui/vue/EcAuthPage.vue';
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue';
import { api } from '@/boot/api';
import { useAuthStore } from '@/stores/auth';
import { apiErrorText } from '@/utils/errors';

const { t } = useI18n({ useScope: 'global' });
const route = useRoute();
const auth = useAuthStore();

const code = ref(String(route.query.code || ''));
const found = ref(null); // { name, user_code } of the program that waits
const done = ref(''); // 'allowed' or 'refused'
const loading = ref(false);
const saving = ref(false);
const error = ref('');

const who = computed(() => auth.user?.full_name || auth.user?.email || '');
const title = computed(() => {
  if (done.value) return t(`auth.connect.${done.value}`);
  return found.value ? t('auth.connect.title', { name: found.value.name }) : t('auth.connect.enter');
});

async function load() {
  loading.value = true;
  error.value = '';
  try {
    if (!auth.user) await auth.fetchMe();
    const { data } = await api.get(`/auth/devices/${encodeURIComponent(code.value.trim())}`);
    found.value = data;
  } catch (err) {
    error.value = apiErrorText(err, t('auth.connect.failed'));
  } finally {
    loading.value = false;
  }
}

async function answer(what) {
  saving.value = true;
  error.value = '';
  try {
    await api.post(`/auth/devices/${found.value.user_code}/${what}`);
    done.value = what === 'allow' ? 'allowed' : 'refused';
  } catch (err) {
    error.value = apiErrorText(err, t('auth.connect.failed'));
  } finally {
    saving.value = false;
  }
}

onMounted(() => {
  if (code.value) load();
});
</script>
