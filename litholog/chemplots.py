"""Water-quality figures beyond the classic diagrams, and one entry point for all of them.

``draw(name, df, ...)`` makes any figure of ``DIAGRAMS``: the Studio's Chemistry tab, the command line
and the web page all use it. Quality indices, limits and health risk come from ``quality``, saturation
indices from ``speciation``.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import hydrochem as hc
from . import quality as wq
from .hydrochem import NAVY, _handles, _letter, _pair, _plan, _share_bars, plt

LABELS = {"ph": "pH", "ec": "EC (µS/cm)", "tds": "TDS (mg/L)", "hardness": "Hardness as CaCO$_3$ (mg/L)",
          "ca": "Ca$^{2+}$ (mg/L)", "mg": "Mg$^{2+}$ (mg/L)", "na": "Na$^+$ (mg/L)", "k": "K$^+$ (mg/L)",
          "hco3": "HCO$_3^-$ (mg/L)", "cl": "Cl$^-$ (mg/L)", "so4": "SO$_4^{2-}$ (mg/L)",
          "no3": "NO$_3^-$ (mg/L)", "f": "F$^-$ (mg/L)", "ewqi": "EWQI", "iwqi": "IWQI", "sar": "SAR"}
SHORT = {"hardness": "Hardness", "ph": "pH", "tds": "TDS", "hco3": "HCO$_3$", "so4": "SO$_4$", "no3": "NO$_3$"}


MAP_HEADINGS = {"stiff": "Stiff diagrams of the wells"}


def _message(text, title=""):
    fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
    ax.text(0.5, 0.5, text, ha="center", va="center", wrap=True, fontsize=10)
    ax.set_axis_off()
    hc._title(ax, title)
    return fig


def _group_plan(df, by):
    """A grouping for box plots and bars, where one box per sample makes no sense."""
    d = hc.with_year(df)
    if by in (None, "sample"):
        by = next(iter(hc.group_choices(d)[1:]), "all")
    return _plan(d, by)


def _boxes(ax, plan, values, width=0.6, offset=0.0, step=1.0):
    """One box per group on ``ax``; fewer than five values are drawn as points instead."""
    v = np.asarray(values, float)
    for k, (_name, rows, st) in enumerate(plan):
        x = v[rows]
        x = x[np.isfinite(x)]
        pos = offset + k * step
        if len(x) >= 5:
            b = ax.boxplot([x], positions=[pos], widths=width, patch_artist=True, manage_ticks=False,
                           flierprops=dict(marker="o", ms=2.5, mfc="#777777", mec="none", alpha=0.6),
                           medianprops=dict(color="black", lw=1.0), whiskerprops=dict(lw=0.7), capprops=dict(lw=0.7))
            b["boxes"][0].set(facecolor=st["color"], alpha=0.75, linewidth=0.7)
        elif len(x):
            ax.scatter(np.full(len(x), pos), x, s=22, color=st["color"], marker=st["marker"], edgecolors="black",
                       linewidths=0.4, zorder=4)


def _group_ticks(ax, plan):
    """Group names under a box plot, wrapped, and turned when there are many."""
    import textwrap

    n = len(plan)
    names = ["\n".join(textwrap.wrap(str(g), 12 if n > 3 else 22)) or "All" for g, *_ in plan]
    kw = dict(rotation=35, ha="right", rotation_mode="anchor") if n > 6 else {}
    ax.set_xticks(range(n), names, fontsize=8 if n <= 4 else 7, **kw)


def box_limits(df: pd.DataFrame, title: str = "Concentrations against drinking-water limits", by=None):
    """Spread of every measured parameter by group, on a log scale, with the BIS and WHO limits."""
    from matplotlib.lines import Line2D

    v = wq.parameters(df)
    show = [p for p in ("tds", "hardness", "ca", "mg", "na", "cl", "so4", "hco3", "no3", "f") if v[p].notna().any()]
    if not show:
        return _message("No concentrations to show", title)
    plan, by = _group_plan(df, by)
    rows = math.ceil(len(show) / 2)
    fig, axes = plt.subplots(rows, 2, figsize=(9.2, 2.1 * rows + 1.5), layout="constrained", squeeze=False)
    for k, p in enumerate(show):
        ax = axes.flat[k]
        acc, perm, _src = wq.LIMITS[p]
        x = v[p].where(v[p] > 0)
        _boxes(ax, plan, x)
        ax.axhline(acc, color="#1F6FB2", lw=1, ls="--", zorder=1)
        if perm != acc:
            ax.axhline(perm, color="#C0392B", lw=1, ls="-.", zorder=1)
        ax.set_yscale("log")
        lo, hi = min(x.min(), acc), max(x.max(), perm)
        ax.set_ylim(lo / 1.6, hi * 1.6)
        ax.yaxis.set_major_locator(hc.matplotlib.ticker.LogLocator(subs=(1, 2, 5) if hi / lo < 30 else (1,)))
        ax.yaxis.set_major_formatter(hc.matplotlib.ticker.FormatStrFormatter("%g"))
        ax.yaxis.set_minor_formatter(hc.matplotlib.ticker.NullFormatter())
        ax.set_ylabel(f"({'abcdefghij'[k]}) {LABELS[p]}", fontsize=9)
        ax.set_xlim(-0.6, len(plan) - 0.4)
        last = k >= len(show) - 2
        if last:
            _group_ticks(ax, plan)
        else:
            ax.set_xticks(range(len(plan)), [])
        ax.grid(True, axis="y", lw=0.3, color="#E1E5EA")
        ax.set_axisbelow(True)
    for ax in axes.flat[len(show):]:
        ax.set_axis_off()
    fig.legend(handles=[Line2D([], [], color="#1F6FB2", ls="--", lw=1, label="Acceptable limit"),
                        Line2D([], [], color="#C0392B", ls="-.", lw=1, label="Permissible limit (BIS 10500:2012; Na: WHO)")],
               loc="outside lower center", ncol=2, frameon=False, fontsize=8.5)
    fig.suptitle(title, fontsize=12, fontweight="bold", color=NAVY)
    return fig


def _index_figure(df, by, value, edges, names, colors, title, xlabel, right=None, note=""):
    """Left: the index per sample (up to 40) or class shares by group. Right: ``right(ax)`` or the shares."""
    from matplotlib.colors import to_rgb
    from matplotlib.patches import Patch

    v = np.asarray(value, float)
    cls = np.where(np.isfinite(v), np.searchsorted(edges, v, side="right"), -1)
    good = np.flatnonzero(np.isfinite(v))
    plan, by = _group_plan(df, by)
    per_sample = len(good) <= 40
    h = min(max(4.6, 0.24 * len(good) + 2.0), 11) if per_sample else 5.6
    fig, axes = plt.subplots(1, 2, figsize=(9.4, h), layout="constrained")
    ax = axes[0]
    if per_sample:
        labels = hc._parts(df)["label"].to_numpy()
        order = good[np.argsort(v[good])]
        ax.barh(range(len(order)), v[order], color=[colors[c] for c in cls[order]], ec="black", lw=0.4, height=0.72)
        ax.set_yticks(range(len(order)), labels[order], fontsize=8)
        ax.set_ylim(-0.7, len(order) - 0.3)
        top = max(v[good].max() * 1.12, edges[0] * 1.05)
        for i, j in enumerate(order):
            dark = sum(w * c for w, c in zip((0.3, 0.59, 0.11), to_rgb(colors[cls[j]]))) < 0.5
            ax.text(v[j] - top * 0.01, i, f"{v[j]:.0f}", va="center", ha="right", fontsize=7.5,
                    color="white" if dark else "black")
        for e in edges:
            if e < top:
                ax.axvline(e, color="#666666", lw=0.7, ls=":", zorder=0)
        ax.set_xlim(0, top)
        _letter(ax, 0, "Samples")
    else:
        bins = np.linspace(v[good].min(), np.percentile(v[good], 99.5), 31)
        for c in range(len(names)):
            x = v[cls == c]
            if len(x):
                ax.hist(np.minimum(x, bins[-1]), bins=bins, color=colors[c], ec="black", lw=0.3)
        ax.set_ylabel("Number of samples")
        _letter(ax, 0, f"All {len(good)} samples")
    ax.set_xlabel(xlabel)
    if right:
        right(axes[1])
    else:
        _share_bars(axes[1], plan, by, cls, names, colors)
        _letter(axes[1], 1, "Share of samples in each class")
    used = [c for c in range(len(names)) if (cls == c).any()]
    lim = [f"below {edges[0]}"] + [f"{a} to {b}" for a, b in zip(edges, edges[1:])] + [f"above {edges[-1]}"]
    fig.legend(handles=[Patch(fc=colors[c], ec="black", lw=0.4, label=f"{names[c]} ({lim[c]})") for c in used],
               loc="outside lower center", ncol=min(3, len(used)), frameon=False, fontsize=8.5)
    fig.suptitle(title + note, fontsize=12, fontweight="bold", color=NAVY)
    return fig


def ewqi_figure(df: pd.DataFrame, title: str = "Drinking water: entropy-weighted quality index (EWQI)", by=None):
    """EWQI of the samples beside the entropy weights, or the class shares of each group."""
    v, w = wq.ewqi(df)
    if not v.notna().any():
        return _message(f"The EWQI needs at least {wq.MIN_SAMPLES} samples with the same parameters measured", title)

    def weights(ax):
        t = w.sort_values("weight")
        ax.barh(range(len(t)), 100 * t["weight"], color="#5C95C7", ec="black", lw=0.4, height=0.7)
        ax.set_yticks(range(len(t)), [SHORT.get(p, p.capitalize()) for p in t["parameter"]], fontsize=8.5)
        for i, x in enumerate(100 * t["weight"]):
            ax.text(x + 0.3, i, f"{x:.1f}", va="center", fontsize=8)
        ax.set_xlim(0, 100 * t["weight"].max() * 1.15)
        ax.set_xlabel("Weight (%)")
        _letter(ax, 1, "Entropy weights of this data set")

    return _index_figure(df, by, v, wq.EWQI_EDGES, wq.EWQI_NAMES, wq.CLASS_COLORS, title, "EWQI",
                         weights if by in (None, "sample") else None)


def iwqi_figure(df: pd.DataFrame, title: str = "Irrigation water quality index (IWQI)", by=None):
    """IWQI of Meireles et al. (2010) per sample, and the class shares of each group."""
    v = wq.iwqi(df)
    if not v.notna().any():
        return _message("The IWQI needs EC and the major ions", title)
    return _index_figure(df, by, v, wq.IWQI_EDGES, wq.IWQI_NAMES, wq.CLASS_COLORS[::-1], title, "IWQI")


def saturation_figure(df: pd.DataFrame, title: str = "Mineral saturation", by=None):
    """Saturation indices of calcite, dolomite, gypsum and fluorite by group, and fluoride against fluorite."""
    from .speciation import MINERALS, saturation_indices

    si = saturation_indices(df)
    have = [m for m in MINERALS if si[m].notna().any()]
    if not have:
        return _message("Saturation indices need pH and the major ions", title)
    plan, by_ = _plan(df, by)
    groups, _g = _group_plan(df, by)
    used = si[have[0]].notna().to_numpy()
    fig, axes = _pair(title, plan, by_, used, figsize=(9.4, 5.6), width_ratios=(1.15, 1))
    ax = axes[0, 0]
    n = len(groups)
    step = 0.8 / n
    ax.axhspan(-0.3, 0.3, color="#E9EDF2", zorder=0)
    ax.axhline(0, color="black", lw=0.8, zorder=1)
    if by_ == "sample":                      # the same marker in both panels, side by side
        shift = np.linspace(-0.32, 0.32, len(df)) if len(df) > 1 else [0.0]
        for m, name in enumerate(have):
            hc._scatter(ax, plan, m + np.asarray(shift), si[name])
            if m:
                ax.axvline(m - 0.5, color="#C9CED6", lw=0.6)
    else:
        for m, name in enumerate(have):
            _boxes(ax, groups, si[name], width=step * 0.85, offset=m - 0.4 + step / 2, step=step)
    ax.set_xticks(range(len(have)), [MINERALS[m] for m in have])
    ax.set_xlim(-0.55, len(have) - 0.45)
    lo, hi = ax.get_ylim()
    ax.set_ylim(min(lo, -0.6), max(hi, 0.6) + 0.12 * (hi - lo))
    ax.text(0.02, 0.98, "above the grey band: tends to precipitate; below: tends to dissolve", fontsize=8,
            transform=ax.transAxes, va="top")
    ax.set_ylabel("Saturation index, SI")
    _letter(ax, 0, "Minerals" + ("" if n == 1 or by_ == "sample" else f", by {str(_g).replace('_id', '').replace('_', ' ')}"))
    ax = axes[0, 1]
    if "si_fluorite" in have:
        f = pd.to_numeric(df["f"], errors="coerce").to_numpy(float)
        hc._scatter(ax, plan, si["si_fluorite"], np.where(f > 0, f, np.nan))
        ax.axhline(1.5, color="#C0392B", lw=1, ls="-.")
        ax.axvline(0, color="black", lw=0.8)
        ax.set_yscale("log")
        ax.set_ylim(np.nanmin(np.where(f > 0, f, np.nan)) / 1.6, max(np.nanmax(f), 1.5) * 1.8)
        ax.yaxis.set_major_locator(hc.matplotlib.ticker.LogLocator(subs=(1, 2, 5)))
        ax.yaxis.set_major_formatter(hc.matplotlib.ticker.FormatStrFormatter("%g"))
        ax.yaxis.set_minor_formatter(hc.matplotlib.ticker.NullFormatter())
        lo, hi = ax.get_xlim()
        ax.set_xlim(lo, max(hi, 0.3))
        ax.text(0.02, 1.5 * 1.04, "BIS 1.5 mg/L", color="#C0392B", fontsize=8, va="bottom",
                transform=ax.get_yaxis_transform())
        ax.set_xlabel("SI, fluorite")
        ax.set_ylabel("F$^-$ (mg/L)")
        _letter(ax, 1, "Fluoride and fluorite")
    else:
        hc._scatter(ax, plan, si["si_calcite"], si["si_dolomite"])
        ax.axhline(0, color="black", lw=0.8)
        ax.axvline(0, color="black", lw=0.8)
        ax.set_xlabel("SI, calcite")
        ax.set_ylabel("SI, dolomite")
        _letter(ax, 1, "Calcite and dolomite")
    ax.grid(True, lw=0.3, color="#E1E5EA")
    ax.set_axisbelow(True)
    return fig


def health_figure(df: pd.DataFrame, title: str = "Health risk from drinking the water", by=None):
    """Hazard quotients of fluoride and nitrate for children, women and men, and a Monte Carlo run."""
    from matplotlib.patches import Patch

    hq = wq.hazard_quotients(df)
    ions = [i for i in ("f", "no3") if f"hq_{i}_children" in hq]
    if not ions:
        return _message("Health risk needs fluoride or nitrate in the table", title)
    name = {"f": "Fluoride", "no3": "Nitrate"}
    colors = {"Children": "#E08214", "Women": "#762A83", "Men": "#2166AC"}
    fig, axes = plt.subplots(len(ions), 2, figsize=(9.4, 4.4 * len(ions) + 0.6), layout="constrained", squeeze=False)
    groups, by = _group_plan(df, by)
    for r, ion in enumerate(ions):
        ax = axes[r, 0]
        n = len(groups)
        for k, rec in enumerate(wq.RECEPTORS):
            v = hq[f"hq_{ion}_{rec.lower()}"].to_numpy(float)
            fake = [(g, rows, {**st, "color": colors[rec]}) for g, rows, st in groups]
            _boxes(ax, fake, np.where(v > 0, v, np.nan), width=0.24, offset=(k - 1) * 0.28)
        ax.axhline(1, color="#C0392B", lw=1, ls="--")
        ax.set_yscale("log")
        lo, hi = ax.get_ylim()
        ax.set_ylim(lo, max(hi, 1.6))
        ax.yaxis.set_major_locator(hc.matplotlib.ticker.LogLocator(subs=(1, 2, 5)))
        ax.yaxis.set_major_formatter(hc.matplotlib.ticker.FormatStrFormatter("%g"))
        ax.yaxis.set_minor_formatter(hc.matplotlib.ticker.NullFormatter())
        ax.set_xlim(-0.6, n - 0.4)
        _group_ticks(ax, groups)
        ax.set_ylabel("Hazard quotient, HQ")
        ax.grid(True, axis="y", lw=0.3, color="#E1E5EA")
        ax.set_axisbelow(True)
        _letter(ax, 2 * r, f"{name[ion]}: samples")
        ax = axes[r, 1]
        for rec, v in wq.monte_carlo_hq(df, ion).items():
            x = np.sort(v[v > 0])
            ax.plot(x, 100 * (1 - np.arange(1, len(x) + 1) / len(v)), color=colors[rec], lw=1.6,
                    label=f"{rec}: {100 * (v > 1).mean():.0f} % above HQ 1")
        ax.axvline(1, color="#C0392B", lw=1, ls="--")
        ax.set_xscale("log")
        ax.xaxis.set_major_locator(hc.matplotlib.ticker.LogLocator(subs=(1, 2, 5)))
        ax.xaxis.set_major_formatter(hc.matplotlib.ticker.FormatStrFormatter("%g"))
        ax.xaxis.set_minor_formatter(hc.matplotlib.ticker.NullFormatter())
        ax.set_ylim(0, 105)
        ax.set_yticks(range(0, 101, 20))
        ax.set_xlabel("Hazard quotient, HQ")
        ax.set_ylabel("Chance of a higher HQ (%)")
        ax.legend(fontsize=8, loc="lower left", facecolor="white", edgecolor="none", framealpha=0.9)
        ax.grid(True, lw=0.3, color="#E1E5EA")
        _letter(ax, 2 * r + 1, f"{name[ion]}: Monte Carlo, 10 000 runs")
    fig.legend(handles=[Patch(fc=c, ec="black", lw=0.4, alpha=0.75, label=r) for r, c in colors.items()]
               + [hc.matplotlib.lines.Line2D([], [], color="#C0392B", ls="--", lw=1, label="HQ = 1, level of concern")],
               loc="outside lower center", ncol=4, frameon=False, fontsize=8.5)
    fig.suptitle(title, fontsize=12, fontweight="bold", color=NAVY)
    return fig


# Parameters that can be mapped: class limits, class names, colours
def _map_classes(p):
    if p == "ewqi":
        return wq.EWQI_EDGES, wq.EWQI_NAMES, wq.CLASS_COLORS
    if p == "iwqi":
        return wq.IWQI_EDGES, wq.IWQI_NAMES, wq.CLASS_COLORS[::-1]
    acc, perm, _s = wq.LIMITS[p]
    if acc == perm:
        return (acc,), ("Within the limit", "Above the limit"), (wq.CLASS_COLORS[0], wq.CLASS_COLORS[4])
    return (acc, perm), ("Within the acceptable limit", "Between acceptable and permissible",
                         "Above the permissible limit"), (wq.CLASS_COLORS[0], wq.CLASS_COLORS[2], wq.CLASS_COLORS[4])


MAP_PARAMETERS = ("ewqi", "iwqi", "f", "no3", "tds", "hardness", "cl", "so4", "na", "ca", "mg", "ec", "hco3", "k")


def mappable(df: pd.DataFrame) -> list[str]:
    """Parameters of ``df`` that ``quality_map`` can show."""
    v = _map_values(df)
    return [p for p in MAP_PARAMETERS if v[p].notna().sum() >= 1] + (["stiff"] if hc._parts(df)["ok"].any() else [])


def _map_values(df):
    v = wq.parameters(df)
    v["ewqi"], v["iwqi"] = wq.ewqi(df)[0], wq.iwqi(df)
    return v


def quality_map(project, df: pd.DataFrame, parameter: str = "ewqi", title: str = "", reach: float | None = None,
                boundary=None, labels: bool | None = None):
    """Wells coloured by class over a kriged surface that stops ``reach`` metres from the nearest well.

    The surface is a guide only: its leave-one-out R2 is printed on the map, and a value near or below
    zero means that the wells do not predict each other and the colours between them mean little. Several
    samples of one well are drawn as their median."""
    from matplotlib.colors import BoundaryNorm, ListedColormap
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from scipy.spatial import cKDTree

    from .grid import interpolate, leave_one_out, make_axes

    if parameter == "stiff":
        return stiff_map(project, df, title, boundary)
    if parameter not in MAP_PARAMETERS:
        raise ValueError(f"'{parameter}' cannot be mapped (choose from {', '.join(MAP_PARAMETERS)})")
    v = _map_values(df)[parameter]
    xy, wells = _wells(project, df)
    med = v.groupby(wells).median().dropna()
    med = med[med.index.isin(xy.index)]
    if med.empty:
        raise ValueError("None of the samples belongs to a borehole of this project")
    px, py, pv = xy.loc[med.index, "x"].to_numpy(float), xy.loc[med.index, "y"].to_numpy(float), med.to_numpy(float)
    edges, names, colors = _map_classes(parameter)
    cls = np.searchsorted(edges, pv, side="right")
    fig, ax = plt.subplots(figsize=(8.6, 6.8), layout="constrained")
    bx = np.r_[px, boundary.bbox[0], boundary.bbox[1]] if boundary is not None else px
    by = np.r_[py, boundary.bbox[2], boundary.bbox[3]] if boundary is not None else py
    gx, gy, cell = make_axes(bx, by, margin=0.12)
    note, surface = "", False
    if len(pv) >= 5 and np.ptp(pv) > 0:
        z = interpolate(px, py, pv, gx, gy, "kriging")
        X, Y = np.meshgrid(gx, gy)
        tree = cKDTree(np.c_[px, py])
        if reach is None:
            reach = 1.5 * float(np.median(tree.query(np.c_[px, py], k=2)[0][:, 1]))
        z = np.where(tree.query(np.c_[X.ravel(), Y.ravel()])[0].reshape(X.shape) <= reach, z, np.nan)
        if boundary is not None:
            z = np.where(boundary.mask(gx, gy), z, np.nan)
        lim = [-1e30, *edges, 1e30]
        ax.pcolormesh(gx, gy, np.ma.masked_invalid(z), cmap=ListedColormap(colors), norm=BoundaryNorm(lim, len(colors)),
                      alpha=0.38, shading="nearest", zorder=1, rasterized=True)
        r2 = leave_one_out(px, py, pv, "kriging")[1]
        far = f"{reach / 1000:.3g} km" if reach >= 1000 else f"{reach:.0f} m"
        note = f"Kriged background within {far} of a well, a guide only: leave-one-out R$^2$ = {r2:.2f}"
        surface = True
    _rings(ax, boundary)
    for c in range(len(names)):
        ax.scatter(px[cls == c], py[cls == c], s=52 if len(pv) <= 60 else 18, color=colors[c], edgecolors="black",
                   linewidths=0.6, zorder=5)
    if labels or (labels is None and len(pv) <= 40):
        off = 0.012 * (gx[-1] - gx[0])
        for b, x, y, val in zip(med.index, px, py, pv):
            ax.text(x + off, y, f"{b}\n{val:.3g}", fontsize=7.5, va="center", zorder=6, path_effects=hc._halo())
    _map_frame(ax, gx, gy)
    lim = ([f"below {edges[0]:g}"] + [f"{a:g} to {b:g}" for a, b in zip(edges, edges[1:])] + [f"above {edges[-1]:g}"])
    h = [Line2D([], [], ls="", marker="o", mfc=colors[c], mec="black", mew=0.5, ms=6.5,
                label=f"{names[c]} ({lim[c]}), {int((cls == c).sum())} wells") for c in range(len(names)) if (cls == c).any()]
    if surface:
        h.append(Patch(fc="#BBBBBB", alpha=0.5, label=note))
    fig.legend(handles=h, loc="outside lower center", ncol=1 if len(h) <= 3 else 2, frameon=False, fontsize=8.5)
    hc._title(ax, title or f"{LABELS[parameter]} of the wells")
    return fig


def _wells(project, df):
    """Well coordinates by name, and the samples' well names."""
    if "borehole_id" not in df:
        raise ValueError("The samples need a borehole column that matches the Boreholes sheet")
    xy = project.boreholes.dropna(subset=["x", "y"]).assign(borehole_id=lambda d: d["borehole_id"].astype(str))
    return xy.drop_duplicates("borehole_id").set_index("borehole_id")[["x", "y"]], df["borehole_id"].astype(str)


