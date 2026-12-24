"""Choices of the strip log: tracks, units, scale and paper."""

from dataclasses import replace
from pathlib import Path

import matplotlib.pyplot as plt
import pytest

from litholog import load_project
from litholog.striplog import FOOT, PAPER, Style, striplog_pages, tracks

DEMO = Path(__file__).parents[1] / "litholog" / "data" / "sample_project.xlsx"


@pytest.fixture(scope="module")
def project():
    return load_project(DEMO)


def words(fig):
    fig.canvas.draw()
    return [t.get_text() for ax in fig.axes for t in ax.texts]


def draw(project, **kw):
    bh = project.borehole("BH-04")
    figs = list(striplog_pages(bh, project.legend, Style(**kw)))
    out = [words(f) for f in figs]
    for f in figs:
        plt.close(f)
    return out


def test_tracks_follow_the_data_and_can_be_hidden(project):
    got = tracks(project.borehole("BH-04"))
    assert {"elev", "desc", "spt", "rec", "rqd", "well", "curve:Gamma"} <= set(got)
    assert any(t.startswith("Recovery") for t in draw(project)[0])
    text = draw(project, hide=("rec", "desc", "curve:Gamma"))[0]
    assert not any(t.startswith(("Recovery", "Description", "Gamma")) for t in text)
    assert any(t.startswith("RQD") for t in text)


def test_feet(project):
    bh = project.borehole("BH-04")
    text = " ".join(draw(project, unit="ft")[0])
    assert f"{round(bh.depth * FOOT, 2):g} ft bgl" in text and "(ft bgl)" in text and "m bgl" not in text


def test_scale_sets_the_number_of_sheets(project):
    s = Style(scale=200)
    pages = draw(project, scale=200)
    n = project.borehole("BH-04").depth / (s.body_h * 0.2)
    assert len(pages) == int(n) + 1 and any("1:200" in t for t in pages[0])


@pytest.mark.parametrize("paper", list(PAPER))
def test_every_track_stays_on_the_paper(project, paper):
    """With all tracks on show none runs over the right margin."""
    s = replace(Style(max_curves=9).on_page(paper))
    fig = next(iter(striplog_pages(project.borehole("BH-04"), project.legend, s)))
    right = max(ax.get_position().x1 for ax in fig.axes)
    assert right <= 1 - s.margin / s.page_w + 1e-6
    plt.close(fig)
