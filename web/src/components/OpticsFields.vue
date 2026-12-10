<template>
  <!-- What a camera's or projector's view needs (#269 phase 4), on the device the plot element is
       linked to: a preset for common kit, and the numbers. When something is missing it says what,
       instead of the view silently not being drawn on the plan or in 3D. -->
  <div
    class="q-mt-sm"
    data-testid="optics-section"
    :data-kind="kind"
  >
    <div class="text-subtitle2">
      {{ t(`optics.title.${kind}`) }}
    </div>
    <div
      v-if="!linkedDevice"
      class="text-caption text-warning"
      data-testid="optics-hint"
    >
      {{ t(`optics.unlinked.${kind}`) }}
    </div>
    <template v-else>
      <div
        v-if="missing.length"
        class="text-caption text-warning"
        data-testid="optics-hint"
      >
        {{ t(`optics.missing.${kind}`, { fields: missing.map((f) => t(`optics.field.${f}`)).join(', ') }) }}
      </div>
      <q-select
        :model-value="null"
        :options="presetOptions"
        emit-value
        map-options
        dense
        outlined
        class="q-mt-xs"
        :label="t(`optics.preset.${kind}`)"
        :disable="readonly"
        data-testid="optics-preset"
        @update:model-value="applyPreset"
      />
      <div class="row q-col-gutter-sm q-mt-xs">
        <template
          v-for="field in fields"
          :key="field"
        >
          <AspectInput
            v-if="field === 'image_aspect_ratio'"
            :model-value="attrs[field] ?? null"
            class="col-6"
            dense
            outlined
            :label="t(`optics.field.${field}`)"
            :disable="readonly"
            :data-testid="`optics-${field}`"
            @update:model-value="(v) => emit('save-linked', { attributes: { [field]: v } })"
          />
          <q-input
            v-else
            :model-value="attrs[field] ?? ''"
            :placeholder="placeholderOf(field)"
            class="col-6"
            dense
            outlined
            type="number"
            min="0"
            step="any"
            :label="t(`optics.field.${field}`)"
            :disable="readonly"
            :data-testid="`optics-${field}`"
            :hint="overriddenHint(field)"
            @change="(v) => emit('save-linked', { attributes: { [field]: v === '' || v == null ? null : Number.isNaN(Number(v)) ? null : Number(v) } })"
          />
        </template>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';
import {
  CAMERA_FIELDS,
  CAMERA_PRESETS,
  PROJECTOR_FIELDS,
  PROJECTOR_PRESETS,
  cameraPreset,
  missingCameraSpecs,
  missingProjectorSpecs,
  presetValues,
  projectorPreset,
} from '@/utils/opticsPresets';
import AspectInput from '@/components/AspectInput.vue';

const props = defineProps({
  kind: { type: String, required: true, validator: (v) => ['camera', 'projector'].includes(v) },
  // the device the plot element is linked to (where the optics are stored), or null
  linkedDevice: { type: Object, default: null },
  // a camera's merged /camera-specs entry (camera, lens and their Stockwire products), if loaded
  cameraSpec: { type: Object, default: null },
  readonly: { type: Boolean, default: false },
});
const emit = defineEmits(['save-linked']);
const { t } = useI18n();

const attrs = computed(() => props.linkedDevice?.attributes || {});
const fields = computed(() => (props.kind === 'camera' ? CAMERA_FIELDS : PROJECTOR_FIELDS));
const presetOptions = computed(() =>
  (props.kind === 'camera' ? CAMERA_PRESETS : PROJECTOR_PRESETS).map((p) => ({ value: p.id, label: t(p.labelKey) })),
);
// A camera's view can be complete without its own numbers (a lens device or a Stockwire product
// fills them), so it is judged on the merged spec when the page has it; a projector on its device.
const missing = computed(() => {
  if (props.kind === 'projector') return missingProjectorSpecs(attrs.value);
  const known = Object.fromEntries(Object.entries(props.cameraSpec || {}).filter(([, v]) => v != null));
  return missingCameraSpecs({ ...attrs.value, ...known });
});
// what applies when the field is empty (a lens or a Stockwire product), as a greyed placeholder
const placeholderOf = (field) => {
  const value = props.cameraSpec?.[field];
  return value != null && attrs.value[field] == null ? String(value) : '';
};

// A camera's Stockwire product wins over the device's own value (api camera_specs._pick), so a
// typed or preset value that differs is not the one the view uses: say so under the field.
const overriddenHint = (field) => {
  const used = props.cameraSpec?.[field];
  const own = attrs.value[field];
  if (props.kind !== 'camera' || props.cameraSpec?.source !== 'stockwire' || used == null || own == null) return '';
  return Number(used) === Number(own) ? '' : t('optics.stockwireWins', { value: used });
};

function applyPreset(id) {
  const preset = props.kind === 'camera' ? cameraPreset(id) : projectorPreset(id);
  if (preset) emit('save-linked', { attributes: presetValues(preset, fields.value) });
}
</script>
