"""Figures that go with a grade block model: composites, variograms, checks, grade-tonnage and pit."""

from __future__ import annotations

import matplotlib
import matplotlib.ticker
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .assay import grade_statistics  # noqa: E402
from .geostat import auto_variogram, decluster  # noqa: E402
from .grade_model import GradeBlockModel, cross_validate_grades, guess_unit  # noqa: E402
from .style import NAVY, paper  # noqa: E402

BLUE, RED, GREEN, GOLD = "#2166AC", "#B2182B", "#1B7837", "#E08214"
METHOD_NAMES = {"idw": "inverse distance", "ok": "ordinary kriging", "nn": "nearest neighbour"}


def _new(title, rows, height, **kw):
    fig, axes = plt.subplots(rows, 2, figsize=(9.6, height), layout="constrained", squeeze=False, **kw)
    fig.get_layout_engine().set(w_pad=0.12, wspace=0.04)
    fig.suptitle(title, fontsize=13, fontweight="bold", color=NAVY)
    return fig, axes


def _finish(ax, k, title, grid="both"):
    ax.set_title(f"({'abcdefgh'[k]}) {title}", fontsize=11, pad=6)
    ax.grid(True, axis=grid, lw=0.3, color="#D5DAE1")
    ax.set_axisbelow(True)


def _label(element):
    return str(element).replace("_", " ").strip().capitalize()


def tonnes_text(t: float) -> str:
    """12 345 678 t as "12.3 Mt"."""
    for f, u in ((1e9, "Bt"), (1e6, "Mt"), (1e3, "kt")):
        if abs(t) >= f:
            return f"{t / f:,.3g} {u}"
    return f"{t:,.0f} t"


def _tonnes_axis(axis, top):
    f, u = next(((f, u) for f, u in ((1e6, "Mt"), (1e3, "kt")) if top >= f), (1.0, "t"))
    axis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _p: f"{v / f:,g}"))
    return u


@paper()
def grade_tonnage_figure(gm: GradeBlockModel, element: str, title: str = "", cutoffs=None):
    """Tonnes and mean grade above the cut-off, and the metal they hold, all blocks and by search pass."""
    t = gm.grade_tonnage(cutoffs, element)
    unit = t["unit"].iloc[0]
    fig, axes = _new(f"Grade-tonnage of {_label(element)}" + (f": {title}" if title else ""), 1, 5.0)
    ax = axes[0, 0]
    ax.plot(t["cutoff"], t["ore_tonnes"], color=BLUE, lw=1.8, marker="o", ms=4, mec="white", mew=0.5)
    u = _tonnes_axis(ax.yaxis, t["ore_tonnes"].max())
    ax.set_xlabel(f"Cut-off grade ({unit})")
    ax.set_ylabel(f"Tonnes above the cut-off ({u})", color=BLUE)
    ax.tick_params(axis="y", colors=BLUE)
    ax.set_ylim(0, t["ore_tonnes"].max() * 1.06)
    ax2 = ax.twinx()
    some = t["ore_tonnes"] > 0
    ax2.plot(t["cutoff"][some], t["avg_grade"][some], color=RED, lw=1.8, marker="s", ms=4, mec="white", mew=0.5)
    ax2.set_ylabel(f"Mean grade above the cut-off ({unit})", color=RED)
    ax2.tick_params(axis="y", colors=RED)
    ax2.set_ylim(0, t["avg_grade"].max() * 1.08)
    _finish(ax, 0, "Tonnes and grade")
    ax = axes[0, 1]
    mu = t["metal_unit"].iloc[0]
    big = t["metal_content"].max()
    f, name = next(((f, n) for f, n in ((1e6, f"million {mu}"), (1e3, f"thousand {mu}")) if big >= f), (1.0, mu))
    ax.plot(t["cutoff"], t["metal_content"] / f, color="black", lw=1.8, label="All blocks")
    passes = sorted(set(np.unique(gm.passes[element])) - {0}) if element in gm.passes else []
    if len(passes) > 1:
        for p, c in zip(passes, (GREEN, GOLD, RED, BLUE)):
            q = gm.grade_tonnage(list(t["cutoff"]), element, passes=[p])
            ax.plot(q["cutoff"], q["metal_content"] / f, color=c, lw=1.4, ls="--", label=f"Search pass {p}")
        ax.legend(frameon=False, fontsize=9)
    ax.set_ylim(0, big / f * 1.06 or 1)
    ax.set_xlabel(f"Cut-off grade ({unit})")
    ax.set_ylabel(f"Contained metal ({name})")
    _finish(ax, 1, "Metal in the ground")
    s = gm.settings
    fig.supxlabel(f"{METHOD_NAMES.get(s.get('method'), 'Estimate').capitalize()}, blocks {gm.cell:g} x {gm.cell:g} x {gm.dz:g} m, "
                  f"density {np.nanmean(gm.density[gm.mask]):.2f} t/m$^3$. A search pass is not a resource category.",
                  fontsize=9, color="#444444")
    return fig


