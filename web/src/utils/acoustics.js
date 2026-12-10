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

// The level in dB SPL at one venue point (cm from the venue's top-left corner), read from the
// same grid the colour map is painted from. The grid is stretched over the whole venue frame, so
// the cell is the point's integer division by the cell size the server actually used. `db` is null
// where no speaker reaches the point; null outside the grid means the pointer is off the venue.
export function levelAt(data, xCm, yCm) {
  if (!data?.cols || !data?.rows || !data?.cell_cm) return null;
  const col = Math.floor(xCm / data.cell_cm);
  const row = Math.floor(yCm / data.cell_cm);
  if (col < 0 || row < 0 || col >= data.cols || row >= data.rows) return null;
  return {
    db: data.levels?.[row]?.[col] ?? null,
    x_cm: (col + 0.5) * data.cell_cm,
    y_cm: (row + 0.5) * data.cell_cm,
    col,
    row,
  };
}

// A room-mode pressure grid painted as a translucent image over the venue plan. One pixel per
// cell (like the level map), so the plan canvas can stretch it over the same frame. Blue is a
// nodal plane (silent at that frequency), red an antinode (loud). Kept semi-transparent so the
// stage, audience and speakers underneath are still readable.
// The RGBA bytes, kept separate from the canvas so the colouring can be unit tested in Node.
export function pressurePixels(data) {
  const pixels = new Uint8ClampedArray(data.cols * data.rows * 4);
  // A partial response (cols but no pressure rows) would otherwise paint NaN as black; leave it
  // fully transparent instead and let the caller keep the previous map.
  const grid = Array.isArray(data.pressure) ? data.pressure : [];
  grid.forEach((line, r) => {
    for (let c = 0; c < data.cols; c += 1) {
      // null: no listener there on this level (off its floor, or outside the room's air)
      if (line[c] == null) continue;
      const [red, green, blue] = pressureColor(line[c]);
      const i = (r * data.cols + c) * 4;
      pixels[i] = red;
      pixels[i + 1] = green;
      pixels[i + 2] = blue;
      pixels[i + 3] = 110;
    }
  });
  return pixels;
}

export function buildPressureCanvas(data) {
  const canvas = document.createElement('canvas');
  canvas.width = data.cols;
  canvas.height = data.rows;
  const pixels = canvas.getContext('2d').createImageData(data.cols, data.rows);
  pixels.data.set(pressurePixels(data));
  canvas.getContext('2d').putImageData(pixels, 0, 0);
  return canvas;
}

// The relative pressure (0..1) at one venue point, for the hover readout. Same grid geometry
// as levelAt: the mode grid is also sampled over venue width x height from (0,0).
export function pressureAt(data, xCm, yCm) {
  if (!data?.cols || !data?.rows || !data?.cell_cm) return null;
  const col = Math.floor(xCm / data.cell_cm);
  const row = Math.floor(yCm / data.cell_cm);
  if (col < 0 || row < 0 || col >= data.cols || row >= data.rows) return null;
  return {
    value: data.pressure?.[row]?.[col] ?? null,
    x_cm: (col + 0.5) * data.cell_cm,
    y_cm: (row + 0.5) * data.cell_cm,
    col,
    row,
  };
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
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  data.pressure.forEach((line, r) => {
    line.forEach((value, c) => {
      if (value == null) return; // not on this level: left empty
      const [red, green, blue] = pressureColor(value);
      ctx.fillStyle = `rgb(${red},${green},${blue})`;
      ctx.fillRect(c * scale, r * scale, scale, scale);
    });
  });
}
