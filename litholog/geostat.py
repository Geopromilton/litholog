"""3D geostatistics: search ellipsoids, variograms, inverse distance and ordinary (block) kriging.

Orientation follows the right-hand rule: ``azimuth`` is the bearing of the major axis (clockwise
from north), ``plunge`` how far it points below horizontal, and ``dip`` how far the semi-major axis
points below horizontal to the *right* of the azimuth. For a tabular body, azimuth = strike and
dip = dip then puts the major axis along strike and the semi-major axis down dip.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd


def _axes(azimuth: float, dip: float, plunge: float) -> np.ndarray:
    """Unit vectors of the major, semi-major and minor axes, as the columns of a 3 x 3 matrix."""
    a, d, p = (math.radians(float(v)) for v in (azimuth, dip, plunge))
    major = np.array([math.sin(a) * math.cos(p), math.cos(a) * math.cos(p), -math.sin(p)])
    right = np.array([math.cos(a), -math.sin(a), 0.0])
    down = np.cross(major, right)  # down, square to both
    semi = right * math.cos(d) + down * math.sin(d)
    return np.column_stack([major, semi, np.cross(major, semi)])


@dataclass
class SearchEllipsoid:
    """Search ellipsoid: three radii (m) and an orientation."""
    major_range: float = 100.0
    semi_major_range: float = 50.0
    minor_range: float = 20.0
    azimuth: float = 0.0
    dip: float = 0.0
    plunge: float = 0.0

    def rotation_matrix(self) -> np.ndarray:
        """Orthonormal axes (columns: major, semi-major, minor) in (east, north, up)."""
        return _axes(self.azimuth, self.dip, self.plunge)

    @property
    def ranges(self) -> np.ndarray:
        return np.array([self.major_range, self.semi_major_range, self.minor_range], float)

    def scale(self, pts) -> np.ndarray:
        """Points in ellipsoid units: distance 1 is the edge of the ellipsoid in every direction."""
        return np.asarray(pts, float) @ self.rotation_matrix() / self.ranges

    def anisotropic_distance(self, p1, p2) -> float:
        return float(np.linalg.norm(self.scale(np.asarray(p2, float) - np.asarray(p1, float))))

    def expanded(self, factor: float) -> "SearchEllipsoid":
        return SearchEllipsoid(*(self.ranges * factor), self.azimuth, self.dip, self.plunge)


@dataclass
class Variogram:
    """Nugget plus one spherical, exponential or gaussian structure, with its own anisotropy.

    ``sill`` is the total sill (nugget included). Ranges are practical ranges (95 % of the sill for
    the exponential and gaussian models)."""
    nugget: float = 0.0
    sill: float = 1.0
    major_range: float = 100.0
    semi_major_range: Optional[float] = None
    minor_range: Optional[float] = None
    azimuth: float = 0.0
    dip: float = 0.0
    plunge: float = 0.0
    kind: str = "spherical"

    def scale(self, pts) -> np.ndarray:
        r = np.array([self.major_range, self.semi_major_range or self.major_range,
                      self.minor_range or self.semi_major_range or self.major_range], float)
        return np.asarray(pts, float) @ _axes(self.azimuth, self.dip, self.plunge) / np.maximum(r, 1e-9)

    def structure(self, h) -> np.ndarray:
        """0 to 1 rise of the structured part at scaled distance ``h`` (1 = the range)."""
        h = np.asarray(h, float)
        if self.kind == "exponential":
            return 1 - np.exp(-3 * h)
        if self.kind == "gaussian":
            return 1 - np.exp(-3 * h ** 2)
        c = np.minimum(h, 1.0)
        return 1.5 * c - 0.5 * c ** 3

    def gamma(self, h) -> np.ndarray:
        h = np.asarray(h, float)
        return np.where(h <= 0, 0.0, self.nugget + (self.sill - self.nugget) * self.structure(h))

    def label(self) -> str:
        r = [self.major_range, self.semi_major_range or self.major_range,
             self.minor_range or self.semi_major_range or self.major_range]
        return (f"{self.kind}, nugget {self.nugget if self.nugget > 1e-4 * self.sill else 0:.3g}, sill {self.sill:.3g}, ranges "
                + " x ".join(f"{v:.0f}" for v in r) + " m")


# ---------------------------------------------------------------------------
# Experimental variograms
# ---------------------------------------------------------------------------

def experimental_variogram(points, values, lag: float, n_lags: int = 12, azimuth: float | None = None,
                           plunge: float = 0.0, tolerance: float = 22.5, bandwidth: float | None = None,
                           max_points: int = 4000, seed: int = 0) -> pd.DataFrame:
    """Experimental semivariogram: lag (mean distance), gamma and number of pairs.

    Omnidirectional when ``azimuth`` is None; else pairs within ``tolerance`` degrees of the
    direction (``plunge`` 90 = down the hole)."""
    P, v = np.asarray(points, float), np.asarray(values, float)
    ok = np.isfinite(v)
    P, v = P[ok], v[ok]
    if len(v) > max_points:  # pairs grow with the square of the samples
        pick = np.random.default_rng(seed).choice(len(v), max_points, replace=False)
        P, v = P[pick], v[pick]
    u = None if azimuth is None else _axes(azimuth, 0.0, plunge)[:, 0]
    cos_tol = math.cos(math.radians(tolerance))
    hmax = lag * (n_lags + 0.5)
    N, G, D = np.zeros(n_lags + 1), np.zeros(n_lags + 1), np.zeros(n_lags + 1)
    for i in range(len(v) - 1):
        d = P[i + 1:] - P[i]
        h = np.sqrt((d ** 2).sum(1))
        keep = (h > 1e-9) & (h < hmax)
        if u is not None and keep.any():
            along = np.abs(d @ u)
            keep &= along >= cos_tol * h
            if bandwidth:
                keep &= np.sqrt(np.maximum(h ** 2 - along ** 2, 0)) <= bandwidth
        if not keep.any():
            continue
        b = np.minimum(np.floor(h[keep] / lag + 0.5).astype(int), n_lags)
        g = 0.5 * (v[i + 1:][keep] - v[i]) ** 2
        N += np.bincount(b, minlength=n_lags + 1)
        G += np.bincount(b, g, minlength=n_lags + 1)
        D += np.bincount(b, h[keep], minlength=n_lags + 1)
    has = N > 0
    return pd.DataFrame({"lag": D[has] / N[has], "gamma": G[has] / N[has], "pairs": N[has].astype(int)})


def fit_model(exp: pd.DataFrame, kind: str = "spherical", sill: float | None = None,
              nugget: float | None = None) -> tuple[float, float, float]:
    """(nugget, sill, range) fitted to an experimental variogram, weighted by pairs / distance."""
    from scipy.optimize import least_squares

    e = exp[exp["pairs"] >= 2]
    if len(e) < 3:
        raise ValueError("Too few sample pairs to fit a variogram: use a longer lag or a wider tolerance")
    h, g = e["lag"].to_numpy(float), e["gamma"].to_numpy(float)
    w = np.sqrt(e["pairs"].to_numpy(float)) / np.maximum(h, h.max() / 50)
    w /= w.max()
    top = float(max(g.max(), 1e-12))

    def curve(p):
        n = p[0] * top if nugget is None else nugget
        s = max(p[1] * top, n) if sill is None else sill
        return Variogram(n, s, 1.0, kind=kind).gamma(h / (p[2] * h.max()))

    best = None
    for r0 in (0.2, 0.5, 0.9):
        fit = least_squares(lambda p: w * (curve(p) - g) / top, [0.15, 0.9, r0],
                            bounds=([0, 0.05, 0.02], [1, 1.5, 3.0]))
        if best is None or fit.cost < best.cost:
            best = fit
    n = best.x[0] * top if nugget is None else nugget
    s = max(best.x[1] * top, n) if sill is None else sill
    return float(n), float(s), float(best.x[2] * h.max())


def auto_variogram(points, values, hole_ids=None, kind: str = "spherical", lag: float | None = None):
    """Fit an anisotropic variogram without help: a starting point to be checked by the geologist.

    The nugget comes from the downhole variogram, the horizontal ranges from the best of eight
    directions, and the vertical range from the downhole direction. Returns
    ``(Variogram, {name: experimental table}, notes)``."""
    from scipy.spatial import cKDTree

    P, v = np.asarray(points, float), np.asarray(values, float)
    ok = np.isfinite(v)
    P, v = P[ok], v[ok]
    if len(v) < 10:
        raise ValueError(f"Only {len(v)} composites have a grade: a variogram needs at least 10")
    notes, exps = [], {}
    var = float(np.var(v))
    if var <= 0:
        raise ValueError("Every composite has the same grade, so there is no variogram to fit")

    # Down the holes: closely spaced pairs give the nugget and the vertical range.
    step = float(np.median(cKDTree(P).query(P, k=2)[0][:, 1])) or 1.0
    down = experimental_variogram(P, v, step, 15, azimuth=0.0, plunge=90.0, tolerance=20.0, bandwidth=2 * step)
    nug, vr = 0.1 * var, 10 * step
    if len(down) >= 4:
        exps["Down hole"] = down
        nug, _, vr = fit_model(down, kind, sill=max(var, down["gamma"].max() * 0.9))
        nug = min(nug, 0.8 * var)
    else:
        notes.append("Too few downhole pairs: nugget assumed 10 % of the variance")

    # Between holes
    xy = P[:, :2]
    collars = np.unique(np.round(xy / max(step, 1e-6)).astype(int), axis=0) * step if hole_ids is None else \
        np.array([xy[np.asarray(hole_ids)[ok] == b].mean(0) for b in pd.unique(np.asarray(hole_ids)[ok])])
    spacing = float(np.median(cKDTree(collars).query(collars, k=2)[0][:, 1])) if len(collars) > 2 else 5 * step
    L = lag or max(spacing, step)
    omni = experimental_variogram(P, v, L, 8, azimuth=None)
    best, ranges = None, {}
    for az in np.arange(0, 180, 22.5):
        e = experimental_variogram(P, v, L, 8, azimuth=az, tolerance=22.5, bandwidth=None)
        if len(e) < 4 or e["pairs"].sum() < 60:
            continue
        try:
            _, _, r = fit_model(e, kind, sill=max(var, nug), nugget=nug)
        except ValueError:
            continue
        ranges[az] = min(r, 10 * L)
        exps[f"Azimuth {az:g}"] = e
    if len(ranges) >= 4:
        best = max(ranges, key=ranges.get)
        across = (best + 90) % 180
        minor = ranges.get(across, min(ranges.values()))
        major = ranges[best]
        exps = {k: e for k, e in exps.items()
                if k in ("Down hole", f"Azimuth {best:g}", f"Azimuth {across:g}")}
    else:
        try:
            _, _, r = fit_model(omni, kind, sill=max(var, nug), nugget=nug)
        except ValueError:
            r = 2 * L
            notes.append("Too few pairs between holes: horizontal range assumed twice the hole spacing")
        best, major, minor = 0.0, min(r, 10 * L), min(r, 10 * L)
        exps["All directions"] = omni
        notes.append("Too few pairs for directional variograms: horizontal ranges taken as equal")
    if len(v) < 50:
        notes.append(f"{len(v)} composites is few for variography: treat the fit as indicative")
    return Variogram(nug, max(var, nug * 1.01), major, minor, vr, azimuth=float(best), kind=kind), exps, notes


# ---------------------------------------------------------------------------
# Estimation
# ---------------------------------------------------------------------------

@dataclass
class Estimate:
    """Estimates at the target points; NaN where the search found too few samples."""
    value: np.ndarray
    variance: np.ndarray       # kriging variance (NaN for the other methods)
    n: np.ndarray              # samples used
    holes: np.ndarray          # different holes used
    distance: np.ndarray       # distance to the nearest sample, in ellipsoid units (1 = its edge)
    slope: np.ndarray = field(default=None)  # slope of regression, true on estimated (kriging)


def estimate(points, values, targets, ellipsoid: SearchEllipsoid, method: str = "idw", power: float = 2.0,
             variogram: Variogram | None = None, min_samples: int = 1, max_samples: int = 16, hole_ids=None,
             min_holes: int = 1, max_per_hole: int | None = None, block=None, discretisation=(2, 2, 2),
             chunk: int = 8000, progress=None) -> Estimate:
    """Estimate ``values`` at ``targets`` with "idw", "ok" (ordinary kriging) or "nn" (nearest sample).

    Only samples inside the ellipsoid are used: the ``max_samples`` nearest in ellipsoid distance,
    at most ``max_per_hole`` from one hole. With ``block`` = (dx, dy, dz) kriging estimates the
    mean of the block (over ``discretisation`` points) instead of its centre."""
    from scipy.spatial import cKDTree

    if method not in ("idw", "ok", "nn"):
        raise ValueError(f"Unknown estimation method '{method}' (idw, ok, nn)")
    P, v, T = (np.asarray(a, float) for a in (points, values, targets))
    T = T.reshape(-1, 3)
    good = np.isfinite(v)
    P, v = P[good], v[good]
    m = len(T)
    out = Estimate(*(np.full(m, np.nan) for _ in range(2)), np.zeros(m, int), np.zeros(m, int),
                   np.full(m, np.nan), np.full(m, np.nan))
    if not len(v):
        return out
    hid = np.zeros(len(v), int) if hole_ids is None else pd.factorize(np.asarray(hole_ids)[good])[0]
    if hole_ids is None:
        min_holes, max_per_hole = 1, None
    if method == "ok" and variogram is None:
        raise ValueError("Kriging needs a variogram")
    kmax = 1 if method == "nn" else int(max_samples)
    kq = min(len(v), kmax if not max_per_hole else max(kmax * 4, 24))
    tree = cKDTree(ellipsoid.scale(P))
    Ts = ellipsoid.scale(T)
    if method == "ok":
        Pv, Tv = variogram.scale(P), variogram.scale(T)
        C0, C1 = float(variogram.sill), float(variogram.sill - variogram.nugget)
        if block is not None:
            axes = [(np.arange(n) + 0.5) / n - 0.5 for n in discretisation]
            off = np.stack(np.meshgrid(*axes, indexing="ij"), -1).reshape(-1, 3) * np.asarray(block, float)
            offv = variogram.scale(off)
        else:
            offv = np.zeros((1, 3))
        dd = np.linalg.norm(offv[:, None] - offv[None], axis=2)
        Cbb = float((C1 * (1 - variogram.structure(dd))).mean()) if block is not None else C0

    for s in range(0, m, chunk):
        if progress:
            progress(s, m)
        d, ix = tree.query(Ts[s:s + chunk], k=kq, distance_upper_bound=1.0 + 1e-9, workers=-1)
        d, ix = d.reshape(-1, kq), ix.reshape(-1, kq)
        use = np.isfinite(d)
        safe = np.where(use, ix, 0)
        if max_per_hole:
            # Rank of each sample among those of its own hole, nearest first.
            h = np.where(use, hid[safe], -1)
            by = np.argsort(h, axis=1, kind="stable")
            hs = np.take_along_axis(h, by, 1)
            col = np.arange(kq)[None].repeat(len(h), 0)
            start = np.maximum.accumulate(np.where(np.diff(hs, axis=1, prepend=-2) != 0, col, 0), axis=1)
            rank = np.empty_like(col)
            np.put_along_axis(rank, by, col - start, 1)
            use &= rank < max_per_hole
        use &= np.cumsum(use, axis=1) <= kmax
        n = use.sum(1)
        h = np.sort(np.where(use, hid[safe], -1), axis=1)
        nh = ((np.diff(h, axis=1) != 0) & (h[:, 1:] >= 0)).sum(1) + (h[:, 0] >= 0)
        ok = (n >= max(min_samples if method != "nn" else 1, 1)) & (nh >= (min_holes if method != "nn" else 1))
        rows = np.flatnonzero(ok)
        out.n[s + rows], out.holes[s + rows] = n[rows], nh[rows]
        out.distance[s + rows] = d[rows, 0]
        if not len(rows):
            continue
        if method != "ok":
            w = np.where(use[rows], 1.0 / np.maximum(d[rows], 1e-9) ** power, 0.0)
            out.value[s + rows] = (w * v[safe[rows]]).sum(1) / w.sum(1)
            continue
        order = np.argsort(~use, axis=1, kind="stable")  # samples in use first
        for cnt in np.unique(n[rows]):
            r = rows[n[rows] == cnt]
            idx = np.take_along_axis(safe[r], order[r][:, :cnt], 1)
            X = Pv[idx]
            K = np.empty((len(r), cnt + 1, cnt + 1))
            K[:, :cnt, :cnt] = C1 * (1 - variogram.structure(np.linalg.norm(X[:, :, None] - X[:, None], axis=3)))
            K[:, np.arange(cnt), np.arange(cnt)] = C0 * (1 + 1e-7)
            K[:, cnt, :cnt] = K[:, :cnt, cnt] = 1.0
            K[:, cnt, cnt] = 0.0
            ht = np.linalg.norm(X[:, :, None] - (Tv[s + r][:, None, None] + offv[None, None]), axis=3)
            c = C1 * (1 - variogram.structure(ht))
            if block is None:
                c = np.where(ht < 1e-9, C0, c)
            rhs = np.ones((len(r), cnt + 1))
            rhs[:, :cnt] = c.mean(2)
            sol = np.linalg.solve(K, rhs[..., None])[..., 0]
            w = sol[:, :cnt]
            wc = (w * rhs[:, :cnt]).sum(1)
            wCw = np.einsum("ij,ijk,ik->i", w, K[:, :cnt, :cnt], w)
            out.value[s + r] = (w * v[idx]).sum(1)
            out.variance[s + r] = np.maximum(Cbb - wc - sol[:, cnt], 0.0)
            with np.errstate(invalid="ignore", divide="ignore"):
                out.slope[s + r] = np.where(wCw > 0, wc / wCw, np.nan)
    return out


def decluster(points, values, cells=None) -> tuple[np.ndarray, float]:
    """Cell-declustering weights (mean 1) and the cell size used.

    Tries a range of cell sizes and keeps the one with the lowest mean, the usual choice when the
    drilling is closer together in the good ground."""
    P, v = np.asarray(points, float), np.asarray(values, float)
    span = np.ptp(P[:, :2], axis=0).max() or 1.0
    best = (np.ones(len(v)), 0.0, float(np.nanmean(v)))
    for c in (cells if cells is not None else np.linspace(span / 40, span / 3, 20)):
        w = np.zeros(len(v))
        for o in range(5):  # shift the origin so that the answer does not hang on where cells start
            key = np.floor((P[:, :2] + o * c / 5) / c).astype(int)
            _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
            w += 1.0 / cnt[inv.ravel()]
        w *= len(w) / w.sum()
        ok = np.isfinite(v)
        mean = float(np.average(v[ok], weights=w[ok]))
        if mean < best[2]:
            best = (w, float(c), mean)
    return best[0], best[1]


# ---------------------------------------------------------------------------
# Single-point helpers (kept for scripts written against earlier versions)
# ---------------------------------------------------------------------------

def idw_3d(sample_points, sample_values, target_point, ellipsoid: Optional[SearchEllipsoid] = None,
           power: float = 2.0, min_samples: int = 1, max_samples: int = 12) -> float:
    """Inverse-distance estimate at one point; unlimited search without an ellipsoid."""
    if len(sample_points) == 0:
        return np.nan
    if ellipsoid is None:
        r = 2 * float(np.linalg.norm(np.asarray(sample_points, float) - np.asarray(target_point, float), axis=1).max())
        ellipsoid = SearchEllipsoid(*(max(r, 1.0),) * 3)
    return float(estimate(sample_points, sample_values, [target_point], ellipsoid, "idw", power,
                          min_samples=min_samples, max_samples=max_samples).value[0])


def variogram_spherical(h, nugget: float, sill: float, rng: float):
    """Spherical variogram model."""
    val = Variogram(nugget, sill).gamma(np.asarray(h, float) / rng)
    return val if isinstance(h, np.ndarray) else float(val)


def ordinary_kriging_3d(sample_points, sample_values, target_point, nugget: float = 0.0, sill: float = 1.0,
                        range_val: float = 100.0, max_samples: int = 16) -> tuple[float, float]:
    """Ordinary kriging estimate and variance at one point (isotropic spherical variogram)."""
    if len(sample_points) == 0:
        return np.nan, np.nan
    r = 2 * float(np.linalg.norm(np.asarray(sample_points, float) - np.asarray(target_point, float), axis=1).max())
    e = estimate(sample_points, sample_values, [target_point], SearchEllipsoid(*(max(r, 1.0),) * 3), "ok",
                 variogram=Variogram(nugget, sill, range_val), max_samples=max_samples)
    return float(e.value[0]), float(e.variance[0])
