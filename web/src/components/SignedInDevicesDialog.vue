<template>
  <AppDialog
    :model-value="modelValue"
    :title="t('auth.devices.title')"
    size="md"
    closable
    data-testid="signed-in-devices"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <!-- Where this account is signed in (api auth/sessions.py): one line per browser or program,
         however often it renewed its session. Signing one out stops it at once. Anyone may do this
         for their own account, viewers too (data-view-ok). -->
    <p class="text-caption q-mb-sm">
      {{ t('auth.devices.help') }}
    </p>
    <EcBanner
      v-if="error"
      tone="danger"
      class="q-mb-sm"
      :text="error"
    />
    <q-inner-loading :showing="loading" />
    <q-list
      v-if="rows.length"
      bordered
      separator
    >
      <q-item
        v-for="row in rows"
        :key="row.id"
        :data-testid="`signed-in-${row.id}`"
      >
        <q-item-section avatar>
          <q-icon :name="row.current ? 'laptop_chromebook' : 'devices'" />
        </q-item-section>
        <q-item-section>
          <q-item-label>
            {{ row.name || t('auth.devices.unknown') }}
            <EcStatusChip
              v-if="row.current"
              tone="success"
              :label="t('auth.devices.thisOne')"
              class="q-ml-xs"
            />
          </q-item-label>
          <q-item-label caption>
            {{ t('auth.devices.when', { started: when(row.started_at), used: when(row.last_used_at) }) }}
          </q-item-label>
        </q-item-section>
        <q-item-section
          v-if="!row.current"
          side
        >
          <q-btn
            flat
            dense
            no-caps
            color="negative"
            :label="t('auth.devices.signOut')"
            :loading="busy === row.id"
            data-view-ok
            :data-testid="`sign-out-${row.id}`"
            @click="signOut(row)"
          />
        </q-item-section>
      </q-item>
    </q-list>
    <template #actions>
      <q-btn
        v-if="rows.some((r) => !r.current)"
        flat
        no-caps
        color="negative"
        :label="t('auth.devices.signOutOthers')"
        :loading="busy === 'others'"
        data-view-ok
        data-testid="sign-out-others"
        @click="signOutOthers"
      />
    </template>
  </AppDialog>
</template>

<script setup>
import { ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue';
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import AppDialog from '@/components/AppDialog.vue';
import { api } from '@/boot/api';
import { useConfirm } from '@/composables/useConfirm';
import { formatDateTime } from '@/utils/datetime';
import { apiErrorText } from '@/utils/errors';

const props = defineProps({ modelValue: { type: Boolean, default: false } });
const emit = defineEmits(['update:modelValue']);
const { t } = useI18n({ useScope: 'global' });
const confirm = useConfirm();

const rows = ref([]);
const loading = ref(false);
const busy = ref('');
const error = ref('');

const when = (value) => (value ? formatDateTime(value) : '–');

async function load() {
  loading.value = true;
  error.value = '';
  try {
    rows.value = (await api.get('/auth/sessions')).data;
  } catch (err) {
    error.value = apiErrorText(err, t('auth.devices.failed'));
  } finally {
    loading.value = false;
  }
}

async function run(key, request) {
  busy.value = key;
  error.value = '';
  try {
    await request();
    await load();
  } catch (err) {
    error.value = apiErrorText(err, t('auth.devices.failed'));
  } finally {
    busy.value = '';
  }
}

function signOut(row) {
  confirm({
    title: t('auth.devices.signOutTitle', { name: row.name || t('auth.devices.unknown') }),
    message: t('auth.devices.signOutMessage'),
    okLabel: t('auth.devices.signOut'),
    danger: true,
    // a viewer signs out their own devices too; view-only mode would disable the red button
    'data-view-ok': '',
  }).onOk(() => run(row.id, () => api.delete(`/auth/sessions/${encodeURIComponent(row.id)}`)));
}

function signOutOthers() {
  confirm({
    title: t('auth.devices.signOutOthers'),
    message: t('auth.devices.signOutMessage'),
    okLabel: t('auth.devices.signOutOthers'),
    danger: true,
    'data-view-ok': '',
  }).onOk(() => run('others', () => api.post('/auth/sessions/sign-out-others')));
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) load();
  },
  { immediate: true },
);
</script>
