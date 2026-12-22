"""Grade block models from the Assays, Survey and Boreholes sheets.

Assays are composited down the hole, placed in 3D along the surveyed path, then estimated into
blocks by inverse distance, ordinary block kriging or nearest neighbour, in one or more search
passes. Blocks above the ground surface, outside the study area (or, without one, more than half a
hole spacing beyond the outer holes), or outside the chosen geological domain are left out. Tools to check the result: swath plots, leave-one-hole-out cross-validation
and declustered means; and to report it: grade-tonnage tables by cut-off.

The search pass of each block is a measure of how well it is informed. It is not a JORC, NI 43-101
or UNFC resource category: that is a Competent Person's decision.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from .assay import composite_assays
from .geostat import SearchEllipsoid, Variogram, auto_variogram, decluster, estimate
from .project import Project

DENSITY_NAMES = ("density", "bulk_density", "sg", "specific_gravity")
UNITS = {"%": ("%", 1e-2, "t"), "g/t": ("g/t", 1e-6, "t"), "ppm": ("ppm", 1e-6, "t"), "ppb": ("ppb", 1e-9, "t")}


def guess_unit(element: str) -> str:
    """Unit from the column name ("au_gpt" -> g/t); per cent when it doesn't say."""
    e = str(element).lower()
    for tail, unit in (("ppb", "ppb"), ("ppm", "ppm"), ("gpt", "g/t"), ("g_t", "g/t"), ("pct", "%")):
        if tail in e:
            return unit
    return "g/t" if e in ("au", "ag", "pt", "pd") else "%"