@paper()
def swath_figure(gm: GradeBlockModel, element: str, title: str = "", bins: int = 20):
    """Block and composite grades in slices east, north and down, and their global means."""
    unit = guess_unit(element)
    fig, axes = _new(f"Swath plots of {_label(element)}" + (f": {title}" if title else ""), 2, 7.6)
    for k, (axis, name) in enumerate((("x", "Easting (m)"), ("y", "Northing (m)"), ("z", "Elevation (m)"))):
        ax = axes.flat[k]
        t = gm.swath(element, axis, bins)
        mid = (t["from"] + t["to"]) / 2
        ax2 = ax.twinx()
        ax2.bar(mid, t["composites"], width=(t["to"] - t["from"]) * 0.9, color="#DDE3EA", zorder=0)
        ax2.set_ylim(0, max(t["composites"].max(), 1) * 3)
        ax2.set_ylabel("Composites", fontsize=9, color="#7A8494")
        ax2.tick_params(labelsize=8, colors="#7A8494")
        ax.set_zorder(ax2.get_zorder() + 1)
        ax.patch.set_visible(False)
        ax.plot(mid, t["block_grade"], color=BLUE, lw=1.8, label="Blocks")
        has = t["composite_grade"].notna()
        ax.plot(mid[has], t.loc[has, "composite_grade"], color=RED, lw=1.1, marker="o", ms=4, mec="white", mew=0.5,
                label="Composites, declustered")
        ax.set_xlabel(name)
        ax.set_ylabel(f"Grade ({unit})")
        ax.set_ylim(0, 1.12 * np.nanmax([t["block_grade"].max(), t["composite_grade"].max()]))
        ax.ticklabel_format(style="plain", useOffset=False)
        ax.locator_params(axis="x", nbins=4)
        ax.set_xlim(t["from"].min(), t["to"].max())
        if k == 0:
            fig.legend(*ax.get_legend_handles_labels(), loc="outside lower center", ncols=2, frameon=False, fontsize=10)
        _finish(ax, k, {"x": "West to east", "y": "South to north", "z": "Bottom to top"}[axis], "y")
    ax = axes[1, 1]
    m = gm.check_means(element)
    bars = [("Composites", m["composites_mean"], "#E5A5A5"), ("Composites,\ndeclustered", m["declustered_mean"], RED),
            ("Blocks", m["block_mean"], BLUE)]
    ax.bar([b[0] for b in bars], [b[1] for b in bars], color=[b[2] for b in bars], ec="black", lw=0.5, width=0.6)
    for i, b in enumerate(bars):
        ax.text(i, b[1], f"{b[1]:.3g}", ha="center", va="bottom", fontsize=10)
    ax.set_ylim(0, max(b[1] for b in bars) * 1.15)
    ax.set_ylabel(f"Mean grade ({unit})")
    d = 100 * (m["block_mean"] / m["declustered_mean"] - 1) if m["declustered_mean"] else np.nan
    _finish(ax, 3, f"Global means: blocks {d:+.1f} % against declustered", "y")
    return fig


