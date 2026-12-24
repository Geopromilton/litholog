"""Horizon-based layer model (GMS-style "horizons → solids").

Why: an indicator (voxel) model decides each voxel by the lithology most
boreholes have *at that depth*. A thin layer that occurs at different depths in
different holes (e.g. a water-bearing fracture zone) rarely wins that vote and
breaks into isolated lenses, although it is present in almost every hole.

How:
1. Horizons: every layer occurrence is matched across all boreholes by
   progressive multiple-sequence alignment of the borehole logs (the same
   sequence/depth correlation used for cross-sections). Repeated units become
   separate horizons ("Fractured layer · zone 1", "· zone 2", ...).
2. The thickness of each horizon is interpolated as a continuous surface: zero
   where the horizon is absent in a hole (pinch-out), unknown below the drilled
   depth.
3. Horizons are stacked from the ground surface (DEM or collars) downwards, so
   surfaces never cross; the base of drilling truncates the stack.
4. Volumes are integrated exactly from the thickness grids; solids are meshed
   directly from the horizon surfaces (smooth, no voxel steps).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .correlate import Unit, align, units
from .grid import coverage, hull_mask, interpolate, make_axes
from .model3d import BlockModel, water_surface


def _depth_units(bh):
    """Merged units of a borehole in the depth datum (top = -depth)."""
    return units(bh, datum="depth")


def assign_horizons(project, scale: float = 25.0):
    """Match every layer occurrence across the boreholes.

    Returns ``(master, assignment)``: ``master`` lists the horizons from top to bottom as dicts
    (code, mean top and bottom, n = number of holes); ``assignment[borehole_id]`` is a list of
    ``(horizon index, Unit)`` in downhole order.
    """
    holes = [(bh.id, _depth_units(bh)) for bh in project if pd.notna(bh.x)]
    holes = [(b, us) for b, us in holes if us]
    if not holes:
        raise ValueError("No boreholes with lithology and coordinates")
    holes.sort(key=lambda h: -len(h[1]))  # the most complete log seeds the master sequence
    master = [{"code": u.code, "top": u.top, "bot": u.bot, "n": 1} for u in holes[0][1]]

    def as_units(ms):
        return [Unit(m["top"], m["bot"], m["code"]) for m in ms]

    for _, us in holes[1:]:
        new = []
        for i, j in align(us, as_units(master), scale):
            if i is not None and j is not None and us[i].code == master[j]["code"]:
                m = master[j]
                n = m["n"]
                m["top"] = (m["top"] * n + us[i].top) / (n + 1)
                m["bot"] = (m["bot"] * n + us[i].bot) / (n + 1)
                m["n"] = n + 1
                new.append(m)
                continue
            if j is not None:
                new.append(master[j])
            if i is not None:
                new.append({"code": us[i].code, "top": us[i].top, "bot": us[i].bot, "n": 1})
        master = new

    # Second pass: align every hole to the finished master sequence.
    assignment = {}
    mu = as_units(master)
    for bid, us in holes:
        got = []
        for i, j in align(us, mu, scale):
            if i is None:
                continue
            if j is not None and master[j]["code"] == us[i].code:
                got.append((j, us[i]))
                continue
            used = {g[0] for g in got}
            cands = [k for k, m in enumerate(master)
                     if m["code"] == us[i].code and k not in used and (not got or k > got[-1][0])]
            if not cands:
                continue
            k = min(cands, key=lambda k: abs(master[k]["top"] - us[i].top))
            got.append((k, us[i]))
        assignment[bid] = got
    return _merge_equivalent(master, assignment)


def _merge_equivalent(master, assignment):
    """Join horizons of the same unit that no hole shows together and that can swap without
    changing the order of layers in any hole; drop horizons no hole uses."""
    while True:
        sets = {bid: {k for k, _ in got} for bid, got in assignment.items()}
        merged = False
        for j in range(len(master)):
            for k in range(j + 1, len(master)):
                if master[j]["code"] != master[k]["code"]:
                    continue
                between = set(range(j + 1, k))
                if any(j in s and k in s for s in sets.values()):
                    continue
                if not any(k in s and s & between for s in sets.values()):
                    src, dst = k, j
                elif not any(j in s and s & between for s in sets.values()):
                    src, dst = j, k
                else:
                    continue
                for bid, got in assignment.items():
                    assignment[bid] = [(dst if h == src else h, u) for h, u in got]
                merged = True
                break
            if merged:
                break
        if not merged:
            break
        used = sorted({h for got in assignment.values() for h, _ in got})
        remap = {h: i for i, h in enumerate(used)}
        master = [master[h] for h in used]
        for bid, got in assignment.items():
            assignment[bid] = sorted(((remap[h], u) for h, u in got), key=lambda t: t[0])
    for k, m in enumerate(master):
        us = [u for got in assignment.values() for h, u in got if h == k]
        m["n"] = len(us)
        if us:
            m["top"] = float(np.mean([u.top for u in us]))
            m["bot"] = float(np.mean([u.bot for u in us]))
    return master, assignment


def horizon_labels(horizons, legend):
    """Layer names; repeated units are numbered as zones."""
    total, seen = {}, {}
    for h in horizons:
        total[h["code"]] = total.get(h["code"], 0) + 1
    out = []
    for h in horizons:
        seen[h["code"]] = seen.get(h["code"], 0) + 1
        name = legend.get(h["code"]).name
        out.append(name if total[h["code"]] == 1 else f"{name} · zone {seen[h['code']]}")
    return out


def horizon_table(project, horizons, assignment) -> pd.DataFrame:
    """One row per hole: x, y, ground, depth and the thickness h0, h1 ... of each horizon.

    0 = the hole passed the horizon's position without meeting it (pinched out);
    NaN = below the drilled depth, so unknown."""
    rows = []
    for bh in project:
        if bh.id not in assignment:
            continue
        got = dict((k, u) for k, u in assignment[bh.id])
        last = max(got) if got else -1
        us = _depth_units(bh)
        row = {"borehole_id": bh.id, "x": bh.x, "y": bh.y,
               "ground": bh.elevation if bh.has_elevation else np.nan,
               "depth": -us[-1].bot if us else np.nan}
        for k in range(len(horizons)):
            row[f"h{k}"] = got[k].thick if k in got else (0.0 if k < last else np.nan)
        rows.append(row)
    return pd.DataFrame(rows)


def horizon_thickness(tab: pd.DataFrame, n: int, gx, gy, method="idw", constraints=None, horizons=None) -> list:
    """Thickness grid of each horizon, with pinch-outs and the geologist's constraints."""
    hx0, hy0 = tab["x"].to_numpy(float), tab["y"].to_numpy(float)
    shape = (len(gy), len(gx))
    spacing = 0.0
    if constraints is not None:
        from scipy.spatial import cKDTree

        xy = np.column_stack([hx0, hy0])
        spacing = float(np.median(cKDTree(xy).query(xy, k=2)[0][:, 1])) if len(xy) > 2 else 500.0
    thick = []
    for k in range(n):
        v = tab[f"h{k}"]
        ok = v.notna().to_numpy()
        hx, hy, vv = hx0[ok], hy0[ok], v[ok].to_numpy(float)
        code = horizons[k]["code"] if horizons else None
        if constraints is not None and horizons:
            extra = constraints.extra_points(k, code, spacing)
            if len(extra):
                hx, hy, vv = np.r_[hx, extra[:, 0]], np.r_[hy, extra[:, 1]], np.r_[vv, extra[:, 2]]
        if len(vv) >= 2:
            t = np.clip(interpolate(hx, hy, vv, gx, gy, method), 0, None)
            if (vv <= 0).any():
                # Presence (1) or absence (0) interpolated the same way fades the layer out between
                # a hole that has it and one that does not, instead of leaving a thin skin.
                ind = interpolate(hx, hy, (vv > 0).astype(float), gx, gy, method)
                t = t * np.clip((ind - 0.35) / 0.3, 0, 1)
        elif len(vv) == 1:
            t = np.full(shape, float(vv[0]))
        else:
            t = np.zeros(shape)
        if constraints is not None and horizons:
            m = constraints.absent_mask(k, code, gx, gy)
            if m is not None:
                t = np.where(m, 0.0, t)
        thick.append(t)
    return thick