@dataclass
class GradeBlockModel:
    """Regular block model with grades, density and how each block was estimated."""
    x: np.ndarray       # block centres X (nx,)
    y: np.ndarray       # block centres Y (ny,)
    z: np.ndarray       # block centres Z (nz,)
    cell: float         # horizontal block size (m)
    dz: float           # vertical block size (m)
    grades: dict        # element -> (nz, ny, nx) float array
    density: np.ndarray            # (nz, ny, nx) bulk density, t/m3
    mask: np.ndarray               # (nz, ny, nx) True where the block has a grade
    passes: dict = field(default_factory=dict)     # element -> search pass that filled the block (0 = none)
    variance: dict = field(default_factory=dict)   # element -> kriging variance
    slope: dict = field(default_factory=dict)      # element -> slope of regression
    composites: pd.DataFrame | None = None
    settings: dict = field(default_factory=dict)

    @property
    def block_volume(self) -> float:
        return float(self.cell * self.cell * self.dz)

    @property
    def elements(self) -> list[str]:
        return list(self.grades)

    def _grade(self, element):
        if element not in self.grades:
            raise KeyError(f"Element '{element}' not in block model (available: {list(self.grades)})")
        return self.grades[element]

    def grade_tonnage(self, cutoffs=None, element: str | None = None, unit: str | None = None,
                      passes=None) -> pd.DataFrame:
        """Tonnes, mean grade and metal above each cut-off.

        ``metal_content`` is in tonnes for per cent and in kg for g/t, ppm and ppb. ``passes``
        limits the table to blocks filled in those search passes."""
        element = element or self.elements[0]
        g = self._grade(element)
        unit = unit or guess_unit(element)
        if unit not in UNITS:
            raise ValueError(f"Unknown grade unit '{unit}' ({', '.join(UNITS)})")
        valid = self.mask & np.isfinite(g)
        if passes and element in self.passes:
            valid &= np.isin(self.passes[element], list(passes))
        gv, t = g[valid].astype(float), self.density[valid].astype(float) * self.block_volume
        if cutoffs is None:
            top = float(np.percentile(gv, 99)) if len(gv) else 1.0
            cutoffs = np.linspace(0, top, 21)
        total, factor = t.sum(), UNITS[unit][1] * (1.0 if unit == "%" else 1000.0)
        rows = []
        for co in sorted(float(c) for c in cutoffs):
            ore = gv >= co
            tonnes = float(t[ore].sum())
            mean = float((t[ore] * gv[ore]).sum() / tonnes) if tonnes > 0 else 0.0
            rows.append({"cutoff": co, "ore_blocks": int(ore.sum()), "ore_volume_m3": int(ore.sum()) * self.block_volume,
                         "ore_tonnes": tonnes, "avg_grade": mean, "metal_content": tonnes * mean * factor,
                         "metal_unit": "t" if unit == "%" else "kg", "unit": unit,
                         "waste_tonnes": float(total - tonnes)})
        return pd.DataFrame(rows)

    def pass_table(self, element: str) -> pd.DataFrame:
        """Tonnes and grade by search pass."""
        g, p = self._grade(element), self.passes.get(element)
        rows = []
        for k in sorted(set(np.unique(p)) - {0}) if p is not None else []:
            m = self.mask & (p == k) & np.isfinite(g)
            t = self.density[m].astype(float) * self.block_volume
            rows.append({"search_pass": int(k), "blocks": int(m.sum()), "tonnes": float(t.sum()),
                         "mean_grade": float((t * g[m]).sum() / t.sum()) if m.any() else np.nan})
        return pd.DataFrame(rows)

    def swath(self, element: str, axis: str = "x", bins: int = 20) -> pd.DataFrame:
        """Mean block grade and mean (declustered) composite grade in slices along an axis."""
        g = self._grade(element)
        ax = "xyz".index(axis)
        centre = (self.x, self.y, self.z)[ax]
        step = self.dz if axis == "z" else self.cell
        edges = np.linspace(centre[0] - step / 2, centre[-1] + step / 2, min(bins, len(centre)) + 1)
        k, j, i = np.nonzero(self.mask & np.isfinite(g))
        pos = (self.x[i], self.y[j], self.z[k])[ax]
        gv, t = g[k, j, i].astype(float), self.density[k, j, i].astype(float)
        c = self.composites.dropna(subset=[element]) if self.composites is not None else pd.DataFrame()
        w = decluster(c[["x", "y", "z"]], c[element])[0] if len(c) > 5 else np.ones(len(c))
        rows = []
        for a, b in zip(edges[:-1], edges[1:]):
            m = (pos >= a) & (pos < b)
            cm = ((c[axis] >= a) & (c[axis] < b)).to_numpy() if len(c) else np.zeros(0, bool)
            rows.append({"from": a, "to": b, "blocks": int(m.sum()),
                         "block_grade": float(np.average(gv[m], weights=t[m])) if m.any() else np.nan,
                         "composites": int(cm.sum()),
                         "composite_grade": float(np.average(c[element][cm], weights=w[cm])) if cm.any() else np.nan})
        return pd.DataFrame(rows)

    def check_means(self, element: str) -> dict:
        """Global mean of the blocks against the raw and declustered composites."""
        c = self.composites.dropna(subset=[element])
        g = self._grade(element)
        m = self.mask & np.isfinite(g)
        w, cell = decluster(c[["x", "y", "z"]], c[element]) if len(c) > 5 else (np.ones(len(c)), 0.0)
        return {"composites_mean": float(c[element].mean()),
                "declustered_mean": float(np.average(c[element], weights=w)), "decluster_cell_m": cell,
                "block_mean": float(np.average(g[m], weights=self.density[m])) if m.any() else np.nan}

    def to_frame(self) -> pd.DataFrame:
        """One row per block that has a grade."""
        k, j, i = np.nonzero(self.mask)
        out = {"x": self.x[i], "y": self.y[j], "z": self.z[k], "dx": self.cell, "dy": self.cell, "dz": self.dz,
               "density": self.density[k, j, i]}
        for e, g in self.grades.items():
            out[e] = g[k, j, i]
            if e in self.passes:
                out[f"{e}_pass"] = self.passes[e][k, j, i]
            if e in self.variance:
                out[f"{e}_kvar"] = self.variance[e][k, j, i]
                out[f"{e}_slope"] = self.slope[e][k, j, i]
        return pd.DataFrame(out)

    def write_csv(self, path: Path | str, element: str | None = None) -> Path:
        """Block centres, sizes and attributes as CSV: imports into the mine-planning packages."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        df = self.to_frame()
        if element:
            df = df[np.isfinite(df[element])]
        df.to_csv(p, index=False, float_format="%.6g")
        return p

    def write_vtk(self, path: Path | str) -> Path:
        """Rectilinear grid with the grades as cell data (ParaView, PyVista)."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        ex, ey = (np.append(a - self.cell / 2, a[-1] + self.cell / 2) for a in (self.x, self.y))
        ez = np.append(self.z - self.dz / 2, self.z[-1] + self.dz / 2)
        with open(p, "w") as f:
            f.write("# vtk DataFile Version 3.0\nLithoLog grade block model\nASCII\nDATASET RECTILINEAR_GRID\n")
            f.write(f"DIMENSIONS {len(ex)} {len(ey)} {len(ez)}\n")
            for n, a in (("X", ex), ("Y", ey), ("Z", ez)):
                f.write(f"{n}_COORDINATES {len(a)} double\n" + " ".join(f"{v:.3f}" for v in a) + "\n")
            f.write(f"CELL_DATA {self.mask.size}\n")
            for e, g in {**self.grades, "density": self.density}.items():
                f.write(f"SCALARS {str(e).replace(' ', '_')} float 1\nLOOKUP_TABLE default\n")
                vals = np.where(self.mask & np.isfinite(g), g, -99.0).ravel()
                for s in range(0, len(vals), 12):
                    f.write(" ".join(f"{v:.5g}" for v in vals[s:s + 12]) + "\n")
        return p


