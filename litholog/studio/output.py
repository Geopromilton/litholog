"""Saving and exporting: pictures, pages, grids, solids, CAD, Google Earth and the project dossier."""

from __future__ import annotations

import io
import tempfile
import zipfile
from pathlib import Path

from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox

from . import dialogs as dl
from . import viewer3d


class OutputTools:
    """Mixed into MainWindow."""

    def _stem(self) -> str:
        name = self.project.name if self.project is not None and self.project.name else "litholog"
        return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name).strip("_") or "litholog"

    def _ask(self, title, name, kinds):
        """File to write, with the extension of the chosen kind added when it was not typed."""
        fn, kind = QFileDialog.getSaveFileName(self, title, name, kinds)
        if fn and not Path(fn).suffix and "*." in kind:
            fn += "." + kind.split("*.")[1].split(")")[0].split()[0]
        return fn

    def _saved(self, what):
        self.log(f"Saved {what}")

    def _figure(self):
        """The 2D figure of the page on show, or None."""
        return getattr(self.docs.currentWidget(), "figure", None)

    def _ask_crs(self, why) -> str | None:
        """The coordinate system of the boreholes; asked once, then kept with the project."""
        p = self.project
        if p.crs:
            return p.crs
        b = p.boreholes[["x", "y"]].dropna()
        if len(b) and b["x"].abs().max() <= 180 and b["y"].abs().max() <= 90:
            return "EPSG:4326"
        text, ok = QInputDialog.getText(self, "Coordinate system", f"{why}\n\nEPSG code of the borehole X and Y, such as "
                                        "EPSG:32643 for WGS 84 / UTM zone 43N:", text="EPSG:")
        if not ok:
            return None
        from pyproj import CRS

        code = text.strip().upper()
        code = f"EPSG:{code}" if code.isdigit() else code
        try:
            CRS.from_user_input(code)
        except Exception:  # noqa: BLE001 - pyproj raises its own family of errors
            QMessageBox.information(self, "Coordinate system", f"'{text}' is not a coordinate system.")
            return None
        p.crs = code
        return code

    # -- pictures --------------------------------------------------------------------------------

    def save_image(self):
        """The page on show as a picture of an exact printed size."""
        is3d = self.docs.currentWidget() is self.viewer
        fig = None if is3d else self._figure()
        if (is3d and self.viewer.bounds is None) or (not is3d and fig is None):
            QMessageBox.information(self, "Save image", "There is nothing to save on this page yet.")
            return
        dlg = dl.ExportImageDialog(is3d, parent=self)
        if dlg.exec() != QDialog.Accepted:
            return
        v = dlg.values()
        fn = self._ask("Save image", f"{self._stem()}.{v['fmt']}", f"{v['fmt'].upper()} (*.{v['fmt']})")
        if not fn:
            return
        try:
            if is3d:
                size = self.viewer.screenshot(fn, v["width"], v["dpi"], v["text"], v["view"], axes=v["axes"], legend=v["legend"], white=v["white"])
            else:
                size = save_figure(fig, fn, v["width"], v["dpi"])
        except (OSError, ValueError, MemoryError) as e:
            QMessageBox.warning(self, "Save image", f"The image was not saved: {e}")
            return
        self._saved(f"{fn}: {size[0]:,} x {size[1]:,} pixels, {v['dpi']} DPI")

    def save_page(self):
        fig = self._figure()
        if fig is None:
            QMessageBox.information(self, "Save page", "Open a strip log, section, map or other 2D page first.")
            return
        fn = self._ask("Save page", f"{self._stem()}.pdf", "PDF (*.pdf);;SVG (*.svg)")
        if fn:
            if self.docs.currentWidget() is self.doc_log:           # with all its sheets
                from ..striplog import save_striplog

                out = save_striplog(self.project.borehole(self._log_of), self.project.legend, fn, self.log_settings.style(self._title()))
                self._saved(", ".join(map(str, out)))
                return
            fig.savefig(fn, facecolor="white")
            self._saved(fn)

    def export_all_logs(self):
        if not self.need_project():
            return
        style = self.log_settings.style(self._title())
        fn = self._ask("Save all strip logs", f"{self._stem()}_logs.pdf", "PDF (*.pdf)")
        if fn:
            self.run("Writing the strip logs", lambda: self.project.export_pdf_logs(fn, style), lambda out: self._saved(out))

    # -- maps and models -------------------------------------------------------------------------

    def export_grid(self):
        if self._current_map is None:
            QMessageBox.information(self, "Grid", "Draw a map first (Maps, New map).")
            return
        from ..grid import write_ascii_grid

        fn = self._ask("Save grid", f"{self._stem()}_grid.asc", "ESRI ASCII grid (*.asc)")
        if fn:
            write_ascii_grid(self._current_map, fn)
            self._saved(fn)

    def _need_model(self) -> bool:
        if self.model is None:
            QMessageBox.information(self, "LithoLog Studio", "Build a 3D model first (3D Model, Build model).")
            return False
        return True

    def export_html(self):
        """A web page with the model that opens in any browser, without installing anything."""
        if not self._need_model():
            return
        fn = self._ask("Save the 3D web page", f"{self._stem()}_3d.html", "Web page (*.html)")
        if not fn:
            return
        from ..solid import solid_figure

        fig, _ = solid_figure(self.model, self.solids, self.project.legend, self.viewer.ve, self._title(), sy=self._sy())
        fig.write_html(fn, include_plotlyjs=True, full_html=True, config={"displaylogo": False})
        self._saved(fn)

    def export_meshes(self):
        if not self._need_model():
            return
        folder = QFileDialog.getExistingDirectory(self, "Folder for the solids")
        if not folder:
            return
        from ..solid import build_solids

        solids = build_solids(self.model, self.p_smooth.value() / 4.0)     # whole units, without the cut-away
        for s in solids:
            mesh = viewer3d.solid_to_mesh(s)
            stem = Path(folder) / f"solid_{''.join(c if c.isalnum() else '_' for c in s.code)}"
            write_obj(mesh, stem.with_suffix(".obj"), s.code)
            mesh.save(str(stem.with_suffix(".stl")))
            mesh.save(str(stem.with_suffix(".vtp")))
        self._saved(f"{len(solids)} solids as OBJ, STL and VTP in {folder} (true coordinates, no exaggeration)")

    def export_vtk(self):
        if not self._need_model():
            return
        fn = self._ask("Save the model for ParaView", f"{self._stem()}.vtk", "VTK (*.vtk)")
        if fn:
            from ..model3d import write_vtk

            write_vtk(self.model, fn)
            self._saved(fn)

    def export_volumes(self):
        if not self._need_model():
            return
        fn = self._ask("Save volumes", f"{self._stem()}_volumes.csv", "CSV (*.csv);;Excel (*.xlsx)")
        if fn:
            v = self.model.volumes(self._sy())
            v.insert(1, "name", [self.project.legend.get(c).name for c in v["code"]])
            v.to_excel(fn, index=False) if fn.lower().endswith(".xlsx") else v.to_csv(fn, index=False)
            self._saved(fn)

    def export_dxf(self):
        if not self.need_project():
            return
        from ..dxf import export_boreholes_dxf, export_contours_dxf

        kinds = ["Boreholes in 3D"] + (["Contours of the map on show"] if self._current_map is not None else [])
        pick = kinds[0]
        if len(kinds) > 1:
            pick, ok = QInputDialog.getItem(self, "AutoCAD DXF", "Save:", kinds, 0, False)
            if not ok:
                return
        fn = self._ask("Save DXF", f"{self._stem()}.dxf", "AutoCAD DXF (*.dxf)")
        if fn:
            export_boreholes_dxf(self.project, fn) if pick == kinds[0] else export_contours_dxf(self._current_map, fn)
            self._saved(fn)

    def export_kmz_action(self):
        if not self.need_project():
            return
        from ..kmz import export_kmz

        crs = self._ask_crs("Google Earth needs to know where the boreholes are.")
        if not crs:
            return
        fn = self._ask("Save for Google Earth", f"{self._stem()}.kmz", "Google Earth (*.kmz)")
        if fn:
            export_kmz(self.project, fn, crs)
            self._saved(fn)

    def save_data(self):
        """The data as they are now (LAS curves, edited legend and collars included) as a workbook."""
        if not self.need_project():
            return
        fn = self._ask("Save the data", f"{self._stem()}_data.xlsx", "Excel (*.xlsx)")
        if fn:
            self.project.to_excel(fn)
            self._saved(fn)

    def export_project_dossier(self):
        """Everything about the project in one ZIP file."""
        if not self.need_project():
            return
        fn = self._ask("Save the project dossier", f"{self._stem()}_dossier.zip", "ZIP (*.zip)")
        if not fn:
            return
        from ..dxf import export_boreholes_dxf
        from ..kmz import export_kmz
        from ..survey import trajectory_table

        p = self.project

        style = self.log_settings.style(self._title())

        def work():
            with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(fn, "w", zipfile.ZIP_DEFLATED) as z:
                tmp = Path(tmp)
                b = p.boreholes
                lines = [f"# {p.name}", "", f"- Boreholes: {len(p)}", f"- Drilled depth: {sum(bh.depth for bh in p):,.1f} m",
                         f"- Units: {', '.join(self._unit_name(c) for c in dl.used_codes(p))}",
                         f"- Coordinate system: {p.crs or 'not given'}"]
                if self.model is not None:
                    v = self.model.volumes(self._sy())
                    lines += ["", "## Volumes of the 3D model (million m3)", ""]
                    lines += [f"- {self._unit_name(r['code'])}: {r['volume_mcm']:,.3f}" for _, r in v.iterrows()]
                    z.writestr("volumes.csv", v.to_csv(index=False))
                if self.grades is not None:
                    for e in self.grades.elements:
                        z.writestr(f"grade_tonnage_{e}.csv", self.grades.grade_tonnage(element=e).to_csv(index=False))
                p.to_excel(tmp / "data.xlsx")
                z.write(tmp / "data.xlsx", "data.xlsx")
                p.export_pdf_logs(tmp / "logs.pdf", style)
                z.write(tmp / "logs.pdf", "strip_logs.pdf")
                if b["x"].notna().any():
                    export_boreholes_dxf(p, tmp / "b.dxf")
                    z.write(tmp / "b.dxf", "boreholes.dxf")
                    self.write_holes_str(tmp / "b.str")
                    z.write(tmp / "b.str", "boreholes_surpac.str")
                    z.writestr("drillhole_paths.csv", trajectory_table(p).round(3).to_csv(index=False))
                try:
                    export_kmz(p, tmp / "b.kmz")
                    z.write(tmp / "b.kmz", "boreholes.kmz")
                except ValueError as e:
                    lines += ["", f"No Google Earth file: {e}"]
                z.writestr("SUMMARY.md", "\n".join(lines) + "\n")
                return z.namelist()
        self.run("Writing the project dossier", work, lambda names: self._saved(f"{fn}: {', '.join(names)}"))