def _rings(ax, boundary):
    for ring in getattr(boundary, "rings", []):
        r = np.asarray(ring, float)
        ax.plot(r[:, 0], r[:, 1], color="black", lw=1.1, zorder=3)


def _map_frame(ax, gx, gy):
    """Coordinates, scale bar and north arrow of a map."""
    ax.set_aspect("equal")
    ax.set_xlim(gx[0], gx[-1])
    ax.set_ylim(gy[0], gy[-1])
    ax.set_xlabel("Easting (m)")
    ax.set_ylabel("Northing (m)")
    ax.ticklabel_format(style="plain", useOffset=False)
    ax.locator_params(nbins=5)
    ax.tick_params(labelsize=8)
    ax.annotate("N", xy=(1.05, 1.0), xytext=(1.05, 0.9), xycoords="axes fraction", ha="center", va="center",
                fontweight="bold", annotation_clip=False,
                arrowprops=dict(arrowstyle="-|>", lw=1.2), zorder=8)
    span = gx[-1] - gx[0]
    mag = 10 ** math.floor(math.log10(span / 4))
    half = next(m * mag for m in (5, 2.5, 2, 1) if m * mag <= span / 4) / 2
    unit, f = ("km", 1000.0) if 2 * half >= 1000 else ("m", 1.0)
    y, h = -0.085, 0.012
    left = 1 - (2 * half) / span
    for k in (0, 1):
        ax.add_patch(plt.Rectangle((left + k * half / span, y), half / span, h, transform=ax.transAxes, clip_on=False,
                                   fc="black" if k == 0 else "white", ec="black", lw=0.6, zorder=9))
    for k in (0, 1, 2):
        ax.text(left + k * half / span, y - 0.008, f"{k * half / f:g}" + (f" {unit}" if k == 2 else ""), ha="center",
                va="top", fontsize=7.5, transform=ax.transAxes)


