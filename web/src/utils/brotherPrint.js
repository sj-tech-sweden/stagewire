// Brother QL label printers over WebUSB (Chrome / Edge), ported from stockwire-rental's
// frontend/src/utils/brother-print.js so both apps print labels the same way: the browser asks
// for the printer once (the USB picker), then sends raster jobs itself, no driver needed. Other
// browsers print the PDF on the system printer instead (StageboxLabelsDialog).
//
// The labels arrive as 300 dpi bitmaps from the server (api labels.rasterize), so a direct print
// and the PDF are the same labels.
//
// The library is pinned to 0.6.3 and patched (web/patches, applied by patch-package on install),
// with stockwire-rental's patches: QL-500/550/560/570/700 get no `ESC i a` and a vertical flip,
// single-colour models get the 0x8E print-info flag (0xCE makes them abort with "System error"),
// and `compress` is honoured. Unpatched, those printers refuse the job.
import { requestPrinter } from '@thermal-label/brother-ql-web';
import { MEDIA } from '@thermal-label/brother-ql-core';
import { continuousMedia, rasterOffset } from '@/utils/labels';

const BROTHER_VENDOR_ID = 0x04f9;

// QL models from before the "mode setting" command (QL-500/550/560/570/700) are always in raster
// mode and refuse `ESC i a`; the patched encoder skips it when the engine says `modeSetting: false`
// (same list as stockwire-rental).
const NO_MODE_SETTING_MODELS = new Set(['QL_500', 'QL_550', 'QL_560', 'QL_570', 'QL_700']);

let printer = null;
let loadedMedia = null;

export const isWebUSBSupported = () => typeof navigator !== 'undefined' && !!navigator.usb;

export const isConnected = () => !!printer?.connected;

// Opens the browser's USB picker (it must follow a click) and connects.
export async function connectPrinter() {
  if (printer?.connected) return printer;
  printer = await requestPrinter({ filters: [{ vendorId: BROTHER_VENDOR_ID }] });
  const engine = printer?.device?.engines?.[0];
  if (engine && NO_MODE_SETTING_MODELS.has(printer?.device?.key)) {
    engine.capabilities = { ...engine.capabilities, modeSetting: false };
  }
  await readLoadedRoll();
  return printer;
}

// The roll the printer reports, `{ widthMm, continuous }`, or null (not connected, or the model
// answers no status: then the chosen roll is printed on).
export async function readLoadedRoll() {
  if (!printer) return null;
  try {
    const status = await printer.getStatus();
    loadedMedia = status?.detectedMedia || null;
  } catch {
    loadedMedia = null;
  }
  return loadedMedia?.widthMm
    ? { widthMm: loadedMedia.widthMm, continuous: loadedMedia.type === 'continuous' }
    : null;
}

// Called when the printer goes away (unplugged, switched off): `isConnected()` turns false.
export function onDisconnect(callback) {
  if (!isWebUSBSupported()) return () => {};
  // one Brother printer at a time is connected here, so any Brother device leaving is ours
  const handler = (event) => {
    if (event.device?.vendorId !== BROTHER_VENDOR_ID) return;
    printer = null;
    loadedMedia = null;
    callback();
  };
  navigator.usb.addEventListener('disconnect', handler);
  return () => navigator.usb.removeEventListener('disconnect', handler);
}

function loadImage(src) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('Could not read a label image'));
    img.src = src;
  });
}

// Prints `bitmaps` ([{png, width, height}] from the server) on a continuous `rollMm` roll, one
// job per label; the library cuts after each (its default). Returns how many were sent; throws on
// a printer error.
export async function printBitmaps(bitmaps, rollMm) {
  if (!printer?.connected) throw new Error('No printer connected');
  const media = continuousMedia(rollMm, MEDIA);
  if (!media) throw new Error(`No ${rollMm} mm continuous roll known to the printer library`);
  const dots = media.printableDots;
  const compress = printer?.device?.engines?.[0]?.capabilities?.compression === true;
  for (const bitmap of bitmaps) {
    const img = await loadImage(`data:image/png;base64,${bitmap.png}`);
    // the raster line is the head's printable width; the length stays true to size (300 dpi)
    const canvas = document.createElement('canvas');
    canvas.width = dots;
    canvas.height = bitmap.height;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, rasterOffset(bitmap.width, dots), 0);
    const { data } = ctx.getImageData(0, 0, canvas.width, canvas.height);
    await printer.print({ data, width: canvas.width, height: canvas.height }, media, { compress });
  }
  return bitmaps.length;
}