def save_figure(fig, path, width_mm: float, dpi: int):
    """A matplotlib figure as a picture ``width_mm`` wide at ``dpi``, whatever its own size. Returns the pixel size."""
    from PIL import Image

    px = round(width_mm / 25.4 * dpi)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=px / fig.get_figwidth(), facecolor="white")
    buf.seek(0)
    old, Image.MAX_IMAGE_PIXELS = Image.MAX_IMAGE_PIXELS, None      # our own picture, however large
    try:
        img = Image.open(buf).convert("RGB")
    finally:
        Image.MAX_IMAGE_PIXELS = old
    ext = Path(path).suffix.lower()
    kw = {"quality": 95} if ext in (".jpg", ".jpeg") else {"compression": "tiff_lzw"} if ext in (".tif", ".tiff") else {}
    img.save(path, dpi=(dpi, dpi), **kw)
    return img.size


def write_obj(mesh, path, name="solid"):
    """Wavefront OBJ of a triangle mesh in its own coordinates."""
    F = mesh.faces.reshape(-1, 4)[:, 1:] + 1
    with open(path, "w", encoding="ascii", errors="replace") as f:
        f.write(f"# LithoLog Studio\no {name}\n")
        for x, y, z in mesh.points:
            f.write(f"v {x:.3f} {y:.3f} {z:.3f}\n")
        for a, b, c in F:
            f.write(f"f {a} {b} {c}\n")
    return Path(path)
