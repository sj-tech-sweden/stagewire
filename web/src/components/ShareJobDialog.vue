<template>
  <q-dialog
    :model-value="modelValue"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card
      style="width: 360px; max-width: 92vw"
      data-view-ok
    >
      <q-card-section class="row items-center">
        <div class="text-h6">
          {{ t('workspace.share.dialogTitle') }}
        </div>
        <q-space />
        <q-btn
          icon="close"
          flat
          round
          dense
          @click="emit('update:modelValue', false)"
        />
      </q-card-section>

      <q-card-section>
        <p class="text-caption text-grey-7 q-mt-none">
          {{ t('workspace.share.dialogHint') }}
        </p>

        <!-- a link that assigns assets is a write a viewer does not have: editors only; and only
             while Stockwire is on, since that is what it assigns -->
        <q-toggle
          v-if="auth.canEdit && stockwire.isEnabled"
          v-model="allowAssetBinding"
          :label="t('workspace.share.allowAssetBinding')"
          class="q-mb-sm"
          :disable="loading"
          data-testid="share-allow-asset-binding"
        />
        <div class="text-caption text-grey-6 q-mb-sm">
          {{ t('workspace.share.permissionLinkWarning') }}
        </div>

        <!-- How long the link works. Empty = the server default; 0 = never expires. -->
        <q-input
          v-model="lifetimeHours"
          type="number"
          min="0"
          :max="MAX_LIFETIME_HOURS"
          step="1"
          dense
          outlined
          debounce="500"
          :label="t('workspace.share.lifetime')"
          :placeholder="t('workspace.share.lifetimeDefault')"
          :hint="t('workspace.share.lifetimeHint', { max: MAX_LIFETIME_HOURS })"
          :error="lifetimeInvalid"
          :error-message="lifetimeNeverRefused
            ? t('workspace.share.lifetimeNeverEditorsOnly')
            : t('workspace.share.lifetimeInvalid', { max: MAX_LIFETIME_HOURS })"
          :disable="loading"
          class="q-mb-md"
          data-testid="share-lifetime"
        />
        <div
          v-if="lifetimeNever"
          class="text-caption text-warning q-mb-sm"
          data-testid="share-lifetime-never"
        >
          {{ t('workspace.share.lifetimeNever') }}
        </div>

        <div
          v-if="error"
          class="text-negative text-caption q-mb-sm"
        >
          {{ error }}
        </div>

        <q-btn
          color="primary"
          unelevated
          no-caps
          icon="qr_code_2"
          class="full-width"
          :label="t('workspace.share.createLink')"
          :loading="loading"
          :disable="lifetimeInvalid"
          data-testid="share-create"
          @click="mint(allowAssetBinding)"
        />

        <div
          v-if="loading || link"
          class="text-center q-py-md"
        >
          <q-spinner
            v-if="loading"
            color="primary"
            size="2rem"
          />
          <img
            v-else-if="qrDataUrl"
            :src="qrDataUrl"
            alt="QR code"
            style="width: 200px; height: 200px"
            data-testid="share-qr"
          >
        </div>

        <q-input
          v-if="link"
          :model-value="link"
          readonly
          :disable="loading || !link"
          dense
          outlined
          class="q-mb-sm"
          data-testid="share-link"
        >
          <template #append>
            <q-btn
              flat
              round
              icon="content_copy"
              :label="$q.screen.lt.sm ? '' : t('workspace.share.copyLink')"
              :disable="loading || !link"
              data-testid="share-copy"
              @click="copy"
            />
          </template>
        </q-input>
        <div
          v-if="link"
          class="text-caption text-grey-6 text-center"
        >
          {{ t('workspace.share.qrHint') }}
        </div>
      </q-card-section>

      <!-- Links that still work, so one can be taken back (a viewer may revoke only their own). -->
      <q-card-section class="q-pt-none">
        <div class="row items-center q-mb-xs">
          <div class="text-subtitle2">
            {{ t('workspace.share.activeLinks') }}
          </div>
          <q-space />
          <q-btn
            v-if="auth.canEdit"
            flat
            dense
            no-caps
            color="negative"
            :label="t('workspace.share.revokeAll')"
            data-testid="share-revoke-all"
            @click="confirmRevokeAll"
          />
        </div>
        <div
          v-if="!links.length"
          class="text-caption text-grey-6"
          data-testid="share-links-empty"
        >
          {{ t('workspace.share.noActiveLinks') }}
        </div>
        <q-list
          v-else
          dense
          separator
          data-testid="share-links"
        >
          <q-item
            v-for="item in links"
            :key="item.id"
            :data-testid="`share-link-row-${item.id}`"
          >
            <q-item-section>
              <q-item-label>
                {{ item.expires_at
                  ? t('workspace.share.expires', { when: formatWhen(item.expires_at) })
                  : t('workspace.share.neverExpires') }}
                <q-badge
                  v-if="item.can_bind_assets"
                  color="orange"
                  class="q-ml-xs"
                  :label="t('workspace.share.assignsAssets')"
                />
              </q-item-label>
              <q-item-label caption>
                {{ t('workspace.share.madeBy', {
                  who: item.mine ? t('workspace.share.you') : (item.created_by || '?'),
                  when: formatWhen(item.created_at),
                }) }}
              </q-item-label>
            </q-item-section>
            <q-item-section
              v-if="item.can_revoke"
              side
            >
              <q-btn
                flat
                dense
                no-caps
                color="negative"
                :label="t('workspace.share.revoke')"
                :data-testid="`share-revoke-${item.id}`"
                @click="revoke(item)"
              />
            </q-item-section>
          </q-item>
        </q-list>
        <div class="text-caption text-grey-6 q-mt-xs">
          {{ t('workspace.share.revokeHint') }}
        </div>
      </q-card-section>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import QRCode from 'qrcode';
