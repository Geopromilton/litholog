"""Georeferenced pictures (satellite images, scanned maps) to lay over the ground of the 3D model.

GeoTIFF, or PNG and JPEG with a world file beside them (.pgw, .jgw, .tfw, .wld), as written by QGIS and ArcGIS.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

LARGEST = 6000         # pixels along the longer side; a larger picture is reduced


@dataclass
class Picture:
    rgb: np.ndarray          # (rows, columns, 3), first row at the top
    affine: tuple            # a, d, b, e, c, f of a world file: centre of the first pixel is (c, f)
    crs: object = None       # pyproj CRS, or None when the file does not say
    name: str = ""

    def pixel(self, x, y):
        """Column and row (fractions allowed) of map positions."""
        a, d, b, e, c, f = self.affine
        det = a * e - b * d
        x, y = np.asarray(x, float) - c, np.asarray(y, float) - f
        return (e * x - b * y) / det, (a * y - d * x) / det


def _world_file(path: Path):
    ext = path.suffix.lower().lstrip(".")
    names = [ext[0] + ext[-1] + "w", ext + "w", "wld"]
    for f in path.parent.iterdir():
        if f.stem.lower() in (path.stem.lower(), path.name.lower()) and f.suffix.lower().lstrip(".") in names:
            v = [float(t.replace(",", ".")) for t in f.read_text(errors="replace").split()]
            if len(v) >= 6 and v[0] * v[3] - v[2] * v[1]:
                return tuple(v[:6]), f
            raise ValueError(f"{f.name} is not a world file: it needs six numbers")
    return None, None


def _tiff_place(img):
    """World-file numbers and system from the GeoTIFF tags."""
    tags = getattr(img, "tag_v2", {})
    keys = tags.get(34735, ())
    keys = {keys[k]: keys[k + 3] for k in range(4, len(keys) - 3, 4)}
    half = 0.0 if keys.get(1025) == 2 else 0.5
    if tags.get(34264):
        m = [float(v) for v in tags[34264]]
        a, b, c, d, e, f = m[0], m[1], m[3], m[4], m[5], m[7]
    elif tags.get(33550) and tags.get(33922):
        sx, sy = (float(v) for v in tags[33550][:2])
        i, j, _, x, y, _ = (float(v) for v in tags[33922][:6])
        a, b, c, d, e, f = sx, 0.0, x - i * sx, 0.0, -sy, y + j * sy
    else:
        return None, None
    crs = None
    code = keys.get(3072) or keys.get(2048)
    if code and code != 32767:
        from pyproj import CRS

        crs = CRS.from_epsg(int(code))
    return (a, d, b, e, c + (a + b) * half, f + (d + e) * half), crs


def load_picture(path) -> Picture:
    from PIL import Image

    path = Path(path)
    old, Image.MAX_IMAGE_PIXELS = Image.MAX_IMAGE_PIXELS, 600_000_000
    try:
        with Image.open(path) as img:
            place, crs = _tiff_place(img) if path.suffix.lower() in (".tif", ".tiff") else (None, None)
            if place is None:
                place, side = _world_file(path)
                if place is not None and side.with_suffix(".prj").exists():
                    from pyproj import CRS

                    crs = CRS.from_wkt(side.with_suffix(".prj").read_text(errors="replace"))
            if place is None:
                raise ValueError(f"{path.name} does not say where it lies. Use a GeoTIFF, or keep the world file (.pgw, .jgw or "
                                 ".tfw) beside the picture.")
            w, h = img.size
            if img.mode.startswith(("I", "F")):
                raise ValueError(f"{path.name} holds elevations or other values, not a picture. Open it as an elevation model.")
            if max(w, h) > LARGEST:
                k = LARGEST / max(w, h)
                img = img.convert("RGB").resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
                kx, ky = w / img.width, h / img.height
                a, d, b, e, c, f = place
                shift = (kx - 1) / 2, (ky - 1) / 2
                place = (a * kx, d * kx, b * ky, e * ky, c + a * shift[0] + b * shift[1], f + d * shift[0] + e * shift[1])
            rgb = np.asarray(img.convert("RGB"))
    finally:
        Image.MAX_IMAGE_PIXELS = old
    if crs is None and abs(place[0]) < 0.05 and abs(place[4]) <= 180 and abs(place[5]) <= 90:
        from pyproj import CRS

        crs = CRS.from_epsg(4326)
    return Picture(rgb, place, crs, path.stem)


def on_grid(pic: Picture, x, y, crs=None):
    """Colours of the picture at the nodes of axes ``x`` and ``y``: (ny, nx, 3), and where there are any.

    ``crs`` is the system of the axes; without it, UTM is taken for metres on a latitude and longitude picture."""
    from scipy.ndimage import map_coordinates

    X, Y = np.meshgrid(np.asarray(x, float), np.asarray(y, float))
    if pic.crs is not None:
        import pyproj

        if not crs and pic.crs.is_geographic and max(np.abs(X).max(), np.abs(Y).max()) > 360:
            from .aquifer import utm_epsg

            c, r = pic.rgb.shape[1] / 2, pic.rgb.shape[0] / 2
            a, d, b, e, x0, y0 = pic.affine
            crs = f"EPSG:{utm_epsg(x0 + a * c + b * r, y0 + d * c + e * r)}"
        if crs and pyproj.CRS.from_user_input(crs) != pic.crs:
            X, Y = pyproj.Transformer.from_crs(crs, pic.crs, always_xy=True).transform(X, Y)
    col, row = pic.pixel(X, Y)
    h, w = pic.rgb.shape[:2]
    ok = np.isfinite(col) & np.isfinite(row) & (col >= -0.5) & (row >= -0.5) & (col <= w - 0.5) & (row <= h - 0.5)
    at = [np.where(ok, row, 0), np.where(ok, col, 0)]
    out = np.stack([map_coordinates(pic.rgb[..., k].astype(np.float32), at, order=1, mode="nearest") for k in range(3)], -1)
    return np.clip(out, 0, 255).astype(np.uint8), ok
