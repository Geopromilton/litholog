"""Desktop studio: project files, saved pictures, and the window itself where a display is available."""

import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PySide6")
ROOT = Path(__file__).parents[1]
DEMO = ROOT / "litholog" / "data" / "sample_project.xlsx"


def test_project_file_round_trip(tmp_path):
    from litholog.studio import projectfile as pf

    (tmp_path / "in").mkdir()
    data, dem = tmp_path / "in" / "d.xlsx", tmp_path / "in" / "dem.asc"
    data.write_bytes(b"x")
    dem.write_bytes(b"x")
    f = pf.save(tmp_path / "p.litholog", "Büro", data, {"ve": 4}, dem=dem, boundary=None, crs="EPSG:32643",
                las=[(str(data), "BH-1")], layers={"A": {"name": "Ä"}})
    raw = json.loads(f.read_text(encoding="utf-8"))
    assert raw["data"] == "in/d.xlsx" and raw["boundary"] is None
    d = pf.load(f)
    assert Path(d["data"]) == data and Path(d["dem"]) == dem and d["settings"] == {"ve": 4} and d["missing"] == []
    assert d["las"] == [(str(data), "BH-1")] and d["layers"]["A"]["name"] == "Ä" and d["crs"] == "EPSG:32643"
    dem.unlink()
    d = pf.load(f)
    assert d["dem"] is None and d["missing"] == ["dem"]
    data.unlink()
    with pytest.raises(FileNotFoundError):
        pf.load(f)


def test_old_project_files_open(tmp_path):
    """Version 1, as written by release 5.2: Windows separators and no settings."""
    from litholog.studio import projectfile as pf

    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "d.xlsx").write_bytes(b"x")
    f = tmp_path / "old.llproj"
    f.write_text(json.dumps({"format": "litholog-project", "version": 1, "name": "Old", "data": "data\\d.xlsx",
                             "legend": None, "boundary": None, "dem": None, "settings": {}}))
    d = pf.load(f)
    assert d["name"] == "Old" and Path(d["data"]).exists()
    for bad in ("{}", "not json", '{"format": "litholog-project", "version": 99}'):
        f.write_text(bad)
        with pytest.raises(ValueError):
            pf.load(f)


def test_picture_has_the_printed_size(tmp_path):
    import matplotlib.pyplot as plt
    from PIL import Image

    from litholog.studio.output import save_figure

    fig, ax = plt.subplots(figsize=(5, 3))
    ax.plot([0, 1])
    fig.set_dpi(37)
    save_figure(fig, tmp_path / "a.png", 90, 700)
    im = Image.open(tmp_path / "a.png")
    assert im.width == round(90 / 25.4 * 700) and im.info["dpi"][0] == pytest.approx(700, abs=0.1)
    plt.close(fig)


def test_grid_triangles_skip_gaps():
    from litholog.studio.mining import grid_triangles

    z = np.arange(12.0).reshape(3, 4)
    z[0, 0] = np.nan
    V, F = grid_triangles(np.arange(4), np.arange(3), z)
    assert len(F) == 10 and np.isfinite(V).all() and F.max() == len(V) - 1


@pytest.mark.skipif(sys.platform == "linux" and not os.environ.get("DISPLAY"), reason="needs a display (use xvfb-run)")
def test_studio_self_check(tmp_path):
    """The same check as a fresh Windows build: every main tool, in the real window, in its own process."""
    import subprocess

    out = tmp_path / "check.txt"
    code = f"from litholog.studio.smoke import check; raise SystemExit(check({str(out)!r}))"
    env = {**os.environ, "PYTHONPATH": str(ROOT), "LITHOLOG_HOME": str(tmp_path)}
    env.pop("MPLBACKEND", None)
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=420)
    assert out.exists(), r.stderr[-2000:]
    assert "RESULT: PASS" in out.read_text(encoding="utf-8"), out.read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform == "linux" and not os.environ.get("DISPLAY"), reason="needs a display (use xvfb-run)")
def test_start_page_and_tools(tmp_path):
    """The program opens on the Start page; every tool can be reached at any width; a project is listed once it is open."""
    import subprocess

    code = f"""
import os, time
from PySide6.QtWidgets import QApplication, QToolButton
app = QApplication([])
from litholog.studio import startpage, theme
from litholog.studio.mainwindow import DEMO, PAGES, MainWindow
theme.apply(app, "light")
w = MainWindow(); w.show()
assert w.docs.currentWidget() is w.start and not w.ribbon.isVisible()
for wide in (760, 1100, 1700):
    w.resize(wide, 760); app.processEvents()
    for page in PAGES[1:]:
        w.show_page(page); app.processEvents()
        assert w.docs.page == page and w.top.tabs[page].isChecked(), page
        strip = w.ribbon.strips[page]
        strip._fill_more()
        def leaves(menu):
            return [x for a in menu.actions() for x in (leaves(a.menu()) if a.menu() else [a])]
        seen = set(leaves(strip.more_menu))
        for b in strip.findChildren(QToolButton):
            if b.isVisible() and b is not strip.more_btn:
                assert b.sizeHint().width() <= b.width() + 1 and b.geometry().right() <= strip.width(), (wide, page, b.text())
                seen |= set(leaves(b.menu())) if b.menu() else {{b.defaultAction()}}
        missing = [c.key for c in w.ribbon.buttons.values() if c.page == page and c not in seen]
        assert not missing, (wide, page, missing)
w.show_page("Home")
w.open_demo()
end = time.time() + 120
while (w._job is not None or w._later.isActive()) and time.time() < end:
    app.processEvents(); time.sleep(0.02)
app.processEvents()
assert w.docs.currentWidget() is w.viewer
row = startpage.recent()[0]
assert row["boreholes"] == 16 and row["model"] == len(w.model.codes) and startpage.thumbnail_path(row["path"]).exists()
startpage.remember(row["path"], opened=False, pinned=True)
assert startpage.recent()[0]["pinned"] and startpage.when(row["opened"]) == "Today"
startpage.forget(row["path"])
assert not startpage.recent()
print("start page ok", flush=True)
os._exit(0)
"""
    env = dict(os.environ, LITHOLOG_HOME=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path), PYTHONPATH=str(ROOT))
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=240)
    assert "start page ok" in r.stdout, r.stderr[-2000:]