@paper()
def variogram_figure(comps: pd.DataFrame, element: str, variogram=None, title: str = ""):
    """Experimental variograms down the holes and across, with the fitted (or given) model."""
    P, v = comps[["x", "y", "z"]].to_numpy(float), comps[element].to_numpy(float)
    vg, exps, notes = auto_variogram(P, v, comps["borehole_id"].to_numpy())
    vg = variogram or vg
    fig, axes = _new(f"Variogram of {_label(element)}" + (f": {title}" if title else ""), 1, 5.0)
    var = float(np.nanvar(v))
    r = (vg.major_range, vg.semi_major_range or vg.major_range, vg.minor_range or vg.major_range)

    def draw(ax, name, rng, color):
        e = exps[name]
        ax.scatter(e["lag"], e["gamma"], s=12 + 90 * e["pairs"] / e["pairs"].max(), color=color, ec="black", lw=0.5,
                   zorder=4, label=name + (", points sized by pairs" if ax is axes[0, 0] else ""))
        h = np.linspace(0, e["lag"].max() * 1.05, 200)
        ax.plot(h, vg.nugget + (vg.sill - vg.nugget) * vg.structure(h / rng), color=color, lw=1.8, zorder=3)

    if "Down hole" in exps:
        draw(axes[0, 0], "Down hole", r[2], GREEN)
    else:
        axes[0, 0].text(0.5, 0.5, "Too few pairs down the holes", ha="center", transform=axes[0, 0].transAxes)
    flat = [n for n in exps if n != "Down hole"]
    for n, c, rng in zip(flat, (BLUE, GOLD), r):
        if n != "All directions" and abs((float(n.split()[1]) - vg.azimuth) % 180) > 1:
            rng = r[1]
        draw(axes[0, 1], n, rng, c)
    for k, ax in enumerate(axes.flat):
        ax.axhline(var, color="#7A8494", lw=0.9, ls="--")
        ax.text(0.01, var, "variance", ha="left", va="bottom", fontsize=8.5, color="#7A8494",
                transform=ax.get_yaxis_transform())
        ax.set_xlim(left=0)
        ax.set_ylim(0, max(ax.get_ylim()[1], var * 1.2))
        ax.set_xlabel("Distance (m)")
        ax.set_ylabel("Semivariance")
        ax.legend(frameon=False, fontsize=9, loc="lower right")
        _finish(ax, k, ("Down the holes", "Between the holes")[k])
    fig.supxlabel("Model: " + vg.label() + (". " + "; ".join(notes) if notes else ""), fontsize=9, color="#444444", wrap=True)
    return fig


@paper()
def composite_figure(comps: pd.DataFrame, element: str, title: str = "", top_cut: float | None = None):
    """Histogram and log-probability plot of the composites: where to set a top cut."""
    from scipy.stats import norm

    v = comps[element].dropna().to_numpy(float)
    unit = guess_unit(element)
    s = grade_statistics(v)
    fig, axes = _new(f"Composites of {_label(element)}" + (f": {title}" if title else ""), 1, 5.0)
    ax = axes[0, 0]
    ax.hist(v, bins=min(40, max(8, int(np.sqrt(len(v)) * 1.5))), color="#9EC5E6", ec="black", lw=0.4)
    for x, n, c in ((s["mean"], "Mean", RED), (s["median"], "Median", GREEN)):
        ax.axvline(x, color=c, lw=1.4, ls="--", label=f"{n} {x:.3g}")
    ax.set_xlabel(f"Grade ({unit})")
    ax.set_ylabel("Composites")
    ax.legend(frameon=False, fontsize=9, title=f"n = {s['n']}, CV {s['cv']:.2f}", title_fontsize=9)
    _finish(ax, 0, "Histogram", "y")
    ax = axes[0, 1]
    x = np.sort(v)
    p = (np.arange(1, len(x) + 1) - 0.5) / len(x)
    pos = x > 0
    ax.scatter(x[pos], norm.ppf(p[pos]), s=10, color=BLUE, ec="none", alpha=0.8)
    if pos.sum() and x[pos].max() / x[pos].min() > 10:
        ax.set_xscale("log")
    t = np.array([0.01, 0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99])
    ax.set_yticks(norm.ppf(t), [f"{100 * q:g}" for q in t])
    ax.set_ylim(norm.ppf(0.004), norm.ppf(0.998))
    if top_cut:
        ax.axvline(top_cut, color=RED, lw=1.4, label=f"Top cut {top_cut:g}: {int((v >= top_cut).sum())} composites at it")
        ax.legend(frameon=False, fontsize=9, loc="upper left")
    ax.set_xlabel(f"Grade ({unit})")
    ax.set_ylabel("Composites below (%)")
    _finish(ax, 1, "Probability plot")
    return fig


