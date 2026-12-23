<template>
  <!-- Deleted jobs (api audio/service.py trash_job): restorable for 30 days by editors, then removed
       for good. Admins can remove one, or all, sooner. A restored job comes back to everyone's job
       list through the instance socket (job.create), so this dialog only reloads its own list. -->
  <q-dialog
    :model-value="modelValue"
    @update:model-value="(v) => emit('update:modelValue', v)"
    @show="load"
  >
    <q-card
      style="width: 560px; max-width: 95vw"
      data-testid="job-trash"
    >
      <q-card-section class="row items-center">
        <div class="text-h6">
          {{ t('jobs.trash.title') }}
        </div>
        <q-space />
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
      </q-card-section>
      <q-card-section class="text-caption text-grey-7 q-pt-none">
        {{ t('jobs.trash.help') }}
      </q-card-section>

      <q-inner-loading :showing="loading" />
      <q-card-section
        v-if="!loading && !rows.length"
        class="text-center text-grey"
        data-testid="job-trash-none"
      >
        {{ t('jobs.trash.none') }}
      </q-card-section>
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

      <q-card-actions align="right">
        <q-btn
          v-close-popup
          flat
          :label="t('app.actions.close')"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { api } from '@/boot/api'
import { useAuthStore } from '@/stores/auth'
import { apiErrorText } from '@/utils/errors'

defineProps({ modelValue: { type: Boolean, default: false } })
const emit = defineEmits(['update:modelValue'])
const { t } = useI18n({ useScope: 'global' })
const $q = useQuasar()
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

function confirm(message, action) {
  $q.dialog({
    title: t('jobs.trash.deleteForever'),
    message,
    cancel: true,
    persistent: true,
    ok: { label: t('jobs.trash.deleteForever'), color: 'negative', 'data-testid': 'job-trash-confirm' },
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
  confirm(t('jobs.trash.deleteForeverConfirm', { title: row.title }), () =>
    api.delete(`/jobs/trash/${row.id}`),
  )
}

function emptyTrash() {
  confirm(t('jobs.trash.emptyConfirm', { n: rows.value.length }), () => api.delete('/jobs/trash'))
}
</script>
