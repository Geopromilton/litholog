"""Pit optimiser, grade figures, surfaces, surveys, wells and the reading of elevation models."""

import itertools
import zlib

import numpy as np
import pandas as pd
import pytest

from litholog import earthworks, gradeplots, pit
from litholog.aquifer import wells_from_project
from litholog.dem import DEM, load_dem, rectify_collars
from litholog.grade_model import GradeBlockModel, build_grade_model
from litholog.io import load_project
from litholog.patterns import PATTERNS, Legend, resolve_pattern
from litholog.project import Borehole
from litholog.survey import survey_figure, trajectory_table
from litholog.wellplot import _dia, well_figure

DEMO = "examples/sample_project.xlsx"


@pytest.fixture(scope="module")
def demo():
    from pathlib import Path

    return load_project(Path(__file__).parents[1] / DEMO)


@pytest.fixture(scope="module")
def grades(demo):
    return build_grade_model(demo, ["fe"], cell=150, dz=10, method="idw", composite_len=2.0)


def _blocks(g, cell=10.0, dz=10.0):
    nz, ny, nx = g.shape
    return GradeBlockModel((np.arange(nx) + .5) * cell, (np.arange(ny) + .5) * cell, (np.arange(nz) + .5) * dz, cell, dz,
                           {"fe": g}, np.ones(g.shape, np.float32), np.ones(g.shape, bool))


def test_pit_is_the_best_of_every_possible_pit():
    """Against every pit that keeps 45 degree walls, on 60 random small sections."""
    rng = np.random.default_rng(1)
    nz, nx = 3, 5
    pits = [d for d in itertools.product(range(nz + 1), repeat=nx) if all(abs(a - b) <= 1 for a, b in zip(d, d[1:]))]
    for _ in range(60):
        g = rng.choice([0, 0, 0, 20, 60, 100], size=(nz, 1, nx)).astype(float)
        mining, processing = rng.choice([.05, .1, .2]), 0.1
        s = pit.optimise(_blocks(g), "fe", np.full((1, nx), nz * 10.0), 1.0, mining, processing, 1.0, 45, "%", pad=0)
        gain = g * 0.01 - processing
        v = 1000 * (np.where(gain > 0, gain, 0) - mining)
        best = max(sum(v[nz - k:, 0, i].sum() for i, k in enumerate(d)) for d in pits)
        assert s.summary["value"] == pytest.approx(best, abs=1e-6)


def test_pit_walls_and_refusals():
    g = np.zeros((4, 9, 9))
    g[0, 4, 4] = 100.0
    m = _blocks(g)
    top = np.full((9, 9), 40.0)
    s = pit.optimise(m, "fe", top, 1000.0, 0.1, 1.0, 1.0, 45, "%", pad=0)
    d = top - s.floor
    assert d[4, 4] == 40 and d[4, 5] == 30 and d[4, 7] == 10 and d[4, 8] == 0      # one block out, one block up
    assert not pit.optimise(m, "fe", top, 0.001, 0.1, 1.0, 1.0, 45, "%", pad=0).mined.any()
    with pytest.raises(ValueError):
        pit.optimise(m, "fe", top, 1.0, 0.1, 1.0, 90.0, 45)


def test_every_grade_figure_draws(grades):
    import matplotlib.pyplot as plt

    for name in gradeplots.FIGURES:
        fig = gradeplots.draw(name, grades, "fe", "Test")
        text = " ".join(t.get_text() for t in fig.findobj(plt.Text))
        assert "\u2013" not in text and "\u2014" not in text, name
        plt.close(fig)


def test_grade_tonnage_adds_up(grades):
    t = grades.grade_tonnage([0.0, 20.0, 40.0], "fe")
    f = grades.to_frame()
    tonnes = f["density"] * f["dx"] * f["dy"] * f["dz"]
    for c, row in zip((0.0, 20.0, 40.0), t.itertuples()):
        k = f["fe"] >= c
        assert row.ore_tonnes == pytest.approx(tonnes[k].sum(), rel=1e-5)
        assert row.avg_grade == pytest.approx(np.average(f["fe"][k], weights=tonnes[k]), rel=1e-5)


def test_cut_and_fill_between_a_plane_and_a_level(demo):
    """The ground of a tilted plane against a level gives the volume of a wedge."""
    import copy

    p = copy.deepcopy(demo)
    b = p.boreholes
    b["elevation"] = 100.0 + (b["x"] - b["x"].min()) * 0.01
    n = 121
    dem = DEM(np.tile(100.0 + (np.linspace(b["x"].min() - 100, b["x"].max() + 100, n) - b["x"].min()) * 0.01, (n, 1)),
              b["x"].min() - 100, b["y"].max() + 100, (np.ptp(b["x"]) + 200) / (n - 1), (np.ptp(b["y"]) + 200) / (n - 1))
    vol, diff = earthworks.compare_surfaces(p, "ground", "level:100", 25, 2.0, dem)
    X, _ = np.meshgrid(diff.x, diff.y)
    ok = np.isfinite(diff.z)
    assert vol.net_volume_m3 == pytest.approx(((X[ok] - b["x"].min()) * 0.01).sum() * diff.cell ** 2, rel=1e-6)
    assert vol.cut_tonnes == pytest.approx(2 * vol.cut_volume_m3)
    with pytest.raises(ValueError):
        earthworks.surface_on_grid(p, "top:NOTHING", diff.x, diff.y)


