<template>
  <div class="row items-center q-gutter-sm q-mb-sm">
    <EcStatusChip
      :tone="simple ? 'neutral' : 'info'"
      data-testid="console-source"
    >
      {{ simple ? t("console.sourceNone") : t(`console.source.${summary?.source}`) }}
    </EcStatusChip>
    <span
      v-if="summary?.profile?.name"
      class="text-subtitle2"
    >{{ summary.profile.name }}</span>
  </div>
  <div
    v-if="simple"
    class="text-grey-6 q-mb-sm"
    data-testid="console-simple-note"
  >
    {{ t("console.simpleNote") }}
  </div>
  <div
    v-else
    class="text-caption text-grey-6 q-mb-sm"
  >
    {{ profileFacts }}
  </div>

  <div class="row q-col-gutter-sm items-center q-mb-md">
    <div class="col-12 col-sm-5">
      <q-select
        v-model="presetKey"
        :options="presets"
        option-value="key"
        option-label="name"
        emit-value
        map-options
        dense
        outlined
        :label="t('console.preset')"
        data-testid="console-preset"
      />
    </div>
    <div class="col-auto">
      <q-btn
        color="primary"
        no-caps
        :label="t('console.applyPreset')"
        :disable="!presetKey"
        data-testid="console-apply-preset"
        @click="setProfile({ preset: presetKey })"
      />
    </div>
    <div class="col-auto">
      <q-btn
        outline
        color="primary"
        no-caps
        icon="cloud_download"
        :label="t('console.fromStockwire')"
        data-testid="console-from-stockwire"
        @click="setProfile({ from_stockwire: true })"
      />
    </div>
    <div class="col-auto">
      <q-btn
        outline
        color="primary"
        no-caps
        icon="edit"
        :label="t('console.manual')"
        data-testid="console-manual"
        @click="openManual"
      />
    </div>
    <div class="col-auto">
      <q-btn
        flat
        no-caps
        color="negative"
        icon="close"
        :label="t('console.clear')"
        :disable="simple"
        data-testid="console-clear"
        @click="setProfile({ clear: true })"
      />
    </div>
  </div>

  <div class="text-subtitle2">
    {{ t("console.accessories") }}
  </div>
  <div class="text-caption text-grey-6 q-mb-sm">
    {{ t("console.accessoriesHelp") }}
  </div>
  <q-btn
    v-if="!accLoaded"
    flat
    no-caps
    icon="search"
    :label="t('console.loadSuggestions')"
    data-testid="console-load-accessories"
    @click="loadAccessories"
  />
  <div
    v-else-if="!accessoryRows.length"
    class="text-grey-6"
  >
    {{ t("console.noSuggestions") }}
  </div>
  <q-list
    v-else
    dense
    separator
    bordered
    data-testid="console-accessories"
  >
    <q-item
      v-for="row in accessoryRows"
      :key="row.product_id"
    >
      <q-item-section side>
        <q-checkbox
          v-model="row.picked"
          :aria-label="row.name || row.product_id"
          dense
          @update:model-value="accSaver.flush()"
        />
      </q-item-section>
      <q-item-section>
        {{ row.name || row.product_id }}
        <q-item-label
          v-if="row.required"
          caption
          class="text-warning"
        >
          {{ t("console.required") }}
        </q-item-label>
      </q-item-section>
      <q-item-section
        side
        style="width: 90px"
      >
        <NumberField
          v-model="row.quantity"
          :aria-label="t('channels.bulk.quantity')"
          live
          nullable
          integer
          :min="1"
          :disable="!row.picked"
          @update:model-value="accSaver.schedule()"
        />
      </q-item-section>
    </q-item>
  </q-list>

  <!-- Expansion cards / ports ---------------------------------------------------------->
  <q-separator class="q-my-md" />
  <div class="text-subtitle2">
    {{ t("console.expansion") }}
  </div>
  <div class="text-caption text-grey-6 q-mb-sm">
    {{ t("console.expansionHelp") }}
  </div>
  <div
    v-if="!expansion.available.length"
    class="text-grey-6"
    data-testid="console-expansion-none"
  >
    {{ t("console.expansionNone") }}
  </div>
  <template v-else>
    <q-card
      v-for="port in expansion.available"
      :key="port.protocol"
      flat
      bordered
      class="q-pa-sm q-mb-sm"
      data-testid="console-expansion-port"
    >
      <div class="row items-center q-gutter-sm">
        <b>{{ port.protocol }}</b>
        <span class="text-caption text-grey-6">{{ expansionFacts(port) }}</span>
        <q-space />
        <q-btn
          dense
          outline
          color="primary"
          no-caps
          icon="add"
          data-edit
          :label="t('console.expansionFit')"
          :disable="cardsOf(port).length >= (port.slots || 1)"
          data-testid="console-expansion-fit"
          @click="fitCard(port)"
        />
      </div>
      <div
        v-for="card in cardsOf(port)"
        :key="card.key"
        class="row q-col-gutter-sm items-start q-mt-xs"
        data-testid="console-expansion-card"
      >
        <div class="col-5 col-sm-3">
          <NumberField
            v-model="card.channels_in"
            live
            nullable
            integer
            :min="0"
            :max="expansionLimit(port, 'in') ?? undefined"
            :label="t('console.channelsIn')"
            :hint="limitHint(port, 'in')"
            data-testid="console-expansion-in"
            @update:model-value="expSaver.schedule()"
          />
        </div>
        <div class="col-5 col-sm-3">
          <NumberField
            v-model="card.channels_out"
            live
            nullable
            integer
            :min="0"
            :max="expansionLimit(port, 'out') ?? undefined"
            :label="t('console.channelsOut')"
            :hint="limitHint(port, 'out')"
            data-testid="console-expansion-out"
            @update:model-value="expSaver.schedule()"
          />
        </div>
        <div class="col-auto text-caption q-pt-sm">
          {{ t("console.expansionSockets", { n: (Number(card.channels_in) || 0) + (Number(card.channels_out) || 0) }) }}
        </div>
        <div class="col-auto">
          <q-btn
            flat
            round
            dense
            color="negative"
            icon="delete"
            data-edit
            :aria-label="t('workspace.remove')"
            class="ec-tap"
            data-testid="console-expansion-remove"
            @click="removeCard(card)"
          />
        </div>
      </div>
    </q-card>
  </template>
</template>

<script setup>
// The "profile" tab of the console panel, split out of ConsolePanel.vue (#378). The panel keeps
// the state, drafts and savers (other tabs share them) and provides them; this file is only
// the tab's markup, so its template is unchanged from when it lived in the panel.
import { inject } from 'vue';
import { CONSOLE_PANEL } from '@/components/console/context';
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import NumberField from '@/components/NumberField.vue';

const {
  accLoaded,
  accSaver,
  accessoryRows,
  cardsOf,
  expSaver,
  expansion,
  expansionFacts,
  expansionLimit,
  fitCard,
  limitHint,
  loadAccessories,
  openManual,
  presetKey,
  presets,
  profileFacts,
  removeCard,
  setProfile,
  simple,
  summary,
  t,
} = inject(CONSOLE_PANEL);
</script>

