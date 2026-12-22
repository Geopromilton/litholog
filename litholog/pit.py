"""Ultimate pit: the pit outline with the greatest undiscounted value for given prices and costs.

The problem is a maximum closure (Lerchs and Grossmann 1965): taking a block means taking every
block above it inside the wall slope. It is solved exactly as a minimum cut (Picard 1976). There is
no scheduling, discounting, ramp or minimum mining width: this is a screening shell, not a design.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

SCALE = 2 ** 30          # the solver works on whole numbers


@dataclass
class PitShell:
    x: np.ndarray
    y: np.ndarray
    z: np.ndarray
    cell: float
    dz: float
    mined: np.ndarray          # (nz, ny, nx) blocks inside the pit
    ore: np.ndarray            # (nz, ny, nx) mined blocks worth processing
    ground: np.ndarray         # (ny, nx)
    summary: dict = field(default_factory=dict)

    @property
    def floor(self) -> np.ndarray:
        """Surface after mining (ny, nx): the ground outside the pit, the pit floor inside."""
        any_ = self.mined.any(axis=0)
        lowest = np.argmax(self.mined, axis=0)
        return np.where(any_, self.z[lowest] - self.dz / 2, self.ground)


def precedence(cell: float, dz: float, slope: float, levels: int = 10) -> list[tuple[int, int, int]]:
    """(levels up, dy, dx) offsets that must be mined first, without those implied by the others."""
    if not 10 <= slope <= 90:
        raise ValueError("The wall slope must be between 10 and 90 degrees")
    run = 0.0 if slope == 90 else dz / math.tan(math.radians(slope))          # horizontal metres per level
    arcs, cover = [], {(0, 0, 0)}
    for up in range(1, levels + 1):
        r = up * run / cell + 1e-9
        n = int(r)
        want = {(up, j, i) for j in range(-n, n + 1) for i in range(-n, n + 1) if j * j + i * i <= r * r}
        implied = {(u + a, j + b, i + c) for u, j, i in cover for a, b, c in arcs if u + a == up}
        new = sorted(want - implied)
        arcs += new
        cover |= want | implied
        # new arcs can combine with each other only at higher levels, which the next turn covers
    return arcs


def optimise(model, element: str, ground: np.ndarray, price: float, mining_cost: float, processing_cost: float,
             recovery: float = 1.0, slope: float = 45.0, unit: str | None = None, pad: int | None = None,
             max_blocks: int = 3_000_000) -> PitShell:
    """Best pit in a ``GradeBlockModel``.

    ``price`` is per tonne of metal for a grade in %, per gram for g/t and ppm, per milligram for ppb;
    costs are per tonne of rock mined and per tonne processed; ``recovery`` is a fraction. ``ground``
    is the surface on the model's x-y grid. Blocks without a grade are waste at the default density.
    Waste columns are added around the model so that the walls have room."""
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import breadth_first_order, maximum_flow

    from .grade_model import guess_unit

    if not 0 < recovery <= 1:
        raise ValueError("Recovery must be a fraction between 0 and 1")
    if price <= 0 or mining_cost < 0 or processing_cost < 0:
        raise ValueError("The price must be positive and the costs cannot be negative")
    g = np.nan_to_num(np.asarray(model._grade(element), float))
    per_tonne = {"%": 0.01, "g/t": 1.0, "ppm": 1.0, "ppb": 1.0}[unit or guess_unit(element)] * price * recovery
    ground = np.asarray(ground, float)
    if pad is None:
        depth = max(float(np.nanmax(ground)) - (model.z[0] - model.dz / 2), 0.0)
        pad = 0 if slope == 90 else int(math.ceil(depth / math.tan(math.radians(slope)) / model.cell))
    p3, p2 = ((0, 0), (pad, pad), (pad, pad)), ((pad, pad), (pad, pad))
    g = np.pad(g, p3)
    dens = np.pad(np.asarray(model.density, float), p3, mode="edge")
    top = np.pad(ground, p2, mode="edge")
    x = model.x[0] + (np.arange(len(model.x) + 2 * pad) - pad) * model.cell
    y = model.y[0] + (np.arange(len(model.y) + 2 * pad) - pad) * model.cell
    rock = model.z[:, None, None] <= top[None]
    if rock.sum() > max_blocks:
        raise ValueError(f"{int(rock.sum()):,} blocks is too many for the pit optimiser (limit {max_blocks:,}): "
                         "use larger blocks")
    tonnes = dens * model.block_volume
    process = g * per_tonne - processing_cost > 0
    value = tonnes * (np.where(process, g * per_tonne - processing_cost, 0.0) - mining_cost)

    ident = np.full(rock.shape, -1, np.int64)
    ident[rock] = np.arange(rock.sum())
    n = int(rock.sum())
    v = value[rock]
    if not (v > 0).any():
        mined = np.zeros(rock.shape, bool)
    else:
        rows, cols = [], []
        nz, ny, nx = rock.shape
        for up, dj, di in precedence(model.cell, model.dz, slope):
            if up >= nz:
                continue
            a = ident[:nz - up, max(0, -dj):ny - max(0, dj), max(0, -di):nx - max(0, di)]
            b = ident[up:, max(0, dj):ny - max(0, -dj), max(0, di):nx - max(0, -di)]
            ok = (a >= 0) & (b >= 0)
            rows.append(a[ok])
            cols.append(b[ok])
        s, t = n, n + 1
        # Whole-number capacities: the largest total that fits in 32 bits sets the resolution.
        unit_v = max(v[v > 0].sum(), -v[v < 0].sum()) / SCALE
        cap = np.maximum(np.round(np.abs(v) / unit_v), 1).astype(np.int64)
        pos, neg = np.flatnonzero(v > 0), np.flatnonzero(v <= 0)
        r = np.concatenate([*rows, np.full(len(pos), s), neg])
        c = np.concatenate([*cols, pos, np.full(len(neg), t)])
        inf = 2 ** 31 - 1
        w = np.concatenate([np.full(sum(len(q) for q in rows), inf), cap[pos], cap[neg]]).astype(np.int32)
        graph = csr_matrix((w, (r, c)), shape=(n + 2, n + 2))
        flow = maximum_flow(graph, s, t).flow
        left = graph - flow
        left.data[left.data < 0] = 0
        left.eliminate_zeros()
        seen = breadth_first_order(left, s, return_predecessors=False)
        take = np.zeros(n + 2, bool)
        take[seen] = True
        mined = np.zeros(rock.shape, bool)
        mined[rock] = take[:n]
    ore = mined & process
    t_ore, t_all = float(tonnes[ore].sum()), float(tonnes[mined].sum())
    summary = {"element": element, "ore_tonnes": t_ore, "waste_tonnes": t_all - t_ore,
               "strip_ratio": (t_all - t_ore) / t_ore if t_ore else float("nan"),
               "mean_grade": float((tonnes[ore] * g[ore]).sum() / t_ore) if t_ore else 0.0,
               "value": float(value[mined].sum()), "blocks": int(mined.sum()),
               "breakeven_cutoff": processing_cost / per_tonne,
               "depth_m": float((top[None] - (model.z[:, None, None] - model.dz / 2))[mined].max()) if mined.any() else 0.0,
               "at_model_edge": bool(mined[:, 0].any() or mined[:, -1].any() or mined[:, :, 0].any()
                                     or mined[:, :, -1].any()) if pad == 0 else False,
               "reaches_model_floor": bool(mined[0].any())}
    return PitShell(x, y, model.z, model.cell, model.dz, mined, ore, top, summary)