def stiff_map(project, df: pd.DataFrame, title: str = "", boundary=None):
    """A Stiff shape at every well, all at one scale and coloured by facies."""
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch, Polygon

    from .grid import make_axes

    xy, wells = _wells(project, df)
    q = hc._parts(df)
    num = [c for c in q if c not in ("ok", "label")]
    m = q.loc[q["ok"], num].groupby(wells[q["ok"]]).median()
    m = m[m.index.isin(xy.index)]
    if m.empty:
        raise ValueError("None of the samples belongs to a borehole of this project, or none has all the major ions")
    px, py = xy.loc[m.index, "x"].to_numpy(float), xy.loc[m.index, "y"].to_numpy(float)
    bx = np.r_[px, boundary.bbox[0], boundary.bbox[1]] if boundary is not None else px
    by = np.r_[py, boundary.bbox[2], boundary.bbox[3]] if boundary is not None else py
    gx, gy, _cell = make_axes(bx, by, margin=0.12)
    span = max(gx[-1] - gx[0], gy[-1] - gy[0])
    if len(px) > 1:
        from scipy.spatial import cKDTree

        near = float(np.median(cKDTree(np.c_[px, py]).query(np.c_[px, py], k=2)[0][:, 1]))
    else:
        near = span / 4
    half = min(max(0.36 * near, 0.02 * span), 0.09 * span)          # half width of the widest shape
    lim = float(m[["nak", "ca", "mg", "cl", "alk", "so4"]].to_numpy().max())
    fig, ax = plt.subplots(figsize=(8.6, 7.2), layout="constrained")
    _rings(ax, boundary)
    for (name, r), x, y in zip(m.iterrows(), px, py):
        pts = [(x + a / lim * half, y + (b - 1) * half * 0.42) for a, b in hc._stiff_xy(r)]
        ax.add_patch(Polygon(pts, closed=True, fc=hc._FACIES_COLORS[hc._facies_of(r)], ec="black", lw=0.7, alpha=0.8,
                             zorder=4))
        ax.plot([x, x], [y - half * 0.5, y + half * 0.5], color="black", lw=0.7, zorder=5)
        if len(m) <= 80:
            ax.text(x, y - half * 0.56, name, ha="center", va="top", fontsize=7.5, zorder=6, path_effects=hc._halo())
    _map_frame(ax, gx, gy)
    seen = [f for f in hc._FACIES_COLORS if any(hc._facies_of(r) == f for _n, r in m.iterrows())]
    h = [Patch(fc=hc._FACIES_COLORS[f], ec="black", lw=0.5, alpha=0.8, label=hc._sub(f)) for f in seen]
    h.append(Line2D([], [], ls="", label="Left, top to bottom: Na$^+$ + K$^+$, Ca$^{2+}$, Mg$^{2+}$.  "
                    "Right: Cl$^-$, HCO$_3^-$ + CO$_3^{2-}$, SO$_4^{2-}$.  Widest side = " + f"{lim:.3g} meq/L"))
    fig.legend(handles=h[:-1], loc="outside lower center", ncol=len(h) - 1, frameon=False, fontsize=8.5,
               title=h[-1].get_label(), title_fontsize=8.5)
    hc._title(ax, title or MAP_HEADINGS["stiff"])
    return fig


