<template>
  <q-expansion-item
    v-if="isNetworkedDomain"
    dense
    icon="router"
    :label="t('workspace.network.title')"
    data-testid="network-panel"
  >
    <div class="q-gutter-sm q-pa-sm">
      <div class="text-caption text-grey-6">
        {{ t('workspace.network.hint') }}
      </div>
      <q-input
        :model-value="attrs.network_ip || ''"
        dense
        outlined
        placeholder="192.168.1.10"
        :label="t('workspace.network.ip')"
        data-testid="network-ip"
        @change="(v) => save({ attributes: { network_ip: v || null } })"
      />
      <q-btn
        v-if="deviceIpWebUi"
        dense
        flat
        no-caps
        icon="open_in_new"
        color="primary"
        class="q-mb-xs"
        :label="t('workspace.network.openWebUi')"
        :href="deviceIpWebUi"
        target="_blank"
        rel="noopener"
        data-testid="network-open-webui"
      >
        <q-tooltip>{{ t('workspace.network.webUiHint') }}</q-tooltip>
      </q-btn>
      <q-input
        :model-value="attrs.network_subnet || ''"
        dense
        outlined
        placeholder="255.255.255.0"
        :label="t('workspace.network.subnet')"
        data-testid="network-subnet"
        @change="(v) => save({ attributes: { network_subnet: v || null } })"
      />
      <NumberField
        :model-value="attrs.network_vlan"
        nullable
        integer
        :min="0"
        :max="4095"
        :label="t('workspace.network.vlan')"
        data-testid="network-vlan"
        @update:model-value="(v) => save({ attributes: { network_vlan: v } })"
      />
      <q-select
        :model-value="attrs.network_protocols || []"
        dense
        outlined
        multiple
        use-chips
        emit-value
        map-options
        :options="networkProtocols"
        :label="t('workspace.network.protocols')"
        data-testid="network-protocols"
        @update:model-value="(v) => save({ attributes: { network_protocols: v || [] } })"
      />
    </div>
    <template v-if="netbox.isEnabled">
      <q-separator class="q-my-sm" />
      <div class="text-caption text-grey-7 q-mb-xs">
        {{ t('workspace.network.netboxTitle') }}
      </div>
      <div class="row q-gutter-xs items-center q-mb-xs">
        <q-chip
          v-if="attrs.netbox_sync_status"
          :color="netboxStatusColor"
          text-color="white"
          dense
        >
          {{ t(`workspace.network.netboxStatus.${attrs.netbox_sync_status}`) }}
        </q-chip>
        <q-btn
          v-if="netboxUrl"
          dense
          flat
          no-caps
          icon="open_in_new"
          color="primary"
          :label="t('workspace.network.netboxOpen')"
          :href="netboxUrl"
          target="_blank"
          rel="noopener"
        />
      </div>
      <q-banner
        v-if="attrs.netbox_sync_status === 'conflict'"
        dense
        rounded
        class="bg-negative text-white q-mb-sm"
      >
        <template #avatar>
          <q-icon name="warning" />
        </template>
        {{ t('workspace.network.netboxConflict') }}
      </q-banner>
      <!-- VLAN → subnet picker: choose a NetBox VLAN, then a prefix/subnet
           inside it. Selecting the subnet sets the device's NetBox prefix
           and draws available IPs from it. The manual CIDR input below is
           kept as a fallback for subnets not tied to a VLAN. -->
      <q-select
        v-if="!readonly"
        :model-value="selectedVlanId"
        dense
        outlined
        emit-value
        map-options
        clearable
        :options="netboxVlanOptions"
        :label="t('workspace.network.netboxVlan')"
        data-testid="network-netbox-vlan"
        :loading="netboxVlansLoading"
        @focus="loadNetboxVlans"
        @update:model-value="onNetboxVlanChange"
      />
      <q-select
        v-if="!readonly && selectedVlanId"
        :model-value="selectedPrefixId"
        dense
        outlined
        emit-value
        map-options
        clearable
        :options="netboxPrefixOptions"
        :label="t('workspace.network.netboxSubnet')"
        data-testid="network-netbox-subnet"
        :loading="netboxPrefixesLoading"
        @update:model-value="onNetboxPrefixChange"
      />
      <q-input
        v-if="!readonly"
        :model-value="attrs.network_prefix || ''"
        dense
        outlined
        placeholder="10.0.0.0/24"
        :label="t('workspace.network.netboxPrefix')"
        data-testid="network-netbox-prefix"
        @change="(v) => save({ attributes: { network_prefix: v || null } })"
      />
      <div
        v-if="!readonly"
        class="row q-gutter-xs items-center"
      >
        <q-btn
          dense
          outline
          no-caps
          icon="search"
          :label="t('workspace.network.netboxQuery')"
          :loading="netboxQuerying"
          @click="queryNetboxIps()"
        />
        <q-select
          v-if="netbox.availableIps.length"
          v-model="netboxSelectedIp"
          class="col"
          dense
          outlined
          emit-value
          map-options
          :options="netboxIpOptions"
          :label="t('workspace.network.netboxAvailable')"
          data-testid="network-netbox-ip"
        />
        <q-btn
          dense
          flat
          no-caps
          color="primary"
          icon="check"
          :label="t('workspace.network.netboxAssign')"
          :disable="!netboxSelectedIp"
          :loading="netboxAssigning"
          @click="assignNetboxIp"
        />
      </div>
    </template>
  </q-expansion-item>
</template>

<script setup>
// The inspector's network section: protocols, IP/subnet, web UI link and the NetBox VLAN/prefix/IP assignment.
// Split out of DeviceInspector.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import { computed, inject } from 'vue';
import { safeHttpUrl } from '@/utils/safeUrl';
import { DEVICE_INSPECTOR } from '@/components/inspector/context';
import NumberField from '@/components/NumberField.vue';

const {
  assignNetboxIp,
  attrs,
  deviceIpWebUi,
  isNetworkedDomain,
  loadNetboxVlans,
  netbox,
  netboxAssigning,
  netboxIpOptions,
  netboxPrefixOptions,
  netboxPrefixesLoading,
  netboxQuerying,
  netboxSelectedIp,
  netboxStatusColor,
  netboxVlanOptions,
  netboxVlansLoading,
  networkProtocols,
  onNetboxPrefixChange,
  onNetboxVlanChange,
  queryNetboxIps,
  readonly,
  save,
  selectedPrefixId,
  selectedVlanId,
  t,
} = inject(DEVICE_INSPECTOR);
// only an http(s) link opens from here, whatever the synced attribute holds
const netboxUrl = computed(() => safeHttpUrl(attrs.value?.netbox_url));
</script>
