<template>
  <!-- Deleted jobs (api audio/service.py trash_job): restorable for 30 days by editors, then removed
       for good. Admins can remove one, or all, sooner. A restored job comes back to everyone's job
       list through the instance socket (job.create), so this dialog only reloads its own list. -->
  <AppDialog
    :model-value="modelValue"
    :title="t('jobs.trash.title')"
    data-testid="job-trash"
    @update:model-value="(v) => emit('update:modelValue', v)"
    @show="load"
  >
    <template #title>
      <q-btn
        v-if="auth.isAdmin && rows.length"
        flat
        no-caps
        color="negative"
        icon="delete_forever"
        :label="t('jobs.trash.empty')"
        data-edit
        data-testid="job-trash-empty"
        @click="emptyTrash"
      />
    </template>
    <div class="text-caption text-grey-7">
      {{ t('jobs.trash.help') }}
    </div>
    <q-inner-loading :showing="loading" />
    <EcEmptyState
      v-if="!loading && !rows.length"
      data-testid="job-trash-none"
      dense
      icon="delete"
      :text="t('jobs.trash.none')"
    />
    <q-list
      v-else
      separator
    >
      <q-item
        v-for="row in rows"
        :key="row.id"
        data-testid="job-trash-row"
      >
        <q-item-section>
          <q-item-label>{{ row.title }}</q-item-label>
          <q-item-label caption>
            {{ t('jobs.trash.deleted', { when: formatWhen(row.deleted_at), who: row.deleted_by || '—' }) }}
          </q-item-label>
          <q-item-label caption>
            {{ t('jobs.trash.purgeOn', { when: formatWhen(row.purge_after) }) }}
          </q-item-label>
        </q-item-section>
        <q-item-section side>
          <div class="row no-wrap q-gutter-xs">
            <q-btn
              flat
              dense
              no-caps
              color="primary"
              icon="restore_from_trash"
              :aria-label="t('jobs.trash.restore')"
              :label="$q.screen.gt.xs ? t('jobs.trash.restore') : undefined"
              data-edit
              data-testid="job-trash-restore"
              @click="restore(row)"
            />
            <q-btn
              v-if="auth.isAdmin"
              flat
              dense
              round
              color="negative"
              icon="delete_forever"
              :aria-label="t('jobs.trash.deleteForever')"
              data-edit
              data-testid="job-trash-purge"
              @click="purge(row)"
            >
              <q-tooltip>{{ t('jobs.trash.deleteForever') }}</q-tooltip>
            </q-btn>
          </div>
        </q-item-section>
      </q-item>
    </q-list>
    <template #actions>
      <q-btn
        v-close-popup
        flat
        :label="t('app.actions.close')"
      />
    </template>
  </AppDialog>
</template>

<script setup>
import { ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { useConfirm } from '@/composables/useConfirm';
import { api } from '@/boot/api'
import { useAuthStore } from '@/stores/auth'
import { apiErrorText } from '@/utils/errors'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue';
import AppDialog from '@/components/AppDialog.vue';

defineProps({ modelValue: { type: Boolean, default: false } })
const emit = defineEmits(['update:modelValue'])
const { t } = useI18n({ useScope: 'global' })
const $q = useQuasar()
const confirm = useConfirm();
const auth = useAuthStore()

const rows = ref([])
const loading = ref(false)

const formatWhen = (iso) => (iso ? new Date(iso).toLocaleString() : '')
const fail = (err) => $q.notify({ type: 'negative', message: apiErrorText(err) })

async function load() {
  loading.value = true
  try {
    rows.value = (await api.get('/jobs/trash')).data
  } catch (err) {
    fail(err)
  } finally {
    loading.value = false
  }
}

async function restore(row) {
  try {
    await api.post(`/jobs/${row.id}/restore`)
    $q.notify({ type: 'positive', message: t('jobs.trash.restored', { title: row.title }) })
  } catch (err) {
    fail(err)
  }
  await load()
}

function ask(message, action) {
  confirm({
    title: t('jobs.trash.deleteForever'),
    message,
    okLabel: t('jobs.trash.deleteForever'),
    danger: true,
    'data-testid': 'job-trash-confirm',
  }).onOk(async () => {
    try {
      await action()
    } catch (err) {
      fail(err)
    }
    await load()
  })
}

function purge(row) {
  ask(t('jobs.trash.deleteForeverConfirm', { title: row.title }), () =>
    api.delete(`/jobs/trash/${row.id}`),
  )
}

function emptyTrash() {
  ask(t('jobs.trash.emptyConfirm', { n: rows.value.length }), () => api.delete('/jobs/trash'))
}
</script>
