"""The numbers that the example data must keep giving.

``python tests/examples_summary.py`` compares the present code with tests/data/expected_examples.json and prints
every difference. ``--write`` replaces the file. Do that only for a change of method that the geologist has agreed to,
and list the old and new numbers in the pull request.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = ROOT / "tests" / "data" / "expected_examples.json"
WORKBOOK = ROOT / "examples" / "sample_project.xlsx"
TUTORIAL = ROOT / "examples" / "tutorial"
SMALL = ROOT / "tests" / "data" / "sample_project.xlsx"

# Triangulated surfaces depend on how SciPy splits a square of four holes, which may differ between versions.
TOLERANCE = 1e-3


def _surface(project, attr, method, boundary):
    from litholog.grid import grid_attribute

    g, _ = grid_attribute(project, attr, method, cell=100, boundary=boundary)
    z = g.z[g.valid]
    return {"cells": len(z), "min": z.min(), "mean": z.mean(), "max": z.max()}


def _model_volumes(model):
    v = model.volumes()
    return {c: q for c, q in zip(v["code"], v["volume_mcm"])}


def summary() -> dict:
    from litholog import load_project
    from litholog.boundary import load_boundary
    from litholog.dem import load_dem
    from litholog.horizons import build_horizon_model
    from litholog.hydrochem import charge_balance_error, load_chemistry
    from litholog.model3d import build_model
    from litholog.quality import ewqi

    p = load_project(WORKBOOK)
    b = p.boreholes
    edge = load_boundary(TUTORIAL / "boundary.kml", near=(b["x"].min(), b["x"].max(), b["y"].min(), b["y"].max()))
    dem = load_dem(TUTORIAL / "dem_surface.asc")
    water = load_chemistry(TUTORIAL / "water_chemistry.csv")
    small = load_project(SMALL)
    out = {
        "boreholes": len(p.ids),
        "logged_metres": float((p.lithology["to"] - p.lithology["from"]).sum()),
        "study_area_km2": edge.area / 1e6,
        "ground_idw": _surface(p, "ground", "idw", edge),
        "ground_linear": _surface(p, "ground", "linear", edge),
        "ground_kriging": _surface(p, "ground", "kriging", edge),
        "water_table_idw": _surface(p, "water", "idw", edge),
        "horizon_volumes_mcm": _model_volumes(build_horizon_model(p, cell=50, dz=2.0, boundary=edge)),
        "horizon_volumes_dem_mcm": _model_volumes(build_horizon_model(p, cell=50, dz=2.0, boundary=edge, dem=dem)),
        "voxel_volumes_mcm": _model_volumes(build_model(p, cell=100, dz=2.0, boundary=edge)),
        "small_project_voxel_volumes_mcm": _model_volumes(build_model(small, cell=50, dz=2.0)),
        "ion_balance_error_pct": [float(e) for e in charge_balance_error(water)],
        "ewqi": [float(v) for v in np.asarray(ewqi(water)[0], float)],
    }
    return json.loads(json.dumps(out, default=float))


def differences(old, new, where="") -> list[str]:
    if isinstance(old, dict) and isinstance(new, dict):
        return [d for k in dict.fromkeys([*old, *new]) for d in differences(old.get(k), new.get(k), f"{where}/{k}")]
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        return [d for k, (a, b) in enumerate(zip(old, new)) for d in differences(a, b, f"{where}[{k}]")]
    if isinstance(old, (int, float)) and isinstance(new, (int, float)):
        if abs(new - old) <= TOLERANCE * max(abs(old), 1e-6) or abs(new - old) < 1e-6:
            return []
    elif old == new:
        return []
    return [f"{where}: expected {old}, got {new}"]


def _rounded(v):
    if isinstance(v, dict):
        return {k: _rounded(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_rounded(x) for x in v]
    return float(f"{v:.7g}") if isinstance(v, float) else v


if __name__ == "__main__":
    now = summary()
    changes = differences(json.loads(EXPECTED.read_text()), now) if EXPECTED.exists() else ["no expected file yet"]
    print("\n".join(changes) or "The examples give the expected numbers.")
    if "--write" in sys.argv:
        EXPECTED.write_text(json.dumps(_rounded(now), indent=1) + "\n")
        print(f"wrote {EXPECTED}")
    elif changes:
        raise SystemExit(1)