DIAGRAMS = {
    "Piper": hc.piper_figure, "Durov": hc.durov, "Stiff": hc.stiff, "Schoeller": hc.schoeller, "Gibbs": hc.gibbs, "Chadha": hc.chadha,
    "Ion ratios and exchange": hc.ion_ratios, "Mineral saturation": saturation_figure,
    "Drinking water index (EWQI)": ewqi_figure, "Limits (box plots)": box_limits, "Health risk": health_figure,
    "USSL": hc.ussl, "Wilcox": hc.wilcox, "Irrigation index (IWQI)": iwqi_figure,
}
MAP = "Water quality map"


def draw(name: str, df: pd.DataFrame, by: str | None = None, title: str | None = None, serif: bool = True,
         use_medians: bool = False, project=None, parameter: str = "ewqi", boundary=None):
    """Any figure by its name in ``DIAGRAMS`` (or ``MAP``), in Times New Roman unless ``serif`` is off."""
    from contextlib import nullcontext

    if use_medians and "borehole_id" in df:
        df = hc.medians(df, by if by not in (None, "sample", "all") else "borehole_id")
    kw = {"title": title} if title else {}
    with hc.publication_style() if serif else nullcontext():
        if name == MAP:
            fig = quality_map(project, df, parameter, boundary=boundary, **kw)
        else:
            fig = DIAGRAMS[name](df, by=by, **kw)
        # Text is laid out with the fonts in force when it is first drawn, so draw it here.
        fig.canvas.draw()
    return fig
