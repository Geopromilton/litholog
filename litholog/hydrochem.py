"""Hydrochemistry: ion balance, water type, irrigation indices and the standard diagrams.

Concentrations are mg/L in, meq/L inside. Diagrams: Piper, Durov, Stiff, Gibbs, USSL (salinity
and sodium hazard) and Wilcox. A blank potassium, carbonate or nitrate counts as zero; a sample
with a blank *major* ion (Ca, Mg, Na, HCO3, Cl or SO4) is left out of the diagrams that need it
and listed under the figure, because a missing analysis is not a zero.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import matplotlib
import numpy as np
import pandas as pd
from matplotlib.patches import Polygon

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

# Equivalent weights (atomic/molecular weight divided by valence) in mg/meq
EQ_WEIGHTS = {
    "ca": 20.039,    # Ca2+
    "mg": 12.153,    # Mg2+
    "na": 22.990,    # Na+
    "k": 39.098,     # K+
    "cl": 35.453,    # Cl-
    "so4": 48.030,   # SO4 2-
    "hco3": 61.016,  # HCO3-
    "co3": 30.005,   # CO3 2-
    "no3": 62.004,   # NO3-
}
MAJOR = ("ca", "mg", "na", "hco3", "cl", "so4")

SAMPLE_COLORS = [
    "#1F77B4", "#FF7F0E", "#2CA02C", "#D62728", "#9467BD",
    "#8C564B", "#E377C2", "#7F7F7F", "#BCBD22", "#17BECF",
]
MARKERS = "osD^vP*Xh<"
NAVY = "#1F3A5F"
H = math.sqrt(3) / 2


def to_meq(df: pd.DataFrame) -> pd.DataFrame:
    """Convert ion concentrations from mg/L to meq/L (blank stays blank)."""
    out = df.copy()
    for ion, eq in EQ_WEIGHTS.items():
        if ion in out.columns:
            out[f"{ion}_meq"] = pd.to_numeric(out[ion], errors="coerce") / eq
        else:
            out[f"{ion}_meq"] = 0.0 if ion in ("k", "co3", "no3") else np.nan
    return out


def _parts(df: pd.DataFrame) -> pd.DataFrame:
    """meq/L totals used by every diagram; ``ok`` is False when a major ion was not analysed."""
    m = to_meq(df)
    q = pd.DataFrame(index=df.index)
    for i in EQ_WEIGHTS:
        q[i] = m[f"{i}_meq"]
    q["ok"] = q[list(MAJOR)].notna().all(axis=1)
    q = q.fillna({i: 0.0 for i in EQ_WEIGHTS})
    q["nak"] = q["na"] + q["k"]
    q["alk"] = q["hco3"] + q["co3"]
    q["cations"] = q["ca"] + q["mg"] + q["nak"]
    q["anions3"] = q["alk"] + q["cl"] + q["so4"]  # the three groups of the Piper triangle
    q["anions"] = q["anions3"] + q["no3"]
    q["ok"] &= (q["cations"] > 0) & (q["anions3"] > 0)
    q["label"] = [sample_label(r, n) for n, (_, r) in enumerate(df.iterrows(), 1)]
    return q


def sample_label(row, n: int = 1) -> str:
    """Name of a sample: its Sample column, else the borehole, else a number."""
    for c in ("sample", "sample_id", "borehole_id", "borehole"):
        v = row.get(c)
        if v is not None and pd.notna(v) and str(v).strip():
            return str(v).strip()
    return f"Sample {n}"


def charge_balance_error(df: pd.DataFrame) -> np.ndarray:
    """Charge balance error, %: (cations - anions) / (cations + anions) x 100, in meq/L.

    Within 5 % is the usual limit for an acceptable analysis. An ion with no column at all counts
    as absent from the water; a sample with a *blank* major ion gives NaN."""
    q = _parts(df)
    blank = pd.Series(False, index=df.index)
    for i in MAJOR:
        if i in df and pd.to_numeric(df[i], errors="coerce").notna().any():
            blank |= pd.to_numeric(df[i], errors="coerce").isna()
    total = q["cations"] + q["anions"]
    with np.errstate(invalid="ignore", divide="ignore"):
        cbe = np.where(total > 0, (q["cations"] - q["anions"]) / total * 100.0, np.nan)
    return np.where(~blank & (q["cations"] > 0) & (q["anions"] > 0), cbe, np.nan)


def water_type(row: pd.Series) -> str:
    """Dominant cation and anion in meq/L, e.g. "Ca-HCO3". "incomplete" when an ion is missing."""
    q = _parts(pd.DataFrame([row])).iloc[0]
    if not q["ok"]:
        return "incomplete"
    cat = max((("Ca", q["ca"]), ("Mg", q["mg"]), ("Na", q["nak"])), key=lambda t: t[1])[0]
    an = max((("HCO3", q["alk"]), ("Cl", q["cl"]), ("SO4", q["so4"])), key=lambda t: t[1])[0]
    return f"{cat}-{an}"


def piper_xy(q: pd.DataFrame, gap: float = 0.2):
    """Plot positions: (cation x, y), (anion x, y), (diamond x, y) for rows of ``_parts``.

    The diamond point is where the line rising at 60 degrees from the cation point meets the line
    rising at 120 degrees from the anion point."""
    fc, fa = q["cations"].to_numpy(float), q["anions3"].to_numpy(float)
    na, mg = q["nak"].to_numpy(float) / fc, q["mg"].to_numpy(float) / fc
    cl, so4 = q["cl"].to_numpy(float) / fa, q["so4"].to_numpy(float) / fa
    xc, yc = na + 0.5 * mg, mg * H
    xa, ya = 1 + gap + cl + 0.5 * so4, so4 * H
    xd = 0.5 * (xc + xa) + (ya - yc) / (4 * H)
    yd = yc + 2 * H * (xd - xc)
    return (xc, yc), (xa, ya), (xd, yd)


def piper_facies(df: pd.DataFrame) -> list[str]:
    """Hydrochemical facies from the position in the Piper diamond."""
    q = _parts(df)
    out = []
    for _, r in q.iterrows():
        if not r["ok"]:
            out.append("incomplete")
            continue
        earth = (r["ca"] + r["mg"]) / r["cations"]        # alkaline earths, against Na + K
        strong = (r["cl"] + r["so4"]) / r["anions3"]      # strong acids, against HCO3 + CO3
        if earth >= 0.5 and strong < 0.5:
            out.append("Ca-Mg-HCO3")
        elif earth >= 0.5:
            out.append("Ca-Mg-Cl-SO4")
        elif strong >= 0.5:
            out.append("Na-K-Cl-SO4")
        else:
            out.append("Na-K-HCO3")
    return out


def indices(df: pd.DataFrame) -> pd.DataFrame:
    """Irrigation and ion-exchange indices (from meq/L), hardness in mg/L as CaCO3."""
    q = _parts(df)
    ca, mg, na, k, alk, cl, so4 = (q[c] for c in ("ca", "mg", "na", "k", "alk", "cl", "so4"))
    out = pd.DataFrame(index=df.index)
    with np.errstate(invalid="ignore", divide="ignore"):
        out["sar"] = na / np.sqrt((ca + mg) / 2)                      # Richards 1954
        out["na_pct"] = 100 * (na + k) / q["cations"]                 # Wilcox 1955
        out["rsc_meq"] = alk - (ca + mg)                              # Eaton 1950
        out["permeability_index"] = 100 * (na + np.sqrt(alk)) / (ca + mg + na)  # Doneen 1964
        out["kelly_ratio"] = na / (ca + mg)
        out["mg_hazard_pct"] = 100 * mg / (ca + mg)
        out["cai_1"] = (cl - (na + k)) / cl                           # Schoeller chloro-alkaline
        out["cai_2"] = (cl - (na + k)) / (so4 + alk + q["no3"])
        out["hardness_caco3"] = 50.04 * (ca + mg)
    out = out.replace([np.inf, -np.inf], np.nan)
    out[~q["ok"]] = np.nan
    return out


def _ec(df):
    return pd.to_numeric(df["ec"], errors="coerce") if "ec" in df else pd.Series(np.nan, index=df.index)


def _tds(df):
    """TDS as measured; else 0.64 x EC; else the sum of the ions (half of HCO3 lost on drying)."""
    t = pd.to_numeric(df["tds"], errors="coerce") if "tds" in df else pd.Series(np.nan, index=df.index)
    ions = sum(pd.to_numeric(df[i], errors="coerce").fillna(0) * (0.4917 if i == "hco3" else 1.0)
               for i in EQ_WEIGHTS if i in df)
    return t.fillna(0.64 * _ec(df)).fillna(ions)


# Sodium-hazard limits of the US Salinity Laboratory diagram: SAR = a - b log10(EC)
USSL_LINES = ((18.87, 4.44), (31.31, 6.66), (43.75, 8.87))


def ussl_class(ec, sar) -> str:
    """Salinity and sodium hazard class, e.g. "C2-S1" (Richards 1954)."""
    if pd.isna(ec) or pd.isna(sar) or ec <= 0:
        return ""
    c = 1 + sum(ec > v for v in (250, 750, 2250))
    s = 1 + sum(sar > a - b * math.log10(max(ec, 100)) for a, b in USSL_LINES)
    return f"C{c}-S{s}"


WILCOX_NAMES = ("Excellent", "Good", "Permissible", "Doubtful", "Unsuitable")
WILCOX_EC = (250, 750, 2000, 3000)
WILCOX_NA = (20, 40, 60, 80)


def wilcox_class(ec, na_pct) -> str:
    """Irrigation class from EC and % Na; the poorer of the two limits decides (Wilcox 1955)."""
    if pd.isna(ec) or pd.isna(na_pct):
        return ""
    return WILCOX_NAMES[max(sum(ec > v for v in WILCOX_EC), sum(na_pct > v for v in WILCOX_NA))]


def analyse(df: pd.DataFrame) -> pd.DataFrame:
    """The samples with ion balance, water type, facies, indices and irrigation classes."""
    res = df.copy()
    cbe = charge_balance_error(df)
    res["cbe_pct"] = np.round(cbe, 2)
    res["balance_ok_5pct"] = np.abs(cbe) <= 5.0
    res["water_type"] = [water_type(row) for _, row in df.iterrows()]
    res["facies"] = piper_facies(df)
    ix = indices(df)
    for c in ix:
        res[c] = ix[c].round(2)
    res["ussl_class"] = [ussl_class(e, s) for e, s in zip(_ec(df), ix["sar"])]
    res["wilcox_class"] = [wilcox_class(e, n) for e, n in zip(_ec(df), ix["na_pct"])]
    return res


# ---------------------------------------------------------------------------
# Diagrams
# ---------------------------------------------------------------------------

def _style(k):
    return dict(color=SAMPLE_COLORS[k % 10], marker=MARKERS[(k // 10) % len(MARKERS)], edgecolors="black",
                linewidths=0.5, zorder=5)


def _legend(ax, n, **kw):
    if 0 < n <= 40:
        ax.legend(fontsize=7 if n <= 24 else 6, frameon=False, ncol=1 if n <= 24 else 2, **kw)


def _left_out(ax, q, y=-0.02):
    bad = list(q.loc[~q["ok"], "label"])
    if bad:
        ax.text(0.0, y, "Not plotted (a major ion is missing): " + ", ".join(bad[:12])
                + (f" and {len(bad) - 12} more" if len(bad) > 12 else ""),
                transform=ax.transAxes, fontsize=7, color="#A33", va="top")


def _triangle(ax, x0, corner, title):
    """Ternary frame with 20 % grid. ``corner``: labels bottom-left, bottom-right, top."""
    ax.plot([x0, x0 + 1, x0 + 0.5, x0], [0, 0, H, 0], color="#333333", lw=1.2, zorder=3)
    for p in (0.2, 0.4, 0.6, 0.8):
        g = dict(color="#C9CED6", lw=0.5, zorder=1)
        ax.plot([x0 + p, x0 + p + (1 - p) / 2], [0, (1 - p) * H], **g)
        ax.plot([x0 + p, x0 + p / 2], [0, p * H], **g)
        ax.plot([x0 + p / 2, x0 + 1 - p / 2], [p * H, p * H], **g)
    ax.text(x0 - 0.02, -0.03, corner[0], ha="left", va="top", fontsize=9, fontweight="bold")
    ax.text(x0 + 1.02, -0.03, corner[1], ha="right", va="top", fontsize=9, fontweight="bold")
    ax.text(x0 + 0.5, -0.10, title, ha="center", va="top", fontsize=8, color="#555555")


def piper(df: pd.DataFrame, ax=None, title: str = "Piper diagram"):
    """Piper trilinear diagram on ``ax`` (or a new figure). Returns the figure."""
    if ax is None:
        _, ax = plt.subplots(figsize=(10, 9))
    gap = 0.2
    ax.set_aspect("equal")
    ax.axis("off")
    _triangle(ax, 0.0, ("Ca", "Na + K", "Mg"), "Cations (% meq/L)")
    _triangle(ax, 1 + gap, (r"HCO$_3$ + CO$_3$", "Cl", r"SO$_4$"), "Anions (% meq/L)")
    ax.text(0.5 - 0.03, H + 0.01, "Mg", ha="right", va="bottom", fontsize=9, fontweight="bold")
    ax.text(1.5 + gap + 0.03, H + 0.01, r"SO$_4$", ha="left", va="bottom", fontsize=9, fontweight="bold")

    # Diamond: bottom at (1 + gap/2, gap H), side 1
    bot = np.array([1 + gap / 2, gap * H])
    left, right, top = bot + [-0.5, H], bot + [0.5, H], bot + [0, 2 * H]
    ax.plot(*np.array([bot, right, top, left, bot]).T, color="#333333", lw=1.2, zorder=3)
    for p in (0.2, 0.4, 0.6, 0.8):
        g = dict(color="#C9CED6" if p != 0.5 else "#8A94A3", lw=0.5, zorder=1)
        ax.plot(*np.array([bot + p * (right - bot), left + p * (right - bot)]).T, **g)
        ax.plot(*np.array([bot + p * (left - bot), right + p * (left - bot)]).T, **g)
    for a, b in ((bot + 0.5 * (right - bot), left + 0.5 * (right - bot)),
                 (bot + 0.5 * (left - bot), right + 0.5 * (left - bot))):
        ax.plot(*np.array([a, b]).T, color="#8A94A3", lw=0.9, ls="--", zorder=2)
    # Facies names stand outside the four fields, so that they never cover a sample.
    for x, y, ha, lab in ((left[0] - 0.03, left[1], "right", "Ca-Mg-HCO$_3$"),
                          (right[0] + 0.03, right[1], "left", "Na-K-Cl-SO$_4$"),
                          (top[0] + 0.05, top[1], "left", "Ca-Mg-Cl-SO$_4$"),
                          (bot[0], bot[1] - 0.05, "center", "Na-K-HCO$_3$")):
        ax.text(x, y, lab, ha=ha, va="center", fontsize=8, color="#5C6675")
    ax.text(*(left + (top - left) / 2 + [-0.06, 0.03]), r"Cl + SO$_4$", rotation=60, ha="center", va="center",
            fontsize=8.5)
    ax.text(*(right + (top - right) / 2 + [0.06, 0.03]), "Ca + Mg", rotation=-60, ha="center", va="center",
            fontsize=8.5)

    q = _parts(df)
    k = 0
    for _, r in q[q["ok"]].iterrows():
        (xc, yc), (xa, ya), (xd, yd) = piper_xy(r.to_frame().T.infer_objects(), gap)
        st = _style(k)
        ax.scatter(xc, yc, s=36, **st)
        ax.scatter(xa, ya, s=36, **st)
        ax.scatter(xd, yd, s=48, label=r["label"], **st)
        k += 1
    if title:
        ax.set_title(title, fontsize=13, fontweight="bold", color=NAVY, loc="left")
    ax.set_xlim(-0.12, 2.32 + gap)
    ax.set_ylim(-0.18, top[1] + 0.05)
    _legend(ax, k, loc="upper right")
    _left_out(ax, q)
    return ax.figure


def piper_figure(df: pd.DataFrame, title: str = "Piper Trilinear Diagram", figsize: tuple = (10, 9)):
    """Piper trilinear diagram as a new figure."""
    _, ax = plt.subplots(figsize=figsize)
    return piper(df, ax, title)


def durov(df: pd.DataFrame, ax=None, title: str = "Durov diagram"):
    """Durov diagram: the two triangles projected onto a square, with pH and TDS side plots."""
    if ax is None:
        _, ax = plt.subplots(figsize=(10, 9))
    ax.set_aspect("equal")
    ax.axis("off")
    g = dict(color="#C9CED6", lw=0.5, zorder=1)
    ax.plot([0, 1, 1, 0, 0], [0, 0, 1, 1, 0], color="#333333", lw=1.2, zorder=3)
    ax.plot([0, 0.5, 1], [1, 1 + H, 1], color="#333333", lw=1.2, zorder=3)          # anions, above
    ax.plot([0, -H, 0], [0, 0.5, 1], color="#333333", lw=1.2, zorder=3)              # cations, left
    for p in (0.2, 0.4, 0.6, 0.8):
        ax.plot([p, p], [0, 1], **g)
        ax.plot([0, 1], [p, p], **g)
        # anion triangle grid, then the cation triangle: the same grid turned to the left
        for x, y in (([p, p + (1 - p) / 2], [0, (1 - p) * H]), ([p, p / 2], [0, p * H]),
                     ([p / 2, 1 - p / 2], [p * H, p * H])):
            ax.plot(x, [1 + v for v in y], **g)
            ax.plot([-v for v in y], x, **g)
    t = dict(fontsize=9, fontweight="bold")
    ax.text(-0.03, 1.06, r"HCO$_3$+CO$_3$", ha="right", va="bottom", **t)
    ax.text(1.02, 1.02, "Cl", ha="left", va="bottom", **t)
    ax.text(0.5, 1 + H + 0.02, r"SO$_4$", ha="center", va="bottom", **t)
    ax.text(-0.07, 1.0, "Ca", ha="right", va="center", **t)
    ax.text(-0.07, 0.0, "Na+K", ha="right", va="center", **t)
    ax.text(-H - 0.02, 0.5, "Mg", ha="right", va="center", **t)

    q = _parts(df)
    tds = _tds(df)
    ph = pd.to_numeric(df["ph"], errors="coerce") if "ph" in df else pd.Series(np.nan, index=df.index)
    good = q["ok"]
    # Side plots share the square's axes: TDS below, pH to the right.
    y0, y1, x0, x1 = -0.62, -0.08, 1.08, 1.62
    tt = tds[good & (tds > 0)]
    tmax = _nice_max(tt.max() if len(tt) else 1000)
    ax.plot([0, 1, 1, 0, 0], [y0, y0, y1, y1, y0], color="#333333", lw=1)
    ax.plot([x0, x1, x1, x0, x0], [0, 0, 1, 1, 0], color="#333333", lw=1)
    for f in (0, 0.5, 1):
        ax.text(-0.02, y1 - f * (y1 - y0), f"{f * tmax:,.0f}", ha="right", va="center", fontsize=7)
        ax.text(x0 + f * (x1 - x0), -0.02, f"{6 + 3 * f:g}", ha="center", va="top", fontsize=7)
    ax.text(-0.2, (y0 + y1) / 2, "TDS (mg/L)", rotation=90, ha="center", va="center", fontsize=8.5)
    ax.text((x0 + x1) / 2, -0.07, "pH", ha="center", va="top", fontsize=8.5)
    k = 0
    for i, r in q[good].iterrows():
        cl, so4 = r["cl"] / r["anions3"], r["so4"] / r["anions3"]
        ca, mg = r["ca"] / r["cations"], r["mg"] / r["cations"]
        x, y = cl + so4 / 2, ca + mg / 2
        st = _style(k)
        ax.scatter([x], [1 + so4 * H], s=30, **st)
        ax.scatter([-mg * H], [y], s=30, **st)
        ax.scatter([x], [y], s=46, label=r["label"], **st)
        if tds.loc[i] > 0:
            ax.scatter([x], [y1 - min(tds.loc[i] / tmax, 1) * (y1 - y0)], s=26, **st)
        if pd.notna(ph.loc[i]):
            ax.scatter([x0 + np.clip((ph.loc[i] - 6) / 3, 0, 1) * (x1 - x0)], [y], s=26, **st)
        k += 1
    ax.set_xlim(-H - 0.15, 2.05)
    ax.set_ylim(y0 - 0.06, 1 + H + 0.1)
    if title:
        ax.set_title(title, fontsize=13, fontweight="bold", color=NAVY, loc="left")
    _legend(ax, k, loc="upper right")
    _left_out(ax, q)
    return ax.figure


def _nice_max(v):
    v = max(float(v), 1e-9)
    m = 10 ** math.floor(math.log10(v))
    return float(next(s * m for s in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if s * m >= v - 1e-12))


def _stiff_poly(ax, r, lim, title):
    ax.axvline(0, color="#666666", lw=0.8)
    ax.add_patch(Polygon([(-r["nak"], 2), (-r["ca"], 1), (-r["mg"], 0), (r["so4"], 0), (r["alk"], 1), (r["cl"], 2)],
                         closed=True, facecolor="#5C9BD5", edgecolor=NAVY, lw=1.2, alpha=0.65, zorder=3))
    ax.set_yticks([2, 1, 0], ["Na+K", "Ca", "Mg"], fontsize=8)
    for y, lab in ((2, "Cl"), (1, r"HCO$_3$+CO$_3$"), (0, r"SO$_4$")):
        ax.text(1.01, y, lab, transform=ax.get_yaxis_transform(), fontsize=8, va="center")
    ax.set_xlim(-lim, lim)
    ax.set_ylim(-0.45, 2.45)
    ticks = [-lim, -lim / 2, 0, lim / 2, lim]
    ax.set_xticks(ticks, [f"{abs(t):g}" for t in ticks], fontsize=7)
    ax.grid(True, axis="x", lw=0.3, color="#D5DAE1")
    ax.set_title(title, fontsize=9, fontweight="bold", color=NAVY, loc="left", pad=3)


def stiff_figure(row: pd.Series, title: Optional[str] = None, max_meq: Optional[float] = None):
    """One Stiff diagram; the axis fits the sample unless ``max_meq`` is given."""
    r = _parts(pd.DataFrame([row])).iloc[0]
    lim = max_meq or _nice_max(max(r[c] for c in ("nak", "ca", "mg", "cl", "alk", "so4")))
    fig, ax = plt.subplots(figsize=(5.2, 3.2), layout="constrained")
    _stiff_poly(ax, r, lim, title or f"Stiff: {r['label']}")
    ax.set_xlabel("Cations   (meq/L)   Anions", fontsize=8)
    return fig


def stiff(df: pd.DataFrame, title: str = "Stiff diagrams"):
    """Stiff diagrams of all samples at one common scale, two to a row."""
    q = _parts(df)
    q = q[q["ok"]]
    if q.empty:
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.text(0.5, 0.5, "No sample has all the major ions", ha="center", va="center")
        ax.set_axis_off()
        return fig
    lim = _nice_max(q[["nak", "ca", "mg", "cl", "alk", "so4"]].to_numpy().max())
    cols = 1 if len(q) == 1 else 2
    rows = math.ceil(len(q) / cols)
    fig, axes = plt.subplots(rows, cols, figsize=(5.2 * cols, max(1.75 * rows, 3) + 0.5), layout="constrained",
                             squeeze=False)
    for ax, (_, r) in zip(axes.ravel(), q.iterrows()):
        _stiff_poly(ax, r, lim, r["label"])
    for ax in axes.ravel()[len(q):]:
        ax.set_axis_off()
    fig.suptitle(f"{title}: cations left, anions right (meq/L)", fontsize=11, fontweight="bold", color=NAVY)
    return fig


def gibbs(df: pd.DataFrame, title: str = "Gibbs diagram"):
    """Gibbs diagrams: TDS against Na/(Na + Ca) and Cl/(Cl + HCO3), by weight (mg/L)."""
    q, tds = _parts(df), _tds(df)
    v = {i: pd.to_numeric(df[i], errors="coerce") if i in df else pd.Series(np.nan, index=df.index)
         for i in ("na", "ca", "cl", "hco3")}
    fig, axes = plt.subplots(1, 2, figsize=(11, 6.5), sharey=True, layout="constrained")
    n = 0
    for ax, (a, b), lab in zip(axes, (("na", "ca"), ("cl", "hco3")),
                               ("Na / (Na + Ca)", r"Cl / (Cl + HCO$_3$)")):
        ax.set_yscale("log")
        ax.set_ylim(1, 100000)
        ax.set_xlim(0, 1)
        # Schematic "boomerang" of world surface waters, after Gibbs (1970): two arms to the right.
        t = np.linspace(0, 1, 60)
        for up in (1, -1):
            ax.plot(0.03 + 0.95 * t ** 1.6, 10 ** (2.35 + up * (0.35 + 2.05 * t)), ls="--", lw=1, color="#7A8494")
            ax.plot(0.42 + 0.56 * t ** 1.6, 10 ** (2.35 + up * 1.35 * t), ls="--", lw=1, color="#7A8494")
        for x, y, s in ((0.98, 13000, "Evaporation"), (0.2, 60, "Rock\nweathering"), (0.98, 3.6, "Precipitation")):
            ax.text(x, y, s, ha="right" if x > 0.5 else "center", va="center", fontsize=9, color="#5C6675")
        k = 0
        for i in df.index:
            x = v[a].loc[i] / (v[a].loc[i] + v[b].loc[i]) if (v[a].loc[i] + v[b].loc[i]) else np.nan
            if pd.notna(x) and tds.loc[i] > 0:
                ax.scatter([x], [tds.loc[i]], s=42, label=q["label"].loc[i], **_style(k))
                k += 1
        n = max(n, k)
        ax.set_xlabel(lab + ", mg/L", fontsize=10)
        ax.grid(True, which="major", lw=0.3, color="#D5DAE1")
    axes[0].set_ylabel("TDS (mg/L)", fontsize=10)
    _legend(axes[1], n, loc="center left", bbox_to_anchor=(1.01, 0.5))
    fig.suptitle(title + " (field outlines schematic, after Gibbs 1970)", fontsize=12, fontweight="bold", color=NAVY)
    return fig


def _needs_ec(ax, title):
    ax.text(0.5, 0.5, "This diagram needs EC (µS/cm) for the samples", ha="center", va="center",
            transform=ax.transAxes)
    ax.set_axis_off()
    ax.set_title(title, fontsize=13, fontweight="bold", color=NAVY, loc="left")
    return ax.figure


def ussl(df: pd.DataFrame, res: pd.DataFrame | None = None, ax=None, title: str = "USSL salinity and sodium hazard"):
    """US Salinity Laboratory diagram: SAR against EC, with the C1-C4 and S1-S4 classes."""
    if ax is None:
        _, ax = plt.subplots(figsize=(9, 7))
    ec, sar = _ec(df), indices(df)["sar"]
    if not ec.notna().any():
        return _needs_ec(ax, title)
    e = np.logspace(2, math.log10(5000), 100)
    top = max(32.0, _nice_max(np.nanmax(sar) * 1.1) if sar.notna().any() else 32.0)
    prev = np.zeros_like(e)
    for (a, b), col in zip(USSL_LINES + ((None, None),), ("#EAF4EA", "#FBF5DC", "#FBE6D2", "#F6D5D3")):
        line = np.full_like(e, top) if a is None else a - b * np.log10(e)
        ax.fill_between(e, prev, np.maximum(line, prev), color=col, zorder=0)
        if a is not None:
            ax.plot(e, line, color="#666666", lw=0.9)
        prev = np.maximum(line, prev)
    for v in (250, 750, 2250):
        ax.axvline(v, color="#666666", lw=0.9)
    for x, s in ((158, "C1\nlow"), (433, "C2\nmedium"), (1299, "C3\nhigh"), (3354, "C4\nvery high")):
        ax.text(x, top * 0.985, s, ha="center", va="top", fontsize=8.5, color="#444444")
    for y, s in ((4, "S1 low"), (13, "S2 medium"), (21, "S3 high"), (28, "S4 very high")):
        ax.text(104, y, s, fontsize=8.5, color="#444444", va="center")
    lab, k = _parts(df)["label"], 0
    for i in df.index:
        if pd.notna(ec.loc[i]) and pd.notna(sar.loc[i]):
            ax.scatter([np.clip(ec.loc[i], 100, 5000)], [sar.loc[i]], s=46, label=lab.loc[i], **_style(k))
            k += 1
    ax.set_xscale("log")
    ax.set_xlim(100, 5000)
    ax.set_xticks([100, 250, 750, 2250, 5000], ["100", "250", "750", "2250", "5000"])
    ax.minorticks_off()
    ax.set_ylim(0, top)
    ax.set_xlabel("EC (µS/cm): salinity hazard")
    ax.set_ylabel("SAR: sodium hazard")
    ax.set_title(title, fontsize=13, fontweight="bold", color=NAVY, loc="left")
    _legend(ax, k, loc="center left", bbox_to_anchor=(1.01, 0.5))
    return ax.figure


def wilcox(df: pd.DataFrame, res: pd.DataFrame | None = None, ax=None, title: str = "Wilcox irrigation classes"):
    """% Na against EC, shaded by the class limits of Wilcox (1955)."""
    if ax is None:
        _, ax = plt.subplots(figsize=(9, 7))
    ec, na = _ec(df), indices(df)["na_pct"]
    if not ec.notna().any():
        return _needs_ec(ax, title)
    xmax = max(3500.0, _nice_max(ec.max() * 1.05))
    xs, ys = (0,) + WILCOX_EC + (xmax,), (0,) + WILCOX_NA + (100,)
    cols = ("#D9EED9", "#EAF4DA", "#FBF5DC", "#FBE6D2", "#F6D5D3")
    for a in range(5):
        for b in range(5):
            ax.fill_between([xs[a], xs[a + 1]], ys[b], ys[b + 1], color=cols[max(a, b)], lw=0, zorder=0)
    for v in WILCOX_EC:
        ax.axvline(v, color="#888888", lw=0.6)
    for v in WILCOX_NA:
        ax.axhline(v, color="#888888", lw=0.6)
    handles = [plt.Rectangle((0, 0), 1, 1, fc=c, ec="#888888") for c in cols]
    first = ax.legend(handles, WILCOX_NAMES, title="Class", fontsize=8, title_fontsize=8, frameon=False,
                      loc="upper left", bbox_to_anchor=(1.01, 1.0))
    lab, k, pts = _parts(df)["label"], 0, []
    for i in df.index:
        if pd.notna(ec.loc[i]) and pd.notna(na.loc[i]):
            pts.append(ax.scatter([ec.loc[i]], [na.loc[i]], s=46, label=lab.loc[i], **_style(k)))
            k += 1
    if 0 < k <= 30:
        ax.legend(handles=pts, fontsize=7, frameon=False, loc="upper left", bbox_to_anchor=(1.01, 0.68))
        ax.add_artist(first)
    ax.set_xlim(0, xmax)
    ax.set_ylim(0, 100)
    ax.set_xlabel("EC (µS/cm)")
    ax.set_ylabel("Na (%)")
    ax.set_title(title, fontsize=13, fontweight="bold", color=NAVY, loc="left")
    return ax.figure


def save_piper(project, path: Path | str) -> Path:
    """Save the Piper diagram of all the project's water samples."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not len(project.water_quality):
        raise ValueError("Project has no water quality data")
    fig = piper_figure(project.water_quality, title=f"Piper diagram: {project.name}")
    fig.savefig(out, dpi=300, bbox_inches="tight")
    plt.close(fig)
    return out


def load_chemistry(path: Path | str) -> pd.DataFrame:
    """Read a water-quality table; headers and "below detection" values are matched as in the workbook."""
    from .io import _standardize, normalize

    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xls"):
        sheets = pd.read_excel(p, sheet_name=None)
        want = ("water_quality", "waterquality", "hydrochem", "chemistry", "water_chemistry", "wq")
        raw = next((d for n, d in sheets.items() if normalize(n) in want), next(iter(sheets.values())))
    else:
        raw = pd.read_csv(p, sep=None, engine="python")
    ids = {normalize(c): c for c in raw.columns}
    if not set(ids) & {"borehole_id", "borehole", "bh_id", "bh", "well_id", "well", "id", "hole_id", "sample_id"}:
        raw = raw.assign(borehole_id=raw[ids["sample"]] if "sample" in ids else range(1, len(raw) + 1))
    df = _standardize(raw, "water_quality")
    if not df[[c for c in MAJOR]].notna().any().any():
        raise ValueError(f"{p.name}: no ion columns found (Ca, Mg, Na, K, HCO3, Cl, SO4 in mg/L)")
    return df