def test_survey_table_and_dog_leg(demo):
    t = trajectory_table(demo)
    one = t[t["borehole_id"] == "BH-01"]
    assert one["z"].iloc[-1] == pytest.approx(demo["BH-01"].path([demo["BH-01"].depth])[0, 2])
    assert one["dogleg_per_30m"].iloc[1] == pytest.approx(1.5 * 30 / 28.2, rel=1e-3)       # -90 to -88.5 in 28.2 m
    survey_figure(demo)
    flat = load_project(DEMO)
    flat.survey = flat.survey.iloc[:0]
    with pytest.raises(ValueError, match="Survey"):
        survey_figure(flat)


def test_well_diagram(demo):
    assert _dia("150 mm") == 150 and _dia(6) == pytest.approx(152.4) and np.isnan(_dia("none"))
    well_figure(demo["BH-01"], demo.legend, "Test")
    with pytest.raises(ValueError, match="Construction"):
        well_figure(Borehole("X"), demo.legend)


def test_every_measuring_campaign_is_a_reading(demo):
    w = wells_from_project(demo)
    assert w.readings == ["2025-05-15", "2025-11-20", "latest"]
    assert w.values("2025-05-15")["dtw"].iloc[0] == 19.39
    assert w.values()["dtw"].iloc[0] == 8.28


def test_rock_names_become_patterns(demo):
    assert resolve_pattern("Granite") == "crosses" and resolve_pattern("fine_dots+clay") == "fine_dots+dashes"
    assert resolve_pattern("no such rock") == "blank"
    for c in ("SOIL", "CLAY", "SAND", "SHLE", "LST", "SNDS", "GRNT"):
        parts = demo.legend.get(c).pattern.split("+")
        assert parts != ["blank"] and set(parts) <= set(PATTERNS)
    assert Legend().updated([{"code": "SST"}]).get("SST").pattern == Legend().get("SST").pattern


def test_geotiff_with_the_floating_point_predictor(tmp_path):
    """The compression of the Copernicus tiles, written by hand and read back."""
    import struct

    H, W = 6, 8
    z = (np.arange(H * W, dtype=np.float32).reshape(H, W) * 1.5 + 100).astype(">f4")
    rows = z.view(np.uint8).reshape(H, W, 4).transpose(0, 2, 1).reshape(H, -1)
    diff = np.concatenate([rows[:, :1], np.diff(rows.astype(np.int16), axis=1).astype(np.uint8)], axis=1)
    data = zlib.compress(diff.tobytes())
    tags = [(256, 3, 1, W), (257, 3, 1, H), (258, 3, 1, 32), (259, 3, 1, 8), (262, 3, 1, 1), (273, 4, 1, 8),
            (277, 3, 1, 1), (278, 3, 1, H), (279, 4, 1, len(data)), (317, 3, 1, 3), (339, 3, 1, 3)]
    extra = struct.pack("<3d", 10, 10, 0), struct.pack("<6d", 0, 0, 0, 500, 900, 0)
    at = 8 + len(data) + (len(data) % 2)
    ifd = at + sum(map(len, extra))
    tags += [(33550, 12, 3, at), (33922, 12, 6, at + 24)]
    out = struct.pack("<2sHI", b"II", 42, ifd) + data + b"\0" * (len(data) % 2) + b"".join(extra)
    out += struct.pack("<H", len(tags))
    for tag, kind, n, v in tags:
        out += struct.pack("<HHI", tag, kind, n) + (struct.pack("<HH", v, 0) if kind == 3 else struct.pack("<I", v))
    f = tmp_path / "t.tif"
    f.write_bytes(out + struct.pack("<I", 0))
    d = load_dem(f)
    assert np.allclose(d.z, z.astype(float))
    assert (d.x0, d.y0) == (505, 895)


def test_metric_collars_on_a_geographic_dem():
    from pyproj import CRS, Transformer

    lon, lat = np.meshgrid(np.linspace(76.0, 76.1, 50), np.linspace(12.1, 12.0, 50))
    dem = DEM(100 + (lon - 76) * 1000, 76.0, 12.1, 0.1 / 49, 0.1 / 49, CRS.from_epsg(4326))
    x, y = Transformer.from_crs(4326, 32643, always_xy=True).transform(76.05, 12.05)

    class P:
        boreholes = pd.DataFrame({"borehole_id": ["A"], "x": [x], "y": [y], "elevation": [140.0]})
    assert rectify_collars(P, dem)["dem"].iloc[0] == pytest.approx(150, abs=0.1)


def test_all_logs_in_one_pdf(demo, tmp_path):
    import copy

    p = copy.copy(demo)
    p.boreholes = demo.boreholes.head(2)
    assert p.export_pdf_logs(tmp_path / "logs.pdf").stat().st_size > 20_000