@paper()
def cross_validation_figure(gm: GradeBlockModel, element: str, title: str = ""):
    """Each hole hidden and estimated from the others: estimate against assay, and the errors."""
    s = gm.settings
    method = s.get("method", "idw")
    tab, st = cross_validate_grades(gm.composites, element, s["ellipsoid"].expanded(2.0), method,
                                    s.get("power", 2.0), (s.get("variograms") or {}).get(element))
    unit = guess_unit(element)
    fig, axes = _new(f"Cross-validation of {_label(element)}" + (f": {title}" if title else ""), 1, 5.2)
    t = tab.dropna(subset=["estimated"])
    ax = axes[0, 0]
    if len(t):
        top = float(max(t["actual"].max(), t["estimated"].max())) * 1.04 or 1
        ax.plot([0, top], [0, top], "k--", lw=0.9)
        ax.scatter(t["estimated"], t["actual"], s=12, color=BLUE, ec="none", alpha=0.5)
        ax.set_xlim(0, top)
        ax.set_ylim(0, top)
        ax.set_aspect("equal")
    ax.set_xlabel(f"Estimated from the other holes ({unit})")
    ax.set_ylabel(f"Assayed ({unit})")
    _finish(ax, 0, "Estimate against assay")
    ax = axes[0, 1]
    ax.hist(t["error"], bins=30, color="#9EC5E6", ec="black", lw=0.4)
    ax.axvline(0, color="black", lw=0.9)
    if len(t):
        ax.axvline(st.get("bias", 0), color=RED, lw=1.4, ls="--", label=f"Mean error {st.get('bias', 0):+.3g}")
        ax.legend(frameon=False, fontsize=9)
    ax.set_xlabel(f"Error, estimated less assayed ({unit})")
    ax.set_ylabel("Composites")
    _finish(ax, 1, "Errors", "y")
    if "r" in st:
        word = ("the holes do not predict each other: treat the block grades with great caution" if st["r"] < 0.3 else
                "the holes predict each other moderately" if st["r"] < 0.6 else "the holes predict each other well")
        fig.supxlabel(f"{st['n']} composites, whole holes hidden in turn by {METHOD_NAMES.get(method, method)}. "
                      f"r = {st['r']:.2f}: {word}.", fontsize=9.5, color="#444444")
    return fig


def _money(v: float) -> str:
    for size, name in ((1e9, "billion"), (1e6, "million")):
        if abs(v) >= size:
            return f"{v / size:,.3g} {name}"
    return f"{v:,.0f}"


