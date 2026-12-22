"""Cut & Fill Earthworks and Surface-to-Surface Volumetrics.

Computes cut, fill, and net earthwork volumes and tonnages between
topographic and excavation surfaces (DTMs / Grids).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd

from .grid import Grid


@dataclass
class EarthworkVolume:
    cut_volume_m3: float
    fill_volume_m3: float
    net_volume_m3: float
    cut_tonnes: float
    fill_tonnes: float
    net_tonnes: float
    area_m2: float
    max_cut_depth_m: float
    max_fill_height_m: float
    cut_area_m2: float = 0.0
    fill_area_m2: float = 0.0


def calculate_cut_fill(
    original_grid: Grid,
    design_grid: Grid,
    density: float = 2.0,
    boundary=None,
    cell_size: Optional[float] = None,
) -> EarthworkVolume:
    """Calculate cut, fill, and net earthwork volumes between two digital elevation grids.

    Parameters
    ----------
    original_grid : Grid
        Pre-excavation / natural topography grid (Z1).
    design_grid : Grid
        Post-excavation / pit / fill design surface grid (Z2).
    density : float, default 2.0
        Material bulk density in tonnes / m3.
    boundary : Boundary, optional
        Optional polygon boundary to restrict calculation to.
    """
    z1 = original_grid.z if hasattr(original_grid, "z") else np.asarray(original_grid)
    z2 = design_grid.z if hasattr(design_grid, "z") else np.asarray(design_grid)
    if z1.shape != z2.shape:
        raise ValueError("Original and Design grids must have identical dimensions and cell sizes")

    c = getattr(original_grid, "cell", cell_size or 5.0)
    cell_area = c * c

    valid = np.isfinite(z1) & np.isfinite(z2)
    if boundary is not None:
        mask = boundary.mask(original_grid.x, original_grid.y)
        valid &= mask

    diff = z1[valid] - z2[valid]  # Positive = Cut, Negative = Fill

    cut_mask = diff > 0
    fill_mask = diff < 0

    cut_depths = diff[cut_mask]
    fill_heights = -diff[fill_mask]

    cut_vol = float(np.sum(cut_depths) * cell_area) if len(cut_depths) else 0.0
    fill_vol = float(np.sum(fill_heights) * cell_area) if len(fill_heights) else 0.0
    net_vol = cut_vol - fill_vol

    active_area = float(valid.sum() * cell_area)
    max_cut = float(cut_depths.max()) if len(cut_depths) else 0.0
    max_fill = float(fill_heights.max()) if len(fill_heights) else 0.0

    cut_area = float(cut_mask.sum() * cell_area)
    fill_area = float(fill_mask.sum() * cell_area)

    return EarthworkVolume(
        cut_volume_m3=cut_vol,
        fill_volume_m3=fill_vol,
        net_volume_m3=net_vol,
        cut_tonnes=cut_vol * density,
        fill_tonnes=fill_vol * density,
        net_tonnes=net_vol * density,
        area_m2=active_area,
        max_cut_depth_m=max_cut,
        max_fill_height_m=max_fill,
        cut_area_m2=cut_area,
        fill_area_m2=fill_area,
    )


SURFACES = {"ground": "Ground (DEM, else collars)", "top": "Top of a unit", "base": "Base of a unit",
            "level": "Flat level", "file": "Surface file"}


def surface_on_grid(project, spec: str, gx, gy, dem=None, method: str = "idw") -> np.ndarray:
    """Elevations (ny, nx) of a named surface: ``ground``, ``top:CODE``, ``base:CODE``, ``level:125`` or
    ``file:path`` (a DEM grid, or a Surpac .str with levels or contours)."""
    from .grid import borehole_values, interpolate

    kind, _, arg = spec.partition(":")
    if kind == "ground":
        from .grade_model import ground_surface

        return ground_surface(project, gx, gy, dem)
    if kind == "level":
        return np.full((len(gy), len(gx)), float(arg))
    if kind in ("top", "base"):
        t = borehole_values(project, spec).dropna(subset=["x", "y", "value"])
        if len(t) < 3:
            raise ValueError(f"{arg}: logged in {len(t)} holes, at least 3 are needed for a surface")
        return interpolate(t["x"].to_numpy(float), t["y"].to_numpy(float), t["value"].to_numpy(float), gx, gy, method)
    if kind == "file":
        if arg.lower().endswith(".str"):
            from scipy.interpolate import griddata

            from .surpac import read_surpac_str

            P = np.array([p[:3] for s in read_surpac_str(arg) for p in s.points], float)
            if len(P) < 3:
                raise ValueError("The string file has fewer than 3 points")
            X, Y = np.meshgrid(gx, gy)
            return griddata(P[:, :2], P[:, 2], (X, Y), method="linear")
        from .dem import load_dem, sample_on_grid

        return sample_on_grid(load_dem(arg), gx, gy, getattr(project, "crs", None) or None)
    raise ValueError(f"Unknown surface '{spec}'")


def compare_surfaces(project, before: str, after: str, cell: float = 20.0, density: float = 2.0, dem=None,
                     boundary=None) -> tuple[EarthworkVolume, Grid]:
    """Cut and fill from one named surface to another, over the boundary or the area of the boreholes.

    Returns the volumes and a Grid of cut (+) and fill (-) depths."""
    from .grid import hull_mask, make_axes

    b = project.boreholes.dropna(subset=["x", "y"])
    hx, hy = b["x"].to_numpy(float), b["y"].to_numpy(float)
    if boundary is not None:
        x0, x1, y0, y1 = boundary.bbox
        gx, gy, cell = make_axes(np.array([x0, x1]), np.array([y0, y1]), cell, margin=0.0)
        inside = boundary.mask(gx, gy)
    else:
        if len(b) < 3:
            raise ValueError("Load a boundary: fewer than three boreholes have coordinates")
        gx, gy, cell = make_axes(hx, hy, cell, margin=0.0)
        inside = hull_mask(hx, hy, gx, gy)
    z1 = np.where(inside, surface_on_grid(project, before, gx, gy, dem), np.nan)
    z2 = np.where(inside, surface_on_grid(project, after, gx, gy, dem), np.nan)
    if not (np.isfinite(z1) & np.isfinite(z2)).any():
        raise ValueError("The two surfaces do not overlap inside the area")
    vol = calculate_cut_fill(Grid(gx, gy, z1, cell), Grid(gx, gy, z2, cell), density)
    return vol, Grid(gx, gy, z1 - z2, cell, inside, boundary)


def cut_fill_figure(vol: EarthworkVolume, diff: Grid, before: str = "", after: str = "", title: str = ""):
    """Map of the cut and fill depths, and the volumes."""
    import matplotlib.pyplot as plt

    from .style import NAVY, publication_style

    with publication_style():
        fig, axes = plt.subplots(1, 2, figsize=(9.6, 5.2), layout="constrained", width_ratios=(1.5, 1))
        fig.suptitle("Cut and fill" + (f": {title}" if title else ""), fontsize=13, fontweight="bold", color=NAVY)
        ax = axes[0]
        top = float(np.nanmax(np.abs(diff.z))) or 1.0
        h = diff.cell / 2
        im = ax.imshow(diff.z, origin="lower", cmap="RdBu_r", vmin=-top, vmax=top,
                       extent=(diff.x[0] - h, diff.x[-1] + h, diff.y[0] - h, diff.y[-1] + h))
        if np.nanmin(diff.z) < 0 < np.nanmax(diff.z):
            ax.contour(diff.x, diff.y, diff.z, levels=[0], colors="black", linewidths=0.9)
        fig.colorbar(im, ax=ax, shrink=0.8, label="Cut (+) and fill (-) depth (m)")
        ax.ticklabel_format(style="plain", useOffset=False)
        ax.locator_params(axis="x", nbins=4)
        ax.set_xlabel("Easting (m)")
        ax.set_ylabel("Northing (m)")
        ax.set_title("(a) Depth of cut and fill", fontsize=11)
        ax = axes[1]
        f, u = (1e6, "million m$^3$") if max(vol.cut_volume_m3, vol.fill_volume_m3) >= 1e6 else (1e3, "thousand m$^3$")
        v = [vol.cut_volume_m3 / f, vol.fill_volume_m3 / f]
        ax.bar(["Cut", "Fill"], v, color=["#B2182B", "#2166AC"], ec="black", lw=0.5, width=0.55)
        for k, q in enumerate(v):
            ax.text(k, q, f"{q:,.2f}", ha="center", va="bottom", fontsize=11)
        ax.set_ylim(0, max(v) * 1.15 or 1)
        ax.set_ylabel(f"Volume ({u})")
        ax.set_title("(b) Volumes", fontsize=11)
        ax.grid(True, axis="y", lw=0.3, color="#D5DAE1")
        ax.set_axisbelow(True)
        fig.supxlabel(f"From {before} to {after}. Net {vol.net_volume_m3 / f:+,.2f} {u}; deepest cut "
                      f"{vol.max_cut_depth_m:.1f} m, highest fill {vol.max_fill_height_m:.1f} m; grid {diff.cell:g} m.\n"
                      "Bank volumes: no swell or shrinkage.", fontsize=9.5, color="#444444")
        fig.canvas.draw()
    return fig
