"""Cross-sections cut from the 3D model, their options and the names of their ends."""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pytest

from litholog import load_project
from litholog.grid import Interp
from litholog.horizons import build_horizon_model
from litholog.model3d import build_model
from litholog.section import _on_model, along_line, compass, ends, points_along, section_figure, through_boreholes

DEMO = Path(__file__).parents[1] / "litholog" / "data" / "sample_project.xlsx"


@pytest.fixture(scope="module")
def site():
    p = load_project(DEMO)
    return p, through_boreholes(p, ["BH-01", "BH-06", "BH-11", "BH-16"], "B-B'"), build_horizon_model(p, 60, 2, method=Interp(method="idw"))


def words(fig):
    out = [t.get_text() for ax in fig.axes for t in ax.texts]
    plt.close(fig)
    return out


def test_compass_and_ends(site):
    assert [compass(*d) for d in ((0, 1), (1, 1), (1, 0), (-1, -1), (-1, 0))] == ["N", "NE", "E", "SW", "W"]
    assert ends(site[1]) == ("B", "B'")
    text = words(section_figure(site[0], site[1], plan=False))
    assert {"B", "B'", "SW", "NE"} <= set(text)


def test_points_along_keeps_the_corners(site):
    s, x, y = points_along(site[1], 50)
    assert s[0] == 0 and s[-1] == pytest.approx(site[1].length)
    for vx, vy in site[1].vertices:
        assert np.hypot(x - vx, y - vy).min() < 1e-6


def test_model_section_honours_the_boreholes(site):
    """The top of each layer cut from the model passes near the logged top at each hole."""
    p, line, m = site
    for st in line.stations:
        bh = p.borehole(st.id)
        top = bh.elevation - float(bh.lithology["from"].iloc[3])
        got = float(_on_model(m, m.h_top[3], np.array([bh.x]), np.array([bh.y]))[0])
        assert abs(got - top) < 1.5, (st.id, got, top)


@pytest.mark.parametrize("datum", ["elevation", "depth"])
@pytest.mark.parametrize("kind", ["horizons", "voxel"])
def test_sections_from_both_models(site, datum, kind):
    p, line, m = site
    model = m if kind == "horizons" else build_model(p, 100, 4)
    fig = section_figure(p, line, model=model, datum=datum, plan=False, page="A4", notes=[(500, 100 if datum == "elevation" else -30, "Look here")])
    ax = fig.main_ax
    if kind == "voxel":
        shown = ax.collections[0].get_array()
        assert np.ma.count(shown) > 0.4 * shown.size
    else:
        assert len(ax.patches) > 20
    assert "Look here" in words(fig)


def test_layers_can_be_hidden(site):
    p, line, _ = site
    full, bare = (section_figure(p, line, plan=False, hide=h) for h in ((), ("layers", "names", "water", "wells", "grid", "patterns")))
    assert len(bare.main_ax.patches) < len(full.main_ax.patches)
    text = words(bare)
    assert "BH-06" not in text and "Water level" not in text
    plt.close(full)


def test_measuring():
    pytest.importorskip("PySide6")
    from types import SimpleNamespace

    from litholog.studio.sections import SectionTools

    a = SectionTools.measured(SimpleNamespace(kind="section"), (0, 100), (100, 0))
    assert "True length 141.4 m" in a and "dip 45.0" in a
    b = SectionTools.measured(SimpleNamespace(kind="map"), (0, 0), (-30, -40))
    assert "Distance 50.0 m" in b and "216.9" in b


def test_a_line_that_misses_the_site(site):
    with pytest.raises(ValueError):
        along_line(site[0], [(0, 0), (1, 1)], 10)
