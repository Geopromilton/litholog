"""Geological cross-sections through boreholes (A3/A4 landscape PDF/PNG/SVG)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Polygon, Rectangle  # noqa: E402

from . import __version__  # noqa: E402
from .correlate import panel, units  # noqa: E402
from .patterns import Legend, draw_interval, draw_polygon  # noqa: E402
from .project import Project  # noqa: E402
from .style import banner, halo, paper  # noqa: E402

INK = "#1E1E1E"
ACCENT = "#1F3A5F"
WATER = "#1F77B4"
PAGES = {"A3": (420.0, 297.0), "A4": (297.0, 210.0)}


@dataclass
class Station:
    id: str
    s: float        # distance along the section (m)
    offset: float   # perpendicular distance from the line (m); 0 when the line runs through the hole


@dataclass
class SectionLine:
    name: str
    vertices: list  # [(x, y), ...]
    stations: list = field(default_factory=list)

    @property
    def length(self):
        v = np.asarray(self.vertices, float)
        return float(np.sum(np.hypot(*np.diff(v, axis=0).T))) if len(v) > 1 else 0.0


def through_boreholes(project: Project, ids, name: str = "A-A'") -> SectionLine:
    """Section whose line runs from hole to hole in the given order."""
    verts, stations, s = [], [], 0.0
    for bid in ids:
        bh = project.borehole(bid)
        if pd.isna(bh.x) or pd.isna(bh.y):
            raise ValueError(f"Borehole {bid} has no X/Y coordinates")
        if verts:
            s += math.hypot(bh.x - verts[-1][0], bh.y - verts[-1][1])
        verts.append((bh.x, bh.y))
        stations.append(Station(bid, s, 0.0))
    if len(stations) < 2:
        raise ValueError("A section needs at least two boreholes")
    return SectionLine(name, verts, stations)


def along_line(project: Project, vertices, buffer: float, name: str = "A-A'") -> SectionLine:
    """Section along a polyline; boreholes within ``buffer`` m are projected onto it."""
    v = np.asarray(vertices, float)
    seg_len = np.hypot(*np.diff(v, axis=0).T)
    cum = np.concatenate([[0], np.cumsum(seg_len)])
    stations = []
    for bid in project.ids:
        bh = project.borehole(bid)
        if pd.isna(bh.x) or pd.isna(bh.y):
            continue
        p = np.array([bh.x, bh.y])
        best = None
        for k in range(len(v) - 1):
            a, b = v[k], v[k + 1]
            d = b - a
            t = 0.0 if seg_len[k] == 0 else float(np.clip(np.dot(p - a, d) / seg_len[k] ** 2, 0, 1))
            q = a + t * d
            dist = float(np.hypot(*(p - q)))
            side = np.sign(d[0] * (p - a)[1] - d[1] * (p - a)[0]) or 1.0
            if best is None or dist < best[0]:
                best = (dist, cum[k] + t * seg_len[k], side)
        if best and best[0] <= buffer:
            stations.append(Station(bid, best[1], best[0] * best[2]))
    stations.sort(key=lambda st: st.s)
    if len(stations) < 2:
        raise ValueError(f"Fewer than two boreholes lie within {buffer:g} m of the section line")
    return SectionLine(name, [tuple(x) for x in v], stations)


# ---------------------------------------------------------------------------


def contact_edges(polys, tol=1e-6):
    """Edges between polygons of different lithology (or on the panel boundary)."""
    seen: dict = {}
    for code, verts in polys:
        n = len(verts)
        for k in range(n):
            p, q = verts[k], verts[(k + 1) % n]
            key = tuple(sorted((tuple(np.round(p, 6)), tuple(np.round(q, 6)))))
            seen.setdefault(key, []).append(code)
    out = []
    for (p, q), codes in seen.items():
        if abs(p[0] - q[0]) < tol:  # vertical: hole wall or facies boundary
            if len(codes) == 2 and codes[0] != codes[1]:
                out.append((p, q))
            continue
        if len(codes) == 1 or len(set(codes)) > 1:
            out.append((p, q))
    return out


def compass(dx: float, dy: float) -> str:
    """Direction as one of eight letters, such as NE."""
    return ("N", "NE", "E", "SE", "S", "SW", "W", "NW")[int(round(math.degrees(math.atan2(dx, dy)) / 45)) % 8]


def ends(line) -> tuple[str, str]:
    """The letters at the two ends: A and A' of A-A'."""
    a, dash, b = line.name.partition("-")
    return a.strip() or "A", b.strip() if dash else "A'"


def points_along(line, n: int = 300):
    """Distance and coordinates of ``n`` points spread along the line."""
    v = np.asarray(line.vertices, float)
    cum = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(v, axis=0).T))])
    s = np.unique(np.concatenate([np.linspace(0, cum[-1], n), cum]))
    return s, np.interp(s, cum, v[:, 0]), np.interp(s, cum, v[:, 1])


def _on_model(model, grid, x, y):
    """Values of a map of the model at points; blank outside it."""
    from scipy.ndimage import map_coordinates

    g = np.asarray(grid, float)
    at = [(y - model.y[0]) / model.cell, (x - model.x[0]) / model.cell]
    ok = np.isfinite(g)
    share = map_coordinates(ok.astype(float), at, order=1, cval=0.0)
    v = map_coordinates(np.where(ok, g, 0.0), at, order=1, cval=0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(share > 0.5, v / share, np.nan)


def _model_layers(ax, model, line, legend, flat, patterns, alpha):
    """The layers of the 3D model where the line cuts it. Returns distance, ground, base and water table."""
    s, x, y = points_along(line)
    ground = _on_model(model, model.ground, x, y)
    zero = ground if flat else np.zeros_like(s)
    if getattr(model, "kind", "") == "horizon":
        for h, top, bot in zip(model.horizons, model.h_top, model.h_bot):
            t, b = _on_model(model, top, x, y) - zero, _on_model(model, bot, x, y) - zero
            ok = np.isfinite(t) & np.isfinite(b)
            for run in np.split(np.arange(len(s)), np.flatnonzero(np.diff(ok.astype(int))) + 1):
                if len(run) < 2 or not ok[run[0]] or (t[run] - b[run]).max() < 1e-3:
                    continue
                verts = np.column_stack([np.r_[s[run], s[run][::-1]], np.r_[t[run], b[run][::-1]]])
                _fill(ax, verts, legend.get(h["code"]), patterns, alpha)
                thick = np.where(t[run] - b[run] > 1e-3, b[run], np.nan)
                ax.plot(s[run], thick, color="#333333", lw=0.6, zorder=4)
    else:
        z = np.linspace(model.z[0] - model.dz / 2, model.z[-1] + model.dz / 2, 400)
        if flat and np.isfinite(zero).any():
            z = np.linspace(min(float(np.nanmin(model.z[0] - zero)), -model.dz), 0.0, 400)
        i = np.clip(np.round((x - model.x[0]) / model.cell).astype(int), 0, len(model.x) - 1)
        j = np.clip(np.round((y - model.y[0]) / model.cell).astype(int), 0, len(model.y) - 1)
        Z = z[:, None] + zero[None, :]
        k = np.round((Z - model.z[0]) / model.dz)
        ok = np.isfinite(k) & (k >= 0) & (k < len(model.z))
        unit = np.full(Z.shape, -1)
        unit[ok] = model.lith[k[ok].astype(int), np.broadcast_to(j, Z.shape)[ok], np.broadcast_to(i, Z.shape)[ok]]
        colours = matplotlib.colors.ListedColormap([legend.get(c).color for c in model.codes])
        ax.pcolormesh(s, z, np.ma.masked_less(unit, 0), cmap=colours, vmin=-0.5, vmax=len(model.codes) - 0.5, shading="nearest",
                      alpha=alpha, zorder=1, rasterized=True)
    base = _on_model(model, model.base, x, y) - zero if model.base is not None else None
    water = _on_model(model, model.water_table, x, y) - zero if model.water_table is not None else None
    return s, ground - zero, base, water


def _fill(ax, verts, lith, patterns, alpha):
    if patterns:
        draw_polygon(ax, verts, lith, edge=False, lw=0.4)
        if alpha < 1:
            ax.patches[-1].set_alpha(alpha)
    else:
        ax.add_patch(Polygon(verts, closed=True, facecolor=lith.color, edgecolor="none", zorder=1, alpha=alpha))


LAYERS = {"layers": "Layers between holes", "patterns": "Rock patterns", "water": "Water level", "names": "Borehole names",
          "wells": "Well construction", "grid": "Grid"}


@paper(1.5)
def section_figure(project: Project, line: SectionLine, legend: Legend | None = None,
                   ve: float | None = None, page: str = "A3", title: str = "",
                   datum: str = "elevation", scale: float = 25.0, model=None, hide=(), opacity: float = 1.0,
                   plan: bool = True, notes=()):
    """Cross-section along ``line``.

    ``model``: draw the layers of this 3D model where the line cuts it; without it neighbouring holes are joined.
    ``hide``: any of ``LAYERS``. ``plan``: location plan and legend at the side, otherwise the legend below.
    ``notes``: [(distance, elevation, text), ...] written on the section.
    """
    legend = legend or project.legend
    W, H = PAGES.get(page.upper(), PAGES["A3"])
    fig = plt.figure(figsize=(W / 25.4, H / 25.4))
    m = 12.0
    side_w = (78.0 if page.upper() == "A3" else 62.0) if plan else 0.0
    title_h = 14.0

    def axes_mm(x, y, w, h):
        ax = fig.add_axes([x / W, 1 - (y + h) / H, w / W, h / H])
        return ax

    # Title bar
    tax = axes_mm(m, m, W - 2 * m, title_h)
    banner(tax, W - 2 * m, title_h, "Geological cross-section", line.name, title)

    holes = [(st, project.borehole(st.id)) for st in line.stations]
    unit_sets = [units(b, datum) for _, b in holes]
    used = list(dict.fromkeys(u.code for us in unit_sets for u in us))
    has_water = [bh for _, bh in holes if len(bh.water_levels.dropna(subset=["depth"]))]
    water = "water" not in hide and bool(has_water)
    foot_h = 0.0
    if not plan:
        across = 4 if W > 300 else 3
        foot_h = 8.0 + 7.4 * math.ceil((len(used) + 1 + water) / across)

    # Main section axes (mm box)
    bx, by = m + 18, m + title_h + 15
    bw = W - 2 * m - side_w - (42 if plan else 36)
    bh_ = H - by - m - 22 - foot_h
    ax = axes_mm(bx, by, bw, bh_)

    zs = [z for us in unit_sets for u in us for z in (u.top, u.bot)]
    if not zs:
        raise ValueError("None of the section boreholes has lithology data")
    if model is not None:
        s_, x_, y_ = points_along(line)
        g_, b_ = _on_model(model, model.ground, x_, y_), _on_model(model, model.base, x_, y_)
        if not np.isfinite(g_).any():
            raise ValueError("The line does not cross the 3D model")
        off = g_ if datum != "elevation" else 0.0
        zs += [float(np.nanmin(b_ - off)), float(np.nanmax(g_ - off))]
    zmin, zmax = min(zs), max(zs)
    s0, s1 = 0.0, max(line.length, line.stations[-1].s)
    pad_s = 0.03 * (s1 - s0 or 1)
    pad_z = 0.06 * (zmax - zmin or 1)
    xlim = [s0 - pad_s, s1 + pad_s]
    ylim = [zmin - pad_z, zmax + 2.2 * pad_z]
    # Vertical exaggeration: page mm per metre vertical / horizontal.
    natural = (bh_ / (ylim[1] - ylim[0])) / (bw / (xlim[1] - xlim[0]))
    if ve is None:
        ve = _nice_ve(natural)
    if ve > natural:  # need more horizontal room
        extra = (bw / (bh_ / (ylim[1] - ylim[0]) / ve)) - (xlim[1] - xlim[0])
        xlim = [xlim[0] - extra / 2, xlim[1] + extra / 2]
    else:  # need more vertical room
        extra = (bh_ / (bw / (xlim[1] - xlim[0]) * ve)) - (ylim[1] - ylim[0])
        ylim = [ylim[0] - extra * 0.35, ylim[1] + extra * 0.65]
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_autoscale_on(False)

    patterns, table = "patterns" not in hide, None
    if model is not None:
        ms, ground, base, table = _model_layers(ax, model, line, legend, datum != "elevation", patterns, opacity)
        ax.plot(ms, ground, color="#5A3E1B", lw=1.6, zorder=6, solid_capstyle="round")
        if base is not None:
            ax.plot(ms, base, color="#555555", lw=0.6, ls=(0, (4, 2)), zorder=6)
    else:
        # Correlated panels between neighbouring holes
        for k in range(len(holes) - 1 if "layers" not in hide else 0):
            (sa, _), (sb, _) = holes[k], holes[k + 1]
            polys = panel(unit_sets[k], unit_sets[k + 1], sa.s, sb.s, scale)
            for code, verts in polys:
                _fill(ax, verts, legend.get(code), patterns, opacity)
            for p, q in contact_edges(polys):
                ax.plot([p[0], q[0]], [p[1], q[1]], color="#333333", lw=0.5, zorder=4)
        # Ground surface through collars, blank sky above
        tops = [(st.s, us[0].top) for (st, _), us in zip(holes, unit_sets) if us]
        ts, tz = zip(*tops)
        ax.plot(ts, tz, color="#5A3E1B", lw=1.4, zorder=6, solid_capstyle="round")
        # Base of data
        bots = [(st.s, us[-1].bot) for (st, _), us in zip(holes, unit_sets) if us]
        bs, bz = zip(*bots)
        ax.plot(bs, bz, color="#555555", lw=0.6, ls=(0, (4, 2)), zorder=6)

    # Borehole columns
    ux = (xlim[1] - xlim[0]) / bw  # metres per mm horizontally
    half = 1.6 * ux
    for (st, bh), us in zip(holes, unit_sets):
        if us:  # white halo so the hole column stands out from the panels
            ax.add_patch(Rectangle((st.s - 1.35 * half, us[-1].bot), 2.7 * half, us[0].top - us[-1].bot,
                                   facecolor="white", edgecolor="none", zorder=5))
        for u in us:
            lt = legend.get(u.code)
            draw_interval(ax, st.s - half, st.s + half, u.bot, u.top, lt if patterns else replace(lt, pattern="blank"), edge=False,
                          lw=0.3, z=5)
            ax.plot([st.s - half, st.s + half], [u.bot, u.bot], color=INK, lw=0.5, zorder=9)
        if us:
            ax.add_patch(Rectangle((st.s - half, us[-1].bot), 2 * half, us[0].top - us[-1].bot,
                                   facecolor="none", edgecolor=INK, lw=0.9, zorder=9))
            label = st.id if abs(st.offset) < 1e-6 else f"{st.id}\n({st.offset:+.0f} m)"
            if "names" not in hide:
                ax.plot([st.s, st.s], [us[0].top, us[0].top + pad_z * 0.6], color=INK, lw=0.6, zorder=7)
                ax.text(st.s, us[0].top + pad_z * 0.8, label, ha="center", va="bottom", fontsize=6.3, fontweight="bold", color=INK,
                        zorder=10, rotation=90 if len(holes) > 14 else 0, linespacing=1.05,
                        bbox=dict(facecolor="white", edgecolor=INK, lw=0.5, boxstyle="round,pad=0.28"))

        # Well construction overlay (casing pipe walls, screen slots)
        if len(bh.construction) and us and "wells" not in hide:
            base_elev = bh.elevation if (datum == "elevation" and bh.has_elevation) else 0
            for _, cr in bh.construction.iterrows():
                cf, ct, celem = cr.get("from"), cr.get("to"), str(cr.get("element", "")).lower()
                if pd.isna(cf) or pd.isna(ct) or ct <= cf:
                    continue
                z_top = base_elev - cf
                z_bot = base_elev - ct
                if celem == "screen":
                    ax.add_patch(Rectangle((st.s - 1.15 * half, z_bot), 2.3 * half, z_top - z_bot,
                                           facecolor="none", edgecolor=WATER, lw=1.2, ls=":", zorder=9.5))
                    n_slots = max(2, int((z_top - z_bot) / 1.5))
                    for sz in np.linspace(z_bot, z_top, min(n_slots, 8)):
                        ax.plot([st.s - 1.15 * half, st.s + 1.15 * half], [sz, sz], color=WATER, lw=0.6, zorder=9.6)
                elif celem in ("casing", "seal", "grout"):
                    col = "#333333" if celem == "casing" else "#777777"
                    ax.plot([st.s - 1.1 * half, st.s - 1.1 * half], [z_bot, z_top], color=col, lw=1.4, zorder=9.5)
                    ax.plot([st.s + 1.1 * half, st.s + 1.1 * half], [z_bot, z_top], color=col, lw=1.4, zorder=9.5)

        if us and bh.is_deviated:  # trace of an inclined hole, projected onto the section line
            tr = _projected_trace(line, st, bh, datum)
            ax.plot(tr[:, 0], tr[:, 1], color="#B03A2E", lw=1.0, ls=(0, (3, 1.5)), zorder=9.8)
        wl = bh.water_levels.dropna(subset=["depth"])
        if len(wl) and us and water:
            z = (bh.elevation if (datum == "elevation" and bh.has_elevation) else 0) - bh.latest_water_level
            ax.plot([st.s - 2.5 * half, st.s + 2.5 * half], [z, z], color=WATER, lw=1.0, zorder=8)
    wl_pts = []
    for (st, bh), us in zip(holes, unit_sets):
        wl = bh.water_levels.dropna(subset=["depth"])
        if len(wl) and us and water:
            base = bh.elevation if (datum == "elevation" and bh.has_elevation) else 0
            wl_pts.append((st.s, base - bh.latest_water_level))
    if water and table is not None and np.isfinite(table).any():
        ax.plot(ms, table, color=WATER, lw=1.1, ls=(0, (6, 3)), zorder=7.5)
    elif len(wl_pts) >= 2:
        ax.plot(*zip(*wl_pts), color=WATER, lw=0.9, ls=(0, (6, 3)), zorder=7.5)

    # Axes cosmetics
    for sp in ax.spines.values():
        sp.set_linewidth(0.8)
    ax.tick_params(labelsize=7, direction="out", length=3, right=True, labelright=True)
    ax.set_ylabel("Elevation (m amsl)" if datum == "elevation" else "Depth below ground (m)", fontsize=8)
    ax.set_xlabel("Distance along section (m)", fontsize=8)
    if "grid" not in hide:
        ax.grid(True, color="#D9DEE5", lw=0.35, zorder=0)
    ax.set_axisbelow(True)
    v = np.asarray(line.vertices, float)
    d = v[-1] - v[0]
    for x, name, way in ((s0, ends(line)[0], compass(*-d)), (s1, ends(line)[1], compass(*d))):
        ax.annotate(name, (x, 1), xycoords=("data", "axes fraction"), xytext=(0, 15), textcoords="offset points", fontsize=10.5,
                    fontweight="bold", ha="center", va="bottom", color=ACCENT)
        ax.annotate(way, (x, 1), xycoords=("data", "axes fraction"), xytext=(0, 4), textcoords="offset points", fontsize=6.6,
                    ha="center", va="bottom", color="#555555")
    for x, z, text in notes:
        ax.annotate(text, (x, z), xytext=(16, 20), textcoords="offset points", fontsize=6.6, color=INK, zorder=11,
                    ha="left", va="bottom", bbox=dict(facecolor="#FFFBE8", edgecolor="#8A6D1B", lw=0.6, boxstyle="round,pad=0.3"),
                    arrowprops=dict(arrowstyle="-|>", color="#8A6D1B", lw=0.8, shrinkB=0))
    ax.text(0.99, 0.015, f"Vertical exaggeration ×{ve:g}", transform=ax.transAxes, fontsize=7,
            ha="right", va="bottom", color="#555555", zorder=10,
            bbox=dict(facecolor="white", edgecolor="none", pad=1.5, alpha=0.9))

    if plan:                     # location map and legend at the side
        sx = W - m - side_w
        map_h = side_w * 0.85
        _location_map(project, line, axes_mm(sx + 4, by, side_w - 4, map_h))
        _section_legend(fig, axes_mm, legend, used, sx + 4, by + map_h + 8, side_w - 4, wl=water, patterns=patterns)
    else:
        _legend_below(axes_mm, legend, used, bx, by + bh_ + 18, bw, across, water, patterns)

    fax = axes_mm(m, H - m - 5, W - 2 * m, 5)
    fax.set_axis_off()
    how = ("layers cut from the 3D model" if model is not None else "units joined by sequence and elevation; unmatched units pinch out "
           "half-way")
    fax.text(0, 0.5, f"LithoLog Studio {__version__}. The ground between boreholes is interpretation: {how}.", fontsize=5.2, color="#777777",
             va="center")
    fig.main_ax, fig.kind, fig.line = ax, "section", line        # for measuring and notes in the Studio
    return fig


def _projected_trace(line, st, bh, datum):
    """(distance along the section, elevation) down an inclined hole."""
    p = bh.path(np.linspace(0, bh.depth, 40))
    v = np.asarray(line.vertices, float)
    cum = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(v, axis=0).T))])
    k = int(np.clip(np.searchsorted(cum, st.s, side="right") - 1, 0, len(v) - 2))
    d = v[k + 1] - v[k]
    d = d / (np.hypot(*d) or 1.0)
    z = p[:, 2] - (0.0 if datum == "elevation" and bh.has_elevation else p[0, 2])
    return np.column_stack([st.s + (p[:, :2] - p[0, :2]) @ d, z])


def _nice_ve(v):
    """Largest 'round' exaggeration not above v (so the section fits the box)."""
    nice = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 75, 80, 100,
            120, 150, 200, 250, 300, 400, 500, 750, 1000]
    return float(max([n for n in nice if n <= v] or [1]))


def _location_map(project, line, ax):
    b = project.boreholes.dropna(subset=["x", "y"])
    ax.scatter(b["x"], b["y"], s=5, color="#9A9A9A", zorder=2, lw=0)
    v = np.asarray(line.vertices, float)
    ax.plot(v[:, 0], v[:, 1], color="#C0392B", lw=1.2, zorder=3)
    ids = [st.id for st in line.stations]
    sel = b[b["borehole_id"].isin(ids)]
    ax.scatter(sel["x"], sel["y"], s=12, color="#C0392B", zorder=4, lw=0)
    start = line.name.split("-")[0].strip() or "A"
    end = line.name.split("-")[-1].strip() if "-" in line.name else "A'"
    away = v[[0, -1]] - v[[-1, 0]]
    away = away / np.maximum(np.hypot(*away.T)[:, None], 1e-9)          # each letter beyond its end of the line
    for text, at, d in ((start, v[0], away[0]), (end, v[-1], away[1])):
        ax.annotate(text, at, xytext=tuple(9 * d), textcoords="offset points", fontsize=8,
                    fontweight="bold", color="#C0392B", ha="center", va="center", path_effects=halo())
    if len(ids) <= 12:
        side = np.array([-away[1][1], away[1][0]])                       # names to one side of the line
        side = side if side[0] >= 0 else -side
        for _, r in sel.iterrows():
            ax.annotate(r["borehole_id"], (r["x"], r["y"]), xytext=tuple(4 * side), textcoords="offset points",
                        fontsize=5, color="#444444", ha="left", va="center", path_effects=halo(1.5))
    ax.margins(0.16)
    ax.set_aspect("equal", adjustable="datalim")
    ax.tick_params(labelsize=5)
    ax.ticklabel_format(useOffset=False, style="plain")
    for lbl in ax.get_xticklabels():
        lbl.set_rotation(30)
    ax.set_title("Location plan", fontsize=7.5, fontweight="bold", loc="left")
    ax.grid(True, color="#EEEEEE", lw=0.3)
    ax.annotate("N", xy=(0.95, 1.17), xytext=(0.95, 1.03), xycoords="axes fraction", annotation_clip=False,
                arrowprops=dict(arrowstyle="-|>", color=INK, lw=0.8), ha="center", va="bottom", fontsize=7,
                fontweight="bold")


def _legend_below(axes_mm, legend, codes, x, y, w, across, wl, patterns):
    """The legend in rows under the section."""
    items = [("lith", c) for c in codes] + [("base", "Base of drilling")] + ([("water", "Water level")] if wl else [])
    cw = w / across
    h = 7.4 * math.ceil(len(items) / across)
    ax = axes_mm(x, y, w, h)
    ax.set_xlim(0, w), ax.set_ylim(h, 0), ax.set_axis_off()
    for i, (kind, val) in enumerate(items):
        row, col = divmod(i, across)
        x0, y0 = col * cw, row * 7.4
        if kind == "lith":
            sub = axes_mm(x + x0, y + y0 + 0.6, 11, 5)
            sub.set_xlim(0, 1), sub.set_ylim(5, 0), sub.set_axis_off()
            lt = legend.get(val)
            draw_interval(sub, 0, 1, 0, 5, lt if patterns else replace(lt, pattern="blank"), lw=0.35)
            val = lt.name
        elif kind == "water":
            ax.plot([x0, x0 + 11], [y0 + 3.1] * 2, color=WATER, lw=1.1, ls=(0, (6, 3)))
        else:
            ax.plot([x0, x0 + 11], [y0 + 3.1] * 2, color="#555555", lw=0.7, ls=(0, (4, 2)))
        ax.text(x0 + 13, y0 + 3.1, val, fontsize=6.4, va="center", color=INK)


def _section_legend(fig, axes_mm, legend, codes, x, y, w, wl=False, patterns=True):
    rows = len(codes) + (1 if wl else 0) + 2
    h = 6 + rows * 6.2
    ax = axes_mm(x, y, w, h)
    ax.set_xlim(0, w), ax.set_ylim(h, 0), ax.set_axis_off()
    ax.text(0, 2.5, "Legend", fontsize=7.5, fontweight="bold", va="center")
    for i, code in enumerate(codes):
        y0 = 6 + i * 6.2
        sub = axes_mm(x, y + y0, 10, 4.6)
        sub.set_xlim(0, 1), sub.set_ylim(4.6, 0), sub.set_axis_off()
        lt = legend.get(code)
        draw_interval(sub, 0, 1, 0, 4.6, lt if patterns else replace(lt, pattern="blank"), lw=0.35)
        ax.text(12, y0 + 2.3, lt.name, fontsize=6.3, va="center")
    y0 = 6 + len(codes) * 6.2
    ax.plot([0, 10], [y0 + 2.3] * 2, color="#5A3E1B", lw=1.4)
    ax.text(12, y0 + 2.3, "Ground surface (collars)", fontsize=6.3, va="center")
    y0 += 6.2
    ax.plot([0, 10], [y0 + 2.3] * 2, color="#555555", lw=0.6, ls=(0, (4, 2)))
    ax.text(12, y0 + 2.3, "Base of drilling", fontsize=6.3, va="center")
    if wl:
        y0 += 6.2
        ax.plot([0, 10], [y0 + 2.3] * 2, color=WATER, lw=0.9, ls=(0, (6, 3)))
        ax.text(12, y0 + 2.3, "Water level", fontsize=6.3, va="center")


def save_section(project, line, path, dpi=200, **kw) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig = section_figure(project, line, **kw)
    fig.savefig(path, dpi=dpi)
    plt.close(fig)
    return path