def predict_log(project, x: float, y: float, method="idw", scale: float = 25.0, constraints=None):
    """Predicted log [(top depth, bottom depth, code)] at a point, from the horizon model."""
    horizons, assignment = assign_horizons(project, scale)
    tab = horizon_table(project, horizons, assignment)
    gx, gy = np.array([float(x)]), np.array([float(y)])
    hx, hy = tab["x"].to_numpy(float), tab["y"].to_numpy(float)
    base = float(np.clip(interpolate(hx, hy, tab["depth"], gx, gy, "linear"), 0, None)[0, 0])
    thick = [float(t[0, 0]) for t in horizon_thickness(tab, len(horizons), gx, gy, method, constraints, horizons)]
    out, d = [], 0.0
    for k, (h, t) in enumerate(zip(horizons, thick)):
        top = min(d, base)
        bot = base if k == len(thick) - 1 else min(d + t, base)
        if bot > top + 1e-6:
            out.append((top, bot, h["code"]))
        d += t
    return out


def build_horizon_model(project, cell: float | None = None, dz: float | None = None, method="idw",
                        boundary=None, dem=None, target: int = 120, scale: float = 25.0,
                        constraints=None) -> BlockModel:
    """Layer model of the whole area, returned as a BlockModel with the horizon surfaces attached."""
    horizons, assignment = assign_horizons(project, scale)
    tab = horizon_table(project, horizons, assignment)
    hx, hy = tab["x"].to_numpy(float), tab["y"].to_numpy(float)
    if boundary is not None:
        bx0, bx1, by0, by1 = boundary.bbox
        gx, gy, cell = make_axes(np.r_[hx, bx0, bx1], np.r_[hy, by0, by1], cell, margin=0.01, target=target)
        inside = boundary.mask(gx, gy)
    else:
        gx, gy, cell = make_axes(hx, hy, cell, target=target)
        inside = (hull_mask(hx, hy, gx, gy, cell) if len(tab) >= 3
                  else np.ones((len(gy), len(gx)), bool))

    # Holes without a surveyed elevation must not pull the ground down to 0 m.
    has_z = tab["ground"].notna().to_numpy()
    if has_z.any():
        ground = interpolate(hx[has_z], hy[has_z], tab["ground"][has_z], gx, gy,
                             "linear" if has_z.sum() >= 3 else "idw")
    else:
        ground = np.zeros((len(gy), len(gx)))
    if dem is not None:
        from .dem import sample_on_grid

        g = sample_on_grid(dem, gx, gy)
        ground = np.where(np.isfinite(g), g, ground)
    base_depth = np.clip(interpolate(hx, hy, tab["depth"], gx, gy, "linear"), 0, None)

    thick = horizon_thickness(tab, len(horizons), gx, gy, method, constraints, horizons)
    tops, bots = [], []
    d = np.zeros(ground.shape)
    for k, t in enumerate(thick):
        top_d = np.minimum(d, base_depth)
        bot_d = base_depth if k == len(thick) - 1 else np.minimum(d + t, base_depth)
        bot_d = np.maximum(bot_d, top_d)
        tops.append(ground - top_d)
        bots.append(ground - bot_d)
        d = d + t
    for arr in tops + bots:
        arr[~inside] = np.nan

    # Voxel version of the same model, for sections, property views and the exports.
    codes = list(dict.fromkeys(h["code"] for h in horizons))
    zlo = float(np.nanmin(bots[-1]))
    zhi = float(np.nanmax(np.where(inside, ground, np.nan)))
    if not dz:
        dz = max(0.5, round((zhi - zlo) / 100, 1))
    gz = np.arange(zlo + dz / 2, zhi + dz, dz)
    lith = np.full((len(gz), len(gy), len(gx)), -1, int)
    for iz, z in enumerate(gz):
        layer = np.full(ground.shape, -1)
        for k, h in enumerate(horizons):
            sel = (z <= tops[k]) & (z > bots[k])
            layer = np.where(sel & (layer < 0), codes.index(h["code"]), layer)
        lith[iz] = np.where(inside, layer, -1)
    prob = np.zeros(lith.shape + (len(codes),), np.float32)
    for c in range(len(codes)):
        prob[..., c] = lith == c

    area = cell * cell
    hvol = [float(np.nansum(np.where(inside, t - b, 0))) * area for t, b in zip(tops, bots)]
    voxel = cell * cell * dz
    expected = np.zeros(len(codes))
    for h, v in zip(horizons, hvol):
        expected[codes.index(h["code"])] += v / voxel

    holes = [(bh.id, bh.x, bh.y, units(bh)) for bh in project if pd.notna(bh.x) and units(bh)]
    cov = coverage(hx, hy, gx, gy, inside) if boundary is not None else None
    model = BlockModel(gx, gy, gz, cell, dz, lith, codes, expected, boundary, cov, prob, ground,
                       np.where(inside, bots[-1], np.nan), inside, holes)
    wt = water_surface([bh for bh in project if pd.notna(bh.x)], gx, gy)
    model.water_table = np.minimum(wt, ground) if wt is not None else None
    model.horizons = horizons
    model.h_labels = horizon_labels(horizons, project.legend)
    model.h_top, model.h_bot, model.h_thick = tops, bots, thick
    model.h_volumes = hvol
    model.h_table = tab
    model.kind = "horizon"
    model.interp = method
    model.constraints = constraints
    lone = sum(h["n"] <= 1 for h in horizons)
    model.h_note = (f"{lone} of {len(horizons)} horizons occur in a single borehole only: the layers do not "
                    "continue between holes, so the voxel method may represent this data better."
                    if len(horizons) > 4 and lone > len(horizons) / 2 else "")
    return model