@paper()
def pit_figure(shell, title: str = "", currency: str = ""):
    """Plan of the pit depth and a section through its deepest point."""
    s = shell.summary
    unit = guess_unit(s.get("element", ""))
    unit = "" if not s.get("element") else unit if unit == "%" else f" {unit}"
    depth = np.where(shell.mined.any(axis=0), shell.ground - shell.floor, np.nan)
    fig, axes = _new("Ultimate pit" + (f": {title}" if title else ""), 1, 5.6)
    ax = axes[0, 0]
    ex, ey = ((a[0] - shell.cell / 2, a[-1] + shell.cell / 2) for a in (shell.x, shell.y))
    if not np.isfinite(depth).any():
        for a in axes.flat:
            a.set_axis_off()
        ax.text(0.5, 0.5, "No block pays for its own mining and processing at these prices and costs",
                transform=ax.transAxes, ha="center", wrap=True)
        return fig
    im = ax.imshow(depth, origin="lower", extent=(*ex, *ey), cmap="YlOrBr")
    cb = fig.colorbar(im, ax=ax, location="bottom", shrink=0.8, pad=0.03)
    cb.set_label("Pit depth (m)")
    j, i = np.unravel_index(np.nanargmax(depth), depth.shape)
    ax.axhline(shell.y[j], color=BLUE, lw=1, ls="--")
    rows, cols = np.nonzero(np.isfinite(depth))
    pad = 4 * shell.cell
    ax.set_xlim(shell.x[cols.min()] - pad, shell.x[cols.max()] + pad)
    ax.set_ylim(shell.y[rows.min()] - pad, shell.y[rows.max()] + pad)
    ax.set_xlabel("Easting (m)")
    ax.set_ylabel("Northing (m)")
    _finish(ax, 0, "Plan")
    ax2 = axes[0, 1]
    ez = (shell.z[0] - shell.dz / 2, shell.z[-1] + shell.dz / 2)
    cls = np.where(shell.ore[:, j], 2, np.where(shell.mined[:, j], 1, 0)).astype(float)
    cls[cls == 0] = np.nan
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch

    ax2.imshow(cls, origin="lower", extent=(*ex, *ez), cmap=ListedColormap(["#D9D9D9", RED]), vmin=1, vmax=2,
               aspect="auto", interpolation="nearest")
    ax2.plot(shell.x, shell.ground[j], color="black", lw=1.2)
    ax2.set_xlim(ax.get_xlim())
    ax2.set_ylim(float(np.nanmin(shell.floor)) - 2 * shell.dz, float(np.nanmax(shell.ground)) + 2 * shell.dz)
    ax2.set_xlabel(f"Easting along northing {shell.y[j]:.0f} (m)")
    ax2.set_ylabel("Elevation (m)")
    ax2.legend(handles=[Patch(fc=RED, label="Processed"), Patch(fc="#D9D9D9", label="Waste")], fontsize=9, ncols=2,
               loc="upper center", bbox_to_anchor=(0.5, -0.13), frameon=False)
    _finish(ax2, 1, "Section through the deepest point")
    for a in (ax, ax2):
        a.ticklabel_format(style="plain", useOffset=False)
        a.locator_params(axis="x", nbins=4)
    fig.supxlabel(f"{tonnes_text(s['ore_tonnes'])} at {s['mean_grade']:.3g}{unit}, {tonnes_text(s['waste_tonnes'])} of waste, "
                  f"strip ratio {s['strip_ratio']:.2f}; undiscounted value {_money(s['value'])} {currency}".rstrip()
                  + ".\nA screening shell from the prices and costs given: no schedule, discounting, ramp or minimum width.",
                  fontsize=9.5, color="#444444")
    return fig


FIGURES = {"Grade-tonnage": grade_tonnage_figure, "Swath plots": swath_figure, "Variogram": variogram_figure,
           "Composites": composite_figure, "Cross-validation": cross_validation_figure}


def draw(name: str, gm: GradeBlockModel, element: str, title: str = ""):
    """Any figure of ``FIGURES`` for one element of a grade model."""
    if name == "Variogram":
        return variogram_figure(gm.composites, element, (gm.settings.get("variograms") or {}).get(element), title)
    if name == "Composites":
        return composite_figure(gm.composites, element, title, (gm.settings.get("top_cuts") or {}).get(element))
    return FIGURES[name](gm, element, title)
