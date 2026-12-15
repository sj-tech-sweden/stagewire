<template>
  <section
    class="q-mb-md"
    data-testid="micplan-versions"
  >
    <div class="text-subtitle2 q-mb-xs">
      {{ t('micplan.versions.title') }}
    </div>
    <div class="text-caption text-grey-7 q-mb-sm">
      {{ t('micplan.versions.hint') }}
    </div>

    <!-- Lock: the solver never moves anyone who already has an accepted mic. -->
    <q-toggle
      :model-value="locked"
      :label="t('micplan.versions.lock')"
      :disable="ctx.busy.value"
      data-testid="micplan-lock"
      @update:model-value="(v) => ctx.actions.setLocked(v)"
    />
    <div class="text-caption text-grey-7 q-mb-sm">
      {{ t('micplan.versions.lockHint') }}
    </div>

    <!-- Groups set by hand: one mic, several people. -->
    <div
      v-if="groups.length"
      class="q-mb-sm"
      data-testid="micplan-manual-groups"
    >
      <div class="text-caption text-grey-7">
        {{ t('micplan.versions.groups') }}
      </div>
      <q-chip
        v-for="g in groups"
        :key="g.mic"
        dense
        icon="mic"
        :label="`${g.mic}: ${g.people.join(', ')}`"
        :data-testid="`micplan-manual-group-${g.id}`"
      />
    </div>

    <div class="row items-center q-gutter-sm q-mb-sm">
      <q-input
        v-model="name"
        outlined
        dense
        maxlength="80"
        class="col"
        style="min-width: 180px"
        :label="t('micplan.versions.name')"
        data-testid="micplan-version-name"
        @keyup.enter="save"
      />
      <q-btn
        outline
        no-caps
        icon="bookmark_add"
        :label="t('micplan.versions.save')"
        :disable="ctx.busy.value || !name.trim() || !canSave"
        data-testid="micplan-version-save"
        @click="save"
      />
    </div>
    <div
      v-if="!canSave"
      class="text-caption text-grey-7 q-mb-sm"
    >
      {{ t('micplan.versions.nothingAccepted') }}
    </div>

    <q-list
      v-if="versions.length"
      bordered
      separator
      class="rounded-borders"
    >
      <q-item
        v-for="v in versions"
        :key="v.id"
        :data-testid="`micplan-version-${v.id}`"
      >
        <q-item-section>
          <q-item-label>{{ v.name }}</q-item-label>
          <q-item-label caption>
            {{ t('micplan.versions.meta', { n: Object.keys(v.assignments || {}).length, date: formatDate(v.saved_at) }) }}
          </q-item-label>
        </q-item-section>
        <q-item-section side>
          <div class="row no-wrap q-gutter-xs">
            <q-btn
              flat
              no-caps
              icon="restore"
              :label="t('micplan.versions.restore')"
              :disable="ctx.busy.value"
              :data-testid="`micplan-version-restore-${v.id}`"
              @click="ctx.actions.restoreVersion(v)"
            />
            <q-btn
              flat
              round
              dense
              icon="delete"
              :aria-label="t('micplan.versions.delete')"
              :disable="ctx.busy.value"
              :data-testid="`micplan-version-delete-${v.id}`"
              @click="confirmDelete(v)"
            />
          </div>
        </q-item-section>
      </q-item>
    </q-list>
  </section>
</template>

<script setup>
import { computed, inject, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';

const { t } = useI18n();
const $q = useQuasar();
const ctx = inject('micplan');
const plan = ctx.plan;

const name = ref('');
const locked = computed(() => !!plan.value?.config?.locked);
const versions = computed(() => plan.value?.config?.versions || []);
// Only an accepted plan can be saved: a proposal is not a plan yet. A person on an accepted mic
// is the sign that one exists.
const canSave = computed(() => (plan.value?.people || []).some((p) => p.accepted_channel_id));

// The groups set by hand, as "mic: people", for a quick overview of who shares what.
const groups = computed(() => {
  const byMic = new Map();
  for (const p of plan.value?.people || []) {
    if (!p.manual_channel_id) continue;
    if (!byMic.has(p.manual_channel_id)) byMic.set(p.manual_channel_id, []);
    byMic.get(p.manual_channel_id).push(p.display);
  }
  return [...byMic].map(([id, people]) => ({ id, mic: ctx.channelLabel(id), people }));
});

async function save() {
  const value = name.value.trim();
  if (!value || !canSave.value) return;
  await ctx.actions.saveVersion(value);
  name.value = '';
}
function confirmDelete(version) {
  $q.dialog({
    title: t('micplan.versions.delete'),
    message: t('micplan.versions.deleteConfirm', { name: version.name }),
    cancel: true,
  }).onOk(() => ctx.actions.deleteVersion(version));
}
function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}
</script>
