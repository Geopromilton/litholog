'''Fracture analysis: rose diagram, stereonet (poles + density), frequency and water strikes.

Fractures sheet: Borehole ID, Depth, Dip (0-90°), Dip direction (0-360°),
optional Aperture and Yield (water strike). Stereonets are equal-area (Schmidt),
lower hemisphere; strikes follow the right-hand rule (strike = dip direction − 90°).
'''
from __future__ import annotations
from pathlib import Path
import matplotlib
import matplotlib.ticker
import numpy as np
import pandas as pd

from .style import paper

NAVY = '#1F3A5F'

def table(project):
    """Fractures with a dip and dip direction, cleaned for plotting."""
    f = project.fractures.dropna(subset = [
        'dip',
        'dip_direction']).copy()
    f['dip'] = f['dip'].clip(0, 90)
    f['dip_direction'] = f['dip_direction'] % 360
    return f.reset_index(drop = True)


def _strikes(dipdir):
    strike = (np.asarray(dipdir, float) - 90) % 180
    return np.concatenate([strike, strike + 180])


def rose(ax, dipdir, bin_deg=10, wet=None, title='Strike rose'):
    """Bidirectional strike rose; ``wet`` (a yes/no per fracture) is drawn over it in blue."""
    edges = np.arange(0, 361, bin_deg)
    theta = np.radians(edges[:-1] + bin_deg / 2)
    w = np.radians(bin_deg) * 0.94
    counts, _ = np.histogram(_strikes(dipdir), edges)
    ax.set_theta_zero_location('N')
    ax.set_theta_direction(-1)
    ax.bar(theta, counts, width=w, color='#E8C48A', edgecolor='#7A5A22', lw=0.6, label='All fractures', zorder=3)
    if wet is not None and np.any(wet):
        c, _ = np.histogram(_strikes(np.asarray(dipdir)[np.asarray(wet, bool)]), edges)
        ax.bar(theta, c, width=w, color='#2166AC', edgecolor='#123B63', lw=0.6, label='With a water strike', zorder=4)
    ax.set_title(title, fontsize=11, pad=16)
    ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(4, integer=True))
    ax.set_rlabel_position(100)
    ax.tick_params(axis='y', labelsize=7.5, colors='#555555')
    ax.tick_params(axis='x', labelsize=9)
    ax.set_xticks(np.radians(np.arange(0, 360, 45)), ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'])
    ax.grid(True, lw=0.4, color='#C9CED6')
    ax.set_axisbelow(True)
    return ax


def _pole_xy(dip, dipdir):
    '''Equal-area (Schmidt) lower-hemisphere position of fracture poles; unit circle.'''
    trend = np.radians((np.asarray(dipdir) + 180) % 360)
    plunge = np.radians(90 - np.asarray(dip))
    r = np.sqrt(2) * np.sin((np.pi / 2 - plunge) / 2)
    return (r * np.sin(trend), r * np.cos(trend))


def _great_circle(dip, dipdir, n=90):
    '''Plane trace on an equal-area lower-hemisphere net.'''
    dp = np.radians(dip)
    dd = np.radians(dipdir)
    strike = dd - np.pi / 2
    t = np.linspace(0, np.pi, n)
    sz = 0
    sy = np.cos(strike)
    sx = np.sin(strike)
    dz = -np.sin(dp)
    dy = np.cos(dd) * np.cos(dp)
    dx = np.sin(dd) * np.cos(dp)
    vz = np.cos(t) * sz + np.sin(t) * dz
    vy = np.cos(t) * sy + np.sin(t) * dy
    vx = np.cos(t) * sx + np.sin(t) * dx
    plunge = np.arcsin(np.clip(-vz, -1, 1))
    trend = np.arctan2(vx, vy)
    r = np.sqrt(2) * np.sin((np.pi / 2 - plunge) / 2)
    return (r * np.sin(trend), r * np.cos(trend))


def stereonet(ax, dip, dipdir, density=True, planes=True, yields=None, title='Poles to the fractures'):
    """Equal-area lower-hemisphere net: pole density, planes, and poles sized by water yield."""
    ax.set_aspect('equal')
    R = np.sqrt(2) * np.sin(np.pi / 4)
    t = np.linspace(0, 2 * np.pi, 361)
    px, py = _pole_xy(dip, dipdir)
    if density and len(dip) >= 5:
        g = np.linspace(-R, R, 161)
        X, Y = np.meshgrid(g, g)
        inside = X ** 2 + Y ** 2 <= R ** 2
        sig = 0.12
        dens = np.zeros_like(X)
        for x0, y0 in zip(px, py):
            dens += np.exp(-((X - x0) ** 2 + (Y - y0) ** 2) / (2 * sig ** 2))
            # a pole near the rim counts on the opposite side as well
            dens += np.exp(-((X + x0) ** 2 + (Y + y0) ** 2) / (2 * sig ** 2)) * (x0 ** 2 + y0 ** 2 > 0.8)
        dens /= dens[inside].mean()
        dens[~inside] = np.nan
        top = np.nanmax(dens)
        cf = ax.contourf(X, Y, dens, levels=np.linspace(0, top, 9)[1:], cmap='YlOrBr', alpha=0.85)
        cf.set_clip_path(matplotlib.patches.Circle((0, 0), R, transform=ax.transData))
        cb = ax.figure.colorbar(cf, ax=ax, shrink=0.62, pad=0.02, format='%.1f')
        cb.set_label('Pole density (times uniform)', fontsize=8.5)
        cb.ax.tick_params(labelsize=7.5)
    if planes and len(dip) <= 40:
        for d, a in zip(dip, dipdir):
            ax.plot(*_great_circle(d, a), color='#9AA3AF', lw=0.4)
    for a in range(0, 180, 30):                       # light net: 30 degree spokes and dip circles
        q = np.radians(a)
        ax.plot([-R * np.sin(q), R * np.sin(q)], [-R * np.cos(q), R * np.cos(q)], color='#C9CED6', lw=0.35, zorder=1)
    for d in (30, 60):
        r = np.sqrt(2) * np.sin(np.radians(d) / 2)
        ax.plot(r * np.cos(t), r * np.sin(t), color='#C9CED6', lw=0.35, zorder=1)
    y = np.nan_to_num(np.asarray(yields, float)) if yields is not None else np.zeros(len(px))
    dry = y <= 0
    ax.scatter(px[dry], py[dry], s=15, color='#4D4D4D', edgecolor='white', lw=0.4, zorder=5, label='Fracture')
    if (~dry).any():
        ax.scatter(px[~dry], py[~dry], s=20 + 90 * y[~dry] / y.max(), color='#2166AC', edgecolor='white', lw=0.5,
                   alpha=0.9, zorder=6, label=f'With water (largest {y.max():g} lps)')
    ax.plot(R * np.cos(t), R * np.sin(t), color='black', lw=1.1, zorder=7)
    ax.plot([0], [0], '+', color='black', ms=6)
    for lab, (x, yy) in {'N': (0, 1.07), 'E': (1.08, 0), 'S': (0, -1.09), 'W': (-1.1, 0)}.items():
        ax.text(x * R, yy * R, lab, ha='center', va='center', fontsize=10, fontweight='bold')
    ax.set_xlim(-R * 1.18, R * 1.18)
    ax.set_ylim(-R * 1.18, R * 1.18)
    ax.set_axis_off()
    ax.set_title(title, fontsize=11)
    return ax


def frequency(ax, f, bin_m=None, title='Fractures and water strikes with depth'):
    """Fracture count per depth interval, with the yield of each water strike."""
    depth = f['depth'].dropna()
    if depth.empty:
        ax.text(0.5, 0.5, 'No depths given', ha='center', transform=ax.transAxes)
        return ax
    if bin_m is None:
        bin_m = next(b for b in (1, 2, 5, 10, 20, 50, 100) if depth.max() / b <= 30 or b == 100)
    edges = np.arange(0, depth.max() + bin_m, bin_m)
    counts, _ = np.histogram(depth, edges)
    ax.barh(edges[:-1] + bin_m / 2, counts, height=bin_m * 0.9, color='#E8C48A', edgecolor='#7A5A22', lw=0.5)
    ws = f.dropna(subset=['yield', 'depth'])
    ws = ws[ws['yield'] > 0]
    if len(ws):
        ax2 = ax.twiny()
        ax2.hlines(ws['depth'], 0, ws['yield'], color='#2166AC', lw=0.7)
        ax2.scatter(ws['yield'], ws['depth'], s=24, color='#2166AC', edgecolor='white', lw=0.5, zorder=5)
        ax2.set_xlim(0, ws['yield'].max() * 1.1)
        ax2.set_xlabel('Yield of the water strike (lps)', fontsize=9, color='#2166AC')
        ax2.tick_params(labelsize=8, colors='#2166AC')
    ax.set_ylim(edges[-1], 0)
    ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(6, integer=True))
    ax.set_xlabel(f'Fractures per {bin_m:g} m', fontsize=9)
    ax.set_ylabel('Depth (m bgl)', fontsize=9)
    ax.tick_params(labelsize=8)
    ax.grid(True, axis='y', lw=0.3, color='#D5DAE1')
    ax.set_axisbelow(True)
    ax.set_title(title, fontsize=11)
    return ax


