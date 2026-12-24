"""Printable borehole strip logs (A4 portrait, PDF/PNG/SVG).

Page layout, top to bottom: header block, track titles, the log body
(depth | elevation | lithology | description | well | downhole curves),
legend, footer. All positions are in millimetres on the page.
"""

from __future__ import annotations

import math
import textwrap
from dataclasses import dataclass, replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from matplotlib.patches import Polygon, Rectangle  # noqa: E402

from . import __version__  # noqa: E402
from .patterns import Legend, draw_interval  # noqa: E402
from .project import Borehole  # noqa: E402
from .style import banner, publication_style  # noqa: E402

PT_MM = 25.4 / 72  # one typographic point in mm
INK = "#1E1E1E"
GRID = "#D5D5D5"
ACCENT = "#1F3A5F"
WATER = "#1F77B4"
PAPER = {"A4": (210.0, 297.0), "A4 landscape": (297.0, 210.0), "A3": (297.0, 420.0), "A3 landscape": (420.0, 297.0)}
FOOT = 3.280839895
TEST_COLORS = {"rec": ("#0F8B7C", "#CFEFEA"), "rqd": ("#D97A00", "#FCE6C6"), "spt": ("#8A4B2D", "#EBCDB9")}
CURVE_COLORS = ["#B8433A", "#2E6F9E", "#3C8C4F"]


@dataclass
class Style:
    page_w: float = 210.0
    page_h: float = 297.0
    margin: float = 10.0
    header_h: float = 36.0
    title_h: float = 9.0
    scale_h: float = 4.2        # numbers of the test and curve tracks, under their titles
    legend_h: float = 27.0
    footer_h: float = 6.0
    depth_w: float = 12.0
    elev_w: float = 14.0
    lith_w: float = 24.0
    well_w: float = 26.0
    curve_w: float = 24.0
    geotech_w: float = 22.0
    max_curves: int = 3
    font: str = ""              # a font name; blank = Times New Roman
    desc_size: float = 7.8
    project_name: str = ""
    hide: tuple = ()            # tracks left out: elev, desc, spt, rec, rqd, well or curve:<name>
    unit: str = "m"             # "m" or "ft" for depths
    patterns: bool = True       # rock patterns over the colours
    grid: bool = True
    water: bool = True          # water levels in the well track
    legend: bool = True
    scale: float | None = None  # 1:scale; None fits the hole on one page

    def on_page(self, page: str) -> Style:
        """The same style on another paper: A4, A4 landscape, A3 or A3 landscape."""
        w, h = PAPER[page]
        return replace(self, page_w=w, page_h=h)

    @property
    def body_h(self) -> float:
        """Height of the log itself, mm."""
        return (self.page_h - 2 * self.margin - self.footer_h - self.header_h - self.title_h - self.scale_h - 2
                - (self.legend_h + 3 if self.legend else 0))


def _nice_step(span: float, target: int = 12) -> float:
    raw = span / target
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


class _Page:
    """Helper that places axes by millimetre coordinates measured from the top-left."""

    def __init__(self, style: Style):
        self.s = style
        self.fig = plt.figure(figsize=(style.page_w / 25.4, style.page_h / 25.4))

    def axes(self, x, y, w, h, xlim=(0, 1), ylim=None):
        s = self.s
        ax = self.fig.add_axes([x / s.page_w, 1 - (y + h) / s.page_h, w / s.page_w, h / s.page_h])
        ax.set_xlim(*xlim)
        ax.set_ylim(*(ylim if ylim is not None else (h, 0)))  # default: mm, y downward
        ax.set_axis_off()
        return ax


