<template>
  <!-- Export this job's fixture patch for the lighting console. grandMA3 gets an MVR file;
       QLC+ 5 gets a workspace (.qxw), because QLC+ 5 imports neither MVR nor GDTF. Before the
       download a summary says what the file holds: for QLC+, which fixtures matched its library
       exactly and which became generic dimmers to swap by hand. Read-only, so viewers can use it
       (data-view-ok keeps it enabled in the view-only mode). -->
  <div data-testid="lighting-export">
    <div class="text-subtitle1 q-mt-xl q-mb-sm">
      {{ t('lightingExport.title') }}
    </div>
    <div class="text-caption text-grey-7 q-mb-sm">
      {{ t('lightingExport.hint') }}
    </div>
    <div class="row items-center q-col-gutter-sm">
      <div class="col-12 col-sm-auto">
        <q-btn
          outline
          no-caps
          color="primary"
          icon="download"
          class="full-width"
          :label="t('lightingExport.ma3')"
          :loading="loading === 'mvr'"
          data-view-ok
          data-testid="lighting-export-mvr"
          @click="open('mvr')"
        />
      </div>
      <div class="col-12 col-sm-auto">
        <q-btn
          outline
          no-caps
          color="primary"
          icon="download"
          class="full-width"
          :label="t('lightingExport.qlc')"
          :loading="loading === 'qlcplus'"
          data-view-ok
          data-testid="lighting-export-qlc"
          @click="open('qlcplus')"
        />
      </div>
    </div>

    <q-dialog
      v-model="dialogOpen"
      data-view-ok
    >
      <q-card
        style="width: 560px; max-width: 95vw"
        data-testid="lighting-export-dialog"
      >
        <q-card-section class="text-h6">
          {{ summary?.format === 'mvr' ? t('lightingExport.ma3') : t('lightingExport.qlc') }}
        </q-card-section>
        <q-card-section
          v-if="summary"
          class="q-pt-none"
        >
          <div
            v-if="summary.format === 'mvr'"
            class="q-mb-md"
          >
            <NumberField
              v-model="firstId"
              live
              nullable
              integer
              :min="1"
              :label="t('lightingExport.firstId')"
              :hint="t('lightingExport.firstIdHint')"
              data-view-ok
              data-testid="lighting-export-first-id"
            />
            <div class="text-caption text-grey-7 q-mt-sm">
              {{ t('lightingExport.ma3Types') }}
            </div>
          </div>
          <div
            v-else
            class="q-mb-sm"
            data-testid="lighting-export-matched"
          >
            {{ t('lightingExport.qlcMatched', { matched: summary.matched, total: summary.total }) }}
          </div>
          <div
            v-if="!summary.total"
            class="text-grey-7"
          >
            {{ t('lightingExport.empty') }}
          </div>
          <q-list
            v-if="summary.notes.length"
            dense
            bordered
            separator
            class="rounded-borders"
            data-testid="lighting-export-notes"
          >
            <q-item
              v-for="(note, i) in summary.notes"
              :key="`${note.id}-${note.issue}-${i}`"
            >
              <q-item-section>
                <q-item-label>{{ note.label }}</q-item-label>
                <q-item-label caption>
                  {{ t(`lightingExport.issue.${note.issue}`) }}
                </q-item-label>
              </q-item-section>
            </q-item>
          </q-list>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            no-caps
            data-view-ok
            :label="t('common.cancel')"
          />
          <q-btn
            unelevated
            no-caps
            color="primary"
            icon="download"
            data-view-ok
            :label="t('lightingExport.download')"
            :disable="!summary?.total"
            :loading="downloading"
            data-testid="lighting-export-download"
            @click="download"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </div>
</template>

<script setup>
import { ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import NumberField from '@/components/NumberField.vue';

const props = defineProps({
  jobId: { type: String, required: true },
});

const { t } = useI18n();
const $q = useQuasar();

const loading = ref('');
const downloading = ref(false);
const dialogOpen = ref(false);
const summary = ref(null);
const firstId = ref(1);

function base(fmt) {
  return `/jobs/${props.jobId}/lighting/export/${fmt}`;
}

function failed(err) {
  $q.notify({ type: 'negative', message: apiErrorText(err, t('lightingExport.failed')) });
}

async function open(fmt) {
  loading.value = fmt;
  try {
    const { data } = await api.get(`${base(fmt)}/summary`);
    summary.value = data;
    dialogOpen.value = true;
  } catch (err) {
    failed(err);
  } finally {
    loading.value = '';
  }
}

async function download() {
  const fmt = summary.value.format;
  downloading.value = true;
  try {
    const first = Number.isInteger(firstId.value) && firstId.value >= 1 ? firstId.value : 1;
    const response = await api.get(base(fmt), {
      params: fmt === 'mvr' ? { first_id: first } : {},
      responseType: 'blob',
    });
    const url = URL.createObjectURL(response.data);
    const link = document.createElement('a');
    link.href = url;
    link.download = summary.value.filename;
    link.click();
    URL.revokeObjectURL(url);
    dialogOpen.value = false;
  } catch (err) {
    failed(err);
  } finally {
    downloading.value = false;
  }
}
</script>
