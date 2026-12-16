<template>
  <div
    v-if="layout.nodes.length"
    class="dmx-flow-scroll"
  >
    <div
      class="dmx-flow"
      :style="{ width: layout.width + 'px', height: layout.height + 'px' }"
    >
      <svg
        :width="layout.width"
        :height="layout.height"
        class="dmx-flow-arrows"
      >
        <defs>
          <marker
            :id="arrowId"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="7"
            markerHeight="7"
            orient="auto-start-reverse"
          >
            <path
              d="M 0 0 L 10 5 L 0 10 z"
              fill="#9aa0a6"
            />
          </marker>
        </defs>
        <g
          v-for="(e, i) in layout.edges"
          :key="`e-${i}`"
        >
          <line
            :x1="e.x1"
            :y1="e.y1"
            :x2="e.x2"
            :y2="e.y2"
            stroke="#9aa0a6"
            stroke-width="2"
            :marker-end="`url(#${arrowId})`"
          />
        </g>
      </svg>
      <div
        v-for="n in layout.nodes"
        :key="n.node.id"
        class="dmx-flow-node"
        :class="n.node.kind === 'fixture' || n.node.kind === 'source' ? 'is-fixture' : 'is-device'"
        :style="nodeStyle(n)"
        @click="$emit('edit', n.node)"
      >
        <div class="dmx-flow-title">
          {{ truncate(n.node.label || (n.node.kind === 'fixture' ? t('dmxChain.kindFixture') : t('dmxChain.kindDevice')), 18) }}
        </div>
        <div class="dmx-flow-sub">
          {{ subLabel(n.node) }}
        </div>
        <q-btn
          v-if="inspectable && n.node.device_id"
          class="dmx-flow-edit"
          round
          dense
          size="sm"
          icon="edit"
          color="primary"
          :aria-label="t('workspace.editDevice')"
          data-testid="flow-edit-device"
          @click.stop="$emit('edit-device', n.node.device_id)"
        />
        <q-btn
          v-if="!readonly"
          class="dmx-flow-add"
          round
          dense
          size="sm"
          icon="add"
          data-edit
          color="primary"
          :aria-label="t('dmxChain.addChild')"
          @click.stop="$emit('add-child', n.node.id)"
        />
        <q-btn
          v-if="!readonly"
          class="dmx-flow-del"
          round
          dense
          size="sm"
          icon="close"
          color="negative"
          :aria-label="t('dmxChain.deleteStep')"
          @click.stop="$emit('delete', n.node)"
        />
      </div>
      <!-- Edge labels live in their own SVG rendered after the node boxes, so a label is never
           painted over by a node. The wide column gap (colW - nodeW) gives each label room to sit
           between the boxes it connects. -->
      <svg
        :width="layout.width"
        :height="layout.height"
        class="dmx-flow-labels"
      >
        <template
          v-for="(e, i) in layout.edges"
          :key="`l-${i}`"
        >
          <text
            v-if="e.ends"
            :x="(e.x1 + e.x2) / 2"
            :y="(e.y1 + e.y2) / 2 - 5"
            class="dmx-flow-edge-label"
            text-anchor="middle"
            data-testid="flow-cable-ends"
          >
            {{ truncate(e.ends, 16) }}
          </text>
          <!-- the connector / patch label under the line when the ends are above it -->
          <text
            v-if="e.label"
            :x="(e.x1 + e.x2) / 2"
            :y="(e.y1 + e.y2) / 2 + (e.ends ? 13 : -5)"
            class="dmx-flow-edge-label"
            text-anchor="middle"
          >
            {{ truncate(e.label, 16) }}
          </text>
        </template>
      </svg>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';
import { cableEnds, cableNote, singleOut } from '@/utils/workspace';

const props = defineProps({
  steps: { type: Array, default: () => [] },
  universeNumber: { type: Number, default: 0 },
  // a read-only diagram has no add/delete buttons (used for chains edited elsewhere)
  readonly: { type: Boolean, default: false },
  // boxes that stand for a device get an edit button (`edit-device` with the device id)
  inspectable: { type: Boolean, default: false },
});

defineEmits(['edit', 'add-child', 'delete', 'edit-device']);

const { t } = useI18n();

// The horizontal step: nodeW (168) leaves a 72px gap for the port/cable label on the arrow. Labels
// render on a layer above the nodes with a halo, so they stay readable without a huge gap, and 3
// devices still fit inside the 900px dialog without a scrollbar.
const colW = 240;
const rowH = 80;
const nodeW = 168;
const nodeH = 54;
const mx = 16;
const my = 16;
const TOP_PAD = 32;

const arrowId = `dmx-flow-arrow-${Math.random().toString(36).slice(2, 8)}`;

function nodeX(depth) {
  return mx + depth * colW;
}
function nodeY(ry) {
  return my + TOP_PAD + ry;
}

function truncate(value, max = 18) {
  if (!value) return '';
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}

// "in XLR3 in 7" says it twice: a port label that already names its direction ("XLR3 in 7") is
// printed as is, a bare one ("SDI 2", typed text) gets the word in front.
function withWord(word, label) {
  return new RegExp(`\\b${word}\\b`, 'i').test(label) ? label : `${word} ${label}`;
}

