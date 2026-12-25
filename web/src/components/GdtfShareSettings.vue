<template>
  <!-- The organisation's own GDTF Share login: GDTF Share's terms do not let Stagewire ship its
       fixture files, so the API signs in with this account when an editor fills a fixture type
       from GDTF Share (Lights > fixture library). The password is never sent back. -->
  <q-card
    flat
    bordered
    class="q-pa-md"
    data-testid="gdtf-share-settings"
  >
    <div
      class="column q-gutter-md"
      style="max-width: 520px"
    >
      <div class="text-caption text-grey-7">
        {{ t('gdtfShare.settingsHint') }}
        <a
          href="https://gdtf-share.com/landing/pages/signUp.html"
          target="_blank"
          rel="noopener"
        >{{ t('gdtfShare.signUp') }}</a>
      </div>
      <q-input
        v-model="user"
        :label="t('gdtfShare.user')"
        :disable="loading"
        autocomplete="off"
        data-testid="gdtf-share-user"
      />
      <PasswordField
        v-model="password"
        :outlined="false"
        :dense="false"
        :label="t('gdtfShare.password')"
        :disable="loading"
        :hint="hasPassword ? t('gdtfShare.passwordKept') : ''"
        autocomplete="new-password"
        data-testid="gdtf-share-password"
      />
      <q-toggle
        v-model="enabled"
        :label="t('gdtfShare.enabled')"
        :disable="loading"
        data-testid="gdtf-share-enabled"
      />
      <div class="row q-gutter-sm items-center">
        <q-btn
          color="primary"
          :label="t('app.actions.save')"
          :loading="saving"
          :disable="loading"
          data-testid="gdtf-share-save"
          @click="save"
        />
        <q-btn
          outline
          color="primary"
          :label="t('gdtfShare.test')"
          :loading="testing"
          :disable="!hasPassword"
          data-testid="gdtf-share-test"
          @click="test"
        />
        <EcStatusChip
          v-if="result"
          :tone="result.ok ? 'success' : 'danger'"
          :icon="result.ok ? 'check' : 'error'"
          :label="result.ok ? t('gdtfShare.testOk', { n: result.fixtures }) : result.detail"
          data-testid="gdtf-share-result"
        />
      </div>
      <PoweredByGdtf />
    </div>
  </q-card>
</template>

<script setup>
import { onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import PoweredByGdtf from '@/components/PoweredByGdtf.vue';
import PasswordField from '@/components/PasswordField.vue';

const { t } = useI18n();
const $q = useQuasar();
const user = ref('');
const password = ref('');
const enabled = ref(false);
const hasPassword = ref(false);
// until the saved values are here: they would replace what was typed before that
const loading = ref(true);
const saving = ref(false);
const testing = ref(false);
const result = ref(null);

function take(data) {
  user.value = data.user || '';
  enabled.value = !!data.enabled;
  hasPassword.value = !!data.has_password;
  password.value = '';
}

onMounted(async () => {
  try {
    take((await api.get('/settings/gdtf-share')).data);
  } catch {
    /* admins only; the page says so */
  } finally {
    loading.value = false;
  }
});

async function save() {
  saving.value = true;
  result.value = null;
  try {
    const { data } = await api.put('/settings/gdtf-share', {
      enabled: enabled.value,
      user: user.value,
      password: password.value || null,
    });
    take(data);
    $q.notify({ type: 'positive', message: t('gdtfShare.saved') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    saving.value = false;
  }
}

async function test() {
  testing.value = true;
  result.value = null;
  try {
    result.value = (await api.post('/settings/gdtf-share/test')).data;
  } catch (err) {
    result.value = { ok: false, detail: apiErrorText(err) };
  } finally {
    testing.value = false;
  }
}
</script>