import { api } from '@/boot/api';
import { useAuthStore } from '@/stores/auth';
import { useStockwireStore } from '@/stores/stockwire';
import { i18n } from '@/i18n';

const { t } = useI18n();
const $q = useQuasar();

const auth = useAuthStore();
const stockwire = useStockwireStore();
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  jobId: { type: String, required: true },
});
const emit = defineEmits(['update:modelValue']);

const loading = ref(false);
const error = ref('');
const link = ref('');
const qrDataUrl = ref('');
const allowAssetBinding = ref(false);
// Link lifetime in hours as typed ('' = the server's default). The API takes minutes, 0 = never
// expires, at most 30 days; mirror that limit here so an out-of-range value is explained instead
// of failing as a generic error.
const MAX_LIFETIME_HOURS = 720;
const lifetimeHours = ref('');
const lifetimeValue = computed(() => {
  const raw = lifetimeHours.value;
  if (raw === '' || raw === null || raw === undefined) return { ttl: undefined, valid: true };
  const hours = Number(raw);
  if (!Number.isFinite(hours) || hours < 0 || hours > MAX_LIFETIME_HOURS) {
    return { ttl: undefined, valid: false };
  }
  return { ttl: Math.round(hours * 60), valid: true };
});
// Only editors may make a link that never expires (it cannot run out on its own).
const lifetimeNeverRefused = computed(
  () => !auth.canEdit && lifetimeValue.value.valid && lifetimeValue.value.ttl === 0,
);
const lifetimeInvalid = computed(() => !lifetimeValue.value.valid || lifetimeNeverRefused.value);
const lifetimeNever = computed(
  () => auth.canEdit && lifetimeValue.value.valid && lifetimeValue.value.ttl === 0,
);
const links = ref([]);
const shownId = ref('');
let mintGeneration = 0;
let restoringPreference = false;

const preferenceKey = () => `sw_share_asset_binding:${props.jobId}`;
const lifetimeKey = () => `sw_share_lifetime:${props.jobId}`;