function edgeTexts(parent, child) {
  if (child.transport) return { ends: '', label: '' };
  const ends = cableEnds(child.from_port ?? singleOut(parent.out_port), child);
  return { ends, label: cableNote(child, !!ends) };
}

function subLabel(node) {
  const bits = [];
  if (node.kind === 'fixture') bits.push(t('dmxChain.kindFixture'));
  else if (node.kind === 'bus') bits.push(t('console.flowBusSource'));
  else if (node.kind === 'source') bits.push(t('workspace.flowSource'));
  else if (node.kind === 'channel') bits.push(t('workspace.channel'));
  else if (node.kind === 'destination') bits.push(t('workspace.flowDestination'));
  else bits.push(t('dmxChain.kindDevice'));
  // In before Out: inside a device the signal arrives, then leaves (#263, section 8). A soft-patched
  // device shows the real socket it feeds the mixer strip from: "XLR3 in 5".
  if (node.soft_patch) {
    bits.push(`${node.soft_patch.connector ? `${node.soft_patch.connector} ` : ''}in ${node.soft_patch.socket}`);
  } else if (node.in_port) bits.push(withWord('in', node.in_port));
  if (node.out_port) bits.push(withWord('out', node.out_port));
  if (node.connector && !node.soft_patch) bits.push(node.connector);
  if (node.patch_label && !node.soft_patch) bits.push(node.patch_label);
  return bits.join(' · ') || '—';
}

const layout = computed(() => {
  const pos = {};
  let leaf = 0;
  let maxDepth = 0;
  const collected = [];

  function firstPass(nodes, depth) {
    let lo = Infinity;
    let hi = -Infinity;
    for (const n of nodes) {
      maxDepth = Math.max(maxDepth, depth);
      if (n.children && n.children.length) {
        const [clo, chi] = firstPass(n.children, depth + 1);
        const ry = (clo + chi) / 2;
        pos[n.id] = { depth, ry };
        collected.push({ node: n, depth, ry });
        lo = Math.min(lo, clo);
        hi = Math.max(hi, chi);
      } else {
        const ry = leaf * rowH;
        leaf += 1;
        pos[n.id] = { depth, ry };
        collected.push({ node: n, depth, ry });
        lo = Math.min(lo, ry);
        hi = Math.max(hi, ry);
      }
    }
    return [lo, hi];
  }

  firstPass(props.steps, 0);

  const height = Math.max(leaf * rowH, rowH) + my * 2 + TOP_PAD;
  const width = (maxDepth + 1) * colW + mx * 2;

  const nodes = collected.map((c) => ({ ...c }));
  const edges = [];
  for (const rec of nodes) {
    const children = rec.node.children || [];
    for (const c of children) {
      const childRec = nodes.find((r) => r.node.id === c.id);
      if (!childRec) continue;
      edges.push({
        x1: nodeX(rec.depth) + nodeW,
        y1: nodeY(rec.ry),
        x2: nodeX(childRec.depth),
        y2: nodeY(childRec.ry),
        // The cable names both of its ends above the line ("Out 9 → In 2", the parent's output and
        // the child's input), since a box can have many sockets; its connector and patch label go
        // under the line. A link that is not a cable (a soft-patched box to the console strip, a bus
        // to the box it leaves by: the console's own dSnake / Dante) gets neither.
        ...edgeTexts(rec.node, c),
      });
    }
  }

  return { nodes, edges, width, height };
});

function nodeStyle(n) {
  return {
    left: `${nodeX(n.depth)}px`,
    top: `${nodeY(n.ry) - nodeH / 2}px`,
    width: `${nodeW}px`,
    height: `${nodeH}px`,
  };
}
</script>

<style scoped>
.dmx-flow-scroll {
  overflow: auto;
  max-width: 100%;
}
.dmx-flow {
  position: relative;
}
.dmx-flow-arrows,
.dmx-flow-labels {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
.dmx-flow-labels {
  /* Rendered after the node divs so edge labels are never covered by a node box. */
  z-index: 2;
}
.dmx-flow-node {
  position: absolute;
  border-radius: 8px;
  padding: 4px 8px;
  cursor: pointer;
  border: 2px solid #26a69a;
  background: #e3f4f1;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.15);
}
.dmx-flow-node.is-fixture {
  border-color: #ef9a1b;
  background: #fff4e0;
}
.dmx-flow-title {
  font-size: 13px;
  font-weight: 600;
  color: #1d1d1d;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.dmx-flow-sub {
  font-size: 11px;
  color: #5f6368;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.dmx-flow-edge-label {
  font-size: 11px;
  fill: var(--ec-flow-edge-label, #37474f);
  /* Paint a thick halo behind the glyphs so port labels stay legible where the arrow passes over a
     node box or another line. paint-order puts the halo under the fill rather than over it. */
  paint-order: stroke fill;
  stroke: var(--ec-flow-edge-halo, #f7fcf7);
  stroke-width: 4px;
  stroke-linejoin: round;
}
.dmx-flow-add {
  position: absolute;
  right: -10px;
  top: 50%;
  transform: translateY(-50%);
}
.dmx-flow-edit {
  position: absolute;
  left: -10px;
  top: -10px;
}
.dmx-flow-del {
  position: absolute;
  right: 6px;
  top: -10px;
}
</style>