def assay_composites(project: Project, elements=None, composite_len: float = 1.0, top_cuts=None,
                     min_length: float | None = None, domain=None) -> pd.DataFrame:
    """Composites of the whole project with their 3D position and logged unit (``code``).

    With ``domain`` (unit codes) compositing starts again at each contact and only composites in
    those units are kept."""
    elements = list(elements or project.grade_columns)
    keep = {str(c).upper() for c in domain} if domain else None
    parts = []
    for bh in project:
        if not len(bh.assays) or pd.isna(bh.x) or pd.isna(bh.y):
            continue
        lith = bh.lithology.dropna(subset=["from", "to"])
        cuts = None
        if keep is not None and len(lith):
            code = lith["code"].astype(str).str.upper().isin(keep).to_numpy()
            cuts = {bh.id: [float(f) for f, a, b in zip(lith["from"].iloc[1:], code[:-1], code[1:]) if a != b]}
        c = composite_assays(bh.assays, composite_len, composite_len / 2 if min_length is None else min_length,
                             elements, top_cuts, contacts=cuts)
        if c.empty:
            continue
        c[["x", "y", "z"]] = bh.path(c["mid"].to_numpy(float))
        c["code"] = [_code_at(lith, m) for m in c["mid"]]
        parts.append(c)
    if not parts:
        raise ValueError("No assayed boreholes with coordinates in this project (Assays sheet: Borehole ID, "
                         "From, To and one column per element)")
    out = pd.concat(parts, ignore_index=True)
    if keep is not None:
        out = out[out["code"].str.upper().isin(keep)].reset_index(drop=True)
        if out.empty:
            raise ValueError(f"No assays inside the chosen units ({', '.join(sorted(keep))})")
    return out


def _code_at(lith, depth) -> str:
    hit = lith[(lith["from"] <= depth) & (lith["to"] > depth)]
    return str(hit["code"].iloc[0]) if len(hit) else ""


