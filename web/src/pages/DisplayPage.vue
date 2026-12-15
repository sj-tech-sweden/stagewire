<template>
  <div
    class="display-screen"
    data-testid="display-page"
  >
    <div
      v-if="mode === 'pairing'"
      class="display-pair column items-center justify-center"
    >
      <div class="display-pair-title">
        {{ t('display.pair.title') }}
      </div>
      <div
        class="display-pair-code"
        data-testid="display-code"
      >
        {{ code || '------' }}
      </div>
      <img
        v-if="qr"
        :src="qr"
        alt=""
        class="display-qr"
        data-testid="display-qr"
      >
      <div class="display-pair-hint">
        {{ expired ? t('display.pair.expired') : t('display.pair.hint') }}
      </div>
      <ol class="display-pair-steps">
        <li>{{ t('display.pair.step1') }}</li>
        <li>{{ t('display.pair.step2', { code: code || '------' }) }}</li>
      </ol>
      <div class="display-pair-actions row q-gutter-sm justify-center">
        <q-btn
          outline
          no-caps
          icon="content_copy"
          :label="t('display.pair.copyCode')"
          :disable="!code"
          data-testid="display-copy-code"
          @click="copyText(code)"
        />
        <q-btn
          outline
          no-caps
          icon="link"
          :label="t('display.pair.copyAddress')"
          data-testid="display-copy-address"
          @click="copyText(displayAddress)"
        />
      </div>
      <div
        class="display-pair-address"
        data-testid="display-address"
      >
        {{ t('display.pair.addressHint') }} <strong>{{ displayAddress }}</strong>
      </div>
      <q-btn
        v-if="expired"
        color="primary"
        no-caps
        :label="t('display.pair.refresh')"
        data-testid="display-refresh-code"
        @click="startPairing"
      />
    </div>
    <div
      v-else
      class="display-paired column no-wrap"
    >
      <div
        v-if="!online"
        class="display-offline"
        data-testid="display-offline"
      >
        {{ t('display.offline') }}
      </div>
      <div class="display-name">
        {{ config?.screen?.name }}
      </div>
      <div
        class="display-grid"
        data-testid="display-grid"
      >
        <DisplayWidget
          v-for="(widget, index) in widgets"
          :key="`${widget.type}-${index}`"
          :type="widget.type"
          :span="widget.span"
          :source="widget.source"
          :planning="planning"
          :live="liveFor(widget.type)"
          :fields="widget.fields || []"
          :scope="widget.scope || 'all'"
          :follow="widget.follow === true"
          :max-songs="Number.isInteger(widget.max_songs) ? widget.max_songs : null"
        />
      </div>
    </div>
    <div
      v-for="banner in banners"
      :key="banner.id"
      class="display-banner"
      :class="`tone-${banner.tone}`"
      data-testid="display-banner"
    >
      <span class="display-banner-text">{{ banner.text }}</span>
      <q-btn
        flat
        dense
        no-caps
        :label="t('display.banner.dismiss')"
        @click="dismissBanner(banner.id)"
      />
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import QRCode from 'qrcode';
import { api } from '@/boot/api';
import { useDisplaySocket } from '@/composables/useDisplaySocket';
import DisplayWidget from '@/components/display/DisplayWidget.vue';
import { liveForType } from '@/utils/displayLive';
import { applyLocale, getBrowserLocale } from '@/i18n';

// The public screen (issue #199). No login: the screen's device token, generated here and kept in
// localStorage, is its identity. Until it is claimed the screen shows a pairing code; afterwards
// it renders the view the server sends. The last view is cached locally, so a screen that loses
// its connection keeps showing it and resyncs when the socket comes back.
const DEVICE_KEY = 'sw_display_token';
const SNAPSHOT_KEY = 'sw_display_snapshot';
const HEARTBEAT_MS = 15000;

const { t } = useI18n();
const $q = useQuasar();
const mode = ref('pairing');
const code = ref('');
const qr = ref('');
const expiresAt = ref(null);
const now = ref(Date.now());
const config = ref(null);
// The latest live sections (ontime, shure) from Link, as sent with the config and as they change.
const live = ref({});
const online = ref(true);
const banners = ref([]);

