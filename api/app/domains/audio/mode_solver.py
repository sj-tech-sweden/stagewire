"""Room modes of a room that is not a box: a numerical solve over its roofs and floors (#269).

``acoustics.room_modes`` has the exact answer for a rectangular box. Once a room has a sloped or
gable roof, a balcony, an installed deck or a drawn footprint, there is no formula, so the air of
the room is cut into voxels and the wave equation's standing waves are found numerically:

- **Voxels** (``voxel_room``): a regular grid over the room's bounding box, at most
  ``MAX_VOXELS`` cells (the size follows from the volume). A cell is air when its centre is above
  the floor under it (the highest ``solid_below`` floor, else the lowest floor: a deck is solid,
  the space under a balcony is air), below the lowest roof over it, and not inside a balcony's slab
  (a non-solid floor above the bottom blocks the cell its plane passes through). A column with no
  floor or no roof is outside the room.
- **Solve** (``solve``): the walls are rigid (zero normal velocity, the Neumann condition), which
  is the graph Laplacian of the air cells: each cell couples to its air neighbours only. Its
  eigenvalues lambda give f = c * sqrt(lambda) / (2 pi). The lowest ``MAX_MODES`` are found with a
  shift-invert Lanczos solve (scipy ``eigsh`` on an LU factorisation), which is what the time goes
  into: about 10-60 s for a large hall, growing with the square of the mode count.
- **Accuracy**: checked against the exact box: 1-2 % at 25 000 voxels in the spike, finer for
  small rooms. Like everything in the acoustics this is planning grade.

``index`` / ``kind`` mean nothing for a numerical mode (there is no (nx, ny, nz)), so its id is
``n<k>`` (k-th lowest, from 1) and ``kind`` is ``None``. Each mode shape is scaled so its largest
magnitude is 1, matching the 0..1 relative pressure of the box formula.

Run as ``python -m app.domains.audio.mode_solver``: reads the room (``room_input``'s JSON) on stdin
and writes the packed result (``pack``) to stdout. The API runs it as a child process so the memory
it needs (a few hundred MB for a big hall) is given back when it ends; see ``mode_cache``.
"""

from __future__ import annotations

import io
import json
import math
import sys

import numpy as np

from app.domains.audio.acoustic_field import floor_field, inside
from app.domains.audio.surfaces import Surface, plane_of

SPEED_OF_SOUND_M_S = 343.0
MAX_VOXELS = 25_000
MAX_MODES = 150
# bump when the voxel rule or the solve changes, so cached results from the old one are not reused
SOLVER_VERSION = 1


def room_input(surfaces: list[Surface]) -> dict:
    """What the solve depends on, as plain JSON (also what the cache key is made from): the
    geometry only. Absorption does not change where the modes are, so a new material does not
    trigger a new solve."""
    return {
        "version": SOLVER_VERSION,
        "max_voxels": MAX_VOXELS,
        "max_modes": MAX_MODES,
        "surfaces": [
            {
                "id": s.id,
                "kind": s.kind,
                "polygon": [[round(p[0], 1), round(p[1], 1)] for p in s.polygon],
                "heights_cm": [round(h, 1) for h in s.heights_cm],
                "solid_below": s.solid_below,
            }
            for s in surfaces
        ],
    }


def _surfaces(room: dict) -> list[Surface]:
    return [Surface(**s, material="custom", absorption=0.0) for s in room["surfaces"]]


def voxel_room(surfaces: list[Surface], max_voxels: int = MAX_VOXELS) -> dict | None:
    """The air of the room as a boolean voxel grid, or None when there is no closed room (no roof,
    no floor, or no air between them). Coordinates are venue cm; ``origin`` is the corner of the
    grid and ``h`` the cell size."""
    floors = [s for s in surfaces if s.kind == "floor"]
    roofs = [s for s in surfaces if s.kind == "roof"]
    if not floors or not roofs:
        return None
    xs = [p[0] for s in surfaces for p in s.polygon]
    ys = [p[1] for s in surfaces for p in s.polygon]
    zs = [h for s in surfaces for h in s.heights_cm]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    z0, z1 = min(zs), max(zs)
    volume = (x1 - x0) * (y1 - y0) * (z1 - z0)
    if volume <= 0:
        return None
    # cubic cells; the box volume overestimates the air, so the air count stays under the cap
    h = (volume / max_voxels) ** (1 / 3)
    nx, ny, nz = (max(2, math.ceil(span / h)) for span in (x1 - x0, y1 - y0, z1 - z0))
    cx = x0 + (np.arange(nx) + 0.5) * h
    cy = y0 + (np.arange(ny) + 0.5) * h
    cz = z0 + (np.arange(nz) + 0.5) * h
    X, Y = np.meshgrid(cx, cy, indexing="ij")

    # bottom: the highest solid floor, else the lowest floor (= the floor field's auto choice)
    bottom = floor_field(floors, X, Y)
    roof = np.full(X.shape, np.inf)
    for s in roofs:
        a, b, c = plane_of([(p[0], p[1]) for p in s.polygon], s.heights_cm)
        roof = np.where(inside(s.polygon, X, Y), np.minimum(roof, a * X + b * Y + c), roof)
    Z = cz[None, None, :]
    # A column no roof covers is open air, outside the room: without the isfinite check every
    # cell under the infinite "roof" there would count as enclosed, up to the top of the grid.
    mask = (Z > bottom[..., None]) & (Z < roof[..., None]) & np.isfinite(roof)[..., None]
    for s in floors:
        if s.solid_below:
            continue
        a, b, c = plane_of([(p[0], p[1]) for p in s.polygon], s.heights_cm)
        plane = np.where(inside(s.polygon, X, Y), a * X + b * Y + c, np.nan)
        # a balcony slab: the cell its plane passes through, where it is above the bottom
        slab = np.abs(Z - plane[..., None]) < h / 2
        mask &= ~(slab & (plane[..., None] > bottom[..., None] + h / 2))
    if mask.sum() < 8:
        return None
    return {"mask": mask, "origin": (x0, y0, z0), "h": h}


