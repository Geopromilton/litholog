"""Per-borehole attributes and 2D gridding (IDW, linear, ordinary kriging).

Attributes are given as short strings:

    ground            collar (ground) elevation
    top:CODE          elevation of the first occurrence of CODE
    base:CODE         elevation of the last base of CODE
    depth:CODE        depth (m bgl) to the first occurrence of CODE
    thickness:CODE    total thickness of CODE in the hole (0 where absent)
    water             water-table elevation (latest measurement)
    dtw               depth to water (m bgl, latest measurement)
    total_depth       drilled depth
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .correlate import units
from .project import Project


def attribute_label(attr: str, legend=None) -> tuple[str, str]:
    """(title, unit) for an attribute string."""
    kind, _, code = attr.partition(":")
    name = legend.get(code).name if (legend is not None and code) else code
    return {
        "ground": ("Ground elevation", "m amsl"),
        "top": (f"Top of {name}", "m amsl"),
        "base": (f"Base of {name}", "m amsl"),
        "depth": (f"Depth to {name}", "m bgl"),
        "thickness": (f"Thickness of {name}", "m"),
        "water": ("Water-table elevation", "m amsl"),
        "dtw": ("Depth to water", "m bgl"),
        "total_depth": ("Drilled depth", "m"),
    }.get(kind, (attr, ""))


def borehole_values(project: Project, attr: str) -> pd.DataFrame:
    """Table borehole_id, x, y, value for one attribute (NaN where undefined)."""
    kind, _, code = attr.partition(":")
    code = code.strip().upper() if code else ""
    if kind in ("top", "base", "depth", "thickness") and not code:
        raise ValueError(f"'{attr}': give a lithology code, e.g. {kind}:GRA")
    if kind not in ("ground", "top", "base", "depth", "thickness", "water", "dtw", "total_depth"):
        raise ValueError(f"Unknown attribute '{attr}'")
    rows = []
    for bh in project:
        v = np.nan
        us = units(bh)
        hit = [u for u in us if u.code.upper() == code]
        ground = us[0].top if us else (bh.elevation if bh.has_elevation else np.nan)
        dtw = bh.latest_water_level
        if kind == "ground":
            v = bh.elevation
        elif kind == "top" and hit:
            v = hit[0].top
        elif kind == "base" and hit:
            v = hit[-1].bot
        elif kind == "depth" and hit:
            v = ground - hit[0].top
        elif kind == "thickness" and us:
            v = sum(u.thick for u in hit)
        elif kind == "water" and pd.notna(dtw) and bh.has_elevation:
            v = bh.elevation - dtw
        elif kind == "dtw":
            v = dtw
        elif kind == "total_depth":
            v = bh.depth
        rows.append({"borehole_id": bh.id, "x": bh.x, "y": bh.y, "value": v})
    return pd.DataFrame(rows)


@dataclass
class Interp:
    """How strongly, and how far, each borehole influences an interpolated surface (as in GMS).

    method: "idw", "kriging", "linear" (TIN) or "smooth" (Clough-Tocher smooth TIN).
    power: IDW exponent - higher keeps each borehole's influence local, lower spreads it.
    neighbours: use only the N nearest boreholes for each point (None = all).
    radius: search radius (m); boreholes farther away have no influence (the nearest one is
        used where none is within the radius).
    variogram: "spherical", "exponential" or "gaussian"; range/sill/nugget None = fitted to the data.
    """
    method: str = "idw"
    power: float = 2.0
    neighbours: int | None = None
    radius: float | None = None
    variogram: str = "spherical"
    range: float | None = None
    sill: float | None = None
    nugget: float | None = None

    def label(self) -> str:
        parts = []
        if self.method == "idw":
            parts.append(f"IDW (power {self.power:g})")
        elif self.method == "kriging":
            parts.append(f"kriging ({self.variogram})")
        elif self.method == "linear":
            parts.append("linear TIN")
        elif self.method == "smooth":
            parts.append("smooth TIN")
        else:
            parts.append(str(self.method))
        if self.neighbours:
            parts.append(f"{self.neighbours} nearest")
        if self.radius:
            parts.append(f"radius {self.radius:g} m")
        if self.method == "kriging" and self.range:
            parts.append(f"range {self.range:g}")
        return ", ".join(parts)


def as_interp(obj) -> Interp:
    if isinstance(obj, Interp):
        return obj
    if isinstance(obj, str):
        return Interp(method=obj)
    return Interp()


@dataclass
class Grid:
    x: np.ndarray       # cell-centre x (nx,)
    y: np.ndarray       # cell-centre y (ny,)
    z: np.ndarray       # values (ny, nx); NaN = masked
    cell: float
    inside: np.ndarray | None = None   # exact study-area cells (for volumes/export)
    boundary: object = None            # Boundary used for clipping, if any
    coverage: float | None = None      # fraction of the study area inside the boreholes' hull

    @property
    def valid(self):
        return np.isfinite(self.z) if self.inside is None else (self.inside & np.isfinite(self.z))

    @property
    def extent(self):
        h = self.cell / 2
        return (self.x[0] - h, self.x[-1] + h, self.y[0] - h, self.y[-1] + h)

    def mesh(self):
        return np.meshgrid(self.x, self.y)


def make_axes(xs, ys, cell: float | None = None, margin: float = 0.05, target: int = 150):
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    span = max(x1 - x0, y1 - y0) or 100.0
    pad = span * margin
    x0, x1, y0, y1 = x0 - pad, x1 + pad, y0 - pad, y1 + pad
    if not cell:
        raw = span * (1 + 2 * margin) / target
        mag = 10 ** np.floor(np.log10(raw))
        # nearest "round" size (log scale) to the target
        cell = float(min((m * mag for m in (1, 2, 2.5, 5, 10)), key=lambda c: abs(np.log(c / raw))))
    gx = np.arange(np.floor(x0 / cell) * cell + cell / 2, x1 + cell, cell)
    gy = np.arange(np.floor(y0 / cell) * cell + cell / 2, y1 + cell, cell)
    return gx, gy, cell


def hull_mask(px, py, gx, gy, buffer: float = 0.0):
    """True inside the convex hull of the points, or within ``buffer`` m of its edge."""
    from matplotlib.path import Path as MplPath
    from scipy.spatial import ConvexHull

    X, Y = np.meshgrid(gx, gy)
    q = np.column_stack([X.ravel(), Y.ravel()])
    pts = np.column_stack([px, py]).astype(float)
    hull = pts[ConvexHull(pts).vertices]
    inside = MplPath(hull).contains_points(q)
    if buffer > 0:
        a, b = hull, np.roll(hull, -1, axis=0)
        d = b - a
        L2 = np.maximum((d ** 2).sum(1), 1e-12)
        t = np.clip(((q[:, None, :] - a[None]) * d[None]).sum(2) / L2[None], 0, 1)
        nearest = a[None] + t[..., None] * d[None]
        dist = np.hypot(*(q[:, None, :] - nearest).transpose(2, 0, 1)).min(1)
        inside |= dist <= buffer
    return inside.reshape(X.shape)


def interpolate(px, py, pv, gx, gy, method="idw", power: float = 2.0):
    """Interpolate point values onto the grid ``gx`` x ``gy``.

    ``method`` is a name ("idw", "linear", "smooth", "kriging") or an ``Interp`` carrying the
    influence settings (IDW power, nearest-N neighbours, search radius, variogram).
    A plain name uses ``power`` for IDW; an ``Interp`` uses its own settings.
    """
    spec = method if isinstance(method, Interp) else Interp(method=str(method), power=power)
    name = spec.method
    if name not in ("idw", "linear", "smooth", "kriging"):
        raise ValueError(f"Unknown gridding method '{name}' (idw, linear, smooth, kriging)")
    px, py, pv = (np.asarray(a, float) for a in (px, py, pv))
    X, Y = np.meshgrid(gx, gy)
    tx, ty = X.ravel(), Y.ravel()
    if len(pv) == 1:
        return np.full(X.shape, pv[0])
    if name == "idw":
        out = _idw(px, py, pv, tx, ty, spec.power, spec.neighbours, spec.radius)
    elif name == "linear":
        from scipy.interpolate import griddata

        out = _to_the_edge(px, py, lambda x, y: griddata((px, py), pv, (x, y), method="linear"), pv, tx, ty)
    elif name == "smooth":
        from scipy.interpolate import CloughTocher2DInterpolator, griddata

        try:
            smooth = CloughTocher2DInterpolator(np.column_stack([px, py]), pv)
        except Exception:  # noqa: BLE001 - too few / collinear points: fall back to linear
            def smooth(x, y):
                return griddata((px, py), pv, (x, y), method="linear")
        out = _to_the_edge(px, py, smooth, pv, tx, ty)
    else:
        out = _ordinary_kriging(px, py, pv, tx, ty, spec.variogram, spec.nugget, spec.sill, spec.range,
                                spec.neighbours, spec.radius)
    return out.reshape(X.shape)


def _to_the_edge(px, py, inside, pv, tx, ty):
    """A triangulated surface, carried on beyond the outermost boreholes with the value at the nearest
    point of its edge. (Taking the nearest borehole instead would leave steps half-way between holes.)"""
    from scipy.interpolate import griddata
    from scipy.spatial import ConvexHull, QhullError

    out = np.asarray(inside(tx, ty), float)
    lost = np.isnan(out)
    if lost.any():
        pts = np.column_stack([px, py])
        try:
            a = pts[ConvexHull(pts).vertices]
        except (QhullError, ValueError):       # all in one line
            a = None
        if a is not None:
            d = np.roll(a, -1, axis=0) - a
            q = np.column_stack([tx[lost], ty[lost]])
            t = np.clip(((q[:, None] - a[None]) * d[None]).sum(2) / np.maximum((d ** 2).sum(1), 1e-12)[None], 0, 1)
            foot = a[None] + t[..., None] * d[None]
            near = foot[np.arange(len(q)), ((q[:, None] - foot) ** 2).sum(2).argmin(1)]
            near += (a.mean(axis=0) - near) * 1e-7          # just inside the edge
            out[lost] = inside(near[:, 0], near[:, 1])
            lost = np.isnan(out)
    if lost.any():
        out[lost] = griddata((px, py), pv, (tx[lost], ty[lost]), method="nearest")
    return out


def _idw(px, py, pv, tx, ty, power, neighbours=None, radius=None):
    """Inverse-distance weighting, optionally limited to the N nearest boreholes and/or a radius.

    Where no borehole lies within the radius, the nearest one is used."""
    d = np.hypot(tx[:, None] - px[None, :], ty[:, None] - py[None, :])
    use = np.ones(d.shape, bool)
    if neighbours and 0 < int(neighbours) < d.shape[1]:
        k = int(neighbours)
        keep = np.zeros(d.shape, bool)
        np.put_along_axis(keep, np.argpartition(d, k - 1, axis=1)[:, :k], True, axis=1)
        use &= keep
    if radius:
        use &= d <= float(radius)
    empty = ~use.any(axis=1)
    if empty.any():
        use[empty, d[empty].argmin(axis=1)] = True
    w = np.where(use, 1.0 / np.maximum(d, 1e-9) ** power, 0.0)
    out = (w @ pv) / w.sum(1)
    exact = (d < 1e-9) & use
    hit = exact.any(1)
    out[hit] = pv[exact[hit].argmax(1)]
    return out


def _spherical(h, nugget, sill, rng):
    h = np.asarray(h, float)
    g = np.where(h < rng, nugget + (sill - nugget) * (1.5 * h / rng - 0.5 * (h / rng) ** 3), sill)
    return np.where(h == 0, 0.0, g)


def fit_variogram(px, py, pv, n_lags: int = 12):
    """Fit a spherical variogram (nugget, sill, range) to the experimental one."""
    from scipy.optimize import curve_fit

    d = np.hypot(px[:, None] - px[None, :], py[:, None] - py[None, :])
    g = 0.5 * (pv[:, None] - pv[None, :]) ** 2
    iu = np.triu_indices(len(pv), 1)
    d, g = d[iu], g[iu]
    var = float(np.var(pv)) or 1.0
    maxd = d.max() / 2 if len(d) else 1.0
    edges = np.linspace(0, maxd, n_lags + 1)
    lag, gam = [], []
    for a, b in zip(edges[:-1], edges[1:]):
        sel = (d > a) & (d <= b)
        if sel.sum() >= 3:
            lag.append(d[sel].mean())
            gam.append(g[sel].mean())
    if len(lag) < 3:
        return 0.0, var, maxd
    try:
        (n, s, r), _ = curve_fit(_spherical, lag, gam, p0=[0.1 * var, var, maxd / 2],
                                 bounds=([0, 1e-9, maxd / 50], [var * 2, var * 4, maxd * 4]))
        return float(n), float(s), float(r)
    except Exception:  # noqa: BLE001 - fall back to a sensible default model
        return 0.0, var, maxd / 2


def _variogram(kind, h, nugget, sill, rng):
    """Semivariogram model: "spherical" (default), "exponential" or "gaussian"."""
    h = np.asarray(h, float)
    r = max(float(rng), 1e-12)
    if kind == "exponential":
        g = nugget + (sill - nugget) * (1 - np.exp(-3 * h / r))
    elif kind == "gaussian":
        g = nugget + (sill - nugget) * (1 - np.exp(-3 * (h / r) ** 2))
    else:
        return _spherical(h, nugget, sill, r)
    return np.where(h == 0, 0.0, g)


def _ordinary_kriging(px, py, pv, tx, ty, kind="spherical", nugget=None, sill=None, rng=None,
                      neighbours=None, radius=None):
    """Ordinary kriging, with all the points or only the N nearest and/or those within ``radius``."""
    n = len(pv)
    f_nug, f_sill, f_rng = fit_variogram(px, py, pv)
    nug = f_nug if nugget is None else float(nugget)
    sill = f_sill if sill is None else float(sill)
    rng = f_rng if rng is None else float(rng)
    d = np.hypot(px[:, None] - px[None, :], py[:, None] - py[None, :])
    if (neighbours and 0 < int(neighbours) < n) or radius:
        return _local_kriging(px, py, pv, tx, ty, _variogram(kind, d, nug, sill, rng),
                              lambda h: _variogram(kind, h, nug, sill, rng), int(neighbours or n), radius)
    K = np.ones((n + 1, n + 1))
    K[:n, :n] = _variogram(kind, d, nug, sill, rng)
    K[n, n] = 0.0
    out = np.empty(len(tx))
    for s in range(0, len(tx), 20000):  # chunk to bound memory
        dt = np.hypot(px[:, None] - tx[None, s:s + 20000], py[:, None] - ty[None, s:s + 20000])
        rhs = np.vstack([_variogram(kind, dt, nug, sill, rng), np.ones((1, dt.shape[1]))])
        w = np.linalg.lstsq(K, rhs, rcond=None)[0]
        out[s:s + 20000] = w[:n].T @ pv
    return out


def _local_kriging(px, py, pv, tx, ty, gamma, model, k, radius=None):
    """Ordinary kriging of each target from its own neighbourhood (nearest point if none is in reach)."""
    k = max(1, min(k, len(pv)))
    out = np.empty(len(tx))
    size = max(1, int(4e6 / (k + 1) ** 2))
    for s in range(0, len(tx), size):
        d = np.hypot(tx[s:s + size, None] - px[None, :], ty[s:s + size, None] - py[None, :])
        near = np.argsort(d, axis=1, kind="stable")[:, :k]
        dn = np.take_along_axis(d, near, axis=1)
        use = np.ones(dn.shape, bool) if not radius else dn <= float(radius)
        use[:, 0] = True
        A = np.ones((len(d), k + 1, k + 1))
        A[:, :k, :k] = gamma[near[:, :, None], near[:, None, :]]
        A[:, k, k] = 0.0
        b = np.ones((len(d), k + 1))
        b[:, :k] = model(dn)
        # A neighbour outside the radius gets its own row "weight = 0"
        r, c = np.nonzero(~use)
        A[r, c, :] = 0.0
        A[r, :, c] = 0.0
        A[r, c, c] = 1.0
        b[r, c] = 0.0
        try:
            w = np.linalg.solve(A, b[..., None])[..., 0]
        except np.linalg.LinAlgError:  # two boreholes at one place
            w = np.stack([np.linalg.lstsq(m, v, rcond=None)[0] for m, v in zip(A, b)])
        out[s:s + size] = (w[:, :k] * pv[near]).sum(1)
    return out


def leave_one_out(px, py, pv, method="kriging"):
    """Each point estimated from the others. Returns (estimates, R2); R2 may be below zero."""
    px, py, pv = (np.asarray(a, float) for a in (px, py, pv))
    est = np.full(len(pv), np.nan)
    for i in range(len(pv)):
        o = np.arange(len(pv)) != i
        try:
            est[i] = interpolate(px[o], py[o], pv[o], [px[i]], [py[i]], method)[0, 0]
        except Exception:  # noqa: BLE001 - e.g. too few points for a triangulation
            pass
    ok = np.isfinite(est)
    ss = ((pv[ok] - pv[ok].mean()) ** 2).sum() if ok.sum() > 2 else 0.0
    return est, (float(1 - ((pv[ok] - est[ok]) ** 2).sum() / ss) if ss > 0 else float("nan"))


def grid_attribute(project: Project, attr: str, method: str = "idw", cell: float | None = None,
                   mask: str = "hull", buffer: float = 0.0, boundary=None):
    """Grid one attribute. Returns (Grid, borehole value table).

    With a ``boundary`` the grid covers and is clipped to the study area
    (values outside the boreholes' hull are extrapolated).
    """
    vals = borehole_values(project, attr)
    allxy = project.boreholes.dropna(subset=["x", "y"])
    good = vals.dropna(subset=["x", "y", "value"])
    if len(good) < 2:
        raise ValueError(f"'{attr}': fewer than two boreholes have a value")
    if boundary is not None:
        x0, x1, y0, y1 = boundary.bbox
        gx, gy, cell = make_axes(np.r_[allxy["x"], x0, x1], np.r_[allxy["y"], y0, y1], cell, margin=0.02)
        z = interpolate(good["x"], good["y"], good["value"], gx, gy, method)
        inside = boundary.mask(gx, gy)
        z = np.where(boundary.mask(gx, gy, 2 * cell), z, np.nan)  # margin keeps edge contours smooth
        cov = coverage(allxy["x"], allxy["y"], gx, gy, inside)
        return Grid(gx, gy, z, cell, inside, boundary, cov), vals
    gx, gy, cell = make_axes(allxy["x"], allxy["y"], cell)
    z = interpolate(good["x"], good["y"], good["value"], gx, gy, method)
    if mask == "hull" and len(good) >= 3 and not _nearly_collinear(good["x"], good["y"]):
        # A two-cell margin keeps contours smooth up to the hull; maps clip to the exact hull.
        z = np.where(hull_mask(good["x"], good["y"], gx, gy, buffer or 2 * cell), z, np.nan)
    return Grid(gx, gy, z, cell), vals


def _nearest_fill(z):
    """The grid with its blanks taken from the nearest value."""
    from scipy.ndimage import distance_transform_edt

    ok = np.isfinite(z)
    if ok.all() or not ok.any():
        return z
    return z[tuple(distance_transform_edt(~ok, return_distances=False, return_indices=True))]


def coverage(px, py, gx, gy, inside) -> float | None:
    """Share of the study-area cells that lie inside the boreholes' convex hull."""
    if len(px) < 3 or _nearly_collinear(px, py) or not inside.any():
        return None
    return float((hull_mask(px, py, gx, gy) & inside).sum() / inside.sum())


def _nearly_collinear(px, py) -> bool:
    """True when the points' hull is a thin sliver (hull area < 10 % of its bounding box)."""
    from scipy.spatial import ConvexHull

    pts = np.column_stack([px, py]).astype(float)
    try:
        area = ConvexHull(pts).volume
    except Exception:  # noqa: BLE001 - exactly collinear points
        return True
    span = np.ptp(pts, axis=0)
    return area < 0.1 * max(span[0] * span[1], 1e-9)


def write_ascii_grid(grid: Grid, path, nodata: float = -9999.0) -> Path:
    """ESRI ASCII grid (.asc): opens in QGIS, ArcGIS, Surfer, GRASS."""
    path = Path(path)
    x0, _, y0, _ = grid.extent
    data = np.where(grid.valid, grid.z, nodata)[::-1]  # north row first
    with open(path, "w") as f:
        f.write(f"ncols {len(grid.x)}\nnrows {len(grid.y)}\n")
        f.write(f"xllcorner {x0:.3f}\nyllcorner {y0:.3f}\ncellsize {grid.cell:g}\n")
        f.write(f"NODATA_value {nodata:g}\n")
        for row in data:
            f.write(" ".join(f"{v:.3f}" for v in row) + "\n")
    return path
