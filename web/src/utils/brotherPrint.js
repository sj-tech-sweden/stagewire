// Brother QL label printers over WebUSB (Chrome / Edge), ported from stockwire-rental's
// frontend/src/utils/brother-print.js so both apps print labels the same way: the browser asks
// for the printer once (the USB picker), then sends raster jobs itself, no driver needed. Other
// browsers print the PDF on the system printer instead (StageboxLabelsDialog).
//
// The labels arrive as 300 dpi bitmaps from the server (api labels.rasterize), so a direct print
// and the PDF are the same labels.
import { requestPrinter } from '@thermal-label/brother-ql-web';
import { MEDIA } from '@thermal-label/brother-ql-core';
import { continuousMedia, rasterOffset } from '@/utils/labels';

const BROTHER_VENDOR_ID = 0x04f9;

// QL models from before the "mode setting" command (QL-500/550/560/570/700) are always in raster
// mode and refuse `ESC i a`; the encoder skips it for them (same list as stockwire-rental).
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

// The width in mm of the roll the printer reports, or null (not connected, or no status).
export async function readLoadedRoll() {
  if (!printer) return null;
  try {
    const status = await printer.getStatus();
    loadedMedia = status?.detectedMedia || null;
  } catch {
    loadedMedia = null; // some models answer no status; print on the chosen roll then
  }
  return loadedMedia?.widthMm || null;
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
// job per label, cut after each. Returns how many were sent; throws on a printer error.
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
    await printer.print({ data, width: canvas.width, height: canvas.height }, media, {
      autoCut: true,
      cutAtEnd: true,
      compress,
    });
  }
  return bitmaps.length;
}
