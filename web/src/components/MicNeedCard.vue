<template>
  <div data-testid="micneed">
    <div class="text-subtitle2 q-mb-xs">
      {{ t('micplan.need.title') }}
    </div>
    <div class="text-caption text-grey-7 q-mb-sm">
      {{ t('micplan.need.hint') }}
    </div>

    <!-- The house rules. They are per channel list and change the count below straight away. -->
    <div
      class="row q-col-gutter-sm q-mb-sm"
      data-testid="micneed-rules"
    >
      <NumberField
        v-model="rules.gap_songs"
        live
        nullable
        integer
        class="col-6 col-sm-3"
        :min="0"
        :max="10"
        :disable="busy"
        :label="t('micplan.need.gap')"
        data-testid="micneed-gap"
        @commit="saveRules"
      >
        <q-tooltip>{{ t('micplan.need.gapHint') }}</q-tooltip>
      </NumberField>
      <NumberField
        v-model="capText"
        live
        nullable
        integer
        class="col-6 col-sm-3"
        :min="1"
        :max="20"
        :disable="busy"
        :label="t('micplan.need.cap')"
        :placeholder="t('micplan.need.noLimit')"
        data-testid="micneed-cap"
        @commit="saveRules"
      >
        <q-tooltip>{{ t('micplan.need.capHint') }}</q-tooltip>
      </NumberField>
      <NumberField
        v-model="rules.spare_mics"
        live
        nullable
        integer
        class="col-6 col-sm-3"
        :min="0"
        :max="50"
        :disable="busy"
        :label="t('micplan.need.spareMics')"
        data-testid="micneed-spare-mics"
        @commit="saveRules"
      />
      <NumberField
        v-model="rules.spare_percent"
        live
        nullable
        integer
        class="col-6 col-sm-3"
        :min="0"
        :max="100"
        suffix="%"
        :disable="busy"
        :label="t('micplan.need.sparePercent')"
        data-testid="micneed-spare-percent"
        @commit="saveRules"
      />
      <div class="col-12">
        <q-toggle
          v-model="rules.allow_change"
          :disable="busy"
          :label="t('micplan.need.allowChange')"
          data-testid="micneed-allow-change"
          @update:model-value="saveRules"
        />
        <div class="text-caption text-grey-7">
          {{ t('micplan.need.allowChangeHint') }}
        </div>
      </div>
    </div>

    <div
      v-if="!need?.available"
      class="text-caption text-grey-7 q-mb-md"
      data-testid="micneed-empty"
    >
      {{ t('micplan.need.empty') }}
    </div>
    <template v-else>
      <!-- The answer: three numbers that add up, and how it compares with the mics you have. -->
      <div class="row q-col-gutter-sm q-mb-sm">
        <div class="col-4">
          <q-card
            flat
            bordered
            class="need-tile"
          >
            <div
              class="need-number"
              data-testid="micneed-needed"
            >
              {{ need.needed }}
            </div>
            <div class="text-caption">
              {{ t('micplan.need.needed') }}
            </div>
          </q-card>
        </div>
        <div class="col-4">
          <q-card
            flat
            bordered
            class="need-tile"
          >
            <div
              class="need-number"
              data-testid="micneed-spares"
            >
              +{{ need.spares }}
            </div>
            <div class="text-caption">
              {{ t('micplan.need.spares') }}
            </div>
          </q-card>
        </div>
        <div class="col-4">
          <q-card
            flat
            bordered
            class="need-tile need-total"
          >
            <div
              class="need-number"
              data-testid="micneed-total"
            >
              {{ need.total }}
            </div>
            <div class="text-caption">
              {{ t('micplan.need.total') }}
            </div>
          </q-card>
        </div>
      </div>
      <div class="text-caption text-grey-7 q-mb-xs">
        {{ t('micplan.need.compare', { people: need.one_per_person, own: need.own_mics }) }}
      </div>
      <q-banner
        :class="need.missing ? 'bg-orange-2 text-orange-10' : 'bg-green-1 text-green-10'"
        dense
        rounded
        class="q-mb-sm"
        data-testid="micneed-pool"
      >
        {{
          need.missing
            ? t('micplan.need.poolMissing', { pool: need.pool, missing: need.missing })
            : t('micplan.need.poolOk', { pool: need.pool })
        }}
      </q-banner>
      <div
        v-if="!need.exact"
        class="text-caption text-orange-9 q-mb-sm"
      >
        {{ t('micplan.need.notExact') }}
      </div>

      <!-- Per mic type, with who shares which mic -->
      <q-expansion-item
        v-for="entry in need.types"
        :key="entry.type"
        dense
        dense-toggle
        class="q-mb-xs need-type"
        :data-testid="`micneed-type-${entry.type}`"
      >
        <template #header>
          <q-item-section>
            <q-item-label>
              {{ t(`micplan.need.types.${entry.type}`) }}
              <span class="text-grey-7">
                · {{ t('micplan.need.peopleCount', { n: entry.people }) }}
              </span>
            </q-item-label>
          </q-item-section>
          <q-item-section side>
            <q-badge
              color="primary"
              :label="t('micplan.need.micsCount', { n: entry.needed })"
            />
          </q-item-section>
        </template>
        <div class="q-pa-sm text-body2">
          <div
            v-for="(group, i) in entry.mics"
            :key="i"
          >
            <strong>{{ t('micplan.need.micN', { n: i + 1 }) }}</strong>
            {{ group.join(', ') }}
          </div>
          <div
            v-if="entry.needed > entry.lower_bound"
            class="text-caption text-grey-7 q-mt-xs"
          >
            {{ t('micplan.need.lowerBound', { n: entry.lower_bound }) }}
          </div>
        </div>
      </q-expansion-item>
    </template>
  </div>