def _laplacian(mask: np.ndarray, h_m: float):
    import scipy.sparse as sp

    n = int(mask.sum())
    index = -np.ones(mask.shape, dtype=np.int64)
    index[mask] = np.arange(n)
    rows, cols = [], []
    degree = np.zeros(n)
    for axis in range(3):
        lo = [slice(None)] * 3
        hi = [slice(None)] * 3
        lo[axis] = slice(0, -1)
        hi[axis] = slice(1, None)
        both = mask[tuple(lo)] & mask[tuple(hi)]
        i = index[tuple(lo)][both]
        j = index[tuple(hi)][both]
        rows += [i, j]
        cols += [j, i]
        np.add.at(degree, i, 1)
        np.add.at(degree, j, 1)
    r = np.concatenate(rows)
    c = np.concatenate(cols)
    adjacency = sp.csr_matrix((np.ones(len(r)), (r, c)), shape=(n, n))
    return (sp.diags(degree) - adjacency).tocsc() / (h_m * h_m)


def solve(room: dict) -> dict:
    """The lowest modes of the room described by ``room_input``: frequencies (Hz, lowest first,
    without the constant 0 Hz mode), their shapes on the air voxels, and the grid."""
    from scipy.sparse import identity
    from scipy.sparse.linalg import LinearOperator, eigsh, splu

    grid = voxel_room(_surfaces(room), room["max_voxels"])
    if grid is None:
        return {"grid": None, "hz": np.zeros(0), "shapes": np.zeros((0, 0))}
    mask = grid["mask"]
    n = int(mask.sum())
    laplacian = _laplacian(mask, grid["h"] / 100.0)
    k = min(room["max_modes"] + 1, n - 2)
    sigma = -1.0  # just below the 0 eigenvalue: the matrix minus sigma is positive definite
    lu = splu((laplacian - sigma * identity(n, format="csc")).tocsc())
    op = LinearOperator((n, n), matvec=lu.solve, dtype=float)
    values, vectors = eigsh(laplacian, k=k, sigma=sigma, which="LM", OPinv=op)
    order = np.argsort(values)[1:]  # drop the constant mode (0 Hz)
    hz = SPEED_OF_SOUND_M_S * np.sqrt(np.clip(values[order], 0, None)) / (2 * math.pi)
    shapes = vectors[:, order]
    shapes = shapes / np.maximum(np.abs(shapes).max(axis=0), 1e-12)
    return {"grid": grid, "hz": hz, "shapes": shapes}


def pack(result: dict) -> bytes:
    """The result as compressed bytes (what the cache holds). Shapes are float16: a mode's 0..1
    pressure is read to two decimals, and it keeps a big hall's 150 shapes at a few MB."""
    buffer = io.BytesIO()
    grid = result["grid"]
    if grid is None:
        np.savez_compressed(buffer, hz=np.zeros(0))
    else:
        np.savez_compressed(
            buffer,
            hz=result["hz"].astype(np.float64),
            shapes=result["shapes"].astype(np.float16),
            mask=np.packbits(grid["mask"].ravel()),
            dims=np.array(grid["mask"].shape),
            origin=np.array(grid["origin"], dtype=np.float64),
            h=np.array([grid["h"]]),
        )
    return buffer.getvalue()


class Solved:
    """A packed result, read back: the frequencies and the pressure of a mode at a point."""

    def __init__(self, data: bytes) -> None:
        with np.load(io.BytesIO(data)) as packed:
            self.hz = packed["hz"]
            self.empty = "mask" not in packed
            if self.empty:
                return
            dims = tuple(int(d) for d in packed["dims"])
            self.mask = (
                np.unpackbits(packed["mask"])[: int(np.prod(dims))].reshape(dims).astype(bool)
            )
            self.shapes = packed["shapes"].astype(np.float32)
            self.origin = tuple(float(v) for v in packed["origin"])
            self.h = float(packed["h"][0])
        self.index = -np.ones(self.mask.shape, dtype=np.int64)
        self.index[self.mask] = np.arange(int(self.mask.sum()))

    def cells(self, x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
        """The air voxel each point falls in, -1 where it is outside the air."""
        if self.empty:
            return np.full(np.broadcast(x, y, z).shape, -1)
        ijk = [
            np.floor((v - o) / self.h).astype(np.int64)
            for v, o in zip((x, y, z), self.origin, strict=True)
        ]
        ok = np.ones(ijk[0].shape, dtype=bool)
        for axis, v in enumerate(ijk):
            ok &= (v >= 0) & (v < self.mask.shape[axis])
        clipped = [np.clip(v, 0, self.mask.shape[a] - 1) for a, v in enumerate(ijk)]
        return np.where(ok, self.index[tuple(clipped)], -1)

    def pressure(self, mode: int, x, y, z) -> np.ndarray:
        """Relative pressure 0..1 of mode ``mode`` (0-based) at the points; NaN outside the air."""
        cells = self.cells(
            np.asarray(x, dtype=float), np.asarray(y, dtype=float), np.asarray(z, dtype=float)
        )
        values = np.abs(self.shapes[np.clip(cells, 0, None), mode])
        return np.where(cells >= 0, values, np.nan)


def main() -> None:
    room = json.loads(sys.stdin.read())
    sys.stdout.buffer.write(pack(solve(room)))


if __name__ == "__main__":
    main()
