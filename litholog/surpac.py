"""Surpac string (.str) and triangulation (.dtm) files.

String file: a header record, an axis record, then one point per line as
``string number, Y (northing), X (easting), Z, D1, D2 ...``. A record with string number 0 ends a
segment, and one with ``END`` in its description ends the file.

Triangulation file: the first record names the string file that holds its points. Triangles refer
to points by their record number in that string file, counted from 1 with the null records included.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Optional

import numpy as np

_NULL = "0, 0.000, 0.000, 0.000,\n"
_END = "0, 0.000, 0.000, 0.000, END\n"


class SurpacString:
    """One string segment: a number, its (x, y, z) points and a description."""

    def __init__(self, string_id: int, points: list[tuple[float, float, float]], desc: str = ""):
        self.string_id = string_id
        self.points = points
        self.desc = desc


def _ascii(text) -> str:
    return str(text).replace(",", " ").encode("ascii", "replace").decode("ascii").strip()


def _header(name: str, purpose: str) -> str:
    return f"{_ascii(name)}, {date.today():%d-%b-%y}, {_ascii(purpose)},\n"


def _records(path: Path):
    """(string number, y, x, z, description) of every record after the header, null records included."""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    out = []
    for n, line in enumerate(lines[1:]):
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4:
            continue
        try:
            rec = (int(float(parts[0])), float(parts[1]), float(parts[2]), float(parts[3]),
                   parts[4] if len(parts) > 4 else "")
        except ValueError:
            continue
        if n == 0 and rec[0] == 0:
            continue  # axis record
        if rec[0] == 0 and rec[4].upper() == "END":
            break
        out.append(rec)
    return out


def read_surpac_str(path: Path | str) -> list[SurpacString]:
    """Read a string file; each segment becomes one SurpacString, in file order."""
    out: list[SurpacString] = []
    current = None
    for sid, y, x, z, desc in _records(Path(path)):
        if sid == 0:
            current = None
            continue
        if current is None or current.string_id != sid:
            current = SurpacString(sid, [], desc)
            out.append(current)
        current.points.append((x, y, z))
    return out


def write_surpac_str(path: Path | str, strings: list[SurpacString], title: str = "LithoLog Export") -> Path:
    """Write strings; the coordinate order in the file is Y, X, Z."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [_header(p.stem, title), "0, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000\n"]
    for s in strings:
        if not 1 <= int(s.string_id) <= 32000:
            raise ValueError(f"Surpac string numbers run from 1 to 32000 (got {s.string_id})")
        for pt in s.points:
            z = pt[2] if len(pt) > 2 else 0.0
            lines.append(f"{s.string_id}, {pt[1]:.3f}, {pt[0]:.3f}, {z:.3f}, {_ascii(s.desc)}\n")
        if s.points:
            lines.append(_NULL)
    lines.append(_END)
    p.write_text("".join(lines), encoding="ascii")
    return p


def write_surpac_dtm(str_or_dtm_path: Path | str, dtm_path_or_verts, vertices_or_faces,
                     faces: Optional[np.ndarray] = None, string_id: int = 1) -> tuple[Path, Path]:
    """Write a triangle mesh as a matching pair of .str and .dtm files.

    Call as ``(str_path, dtm_path, vertices, faces)`` or ``(dtm_path, vertices, faces)``."""
    if faces is None:
        p_dtm = Path(str_or_dtm_path)
        p_str = p_dtm.with_suffix(".str")
        vertices, faces = np.asarray(dtm_path_or_verts, float), np.asarray(vertices_or_faces, int)
    else:
        p_str, p_dtm = Path(str_or_dtm_path), Path(dtm_path_or_verts)
        vertices, faces = np.asarray(vertices_or_faces, float), np.asarray(faces, int)
    write_surpac_str(p_str, [SurpacString(string_id, [tuple(v) for v in vertices])], "Triangulation points")
    p_dtm.parent.mkdir(parents=True, exist_ok=True)
    with open(p_dtm, "w", encoding="ascii") as f:
        f.write(f"{_ascii(p_str.name)},\n")
        f.write("OBJECT, 1,\nTRISOLATION, 1, neighbours=no\n")
        for n, (a, b, c) in enumerate(faces, 1):
            # Neighbours are 0: the package rebuilds them when the object is validated.
            f.write(f"{n}, {a + 1}, {b + 1}, {c + 1}, 0, 0, 0,\n")
        f.write("END\n")
    return p_str, p_dtm


def read_surpac_dtm(str_path: Path | str, dtm_path: Path | str) -> tuple[np.ndarray, np.ndarray]:
    """(vertices, faces) of a .str / .dtm pair."""
    recs = _records(Path(str_path))
    number = np.zeros(len(recs) + 1, int) - 1  # record number -> vertex index
    verts = []
    for n, (sid, y, x, z, _) in enumerate(recs, 1):
        if sid != 0:
            number[n] = len(verts)
            verts.append((x, y, z))
    faces = []
    for line in Path(dtm_path).read_text(encoding="utf-8", errors="replace").splitlines()[1:]:
        parts = [p.strip() for p in line.split(",")]
        try:
            tri = [int(p) for p in parts[:4]]
        except ValueError:
            continue
        if len(tri) == 4 and tri[0] != 0 and max(tri[1:]) < len(number):
            faces.append([number[i] for i in tri[1:]])
    return np.array(verts, float).reshape(-1, 3), np.array(faces, int).reshape(-1, 3)