</template>

<script setup>
// "How many microphones does the show need?" (api micplan/micneed.py). It shows the count the
// server calculated from the rundown, and edits the per-list rules (a person's mic type is chosen on the People cards). It
// stores nothing itself: every change is sent up as a config block (`save`), which the panel sends
// with the stored connection settings, so a half-typed field name elsewhere is never saved with it.
import { computed, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import NumberField from '@/components/NumberField.vue';

const props = defineProps({
  plan: { type: Object, default: null },
  busy: { type: Boolean, default: false },
});
const emit = defineEmits(['save']);
const { t } = useI18n({ useScope: 'global' });

const need = computed(() => props.plan?.need || null);

const DEFAULTS = { gap_songs: 1, max_people_per_mic: null, allow_change: false, spare_mics: 0, spare_percent: 0 };
const rules = reactive({ ...DEFAULTS });
// the cap is typed as text so an empty field can mean "no limit"
const capText = ref('');
function seed() {
  Object.assign(rules, DEFAULTS, props.plan?.config?.need || {});
  capText.value = rules.max_people_per_mic ? String(rules.max_people_per_mic) : '';
}
seed();
// Pick up the server's copy when it changed (another client, or our own save came back). Compared
// by value: every reload of the plan (the realtime re-read after a rundown fetch, say) brings a new
// but equal object, and re-seeding on that threw away a number the user was still typing, so its
// change event never fired and the edit was lost.
watch(() => JSON.stringify(props.plan?.config?.need || {}), seed);

const num = (v, min, max) => Math.min(max, Math.max(min, Math.floor(Number(v) || 0)));
function saveRules() {
  const cap = Number(capText.value);
  emit('save', {
    need: {
      gap_songs: num(rules.gap_songs, 0, 10),
      max_people_per_mic: cap >= 1 ? num(cap, 1, 20) : null,
      allow_change: rules.allow_change,
      spare_mics: num(rules.spare_mics, 0, 50),
      spare_percent: num(rules.spare_percent, 0, 100),
    },
  });
}

</script>

<style scoped>
.need-tile {
  text-align: center;
  padding: 8px 4px;
}
.need-total {
  border-color: var(--q-primary);
}
.need-number {
  font-size: 1.9rem;
  font-weight: 600;
  line-height: 1.1;
}
</style>