def horizon_volumes(model, legend=None) -> pd.DataFrame:
    """Thickness, extent and volume of each horizon."""
    rows = []
    for k, (h, lab, v) in enumerate(zip(model.horizons, model.h_labels, model.h_volumes)):
        t = model.h_top[k] - model.h_bot[k]
        there = model.inside & (t > 0.01)
        rows.append({"horizon": k + 1, "code": h["code"], "layer": lab, "holes_present": h["n"],
                     "mean_thickness_m": float(t[there].mean()) if there.any() else 0.0,
                     "area_present_pct": float(100 * there.sum() / max(model.inside.sum(), 1)),
                     "volume_mcm": v / 1e6})
    return pd.DataFrame(rows)


def _layer_mesh(x, y, top, bot, cell_ok):
    """Closed triangle mesh between two surfaces over the active grid cells."""
    ny, nx = top.shape
    X, Y = np.meshgrid(x, y)
    nn = ny * nx
    verts = np.vstack([np.column_stack([X.ravel(), Y.ravel(), np.nan_to_num(top).ravel()]),
                       np.column_stack([X.ravel(), Y.ravel(), np.nan_to_num(bot).ravel()])])
    idx = np.arange(nn).reshape(ny, nx)
    cj, ci = np.nonzero(cell_ok)
    a, b = idx[cj, ci], idx[cj, ci + 1]
    c, d = idx[cj + 1, ci + 1], idx[cj + 1, ci]
    faces = [np.column_stack([a, b, c]), np.column_stack([a, c, d]),
             np.column_stack([a + nn, c + nn, b + nn]), np.column_stack([a + nn, d + nn, c + nn])]
    pad = np.pad(cell_ok, 1, constant_values=False)
    # Side walls wherever a cell has no active neighbour, wound so that normals point outwards.
    for (dj, di), (p, q) in {(-1, 0): ((0, 0), (0, 1)), (1, 0): ((1, 1), (1, 0)),
                             (0, -1): ((1, 0), (0, 0)), (0, 1): ((0, 1), (1, 1))}.items():
        nb = pad[1 + dj:1 + dj + cell_ok.shape[0], 1 + di:1 + di + cell_ok.shape[1]]
        wj, wi = np.nonzero(cell_ok & ~nb)
        p0 = idx[wj + p[0], wi + p[1]]
        p1 = idx[wj + q[0], wi + q[1]]
        faces += [np.column_stack([p0, p1 + nn, p1]), np.column_stack([p0, p0 + nn, p1 + nn])]
    return verts, np.vstack(faces) if faces else np.zeros((0, 3), int)