watch(
  () => [props.modelValue, props.jobId],
  async ([open]) => {
    if (!open) {
      mintGeneration += 1;
      loading.value = false;
      return;
    }
    clearShown();
    restoringPreference = true;
    allowAssetBinding.value =
      auth.canEdit && stockwire.isEnabled && localStorage.getItem(preferenceKey()) === 'true';
    lifetimeHours.value = localStorage.getItem(lifetimeKey()) ?? '';
    restoringPreference = false;
    // Opening the dialog makes no link: every link is listed and stays live until it expires or
    // is revoked, so one is made only when asked for ("Create link").
    await loadLinks();
  },
);

function clearShown() {
  mintGeneration += 1;
  loading.value = false;
  link.value = '';
  qrDataUrl.value = '';
  error.value = '';
}

async function loadLinks() {
  try {
    const { data } = await api.get(`/jobs/${props.jobId}/share-links`);
    links.value = data.items || [];
  } catch {
    links.value = [];
  }
}

function formatWhen(iso) {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

async function revoke(item) {
  try {
    await api.delete(`/jobs/${props.jobId}/share-links/${item.id}`);
    $q.notify({ type: 'positive', message: t('workspace.share.revoked') });
    if (shownId.value === item.id) clearShown();
  } catch {
    $q.notify({ type: 'negative', message: t('workspace.share.revokeFailed') });
  }
  await loadLinks();
}

function confirmRevokeAll() {
  $q.dialog({
    title: t('workspace.share.revokeAll'),
    message: t('workspace.share.revokeAllConfirm'),
    cancel: true,
    ok: { label: t('workspace.share.revokeAll'), color: 'negative', 'data-testid': 'share-revoke-all-ok' },
  }).onOk(async () => {
    try {
      await api.post(`/jobs/${props.jobId}/share-links/revoke-all`);
      clearShown();
      $q.notify({ type: 'positive', message: t('workspace.share.revokedAll') });
    } catch {
      $q.notify({ type: 'negative', message: t('workspace.share.revokeFailed') });
    }
    await loadLinks();
  });
}

watch(
  allowAssetBinding,
  (enabled) => {
    if (restoringPreference) return;
    localStorage.setItem(preferenceKey(), String(enabled));
    clearShown();
  },
  { flush: 'sync' },
);

// A shown link keeps the settings it was made with, so changing a setting hides it: the next
// "Create link" makes one with the new settings.
watch(lifetimeHours, (value) => {
  if (restoringPreference) return;
  localStorage.setItem(lifetimeKey(), String(value ?? ''));
  clearShown();
});

async function mint(canBindAssets) {
  if (lifetimeInvalid.value) return;
  const generation = ++mintGeneration;
  loading.value = true;
  error.value = '';
  qrDataUrl.value = '';
  link.value = '';
  try {
    // The link carries the creator's current UI locale, so a crew member opens it in that
    // language regardless of their own device/browser default (see the share token + mobile-view).
    const { data } = await api.post(`/jobs/${props.jobId}/share`, null, {
      params: {
        locale: i18n.global.locale.value,
        allow_asset_binding: canBindAssets,
        // Omitted when empty so the server's SHARE_TOKEN_TTL_MINUTES default applies.
        ...(lifetimeValue.value.ttl === undefined ? {} : { ttl_minutes: lifetimeValue.value.ttl }),
      },
    });
    if (generation !== mintGeneration) return;
    // The app uses history-mode routing, so the share link is a normal path (not a hash).
    const url = `${window.location.origin}/jobs/${props.jobId}/view?token=${encodeURIComponent(data.token)}`;
    const qr = await QRCode.toDataURL(url, { width: 240, margin: 1 });
    if (generation !== mintGeneration) return;
    link.value = url;
    qrDataUrl.value = qr;
    shownId.value = data.id;
    void loadLinks();
  } catch {
    if (generation === mintGeneration) error.value = t('workspace.share.invalidOrExpired');
  } finally {
    if (generation === mintGeneration) loading.value = false;
  }
}

async function copy() {
  try {
    await navigator.clipboard.writeText(link.value);
    $q.notify({ type: 'positive', message: t('workspace.share.linkCopied') });
  } catch {
    $q.notify({ type: 'negative', message: t('workspace.share.copyLink') });
  }
}
</script>