def default_search(comps: pd.DataFrame, composite_len: float, dz: float) -> SearchEllipsoid:
    """Search from the drilling: 1.5 x the median hole spacing across, about ten composites up and down."""
    from scipy.spatial import cKDTree

    holes = comps.groupby("borehole_id")[["x", "y"]].mean().to_numpy()
    d = float(np.median(cKDTree(holes).query(holes, k=2)[0][:, 1])) if len(holes) > 1 else 50.0
    r = max(1.5 * d, 1.0)
    return SearchEllipsoid(r, r, max(10 * composite_len, 2 * dz))


# (search radius multiple, minimum samples, minimum holes) of each pass
DEFAULT_PASSES = ((1.0, 4, 2), (2.0, 2, 1))


def build_grade_model(project: Project, elements: Optional[list[str]] = None, cell: float = 50.0, dz: float = 5.0,
                      power: float = 2.0, default_density: float = 2.7, composite_len: float = 1.0,
                      ellipsoid: Optional[SearchEllipsoid] = None, method: str = "idw", variograms=None,
                      passes=DEFAULT_PASSES, max_samples: int = 16, max_per_hole: int | None = 6, top_cuts=None,
                      domain=None, lith_model=None, dem=None, boundary=None, density_by_code=None,
                      max_blocks: int = 3_000_000, progress=None) -> GradeBlockModel:
    """Estimate a grade block model.

    ``method``: "idw", "ok" (ordinary block kriging; ``variograms`` = {element: Variogram}, fitted
    automatically where missing) or "nn". ``domain``: unit codes the estimate is limited to; with a
    ``lith_model`` (from ``build_model`` or ``build_horizon_model``) blocks are limited to the same
    units. ``dem``: ground surface; without one it is interpolated from the collars. Bulk density
    comes from a density column in the Assays sheet, else ``density_by_code``, else
    ``default_density`` (t/m3)."""
    elements = list(elements or [c for c in project.grade_columns if c not in DENSITY_NAMES])
    if not elements:
        raise ValueError("The Assays sheet has no grade columns")
    missing = [e for e in elements if e not in project.assays.columns]
    if missing:
        raise ValueError(f"Not in the Assays sheet: {', '.join(missing)}")
    if cell <= 0 or dz <= 0:
        raise ValueError("Block sizes must be greater than zero")
    dens_col = next((c for c in project.grade_columns if c in DENSITY_NAMES), None)
    comps = assay_composites(project, elements + ([dens_col] if dens_col else []), composite_len, top_cuts,
                             domain=domain)
    ell = ellipsoid or default_search(comps, composite_len, dz)

    # Model box: the composites plus the reach of the widest search pass, on round coordinates.
    reach = np.abs(ell.rotation_matrix() * ell.ranges).max(1) * max(p[0] for p in passes)
    lo = comps[["x", "y", "z"]].min().to_numpy(float) - reach
    hi = comps[["x", "y", "z"]].max().to_numpy(float) + reach
    if boundary is not None:
        bx = boundary.bbox
        lo[:2], hi[:2] = np.maximum(lo[:2], [bx[0], bx[2]]), np.minimum(hi[:2], [bx[1], bx[3]])
    size = np.array([cell, cell, dz])
    a = np.floor(lo / size) * size
    n = np.maximum(np.ceil((hi - a) / size).astype(int), 1)
    if n.prod() > max_blocks:
        raise ValueError(f"{int(n.prod()):,} blocks is more than the limit of {max_blocks:,}: use larger blocks "
                         f"or a shorter search")
    gx, gy, gz = (a[i] + (np.arange(n[i]) + 0.5) * size[i] for i in range(3))
    shape = (len(gz), len(gy), len(gx))

    ground = ground_surface(project, gx, gy, dem)
    allowed = gz[:, None, None] <= ground[None]
    if boundary is not None:
        allowed &= boundary.mask(gx, gy)[None]
    else:
        allowed &= _drilled_area(comps, gx, gy)[None]
    if domain and lith_model is not None:
        allowed &= _in_units(lith_model, domain, gx, gy, gz)
    k, j, i = np.nonzero(allowed)
    T = np.column_stack([gx[i], gy[j], gz[k]])

    P, ids = comps[["x", "y", "z"]].to_numpy(float), comps["borehole_id"].to_numpy()
    model = GradeBlockModel(gx, gy, gz, float(cell), float(dz), {}, np.full(shape, default_density, np.float32),
                            np.zeros(shape, bool), composites=comps)
    used_vario, notes = {}, []
    for ne, e in enumerate(elements):
        v = comps[e].to_numpy(float)
        if not np.isfinite(v).any():
            notes.append(f"{e}: no assays, not estimated")
            continue
        vg = (variograms or {}).get(e)
        if method == "ok" and vg is None:
            vg, _, nt = auto_variogram(P, v, ids)
            notes += [f"{e}: {t}" for t in nt]
        val, var, slo = (np.full(len(T), np.nan) for _ in range(3))
        npass = np.zeros(len(T), np.int8)
        for q, (mult, min_n, min_h) in enumerate(passes, 1):
            todo = np.flatnonzero(npass == 0)
            if not len(todo):
                break
            est = estimate(P, v, T[todo], ell.expanded(mult), method, power, vg, min_n, max_samples, ids, min_h,
                           max_per_hole, (cell, cell, dz) if method == "ok" else None)
            ok = np.isfinite(est.value)
            val[todo[ok]], var[todo[ok]], slo[todo[ok]] = est.value[ok], est.variance[ok], est.slope[ok]
            npass[todo[ok]] = q
            if progress:
                progress(ne * len(passes) + q, len(elements) * len(passes))
        neg = val < 0
        if neg.any():  # kriging weights can be negative; a grade cannot
            notes.append(f"{e}: {int(neg.sum())} blocks with a negative kriged grade set to 0")
            val[neg] = 0.0
        g, p = np.full(shape, np.nan, np.float32), np.zeros(shape, np.int8)
        g[k, j, i], p[k, j, i] = val, npass
        model.grades[e], model.passes[e] = g, p
        if method == "ok":
            used_vario[e] = vg
            for store, arr in ((model.variance, var), (model.slope, slo)):
                f = np.full(shape, np.nan, np.float32)
                f[k, j, i] = arr
                store[e] = f
        model.mask |= np.isfinite(g)
    if not model.grades:
        raise ValueError("None of the chosen elements has assays")

    if density_by_code and lith_model is not None:
        for c, d in density_by_code.items():
            model.density[_in_units(lith_model, [c], gx, gy, gz)] = d
    if dens_col:
        est = estimate(P, comps[dens_col].to_numpy(float), T, ell.expanded(passes[-1][0]), "idw", 2.0,
                       max_samples=max_samples)
        ok = np.isfinite(est.value)
        model.density[k[ok], j[ok], i[ok]] = est.value[ok]
        notes.append(f"Density estimated from the '{dens_col}' column")
    model.settings = {"method": method, "power": power, "composite_len": composite_len, "ellipsoid": ell,
                      "passes": tuple(passes), "variograms": used_vario, "top_cuts": dict(top_cuts or {}),
                      "domain": list(domain or []), "default_density": default_density, "notes": notes,
                      "max_samples": max_samples, "max_per_hole": max_per_hole,
                      "ground": "DEM" if dem is not None else "collars"}
    return model


