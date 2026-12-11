<template>
  <!-- The catch-all route has no layout around it, and a bare q-page logged "QPage needs to be a
       deep child of QLayout": this page brings its own. -->
  <q-layout view="hHh lpR fFf">
    <q-page-container>
      <q-page class="q-pa-md flex flex-center">
        <div
          class="text-center"
          data-testid="not-found"
        >
          <div class="text-h4 text-grey">
            404
          </div>
          <div class="text-subtitle1 text-grey">
            {{ t('app.notFound.title') }}
          </div>
          <q-btn
            color="primary"
            :label="t('app.notFound.home')"
            to="/"
            class="q-mt-md"
          />
        </div>
      </q-page>
    </q-page-container>
  </q-layout>
</template>

<script setup>
import { useI18n } from 'vue-i18n';

defineOptions({ name: 'ErrorNotFound' });

const { t } = useI18n();
</script>
