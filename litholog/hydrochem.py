"""Hydrochemistry: ion balance, water type, irrigation indices and the standard diagrams.

Concentrations are mg/L in, meq/L inside. Diagrams: Piper, Durov, Stiff, Gibbs, Chadha, ion ratios,
USSL (salinity and sodium hazard), Wilcox; the quality, saturation and health figures and the maps are
in ``chemplots``. Points are drawn per sample, or coloured and shaped by group (aquifer, year, any
column). A blank potassium, carbonate or nitrate counts as zero; a sample
with a blank *major* ion (Ca, Mg, Na, HCO3, Cl or SO4) is left out of the diagrams that need it
and listed under the figure, because a missing analysis is not a zero.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import matplotlib
import matplotlib.ticker
import numpy as np
import pandas as pd
from matplotlib.patches import Polygon

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .style import publication_style  # noqa: E402, F401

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

COLORS = ["#1B7837", "#E08214", "#762A83", "#2166AC", "#B2182B", "#35978F", "#8C510A", "#C51B7D", "#4D4D4D",
          "#66BD63"]
MARKERS = "os^Dv<>ph*"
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


# Zones of the Wilcox (1955) diagram: name, colour, corners as (EC in uS/cm, % Na)
WILCOX_ZONES = (
    ("Excellent to good", "#7FC8B2", ((0, 0), (0, 100), (750, 62), (750, 0))),
    ("Good to permissible", "#B9DC9A", ((750, 0), (750, 62), (2000, 48), (2000, 0))),
    ("Permissible to doubtful", "#F2DF8C", ((0, 100), (2000, 77), (2000, 48), (750, 62))),
    ("Doubtful to unsuitable", "#F4A96B", ((2000, 0), (2000, 77), (3000, 70), (3000, 0))),
    ("Unsuitable", "#E8735A", ((0, 100), (5000, 100), (5000, 0), (3000, 0), (3000, 70), (2000, 77))),
)


def wilcox_class(ec, na_pct) -> str:
    """Zone of the Wilcox (1955) diagram that a sample falls in."""
    if pd.isna(ec) or pd.isna(na_pct) or ec < 0:
        return ""
    if ec > 3000 or na_pct > (77 - 0.007 * (ec - 2000) if ec > 2000 else 100 - 0.0115 * ec):
        return WILCOX_ZONES[4][0]
    if ec > 2000:
        return WILCOX_ZONES[3][0]
    if na_pct > (100 - 38 * ec / 750 if ec <= 750 else 62 - 14 * (ec - 750) / 1250):
        return WILCOX_ZONES[2][0]
    return WILCOX_ZONES[0 if ec <= 750 else 1][0]


CHADHA_FIELDS = (("Ca-Mg-HCO3 (recharge)", "#9FD3EF"), ("Ca-Mg-Cl (reverse ion exchange)", "#FBE38A"),
                 ("Na-Cl (saline)", "#EE8F8F"), ("Na-HCO3 (base ion exchange)", "#C9A7DD"))


def chadha_xy(df: pd.DataFrame) -> pd.DataFrame:
    """Chadha (1999) coordinates in % meq/L, and the field 1-4 (0 when a major ion is missing).

    x = (Ca + Mg) - (Na + K); y = (HCO3 + CO3) - (Cl + SO4)."""
    q = _parts(df)
    with np.errstate(invalid="ignore", divide="ignore"):
        x = 100 * (q["ca"] + q["mg"] - q["nak"]) / q["cations"]
        y = 100 * (q["alk"] - q["cl"] - q["so4"]) / q["anions3"]
    field = np.select([(x >= 0) & (y >= 0), x >= 0, y < 0], [1, 2, 3], 4)
    return pd.DataFrame({"x": x.where(q["ok"]), "y": y.where(q["ok"]), "field": np.where(q["ok"], field, 0)})


def analyse(df: pd.DataFrame) -> pd.DataFrame:
    """The samples with ion balance, water type, facies, all the indices and their classes."""
    from .quality import ewqi, ewqi_class, hazard_quotients, iwqi, iwqi_class
    from .speciation import saturation_indices

    res = df.copy()
    cbe = charge_balance_error(df)
    res["cbe_pct"] = np.round(cbe, 2)
    res["balance_ok_5pct"] = np.abs(cbe) <= 5.0
    res["water_type"] = [water_type(row) for _, row in df.iterrows()]
    res["facies"] = piper_facies(df)
    res["chadha_field"] = ["incomplete" if f == 0 else CHADHA_FIELDS[int(f) - 1][0] for f in chadha_xy(df)["field"]]
    ix = indices(df)
    for c in ix:
        res[c] = ix[c].round(2)
    res["ussl_class"] = [ussl_class(e, s) for e, s in zip(_ec(df), ix["sar"])]
    res["wilcox_class"] = [wilcox_class(e, n) for e, n in zip(_ec(df), ix["na_pct"])]
    for name, value, classes in (("ewqi", ewqi(df)[0], ewqi_class), ("iwqi", iwqi(df), iwqi_class)):
        res[name] = value.round(1)
        res[f"{name}_class"] = classes(value)
    for more in (saturation_indices(df), hazard_quotients(df)):
        for c in more:
            if more[c].notna().any():
                res[c] = more[c].round(3 if c == "ionic_strength" else 2)
    return res


# ---------------------------------------------------------------------------
# Diagrams
# ---------------------------------------------------------------------------

GROUP_COLUMNS = ("aquifer", "formation", "lithology", "geology", "season", "period", "year", "borehole_id")
MAX_SAMPLES_NAMED = 24


def group_choices(df: pd.DataFrame) -> list[str]:
    """What the points can be coloured by: "sample", then the columns that split the samples into 2-10 groups."""
    d = with_year(df)
    known = [c for c in GROUP_COLUMNS if c in d]
    text = [c for c in d if c not in known and c not in ("sample", "sample_id", "date", "borehole")
            and not pd.api.types.is_numeric_dtype(d[c]) and not pd.api.types.is_datetime64_any_dtype(d[c])]
    return ["sample"] + [c for c in known + text if 2 <= d[c].dropna().nunique() <= 10]


def with_year(df: pd.DataFrame) -> pd.DataFrame:
    """The samples with a ``year`` column taken from the date, when there is none."""
    if "year" in df or "date" not in df:
        return df
    from .io import parse_date

    y = df["date"].map(parse_date).map(lambda t: str(t.year) if pd.notna(t) else None)
    return df.assign(year=y) if y.notna().any() else df


def medians(df: pd.DataFrame, by: str = "year") -> pd.DataFrame:
    """One row per well and group: the median of every measurement.

    Wells sampled many times then count once in each period instead of dominating the figure."""
    d = with_year(df)
    keys = ["borehole_id"] + ([by] if by in d and by != "borehole_id" else [])
    num = [c for c in d if c not in keys and pd.api.types.is_numeric_dtype(d[c])]
    other = [c for c in d if c not in keys and c not in num]
    return d.groupby(keys, dropna=False, sort=False).agg({**{c: "median" for c in num},
                                                          **{c: "first" for c in other}}).reset_index()


def _plan(df: pd.DataFrame, by: str | None = None):
    """How to draw the samples: a list of (name, row numbers, style)."""
    d = with_year(df)
    if by is None:
        by = "sample" if len(d) <= MAX_SAMPLES_NAMED else next((c for c in group_choices(d)[1:]), "all")
    if by == "sample":
        names = [sample_label(r, n) for n, (_, r) in enumerate(d.iterrows(), 1)]
        groups = [(n, [i]) for i, n in enumerate(names)]
        if len(groups) > MAX_SAMPLES_NAMED:
            groups = [("", g[1]) for g in groups]
    elif by in d:
        key = d[by].map(lambda v: "not given" if pd.isna(v) or str(v).strip() == "" else str(v))
        order = sorted(key.unique(), key=lambda v: (v == "not given", v))
        groups = [(g, list(np.flatnonzero(key.to_numpy() == g))) for g in order]
    else:
        groups = [("All samples", list(range(len(d))))]
    size = 34 if len(d) <= 60 else (18 if len(d) <= 300 else 9)
    out = []
    for k, (name, rows) in enumerate(groups):
        style = dict(color=COLORS[k % 10], marker=MARKERS[(k + k // 10) % 10], edgecolors="black",
                     linewidths=0.45 if len(d) <= 300 else 0.2, alpha=0.9, zorder=5, s=size)
        out.append((name, rows, style))
    return out, by


def _handles(plan, by, used=None):
    """Legend entries; ``used`` counts the rows really drawn."""
    from matplotlib.lines import Line2D

    out = []
    for name, rows, st in plan:
        n = len(rows) if used is None else sum(bool(used[i]) for i in rows)
        if name and n:
            out.append(Line2D([], [], ls="", marker=st["marker"], mfc=st["color"], mec="black", mew=0.4, ms=5.5,
                              label=name if by == "sample" else f"{name} (n = {n})"))
    return out


_BY = {"borehole_id": "Borehole", "year": "Year", "sample": "Sample", "all": None}


def _legend(target, plan, by, used=None, **kw):
    h = _handles(plan, by, used)
    if not h:
        return None
    kw = {"fontsize": 8 if len(h) <= 14 else 7, "frameon": False, "title_fontsize": 8.5,
          "title": _BY.get(by, str(by).replace("_", " ").capitalize()), "handletextpad": 0.3, **kw}
    leg = target.legend(handles=h, **kw)
    return leg


def _keep(ax, legend):
    """Keep a legend when the axes get another one, and let the layout leave room for it."""
    ax.add_artist(legend)
    legend.set_clip_on(False)


def _side_legend(ax, plan, by, used=None, y=1.0):
    n = len(_handles(plan, by, used))
    return _legend(ax, plan, by, used, loc="upper left", bbox_to_anchor=(1.01, y), ncol=1 if n <= 24 else 2)


def _scatter(ax, plan, x, y, **over):
    x, y = np.asarray(x, float), np.asarray(y, float)
    drawn = np.isfinite(x) & np.isfinite(y)
    for _name, rows, st in plan:
        r = [i for i in rows if drawn[i]]
        if r:
            ax.scatter(x[r], y[r], **{**st, **over})
    return drawn


def _title(ax, text):
    if text:
        ax.set_title(text, fontsize=12, fontweight="bold", color=NAVY, loc="left")


def _halo():
    import matplotlib.patheffects as pe

    return [pe.withStroke(linewidth=2.2, foreground="white")]


def _left_out(ax, q, y=-0.01):
    bad = list(q.loc[~q["ok"], "label"])
    if bad:
        ax.text(0.0, y, "Not plotted (a major ion is missing): " + ", ".join(bad[:8])
                + (f" and {len(bad) - 8} more" if len(bad) > 8 else ""),
                transform=ax.transAxes, fontsize=7, color="#A33", va="top")


GAP = 0.25
_CAT = (("Calcium type", "#9FB8A5"), ("Magnesium type", "#7FA38A"), ("Sodium and potassium type", "#C9E6C3"))
_AN = (("Bicarbonate type", "#F6C6D6"), ("Sulphate type", "#E58FB0"), ("Chloride type", "#EE8F8F"))
_DIA = (("Ca-Mg-Cl-SO$_4$", "#FBE38A"), ("Ca-Mg-HCO$_3$", "#C9A7DD"), ("Na-K-Cl-SO$_4$", "#F6C1CF"),
        ("Na-K-HCO$_3$", "#9FD3EF"))


def piper(df: pd.DataFrame, ax=None, title: str = "Piper diagram", by: str | None = None, zones: bool = True):
    """Piper (1944) trilinear diagram with its facies zones and 20 % scales. Returns the figure."""
    from matplotlib.patches import Patch

    if ax is None:
        _, ax = plt.subplots(figsize=(8.6, 8.2), layout="constrained")
    ax.set_aspect("equal")
    ax.axis("off")

    def cat(ca, mg, nak):
        return np.array([(nak + 0.5 * mg) / 100, mg / 100 * H])

    def an(alk, cl, so4):
        return np.array([1 + GAP + (cl + 0.5 * so4) / 100, so4 / 100 * H])

    bot = np.array([1 + GAP / 2, GAP * H])

    def dia(earth, strong):         # Ca + Mg %, Cl + SO4 %
        return bot + earth / 100 * np.array([-0.5, H]) + strong / 100 * np.array([0.5, H])

    fills = []
    if zones:
        for f, spec in ((cat, _CAT), (an, _AN)):
            # corner areas: first ion, third (top) ion, second ion
            corners = ((100, 0, 0), (0, 100, 0), (0, 0, 100)) if f is cat else ((100, 0, 0), (0, 0, 100), (0, 100, 0))
            for c, (_n, col) in zip(corners, spec):
                others = [np.array(o) for o in corners if o != c]
                fills.append(([f(*c)] + [f(*((np.array(c) + o) / 2)) for o in others], col))
        for (e, s), (_n, col) in zip(((50, 50), (50, 0), (0, 50), (0, 0)), _DIA):
            fills.append(([dia(e, s), dia(e + 50, s), dia(e + 50, s + 50), dia(e, s + 50)], col))
        for pts, col in fills:
            ax.add_patch(Polygon(pts, closed=True, fc=col, ec="none", alpha=0.5, zorder=1))
    g = dict(color="#B8BDC4", lw=0.4, zorder=2)

    def seg(p, q, **kw):
        ax.plot([p[0], q[0]], [p[1], q[1]], **{**g, **kw})

    tick = dict(fontsize=7, color="#333333")
    for k in (20, 40, 60, 80):
        for f in (cat, an):
            seg(f(k, 100 - k, 0), f(k, 0, 100 - k))
            seg(f(100 - k, k, 0), f(0, k, 100 - k))
            seg(f(100 - k, 0, k), f(0, 100 - k, k))
        seg(dia(k, 0), dia(k, 100))
        seg(dia(0, k), dia(100, k))
        ax.text(*(cat(k, 0, 100 - k) - [0, 0.03]), k, ha="center", va="top", **tick)            # Ca
        ax.text(*(cat(100 - k, k, 0) - [0.025, 0]), k, ha="right", va="center", **tick)         # Mg
        ax.text(*(cat(0, 100 - k, k) + [0.025, 0]), k, ha="left", va="center", **tick)          # Na + K
        ax.text(*(an(100 - k, k, 0) - [0, 0.03]), k, ha="center", va="top", **tick)             # Cl
        ax.text(*(an(0, 100 - k, k) + [0.025, 0]), k, ha="left", va="center", **tick)           # SO4
        ax.text(*(an(k, 0, 100 - k) - [0.025, 0]), k, ha="right", va="center", **tick)          # HCO3
        ax.text(*(dia(100, k) + [-0.02, 0.012]), k, ha="right", va="bottom", **tick)            # Cl + SO4
        ax.text(*(dia(k, 100) + [0.02, 0.012]), k, ha="left", va="bottom", **tick)              # Ca + Mg
    for poly in ([cat(100, 0, 0), cat(0, 0, 100), cat(0, 100, 0)], [an(100, 0, 0), an(0, 100, 0), an(0, 0, 100)],
                 [dia(0, 0), dia(0, 100), dia(100, 100), dia(100, 0)]):
        ax.add_patch(Polygon(poly, closed=True, fc="none", ec="black", lw=1.0, zorder=4))
    lab = dict(ha="center", va="center", fontsize=9.5)
    ax.text(0.5, -0.115, "Ca$^{2+}$", **lab)
    ax.text(1.5 + GAP, -0.115, "Cl$^-$", **lab)
    ax.text(0.5, -0.20, "Cations (% meq/L)", **{**lab, "fontsize": 9, "fontweight": "bold"})
    ax.text(1.5 + GAP, -0.20, "Anions (% meq/L)", **{**lab, "fontsize": 9, "fontweight": "bold"})
    ax.text(0.25 - 0.12, H / 2 + 0.07, "Mg$^{2+}$", rotation=60, **lab)
    ax.text(0.75 + 0.12, H / 2 + 0.07, "Na$^+$ + K$^+$", rotation=-60, **lab)
    ax.text(1.25 + GAP - 0.12, H / 2 + 0.07, "HCO$_3^-$ + CO$_3^{2-}$", rotation=60, **lab)
    ax.text(1.75 + GAP + 0.12, H / 2 + 0.07, "SO$_4^{2-}$", rotation=-60, **lab)
    ax.text(*(dia(100, 50) + [-0.12, 0.07]), "SO$_4^{2-}$ + Cl$^-$", rotation=60, **lab)
    ax.text(*(dia(50, 100) + [0.12, 0.07]), "Ca$^{2+}$ + Mg$^{2+}$", rotation=-60, **lab)

    q = _parts(df)
    plan, by = _plan(df, by)
    ok = q["ok"].to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        for x, y in piper_xy(q, GAP):
            used = _scatter(ax, plan, np.where(ok, x, np.nan), y)
    top = dia(100, 100)[1]
    ax.set_xlim(-0.14, 2 + GAP + 0.14)
    ax.set_ylim(-0.56 if zones else -0.26, top + 0.04)
    n = len(_handles(plan, by, used))
    first = _legend(ax, plan, by, used, loc="upper left", bbox_to_anchor=(0.0, 1.0), ncol=1 if n <= 14 else 2,
                    columnspacing=0.6)
    if zones:
        if first:
            _keep(ax, first)
        patch = lambda spec: [Patch(fc=c, ec="#999999", lw=0.4, alpha=0.7, label=n) for n, c in spec]  # noqa: E731
        kw = dict(frameon=False, fontsize=8, title_fontsize=8.5)
        _keep(ax, ax.legend(handles=patch(_DIA), title="Facies (diamond)", loc="upper right",
                                bbox_to_anchor=(1.0, 1.0), **kw))
        _keep(ax, ax.legend(handles=patch(_CAT), title="Cation types", loc="lower left",
                                bbox_to_anchor=(0.03, 0.0), **kw))
        ax.legend(handles=patch(_AN), title="Anion types", loc="lower right", bbox_to_anchor=(0.93, 0.0), **kw)
    _title(ax, title)
    _left_out(ax, q)
    return ax.figure


def piper_figure(df: pd.DataFrame, title: str = "Piper diagram", figsize: tuple = (8.6, 8.2), by=None):
    """Piper trilinear diagram as a new figure."""
    _, ax = plt.subplots(figsize=figsize, layout="constrained")
    return piper(df, ax, title, by)


def durov(df: pd.DataFrame, ax=None, title: str = "Durov diagram", by: str | None = None):
    """Durov diagram: both triangles projected onto a square, with pH and TDS beside it.

    The triangles carry the same ion-type colours as the Piper diagram. Shaded bands mark pH 6.5 to 8.5
    and TDS up to 500 mg/L, the acceptable limits of BIS 10500:2012; the key at the lower right shows
    which way ion exchange and mixing with saline water move a sample."""
    from matplotlib.patches import Patch

    if ax is None:
        _, ax = plt.subplots(figsize=(8.8, 8.4), layout="constrained")
    ax.set_aspect("equal")
    ax.axis("off")
    q = _parts(df)
    tds = _tds(df).to_numpy(float)
    ph = pd.to_numeric(df["ph"], errors="coerce").to_numpy(float) if "ph" in df else np.full(len(df), np.nan)
    ok = q["ok"].to_numpy()
    plan, by = _plan(df, by)

    # Fractions along the square's sides: anions u = Cl + SO4/2, cations v = Ca + Mg/2
    def an(cl, so4):
        return cl + so4 / 2, 1 + so4 * H

    def cat(ca, mg):
        return -mg * H, ca + mg / 2

    tri = dict(ec="none", alpha=0.5, zorder=1)
    for f, spec, corners in ((an, (_AN[2], _AN[1], _AN[0]), ((1, 0), (0, 1), (0, 0))),
                             (cat, (_CAT[0], _CAT[1], _CAT[2]), ((1, 0), (0, 1), (0, 0)))):
        for c, (_n, col) in zip(corners, spec):
            others = [np.array(o, float) for o in corners if o != c]
            pts = [f(*c)] + [f(*((np.array(c, float) + o) / 2)) for o in others]
            ax.add_patch(Polygon(pts, closed=True, fc=col, **tri))
    g = dict(color="#B8BDC4", lw=0.4, zorder=2)
    tick = dict(fontsize=7, color="#333333")
    for p in (0.2, 0.4, 0.6, 0.8):
        ax.plot([p, p], [0, 1], **g)
        ax.plot([0, 1], [p, p], **g)
        for f in (an, cat):
            for m, n in (((p, 0), (p, 1 - p)), ((0, p), (1 - p, p)), ((1 - p, 0), (0, 1 - p))):
                (x1, y1_), (x2, y2_) = f(*m), f(*n)
                ax.plot([x1, x2], [y1_, y2_], **g)
        x, y = an(1 - p, p)
        ax.text(x + 0.02, y, f"{100 * p:.0f}", ha="left", va="center", **tick)            # SO4
        x, y = an(0, 1 - p)
        ax.text(x - 0.02, y, f"{100 * p:.0f}", ha="right", va="center", **tick)           # HCO3 + CO3
        x, y = cat(1 - p, p)
        ax.text(x, y + 0.02, f"{100 * p:.0f}", ha="right", va="bottom", **tick)           # Mg
        x, y = cat(0, 1 - p)
        ax.text(x, y - 0.02, f"{100 * p:.0f}", ha="right", va="top", **tick)              # Na + K
    # Side plots share the square's axes: TDS below, pH to the right.
    y0, y1, x0, x1 = -0.62, -0.08, 1.08, 1.62
    tt = tds[ok & (tds > 0)]
    tmax = _nice_max(tt.max() if len(tt) else 1000)
    ax.fill_between([0, 1], y1, y1 - min(500 / tmax, 1) * (y1 - y0), color="#DCEFE0", lw=0, zorder=0)
    ax.fill_between([x0 + (6.5 - 6) / 3 * (x1 - x0), x0 + (8.5 - 6) / 3 * (x1 - x0)], 0, 1, color="#DCEFE0", lw=0,
                    zorder=0)
    for poly in ([(0, 0), (1, 0), (1, 1), (0, 1)], [(0, 1), (0.5, 1 + H), (1, 1)], [(0, 0), (-H, 0.5), (0, 1)],
                 [(0, y0), (1, y0), (1, y1), (0, y1)], [(x0, 0), (x1, 0), (x1, 1), (x0, 1)]):
        ax.add_patch(Polygon(poly, closed=True, fc="none", ec="black", lw=1.0, zorder=4))
    lab = dict(ha="center", va="center", fontsize=9.5)
    ax.text(0.86, 1 + H / 2 + 0.05, "SO$_4^{2-}$", rotation=-60, **lab)
    ax.text(0.13, 1 + H / 2 + 0.06, "HCO$_3^-$ + CO$_3^{2-}$", rotation=60, **lab)
    ax.text(-H / 2 - 0.06, 0.87, "Mg$^{2+}$", rotation=30, **lab)
    ax.text(-H / 2 - 0.06, 0.13, "Na$^+$ + K$^+$", rotation=-30, **lab)
    ax.text(1.02, 1.045, "Cl$^-$", **{**lab, "ha": "left"})
    ax.text(-0.02, 1.045, "Ca$^{2+}$", **{**lab, "ha": "right"})
    for f in (0, 0.25, 0.5, 0.75, 1):
        ax.text(-0.02, y1 - f * (y1 - y0), f"{f * tmax:,.0f}", ha="right", va="center", **tick)
    for v in (6, 7, 8, 9):
        ax.text(x0 + (v - 6) / 3 * (x1 - x0), -0.02, v, ha="center", va="top", **tick)
    ax.text(-0.19, (y0 + y1) / 2, "TDS (mg/L)", rotation=90, **lab)
    ax.text((x0 + x1) / 2, -0.09, "pH", **lab)
    # Key of the processes, in the empty corner
    cx, cy, k = 1.17, -0.36, 0.17
    arrow = dict(arrowstyle="-|>", lw=1.1, color="#444444", shrinkA=0, shrinkB=0)
    for (dx, dy), text, ha in (((0, -1), "Ion exchange", "left"), ((0.72, 0.72), "Reverse exchange", "left"),
                               ((0.95, -0.42), "Mixing with\nsaline water", "left")):
        ax.annotate("", xy=(cx + k * dx, cy + k * dy), xytext=(cx, cy), arrowprops=arrow, zorder=4)
        ax.text(cx + k * dx + 0.025, cy + k * dy - (0.02 if dx == 0 else 0), text, ha=ha, va="center", fontsize=8)
    ax.plot([cx], [cy], "o", ms=4, color="#444444")

    with np.errstate(invalid="ignore", divide="ignore"):
        cl, so4 = (q[c].to_numpy(float) / q["anions3"].to_numpy(float) for c in ("cl", "so4"))
        ca, mg = (q[c].to_numpy(float) / q["cations"].to_numpy(float) for c in ("ca", "mg"))
    x, y = np.where(ok, cl + so4 / 2, np.nan), np.where(ok, ca + mg / 2, np.nan)
    used = _scatter(ax, plan, x, y)
    _scatter(ax, plan, x, 1 + so4 * H)
    _scatter(ax, plan, -mg * H, y)
    _scatter(ax, plan, x, np.where(tds > 0, y1 - np.minimum(tds / tmax, 1) * (y1 - y0), np.nan))
    _scatter(ax, plan, x0 + np.clip((ph - 6) / 3, 0, 1) * (x1 - x0), y)
    ax.set_xlim(-H - 0.1, 1.75)
    ax.set_ylim(y0 - 0.05, 1 + H + 0.05)
    _title(ax, title)
    n = len(_handles(plan, by, used))
    first = _legend(ax, plan, by, used, loc="upper right", ncol=1 if n <= 16 else 2, columnspacing=0.6)
    if first:
        _keep(ax, first)
    patch = [Patch(fc=c, ec="#999999", lw=0.4, alpha=0.7, label=t) for t, c in _CAT + _AN]
    _keep(ax, ax.legend(handles=patch, title="Ion types", loc="upper left", frameon=False, fontsize=8,
                        title_fontsize=8.5))
    ax.legend(handles=[Patch(fc="#DCEFE0", ec="#999999", lw=0.4, label="Within the acceptable limit")],
              loc="lower left", frameon=False, fontsize=8, bbox_to_anchor=(0.0, 0.02), handlelength=1.4)
    _left_out(ax, q)
    return ax.figure


def _nice_max(v):
    v = max(float(v), 1e-9)
    m = 10 ** math.floor(math.log10(v))
    return float(next(s * m for s in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if s * m >= v - 1e-12))


_FACIES_COLORS = {"Ca-Mg-Cl-SO4": "#E8B93E", "Ca-Mg-HCO3": "#9A6FC0", "Na-K-Cl-SO4": "#D9688C", "Na-K-HCO3": "#3F9FD0"}


def _facies_of(r) -> str:
    earth = (r["ca"] + r["mg"]) / r["cations"] if r["cations"] else 0.0
    strong = (r["cl"] + r["so4"]) / r["anions3"] if r["anions3"] else 0.0
    return ("Ca-Mg" if earth >= 0.5 else "Na-K") + ("-Cl-SO4" if strong >= 0.5 else "-HCO3")


def _stiff_xy(r):
    return [(-r["nak"], 2), (-r["ca"], 1), (-r["mg"], 0), (r["so4"], 0), (r["alk"], 1), (r["cl"], 2)]


def _stiff_poly(ax, r, lim, title, reference=None, note=""):
    ax.axvspan(-lim, 0, color="#F4F7FB", lw=0, zorder=0)
    ax.axvspan(0, lim, color="#FBF6F4", lw=0, zorder=0)
    ax.axvline(0, color="#444444", lw=0.9, zorder=2)
    ax.add_patch(Polygon(_stiff_xy(r), closed=True, facecolor=_FACIES_COLORS[_facies_of(r)], edgecolor="black", lw=0.9,
                         alpha=0.8, zorder=3))
    if reference is not None:
        ax.add_patch(Polygon(_stiff_xy(reference), closed=True, facecolor="none", edgecolor="black", lw=0.9,
                             ls=(0, (3, 2)), zorder=4))
    ax.set_yticks([2, 1, 0], ["Na$^+$ + K$^+$", "Ca$^{2+}$", "Mg$^{2+}$"], fontsize=8)
    for y, lab in ((2, "Cl$^-$"), (1, "HCO$_3^-$ + CO$_3^{2-}$"), (0, "SO$_4^{2-}$")):
        ax.text(1.015, y, lab, transform=ax.get_yaxis_transform(), fontsize=8, va="center")
    ax.set_xlim(-lim, lim)
    ax.set_ylim(-0.45, 2.45)
    ticks = [-lim, -lim / 2, 0, lim / 2, lim]
    ax.set_xticks(ticks, [f"{abs(t):g}" for t in ticks], fontsize=7)
    ax.tick_params(length=2)
    ax.grid(True, axis="x", lw=0.3, color="#D5DAE1", zorder=1)
    ax.set_title(title, fontsize=9, fontweight="bold", loc="left", pad=3)
    if note:
        ax.set_title(note, fontsize=8, loc="right", pad=3, color="#444444")


def stiff_figure(row: pd.Series, title: Optional[str] = None, max_meq: Optional[float] = None):
    """One Stiff diagram; the axis fits the sample unless ``max_meq`` is given."""
    r = _parts(pd.DataFrame([row])).iloc[0]
    lim = max_meq or _nice_max(max(r[c] for c in ("nak", "ca", "mg", "cl", "alk", "so4")))
    fig, ax = plt.subplots(figsize=(5.4, 3.0), layout="constrained")
    _stiff_poly(ax, r, lim, title or f"Stiff: {r['label']}")
    ax.set_xlabel("Cations   (meq/L)   Anions", fontsize=8.5)
    return fig


MAX_STIFF = 40


def stiff(df: pd.DataFrame, title: str = "Stiff diagrams", by: str | None = None):
    """Stiff diagrams at one common scale, two to a row: one per sample, or the median of each group.

    Each shape is filled by its hydrochemical facies; the dashed outline is the median of all samples."""
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    q = _parts(df)
    tds = _tds(df)
    plan, by = _plan(df, by if by or len(df) <= MAX_STIFF else None)
    num = [c for c in q if c not in ("ok", "label")]
    rows = []
    if by == "sample":
        for _n, i, _st in plan[:MAX_STIFF]:
            if q["ok"].iloc[i[0]]:
                t = tds.iloc[i[0]]
                rows.append((q["label"].iloc[i[0]], q.iloc[i[0]], f"TDS {t:,.0f} mg/L" if t > 0 else ""))
    else:
        for name, idx, _st in plan:
            m = q.iloc[idx]
            m = m[m["ok"]]
            if len(m):
                t = tds.loc[m.index].median()
                rows.append((name, m[num].median(), f"median of {len(m)}" + (f", TDS {t:,.0f} mg/L" if t > 0 else "")))
    if not rows:
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.text(0.5, 0.5, "No sample has all the major ions", ha="center", va="center")
        ax.set_axis_off()
        return fig
    middle = q.loc[q["ok"], num].median() if len(rows) > 1 else None
    lim = _nice_max(max(r[c] for _t, r, _n in rows for c in ("nak", "ca", "mg", "cl", "alk", "so4")))
    cols = 1 if len(rows) == 1 else 2
    n = math.ceil(len(rows) / cols)
    fig, axes = plt.subplots(n, cols, figsize=(4.7 * cols, max(1.45 * n, 2.8) + 1.0), layout="constrained", squeeze=False)
    for ax, (t, r, note) in zip(axes.ravel(), rows):
        _stiff_poly(ax, r, lim, t, middle, note)
    for ax in axes.ravel()[len(rows):]:
        ax.set_axis_off()
    seen = [f for f in _FACIES_COLORS if any(_facies_of(r) == f for _t, r, _n in rows)]
    h = [Patch(fc=_FACIES_COLORS[f], ec="black", lw=0.5, alpha=0.8, label=_sub(f)) for f in seen]
    if middle is not None:
        h.append(Line2D([], [], color="black", lw=0.9, ls=(0, (3, 2)), label="Median of all samples"))
    fig.legend(handles=h, loc="outside lower center", ncol=min(len(h), 5), frameon=False, fontsize=8.5)
    fig.suptitle(f"{title}: cations left, anions right (meq/L)", fontsize=12, fontweight="bold", color=NAVY)
    return fig


def _sub(name: str) -> str:
    """HCO3 and SO4 with their subscripts."""
    return name.replace("HCO3", "HCO$_3$").replace("SO4", "SO$_4$")


def schoeller(df: pd.DataFrame, title: str = "Schoeller diagram", by: str | None = None):
    """Schoeller (1965) semi-logarithmic diagram: a line per sample, or the median and spread of each group.

    The spread is the full range, or the 10th to 90th percentile where a group has 20 samples or more."""
    q = _parts(df)
    plan, by = _plan(df, by)
    ions = (("ca", "Ca$^{2+}$"), ("mg", "Mg$^{2+}$"), ("nak", "Na$^+$ + K$^+$"), ("cl", "Cl$^-$"),
            ("so4", "SO$_4^{2-}$"), ("alk", "HCO$_3^-$ + CO$_3^{2-}$"))
    v = q[[c for c, _ in ions]].where(q["ok"]).to_numpy(float)
    v[~(v > 0)] = np.nan
    fig, ax = plt.subplots(figsize=(9, 5.8), layout="constrained")
    x = np.arange(len(ions))
    used = np.isfinite(v).any(axis=1)
    for _name, rows, st in plan:
        m = v[[i for i in rows if used[i]]]
        if not len(m):
            continue
        if len(m) >= 3:
            lo, hi = np.nanpercentile(m, [10, 90] if len(m) >= 20 else [0, 100], axis=0)
            ax.fill_between(x, lo, hi, color=st["color"], alpha=0.13, lw=0, zorder=1)
        elif len(m) > 1:
            ax.plot(x, m.T, color=st["color"], lw=0.7, alpha=0.6, zorder=2)
        ax.plot(x, np.nanmedian(m, axis=0), color=st["color"], marker=st["marker"], mec="black", mew=0.5, ms=6, lw=1.6,
                zorder=4)
    ax.set_yscale("log")
    ax.yaxis.set_major_locator(matplotlib.ticker.LogLocator(subs=(1, 2, 5)))
    ax.yaxis.set_major_formatter(matplotlib.ticker.FormatStrFormatter("%g"))
    ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.set_xticks(x, [t for _c, t in ions], fontsize=10)
    ax.set_xlim(-0.2, len(ions) - 0.8)
    ax.set_ylabel("Concentration (meq/L)")
    ax.grid(True, lw=0.4, color="#D5DAE1")
    ax.set_axisbelow(True)
    _side_legend(ax, plan, by, used)
    _title(ax, title + ("" if by == "sample" else ": median and spread of each group"))
    return fig


# Envelope of the world's surface waters, digitised from Gibbs (1970): outer and inner curve
_GIBBS = (((0.995, 60000), (0.75, 12000), (0.45, 3200), (0.22, 1100), (0.07, 520), (0.015, 330), (0.07, 160),
           (0.22, 70), (0.42, 28), (0.62, 11), (0.82, 4.5), (0.995, 2)),
          ((0.995, 7000), (0.82, 2300), (0.68, 900), (0.57, 420), (0.525, 270), (0.56, 150), (0.63, 70), (0.73, 30),
           (0.86, 12), (0.995, 5)))


def _pair(title, plan, by, used, figsize=(9.2, 5.6), rows=1, **kw):
    """A figure of two panels to a row with the common legend above them."""
    n = len(_handles(plan, by))
    lines = math.ceil(n / 6) if by == "sample" else math.ceil(n / 3)
    fig, axes = plt.subplots(rows, 2, figsize=(figsize[0], figsize[1] + 0.2 * lines), layout="constrained",
                             squeeze=False, **kw)
    fig.suptitle(title, fontsize=12, fontweight="bold", color=NAVY)
    if n:
        fig.legend(handles=_handles(plan, by, used), loc="outside lower center", ncol=min(n, 6 if by == "sample" else 3),
                   frameon=False, fontsize=8, handletextpad=0.3, columnspacing=1.2)
    return fig, axes


def _letter(ax, k, text):
    ax.set_title(f"({'abcdefgh'[k]}) {text}", fontsize=10, pad=5)


def gibbs(df: pd.DataFrame, title: str = "Gibbs diagram", by: str | None = None):
    """Gibbs (1970) diagrams: TDS against Na/(Na + Ca) and Cl/(Cl + HCO3), by weight (mg/L)."""
    from scipy.interpolate import splev, splprep

    tds = _tds(df).to_numpy(float)
    tds = np.where(tds > 0, tds, np.nan)
    v = {i: pd.to_numeric(df[i], errors="coerce").to_numpy(float) if i in df else np.full(len(df), np.nan)
         for i in ("na", "ca", "cl", "hco3")}
    plan, by = _plan(df, by)
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = [v["na"] / (v["na"] + v["ca"]), v["cl"] / (v["cl"] + v["hco3"])]
    used = np.isfinite(tds) & (np.isfinite(ratio[0]) | np.isfinite(ratio[1]))
    fig, axes = _pair(title, plan, by, used, sharey=True)
    for k, (ax, x, lab) in enumerate(zip(axes[0], ratio, ("Na$^+$ / (Na$^+$ + Ca$^{2+}$)",
                                                          "Cl$^-$ / (Cl$^-$ + HCO$_3^-$)"))):
        for pts in _GIBBS:
            px, py = np.array(pts).T
            tck, _ = splprep([px, np.log10(py)], s=0.002, k=3)
            xs, ys = splev(np.linspace(0, 1, 200), tck)
            ax.plot(xs, 10 ** np.array(ys), "k--", lw=0.9, zorder=3)
        _scatter(ax, plan, x, tds)
        ax.set_yscale("log")
        ax.set_xlim(0, 1)
        ax.set_ylim(1, 1e5)
        ax.set_xlabel(lab + ", mg/L")
        word = dict(ha="center", va="center", fontsize=9, fontweight="bold", zorder=6, path_effects=_halo())
        ax.text(0.33, 105, "Rock weathering", **word)
        ax.text(0.62, 26000, "Evaporation", **word)
        ax.text(0.62, 3.0, "Precipitation", **word)
        for a, b in (((0.80, 5200), (0.93, 24000)), ((0.82, 9.0), (0.94, 3.4))):
            ax.annotate("", xy=b, xytext=a, arrowprops=dict(arrowstyle="-|>", lw=0.9), zorder=6)
        _letter(ax, k, ("Cations", "Anions")[k])
    axes[0, 0].set_ylabel("Total dissolved solids (mg/L)")
    return fig


def chadha(df: pd.DataFrame, title: str = "Chadha diagram", by: str | None = None):
    """Chadha (1999) diagram, with the share of samples in each field for every group."""
    from matplotlib.patches import Patch

    c = chadha_xy(df)
    plan, by = _plan(df, by)
    used = np.isfinite(c["x"].to_numpy())
    # The bars need groups: with one marker per sample, use the first grouping there is, else all together.
    d = with_year(df)
    bars, bar_by = (plan, by) if by != "sample" else _plan(d, next(iter(group_choices(d)[1:]), "all"))
    fig, axes = _pair(title, plan, by, used, figsize=(9.6, 6.0), width_ratios=(1.25, 1))
    ax = axes[0, 0]
    ax.set_aspect("equal")
    ax.set_xlim(-100, 100)
    ax.set_ylim(-100, 100)
    for (x, y), (_n, col) in zip(((0, 0), (0, -100), (-100, -100), (-100, 0)), CHADHA_FIELDS):
        ax.add_patch(plt.Rectangle((x, y), 100, 100, fc=col, ec="none", alpha=0.35, zorder=0))
    ax.axhline(0, color="black", lw=0.9, zorder=3)
    ax.axvline(0, color="black", lw=0.9, zorder=3)
    _scatter(ax, plan, c["x"], c["y"])
    for t, x, y in (("1", 91, 91), ("2", 91, -91), ("3", -91, -91), ("4", -91, 91)):
        ax.text(x, y, t, ha="center", va="center", fontsize=9, fontweight="bold", zorder=7,
                bbox=dict(boxstyle="square,pad=0.25", fc="white", ec="black", lw=0.7))
    ax.set_xticks(range(-100, 101, 50))
    ax.set_yticks(range(-100, 101, 50))
    ax.set_xlabel("(Ca$^{2+}$ + Mg$^{2+}$) - (Na$^+$ + K$^+$), % meq/L")
    ax.set_ylabel("(HCO$_3^-$ + CO$_3^{2-}$) - (Cl$^-$ + SO$_4^{2-}$), % meq/L")
    _letter(ax, 0, "Position of the samples")
    ax = axes[0, 1]
    _share_bars(ax, bars, bar_by, c["field"].to_numpy() - 1, [n for n, _ in CHADHA_FIELDS],
                [col for _, col in CHADHA_FIELDS])
    ax.legend(handles=[Patch(fc=col, ec="#888888", lw=0.4, label=f"{k} {n}".replace("HCO3", "HCO$_3$"))
                       for k, (n, col) in enumerate(CHADHA_FIELDS, 1)], loc="upper center",
              bbox_to_anchor=(0.45, -0.13), frameon=False, fontsize=8)
    _letter(ax, 1, "Share of samples in each field")
    return fig


def _share_bars(ax, plan, by, cls, names, colors):
    """Stacked bars: the share of each class (0, 1, 2 ...; negative = none) in every group."""
    labels, n = [], 0
    cls = np.asarray(cls)
    for name, rows, _st in plan:
        v = cls[rows]
        v = v[v >= 0]
        if not len(v):
            continue
        left = 0.0
        for k in range(len(names)):
            w = 100 * (v == k).mean()
            if w:
                ax.barh(n, w, left=left, height=0.7, color=colors[k], ec="white", lw=0.5)
                if w >= 9:
                    ax.text(left + w / 2, n, f"{w:.0f}", ha="center", va="center", fontsize=8)
            left += w
        labels.append(f"{name or 'All samples'}\n(n = {len(v)})")
        n += 1
    ax.set_yticks(range(n), labels, fontsize=8)
    ax.set_ylim(n - 0.4, -0.6)
    ax.set_xlim(0, 100)
    ax.set_xlabel("Share of samples (%)")


def ion_ratios(df: pd.DataFrame, title: str = "Ion ratios and exchange", by: str | None = None):
    """Four bivariate plots that separate weathering, evaporation and ion exchange (meq/L)."""
    q, ix = _parts(df), indices(df)
    ok = q["ok"].to_numpy()
    m = {c: np.where(ok, q[c].to_numpy(float), np.nan) for c in ("ca", "mg", "na", "nak", "alk", "cl", "so4")}
    plan, by = _plan(df, by)
    fig, axes = _pair(title, plan, by, ok, figsize=(9.2, 8.6), rows=2)
    halo = _halo()

    def loglog(ax, x, y, note):
        pos = np.concatenate([x[x > 0], y[y > 0]]) if len(x) else np.array([1.0])
        pos = pos[np.isfinite(pos)] if np.isfinite(pos).any() else np.array([1.0])
        lo, hi = pos.min() / 1.8, pos.max() * 1.8
        ax.plot([lo, hi], [lo, hi], "k--", lw=0.8, zorder=2)
        _scatter(ax, plan, np.where(x > 0, x, np.nan), np.where(y > 0, y, np.nan))
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlim(lo, hi)
        ax.set_ylim(lo, hi)
        for axis in (ax.xaxis, ax.yaxis):
            axis.set_major_locator(matplotlib.ticker.LogLocator(subs=(1, 2, 5)))
            axis.set_major_formatter(matplotlib.ticker.FormatStrFormatter("%g"))
            axis.set_minor_formatter(matplotlib.ticker.NullFormatter())
        ax.text(0.97, 0.04, note, transform=ax.transAxes, ha="right", fontsize=8, path_effects=halo, zorder=6)

    ax = axes[0, 0]
    loglog(ax, m["cl"], m["na"], "line 1:1, halite dissolution")
    ax.set_xlabel("Cl$^-$ (meq/L)")
    ax.set_ylabel("Na$^+$ (meq/L)")
    _letter(ax, 0, "Na$^+$ against Cl$^-$")
    ax = axes[0, 1]
    loglog(ax, m["alk"] + m["so4"], m["ca"] + m["mg"], "line 1:1, carbonate and gypsum dissolution")
    ax.set_xlabel("HCO$_3^-$ + CO$_3^{2-}$ + SO$_4^{2-}$ (meq/L)")
    ax.set_ylabel("Ca$^{2+}$ + Mg$^{2+}$ (meq/L)")
    _letter(ax, 1, "Carbonate and silicate weathering")
    ax = axes[1, 0]
    x, y = m["nak"] - m["cl"], m["ca"] + m["mg"] - m["alk"] - m["so4"]
    f = np.isfinite(x) & np.isfinite(y)
    note = ""
    if f.sum() >= 5 and np.ptp(x[f]) > 0:
        slope, cut = np.polyfit(x[f], y[f], 1)
        r2 = np.corrcoef(x[f], y[f])[0, 1] ** 2
        xs = np.array([x[f].min(), x[f].max()])
        ax.plot(xs, cut + slope * xs, color="#C0392B", lw=1, zorder=3)
        note = f"\nfitted slope {slope:.2f}, R$^2$ = {r2:.2f}"
    _scatter(ax, plan, x, y)
    ax.autoscale_view()
    xl, yl = ax.get_xlim(), ax.get_ylim()
    ax.plot(xl, [-xl[0], -xl[1]], "k--", lw=0.8, zorder=2)
    ax.set_xlim(xl)
    ax.set_ylim(yl[0] - 0.22 * (yl[1] - yl[0]), yl[1])
    ax.text(0.03, 0.04, "dashed line: slope -1, cation exchange" + note, transform=ax.transAxes, fontsize=8,
            path_effects=halo, zorder=6)
    ax.set_xlabel("Na$^+$ + K$^+$ - Cl$^-$ (meq/L)")
    ax.set_ylabel("Ca$^{2+}$ + Mg$^{2+}$ - HCO$_3^-$ - CO$_3^{2-}$ - SO$_4^{2-}$ (meq/L)")
    _letter(ax, 2, "Cation exchange")
    ax = axes[1, 1]
    a, b = ix["cai_1"].to_numpy(float), ix["cai_2"].to_numpy(float)
    _scatter(ax, plan, a, b)
    ax.axhline(0, color="black", lw=0.7, zorder=2)
    ax.axvline(0, color="black", lw=0.7, zorder=2)
    f = np.isfinite(a) & np.isfinite(b)
    if f.any():
        # The tails (Cl near zero) would squeeze everything else: show the 1st to 99th percentile.
        for v, lim in ((a[f], ax.set_xlim), (b[f], ax.set_ylim)):
            lo, hi = np.percentile(v, [1, 99]) if f.sum() > 50 else (v.min(), v.max())
            lo, hi = min(lo, 0), max(hi, 0)
            pad = 0.12 * (hi - lo) or 0.1
            lim(lo - pad, hi + (0.3 if lim == ax.set_ylim else 0.12) * ((hi - lo) or 0.1))
        rev = 100 * ((a[f] > 0) & (b[f] > 0)).mean()
        base = 100 * ((a[f] < 0) & (b[f] < 0)).mean()
        ax.text(0.03, 0.96, f"above zero, reverse exchange: {rev:.0f} % of samples\n"
                f"below zero, base exchange: {base:.0f} % of samples", transform=ax.transAxes, va="top", fontsize=8,
                path_effects=halo, zorder=6)
    ax.set_xlabel("CAI-1")
    ax.set_ylabel("CAI-2")
    _letter(ax, 3, "Chloro-alkaline indices")
    for ax in axes.flat:
        ax.grid(True, lw=0.3, color="#E1E5EA")
        ax.set_axisbelow(True)
    return fig


def _needs_ec(ax, title):
    ax.text(0.5, 0.5, "This diagram needs EC (µS/cm) for the samples", ha="center", va="center",
            transform=ax.transAxes)
    ax.set_axis_off()
    _title(ax, title)
    return ax.figure


def ussl(df: pd.DataFrame, ax=None, title: str = "USSL salinity and sodium hazard", by: str | None = None):
    """US Salinity Laboratory diagram (Richards 1954): SAR against EC, classes C1-C4 and S1-S4."""
    from matplotlib.patches import Patch

    if ax is None:
        _, ax = plt.subplots(figsize=(8.6, 6.6), layout="constrained")
    ec, sar = _ec(df).to_numpy(float), indices(df)["sar"].to_numpy(float)
    if not np.isfinite(ec).any():
        return _needs_ec(ax, title)
    top = max(32.0, _nice_max(np.nanmax(sar) * 1.1) if np.isfinite(sar).any() else 32.0)
    right = max(5000.0, _nice_max(np.nanmax(ec) * 1.1))
    bounds = (100, 250, 750, 2250, right)
    cols = ("#DBEAF7", "#9EC5E6", "#5C95C7")
    lines = [lambda x: np.zeros_like(x)] + [lambda x, a=a, b=b: np.maximum(a - b * np.log10(x), 0)
                                           for a, b in USSL_LINES] + [lambda x: np.full_like(x, top)]
    for c in range(4):
        x = np.logspace(math.log10(bounds[c]), math.log10(bounds[c + 1]), 40)
        for s in range(4):
            shade = 0 if c <= 1 and s <= 1 else (2 if c == 3 or s == 3 else 1)
            ax.fill_between(x, lines[s](x), lines[s + 1](x), color=cols[shade], lw=0, zorder=0)
    x = np.logspace(2, math.log10(right), 200)
    for f in lines[1:4]:
        ax.plot(x, f(x), color="black", lw=0.7, zorder=2)
    for v in bounds[1:4]:
        ax.axvline(v, color="black", lw=0.7, zorder=2)
    plan, by = _plan(df, by)
    used = _scatter(ax, plan, np.where(ec > 0, np.maximum(ec, 100), np.nan), sar)
    ax.set_xscale("log")
    ax.set_xlim(100, right)
    ax.set_xticks(bounds, [f"{v:g}" for v in bounds])
    ax.minorticks_off()
    ax.set_ylim(0, top)
    ax.set_xlabel("Salinity hazard: EC (µS/cm at 25 °C)")
    ax.set_ylabel("Sodium hazard: SAR")
    # Class names stand outside the frame, clear of the samples
    for c, s in enumerate(("C1\nLow", "C2\nMedium", "C3\nHigh", "C4\nVery high")):
        ax.text(math.sqrt(bounds[c] * bounds[c + 1]), 1.01, s, transform=ax.get_xaxis_transform(), ha="center",
                va="bottom", fontsize=8.5)
    ends = [float(f(np.array([right]))[0]) for f in lines]
    for s, t in enumerate(("S1", "S2", "S3", "S4")):
        ax.text(1.012, (ends[s] + ends[s + 1]) / 2 if s < 3 else (ends[3] + top) / 2, t,
                transform=ax.get_yaxis_transform(), va="center", fontsize=8.5)
    leg = ax.legend(handles=[Patch(fc=c, ec="black", lw=0.4, label=t) for c, t in
                             zip(cols, ("Suitable", "Doubtful", "Unsuitable"))], title="For irrigation",
                    loc="upper left", bbox_to_anchor=(1.06, 1.0), frameon=False, fontsize=8, title_fontsize=8.5)
    _keep(ax, leg)
    n = len(_handles(plan, by, used))
    _legend(ax, plan, by, used, loc="upper left", bbox_to_anchor=(1.06, 0.84), ncol=1 if n <= 24 else 2)
    if title:
        ax.set_title(title, fontsize=12, fontweight="bold", color=NAVY, loc="left", pad=32)
    return ax.figure


def wilcox(df: pd.DataFrame, ax=None, title: str = "Wilcox irrigation classes", by: str | None = None):
    """Wilcox (1955) diagram: % Na against EC with its five zones."""
    from matplotlib.patches import Patch

    if ax is None:
        _, ax = plt.subplots(figsize=(8.6, 6.4), layout="constrained")
    ec, na = _ec(df).to_numpy(float), indices(df)["na_pct"].to_numpy(float)
    if not np.isfinite(ec).any():
        return _needs_ec(ax, title)
    right = max(5000.0, _nice_max(np.nanmax(ec) * 1.05))
    for _n, col, pts in WILCOX_ZONES:
        pts = [(right if x == 5000 else x, y) for x, y in pts]
        ax.add_patch(Polygon(pts, closed=True, fc=col, ec="black", lw=0.7, alpha=0.75, zorder=0))
    plan, by = _plan(df, by)
    used = _scatter(ax, plan, ec, na)
    ax.set_xlim(0, right)
    ax.set_ylim(0, 100)
    ax.set_xlabel("EC (µS/cm at 25 °C)")
    ax.set_ylabel("Na (%)")
    leg = ax.legend(handles=[Patch(fc=c, ec="black", lw=0.4, alpha=0.75, label=n) for n, c, _p in WILCOX_ZONES],
                    title="Zone", loc="upper left", bbox_to_anchor=(1.01, 1.0), frameon=False, fontsize=8,
                    title_fontsize=8.5)
    _keep(ax, leg)
    _side_legend(ax, plan, by, used, 0.76)
    _title(ax, title)
    return ax.figure


def save_piper(project, path: Path | str) -> Path:
    """Save the Piper diagram of all the project's water samples."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not len(project.water_quality):
        raise ValueError("Project has no water quality data")
    with publication_style():
        fig = piper_figure(project.water_quality, title=f"Piper diagram: {project.name}")
        fig.savefig(out, dpi=700)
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