def _drilled_area(comps, gx, gy) -> np.ndarray:
    """Columns inside the outline of the drilling, widened by half the median hole spacing."""
    from scipy.spatial import cKDTree

    from .grid import _nearly_collinear, hull_mask

    holes = comps.groupby("borehole_id")[["x", "y"]].mean().to_numpy()
    d = float(np.median(cKDTree(holes).query(holes, k=2)[0][:, 1])) if len(holes) > 1 else np.inf
    xy = np.unique(comps[["x", "y"]].round(2).to_numpy(), axis=0)
    if len(holes) >= 3 and not _nearly_collinear(xy[:, 0], xy[:, 1]):
        return hull_mask(xy[:, 0], xy[:, 1], gx, gy, d / 2)
    X, Y = np.meshgrid(gx, gy)
    near = cKDTree(xy).query(np.column_stack([X.ravel(), Y.ravel()]))[0]
    return (near <= d / 2).reshape(X.shape)


def ground_surface(project: Project, gx, gy, dem=None) -> np.ndarray:
    """Ground elevation on a grid: the DEM where it has data, else interpolated from the collars."""
    from .grid import interpolate

    b = project.boreholes.dropna(subset=["x", "y", "elevation"])
    if len(b):
        g = interpolate(b["x"], b["y"], b["elevation"], gx, gy, "linear" if len(b) >= 4 else "idw")
    else:
        g = np.zeros((len(gy), len(gx)))
    if dem is not None:
        from .dem import sample_on_grid

        s = sample_on_grid(dem, gx, gy)
        g = np.where(np.isfinite(s), s, g)
    return g


