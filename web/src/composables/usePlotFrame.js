import { computed, ref, watch } from 'vue';
import { Notify } from 'quasar';
import { i18n } from '@/i18n';
import { apiErrorText } from '@/utils/errors';
import { api } from '@/boot/api';
import { frameFromJob } from '@/utils/plotFrame';
import { hasRoof } from '@/utils/surfaces';
import { buildLevelCanvas, buildPressureCanvas } from '@/utils/acoustics';
import { cameraShapes, projectorShapes } from '@/utils/plotViews';
import { emptyCablePlan } from '@/utils/cables';

const saved = (key, fallback) => {
  try {
    const raw = localStorage.getItem(key);
    return raw === null ? fallback : JSON.parse(raw);
  } catch {
    return fallback;
  }
};

// Loads what surrounds the gear on the workspace canvas (the job's stage and venue, the venue's
// outlets and, when switched on, the speaker level map) and remembers which layers are shown.
// The level map is computed on the server from the placed speakers (api audio/acoustics.py), so it
// is only requested while the layer is on (or the acoustics dialog is open, `needCoverage`) and the
// job has a venue size. Its two inputs, the listening height and the target SPL, are the job's own
// settings (saved on the job, so the PDF report and co-editors use the same ones), not a browser's.
export function usePlotFrame(jobId) {
  const t = (key) => i18n.global.t(key);
  const job = ref(null);
  const outlets = ref([]);
  const groups = ref([]);
  const coverage = ref(null);
  const pressure = ref(null);
  // The standing-wave overlay shows one mode's pressure pattern. `pressureMode` is the user's
  // pick (persisted, so a reload keeps it); `activeMode` is what is actually painted, which is the
  // lowest mode when nothing was picked. Keeping them separate avoids a watcher loop: writing the
  // auto-picked mode back into pressureMode would retrigger the load.
  const pressureMode = ref(saved('sw_ws_pressure_mode', ''));
  const activeMode = ref('');
  const show = {
    outlets: ref(saved('sw_ws_outlets', true)),
    audience: ref(saved('sw_ws_audience', true)),
    coverage: ref(saved('sw_ws_coverage', false)),
    modes: ref(saved('sw_ws_modes', false)),
    camera: ref(saved('sw_ws_camera', false)),
    projector: ref(saved('sw_ws_projector', false)),
    cables: ref(saved('sw_ws_cables', false)),
    // the power tree over the plot (#382); its load lines can be many, so they switch on their own
    power: ref(saved('sw_ws_power', false)),
    powerLoads: ref(saved('sw_ws_powerLoads', true)),
    // trusses and hang points drawn where they hang (#383); on by default, since only rigging points
    // the crew drew on the plot show and a plot without any looks the same
    rigging: ref(saved('sw_ws_rigging', true)),
  };
  const cameraMode = ref(saved('sw_ws_camera_mode', 'range'));
  // Read from and written to the job (optimistically, then confirmed by the server). A rejected
  // save puts the stored value back, so the field never shows a value that is gone after a reload.
  async function saveAcoustic(key, value) {
    const previous = job.value?.[key];
    job.value = { ...job.value, [key]: value };
    try {
      const { data } = await api.patch(`/jobs/${jobId}`, { [key]: value });
      job.value = { ...job.value, [key]: data[key] };
      // only now: both maps are computed from the stored values the PATCH just changed. The mode
      // pressure grid is sampled at ear height, so a new listening height changes it too.
      await Promise.all([loadCoverage(), loadPressure()]);
    } catch (err) {
      job.value = { ...job.value, [key]: previous };
      Notify.create({ type: 'negative', message: apiErrorText(err) });
    }
  }
  const earCm = computed({
    get: () => job.value?.listening_height_cm ?? 170,
    set: (value) => saveAcoustic('listening_height_cm', value),
  });
  const minSpl = computed({
    get: () => job.value?.target_spl_db ?? 95,
    set: (value) => saveAcoustic('target_spl_db', value),
  });
  const needCoverage = ref(false);
  // The level both maps are drawn for (#269): the canvas level picker's choice, null = the lowest
  // floor at each spot. Reflections off the roofs and floors are a view option of this browser.
  const level = ref(null);
  const reflections = ref(saved('sw_ws_reflections', false));
  watch(reflections, (value) => {
    try {
      localStorage.setItem('sw_ws_reflections', JSON.stringify(value));
    } catch {
      // storage can be blocked; the toggle still works for this visit
    }
  });
  const mapParams = () => ({
    ...(level.value ? { level: level.value } : {}),
    ...(reflections.value ? { reflections: true } : {}),
  });

  // Cable routing: cableways and settings are the job's cable_plan, saved as a whole (a counter
  // makes sure an older save that finishes late cannot bring back an older plan).
  const cablePlan = computed(() => emptyCablePlan(job.value?.cable_plan));
  let planSeq = 0;
  async function savePlan(next) {
    const seq = ++planSeq;
    const previous = job.value?.cable_plan;
    job.value = { ...job.value, cable_plan: next };
    try {
      const { data } = await api.patch(`/jobs/${jobId}`, { cable_plan: next });
      if (seq === planSeq) job.value = { ...job.value, cable_plan: data.cable_plan };
    } catch (err) {
      // show what is really saved again, and say so, instead of a plan that is gone after a reload
      if (seq === planSeq) job.value = { ...job.value, cable_plan: previous };
      Notify.create({ type: 'negative', message: `${t('cables.saveFailed')}: ${apiErrorText(err)}` });
    }
  }
  const cameraSpecs = ref({});
  for (const [name, flag] of Object.entries(show)) {
    watch(flag, (value) => {
      try {
        localStorage.setItem(`sw_ws_${name}`, JSON.stringify(value));
      } catch {
        // storage can be blocked; the toggle still works for this visit
      }
    });
  }

  const frame = computed(() => frameFromJob(job.value));
  const coverageImage = computed(() =>
    show.coverage.value && coverage.value?.cols ? buildLevelCanvas(coverage.value, minSpl.value) : null,
  );
  const pressureImage = computed(() =>
    show.modes.value && pressure.value?.pressure?.length
      ? buildPressureCanvas(pressure.value)
      : null,
  );

  async function loadCoverage() {
    if (!(show.coverage.value || needCoverage.value) || !frame.value.hasVenue) {
      coverage.value = null;
      return;
    }
    try {
      coverage.value = (
        // no ear / target params: the server uses the job's stored ones
        await api.get(`/jobs/${jobId}/coverage-level`, { params: { cell_cm: 50, ...mapParams() } })
      ).data;
    } catch (err) {
      Notify.create({ type: 'warning', message: `${t('workspace.coverageFailed')}: ${apiErrorText(err)}` });
    }
  }

  // The mode pressure map is computed on the server over the same venue frame as the level map,
  // so it can be stretched over the plan. Modes need a venue size and a roof (a ceiling height or
  // a drawn roof); without them the layer simply has nothing to draw (no 422 on every load).
  async function loadPressure() {
    if (!show.modes.value || !frame.value.hasVenue || !hasRoof(job.value)) {
      pressure.value = null;
      activeMode.value = '';
      return;
    }
    try {
      // The modes list says which ids exist: a pick from before the room was redrawn (a box mode
      // "1,0,0" on a room now solved numerically) is not one any more, and while a numerical solve
      // runs there is nothing to draw yet (an acoustics.ready event reloads this).
      const modes = (await api.get(`/jobs/${jobId}/room-modes`, { params: { max_hz: 200 } })).data;
      const ids = (modes.modes || []).map((m) => m.id);
      const mode = ids.includes(pressureMode.value) ? pressureMode.value : ids[0] || '';
      activeMode.value = mode;
      if (!mode) {
        pressure.value = null;
        return;
      }
      // cell_cm 50 matches the level map; both grids then share one coordinate system.
      pressure.value = (
        await api.get(`/jobs/${jobId}/room-modes/pressure`, {
          params: { mode, cell_cm: 50, ear_cm: earCm.value, ...(level.value ? { level: level.value } : {}) },
        })
      ).data;
    } catch (err) {
      pressure.value = null;
      Notify.create({ type: 'warning', message: `${t('workspace.modesFailed')}: ${apiErrorText(err)}` });
    }
  }

  // Picking a mode in the acoustics dialog also switches the plan overlay on; the picker itself
  // only changes pressureMode, so the watcher below issues exactly one request.
  function selectMode(mode) {
    pressureMode.value = mode;
    show.modes.value = true;
  }

  watch(pressureMode, (value) => {
    try {
      localStorage.setItem('sw_ws_pressure_mode', JSON.stringify(value));
    } catch {
      // storage can be blocked; the pick still works for this visit
    }
  });

  // Only the venue's power groups, for a `power_group.*` event: a full load() would also redo the
  // coverage and pressure maps for a renamed circuit.
  async function loadGroups() {
    try {
      groups.value = job.value?.venue_id ? (await api.get(`/venues/${job.value.venue_id}/power-groups`)).data : [];
    } catch {
      /* keep the groups on screen; the next full load corrects them */
    }
  }

  async function load() {
    try {
      const [jobRes, outletRes] = await Promise.all([
        api.get(`/jobs/${jobId}`),
        api.get(`/jobs/${jobId}/power-outlets`),
      ]);
      job.value = jobRes.data;
      outlets.value = outletRes.data.filter((o) => o.x_cm != null && o.y_cm != null);
      groups.value = job.value.venue_id ? (await api.get(`/venues/${job.value.venue_id}/power-groups`)).data : [];
    } catch (err) {
      Notify.create({ type: 'negative', message: `${t('workspace.frameFailed')}: ${apiErrorText(err)}` });
    }
    await Promise.all([loadCoverage(), loadCameraSpecs(), loadPressure()]);
  }

  // Camera specs (sensor, focal range) are looked up per plot element on the server. Loaded for
  // the plan's camera layer, or on request (`force`) for the 3D view's camera frustums.
  async function loadCameraSpecs(force = false) {
    if (!show.camera.value && force !== true) return;
    try {
      cameraSpecs.value = (await api.get(`/jobs/${jobId}/camera-specs`)).data || {};
    } catch (err) {
      Notify.create({ type: 'warning', message: `${t('workspace.cameraSpecsFailed')}: ${apiErrorText(err)}` });
    }
  }

  // The venue area, in stage-relative cm, that cones are clipped to.
  const box = computed(() => ({
    minX: -frame.value.stageX,
    minY: -frame.value.stageY,
    maxX: frame.value.width - frame.value.stageX,
    maxY: frame.value.height - frame.value.stageY,
  }));

  // `elements` are the plot elements in the plot page's shape (see elementsFromGraph) and
  // `deviceOf` finds the device an element is linked to (projectors read their throw from it).
  function viewShapes(elements, deviceOf) {
    return [
      ...(show.camera.value
        ? cameraShapes({ elements, specs: cameraSpecs.value, mode: cameraMode.value, box: box.value })
        : []),
      ...(show.projector.value ? projectorShapes({ elements, deviceOf, box: box.value }) : []),
    ];
  }

  watch(cameraMode, (value) => {
    try {
      localStorage.setItem('sw_ws_camera_mode', JSON.stringify(value));
    } catch {
      // storage can be blocked
    }
  });
  watch([show.coverage, needCoverage], loadCoverage);
  watch(show.camera, () => loadCameraSpecs());
  watch([show.modes, pressureMode], loadPressure);
  watch(level, () => Promise.all([loadCoverage(), loadPressure()]));
  watch(reflections, loadCoverage);
  return {
    job,
    frame,
    outlets,
    groups,
    coverage,
    coverageImage,
    pressure,
    pressureImage,
    pressureMode,
    activeMode,
    selectMode,
    earCm,
    minSpl,
    needCoverage,
    level,
    reflections,
    show,
    cameraMode,
    cablePlan,
    savePlan,
    load,
    loadGroups,
    loadCoverage,
    loadPressure,
    loadCameraSpecs,
    cameraSpecs,
    viewShapes,
  };
}
