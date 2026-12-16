<template>
  <section
    class="q-mb-md"
    data-testid="micplan-connection"
  >
    <!-- Header with collapse toggle. Once configured it collapses to a one-line summary. -->
    <div class="row items-center q-gutter-sm">
      <q-btn
        flat
        dense
        round
        size="sm"
        :icon="collapsed ? 'expand_more' : 'expand_less'"
        :aria-label="t('micplan.connectionToggle')"
        data-testid="micplan-connection-toggle"
        @click="$emit('update:collapsed', !collapsed)"
      />
      <div class="text-subtitle2">
        {{ t('micplan.connection') }}
      </div>
      <q-space />
      <!-- Compact summary once a utility + rundown are bound. -->
      <q-chip
        v-if="collapsed && configured"
        dense
        outline
        class="text-grey-7"
        data-testid="micplan-connection-summary"
      >
        {{ summary }}
      </q-chip>
    </div>

    <div v-if="!collapsed">
      <div
        v-if="plan && !plan.utilities.length"
        class="text-caption text-grey-7 q-mb-sm"
        data-testid="micplan-no-utility"
      >
        {{ t('micplan.noUtility') }}
      </div>
      <q-banner
        v-if="selectedUtility && !selectedUtility.supports_ontime"
        dense
        rounded
        class="bg-warning text-dark q-mb-sm"
        data-testid="micplan-utility-outdated"
      >
        {{ t('micplan.utilityOutdated') }}
      </q-banner>
      <q-banner
        v-else-if="selectedUtility && selectedUtility.outdated"
        dense
        rounded
        class="bg-warning text-dark q-mb-sm"
        data-testid="micplan-utility-old"
      >
        {{ t('micplan.utilityOld') }}
      </q-banner>
      <q-banner
        v-else-if="selectedUtility && !selectedUtility.connected"
        dense
        rounded
        class="bg-warning text-dark q-mb-sm"
        data-testid="micplan-utility-offline"
      >
        {{ t('micplan.utilityOffline') }}
      </q-banner>

      <div class="row q-col-gutter-sm items-center q-mb-sm">
        <div class="col-12 col-sm-6">
          <q-select
            v-model="form.utility_id"
            :options="ctx.utilityOptions.value"
            emit-value
            map-options
            outlined
            dense
            clearable
            :label="t('micplan.utility')"
            data-testid="micplan-utility"
            @popup-show="ctx.actions.refresh()"
          />
        </div>
        <div class="col-12 col-sm-6">
          <q-select
            v-model="form.rundown_id"
            :options="ctx.rundownOptions.value"
            emit-value
            map-options
            outlined
            dense
            :label="t('micplan.rundown')"
            data-testid="micplan-rundown"
            @popup-show="ctx.actions.refreshRundowns()"
          />
        </div>
        <div class="col-6">
          <q-input
            v-model="form.solist_field"
            outlined
            dense
            :label="t('micplan.solistField')"
            data-testid="micplan-solist-field"
          />
        </div>
        <div class="col-6">
          <q-input
            v-model="form.write_field"
            outlined
            dense
            :label="t('micplan.writeField')"
            data-testid="micplan-write-field"
          />
        </div>
        <div class="col-12">
          <q-input
            v-model="form.changes_field"
            outlined
            dense
            :label="t('micplan.changesField')"
            :hint="t('micplan.changesFieldHint')"
            data-testid="micplan-changes-field"
          />
        </div>
      </div>

      <q-toggle
        v-model="form.live_names"
        :label="t('micplan.liveNames')"
        :disable="ctx.busy.value"
        class="q-mb-xs"
        data-testid="micplan-live-names"
        @update:model-value="ctx.actions.saveLiveNames()"
      />
      <div class="text-caption text-grey-7 q-mb-md">
        {{ t('micplan.liveNamesHint') }}
      </div>

      <div class="text-caption text-grey-7 q-mb-xs">
        {{ t('micplan.rolesHint') }}
      </div>
      <div
        v-for="(role, index) in form.roles"
        :key="index"
        class="row q-col-gutter-sm items-center q-mb-xs"
        :data-testid="`micplan-role-${index}`"
      >
        <div class="col-5">
          <q-input
            v-model="role.field"
            outlined
            dense
            :label="t('micplan.roleField')"
            :data-testid="`micplan-role-field-${index}`"
          />
        </div>
        <div class="col">
          <q-select
            v-model="role.channel_id"
            :options="ctx.channelOptions.value"
            emit-value
            map-options
            outlined
            dense
            clearable
            :label="t('micplan.roleChannel')"
            :data-testid="`micplan-role-channel-${index}`"
          />
        </div>
        <div class="col-auto">
          <q-btn
            flat
            round
            dense
            icon="close"
            :aria-label="t('micplan.removeRole')"
            @click="form.roles.splice(index, 1)"
          />
        </div>
      </div>
      <q-btn
        flat
        dense
        no-caps
        icon="add"
        data-edit
        :label="t('micplan.addRole')"
        data-testid="micplan-add-role"
        @click="form.roles.push({ field: '', channel_id: null })"
      />

      <div class="row q-gutter-sm q-mt-sm q-mb-md">
        <q-btn
          color="primary"
          no-caps
          icon="save"
          data-edit
          :label="t('micplan.save')"
          :disable="ctx.busy.value"
          data-testid="micplan-save"
          @click="ctx.actions.saveConfig()"
        />
        <q-btn
          outline
          color="primary"
          no-caps
          icon="cloud_download"
          :label="t('micplan.fetch')"
          :disable="ctx.busy.value || !form.utility_id"
          data-testid="micplan-fetch"
          @click="ctx.actions.fetchRundown()"
        />
      </div>

      <div
        v-if="plan"
        class="text-caption q-mb-md"
        data-testid="micplan-status"
      >
        <span v-if="plan.last_fetch.pending">
          {{ t('micplan.fetching') }}
          <span
            v-if="ctx.fetchStalled.value"
            class="text-warning"
            data-testid="micplan-fetch-stalled"
          >{{ t('micplan.fetchStalled') }}</span>
        </span>
        <span
          v-else-if="plan.last_fetch.ok === false && plan.last_fetch.code === 'rundown_missing'"
          class="text-negative"
          data-testid="micplan-rundown-missing"
        >{{ t('micplan.rundownMissing') }}</span>
        <span
          v-else-if="plan.last_fetch.ok === false"
          class="text-negative"
        >{{ t('micplan.fetchFailed') }}: {{ plan.last_fetch.error }}</span>
        <span v-else-if="plan.snapshot.song_count">
          {{ t('micplan.songsRead', { n: plan.snapshot.song_count }) }}
        </span>
        <span
          v-else
          class="text-grey-7"
        >{{ t('micplan.noRundown') }}</span>
        <div
          v-if="plan.snapshot.loaded === false"
          class="text-warning"
        >
          {{ t('micplan.notLoaded') }}
        </div>
        <div
          v-if="plan.snapshot.missing_fields?.length"
          class="text-warning"
        >
          {{ t('micplan.missingFields', { names: plan.snapshot.missing_fields.join(', ') }) }}
        </div>
      </div>
    </div>
  </section>
</template>

<script setup>
import { computed, inject } from 'vue';
import { useI18n } from 'vue-i18n';

const props = defineProps({
  collapsed: { type: Boolean, default: false },
});
defineEmits(['update:collapsed']);

const { t } = useI18n();
const ctx = inject('micplan');
const plan = ctx.plan;
const form = ctx.form;
const selectedUtility = ctx.selectedUtility;

const configured = computed(
  () => plan.value?.utility_id && plan.value?.snapshot.song_count,
);
const summary = computed(() => {
  const p = plan.value;
  if (!p) return '';
  const util = p.utilities.find((u) => u.id === p.utility_id);
  const run = p.snapshot.rundowns?.find((r) => r.id === p.rundown_id);
  const instruments = p.config.roles?.length || 0;
  return [
    `${t('micplan.connLink')}: ${util?.name || '—'}`,
    `${t('micplan.connRundown')}: ${run?.title || p.rundown_id || '—'}`,
    `${p.snapshot.song_count} ${t('micplan.connSongs')}`,
    `${instruments} ${t('micplan.connInstruments')}`,
  ].join(' · ');
});
</script>