def horizon_solids(model, cutaway: str | None = None, only=None, per_horizon: bool = False):
    """Closed solids straight from the horizon surfaces, one per unit (or per horizon)."""
    from .solid import Solid

    ins = model.inside
    cells_in = ins[:-1, :-1] & ins[1:, :-1] & ins[:-1, 1:] & ins[1:, 1:]
    if cutaway:
        xm, ym = np.median(model.x), np.median(model.y)
        cx = (model.x[:-1] + model.x[1:]) / 2
        cy = (model.y[:-1] + model.y[1:]) / 2
        CX, CY = np.meshgrid(cx, cy)
        quad = (CX < xm if "w" in cutaway else CX > xm) & (CY < ym if "s" in cutaway else CY > ym)
        cells_in = cells_in & ~quad
    groups = {}
    for k, h in enumerate(model.horizons):
        if only and h["code"] not in only:
            continue
        t, b = model.h_top[k], model.h_bot[k]
        th = np.nan_to_num(t - b)
        cell_ok = cells_in & (th[:-1, :-1] + th[1:, :-1] + th[:-1, 1:] + th[1:, 1:] > 0.02)
        if not cell_ok.any():
            continue
        groups.setdefault(k if per_horizon else h["code"], []).append(_layer_mesh(model.x, model.y, t, b, cell_ok))
    solids = []
    for key, parts in groups.items():
        code = model.horizons[key]["code"] if per_horizon else key
        vs, fs, off = [], [], 0
        for v, f in parts:
            vs.append(v)
            fs.append(f + off)
            off += len(v)
        V, F = np.vstack(vs), np.vstack(fs)
        used = np.unique(F)
        remap = np.full(len(V), -1)
        remap[used] = np.arange(len(used))
        solids.append(Solid(code, V[used], remap[F].astype(np.int32), key if per_horizon else None))
    return solids
