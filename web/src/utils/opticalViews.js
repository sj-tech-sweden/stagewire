// The cameras and projectors on the plot and what their 3D views need (#269 phase 4). Kept apart
// from utils/scene3d.js so the pages can build this list without pulling three.js into the main
// bundle (the 3D view is a lazy chunk).
import { elementsFromGraph, legacyId } from './graphLegacy';
import { missingCameraSpecs, missingProjectorSpecs } from './opticsPresets';

const CAMERA_ELEMENTS = new Set(['camera', 'ptz_camera']);

// The cameras and projectors on the plot, with what their views need: a camera's merged specs
// (`cameraSpecs` = the /camera-specs answer by element id: camera, lens and Stockwire products),
// a projector's linked device attributes (throw ratio, image aspect). `missing` names what is not
// there yet, and `linked` says whether a device is linked at all, for the hints.
export function opticalViews(devices = [], edges = [], cameraSpecs = {}) {
  const byLegacy = new Map(devices.map((d) => [legacyId(d), d]));
  return elementsFromGraph(devices, edges)
    .filter((el) => CAMERA_ELEMENTS.has(el.element_type) || el.element_type === 'projector')
    .map((el) => {
      const node = byLegacy.get(el.id);
      const device = el.linked_device_id ? byLegacy.get(el.linked_device_id) : null;
      const name = el.label || node?.name || el.element_type;
      if (el.element_type === 'projector') {
        const optics = device?.attributes || {};
        return { id: node?.id, kind: 'projector', name, linked: Boolean(device), optics, missing: missingProjectorSpecs(optics) };
      }
      const spec = cameraSpecs[el.id] || null;
      return {
        id: node?.id,
        kind: 'camera',
        name,
        linked: Boolean(device || el.linked_lens_device_id),
        spec,
        missing: missingCameraSpecs(spec),
      };
    })
    .filter((v) => v.id);
}
