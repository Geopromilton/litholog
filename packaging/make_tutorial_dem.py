"""Draws the made-up ground of the tutorial project: it passes through the 16 collars and covers the study area."""

from pathlib import Path

import numpy as np
from scipy.interpolate import RBFInterpolator
from scipy.ndimage import gaussian_filter

from litholog import load_project

ROOT = Path(__file__).resolve().parent.parent
CELL, X0, Y0, N = 30.0, 653605.0, 1324610.0, 107


def ground():
    b = load_project(ROOT / "litholog/data/sample_project.xlsx").boreholes
    x = X0 + CELL * (np.arange(N) + 0.5)
    y = Y0 + CELL * (np.arange(N) + 0.5)
    X, Y = np.meshgrid(x, y)
    u, v = (X - X0) / (N * CELL), (Y - Y0) / (N * CELL)
    # A stream from the south-west to the north-east in a shallow valley, and two groups of hills.
    course = 0.50 + 0.16 * np.sin(5.2 * u + 0.5) + 0.05 * np.sin(13 * u)
    away = np.abs(v - course)
    z = -9.0 * np.exp(-(away / 0.055) ** 2) - 5.0 * np.exp(-(away / 0.15) ** 2)
    for cu, cv, h, r in ((0.80, 0.86, 26, 0.11), (0.95, 0.95, 20, 0.09), (0.14, 0.24, 13, 0.10), (0.36, 0.10, 10, 0.08), (0.20, 0.93, 12, 0.09)):
        z += h * np.exp(-((u - cu) ** 2 + (v - cv) ** 2) / (2 * r ** 2) * 1.6)
    rng = np.random.default_rng(7)
    for s, a in ((9, 5.0), (4.5, 2.6), (2.2, 1.1)):
        f = gaussian_filter(rng.normal(size=(N, N)), s, mode="reflect")
        z += a * f / f.std() * np.clip(away / 0.12, 0.15, 1)
    at = b[["x", "y"]].to_numpy(float)
    i, j = ((at[:, 0] - x[0]) / CELL).round().astype(int), ((at[:, 1] - y[0]) / CELL).round().astype(int)
    fix = RBFInterpolator(at, b["elevation"].to_numpy(float) - z[j, i], kernel="thin_plate_spline")
    return x, y, z + fix(np.column_stack([X.ravel(), Y.ravel()])).reshape(X.shape)


if __name__ == "__main__":
    x, y, z = ground()
    head = f"ncols         {N}\nnrows         {N}\nxllcorner     {X0:.2f}\nyllcorner     {Y0:.2f}\ncellsize      {CELL:.2f}\nNODATA_value  -9999\n"
    text = head + "\n".join(" ".join(f"{v:.1f}" for v in row) for row in z[::-1]) + "\n"
    for f in ("litholog/data/tutorial/dem_surface.asc", "examples/tutorial/dem_surface.asc"):
        (ROOT / f).write_text(text)
    print(f"{z.min():.0f} to {z.max():.0f} m, {len(text) // 1024} KB")