def striplog_pages(bh: Borehole, legend: Legend, style: Style | None = None,
                   metres_per_page: float | None = None):
    """Yield one matplotlib Figure per page for a borehole."""
    s = style or Style()
    total = bh.depth or 1.0
    if s.scale and not metres_per_page:
        metres_per_page = s.body_h * s.scale / 1000
    if metres_per_page and metres_per_page > 0:
        n = max(1, math.ceil(total / metres_per_page - 1e-9))
        span = metres_per_page
    else:
        n, span = 1, _nice_top(total * _unit(s)) / _unit(s)
    for i in range(n):
        yield _draw_page(bh, legend, s, i * span, (i + 1) * span, i + 1, n)


def _unit(s: Style) -> float:
    return FOOT if s.unit == "ft" else 1.0


def tracks(bh: Borehole) -> dict:
    """The tracks this borehole has data for, by key, with their names."""
    out = {}
    if bh.has_elevation:
        out["elev"] = "Elevation"
    out["desc"] = "Description"
    gt = bh.geotech
    if len(gt):
        for key, cols, name in (("spt", ("spt_n", "n60"), "SPT N60" if _has_n60(gt) else "SPT N"), ("rec", ("recovery",), "Core recovery"),
                                ("rqd", ("rqd",), "RQD")):
            if any(c in gt.columns and gt[c].notna().any() for c in cols):
                out[key] = name
    if len(bh.construction) or len(bh.water_levels.dropna(subset=["depth"])):
        out["well"] = "Well construction"
    if len(bh.downhole):
        for p in dict.fromkeys(bh.downhole.dropna(subset=["depth", "value"])["parameter"].astype(str)):
            out[f"curve:{p}"] = p
    return out


def _nice_top(depth: float) -> float:
    step = _nice_step(depth, 10)
    return math.ceil(depth / step - 1e-9) * step