def yield_by_strike(ax, f, bin_deg=30, title='Water by strike direction'):
    """How often fractures of each strike carry water, and how much: which direction to drill for."""
    strike = (f['dip_direction'].to_numpy(float) - 90) % 180
    k = (strike // bin_deg).astype(int)
    n = 180 // bin_deg
    y = f['yield'].fillna(0).to_numpy(float)
    total = np.array([y[k == i].sum() for i in range(n)])
    count = np.array([(k == i).sum() for i in range(n)])
    wet = np.array([(y[k == i] > 0).sum() for i in range(n)])
    ax.bar(range(n), total, color='#2166AC', edgecolor='black', lw=0.5, width=0.7)
    for i in range(n):
        ax.text(i, total[i], f'{wet[i]} of {count[i]}', ha='center', va='bottom', fontsize=8.5)
    ax.set_ylim(0, max(total.max() * 1.15, 1e-9) if total.max() > 0 else 1)
    ax.set_xticks(range(n), [f'{i * bin_deg}-{(i + 1) * bin_deg}°' for i in range(n)], fontsize=8.5)
    ax.tick_params(axis='y', labelsize=8)
    ax.set_xlabel('Strike', fontsize=9)
    ax.set_ylabel('Total yield (lps)', fontsize=9)
    ax.grid(True, axis='y', lw=0.3, color='#D5DAE1')
    ax.set_axisbelow(True)
    ax.set_title(title, fontsize=11)
    return ax


def dip_histogram(ax, dip, title='Dip'):
    counts, edges = np.histogram(dip, np.arange(0, 91, 10))
    ax.bar(edges[:-1] + 5, counts, width=9.2, color='#E8C48A', edgecolor='#7A5A22', lw=0.6)
    ax.set_xlim(0, 90)
    ax.set_xticks(range(0, 91, 10))
    ax.set_xlabel('Dip (degrees)', fontsize=9)
    ax.set_ylabel('Fractures', fontsize=9)
    ax.tick_params(labelsize=8)
    ax.set_title(title, fontsize=11)
    return ax


def fracture_report(project, path, borehole = None, title = None):
    import matplotlib.pyplot as plt
    fig = fracture_figure(project, borehole, title)
    path = Path(path)
    path.parent.mkdir(parents = True, exist_ok = True)
    fig.savefig(path, dpi=700)
    plt.close(fig)
    return path


@paper()
def fracture_figure(project, borehole=None, title=None):
    """Four panels: strike rose, stereonet, frequency and water strikes with depth, water by strike."""
    import matplotlib.pyplot as plt

    f = table(project)
    if borehole:
        f = f[f['borehole_id'] == borehole]
    if f.empty:
        raise ValueError('No fracture measurements (Fractures sheet with Dip and Dip direction)')
    for c in ('yield', 'depth'):
        f[c] = pd.to_numeric(f[c], errors='coerce') if c in f else np.nan
    wet = (f['yield'].fillna(0) > 0).to_numpy()
    fig = plt.figure(figsize=(9.6, 9.8), layout='constrained')
    ax1 = fig.add_subplot(2, 2, 1, projection='polar')
    ax2, ax3, ax4 = (fig.add_subplot(2, 2, k) for k in (2, 3, 4))
    rose(ax1, f['dip_direction'].to_numpy(), wet=wet, title='(a) Strike rose')
    stereonet(ax2, f['dip'].to_numpy(), f['dip_direction'].to_numpy(), yields=f['yield'].to_numpy(),
              title='(b) Poles, equal area, lower hemisphere')
    frequency(ax3, f, title='(c) Fractures and water strikes with depth')
    if wet.any():
        yield_by_strike(ax4, f, title='(d) Water by strike (fractures with water)')
    else:
        dip_histogram(ax4, f['dip'], title='(d) Dip')
    if wet.any():
        ax1.legend(loc='upper center', bbox_to_anchor=(0.5, -0.09), ncol=2, frameon=False, fontsize=8.5)
    ax2.legend(loc='upper center', bbox_to_anchor=(0.5, 0.02), ncol=2, frameon=False, fontsize=8.5)
    scope = f'borehole {borehole}' if borehole else f"{f['borehole_id'].nunique()} boreholes"
    fig.suptitle(f"Fracture analysis{': ' + title if title else ''}\n", fontsize=13, fontweight='bold', color=NAVY)
    fig.supxlabel(f"{len(f)} fractures from {scope}; mean dip {f['dip'].mean():.0f}°; "
                  f"{int(wet.sum())} with a water strike. Strike by the right-hand rule, drawn in both directions.",
                  fontsize=9, color='#444444')
    return fig
