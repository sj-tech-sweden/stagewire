<template>
  <!-- Set ONE RDM device's DMX start address to a fixture's patch address (Link protocol 36).
       The operator picks the fixture: Stagewire never guesses which device is which fixture. Only
       fixtures on the device's own universe that no RDM device answers for yet are offered, and
       the confirm names the device, where it is now and where it will go. The address comes from
       the patch (the API reads it from the fixture), so there is nothing to type. -->
  <q-dialog
    :model-value="modelValue"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card
      style="width: 520px; max-width: 95vw"
      data-testid="lighting-rdm-set-dialog"
    >
      <q-card-section class="text-h6">
        {{ t('lightingRdm.set.title') }}
      </q-card-section>
      <q-card-section
        v-if="device"
        class="q-pt-none"
      >
        <div class="text-caption text-grey-7">
          {{ t('lightingRdm.set.device') }}
        </div>
        <div data-testid="lighting-rdm-set-device">
          {{ deviceName }} · {{ device.uid }}
        </div>
        <div class="q-mb-md">
          {{ t('lightingRdm.set.now', { at: `${universe}/${device.address}` }) }}
        </div>

        <div
          v-if="!candidates.length"
          class="text-grey-7"
          data-testid="lighting-rdm-set-none"
        >
          {{ t('lightingRdm.set.none') }}
        </div>
        <q-select
          v-else
          v-model="fixtureId"
          :options="options"
          emit-value
          map-options
          outlined
          dense
          :label="t('lightingRdm.set.fixture')"
          data-testid="lighting-rdm-set-fixture"
        />

        <template v-if="fixture">
          <div
            class="q-mt-md text-weight-medium"
            data-testid="lighting-rdm-set-target"
          >
            {{ t('lightingRdm.set.confirm', { from: `${universe}/${device.address}`, to: patchText(fixture) }) }}
          </div>
          <div
            v-if="device.footprint && device.footprint !== fixture.footprint"
            class="text-caption text-warning q-mt-xs"
            data-testid="lighting-rdm-set-footprint"
          >
            {{ t('lightingRdm.set.footprint', { device: device.footprint, patch: fixture.footprint }) }}
          </div>
          <div
            v-if="clashes.length"
            class="text-caption text-warning q-mt-xs"
            data-testid="lighting-rdm-set-clash"
          >
            {{ t('lightingRdm.set.clash', { names: clashes.join(', ') }) }}
          </div>
          <div class="text-caption text-grey-7 q-mt-sm">
            {{ t('lightingRdm.set.hint') }}
          </div>
        </template>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn
          v-close-popup
          flat
          no-caps
          :label="t('common.cancel')"
        />
        <q-btn
          unelevated
          no-caps
          color="primary"
          :label="t('lightingRdm.set.go')"
          :disable="!fixture"
          data-testid="lighting-rdm-set-go"
          @click="go"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  // The RDM device row from the report (uid, port_address, address, footprint, labels ...)
  device: { type: Object, default: null },
  // Its universe in the report: { number, fixtures, devices }
  uni: { type: Object, default: null },
});
const emit = defineEmits(['update:modelValue', 'confirm']);
const { t } = useI18n();

const fixtureId = ref(null);
watch(
  () => [props.modelValue, props.device?.uid],
  () => {
    // Preselect only when exactly one fixture could be meant; the operator still confirms.
    fixtureId.value = candidates.value.length === 1 ? candidates.value[0].id : null;
  },
);

const universe = computed(() => props.uni?.number ?? '');
const deviceName = computed(() => {
  const d = props.device || {};
  const name = [d.manufacturer, d.model].filter(Boolean).join(' ') || d.uid;
  return d.label && d.label !== name ? `${name} "${d.label}"` : name;
});

// Fixtures with no RDM device at their address (status "missing"): the only ones a stray device
// could be meant for. A fixture that already has its device is never offered.
const candidates = computed(() =>
  (props.uni?.fixtures || []).filter((f) => f.status === 'missing'),
);
const patchText = (f) => `${f.universe}/${f.address}${f.last && f.last !== f.address ? `-${f.last}` : ''}`;
const options = computed(() =>
  candidates.value.map((f) => ({ value: f.id, label: `${f.label} · ${patchText(f)}` })),
);
const fixture = computed(() => candidates.value.find((f) => f.id === fixtureId.value) || null);

// Other RDM devices whose channels the device would run into at the new address.
const clashes = computed(() => {
  const f = fixture.value;
  const d = props.device;
  if (!f || !d) return [];
  const first = f.address;
  const last = f.address + (d.footprint || f.footprint) - 1;
  return (props.uni?.devices || [])
    .filter((o) => o.uid !== d.uid && o.address != null && !o.error)
    .filter((o) => o.address <= last && (o.last ?? o.address) >= first)
    .map((o) => o.label || [o.manufacturer, o.model].filter(Boolean).join(' ') || o.uid);
});

function go() {
  if (!fixture.value) return;
  emit('confirm', { device: props.device, fixture: fixture.value });
  emit('update:modelValue', false);
}
</script>