// The address an operator's device (or a kiosk's browser) opens to get a pairing code.
const displayAddress = `${window.location.origin}/display`;

async function copyText(value) {
  if (!value) return;
  try {
    await navigator.clipboard.writeText(value);
  } catch {
    // Plain-HTTP LAN pages have no clipboard API: select the text instead of failing silently.
    const area = document.createElement('textarea');
    area.value = value;
    document.body.appendChild(area);
    area.select();
    document.execCommand('copy');
    area.remove();
  }
  $q.notify({ type: 'positive', message: t('display.pair.copied') });
}

// The screen has no user, so its language is a per-screen setting that arrives in the config
// (``screen.locale``: "en", "sv" or "auto"). "auto" (and the pairing screen, which has no config
// yet) follows the browser's language. We use applyLocale, which, unlike setLocale, does not write
// localStorage ``sw_locale``: an operator previewing /display in their own browser keeps their
// saved preference, and we put their language back when this page is left.
const savedLocale = localStorage.getItem('sw_locale');
const screenLocale = computed(() => config.value?.screen?.locale || 'auto');
watch(
  screenLocale,
  (value) => applyLocale(value === 'auto' ? getBrowserLocale() || 'en' : value),
  { immediate: true },
);

const expired = computed(() => !!expiresAt.value && Date.parse(expiresAt.value) < now.value);
const widgets = computed(() => config.value?.grid?.widgets || []);
const planning = computed(() => config.value?.planning || []);

function liveFor(type) {
  return liveForType(type, live.value);
}

function deviceToken() {
  let token = localStorage.getItem(DEVICE_KEY);
  if (!token) {
    const bytes = new Uint8Array(24);
    crypto.getRandomValues(bytes);
    token = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
    localStorage.setItem(DEVICE_KEY, token);
  }
  return token;
}

const token = deviceToken();

// Keep whichever copy of each live section is newer. A config can be built before a timer message
// and still arrive after it, so the config's snapshot must not overwrite a newer section.
function mergeLive(current, incoming) {
  const merged = { ...current };
  for (const [section, data] of Object.entries(incoming || {})) {
    const existing = merged[section];
    if (!existing || (data?.received_at ?? 0) >= (existing?.received_at ?? 0)) merged[section] = data;
  }
  return merged;
}

function cacheConfig(payload) {
  config.value = payload;
  live.value = mergeLive(live.value, payload.live);
  localStorage.setItem(SNAPSHOT_KEY, JSON.stringify(payload));
}

function loadCachedConfig() {
  try {
    const cached = JSON.parse(localStorage.getItem(SNAPSHOT_KEY) || 'null');
    if (cached) config.value = cached;
  } catch {
    /* a damaged cache is just ignored; the server sends the view on connect */
  }
}

const pending = useDisplaySocket('/ws/display/pending', token, onPendingEvent);
const paired = useDisplaySocket('/ws/display', token, onPairedEvent, onPairedStatus);

function onPendingEvent(message) {
  if (message.type === 'display.pending') {
    code.value = message.payload.pairing_code;
    expiresAt.value = message.payload.expires_at;
  }
  if (message.type === 'display.claimed') {
    pending.disconnect();
    enterPaired();
  }
}

function onPairedEvent(message) {
  if (message.type === 'display.config') {
    cacheConfig(message.payload);
    mode.value = 'paired';
  } else if (message.type === 'display.live') {
    const { section } = message.payload;
    let { data } = message.payload;
    // Meter levels go stale within seconds, so they are timed by this screen's own clock: a venue
    // screen's clock can be seconds off the server's, which would grey out every meter (issue #341).
    if (section === 'mixer_levels' && data) data = { ...data, arrived_at: Date.now() };
    live.value = mergeLive(live.value, { [section]: data });
  } else if (message.type === 'display.banner') {
    showBanner(message.payload);
  } else if (message.type === 'display.unpaired') {
    // The operator removed this screen: forget the token and pair again from scratch.
    localStorage.removeItem(DEVICE_KEY);
    localStorage.removeItem(SNAPSHOT_KEY);
    window.location.reload();
  }
}