def save_striplog(bh: Borehole, legend: Legend, path, style: Style | None = None,
                  metres_per_page: float | None = None, dpi: int = 200) -> list[Path]:
    """Save a strip log. PDF gets all pages in one file; PNG/SVG get one file per page."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    figs = list(striplog_pages(bh, legend, style, metres_per_page))
    out = []
    if path.suffix.lower() == ".pdf":
        with PdfPages(path) as pdf:
            for f in figs:
                pdf.savefig(f)
        out.append(path)
    else:
        for i, f in enumerate(figs, 1):
            p = path if len(figs) == 1 else path.with_name(f"{path.stem}_p{i}{path.suffix}")
            f.savefig(p, dpi=dpi)
            out.append(p)
    for f in figs:
        plt.close(f)
    return out


# ---------------------------------------------------------------------------


def _draw_page(bh, legend, s: Style, top, bottom, page_no, n_pages):
    with publication_style():
        if s.font:
            plt.rcParams["font.family"] = s.font
        fig = _page_figure(bh, legend, s, top, bottom, page_no, n_pages)
        fig.canvas.draw()
    return fig


def _page_figure(bh, legend, s: Style, top, bottom, page_no, n_pages):
    pg = _Page(s)
    fig = pg.fig

    there = [k for k in tracks(bh) if k not in s.hide]
    params = [k.split(":", 1)[1] for k in there if k.startswith("curve:")][: s.max_curves]

    # Track widths: when many tracks share the page, the test and curve tracks give way to the description.
    usable = s.page_w - 2 * s.margin
    size = {"depth": s.depth_w, "elev": s.elev_w, "lith": s.lith_w, "spt": s.geotech_w, "rec": s.geotech_w, "rqd": s.geotech_w,
            "well": s.well_w}
    keys = ["depth"] + [k for k in ("elev",) if k in there] + ["lith"]
    tests = [k for k in ("spt", "rec", "rqd", "well") if k in there] + [f"curve:{p}" for p in params]
    fixed = sum(size[k] for k in keys)
    wide = {k: size.get(k, s.curve_w) for k in tests}
    least = 42.0 if "desc" in there else 0.0
    if tests and fixed + sum(wide.values()) + least > usable:
        k0 = max(0.45, (usable - fixed - least) / sum(wide.values()))
        wide = {k: w * k0 for k, w in wide.items()}
    left = usable - fixed - sum(wide.values())
    widths = [(k, size[k]) for k in keys]
    if "desc" in there:
        widths.append(("desc", left))
        widths += list(wide.items())
    elif tests:                                  # no description: the others share the page
        grow = min(1.9, 1 + left / sum(wide.values()))
        widths += [(k, w * grow) for k, w in wide.items()]

    y_title = s.margin + s.header_h + 2
    y_body = y_title + s.title_h + s.scale_h
    body_h = s.body_h
    ylim = (bottom, top)

    _header(pg, bh, s, page_no, n_pages)

    x = s.margin
    axes, scales = {}, {}
    for key, w in widths:
        axes[key] = pg.axes(x, y_body, w, body_h, ylim=ylim)
        tax = pg.axes(x, y_title, w, s.title_h + s.scale_h)
        tax.add_patch(Rectangle((0, 0), 1, s.title_h, facecolor="#E6EEF7", edgecolor="none"))
        tax.add_patch(Rectangle((0, 0), 1, s.title_h + s.scale_h, facecolor="none", edgecolor=INK, lw=0.6, clip_on=False))
        _track_title(tax, key, bh, s)
        scales[key] = tax
        x += w

    u = _unit(s)
    step = _nice_step((bottom - top) * u, 12)
    ticks = np.arange(math.ceil(top * u / step - 1e-9) * step, bottom * u + 1e-9, step) / u
    for key, ax in axes.items():
        ax.add_patch(Rectangle((0, 0), 1, 1, transform=ax.transAxes, facecolor="none", edgecolor=INK, lw=0.6, zorder=6, clip_on=False))
        if s.grid and key not in ("depth", "elev", "lith", "desc"):
            for t in ticks:
                ax.axhline(t, color=GRID, lw=0.35, zorder=0)

    _depth_track(axes["depth"], ticks, step / u, top, bottom, lambda d: round(d * u, 2))
    if "elev" in axes:
        _depth_track(axes["elev"], ticks, step / u, top, bottom, lambda d: round((bh.elevation - d) * u, 2))
    _lith_track(axes["lith"], bh, legend, top, bottom, s.patterns)
    if "desc" in axes:
        _desc_track(pg, axes["desc"], bh, legend, top, bottom, s, dict(widths)["desc"], y_body, body_h)
    for key, cols in (("spt", ("n60",) if _has_n60(bh.geotech) else ("spt_n",)), ("rec", ("recovery",)), ("rqd", ("rqd",))):
        if key in axes:
            _test_track(axes[key], scales[key], bh, cols[0], key, top, bottom, s)
    if "well" in axes:
        _well_track(axes["well"], bh, top, bottom, s.water, u)
    for i, p in enumerate(params):
        _curve_track(axes[f"curve:{p}"], scales[f"curve:{p}"], bh, p, CURVE_COLORS[i % len(CURVE_COLORS)], s)

    if s.legend:
        _legend(pg, bh, legend, s, y_body + body_h + 3)
    scale = (bottom - top) * 1000 / body_h
    foot = pg.axes(s.margin, s.page_h - s.margin - s.footer_h, usable, s.footer_h)
    foot.text(0, s.footer_h * 0.6, f"LithoLog Studio {__version__}",
              fontsize=7, color="#777777", va="center")
    foot.text(0.5, s.footer_h * 0.6, f"Vertical scale " + (f"1:{scale:,.0f}" if s.scale else f"≈ 1:{_round_scale(scale):,}"),
              fontsize=7, color="#777777", va="center", ha="center")
    foot.text(1, s.footer_h * 0.6, f"Page {page_no} of {n_pages}",
              fontsize=7, color="#777777", va="center", ha="right")
    return fig


def _round_scale(v):
    mag = 10 ** max(0, math.floor(math.log10(v)) - 1)
    return int(round(v / mag) * mag)


def _header(pg: _Page, bh: Borehole, s: Style, page_no, n_pages):
    w = s.page_w - 2 * s.margin
    ax = pg.axes(s.margin, s.margin, w, s.header_h, xlim=(0, w))
    head = pg.axes(s.margin, s.margin, w, 9)
    banner(head, w, 9, "Borehole log", bh.id, s.project_name, 15)

    u = _unit(s)
    fields = []
    if pd.notna(bh.x) and pd.notna(bh.y):
        fields += [("X / Easting", _num(bh.x)), ("Y / Northing", _num(bh.y))]
    if bh.has_elevation:
        fields.append(("Ground elevation", f"{bh.elevation * u:.2f} {s.unit} amsl"))
    fields.append(("Total depth", f"{round(bh.depth * u, 2):g} {s.unit} bgl"))
    wl = bh.water_levels.dropna(subset=["depth"])
    if len(wl):
        last = wl.sort_values("date", na_position="first", kind="stable").iloc[-1]
        date = f" ({last['date']:%d-%m-%Y})" if pd.notna(last["date"]) else ""
        fields.append(("Water level", f"{round(last['depth'] * u, 2):g} {s.unit} bgl{date}"))
    for k, v in bh.info.items():
        if isinstance(v, pd.Timestamp):
            v = f"{v:%d-%m-%Y}"
        fields.append((str(k).replace("_", " ").capitalize(), str(v)))

    cols, rows = 3, 4
    cw = w / cols
    for i, (k, v) in enumerate(fields[: cols * rows]):
        c, r = divmod(i, rows)
        yy = 14 + r * 5.6
        ax.text(3 + c * cw, yy, f"{k}:", fontsize=8, color="#555555", va="center")
        ax.text(3 + c * cw + 25, yy, _clip(v, 30), fontsize=8.4, color=INK, va="center")


def _num(v):
    return f"{v:.6f}" if abs(v) < 400 else f"{v:,.1f}"


def _clip(text, n):
    text = str(text)
    return text if len(text) <= n else text[: n - 1] + "…"


def _track_title(ax, key, bh, s):
    h = s.title_h
    titles = {"depth": f"Depth\n({s.unit} bgl)", "elev": f"Elev.\n({s.unit} amsl)", "lith": "Lithology",
              "desc": "Description", "well": "Well\nconstruction",
              "spt": ("SPT N60" if _has_n60(bh.geotech) else "SPT N, field") + "\n(blows/30 cm)", "rec": "Recovery\n(%)", "rqd": "RQD\n(%)"}
    if key.startswith("curve:"):
        p = key.split(":", 1)[1]
        unit = bh.downhole.loc[bh.downhole["parameter"].astype(str) == p, "unit"].dropna()
        label = p + (f"\n({unit.iloc[0]})" if len(unit) else "")
    else:
        label = titles.get(key, key)
    w = ax.get_position().width * s.page_w
    size = min(8.0, max(5.2, (w - 1.0) / (max(map(len, label.split("\n"))) * PT_MM * 0.56)))
    ax.text(0.5, h / 2, label, ha="center", va="center", fontsize=size, fontweight="bold",
            color=INK, linespacing=1.1)


def _has_n60(gt) -> bool:
    return "n60" in gt.columns and gt["n60"].notna().any()


def _scale(tax, s: Style, at, color, lo, hi):
    """Numbers of a track under its title; ``at``: the values to write."""
    w = max(tax.get_position().width * s.page_w, 1.0)
    size = 6.6 if w > 17 else 5.6
    room = max(2, int(w / (size * PT_MM * 0.62 * max(len(f"{v:g}") for v in at) + 1.2)))
    if len(at) > room:
        at = [at[0], at[-1]]
    for v in at:
        x = (v - lo) / (hi - lo)
        ha = "left" if x < 0.08 else "right" if x > 0.92 else "center"
        tax.text(min(max(x, 0.03), 0.97), s.title_h + s.scale_h * 0.52, f"{v:g}", ha=ha, va="center", fontsize=size, color=color)
        tax.plot([x, x], [s.title_h + s.scale_h * 0.84, s.title_h + s.scale_h], color=INK, lw=0.4, clip_on=False)


def _test_track(ax, tax, bh, col, key, top, bottom, s: Style):
    """SPT, core recovery or RQD of each tested interval as a filled step."""
    line, fill = TEST_COLORS[key]
    d = bh.geotech.dropna(subset=[col, "from"]).sort_values("from")
    hi = 100.0 if key != "spt" else 50.0 if float(d[col].max()) <= 50 else 100.0
    grid = (0, 20, 40, 60, 80, 100) if hi == 100 else (0, 10, 20, 30, 40, 50)
    ax.set_xlim(0, hi)
    if s.grid:
        for v in grid[1:-1]:
            ax.axvline(v, color=GRID, lw=0.35, zorder=0)
    _scale(tax, s, list(grid), INK, 0, hi)
    last = None                                   # the end of the interval before, and its value
    for f, t, v in zip(d["from"], d["to"], d[col]):
        f = float(f)
        t = float(t) if pd.notna(t) and t > f else f + (0.45 if key == "spt" else 1.0)
        if t <= top or f >= bottom:
            continue
        over = float(v) > hi
        x, a, b = min(float(v), hi), max(f, top), min(t, bottom)
        if key == "spt":                          # a test stands alone, so it is a bar with its number
            h = max(b - a, (bottom - top) * 0.008)
            ax.add_patch(Rectangle((0, (a + b - h) / 2), x, h, facecolor=line, edgecolor="none", zorder=2))
            right = x > 0.72 * hi
            ax.text(x + (-0.03 if right else 0.03) * hi, (a + b) / 2, f"{v:g}" + ("+" if over else ""), va="center", ha="right" if right else "left",
                    fontsize=6.4, color="white" if right else INK, zorder=3)
            continue
        ax.add_patch(Rectangle((0, a), x, b - a, facecolor=fill, edgecolor="none", zorder=1))
        if last is not None and abs(last[0] - a) < 1e-6:
            ax.plot([last[1], x], [a, a], color=line, lw=0.9, zorder=3, solid_capstyle="projecting")
        else:
            ax.plot([0, x], [a, a], color=line, lw=0.9, zorder=3)
            if last is not None:
                ax.plot([0, last[1]], [last[0]] * 2, color=line, lw=0.9, zorder=3)
        ax.plot([x, x], [a, b], color=line, lw=0.9, zorder=3)
        last = b, x
    if last is not None:
        ax.plot([0, last[1]], [last[0]] * 2, color=line, lw=0.9, zorder=3)


def _depth_track(ax, ticks, step, top, bottom, label_fn):
    minor = step / 5
    for t in np.arange(math.ceil(top / minor) * minor, bottom + 1e-9, minor):
        ax.plot([0.82, 1], [t, t], color=INK, lw=0.35)
    for t in ticks:
        ax.plot([0.62, 1], [t, t], color=INK, lw=0.6)
        va = "top" if abs(t - top) < 1e-9 else "bottom" if abs(t - bottom) < 1e-9 else "center"
        gap = {"top": 1, "bottom": -1, "center": 0}[va] * 0.004 * (bottom - top)      # clear of the frame
        ax.text(0.57, t + gap, f"{label_fn(t):g}", ha="right", va=va, fontsize=7.4, color=INK)


def _lith_track(ax, bh, legend, top, bottom, patterns=True):
    for _, r in bh.lithology.iterrows():
        f, t = r["from"], r["to"]
        if pd.isna(f) or pd.isna(t) or t <= f or t < top or f > bottom:
            continue
        lt = legend.get(r["code"])
        draw_interval(ax, 0, 1, max(f, top), min(t, bottom), lt if patterns else replace(lt, pattern="blank"))
        if r["code"] not in legend:
            ax.text(0.5, (max(f, top) + min(t, bottom)) / 2, "?", ha="center", va="center",
                    fontsize=8, color="#AA0000", zorder=5)


def _desc_track(pg, ax, bh, legend, top, bottom, s: Style, width_mm, y_body, body_h):
    """Descriptions next to their interval; labels are pushed apart when intervals are thin."""
    # Work in mm inside the description track.
    x0 = ax.get_position().x0 * s.page_w
    mm = pg.axes(x0, y_body, width_mm, body_h, xlim=(0, width_mm))
    to_mm = lambda d: (d - top) / (bottom - top) * body_h  # noqa: E731

    line_h = s.desc_size * PT_MM * 1.22
    chars = max(10, int((width_mm - 7) / (s.desc_size * PT_MM * 0.44)))
    items = []
    for _, r in bh.lithology.iterrows():
        f, t = r["from"], r["to"]
        if pd.isna(f) or pd.isna(t) or t <= f or t < top or f > bottom:
            continue
        lt = legend.get(r["code"])
        desc = r["description"] if isinstance(r["description"], str) and r["description"].strip() else lt.name
        head = f"{round(f * _unit(s), 2):g}-{round(t * _unit(s), 2):g} {s.unit}"
        lines = textwrap.wrap(f"{head}  {desc}", chars)[:4]
        mid = to_mm((max(f, top) + min(t, bottom)) / 2)
        mm.plot([0, 1.2], [to_mm(max(f, top))] * 2, color=INK, lw=0.4)
        items.append([mid, len(lines) * line_h, lines, head])

    # De-overlap: push down, then pull up from the bottom edge.
    gap = 0.6
    tops = []
    for mid, h, _, _ in items:
        t = max(mid - h / 2, (tops[-1][1] + gap) if tops else 1.4)
        tops.append([t, t + h])
    limit = body_h - 0.5
    for i in range(len(tops) - 1, -1, -1):
        over = tops[i][1] - (limit if i == len(tops) - 1 else tops[i + 1][0] - gap)
        if over > 0:
            tops[i][0] -= over
            tops[i][1] -= over

    for (mid, h, lines, head), (t, b) in zip(items, tops):
        cy = (t + b) / 2
        if abs(cy - mid) > 0.3:
            mm.plot([1.2, 3.2, 4.4], [mid, mid, cy], color="#888888", lw=0.35)
        for j, line in enumerate(lines):
            y = t + (j + 0.5) * line_h
            if j == 0 and line.startswith(head):
                h_txt = mm.text(5, y, head, fontsize=s.desc_size, va="center", color=ACCENT,
                                fontweight="bold")
                off = _text_width_mm(h_txt, mm) + s.desc_size * PT_MM * 0.8
                mm.text(5 + off, y, line[len(head):].strip(), fontsize=s.desc_size, va="center", color=INK)
            else:
                mm.text(5, y, line, fontsize=s.desc_size, va="center", color=INK)


def _text_width_mm(text, ax) -> float:
    """Rendered width of a text artist in the axes' x units (mm here)."""
    renderer = ax.figure.canvas.get_renderer()
    bb = text.get_window_extent(renderer).transformed(ax.transData.inverted())
    return abs(bb.x1 - bb.x0)