def _in_units(lith_model, codes, gx, gy, gz) -> np.ndarray:
    """Blocks whose centre lies in one of the units of a lithology model."""
    want = [n for n, c in enumerate(lith_model.codes) if str(c).upper() in {str(q).upper() for q in codes}]

    def near(axis, step, q):
        i = np.round((q - axis[0]) / step).astype(int)
        return np.clip(i, 0, len(axis) - 1), (i >= 0) & (i < len(axis))

    (i, oi), (j, oj), (k, ok) = (near(lith_model.x, lith_model.cell, gx), near(lith_model.y, lith_model.cell, gy),
                                 near(lith_model.z, lith_model.dz, gz))
    inside = ok[:, None, None] & oj[None, :, None] & oi[None, None, :]
    return np.isin(lith_model.lith[np.ix_(k, j, i)], want) & inside


def cross_validate_grades(comps: pd.DataFrame, element: str, ellipsoid: SearchEllipsoid, method: str = "idw",
                          power: float = 2.0, variogram: Variogram | None = None, min_samples: int = 2,
                          max_samples: int = 16, max_per_hole: int | None = 6) -> tuple[pd.DataFrame, dict]:
    """Hide each hole in turn and estimate its composites from the other holes.

    Harder and more honest than hiding one composite at a time, whose neighbours in the same hole
    nearly give the answer away. Returns the table and {n, r, slope, bias, mae, rmse}."""
    c = comps.dropna(subset=[element]).reset_index(drop=True)
    P, v, ids = c[["x", "y", "z"]].to_numpy(float), c[element].to_numpy(float), c["borehole_id"].to_numpy()
    est = np.full(len(c), np.nan)
    for b in pd.unique(ids):
        m = ids == b
        if (~m).sum() >= min_samples:
            est[m] = estimate(P[~m], v[~m], P[m], ellipsoid, method, power, variogram, min_samples, max_samples,
                              ids[~m], 1, max_per_hole).value
    out = c[["borehole_id", "from", "to", "x", "y", "z"]].assign(actual=v, estimated=est, error=est - v)
    ok = np.isfinite(est)
    stats = {"n": int(ok.sum()), "not_estimated": int((~ok).sum())}
    if ok.sum() > 2:
        e = est[ok] - v[ok]
        sd = est[ok].std() > 0 and v[ok].std() > 0
        stats |= {"r": float(np.corrcoef(est[ok], v[ok])[0, 1]) if sd else np.nan,
                  "slope": float(np.polyfit(est[ok], v[ok], 1)[0]) if sd else np.nan,
                  "bias": float(e.mean()), "mae": float(np.abs(e).mean()), "rmse": float(np.sqrt((e ** 2).mean()))}
    return out, stats
