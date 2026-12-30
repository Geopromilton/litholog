"""The example data: it loads, keeps its numbers, draws its figures and shows bad data for what it is."""

from __future__ import annotations

import json
import re

import matplotlib

matplotlib.use("Agg")

import examples_summary as ex
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from litholog import load_project, save_striplog, validate
from litholog.cli import main
from litholog.io import COLUMN_ALIASES, NUMERIC, SHEET_ALIASES, _match_table, _standardize
from litholog.project import TABLE_COLUMNS

FROM, TO = "From (m)", "To (m)"


@pytest.fixture(scope="module")
def example():
    return load_project(ex.WORKBOOK)


@pytest.fixture(scope="module")
def sheets():
    return pd.read_excel(ex.WORKBOOK, sheet_name=["Boreholes", "Lithology"])


def _save(path, boreholes, lithology):
    with pd.ExcelWriter(path) as xw:
        boreholes.to_excel(xw, sheet_name="Boreholes", index=False)
        lithology.to_excel(xw, sheet_name="Lithology", index=False)
    return path


# --- the files themselves -------------------------------------------------------------------------


def test_examples_have_no_errors(example):
    assert len(example.ids) == 16
    assert [str(i) for i in validate(example) if i.level == "error"] == []


def test_installed_copies_are_the_same_files():
    """The program opens the copies in litholog/data, so both must change together."""
    data = ex.ROOT / "litholog" / "data"
    assert (data / "sample_project.xlsx").read_bytes() == ex.WORKBOOK.read_bytes()
    for f in sorted(ex.TUTORIAL.iterdir()):
        # Text files may be checked out with Windows line ends in one place and not in the other.
        assert (data / "tutorial" / f.name).read_text("utf-8") == f.read_text("utf-8"), f.name


def test_examples_give_the_expected_numbers():
    expected = json.loads(ex.EXPECTED.read_text())
    changes = ex.differences(expected, ex.summary())
    assert not changes, "Results of the example data have changed:\n" + "\n".join(changes)


# --- what input files may look like ---------------------------------------------------------------


def test_input_format_is_backward_compatible():
    """Every sheet, column and heading that a file could use before is still read the same way."""
    was = json.loads((ex.ROOT / "tests" / "data" / "input_schema.json").read_text())
    for table, columns in was["columns"].items():
        assert set(columns) <= set(TABLE_COLUMNS[table]), table
    for table, columns in was["numeric"].items():
        assert set(columns) <= set(NUMERIC[table]), table
    for table, names in was["sheet_names"].items():
        assert set(names) <= set(SHEET_ALIASES[table]), table
        assert {_match_table(n) for n in names} == {table}
    for table, columns in was["headings"].items():
        for column, names in columns.items():
            assert set(names) <= set(COLUMN_ALIASES[table][column]), (table, column)
            for name in names:
                assert column in _standardize(pd.DataFrame({name: ["1"]}), table), (table, name)


def test_depths_are_metres_below_the_collar(example):
    bh = example.borehole("BH-01")
    assert bh.lithology["from"].iloc[0] == 0 and (bh.lithology["to"] > bh.lithology["from"]).all()
    assert bh.lithology["to"].max() == bh.total_depth
    x, y, z = bh.path([0.0])[0]
    assert (x, y, z) == pytest.approx((bh.x, bh.y, bh.elevation))


# --- bad data -------------------------------------------------------------------------------------


def _set(table, row, **cells):
    for c, v in cells.items():
        table.loc[row, {"start": FROM, "end": TO, "code": "Code"}[c]] = v


BAD = {
    "missing From": (lambda t: _set(t, 1, start=np.nan), "From/To is missing"),
    "missing To": (lambda t: _set(t, 1, end=np.nan), "From/To is missing"),
    "overlap": (lambda t: _set(t, 1, start=t.loc[0, TO] - 1), "overlaps the interval above"),
    "negative thickness": (lambda t: _set(t, 1, end=t.loc[1, FROM] - 1), "To must be deeper than From"),
    "zero thickness": (lambda t: _set(t, 1, end=t.loc[1, FROM]), "To must be deeper than From"),
    "negative depth": (lambda t: _set(t, 0, start=-1.0), "negative depth"),
    "no code": (lambda t: _set(t, 1, code=""), "lithology code is empty"),
}