def _well_track(ax, bh, top, bottom, water=True, unit=1.0):
    ax.set_xlim(-1, 1)
    con = bh.construction.dropna(subset=["from", "to"])
    diam = [d for d in con["diameter"] if pd.notna(d)]
    # Drawn hole is always wider than the widest pipe so the annulus (seal, pack) shows.
    given = bh.info.get("diameter")
    given = float(given) if isinstance(given, (int, float)) and given > 0 else 0.0
    hole_d = max(given, max(diam) * 1.35 if diam else 0.0) or 200.0
    half = lambda d: 0.78 * (d / hole_d) if pd.notna(d) else 0.5  # noqa: E731
    H = 0.78
    td = bh.depth
    if td <= top:
        return
    b = min(td, bottom)
    # Borehole wall
    ax.add_patch(Rectangle((-H, top), 2 * H, b - top, facecolor="#FAFAF7", edgecolor="none", zorder=1))
    ax.plot([-H, -H], [top, b], color="#6B5B4B", lw=0.8, zorder=3)
    ax.plot([H, H], [top, b], color="#6B5B4B", lw=0.8, zorder=3)
    if td <= bottom:
        ax.plot([-H, H], [td, td], color="#6B5B4B", lw=0.8, zorder=3)

    def clip(r):
        return max(r["from"], top), min(r["to"], bottom)

    for _, r in con.iterrows():  # annulus fills first
        f, t = clip(r)
        if t <= f:
            continue
        if r["element"] == "gravel_pack":
            ax.add_patch(Rectangle((-H, f), 2 * H, t - f, facecolor="#F1DDB0", edgecolor="none", zorder=1.5))
            ys = np.arange(math.floor(f), t, max((bottom - top) / 150, 0.05))
            for k, y in enumerate(ys):
                xs = np.arange(-H + 0.08 + (0.07 if k % 2 else 0), H, 0.16)
                ax.scatter(xs, np.full_like(xs, y), s=0.8, color="#8A6D3B", zorder=1.6, lw=0)
        elif r["element"] == "seal":
            ax.add_patch(Rectangle((-H, f), 2 * H, t - f, facecolor="#9E9E9E", edgecolor="none",
                                   hatch="xxxx", zorder=1.5, lw=0))
    for _, r in con.iterrows():  # then pipes
        f, t = clip(r)
        if t <= f or r["element"] in ("gravel_pack", "seal", "open_hole"):
            continue
        h = half(r["diameter"]) if pd.notna(r["diameter"]) else 0.5
        ax.add_patch(Rectangle((-h, f), 2 * h, t - f, facecolor="white", edgecolor="none", zorder=2))
        if r["element"] == "screen":
            for side in (-h, h):
                ax.plot([side, side], [f, t], color=INK, lw=1.3, ls=(0, (2, 1.2)), zorder=4)
            for y in np.arange(f, t, max((bottom - top) / 110, 0.05)):
                ax.plot([-h + 0.05, -h + 0.25], [y, y], color=INK, lw=0.4, zorder=4)
                ax.plot([h - 0.25, h - 0.05], [y, y], color=INK, lw=0.4, zorder=4)
        else:
            for side in (-h, h):
                ax.plot([side, side], [f, t], color=INK, lw=1.3, zorder=4)
    # Water levels (latest drawn boldest)
    wl = bh.water_levels.dropna(subset=["depth"])
    if not water:
        return
    for i, (_, r) in enumerate(wl.tail(3).iloc[::-1].iterrows()):
        d = r["depth"]
        if not top <= d <= bottom:
            continue
        alpha = 1.0 if i == 0 else 0.45
        ax.plot([-H, H], [d, d], color=WATER, lw=0.9, alpha=alpha, zorder=5)
        tri_h = (bottom - top) * 0.012
        ax.add_patch(Polygon([[-0.12, d - tri_h], [0.12, d - tri_h], [0, d]], closed=True,
                             facecolor=WATER, edgecolor="none", alpha=alpha, zorder=6))
        if i == 0:
            ax.text(0, d + tri_h * 0.4, f"{round(d * unit, 2):g}", fontsize=7, color=WATER, ha="center", va="top",
                    zorder=6, bbox=dict(facecolor="white", edgecolor="none", pad=0.4, alpha=0.85))


