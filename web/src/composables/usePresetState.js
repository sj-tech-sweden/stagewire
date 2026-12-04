import { computed } from 'vue';
import { useI18n } from 'vue-i18n';
import { useMicPlanStore } from '@/stores/micplan';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';

// What the preset controls on the mic tiles, the people cards and the presets card all need, in one
// place: the plan's preset metadata (never the blobs), which mic uses which baseline, and whether a
// capture can be started right now.
export function usePresetState(listId) {
  const store = useMicPlanStore();
  const syncStore = useSyncUtilitiesStore();
  const { t } = useI18n();

  const plan = computed(() => store.plans[listId.value ?? listId] || null);
  const presets = computed(() => plan.value?.presets || {});
  const cfg = computed(
    () =>
      plan.value?.config.presets || {
        enabled: false,
        scope: 24,
        reapply_same: false,
        fade_enabled: false,
        fade_ms: 400,
        fade_sections: ['eq'],
      },
  );
  const busy = computed(() => !!store.busy[listId.value ?? listId]);
  // The live registry (syncUtilities) carries the connected Link's capabilities and is updated by the
  // realtime presence event, so the fade gate reacts to a Link reconnect without a page reload. The
  // plan's own utility list is the fallback when the registry has not been loaded yet.
  const utility = computed(() => {
    const id = plan.value?.utility_id;
    if (!id) return null;
    return (
      syncStore.utilities.find((u) => u.id === id) ||
      plan.value?.utilities.find((u) => u.id === id) ||
      null
    );
  });
  // A capture reads the console, so it needs a connected Link and none already running.
  const canCapture = computed(
    () => !!utility.value?.connected && !busy.value && !presets.value.pending,
  );
  // Fading presets needs Link protocol >= 11 (it carries the fade config and ramps on the console). An
  // older Link ignores the settings and snaps, so the controls are shown but disabled until updated.
  const fadeSupported = computed(() => {
    const protocol = utility.value?.capabilities?.protocol;
    return typeof protocol === 'number' && protocol >= 11;
  });
  const common = computed(() => presets.value.common || null);
  const stored = computed(() => presets.value.people || {});
  const mics = computed(() => (plan.value?.channels || []).filter((c) => c.applicable));
  const micOptions = computed(() =>
    (plan.value?.channels || []).map((c) => ({ label: `${c.label} (#${c.number})`, value: c.id })),
  );

  function when(iso) {
    if (!iso) return '—';
    const date = new Date(iso);
    return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString();
  }

  // Which baseline a mic returns to: its own, the common one if that covers it, or none (then no
  // preset is ever applied on it).
  function micInfo(channel) {
    const own = presets.value.baselines?.[channel.id];
    const selected = cfg.value.common_channel_ids;
    const covered = common.value && (selected == null || selected.includes(channel.id));
    if (own) {
      return {
        state: 'own',
        own: true,
        text:
          t('presets.micOwn', { when: when(own.captured_at) }) +
          (own.stale ? ` · ${t('presets.outOfDate')}` : ''),
      };
    }
    if (covered) return { state: 'common', own: false, text: t('presets.micCommon') };
    return { state: 'none', own: false, text: t('presets.micNone') };
  }

  // The mic to read a person's preset from by default: where the plan put them.
  const defaultMicFor = (person) =>
    person.pin_channel_id || person.accepted_channel_id || mics.value[0]?.id || null;

  return {
    plan,
    presets,
    cfg,
    busy,
    utility,
    canCapture,
    fadeSupported,
    common,
    stored,
    mics,
    micOptions,
    when,
    micInfo,
    defaultMicFor,
  };
}
