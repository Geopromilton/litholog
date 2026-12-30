"""Interpolation, contours and volumes against answers worked out by hand.

The site is a square of 300 m by 300 m with a borehole every 100 m. Its layers are flat or thin out along a
straight line, so each volume is thickness times 90,000 m2. If a test here fails after a change, the change has
altered results: fix the code, never the expected number, unless the geologist has agreed to the new method.
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
import pytest

from litholog import calculate_cut_fill, export_contours_dxf
from litholog.aquifer import saturated_volumes, water_table, wells_from_project
from litholog.boundary import Boundary
from litholog.constraints import Constraint, Constraints
from litholog.earthworks import compare_surfaces
from litholog.grid import Grid, Interp, _variogram, borehole_values, grid_attribute, interpolate, leave_one_out
from litholog.horizons import build_horizon_model, horizon_solids, horizon_volumes, predict_log
from litholog.model3d import build_model
from litholog.patterns import Legend
from litholog.project import Project, empty_table
from litholog.property3d import build_property, parameters
from litholog.recharge import wtf_recharge
from litholog.strat import build_strat_model

AREA = 90_000.0  # m2
XY = [(x, y) for y in (0.0, 100.0, 200.0, 300.0) for x in (0.0, 100.0, 200.0, 300.0)]


def _site(sand_at=lambda x: 10.0, collar=lambda x: 100.0, water=None, gamma=None):
    """SAND over CLAY (to 25 m) over GRA (to 40 m), with the thickness of the sand given along x."""
    collars, layers, levels, logs = [], [], [], []
    for n, (x, y) in enumerate(XY, 1):
        bid = f"H{n:02d}"
        s = sand_at(x)
        collars.append((bid, x, y, collar(x), 40.0))
        layers += [(bid, 0.0, s, "SAND", "")] if s > 0 else []
        layers += [(bid, s, 25.0, "CLAY", ""), (bid, 25.0, 40.0, "GRA", "")]
        for date, depth in water or ():
            levels.append((bid, pd.Timestamp(date), depth))
        if gamma is not None:
            logs += [(bid, d, "Gamma", gamma(x, d), "API") for d in np.arange(1.0, 40.0, 2.0)]
    tables = {k: empty_table(k) for k in ("construction", "geotech", "water_quality", "survey", "assays", "fractures")}
    tables["boreholes"] = pd.DataFrame(collars, columns=["borehole_id", "x", "y", "elevation", "total_depth"])
    tables["lithology"] = pd.DataFrame(layers, columns=["borehole_id", "from", "to", "code", "description"])
    tables["water_levels"] = pd.DataFrame(levels, columns=["borehole_id", "date", "depth"])
    tables["downhole"] = pd.DataFrame(logs, columns=["borehole_id", "depth", "parameter", "value", "unit"])
    return Project(name="square", legend=Legend(), **tables)


@pytest.fixture(scope="module")
def square():
    return Boundary([np.array([(0.0, 0.0), (300.0, 0.0), (300.0, 300.0), (0.0, 300.0)])])


@pytest.fixture(scope="module")
def flat():
    return _site(water=[("2025-05-15", 8.0), ("2025-11-20", 5.0)])


def _volumes(model):
    return model.volumes().set_index("code")["volume_m3"]


# --- volumes ------------------------------------------------------------------------------------


@pytest.mark.parametrize("datum", ["depth", "elevation"])
def test_voxel_volumes_of_flat_layers(flat, square, datum):
    v = _volumes(build_model(flat, cell=10, dz=1.0, boundary=square, datum=datum))
    assert v["SAND"] == pytest.approx(10 * AREA, rel=1e-6)
    assert v["CLAY"] == pytest.approx(15 * AREA, rel=1e-6)
    assert v["GRA"] == pytest.approx(15 * AREA, rel=1e-6)
    assert v.sum() == pytest.approx(40 * AREA, rel=1e-6)


@pytest.mark.parametrize("method", ["idw", "linear", "smooth", "kriging"])
def test_horizon_volumes_of_flat_layers(flat, square, method):
    m = build_horizon_model(flat, cell=10, dz=1.0, method=method, boundary=square)
    v = _volumes(m)
    assert v["SAND"] == pytest.approx(10 * AREA, rel=1e-5)
    assert v["CLAY"] == pytest.approx(15 * AREA, rel=1e-5)
    assert v["GRA"] == pytest.approx(15 * AREA, rel=1e-5)
    t = horizon_volumes(m).set_index("code")
    assert t.loc["SAND", "mean_thickness_m"] == pytest.approx(10.0, rel=1e-5)
    assert t.loc["SAND", "area_present_pct"] == pytest.approx(100.0)


def test_volume_of_a_wedge(square):
    """Sand 5 m thick in the west and 20 m in the east: 12.5 m on average. The clay takes the rest of the 25 m."""
    m = build_horizon_model(_site(sand_at=lambda x: 5 + x / 20), cell=10, dz=1.0, method="linear", boundary=square)
    v = _volumes(m)
    assert v["SAND"] == pytest.approx(12.5 * AREA, rel=1e-6)
    assert v["CLAY"] == pytest.approx(12.5 * AREA, rel=1e-6)
    assert v["GRA"] == pytest.approx(15 * AREA, rel=1e-6)


def test_volume_of_a_layer_that_pinches_out(square):
    """Sand 10 m thick up to x = 100 and absent from x = 200. In between, the straight-line thickness is multiplied
    by a presence factor that falls from 1 to 0 while the straight line goes from 65 % to 35 %."""
    m = build_horizon_model(
        _site(sand_at=lambda x: 10.0 if x < 150 else 0.0), cell=10, dz=1.0, method="linear", boundary=square
    )
    left = 1 - (np.arange(105.0, 200, 10) - 100) / 100  # 0.95 ... 0.05 at the cell centres
    between = (10 * left * np.clip((left - 0.35) / 0.30, 0, 1)).sum() * 10 * 300
    v = _volumes(m)
    assert v["SAND"] == pytest.approx(10 * 100 * 300 + between, rel=1e-6)
    assert v.sum() == pytest.approx(40 * AREA, rel=1e-6)


def test_volumes_do_not_depend_on_a_sloping_ground(square):
    flat_layers = _site(collar=lambda x: 100 + x / 10)
    v = _volumes(build_horizon_model(flat_layers, cell=10, dz=1.0, method="linear", boundary=square))
    assert v["SAND"] == pytest.approx(10 * AREA, rel=1e-6)
    assert v.sum() == pytest.approx(40 * AREA, rel=1e-6)


def test_solids_hold_the_layers_between_the_outer_cell_centres(flat, square):
    """Volume of the closed meshes that are drawn and exported (divergence theorem).

    The meshes run from cell centre to cell centre, so they stop half a cell inside the study area: 290 m by 290 m
    here, against the full 300 m by 300 m of the volume table."""
    m = build_horizon_model(flat, cell=10, dz=1.0, method="linear", boundary=square)
    thick = {"SAND": 10, "CLAY": 15, "GRA": 15}
    solids = horizon_solids(m)
    assert {s.code for s in solids} == set(thick)
    for s in solids:
        a, b, c = (s.verts[s.faces[:, k]] - s.verts.mean(axis=0) for k in range(3))
        volume = abs(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6
        assert volume == pytest.approx(thick[s.code] * 290**2, rel=1e-3), s.code


def test_strat_model_of_flat_layers(flat, square):
    m = build_strat_model(flat, ["SAND", "CLAY", "GRA"], cell=10, dz=1.0, boundary=square)
    v = _volumes(m)
    assert v["SAND"] == pytest.approx(10 * AREA, rel=1e-5)
    assert v["CLAY"] == pytest.approx(15 * AREA, rel=1e-5)


def test_absent_polygon_takes_the_sand_out(flat, square):
    """No sand in the western third. The hole still ends at 40 m, so the lowest unit takes up its 10 m."""
    west = np.array([(-50.0, -50.0), (100.0, -50.0), (100.0, 350.0), (-50.0, 350.0)])
    c = Constraints([Constraint("c:SAND", "absent", west)])
    v = _volumes(build_horizon_model(flat, cell=10, dz=1.0, method="linear", boundary=square, constraints=c))
    assert v["SAND"] == pytest.approx(10 * AREA * 2 / 3, rel=1e-6)
    assert v["CLAY"] == pytest.approx(15 * AREA, rel=1e-6)
    assert v["GRA"] == pytest.approx((15 + 10 / 3) * AREA, rel=1e-6)


def test_saturated_volume_and_storage(flat, square):
    """Water at 5 m: half of the sand is saturated and with Sy = 0.2 it stores 90,000 m3."""
    m = build_model(flat, cell=10, dz=1.0, boundary=square)
    t = m.volumes(sy={"SAND": 0.2}).set_index("code")
    assert t.loc["SAND", "sat_volume_m3"] == pytest.approx(5 * AREA, rel=1e-6)
    assert t.loc["SAND", "sat_storage_m3"] == pytest.approx(AREA, rel=1e-6)
    assert t.loc["GRA", "sat_volume_m3"] == pytest.approx(15 * AREA, rel=1e-6)


def test_recharge_of_a_three_metre_rise(flat, square):
    """From 8 m to 5 m in sand with Sy = 0.2: 3 x 0.2 x 90,000 m3 = 0.054 million m3, plus the draft."""
    m = build_model(flat, cell=10, dz=1.0, boundary=square)
    wells = wells_from_project(flat)
    dry, wet = wells.readings[0], wells.readings[-1]
    s = saturated_volumes(m, water_table(m, wells, dry)).set_index("code")
    assert s.loc["SAND", "saturated_mcm"] == pytest.approx(2 * AREA / 1e6, rel=1e-6)
    r = wtf_recharge(m, wells, dry, wet, {"SAND": 0.2}, draft_mcm=0.01, rainfall_mm=1000)
    assert r.mean_rise_m == pytest.approx(3.0)
    assert r.storage_change_mcm == pytest.approx(0.054, rel=1e-6)
    assert r.recharge_mcm == pytest.approx(0.064, rel=1e-6)
    assert r.rainfall_mcm == pytest.approx(0.09, rel=1e-6)


def test_cut_and_fill_between_named_surfaces(flat, square):
    cut, _ = compare_surfaces(flat, "ground", "level:97.5", cell=10, boundary=square, density=2.0)
    assert (cut.cut_volume_m3, cut.fill_volume_m3) == pytest.approx((2.5 * AREA, 0.0))
    assert cut.cut_tonnes == pytest.approx(5 * AREA)
    to_clay, _ = compare_surfaces(flat, "ground", "top:CLAY", cell=10, boundary=square)
    assert to_clay.cut_volume_m3 == pytest.approx(10 * AREA, rel=1e-6)


def test_cut_and_fill_needs_grids_of_one_shape():
    x = np.arange(3) * 10.0
    with pytest.raises(ValueError, match="identical"):
        calculate_cut_fill(Grid(x, x, np.zeros((3, 3)), 10.0), Grid(x, x[:2], np.zeros((2, 3)), 10.0))


def test_isopach_volume_of_the_map(flat, square):
    g, _ = grid_attribute(flat, "thickness:SAND", cell=10, boundary=square)
    assert np.where(g.valid, g.z, 0).sum() * g.cell**2 == pytest.approx(10 * AREA, rel=1e-6)


def test_predicted_log_between_holes(flat):
    log = predict_log(flat, 150.0, 150.0)
    assert [c for *_, c in log] == ["SAND", "CLAY", "GRA"]
    assert np.allclose([t[:2] for t in log], [(0, 10), (10, 25), (25, 40)])


# --- interpolation --------------------------------------------------------------------------------


def _one(px, pv, x, method, **kw):
    z = interpolate(px, np.zeros(len(px)), pv, np.array([float(x)]), np.array([0.0]), method, **kw)
    return float(z[0, 0])


def test_idw_weights_by_hand():
    """Holes at 0 and 40 m with 10 and 20, estimated at 10 m: weights 1/10^p and 1/30^p."""
    assert _one([0, 40], [10, 20], 10, "idw") == pytest.approx((10 * 9 + 20) / 10)
    assert _one([0, 40], [10, 20], 10, "idw", power=1.0) == pytest.approx((10 * 3 + 20) / 4)
    assert _one([0, 40], [10, 20], 0, "idw") == 10


def test_idw_search_limits():
    px, pv = [0, 40, 100], [10, 20, 90]
    two = Interp("idw", neighbours=2)
    assert _one(px, pv, 10, two) == pytest.approx(11.0)  # the third hole is left out
    assert _one(px, pv, 10, Interp("idw", radius=35)) == pytest.approx(11.0)
    assert _one(px, pv, 10, Interp("idw", radius=5)) == 10  # none in reach: the nearest one


@pytest.mark.parametrize("method", ["linear", "smooth"])
def test_triangulation_reproduces_a_plane(method):
    x, y = np.array(XY).T
    gx, gy = np.arange(5.0, 300, 10), np.arange(5.0, 300, 10)
    z = interpolate(x, y, 50 + 0.1 * x - 0.05 * y, gx, gy, method)
    X, Y = np.meshgrid(gx, gy)
    assert np.allclose(z, 50 + 0.1 * X - 0.05 * Y, atol=0.01)


def test_variogram_models():
    """Nugget 1, sill 5, range 100."""
    assert float(_variogram("spherical", 50.0, 1, 5, 100)) == pytest.approx(1 + 4 * 0.6875)
    assert float(_variogram("exponential", 100.0, 1, 5, 100)) == pytest.approx(1 + 4 * (1 - np.exp(-3)))
    assert float(_variogram("gaussian", 50.0, 1, 5, 100)) == pytest.approx(1 + 4 * (1 - np.exp(-0.75)))
    for kind in ("spherical", "exponential", "gaussian"):
        assert float(_variogram(kind, 0.0, 1, 5, 100)) == 0.0


@pytest.mark.parametrize("kind", ["spherical", "exponential", "gaussian"])
def test_kriging_weights_by_hand(kind):
    """Two holes: w1 = 1/2 + (g(d2) - g(d1)) / (2 g(D)) from the ordinary-kriging equations."""
    spec = Interp("kriging", variogram=kind, nugget=0.5, sill=4.0, range=90.0)
    g = lambda h: float(_variogram(kind, h, 0.5, 4.0, 90.0))  # noqa: E731
    w = 0.5 + (g(30.0) - g(10.0)) / (2 * g(40.0))
    assert _one([0, 40], [10, 20], 10, spec) == pytest.approx(10 * w + 20 * (1 - w), rel=1e-9)


def test_local_kriging_uses_only_its_neighbours():
    """With two neighbours the far hole has no say; with all of them the two routes agree."""
    base = dict(nugget=0.5, sill=4.0, range=90.0)
    near = _one([0, 40], [10, 20], 10, Interp("kriging", **base))
    assert _one([0, 40, 400], [10, 20, 900], 10, Interp("kriging", neighbours=2, **base)) == pytest.approx(near)
    everything = _one([0, 40, 70], [10, 20, 5], 10, Interp("kriging", **base))
    wide = _one([0, 40, 70], [10, 20, 5], 10, Interp("kriging", radius=1000, **base))
    assert wide == pytest.approx(everything, rel=1e-9)


def test_unknown_method_and_attribute_are_refused(flat):
    with pytest.raises(ValueError, match="Unknown gridding"):
        interpolate([0, 1], [0, 1], [1, 2], [0.5], [0.5], "spline")
    with pytest.raises(ValueError, match="Unknown attribute"):
        borehole_values(flat, "colour")


def test_leave_one_out_on_a_plane():
    x, y = np.array(XY).T
    est, r2 = leave_one_out(x, y, 0.1 * x + 0.2 * y, "linear")
    inner = (x > 0) & (x < 300) & (y > 0) & (y < 300)
    assert np.allclose(est[inner], (0.1 * x + 0.2 * y)[inner], atol=1e-6)
    assert 0 < r2 <= 1


def test_borehole_attributes(flat):
    expect = {"ground": 100, "top:CLAY": 90, "base:CLAY": 75, "depth:GRA": 25, "thickness:SAND": 10}
    expect |= {"water": 95, "dtw": 5, "total_depth": 40}
    for attr, v in expect.items():
        assert np.allclose(borehole_values(flat, attr)["value"], v), attr


# --- contours -------------------------------------------------------------------------------------


def test_contours_of_a_slope_lie_where_they_should(tmp_path):
    """z = x / 10 on a grid: the 10 m contour runs along x = 100 and the 20 m one along x = 200."""
    x = np.arange(5.0, 300, 10)
    grid = Grid(x, x, np.tile(x / 10, (len(x), 1)), 10.0)
    text = export_contours_dxf(grid, tmp_path / "c.dxf", levels=[10, 20]).read_text(encoding="ascii")
    points = re.findall(r"\bVERTEX\b.*?\n\s*10\n\s*(\S+)\n\s*20\n\s*(\S+)\n\s*30\n\s*(\S+)", text, re.S)
    assert len(points) >= 4
    seen = {(round(float(px), 6), float(pz)) for px, _, pz in points}
    assert seen == {(100.0, 10.0), (200.0, 20.0)}


# --- measured properties in 3D --------------------------------------------------------------------


def test_property_model_keeps_a_constant_and_counts_volume(square):
    p = _site(gamma=lambda x, d: 60.0)
    m = build_model(p, cell=20, dz=2.0, boundary=square)
    pm = build_property(p, m, "Gamma")
    assert parameters(p) == ["Gamma"] and pm.unit == "API"
    assert pm.stats()["min"] == pytest.approx(60.0) and pm.stats()["max"] == pytest.approx(60.0)
    assert pm.volume_between() == pytest.approx(40 * AREA, rel=1e-6)
    assert pm.volume_between(lo=61) == 0


def test_property_model_honours_the_readings(square):
    """Low gamma above 20 m and high below: each half of the block has half of the volume."""
    p = _site(gamma=lambda x, d: 20.0 if d < 20 else 120.0)
    m = build_model(p, cell=20, dz=2.0, boundary=square)
    pm = build_property(p, m, "Gamma", neighbours=2)
    assert pm.volume_between(hi=70) == pytest.approx(20 * AREA, rel=1e-6)
    assert pm.volume_between(lo=70) == pytest.approx(20 * AREA, rel=1e-6)
    with pytest.raises(ValueError, match="No downhole readings"):
        build_property(p, m, "Sonic")


@pytest.mark.parametrize(
    "neighbours",
    [
        pytest.param(1, marks=pytest.mark.xfail(strict=True, reason="one neighbour gives a whole level one value")),
        2,
    ],
)
def test_property_is_placed_at_its_depth(square, neighbours):
    """A reading that equals its depth comes back as the depth of each block, on a sloping ground too."""
    p = _site(gamma=lambda x, d: d, collar=lambda x: 100 + x / 10)
    m = build_model(p, cell=20, dz=2.0, boundary=square)
    pm = build_property(p, m, "Gamma", neighbours=neighbours, log=False)
    off = pm.values - (m.ground[None] - m.z[:, None, None])
    off = off[np.isfinite(pm.values)]
    assert np.abs(off).max() < 2.0 and abs(off.mean()) < 0.2  # readings are 2 m apart
