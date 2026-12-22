"""3D Borehole Survey Deviation & Minimum Curvature Trajectory.

Calculates true 3D coordinates (X Easting, Y Northing, Z Elevation / TVD)
along curved/deviated borehole paths using the industry-standard
Minimum Curvature Method (the standard directional-survey calculation).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class SurveyStation:
    depth: float     # Measured depth (m)
    dip: float       # Dip angle in degrees (-90 = vertical down, 0 = horizontal)
    azimuth: float   # Azimuth angle in degrees (0 - 360 clockwise from North)
    x: float         # Easting (m)
    y: float         # Northing (m)
    z: float         # Elevation (m amsl)
    tvd: float       # True vertical depth below collar (m)


def minimum_curvature(
    collar_x: float,
    collar_y: float,
    collar_z: float,
    surveys: pd.DataFrame,
) -> list[SurveyStation]:
    """Calculate 3D trajectory stations from survey measurements.

    Parameters
    ----------
    collar_x, collar_y, collar_z : float
        Coordinates of the borehole collar.
    surveys : pd.DataFrame
        Table with columns: depth (or md), dip (degrees), azimuth (degrees).
        Dip convention: -90 = straight down, 0 = horizontal, +90 = straight up.
    """
    if surveys.empty:
        return [SurveyStation(0.0, -90.0, 0.0, collar_x, collar_y, collar_z, 0.0)]

    s = surveys.sort_values("depth").dropna(subset=["depth", "dip", "azimuth"]).copy()
    if s.empty:
        return [SurveyStation(0.0, -90.0, 0.0, collar_x, collar_y, collar_z, 0.0)]

    # Ensure collar station at depth 0
    stations = []
    first = s.iloc[0]
    cur_x, cur_y, cur_z = collar_x, collar_y, collar_z
    cur_md = 0.0
    cur_dip = float(first["dip"])
    cur_azi = float(first["azimuth"])
    stations.append(SurveyStation(0.0, cur_dip, cur_azi, cur_x, cur_y, cur_z, 0.0))

    for _, row in s.iterrows():
        next_md = float(row["depth"])
        next_dip = float(row["dip"])
        next_azi = float(row["azimuth"])
        d_md = next_md - cur_md
        if d_md <= 0:
            continue

        # In inclination convention: theta = 90 - dip (0 = down, 90 = horizontal)
        # Here: dip -90 is straight down. Let inclination i = (90 + dip) in degrees (0 = down).
        # We compute using standard directional drilling formula where:
        # I1, I2 are inclinations from vertical (radians, 0 = straight down).
        i1 = math.radians(abs(cur_dip + 90.0))  # 0 when dip = -90
        i2 = math.radians(abs(next_dip + 90.0))  # 0 when dip = -90
        a1 = math.radians(cur_azi)
        a2 = math.radians(next_azi)

        # Dogleg angle beta
        cos_beta = math.cos(i2 - i1) - math.sin(i1) * math.sin(i2) * (1.0 - math.cos(a2 - a1))
        cos_beta = max(-1.0, min(1.0, cos_beta))
        beta = math.acos(cos_beta)

        # Ratio Factor RF
        if abs(beta) < 1e-6:
            rf = 1.0
        else:
            rf = (2.0 / beta) * math.tan(beta / 2.0)

        # Displacements
        dx = (d_md / 2.0) * (math.sin(i1) * math.sin(a1) + math.sin(i2) * math.sin(a2)) * rf
        dy = (d_md / 2.0) * (math.sin(i1) * math.cos(a1) + math.sin(i2) * math.cos(a2)) * rf
        # dz is vertical downward (TVD increment)
        dtvd = (d_md / 2.0) * (math.cos(i1) + math.cos(i2)) * rf

        cur_x += dx
        cur_y += dy
        cur_z -= dtvd  # Elevation decreases as depth increases
        cur_md = next_md
        cur_dip = next_dip
        cur_azi = next_azi

        stations.append(SurveyStation(cur_md, cur_dip, cur_azi, cur_x, cur_y, cur_z, collar_z - cur_z))

    return stations


def _tangent(dip: float, azimuth: float) -> np.ndarray:
    """Unit vector (east, north, up) pointing down the hole."""
    d, a = math.radians(dip), math.radians(azimuth)
    return np.array([math.cos(d) * math.sin(a), math.cos(d) * math.cos(a), math.sin(d)])


def interpolate_path(stations: list[SurveyStation], depths: list[float] | np.ndarray) -> np.ndarray:
    """3D coordinates (x, y, z) at any measured depths.

    Between two stations the point lies on the minimum-curvature arc, not on the straight chord.
    Below the last station (or in a hole with no survey, which is taken as vertical) the hole
    carries on in its last known direction.
    """
    d = np.atleast_1d(np.asarray(depths, float))
    md = np.array([s.depth for s in stations], float)
    P = np.array([[s.x, s.y, s.z] for s in stations], float)
    T = np.array([_tangent(s.dip, s.azimuth) for s in stations])
    k = np.clip(np.searchsorted(md, d, side="right") - 1, 0, len(md) - 1)
    out = P[k] + (d - md[k])[:, None] * T[k]  # straight on from the station above
    for seg in range(len(md) - 1):
        m = k == seg
        if not m.any():
            continue
        L = md[seg + 1] - md[seg]
        beta = math.acos(float(np.clip(T[seg] @ T[seg + 1], -1.0, 1.0)))
        if L <= 0 or beta < 1e-6 or beta > math.pi - 1e-6:
            f = (d[m] - md[seg]) / max(L, 1e-12)
            out[m] = P[seg] + f[:, None] * (P[seg + 1] - P[seg])
            continue
        n = (T[seg + 1] - math.cos(beta) * T[seg]) / math.sin(beta)
        th = beta * (d[m] - md[seg]) / L
        out[m] = P[seg] + (L / beta) * (np.sin(th)[:, None] * T[seg] + (1 - np.cos(th))[:, None] * n)
    return out


def trajectory_table(project, step: float | None = None) -> pd.DataFrame:
    """Surveyed path of every hole: depth, dip, azimuth, x, y, z, true vertical depth, offset from the collar
    and dog-leg severity (degrees per 30 m). Stations as surveyed, or every ``step`` metres."""
    rows = []
    for bh in project:
        if pd.isna(bh.x) or pd.isna(bh.y):
            continue
        z0 = bh.elevation if bh.has_elevation else 0.0
        sv = bh.survey_table()
        st = minimum_curvature(bh.x, bh.y, z0, sv)
        if step:
            depths = np.unique(np.r_[np.arange(0.0, bh.depth, step), bh.depth])
        else:
            depths = np.unique(np.r_[[s.depth for s in st if s.depth <= bh.depth + 1e-9], bh.depth])
        p = interpolate_path(st, depths)
        sd = np.array([s.depth for s in st])
        dips, azi = np.array([s.dip for s in st]), np.array([s.azimuth for s in st])
        k = np.clip(np.searchsorted(sd, depths + 1e-9, side="right") - 1, 0, len(sd) - 1)
        for d, q, i in zip(depths, p, k):
            dls = np.nan
            if i > 0 and sd[i] > sd[i - 1]:
                i1, i2 = np.radians(90 + dips[i - 1]), np.radians(90 + dips[i])
                c = np.cos(i2 - i1) - np.sin(i1) * np.sin(i2) * (1 - np.cos(np.radians(azi[i] - azi[i - 1])))
                dls = float(np.degrees(np.arccos(np.clip(c, -1, 1))) * 30 / (sd[i] - sd[i - 1]))
            rows.append({"borehole_id": bh.id, "depth": float(d), "dip": dips[i], "azimuth": azi[i], "x": q[0], "y": q[1],
                         "z": q[2], "tvd": z0 - q[2], "offset": float(np.hypot(q[0] - bh.x, q[1] - bh.y)),
                         "dogleg_per_30m": dls, "surveyed": bool(len(sv))})
    return pd.DataFrame(rows)


def survey_figure(project, title: str = ""):
    """Plan of the drilled paths (offsets enlarged) and offset against vertical depth."""
    import matplotlib.pyplot as plt

    from .style import NAVY, halo, publication_style

    t = trajectory_table(project, 2.0)
    if not len(t) or not t["surveyed"].any():
        raise ValueError("No deviation surveys: fill the Survey sheet (borehole_id, depth, dip, azimuth), or give a "
                         "dip and azimuth in the Boreholes sheet")
    t = t[t["surveyed"]]
    ends = t.groupby("borehole_id", sort=False).last()
    span = max(np.ptp(t["x"]), np.ptp(t["y"]), 1.0)
    big = float(ends["offset"].max())
    mag = 1.0
    if big > 0 and span / big > 12:  # paths too short to see at map scale
        mag = max(1.0, float(f"{0.09 * span / big:.1g}"))
    with publication_style():
        fig, axes = plt.subplots(1, 2, figsize=(9.6, 5.4), layout="constrained")
        fig.suptitle("Drillhole deviation" + (f": {title}" if title else ""), fontsize=13, fontweight="bold", color=NAVY)
        cm = plt.get_cmap("viridis")
        top = max(big, 1e-6)
        for bid, g in t.groupby("borehole_id", sort=False):
            col = cm(0.9 * ends.loc[bid, "offset"] / top)
            x0, y0 = g["x"].iloc[0], g["y"].iloc[0]
            axes[0].plot(x0 + (g["x"] - x0) * mag, y0 + (g["y"] - y0) * mag, color=col, lw=1.8)
            axes[0].plot(x0, y0, "o", ms=4, color="black", zorder=4)
            dx, dy = g["x"].iloc[-1] - x0, g["y"].iloc[-1] - y0       # the name goes where the path does not
            axes[0].annotate(bid, (x0, y0), xytext=(0, -6 if dy >= 0 else 6), textcoords="offset points",
                             ha="center" if abs(dy) > abs(dx) else "right" if dx > 0 else "left",
                             va="top" if dy >= 0 else "bottom", fontsize=8,
                             path_effects=halo())
            axes[1].plot(g["offset"], g["tvd"], color=col, lw=1.3)
        far = ends["offset"].idxmax()
        axes[1].annotate(f"{far}: {ends.loc[far, 'offset']:.1f} m", (ends.loc[far, "offset"], ends.loc[far, "tvd"]),
                         xytext=(-6, -8), textcoords="offset points", ha="right", va="top", fontsize=9, path_effects=halo())
        axes[0].set_aspect("equal", adjustable="datalim")
        axes[0].margins(0.08)
        axes[0].ticklabel_format(style="plain", useOffset=False)
        axes[0].locator_params(axis="x", nbins=4)
        axes[0].set_xlabel("Easting (m)")
        axes[0].set_ylabel("Northing (m)")
        axes[0].set_title("(a) Plan of the paths" + (f", offsets x{mag:g}" if mag > 1 else ""), fontsize=11)
        axes[1].set_ylim(t["tvd"].max() * 1.12, 0)
        axes[1].set_xlim(0, top * 1.08)
        axes[1].set_xlabel("Horizontal offset from the collar (m)")
        axes[1].set_ylabel("True vertical depth (m)")
        axes[1].set_title("(b) Drift with depth", fontsize=11)
        for a in axes:
            a.grid(True, lw=0.3, color="#D5DAE1")
            a.set_axisbelow(True)
        fig.supxlabel(f"{len(ends)} holes by minimum curvature; mean drift {ends['offset'].mean():.1f} m, "
                      f"steepest dog-leg {np.nanmax(t['dogleg_per_30m'].fillna(0)):.1f} degrees per 30 m",
                      fontsize=9.5, color="#444444")
        fig.canvas.draw()
    return fig
