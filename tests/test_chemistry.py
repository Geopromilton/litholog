"""Hydrochemistry checked against published figures and hand calculations."""

import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from litholog import chemplots as cp
from litholog import hydrochem as hc
from litholog import quality as wq
from litholog.io import load_project
from litholog.speciation import saturation_indices

ROOT = Path(__file__).resolve().parents[1]
TUTORIAL = ROOT / "examples" / "tutorial" / "water_chemistry.csv"


@pytest.fixture(scope="module")
def samples():
    return hc.load_chemistry(TUTORIAL)


def _meq(**ions):
    return {k: v * hc.EQ_WEIGHTS[k] for k, v in ions.items()}


def test_saturation_indices_match_the_phreeqc_manual():
    """Example 1 of the PHREEQC 3 manual: seawater, 25 C, pH 8.22 (USGS Techniques and Methods 6-A43)."""
    ppm = dict(ca=412.3, mg=1291.8, na=10768.0, k=399.1, cl=19353.0, hco3=141.682, so4=2712.0)
    df = pd.DataFrame([{**{k: v * 1.023 for k, v in ppm.items()}, "ph": 8.22}])
    si = saturation_indices(df, density=1.023).iloc[0]
    assert si["si_calcite"] == pytest.approx(0.68, abs=0.04)
    assert si["si_dolomite"] == pytest.approx(2.24, abs=0.06)
    assert si["si_gypsum"] == pytest.approx(-0.64, abs=0.02)
    assert si["log_pco2"] == pytest.approx(-3.48, abs=0.04)
    assert si["ionic_strength"] == pytest.approx(0.6745, abs=0.002)


def test_saturation_indices_need_ph_and_the_major_ions(samples):
    assert saturation_indices(samples.drop(columns="ph")).isna().all(axis=None)
    d = samples.copy()
    d.loc[0, "ca"] = np.nan
    si = saturation_indices(d)
    assert si.loc[0].isna().all() and si.loc[1, "si_calcite"] == si.loc[1, "si_calcite"]
    assert si["si_fluorite"].isna().all()  # no fluoride in the table


def test_piper_position_of_end_members():
    """Pure Ca-HCO3 water plots at the left corner of the diamond, Na-Cl at the right, Ca-Cl on top."""
    d = pd.DataFrame([_meq(ca=5, mg=0, na=0, hco3=5, cl=0, so4=0), _meq(ca=0, mg=0, na=5, hco3=0, cl=5, so4=0),
                      _meq(ca=5, mg=0, na=0, hco3=0, cl=5, so4=0), _meq(ca=0, mg=0, na=5, hco3=5, cl=0, so4=0)])
    (_c, _a, (x, y)) = hc.piper_xy(hc._parts(d), 0.25)
    mid, base, h = 1.125, 0.25 * math.sqrt(3) / 2, math.sqrt(3) / 2
    assert np.allclose(x, [mid - 0.5, mid + 0.5, mid, mid])
    assert np.allclose(y, [base + h, base + h, base + 2 * h, base])


def test_chadha_fields():
    d = pd.DataFrame([_meq(ca=3, mg=1, na=1, hco3=4, cl=0.5, so4=0.5), _meq(ca=3, mg=1, na=1, hco3=1, cl=3, so4=1),
                      _meq(ca=1, mg=0, na=4, hco3=1, cl=4, so4=0), _meq(ca=1, mg=0, na=4, hco3=4, cl=1, so4=0),
                      {**_meq(ca=1, mg=0, na=4, hco3=4, cl=1), "so4": np.nan}])
    c = hc.chadha_xy(d)
    assert list(c["field"]) == [1, 2, 3, 4, 0]
    assert c.loc[0, "x"] == pytest.approx(60.0) and c.loc[0, "y"] == pytest.approx(60.0)


@pytest.mark.parametrize("ec,na,zone", [
    (500, 30, "Excellent to good"), (1500, 30, "Good to permissible"), (1500, 60, "Permissible to doubtful"),
    (500, 85, "Permissible to doubtful"), (2500, 50, "Doubtful to unsuitable"), (2900, 69, "Doubtful to unsuitable"),
    (1500, 90, "Unsuitable"), (3500, 10, "Unsuitable")])
def test_wilcox_class_agrees_with_the_drawn_zone(ec, na, zone):
    from matplotlib.path import Path as P

    assert hc.wilcox_class(ec, na) == zone
    drawn = [n for n, _c, pts in hc.WILCOX_ZONES if P(pts).contains_point((ec, na))]
    assert drawn == [zone]


