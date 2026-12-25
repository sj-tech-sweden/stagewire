<template>
  <div class="row q-col-gutter-sm items-center q-mb-md">
    <div class="col-12 col-sm-6">
      <q-select
        v-model="configDeviceId"
        :options="videoDeviceOptions"
        emit-value
        map-options
        outlined
        dense
        :label="t('video.configDevice')"
        @update:model-value="loadVideoConfig"
      />
    </div>
    <q-btn
      flat
      no-caps
      icon="add"
      data-edit
      :label="t('video.addProfile')"
      :disable="!configDeviceId"
      data-testid="video-add-profile"
      @click="addProfile"
    />
  </div>
  <q-card
    v-for="(profile, pi) in streamProfiles"
    :key="profile.slot"
    flat
    bordered
    class="q-mb-md"
    data-testid="video-stream-profile"
  >
    <q-card-section class="row q-col-gutter-sm">
      <div class="col-12 col-sm-3">
        <q-input
          v-model="profile.slot"
          dense
          outlined
          :label="t('video.slot')"
        />
      </div>
      <div class="col-12 col-sm-3">
        <q-input
          v-model="profile.platform"
          dense
          outlined
          :label="t('video.platform')"
        />
      </div>
      <div class="col-12 col-sm-3">
        <q-select
          v-model="profile.protocol"
          :options="['rtmp', 'rtmps', 'srt']"
          dense
          outlined
          :label="t('video.protocol')"
        />
      </div>
      <div class="col-12 col-sm-3">
        <q-toggle
          v-model="profile.active"
          :label="t('video.active')"
        />
      </div>
      <div class="col-12 col-sm-6">
        <q-input
          v-model="profile.primary_url"
          dense
          outlined
          :label="t('video.primaryUrl')"
        />
      </div>
      <div class="col-12 col-sm-6">
        <q-input
          v-model="profile.backup_url"
          dense
          outlined
          :label="t('video.backupUrl')"
        />
      </div>
      <div class="col-12 col-sm-6">
        <PasswordField
          v-model="profile.secret"
          :label="profile.has_secret ? t('video.secretKeep') : t('video.secret')"
          :data-testid="`video-profile-secret-${pi}`"
        />
      </div>
      <div class="col-12 col-sm-6 row q-gutter-sm items-center">
        <q-btn
          color="primary"
          no-caps
          :label="t('workspace.save')"
          :data-testid="`video-profile-save-${pi}`"
          @click="saveProfile(profile)"
        />
        <q-btn
          flat
          color="negative"
          icon="delete"
          data-edit
          :aria-label="t('workspace.remove')"
          :data-testid="`video-profile-delete-${pi}`"
          @click="deleteProfile(profile)"
        />
      </div>
    </q-card-section>
  </q-card>
  <EcEmptyState
    v-if="!streamProfiles.length"
    dense
    :text="t('video.noProfiles')"
  />
</template>

<script setup>
// The video plan's streaming tab: the device's streaming profiles (platform, protocol, URLs, key).
// Split out of VideoEditor.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue';
import { inject } from 'vue';
import { VIDEO_EDITOR } from '@/components/video/context';
import PasswordField from '@/components/PasswordField.vue';

const {
  addProfile,
  configDeviceId,
  deleteProfile,
  loadVideoConfig,
  saveProfile,
  streamProfiles,
  t,
  videoDeviceOptions,
} = inject(VIDEO_EDITOR);
</script>
