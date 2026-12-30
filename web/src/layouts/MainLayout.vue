<template>
  <q-layout view="hHh Lpr lff">
    <EcHeader
      :title="t('app.name')"
      logo="/logo.png"
      menu-label="Menu"
      @menu="leftDrawerOpen = !leftDrawerOpen"
    >
      <!-- A viewer is read-only everywhere: say so up front instead of letting edits fail -->
      <template #title>
        <q-chip
          v-if="authStore.user && !authStore.canEdit"
          dense
          square
          outline
          icon="visibility"
          class="text-body2"
          data-testid="view-only-badge"
        >
          {{ t('app.viewOnly') }}
          <q-tooltip max-width="280px">
            {{ t('app.viewOnlyHint') }}
          </q-tooltip>
        </q-chip>
      </template>

      <!-- Desktop: inline actions -->
      <div class="gt-xs row items-center no-wrap">
        <EcThemeSwitch
          :model-value="mode"
          :label="t('app.theme.label')"
          :labels="themeLabels"
          @update:model-value="setMode"
        />
        <q-btn-dropdown
          flat
          dense
          icon="language"
          data-testid="language-switcher"
          :label="t(`app.language.${locale}`)"
        >
          <q-list>
            <q-item
              v-for="l in locales"
              :key="l"
              v-close-popup
              clickable
              :data-testid="`lang-${l}`"
              @click="switchLocale(l)"
            >
              <q-item-section>{{ t(`app.language.${l}`) }}</q-item-section>
            </q-item>
          </q-list>
        </q-btn-dropdown>
        <q-btn-dropdown
          flat
          dense
          icon="account_circle"
          :label="userLabel"
        >
          <q-list>
            <q-item
              v-close-popup
              clickable
              data-view-ok
              data-testid="open-signed-in-devices"
              @click="devicesOpen = true"
            >
              <q-item-section avatar>
                <q-icon name="devices" />
              </q-item-section>
              <q-item-section>{{ t('auth.devices.menu') }}</q-item-section>
            </q-item>
            <q-item
              v-close-popup
              clickable
              @click="logout"
            >
              <q-item-section avatar>
                <q-icon name="logout" />
              </q-item-section>
              <q-item-section>{{ t('app.actions.logout') }}</q-item-section>
            </q-item>
            <!-- which release this server runs (APP_VERSION), for support and self-hosters -->
            <q-item
              v-if="serverVersion"
              dense
              data-testid="app-version"
            >
              <q-item-section class="text-caption text-grey-6">
                {{ t('app.version', { version: serverVersion }) }}
              </q-item-section>
            </q-item>
          </q-list>
        </q-btn-dropdown>
      </div>

      <!-- Mobile: collapsed kebab menu -->
      <div class="lt-sm">
        <q-btn-dropdown
          flat
          dense
          round
          icon="more_vert"
        >
          <q-list>
            <q-item
              v-if="isAdmin"
              v-ripple
              clickable
              to="/reports"
              @click="leftDrawerOpen = false"
            >
              <q-item-section avatar>
                <q-icon name="description" />
              </q-item-section>
              <q-item-section>{{ t('reports.title') }}</q-item-section>
            </q-item>
            <q-item
              v-if="isAdmin"
              v-close-popup
              clickable
              @click="goSettings"
            >
              <q-item-section avatar>
                <q-icon name="settings" />
              </q-item-section>
              <q-item-section>{{ t('settings.title') }}</q-item-section>
            </q-item>
            <q-item-label header>
              {{ t('app.theme.label') }}
            </q-item-label>
            <EcThemeOptions
              :model-value="mode"
              :labels="themeLabels"
              @update:model-value="setMode"
            />
            <q-item
              v-for="l in locales"
              :key="l"
              v-close-popup
              clickable
              :data-testid="`lang-drawer-${l}`"
              @click="switchLocale(l)"
            >
              <q-item-section avatar>
                <q-icon name="language" />
              </q-item-section>
              <q-item-section>{{ t(`app.language.${l}`) }}</q-item-section>
            </q-item>
            <q-item
              v-close-popup
              clickable
              data-view-ok
              data-testid="open-signed-in-devices-mobile"
              @click="devicesOpen = true"
            >
              <q-item-section avatar>
                <q-icon name="devices" />
              </q-item-section>
              <q-item-section>{{ t('auth.devices.menu') }}</q-item-section>
            </q-item>
            <q-item
              v-close-popup
              clickable
              @click="logout"
            >
              <q-item-section avatar>
                <q-icon name="logout" />
              </q-item-section>
              <q-item-section>{{ t('app.actions.logout') }}</q-item-section>
            </q-item>
            <!-- which release this server runs (APP_VERSION), for support and self-hosters -->
            <q-item
              v-if="serverVersion"
              dense
              data-testid="app-version"
            >
              <q-item-section class="text-caption text-grey-6">
                {{ t('app.version', { version: serverVersion }) }}
              </q-item-section>
            </q-item>
          </q-list>
        </q-btn-dropdown>
      </div>

      <template #below>
        <OfflineBanner />
      </template>
    </EcHeader>

    <q-drawer
      v-model="leftDrawerOpen"
      :width="220"
      bordered
    >
      <EcSideMenu
        :title="t('app.navigation')"
        :items="pages"
        :path="$route.path"
        @navigate="leftDrawerOpen = false"
      />
    </q-drawer>

    <q-page-container>
      <!-- keyed by job: a page reads its job id once, so going from one job to another (opening a
           copy from the job's own page, #381) must build the page again, not reuse it -->
      <router-view :key="$route.params.jobId || 'page'" />
    </q-page-container>
    <SignedInDevicesDialog v-model="devicesOpen" />
  </q-layout>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import EcHeader from '@sj-tech-sweden/ui/vue/EcHeader.vue'
import EcSideMenu from '@sj-tech-sweden/ui/vue/EcSideMenu.vue'
import EcThemeOptions from '@sj-tech-sweden/ui/vue/EcThemeOptions.vue'
import EcThemeSwitch from '@sj-tech-sweden/ui/vue/EcThemeSwitch.vue'
import { SUPPORTED_LOCALES, setLocale } from '../i18n'
import { useAuthStore } from '@/stores/auth'
import { useThemeStore } from '@/stores/theme'
import { setViewOnly } from '@/utils/viewOnly'
import { useOfflineStore } from '@/stores/offline'
import OfflineBanner from '@/components/offline/OfflineBanner.vue'
import SignedInDevicesDialog from '@/components/SignedInDevicesDialog.vue'
import { api } from '@/boot/api'

const { t, locale } = useI18n({ useScope: 'global' })
const router = useRouter()
const authStore = useAuthStore()
const offline = useOfflineStore()
// A viewer sees every editor with its fields disabled (utils/viewOnly.js). Follows the role live,
// and is cleared when the app shell goes away (sign-out, the crew share view, a screen). Showing
// the offline copy (issue #380) is view-only for everyone: nothing can be saved without network.
watch(
  () => (!!authStore.user && !authStore.canEdit) || offline.active,
  (viewOnly) => setViewOnly(viewOnly),
  { immediate: true },
)
onBeforeUnmount(() => setViewOnly(false))
const themeStore = useThemeStore()

const locales = SUPPORTED_LOCALES
const leftDrawerOpen = ref(false)
// the list of where this account is signed in (user menu)
const devicesOpen = ref(false)
const isAdmin = computed(() => authStore.isAdmin)
const pages = computed(() => [
  { to: '/', label: t('app.nav.jobs'), icon: 'event_note' },
  { to: '/venues', label: t('app.nav.venues'), icon: 'meeting_room' },
  { to: '/labels', label: t('labels.pageTitle'), icon: 'label', attrs: { 'data-testid': 'nav-labels' } },
  isAdmin.value && { to: '/reports', label: t('reports.title'), icon: 'description' },
  isAdmin.value && { to: '/settings', label: t('settings.title'), icon: 'settings' },
  { to: '/sync-utilities', label: t('syncUtilities.title'), icon: 'cloud_sync', attrs: { 'data-testid': 'nav-sync-utilities' } },
].filter(Boolean))
const userLabel = computed(() => authStore.user?.email || t('app.actions.login'))

const mode = computed(() => themeStore.mode)
const themeLabels = computed(() => ({
  light: t('app.theme.light.label'),
  dark: t('app.theme.dark.label'),
  auto: t('app.theme.auto.label'),
}))

function setMode(m) {
  themeStore.setMode(m)
}

function goSettings() {
  router.push('/settings')
}

async function switchLocale(l) {
  setLocale(l)
  locale.value = l
  await authStore.setLanguage(l)
}

// The server's release (api /health/live); empty while unknown or offline, so the item hides.
const serverVersion = ref('')
api
  .get('/health/live')
  .then(({ data }) => (serverVersion.value = data?.version || ''))
  .catch(() => {})

async function logout() {
  await authStore.logout()
  router.replace('/login')
}
</script>
