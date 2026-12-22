import { computed, ref } from 'vue';
import { riggingOverlay, shapeOf } from '@/utils/plotRigging';

// Provided by the job page to what draws or edits rigging on the plot (the inspector's rigging
// section, the Rigging & power tab). Absent elsewhere (a venue's base rig): those then show the
// rigging point's own fields only, with no plot actions.
export const RIGGING_PLOT = Symbol('rigging-plot');

/**
 * Rigging on the job's stage plot (#383): the layer, drawing a truss or a hang point, dragging its
 * ends, taking it off the plot. The shape is the rigging point's `plot_shape` attribute (see
 * utils/plotRigging.js), saved like any graph edit, so co-editors see it through the realtime
 * graph events and an undo works as for gear.
 *
 * jobId, graph (store), auth (store), show (usePlotFrame's show flags), summary (ref: the graph
 * rigging summary the page keeps), beforeDraw (cancels the page's other drawing tools), openPlot
 * (switches to the plot), notifyError (err => void), t, defaultName (count => string).
 */
export function usePlotRigging({ jobId, graph, auth, show, summary, beforeDraw, openPlot, notifyError, defaultName }) {
  // everything, layer on or not: the inspector lists the loads of a point either way
  const overlay = computed(() => riggingOverlay({ devices: graph.devices, summary: summary.value }));
  const hasShapes = computed(() => overlay.value.shapes.length > 0);
  const layer = computed(() => (show.rigging.value ? overlay.value : null));

  // { pointId (null = a new rigging point), kind: 'line' | 'point', points: [[x, y]] } while drawing
  const draw = ref(null);
  const drawing = computed(() => Boolean(draw.value));

  function start(pointId, kind) {
    if (!auth.canEdit) return;
    beforeDraw();
    draw.value = { pointId: pointId || null, kind, points: [] };
    show.rigging.value = true;
    openPlot();
  }
  function cancel() {
    draw.value = null;
  }
  // A click on the plot while drawing: a truss takes its two ends, a hang point its one spot.
  function addPoint(cm) {
    const d = draw.value;
    if (!d) return;
    d.points.push(cm);
    if (d.points.length >= (d.kind === 'line' ? 2 : 1)) finish();
  }
  async function finish() {
    const d = draw.value;
    draw.value = null;
    try {
      let id = d.pointId;
      if (!id) {
        const count = graph.devices.filter((x) => x.kind === 'rigging_point').length;
        id = (await graph.createRiggingPoint(jobId, { name: defaultName(d.kind, count + 1) })).id;
      }
      await saveShape(id, { kind: d.kind, points: d.points });
      graph.selectedDeviceId = id;
    } catch (err) {
      notifyError(err);
    }
  }
  function saveShape(id, shape) {
    return graph.updateDevice(jobId, id, { attributes: { plot_shape: shape } });
  }
  // An end of a truss (or a hang point) dragged on the plot.
  async function moveEnd({ id, index, x, y }) {
    if (!auth.canEdit) return;
    const device = graph.devices.find((d) => d.id === id);
    const shape = shapeOf(device);
    if (!shape || !shape.points[index]) return;
    const points = shape.points.map((p, i) => (i === index ? [x, y] : p));
    try {
      await saveShape(id, { kind: shape.kind, points });
    } catch (err) {
      notifyError(err);
    }
  }
  // Off the plot again: the rigging point itself, its capacity and its loads stay.
  async function remove(id) {
    if (!auth.canEdit) return;
    try {
      await saveShape(id, null);
    } catch (err) {
      notifyError(err);
    }
  }

  return { summary, overlay, hasShapes, layer, draw, drawing, start, cancel, addPoint, moveEnd, remove };
}
