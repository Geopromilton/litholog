"""Well-construction diagram: every casing string, screen, seal and pack of one hole, to depth."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402

from .patterns import draw_interval  # noqa: E402
from .style import NAVY, halo, paper  # noqa: E402

FILLS = {  # annulus fillings: colour, hatch, name
    "gravel_pack": ("#E9D8A6", "oo", "Gravel pack"),
    "seal": ("#8D6E63", "xx", "Bentonite seal"),
    "grout": ("#BDBDBD", "..", "Cement grout"),
    "backfill": ("#D7CCC8", "//", "Backfill"),
}
WATER = ("#2166AC", "#74ADD1", "#542788", "#1B7837")


def _dia(v, default=np.nan):
    """Diameter in mm; a value below 40 is taken as inches."""
    v = pd.to_numeric(str(v).lower().replace("mm", "").replace("in", "").replace('"', "").strip(), errors="coerce")
    if pd.isna(v) or v <= 0:
        return default
    return float(v) * 25.4 if v < 40 else float(v)


@paper()
def well_figure(bh, legend, title: str = ""):
    """The well as built, drawn from the Construction table; widths follow the diameters."""
    con = bh.construction.dropna(subset=["from", "to"]).copy()
    if not len(con):
        raise ValueError(f"{bh.id} has no rows in the Construction sheet (casing, screen, seal, gravel_pack ...)")
    con["element"] = con["element"].astype(str).str.strip().str.lower().str.replace(" ", "_")
    con["mm"] = [_dia(v) for v in con["diameter"]]
    bottom = max(float(bh.depth), float(con["to"].max()))
    known = con["mm"].dropna()
    default = float(known.median()) if len(known) else 150.0
    con["mm"] = con["mm"].fillna(default)
    drilled = _dia(bh.info.get("diameter"), 0.0)
    wide = max(float(con["mm"].max()), drilled)

    fig = plt.figure(figsize=(8.27, 11.0))
    fig.text(0.5, 0.965, f"Well construction: {bh.id}", ha="center", fontsize=15, fontweight="bold", color=NAVY)
    head = [title] if title else []
    if bh.has_elevation:
        head.append(f"ground {bh.elevation:.2f} m")
    head.append(f"depth {bottom:g} m")
    if drilled:
        head.append(f"drilled {drilled:.0f} mm")
    fig.text(0.5, 0.943, "   |   ".join(head), ha="center", fontsize=10, color="#555555")

    geo = fig.add_axes([0.09, 0.13, 0.13, 0.79])
    ax = fig.add_axes([0.24, 0.13, 0.30, 0.79])
    note = fig.add_axes([0.54, 0.13, 0.44, 0.79])
    top = -0.03 * bottom
    for a in (geo, ax, note):
        a.set_ylim(bottom * 1.01, top)
    geo.set_xlim(0, 1)
    geo.set_xticks([])
    geo.set_ylabel("Depth below ground (m)")
    seen = {}
    for _, r in bh.lithology.dropna(subset=["from", "to"]).iterrows():
        lt = legend.get(r["code"])
        draw_interval(geo, 0, 1, r["from"], r["to"], lt)
        seen[lt.code] = lt
    geo.set_title("Geology", fontsize=10)

    R = wide / 2
    ax.set_xlim(-R * 1.25, R * 1.25)
    ax.set_title("Well, widths by diameter", fontsize=10)
    ax.set_yticks([])
    ax.set_xticks([])
    # Wall of the hole: the widest element at each depth.
    cuts = sorted({0.0, bottom, *con["from"], *con["to"]})
    for a, b in zip(cuts[:-1], cuts[1:]):
        here = con[(con["from"] < b) & (con["to"] > a)]
        w = max(float(here["mm"].max()) if len(here) else 0, drilled) / 2 or R
        ax.add_patch(Rectangle((-R * 1.25, a), R * 1.25 - w, b - a, fc="#EFEBE4", ec="none", zorder=0))
        ax.add_patch(Rectangle((w, a), R * 1.25 - w, b - a, fc="#EFEBE4", ec="none", zorder=0))
        for s in (-1, 1):
            ax.plot([s * w, s * w], [a, b], color="#7A6A55", lw=0.8, zorder=1)
    used = {}
    for _, r in con[con["element"].isin(FILLS)].iterrows():
        c, h, name = FILLS[r["element"]]
        ax.add_patch(Rectangle((-r["mm"] / 2, r["from"]), r["mm"], r["to"] - r["from"], fc=c, ec="#5D4037", hatch=h,
                               lw=0.4, zorder=2))
        used[name] = Patch(fc=c, ec="#5D4037", hatch=h, label=name)
    pipes = con[con["element"].isin(("casing", "screen"))].sort_values("mm", ascending=False)
    for _, r in pipes.iterrows():
        w = r["mm"] / 2
        ax.add_patch(Rectangle((-w, r["from"]), 2 * w, r["to"] - r["from"], fc="white", ec="none", zorder=3))
    for _, r in pipes.iterrows():
        w, wall = r["mm"] / 2, max(R * 0.035, 3)
        scr = r["element"] == "screen"
        for s in (-1, 1):
            ax.add_patch(Rectangle((s * w - (wall if s > 0 else 0), r["from"]), wall, r["to"] - r["from"],
                                   fc="#4F6D8F" if scr else "#37474F", ec="none", zorder=4))
        if scr:
            step = max(bottom / 160, 0.25)
            for y in np.arange(r["from"] + step / 2, r["to"], step):
                ax.plot([-w + wall, w - wall], [y, y], color="#4F6D8F", lw=0.6, zorder=4)
            used["Screen"] = Patch(fc="white", ec="#4F6D8F", hatch="---", label="Screen")
        else:
            used["Casing"] = Patch(fc="#37474F", label="Casing")
    ax.axhline(0, color="black", lw=1.2, zorder=6)
    ax.axvline(0, color="#777777", lw=0.5, ls="-.", zorder=5)

    # Water levels: one line per season, newest first
    wl = bh.water_levels.dropna(subset=["depth"])
    levels = []
    for k, (_, r) in enumerate(wl.tail(4).iloc[::-1].iterrows()):
        c = WATER[k]
        ax.plot([-R * 1.25, R * 1.25], [r["depth"]] * 2, color=c, lw=1.3, ls="--", zorder=7)
        ax.plot(-R * 1.12, r["depth"] - bottom * 0.006, marker="v", ms=8, color=c, zorder=8, clip_on=False)
        d = r["date"].strftime("%d %b %Y") if isinstance(r["date"], pd.Timestamp) else str(r["date"] or "")
        levels.append((float(r["depth"]), f"Water level {r['depth']:g} m" + (f", {d}" if d and d != "NaT" else ""), c, True))

    # Notes at the right, moved apart so that none overlap
    note.set_xlim(0, 1)
    note.set_axis_off()
    rows = list(levels)
    for _, r in con.iterrows():
        nm = r["element"].replace("_", " ").capitalize()
        mat = str(r["material"]) if pd.notna(r["material"]) and str(r["material"]).strip() else ""
        rows.append(((r["from"] + r["to"]) / 2, f"{nm}, {r['from']:g} to {r['to']:g} m, {r['mm']:.0f} mm"
                     + (f"\n{mat}" if mat else ""), "#222222", False))
    rows.sort(key=lambda t: t[0])
    gap = bottom * 0.048
    y = [max(r[0], 0) for r in rows]
    for k in range(1, len(y)):
        y[k] = max(y[k], y[k - 1] + gap)
    if y and y[-1] > bottom:
        y[-1] = bottom
        for k in range(len(y) - 2, -1, -1):
            y[k] = min(y[k], y[k + 1] - gap)
    for (d, text, c, _w), yy in zip(rows, y):
        note.plot([0.0, 0.07, 0.11], [d, yy, yy], color=c, lw=0.6, clip_on=False)
        note.text(0.125, yy, text, fontsize=9.5, color=c, va="center", linespacing=1.15)
    for d in (0.0,):
        ax.text(0, d + top * 0.35, "Ground level", ha="center", va="center", fontsize=8.5, path_effects=halo())
    handles = list(used.values()) + [Patch(fc=t.color, ec="#444444", label=t.name) for t in seen.values()]
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 0.02), ncols=4, frameon=False, fontsize=9)
    return fig
