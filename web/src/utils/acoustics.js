// Painting the acoustic results (api audio/acoustics.py). Pure colour maths is exported on its own
// so it can be unit tested without a canvas.

// The level map colour of a level in dB SPL against the target SPL the user wants everywhere:
// red when 12 dB or more short of it, through orange and yellow to green at the target and a deeper
// green above. null (no speaker reaches the cell at all) is transparent. Returns [r, g, b, a].
export function levelColor(db, target) {
  if (db == null) return [0, 0, 0, 0];
  const shortBy = target - db; // > 0 = below the target
  if (shortBy >= 12) return [229, 57, 53, 110];
  if (shortBy >= 6) return [251, 140, 0, 105];
  if (shortBy > 0) return [253, 216, 53, 100];
  if (shortBy > -6) return [124, 179, 66, 100];
  return [46, 125, 50, 110];
}

// The level grid (`levels`: rows of whole dB or null) as a small canvas that is then stretched over
// the whole venue by the plan canvas.
export function buildLevelCanvas(data, target) {
  const canvas = document.createElement('canvas');
  canvas.width = data.cols;
  canvas.height = data.rows;
  const ctx = canvas.getContext('2d');
  const pixels = ctx.createImageData(data.cols, data.rows);
  data.levels.forEach((line, r) => {
    for (let c = 0; c < data.cols; c += 1) {
      const [red, green, blue, alpha] = levelColor(line[c], target);
      const i = (r * data.cols + c) * 4;
      pixels.data[i] = red;
      pixels.data[i + 1] = green;
      pixels.data[i + 2] = blue;
      pixels.data[i + 3] = alpha;
    }
  });
  ctx.putImageData(pixels, 0, 0);
  return canvas;
}

// A mode's relative pressure (0 = nodal plane, 1 = antinode) as blue (quiet) to red (loud).
export function pressureColor(value) {
  const v = Math.min(1, Math.max(0, value));
  return [Math.round(30 + 225 * v), Math.round(60 + 40 * (1 - Math.abs(2 * v - 1))), Math.round(220 * (1 - v) + 35), 255];
}

// Draw the pressure grid of /room-modes/pressure into a visible canvas, one pixel per cell scaled up.
export function paintPressure(canvas, data) {
  if (!canvas || !data?.cols) return;
  const scale = Math.max(1, Math.floor(400 / data.cols));
  canvas.width = data.cols * scale;
  canvas.height = data.rows * scale;
  const ctx = canvas.getContext('2d');
  data.pressure.forEach((line, r) => {
    line.forEach((value, c) => {
      const [red, green, blue] = pressureColor(value);
      ctx.fillStyle = `rgb(${red},${green},${blue})`;
      ctx.fillRect(c * scale, r * scale, scale, scale);
    });
  });
}