def test_ewqi_by_hand(samples):
    """Entropy weights and index worked out again with plain loops."""
    v = wq.parameters(samples)
    use = [p for p in wq.EWQI_PARAMS if v[p].notna().all()]
    m = v[use].to_numpy()
    lo, hi = np.percentile(m, [1, 99], axis=0)
    ent = []
    for j in range(len(use)):
        col = [min(max(x, lo[j]), hi[j]) for x in m[:, j]]
        y = [(x - min(col)) / (max(col) - min(col)) for x in col]
        p = [k / sum(y) for k in y]
        ent.append(-sum(k * math.log(k) for k in p if k > 0) / math.log(len(p)))
    w = [(1 - e) / sum(1 - k for k in ent) for e in ent]
    row = 7
    q = [abs(m[row, j] - 7) / 1.5 * 100 if p == "ph" else m[row, j] / wq.LIMITS[p][0] * 100 for j, p in enumerate(use)]
    index, table = wq.ewqi(samples)
    assert table["weight"].sum() == pytest.approx(1.0)
    assert np.allclose(table["weight"], w)
    assert index.iloc[row] == pytest.approx(sum(a * b for a, b in zip(q, w)))
    assert wq.ewqi_class([10, 50, 149, 250, np.nan]) == ["Excellent", "Good", "Medium", "Extremely poor", ""]


def test_ewqi_needs_enough_samples(samples):
    assert wq.ewqi(samples.head(3))[0].isna().all()


def test_iwqi_limits_of_the_scheme():
    """Every parameter in the middle of its best class scores 92.5."""
    d = pd.DataFrame([{**_meq(ca=1.3, mg=0.7, na=2.5, hco3=1.25, cl=2.5, so4=0.8), "ec": 475}])
    assert hc.indices(d)["sar"].iloc[0] == pytest.approx(2.5)
    assert wq.iwqi(d).iloc[0] == pytest.approx(92.5, abs=0.01)


def test_hazard_quotients():
    hq = wq.hazard_quotients(pd.DataFrame({"f": [1.5], "no3": [71.0]})).iloc[0]
    assert hq["hq_f_children"] == pytest.approx(1.5 * 0.85 / (15 * 0.06))
    assert hq["hq_no3_men"] == pytest.approx(71 * 2.5 / (65 * 7.1))
    a, b = (wq.monte_carlo_hq(pd.DataFrame({"f": [1.5, 2.0]})) for _ in range(2))
    assert all(np.array_equal(a[k], b[k]) for k in a)          # the run can be repeated


def test_medians_give_one_row_per_well_and_year():
    d = pd.DataFrame({"borehole_id": ["A", "A", "A", "B"], "date": ["2020-01-05", "2020-06-01", "2021-01-01", "2020-01-01"],
                      "ca": [10.0, 30.0, 50.0, 7.0]})
    m = hc.medians(d)
    assert list(zip(m["borehole_id"], m["year"], m["ca"])) == [("A", "2020", 20.0), ("A", "2021", 50.0), ("B", "2020", 7.0)]


@pytest.mark.parametrize("name", list(cp.DIAGRAMS))
@pytest.mark.parametrize("by", [None, "aquifer"])
def test_every_figure_draws_the_samples(samples, name, by):
    fig = cp.draw(name, samples, by=by)
    marks = sum(len(a.collections) + len(a.patches) + len(a.lines) for a in fig.axes)
    assert marks > 10
    text = " ".join(t.get_text() for t in fig.findobj(matplotlib.text.Text))
    assert "\u2013" not in text and "\u2014" not in text      # plain hyphens only
    plt.close(fig)


@pytest.mark.parametrize("name", list(cp.DIAGRAMS))
def test_figures_survive_poor_tables(name):
    one = pd.DataFrame([{"borehole_id": "A", **_meq(ca=2, mg=1, na=1, hco3=3, cl=0.5, so4=0.5)}])
    blank = pd.DataFrame([{"borehole_id": "A", "ca": 40.0}])
    for d in (one, blank):
        plt.close(cp.draw(name, d))


def test_quality_map(samples):
    project = load_project(ROOT / "examples" / "sample_project.xlsx")
    fig = cp.draw(cp.MAP, samples, project=project, parameter="hardness")
    assert "leave-one-out" in " ".join(t.get_text() for t in fig.findobj(matplotlib.text.Text))
    plt.close(fig)
    with pytest.raises(ValueError, match="None of the samples"):
        cp.quality_map(project, samples.assign(borehole_id="elsewhere"), "hardness")


def test_missing_ion_is_not_a_zero(samples):
    d = samples.copy()
    d.loc[2, "so4"] = np.nan
    r = hc.analyse(d)
    assert r.loc[2, "water_type"] == "incomplete" and np.isnan(r.loc[2, "sar"]) and np.isnan(r.loc[2, "cbe_pct"])
    assert r.loc[3, "water_type"] != "incomplete"