function onPairedStatus(status) {
  online.value = status === 'open';
  if (status === 'open') sendViewport();
}

function sendViewport() {
  paired.send('display.hello', { viewport: { width: window.innerWidth, height: window.innerHeight } });
}

function enterPaired() {
  mode.value = 'paired';
  paired.connect();
}

function showBanner(payload) {
  banners.value = [...banners.value, payload];
  if (payload.seconds) {
    later(() => dismissBanner(payload.id), payload.seconds * 1000);
  }
}

function dismissBanner(id) {
  banners.value = banners.value.filter((b) => b.id !== id);
}

async function startPairing() {
  try {
    const { data } = await api.post('/display/pairing', { device_token: token });
    if (data.claimed) {
      enterPaired();
      return;
    }
    code.value = data.pairing_code;
    expiresAt.value = data.expires_at;
    qr.value = await QRCode.toDataURL(data.pairing_code, { width: 240, margin: 1 });
    mode.value = 'pairing';
    pending.connect();
  } catch {
    // Offline or the server is down: keep whatever this screen last showed and try again soon.
    if (config.value) enterPaired();
    else later(startPairing, 5000);
  }
}

// Timers this page started itself. Cleared on unmount, so nothing fires after the screen is gone.
const timers = new Set();
function later(fn, ms) {
  const id = setTimeout(() => {
    timers.delete(id);
    fn();
  }, ms);
  timers.add(id);
}

let heartbeat = null;
let ticker = null;
let resizeTimer = null;

function onResize() {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(sendViewport, 400);
}

onMounted(() => {
  loadCachedConfig();
  if (config.value) enterPaired();
  startPairing();
  heartbeat = setInterval(() => paired.send('display.heartbeat'), HEARTBEAT_MS);
  ticker = setInterval(() => (now.value = Date.now()), 15000);
  window.addEventListener('resize', onResize);
});

onUnmounted(() => {
  applyLocale(savedLocale || 'en');
  for (const id of timers) clearTimeout(id);
  timers.clear();
  clearInterval(heartbeat);
  clearInterval(ticker);
  clearTimeout(resizeTimer);
  window.removeEventListener('resize', onResize);
});
</script>

<style scoped>
.display-screen {
  min-height: 100vh;
  background: #0c1114;
  color: #e6f2ef;
  padding: 16px;
  position: relative;
}
.display-pair {
  min-height: 100vh;
  gap: 16px;
  text-align: center;
}
.display-pair-title {
  font-size: clamp(18px, 3vw, 32px);
  opacity: 0.8;
}
.display-pair-code {
  font-family: monospace;
  font-size: clamp(56px, 14vw, 180px);
  font-weight: 700;
  letter-spacing: 0.12em;
  line-height: 1;
}
.display-qr {
  width: min(240px, 60vw);
  background: #fff;
  padding: 8px;
  border-radius: 8px;
}
.display-pair-steps {
  text-align: left;
  opacity: 0.85;
  font-size: clamp(14px, 1.8vw, 20px);
  line-height: 1.6;
}
.display-pair-address {
  font-size: 14px;
  opacity: 0.7;
}
.display-pair-hint {
  max-width: 520px;
  opacity: 0.7;
}
.display-offline {
  background: #5a4300;
  color: #ffe9a8;
  padding: 6px 12px;
  border-radius: 6px;
  margin-bottom: 8px;
  font-size: 14px;
}
.display-name {
  font-size: clamp(20px, 2.6vw, 34px);
  font-weight: 600;
  margin-bottom: 12px;
}
.display-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
@media (max-width: 599px) {
  .display-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
.display-banner {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 24px;
  font-size: clamp(22px, 3.4vw, 44px);
  font-weight: 700;
  z-index: 10;
}
.display-banner.tone-info {
  background: #1e4d6b;
}
.display-banner.tone-warn {
  background: #8a5a00;
}
.display-banner.tone-alert {
  background: #8c1d1d;
}
</style>
