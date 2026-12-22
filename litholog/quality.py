"""Water-quality indices: EWQI with entropy weights, IWQI and the health risk of fluoride and nitrate.

* EWQI: entropy-weighted drinking-water index against BIS 10500:2012 and WHO limits.
* IWQI: irrigation index of Meireles et al. (2010) from EC, SAR, Na, Cl and HCO3.
* Hazard quotient: ingestion dose / reference dose (USEPA 1989) for children, women and men, with an
  optional Monte Carlo run on body weight, intake and concentration.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .hydrochem import _ec, _parts, _tds, indices

# Limits, mg/L (pH as is): acceptable, permissible in the absence of another source, source
LIMITS = {
    "ph": (8.5, 8.5, "BIS 6.5-8.5"), "ec": (750.0, 3000.0, "WHO/FAO guide"), "tds": (500.0, 2000.0, "BIS"),
    "hardness": (200.0, 600.0, "BIS"), "ca": (75.0, 200.0, "BIS"), "mg": (30.0, 100.0, "BIS"),
    "na": (200.0, 200.0, "WHO"), "k": (12.0, 12.0, "WHO/EU guide"),
    "hco3": (244.0, 732.0, "BIS alkalinity 200/600"), "cl": (250.0, 1000.0, "BIS"), "so4": (200.0, 400.0, "BIS"),
    "no3": (45.0, 45.0, "BIS"), "f": (1.0, 1.5, "BIS"),
}
EWQI_PARAMS = ("ph", "tds", "hardness", "ca", "mg", "na", "hco3", "cl", "so4", "no3", "f")
EWQI_EDGES = (50, 100, 150, 200)
EWQI_NAMES = ("Excellent", "Good", "Medium", "Poor", "Extremely poor")
IWQI_EDGES = (40, 55, 70, 85)
IWQI_NAMES = ("Severe restriction", "High restriction", "Moderate restriction", "Low restriction", "No restriction")
CLASS_COLORS = ("#1A9850", "#91CF60", "#FEE08B", "#FC8D59", "#D73027")
MIN_SAMPLES = 5

# Oral reference doses, mg/kg/day: USEPA IRIS fluoride 0.06; nitrate 1.6 as N = 7.1 as NO3
RFD = {"f": 0.06, "no3": 7.1}
# Receptor: body weight (kg), water intake (L/day); then for the Monte Carlo run the standard deviation
# and least body weight and the triangular intake (least, most)
RECEPTORS = {"Children": (15.0, 0.85, 3.0, 8.0, 0.5, 1.5), "Women": (55.0, 2.5, 8.0, 35.0, 1.5, 3.5),
             "Men": (65.0, 2.5, 9.0, 40.0, 1.5, 4.0)}


def parameters(df: pd.DataFrame) -> pd.DataFrame:
    """The measured parameters, with TDS and total hardness worked out where they are missing."""
    out = pd.DataFrame(index=df.index)
    for c in ("ph", "ca", "mg", "na", "k", "hco3", "cl", "so4", "no3", "f"):
        out[c] = pd.to_numeric(df[c], errors="coerce") if c in df else np.nan
    out["ec"] = _ec(df)
    tds = _tds(df)
    out["tds"] = tds.where(tds > 0)
    out["hardness"] = 50.04 * (out["ca"] / 20.039 + out["mg"] / 12.153)
    return out


def entropy_weights(values: np.ndarray, winsorise: bool = True) -> np.ndarray:
    """Shannon-entropy weights of the columns; a column that never changes gets no weight.

    Values are held at their 1st and 99th percentiles first, so that a few extreme samples do not
    decide the weights."""
    m = np.asarray(values, float)
    if winsorise:
        m = np.clip(m, *np.percentile(m, [1, 99], axis=0))
    span = np.ptp(m, axis=0)
    y = np.where(span > 0, (m - m.min(0)) / np.where(span > 0, span, 1), 0.0)
    total = y.sum(0)
    p = y / np.where(total > 0, total, 1)
    e = -np.where(p > 0, p * np.log(np.where(p > 0, p, 1)), 0.0).sum(0) / np.log(len(m))
    d = np.where(span > 0, 1 - e, 0.0)
    return d / d.sum() if d.sum() > 0 else d


def ewqi(df: pd.DataFrame, params=None):
    """Entropy-weighted water quality index. Returns (index per sample, table of weights).

    A parameter is used when at least 90 % of the samples have it; a sample missing one of the used
    parameters gets NaN. The weights come from this data set, so indices of two data sets compare only
    when they are worked out together. Below 5 complete samples nothing is returned."""
    v = parameters(df)
    use = [p for p in (params or EWQI_PARAMS) if v[p].notna().mean() >= 0.9] if len(v) else []
    full = v[use].dropna() if use else v.iloc[:0]
    empty = pd.DataFrame(columns=["parameter", "weight", "standard"])
    if len(full) < MIN_SAMPLES or len(use) < 4:
        return pd.Series(np.nan, index=df.index), empty
    w = entropy_weights(full.to_numpy())
    s = np.array([LIMITS[p][0] for p in use])
    q = full.to_numpy() / s * 100
    if "ph" in use:
        q[:, use.index("ph")] = np.abs(full["ph"] - 7) / 1.5 * 100
    out = pd.Series(q @ w, index=full.index).reindex(df.index)
    return out, pd.DataFrame({"parameter": use, "weight": w, "standard": s})


def _classes(v, edges, names):
    return ["" if not np.isfinite(x) else names[int(np.searchsorted(edges, x, side="right"))] for x in v]


def ewqi_class(v) -> list[str]:
    return _classes(np.asarray(v, float), EWQI_EDGES, EWQI_NAMES)


def iwqi_class(v) -> list[str]:
    return _classes(np.asarray(v, float), IWQI_EDGES, IWQI_NAMES)


_IW = {"ec": (0.211, (200, 750, 1500, 3000)), "na": (0.204, (2, 3, 6, 9)), "hco3": (0.202, (1, 1.5, 4.5, 8.5)),
       "cl": (0.194, (1, 4, 7, 10)), "sar": (0.189, (2, 3, 6, 12))}


def iwqi(df: pd.DataFrame) -> pd.Series:
    """Irrigation water quality index, 0-100 (Meireles et al. 2010); 100 is water with no restriction.

    In that scheme a value *below* the first class limit scores in the lowest band as well, because
    very dilute water can harm the soil structure."""
    q = _parts(df)
    x = {"ec": _ec(df), "na": q["na"], "hco3": q["hco3"], "cl": q["cl"], "sar": indices(df)["sar"]}
    out = pd.Series(0.0, index=df.index)
    for p, (w, (b1, b2, b3, b4)) in _IW.items():
        v = x[p].to_numpy(float)
        hi, lo = np.nanmax(v, initial=b4), np.nanmin(v, initial=b1)
        score = np.select(
            [v < b1, v < b2, v < b3, v < b4, v >= b4],
            [35 - (b1 - v) * 35 / max(b1 - lo, 1e-9), 100 - (v - b1) * 15 / (b2 - b1),
             85 - (v - b2) * 25 / (b3 - b2), 60 - (v - b3) * 25 / (b4 - b3), 35 - (v - b4) * 35 / max(hi - b4, 1e-9)],
            np.nan)
        out += w * score
    return out.where(q["ok"])


def hazard_quotients(df: pd.DataFrame) -> pd.DataFrame:
    """Non-cancer hazard quotient by drinking, per receptor: ``hq_f_children``, ``hq_no3_men`` and so on.

    Exposure every day of the year, so frequency and averaging time cancel. Above 1 is a concern."""
    out = pd.DataFrame(index=df.index)
    for ion, rfd in RFD.items():
        c = pd.to_numeric(df[ion], errors="coerce") if ion in df else pd.Series(np.nan, index=df.index)
        if not c.notna().any():
            continue
        for r, (bw, ir, *_x) in RECEPTORS.items():
            out[f"hq_{ion}_{r.lower()}"] = c * ir / (bw * rfd)
    return out


def monte_carlo_hq(df: pd.DataFrame, ion: str = "f", n: int = 10000, seed: int = 2026) -> dict[str, np.ndarray]:
    """Simulated hazard quotients of each receptor: concentrations drawn from the samples, body weight
    normal, daily intake triangular. The seed is fixed, so a run can be repeated."""
    c = pd.to_numeric(df[ion], errors="coerce").dropna().to_numpy() if ion in df else np.array([])
    if not len(c):
        return {}
    rng = np.random.default_rng(seed)
    conc = rng.choice(c, n)
    out = {}
    for r, (bw, ir, sd, least, lo, hi) in RECEPTORS.items():
        w = np.clip(rng.normal(bw, sd, n), least, None)
        out[r] = conc * rng.triangular(lo, ir, hi, n) / (w * RFD[ion])
    return out


def exceedance(df: pd.DataFrame) -> pd.DataFrame:
    """Range, median and share of the samples above the acceptable and permissible limits."""
    v, rows = parameters(df), []
    for p, (acc, perm, src) in LIMITS.items():
        x = v[p].dropna()
        if not len(x):
            continue
        low = (x < 6.5) if p == "ph" else False
        rows.append({"parameter": p, "n": len(x), "min": x.min(), "median": x.median(), "max": x.max(),
                     "acceptable": acc, "permissible": perm,
                     "above_acceptable_pct": 100 * ((x > acc) | low).mean(),
                     "above_permissible_pct": 100 * ((x > perm) | low).mean(), "limit": src})
    return pd.DataFrame(rows)
