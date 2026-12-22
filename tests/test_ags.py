from pathlib import Path

import pytest

from litholog import load_project
from litholog.io import write_project
from litholog.striplog import save_striplog

AGS = Path(__file__).parent / "data" / "ground_investigation.ags"


def test_ags4_becomes_a_project(tmp_path):
    p = load_project(AGS)
    assert p.name == "Example bridge site" and p.ids == ["BH1", "BH2"]
    b = p.borehole("BH1")
    assert (b.x, b.y, b.elevation, b.total_depth) == (523145.0, 178456.12, 12.5, 15.0)
    assert list(b.lithology["code"]) == ["101", "201", "801"] and b.lithology["to"].iloc[-1] == 15.0
    assert 'with "roots"' in b.lithology["description"].iloc[0]
    clay = p.legend.get("201")
    assert clay.name.lower() == "clay" and clay.pattern != "blank" and clay.color != "#EEEEEE"
    spt = b.geotech[b.geotech["spt_n"].notna()]
    assert list(spt["spt_n"]) == [11] and list(spt["from"]) == [1.5]
    run = b.geotech[b.geotech["rqd"].notna()].iloc[0]
    assert (run["rqd"], run["recovery"]) == (72, 95)
    assert b.water_levels["depth"].iloc[0] == 4.2
    notes = " ".join(p.notes)
    assert "SAMP" in notes and "BH9" in notes and "no N value" in notes
    back = load_project(write_project(p, tmp_path / "out.xlsx"))
    assert list(back.borehole("BH1").lithology["code"].astype(str)) == ["101", "201", "801"]


def test_ags_log_draws(tmp_path):
    p = load_project(AGS)
    out = tmp_path / "BH1.png"
    save_striplog(p.borehole("BH1"), p.legend, out)
    assert out.stat().st_size > 20_000


def test_other_files_are_refused_clearly(tmp_path):
    f = tmp_path / "bad.ags"
    f.write_text('"**PROJ"\n"*HOLE_ID"\n"BH1"\n')
    with pytest.raises(ValueError, match="AGS4"):
        load_project(f)


def test_names_find_their_look():
    from litholog.patterns import DEFAULT_LEGEND, look_for_name

    for name, code in [("Firm sandy silty CLAY", "CLAY"), ("Sandy clay", "SCLAY"), ("fractured granite", "FGRA"),
                       ("Grey sandstone", "SST"), ("Clayey SAND", "SAND"), ("Boulders", "GRAV")]:
        assert look_for_name(name) == DEFAULT_LEGEND[code], name
    assert look_for_name("Unit 7") is None