@pytest.mark.parametrize("kind", BAD)
def test_bad_intervals_are_reported(kind, sheets, tmp_path, capsys):
    """One fault put into the example workbook is found, named with its borehole and fails ``litholog validate``."""
    spoil, message = BAD[kind]
    lithology = sheets["Lithology"].copy()
    lithology[[FROM, TO]] = lithology[[FROM, TO]].astype(float)
    spoil(lithology)
    f = _save(tmp_path / "bad.xlsx", sheets["Boreholes"], lithology)
    errors = [i for i in validate(load_project(f)) if i.level == "error"]
    assert any(i.borehole == "BH-01" and message in i.message for i in errors), errors
    assert {i.borehole for i in errors} == {"BH-01"}
    assert main(["validate", str(f)]) == 1
    assert message in capsys.readouterr().out


def test_depth_written_as_text_is_reported(sheets, tmp_path):
    lithology = sheets["Lithology"].astype({TO: object})
    lithology.loc[1, TO] = "about ten"
    f = _save(tmp_path / "bad.xlsx", sheets["Boreholes"], lithology)
    assert any("missing or not a number" in i.message for i in validate(load_project(f)) if i.level == "error")


def test_bad_collars_are_reported(sheets, tmp_path):
    collars = sheets["Boreholes"].copy()
    collars.loc[1, "Borehole ID"] = collars.loc[0, "Borehole ID"]
    collars.loc[2, "Total depth (m)"] = np.nan
    collars.loc[3, "Easting (m)"] *= 10
    issues = [str(i) for i in validate(load_project(_save(tmp_path / "bad.xlsx", collars, sheets["Lithology"])))]
    for text in ("more than once", "No total depth", "far from the other boreholes"):
        assert any(text in i for i in issues), text


# --- figures --------------------------------------------------------------------------------------


def _assert_drawn(path):
    image = plt.imread(path)
    assert min(image.shape[:2]) > 200 and np.ptp(image[..., :3]) > 0.5, f"{path.name} is empty"
    return image


COMMANDS = {
    "striplog": ["striplog", "{book}", "-b", "BH-01", "-f", "png"],
    "section": ["section", "{book}", "-b", "BH-01", "BH-06", "BH-11", "BH-16", "-f", "png"],
    "map": ["map", "{book}", "-a", "ground", "thickness:SAND", "--cell", "100", "-f", "png"],
    "model": ["model", "{book}", "--cell", "200", "--dz", "5", "--style", "blocks", "-f", "png"],
    "well": ["well", "{book}", "-b", "BH-01", "-f", "png"],
}


@pytest.mark.parametrize("name", COMMANDS)
def test_figures_of_the_example(name, tmp_path):
    """The commands of the README draw the example, and draw it the same way each time."""
    pictures = []
    for run in ("a", "b"):
        args = [a.format(book=ex.WORKBOOK) for a in COMMANDS[name]]
        assert main([*args, "-o", str(tmp_path / run)]) == 0
        files = sorted((tmp_path / run).glob("*.png"))
        assert files
        pictures.append({f.name: _assert_drawn(f) for f in files})
    first, second = pictures
    assert first.keys() == second.keys()
    for f, image in first.items():
        assert np.array_equal(image, second[f]), f"{f} differs between two runs"


def test_fence_and_chemistry_of_the_example(tmp_path):
    assert main(["fence", str(ex.WORKBOOK), "-o", str(tmp_path / "fence.png")]) == 0
    _assert_drawn(tmp_path / "fence.png")
    water = str(ex.TUTORIAL / "water_chemistry.csv")
    assert main(["chemistry", water, "--by", "aquifer", "--dpi", "80", "-f", "png", "-o", str(tmp_path / "wq")]) == 0
    drawn = sorted((tmp_path / "wq").glob("*.png"))
    assert len(drawn) >= 12
    for f in drawn:
        _assert_drawn(f)


def test_log_of_a_hole_without_layers(example, tmp_path):
    """A hole that has only a collar still gives a page instead of an error."""
    from litholog.project import Borehole

    bh = Borehole("EMPTY", x=0.0, y=0.0, elevation=10.0, total_depth=20.0)
    _assert_drawn(save_striplog(bh, example.legend, tmp_path / "empty.png")[0])


# --- the code -------------------------------------------------------------------------------------


def test_no_paths_of_one_computer_in_the_code():
    """Files are found from the package, the user's folder (litholog/paths.py) or an argument."""
    own = re.compile(r"""["'](?:[A-Za-z]:[\\/]|/home/|/Users/|/mnt/)""")
    files = [*(ex.ROOT / "litholog").rglob("*.py"), *ex.ROOT.glob("*.py"), *(ex.ROOT / "examples").glob("*.py")]
    assert len(files) > 50
    found = [
        f"{f.name}:{n}" for f in files for n, s in enumerate(f.read_text("utf-8").splitlines(), 1) if own.search(s)
    ]
    assert found == []