@pytest.mark.skipif(sys.platform == "linux" and not os.environ.get("DISPLAY"), reason="needs a display (use xvfb-run)")
def test_model_and_map_pages(tmp_path):
    """Clip plane, eyes, measuring, saved views, maps and the project file that keeps them."""
    import subprocess

    code = f"""
import os, time
import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
app = QApplication([])
from litholog.studio import theme
from litholog.studio.furniture import round_length, span
from litholog.studio.mainwindow import MainWindow
theme.apply(app, "light")
w = MainWindow(); w.resize(1400, 850); w.show()
def settle():
    end = time.time() + 120
    app.processEvents()
    while (w._job is not None or w._later.isActive()) and time.time() < end:
        app.processEvents(); time.sleep(0.02)
    app.processEvents()
w.open_demo(); settle()
v = w.viewer
assert ("terrain", "") in v.actors and ("water_table", "") in v.actors and w.model.on_dem
# the clip plane from the panel and the tool; the cut face has the area of the model along it
w.clip.axes.button(0).click(); w.clip.slider.setValue(500); settle()
assert w.ribbon.buttons["clip"].isChecked() and v._clip is not None
faces = [a.mapper.dataset for k, acts in v.actors.items() if k[0] == "cut" and k[1] != "frame" for a in acts]
i = np.abs(w.model.x - v.clip_level()).argmin()
thick = np.nan_to_num(np.where(w.model.inside, w.model.ground - w.model.base, np.nan))[:, i].sum() * w.model.cell
assert abs(sum(f.area for f in faces) / v.ve / thick - 1) < 0.03, (sum(f.area for f in faces) / v.ve, thick)
w.ribbon.buttons["clip"].click(); settle()
assert v._clip is None and not w.clip.on.isChecked()
# an eye in the tree
def eye(it):
    r = w.tree.visualItemRect(it)
    QTest.mouseClick(w.tree.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(r.left() + 8, r.center().y())); settle()
eye(w.tree.topLevelItem(0))
assert ("terrain", "") not in v.actors and not w.ribbon.buttons["sh_terrain"].isChecked()
# the cube and a measured line, in true metres whatever the exaggeration
QTest.mouseClick(v.plotter.interactor, Qt.LeftButton, Qt.NoModifier, QPoint(v.plotter.interactor.width() - 50, 50)); settle()
assert w.scene_panel.list.currentItem() is not None
w.view("top"); settle()
W, H = v.plotter.render_window.GetSize()
q = v.furniture.point(W // 2, H // 2)
g = w.model.ground[np.abs(w.model.y - q[1]).argmin(), np.abs(w.model.x - q[0]).argmin()]
assert abs(q[2] - g) < 3, (q, g)
assert span([0, 0, 0], [300, 400, -10]).startswith("500.1 m long, 500.0 m on the map, -10.0 m in elevation, towards 37")
assert [round_length(x) for x in (0.9, 7, 260, 1000)] == [0.5, 5, 250, 1000]
# maps: one of the ground by itself, then a second one changed from the panel
w.show_page("Maps"); settle()
assert [m["name"] for m in w.maps] == ["Ground elevation"] and w.doc_map.filled
w.draw_map("water", "kriging")
w.map_settings.method.setCurrentIndex(0); settle()
assert w.maps[1]["method"] == "idw" and w.map_list.values.count() == 16
w.views.append({{"name": "Mine", **v.camera()}})
s = w.settings()
w._ask = lambda *a, **k: {str(tmp_path / "p.litholog")!r}
assert w.save_project()
w.load_project_file({str(tmp_path / "p.litholog")!r}); settle()
t = w.settings()
assert not [k for k in s if s[k] != t[k]] and not w.is_modified()
assert w.scene_panel.list.count() == 5
print("pages ok", flush=True)
os._exit(0)
"""
    env = dict(os.environ, LITHOLOG_HOME=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path), PYTHONPATH=str(ROOT))
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=240)
    assert "pages ok" in r.stdout, r.stderr[-2000:]
