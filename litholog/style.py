"""One look for every printed figure: Times New Roman, plain white pages, navy headings."""

from __future__ import annotations

import functools

import matplotlib
from matplotlib import font_manager

NAVY = "#1F3A5F"
INK = "#1E1E1E"
SERIF = ("Times New Roman", "Liberation Serif", "Tinos", "STIXGeneral", "DejaVu Serif")


def publication_style():
    """Context for figures in a paper's typeface: Times New Roman, or the nearest serif installed."""
    have = {f.name for f in font_manager.fontManager.ttflist}
    # Named fonts, not the "serif" alias: the alias is looked up again when the figure is saved later.
    return matplotlib.rc_context({"font.family": [n for n in SERIF if n in have] or ["serif"],
                                  "mathtext.fontset": "stix"})


def paper(scale: float = 1.0):
    """Decorator for a function that returns a figure: draw it in ``publication_style``, with every
    text ``scale`` times its stated size (the serif reads smaller than the screen font)."""
    def wrap(fn):
        @functools.wraps(fn)
        def inner(*args, **kw):
            with publication_style():
                fig = fn(*args, **kw)
                if scale != 1.0:
                    for t in fig.findobj(matplotlib.text.Text):
                        t.set_fontsize(t.get_fontsize() * scale)
                fig.canvas.draw()
            return fig
        return inner
    return wrap


def banner(ax, width: float, height: float, kind: str, heading: str, right: str = "", size: float = 13):
    """Page heading in millimetre axes with y downwards: kind at the left, title in the middle."""
    ax.set_xlim(0, width)
    ax.set_ylim(height, 0)
    ax.set_axis_off()
    y = height * 0.48
    ax.text(0, y, kind, color="#5C6675", fontsize=size * 0.72, va="center")
    ax.text(width / 2, y, heading, color=NAVY, fontsize=size, fontweight="bold", va="center", ha="center")
    if right:
        ax.text(width, y, right, color="#5C6675", fontsize=size * 0.68, va="center", ha="right")
    ax.plot([0, width], [height, height], color=NAVY, lw=1.6, clip_on=False, solid_capstyle="butt")
    ax.plot([0, width], [height + 0.9, height + 0.9], color=NAVY, lw=0.5, clip_on=False, solid_capstyle="butt")


def halo(width: float = 2.0):
    import matplotlib.patheffects as pe

    return [pe.withStroke(linewidth=width, foreground="white")]
