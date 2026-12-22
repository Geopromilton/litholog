"""Self-check of a fresh build: open the tutorial project in the real window and use the main tools."""

from __future__ import annotations

import sys
import tempfile
import time
import traceback
from pathlib import Path


def check(report_path: str = "litholog_check.txt", timeout: float = 100.0) -> int:
    """Write a PASS/FAIL report; 0 when everything passed."""
    lines, ok = ["LithoLog Studio Self-Check Report", "=" * 40], True

    def step(name, fn):
        nonlocal ok
        try:
            lines.append(f"PASS: {name}: {fn()}")
        except Exception as e:  # noqa: BLE001 - every failure goes into the report
            ok = False
            lines.append(f"FAIL: {name}: {type(e).__name__}: {e}\n{traceback.format_exc(limit=-3)}")

    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication.instance() or QApplication([sys.argv[0]])
    said = []
    for kind in ("information", "warning", "critical"):      # nobody is there to close a message box
        setattr(QMessageBox, kind, staticmethod(lambda *a, **k: said.append(str(a[2]) if len(a) > 2 else "")))
    box = {}

    def settle(w):
        t0 = time.time()
        while w._job is not None or w._later.isActive():
            app.processEvents()
            time.sleep(0.02)
            if time.time() - t0 > timeout:
                raise RuntimeError(f"no answer after {timeout:g} s")
        app.processEvents()
        if said:
            raise RuntimeError(said.pop())

    def window():
        from .mainwindow import DEMO, TUTORIAL, MainWindow

        w = box["w"] = MainWindow()
        w.show()
        w.load(DEMO, files={"boundary": TUTORIAL / "boundary.kml", "dem": TUTORIAL / "dem_surface.asc"})
        settle(w)
        if w.model is None or not w.viewer.actors:
            raise RuntimeError("the 3D model was not built or not drawn")
        return f"{len(w.project)} boreholes, {len(w.solids)} solids, {len(w.viewer.actors)} items in the 3D view"

    def model(method, grid):
        def run():
            w = box["w"]
            w.p_method.setCurrentIndex(w.p_method.findData(method))
            w.p_grid.setCurrentIndex(w.p_grid.findData(grid))
            w.build_model()
            settle(w)
            return f"{w.model.volumes()['volume_mcm'].sum():,.1f} million m3"
        return run

    def pages():
        w = box["w"]
        w.show_striplog()
        w.dialog_construction()
        w.draw_section(w.project.ids[:4])
        w.draw_map("water")
        w.show_fence()
        w.show_fractures()
        settle(w)
        return f"{w.docs.count()} pages"

    def chemistry():
        from .mainwindow import TUTORIAL

        w = box["w"]
        w._load_chemistry(TUTORIAL / "water_chemistry.csv")
        settle(w)
        return f"{len(w.chem_results)} samples"

    def grades():
        w = box["w"]
        w.build_grades([w.project.grade_columns[0]], "ok", 100.0, 5.0, 2.0, 2.7)
        settle(w)
        return f"{int(w.grades.mask.sum()):,} blocks"

    def project_file():
        w = box["w"]
        with tempfile.TemporaryDirectory() as tmp:
            w.project_path = str(Path(tmp) / "check.litholog")
            before = w.settings()
            if not w.save_project():
                raise RuntimeError("the project was not saved")
            w.load_project_file(w.project_path)
            settle(w)
            if w.settings() != before or w.boundary is None or w.dem is None or w.is_modified():
                raise RuntimeError("the project did not come back as it was saved")
        return "saved and opened again"

    step("window and tutorial project", window)
    if "w" in box:
        step("horizon model, inverse distance", model("horizons", "idw"))
        step("horizon model, kriging", model("horizons", "kriging"))
        step("voxel model", model("voxel", "idw"))
        step("logs, well, section, map, fence, fractures", pages)
        step("hydrochemistry", chemistry)
        step("grade block model", grades)
        step("project file", project_file)
        box["w"]._saved_key = box["w"]._state_key()     # nothing to ask about when closing
        box["w"].close()
    Path(report_path).write_text("\n".join(lines) + f"\n\nRESULT: {'PASS' if ok else 'FAIL'}\n", encoding="utf-8")
    return 0 if ok else 1