def _curve_track(ax, tax, bh, param, color, s: Style):
    d = bh.downhole
    d = d[(d["parameter"].astype(str) == param)].dropna(subset=["depth", "value"]).sort_values("depth")
    if d.empty:
        return
    lo, hi = d["value"].min(), d["value"].max()
    pad = (hi - lo) * 0.08 or max(abs(hi) * 0.1, 1)
    ax.set_xlim(lo - pad, hi + pad)
    if s.grid:
        for v in np.linspace(lo, hi, 3):
            ax.axvline(v, color=GRID, lw=0.35, zorder=0)
    style = dict(color=color, lw=0.9, zorder=3)
    if len(d) <= 40:
        style.update(marker="o", ms=1.8)
    ax.plot(d["value"], d["depth"], **style)
    _scale(tax, s, [float(f"{lo:.3g}"), float(f"{hi:.3g}")], color, lo - pad, hi + pad)


def _legend(pg: _Page, bh, legend, s: Style, y):
    """Lithologies used in this log, then well symbols, three to a row."""
    w = s.page_w - 2 * s.margin
    ax = pg.axes(s.margin, y, w, s.legend_h, xlim=(0, w))
    ax.add_patch(Rectangle((0, 0), w, s.legend_h, facecolor="white", edgecolor=INK, lw=0.6, clip_on=False))
    ax.text(2, 3, "Legend", fontsize=8.5, fontweight="bold", va="center", color=INK)

    items = [("lith", c) for c in dict.fromkeys(c for c in bh.lithology["code"] if c)]
    if s.water and "well" not in s.hide and len(bh.water_levels.dropna(subset=["depth"])):
        items.append(("water", f"Water level ({s.unit} bgl)"))
    elems = set(bh.construction["element"]) if "well" not in s.hide else set()
    for e, label in (("casing", "Casing"), ("screen", "Screen / slotted pipe"),
                     ("gravel_pack", "Gravel pack"), ("seal", "Seal / grout")):
        if e in elems:
            items.append((e, label))

    cols, rows = 3, 5
    if len(items) > cols * rows:  # keep every lithology; drop well symbols first
        liths = [i for i in items if i[0] == "lith"]
        items = (liths + [i for i in items if i[0] != "lith"])[: cols * rows]
    cw = (w - 4) / cols
    sw, sh = 9.0, 3.3
    for i, (kind, val) in enumerate(items):
        r, c = divmod(i, cols)
        x0, y0 = 2 + c * cw, 5.5 + r * 4.2
        sx = x0 + sw / 2
        label = val
        if kind == "lith":
            lt = legend.get(val)
            sub = pg.axes(s.margin + x0, y + y0, sw, sh, xlim=(0, 1), ylim=(sh, 0))
            draw_interval(sub, 0, 1, 0, sh, lt if s.patterns else replace(lt, pattern="blank"), lw=0.4)
            label = f"{lt.name} ({val})"
        elif kind == "water":
            ax.plot([x0, x0 + sw], [y0 + sh / 2] * 2, color=WATER, lw=0.9)
            ax.add_patch(Polygon([[sx - 1, y0 + 0.4], [sx + 1, y0 + 0.4], [sx, y0 + sh / 2]],
                                 facecolor=WATER, edgecolor="none"))
        elif kind in ("casing", "screen"):
            ls = "-" if kind == "casing" else (0, (2, 1.2))
            for dx in (-1.5, 1.5):
                ax.plot([sx + dx, sx + dx], [y0, y0 + sh], color=INK, lw=1.2, ls=ls)
        elif kind == "gravel_pack":
            ax.add_patch(Rectangle((x0, y0), sw, sh, facecolor="#F1DDB0", edgecolor=INK, lw=0.4))
        elif kind == "seal":
            ax.add_patch(Rectangle((x0, y0), sw, sh, facecolor="#9E9E9E", edgecolor=INK,
                                   lw=0.4, hatch="xxxx"))
        ax.text(x0 + sw + 1.5, y0 + sh / 2, _clip(label, 44), fontsize=7.4, va="center", color=INK)
