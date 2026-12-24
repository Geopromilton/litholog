"""Mining, earthworks, survey, well and geotechnical commands of the main window."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox

from . import dialogs as dl


class MiningTools:
    """Mixed into MainWindow."""

    def _need_assays(self) -> bool:
        if not self.need_project():
            return False
        if not self.project.grade_columns:
            QMessageBox.information(self, "Assays", "This project has no assays. Fill an Assays sheet with borehole ID, "
                                    "from, to and one column per grade, such as fe_pct or au_gpt.")
            return False
        return True

    def _spacing(self):
        """Median distance between neighbouring collars."""
        from scipy.spatial import cKDTree

        b = self.project.boreholes[["x", "y"]].dropna().drop_duplicates().to_numpy(float)
        return float(np.median(cKDTree(b).query(b, k=2)[0][:, 1])) if len(b) > 1 else None

    # -- block model -----------------------------------------------------------------------------

    def dialog_block_model(self):
        """Estimate the grades of the Assays sheet into blocks."""
        if not self._need_assays():
            return
        lith = self.model if self.model is not None else None
        dlg = dl.BlockModelDialog(self.project, self._spacing(), lith is not None, self)
        if dlg.exec() != QDialog.Accepted:
            return
        v = dlg.values()
        self.build_grades(**v)

    def build_grades(self, elements, method, cell, dz, composite_len, default_density, domain=None, top_cuts=None):
        from ..geostat import auto_variogram
        from ..grade_model import assay_composites, build_grade_model

        dem = self.dem if self.p_usedem.isChecked() else None
        bnd = self.boundary if self.p_clipb.isChecked() else None
        lith = self.model if domain else None
        project = self.project

        def work():
            variograms = None
            if method == "ok":
                comps = assay_composites(project, elements, composite_len, top_cuts, domain=[domain] if domain else None)
                P, ids = comps[["x", "y", "z"]].to_numpy(float), comps["borehole_id"].to_numpy()
                variograms = {e: auto_variogram(P, comps[e].to_numpy(float), ids)[0] for e in elements}
            return build_grade_model(project, elements, cell=cell, dz=dz, method=method, composite_len=composite_len,
                                     default_density=default_density, top_cuts=top_cuts, variograms=variograms,
                                     domain=[domain] if domain else None, lith_model=lith, dem=dem, boundary=bnd)

        def done(gm):
            self.grades = gm
            self.pit = None
            self.doc_mining.set_model(gm, self._title())
            self.docs.setCurrentWidget(self.doc_mining)
            n = int(gm.mask.sum())
            self.log(f"Block model: {n:,} blocks of {cell:g} x {cell:g} x {dz:g} m from {len(gm.composites):,} composites.")
            for e in elements:
                m = gm.check_means(e)
                self.log(f"  {e}: blocks {m['block_mean']:.3g}, declustered composites {m['declustered_mean']:.3g}")
                vg = (gm.settings.get("variograms") or {}).get(e)
                if vg is not None:
                    self.log(f"  {e} variogram: {vg.label()}. Check it under Mining, Variogram.")
        self.run("Estimating the block model", work, done)

    def show_grades_3d(self, element, cutoff=None):
        from ..grade_model import guess_unit

        if self.grades is None:
            return
        if self.viewer.bounds is None:
            g = self.grades
            self.viewer.set_frame(g.x, g.y, g.z, self.p_ve.value() or 1.0)
            self.viewer.show_boreholes(self.project, self.project.legend)
            self.viewer._floor()
            self.viewer._axes()
            self.viewer.set_view("iso_sw")
        n = self.viewer.show_grades(self.grades, element, cutoff, guess_unit(element))
        self.docs.setCurrentWidget(self.viewer)
        self.log(f"3D: {n:,} blocks of {element}" + (f" at or above {cutoff:g}." if cutoff is not None else "."))

    def _need_grades(self) -> bool:
        if self.grades is None:
            QMessageBox.information(self, "Block model", "Estimate a block model first (3D Model, Mining, Block model).")
            return False
        return True

    def dialog_grade_tonnage(self):
        if self._need_grades():
            self.doc_mining.show_figure("Grade-tonnage")
            self.docs.setCurrentWidget(self.doc_mining)

    def dialog_composite(self):
        """Composite the project's own assays; the table can be saved."""
        if not self._need_assays():
            return
        dlg = dl.CompositeDialog(self.project, self)
        if dlg.exec() != QDialog.Accepted:
            return
        v = dlg.values()
        from ..assay import composite_assays
        from ..gradeplots import composite_figure

        cuts = {v["element"]: v["top_cut"]} if v["top_cut"] is not None else None
        contacts = None
        if v["contacts"]:
            contacts = {bh.id: [float(a) for a in bh.lithology["from"].dropna()] for bh in self.project}
        t = composite_assays(self.project.assays, v["length"], v["length"] / 2, self.project.grade_columns, cuts,
                             contacts=contacts)
        if t[v["element"]].notna().sum() < 2:
            QMessageBox.information(self, "Composites", f"No composites have a value of {v['element']}.")
            return
        title = f"{v['length']:g} m" + (f", {self._title()}" if self._title() else "")
        self.doc_mining.add_figure("Composites of the assays", lambda: composite_figure(t, v["element"], title, v["top_cut"]))
        self.docs.setCurrentWidget(self.doc_mining)
        self.log(f"{len(t):,} composites of {v['length']:g} m from {len(self.project.assays):,} samples.")
        fn, _ = QFileDialog.getSaveFileName(self, "Save the composites", "composites.csv", "CSV (*.csv);;Excel (*.xlsx)")
        if fn:
            t.to_excel(fn, index=False) if fn.lower().endswith(".xlsx") else t.to_csv(fn, index=False)
            self.log(f"Saved {fn}")

    def dialog_pit(self):
        """Ultimate pit from the block model."""
        if not self._need_grades():
            return
        from ..grade_model import ground_surface, guess_unit
        from ..gradeplots import pit_figure
        from ..pit import optimise

        gm = self.grades
        dlg = dl.PitDialog(gm.elements, {e: guess_unit(e) for e in gm.elements}, self)
        if dlg.exec() != QDialog.Accepted:
            return
        v = dlg.values()
        cur = v.pop("currency")
        dem = self.dem if self.p_usedem.isChecked() else None

        def work():
            return optimise(gm, v["element"], ground_surface(self.project, gm.x, gm.y, dem), v["price"], v["mining_cost"],
                            v["processing_cost"], v["recovery"], v["slope"])

        def done(shell):
            self.pit = shell
            s = shell.summary
            self.doc_mining.add_figure("Ultimate pit", lambda: pit_figure(shell, self._title(), cur))
            self.docs.setCurrentWidget(self.doc_mining)
            if self.viewer.bounds is not None:
                self.viewer.show_pit(shell)
                if self.p_opacity.value() > 40 and shell.mined.any():
                    self.p_opacity.setValue(40)      # the pit lies inside the units
                self._refresh_tree()
            if not shell.mined.any():
                self.log("Ultimate pit: no block pays at these prices and costs.")
            else:
                self.log(f"Ultimate pit: {s['ore_tonnes']:,.0f} t processed at {s['mean_grade']:.3g}, "
                         f"{s['waste_tonnes']:,.0f} t waste, value {s['value']:,.4g} {cur} undiscounted.")
        self.run("Finding the ultimate pit", work, done)

    def dialog_cut_fill(self):
        """Volumes between two surfaces of the project."""
        if not self.need_project():
            return
        z = self.project.boreholes["elevation"].dropna()
        dlg = dl.CutFillDialog(self.project, float(z.mean().round(0)) if len(z) else 0.0, self)
        if dlg.exec() != QDialog.Accepted:
            return
        v = dlg.values()
        from ..earthworks import compare_surfaces, cut_fill_figure

        def work():
            return compare_surfaces(self.project, v["before"], v["after"], v["cell"], v["density"], self.dem, self.boundary)

        def done(res):
            vol, diff = res
            self.doc_mining.add_figure("Cut and fill", lambda: cut_fill_figure(vol, diff, v["before_name"], v["after_name"],
                                                                               self._title()))
            self.docs.setCurrentWidget(self.doc_mining)
            self.log(f"Cut and fill, {v['before_name']} to {v['after_name']}: cut {vol.cut_volume_m3:,.0f} m3 "
                     f"({vol.cut_tonnes:,.0f} t), fill {vol.fill_volume_m3:,.0f} m3 over {vol.area_m2 / 1e4:,.1f} ha.")
        self.run("Comparing the surfaces", work, done)

    # -- survey and wells ------------------------------------------------------------------------

    def dialog_survey(self):
        """Paths of the holes from the Survey sheet."""
        if not self.need_project():
            return
        from ..survey import survey_figure, trajectory_table

        try:
            fig = survey_figure(self.project, self._title())
        except ValueError as e:
            QMessageBox.information(self, "Survey", str(e))
            return
        self.doc_well.set_figure(fig)
        self.well_of = None
        self.docs.setCurrentWidget(self.doc_well)
        t = trajectory_table(self.project)
        far = t.groupby("borehole_id")["offset"].max()
        self.log(f"Survey: {int(t.groupby('borehole_id')['surveyed'].first().sum())} holes with a survey; the bottom of "
                 f"{far.idxmax()} lies {far.max():.1f} m from its collar.")
        fn, _ = QFileDialog.getSaveFileName(self, "Save the path coordinates", "drillhole_paths.csv", "CSV (*.csv)")
        if fn:
            t.round(3).to_csv(fn, index=False)
            self.log(f"Saved {fn}")

    def dialog_construction(self):
        """The selected well as built, from the Construction sheet."""
        if not self.need_project():
            return
        from ..wellplot import well_figure

        bid = self._selected_borehole()
        try:
            self.doc_well.set_figure(well_figure(self.project.borehole(bid), self.project.legend, self._title()))
        except ValueError as e:
            QMessageBox.information(self, "Well construction", str(e))
            return
        self.well_of = bid
        self.docs.setCurrentWidget(self.doc_well)
        self.log(f"Well construction of {bid}. Choose another borehole in the list to see its well.")

    # -- geotechnics -----------------------------------------------------------------------------

    def dialog_uscs(self):
        dlg = dl.USCSDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        from ..geotech import classify_uscs

        v = dlg.values()
        r = classify_uscs(**v)
        self.log(f"USCS: {r.code}, {r.name} (gravel {v['gravel_pct']:g}, sand {v['sand_pct']:g}, fines {v['fines_pct']:g} %)")
        QMessageBox.information(self, "Soil class", f"{r.code}: {r.name}\n\n{r.description}")

    def dialog_spt(self):
        dlg = dl.SPTDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        from ..geotech import correct_spt_n, effective_stress

        v = dlg.values()
        s = effective_stress(v["depth"], v["water"], v["gamma"], v["gsat"])
        r = correct_spt_n(v["n"], v["energy"], v["rod"], v["dia"], v["sampler"], s)
        text = f"N60 = {r.n_60:g}\n(N1)60 = {r.n1_60:g}\nEffective overburden = {s:.1f} kPa"
        self.log(f"SPT N {v['n']:g} at {v['depth']:g} m: " + text.replace("\n", ", "))
        QMessageBox.information(self, "SPT corrections", text)

    def dialog_rqd(self):
        from ..geotech import rqd_quality

        g = self.project.geotech if self.project is not None else None
        if g is not None and len(g) and g["rqd"].notna().any():
            t = g.dropna(subset=["rqd"])
            w = (t["to"] - t["from"]).clip(lower=0)
            by = (t["rqd"] * w).groupby(t["borehole_id"]).sum() / w.groupby(t["borehole_id"]).sum()
            lines = [f"{b}: {q:.0f} %, {rqd_quality(q)[0].lower()}" for b, q in by.items()]
            self.log("RQD, length-weighted mean of each hole: " + "; ".join(lines))
            QMessageBox.information(self, "Rock quality (RQD)", "Mean of each hole, weighted by run length:\n\n" + "\n".join(lines[:30]))
            return
        q, ok = QInputDialog.getDouble(self, "Rock quality (RQD)", "RQD (%):", 0.0, 0.0, 100.0, 1)
        if ok:
            QMessageBox.information(self, "Rock quality (RQD)", f"{q:g} %: {rqd_quality(q)[0].lower()} rock (Deere 1968)")

    def open_las(self):
        """Read a LAS file into the downhole data of a borehole."""
        if not self.need_project():
            return
        fn, _ = QFileDialog.getOpenFileName(self, "Open a LAS log", "", "LAS logs (*.las)")
        if not fn:
            return
        from ..las import read_las

        try:
            las = read_las(fn)
        except (ValueError, OSError, KeyError) as e:
            QMessageBox.warning(self, "LAS", f"{Path(fn).name} could not be read: {e}")
            return
        flat = {"".join(ch for ch in b.lower() if ch.isalnum()): b for b in self.project.ids}
        bid = flat.get("".join(ch for ch in las.well_name.lower() if ch.isalnum()))
        if bid is None:
            sel = self._selected_borehole()
            bid, ok = QInputDialog.getItem(self, "LAS", f"Well '{las.well_name}' is not in the project. Add its curves to:",
                                           self.project.ids, max(0, self.project.ids.index(sel)), False)
            if not ok:
                return
        self.add_las(fn, bid)
        self.show_striplog(bid)

    def add_las(self, path, bid):
        """Add the curves to a borehole, in place of earlier readings of the same name."""
        from ..las import read_las

        t = read_las(path).to_downhole_table(bid)
        d = self.project.downhole
        old = (d["borehole_id"] == bid) & d["parameter"].isin(set(t["parameter"]))
        self.project.downhole = pd.concat([d[~old], t], ignore_index=True) if len(d) else t
        self.las_files = [(p, b) for p, b in self.las_files if (p, b) != (str(path), bid)] + [(str(path), bid)]
        self.log(f"{Path(path).name}: {t['parameter'].nunique()} curves ({', '.join(t['parameter'].unique())}), "
                 f"{t['depth'].min():g} to {t['depth'].max():g} m, added to {bid}"
                 + (f"; {int(old.sum())} earlier readings of the same name replaced." if old.any() else "."))

    # -- Surpac ----------------------------------------------------------------------------------

    def dialog_surpac_str(self):
        """Drillhole paths as a Surpac string file."""
        if not self.need_project():
            return
        fn, _ = QFileDialog.getSaveFileName(self, "Save the drillholes for Surpac", f"{self._stem()}_holes.str", "Surpac strings (*.str)")
        if not fn:
            return
        self.write_holes_str(fn)
        self.log(f"Saved {fn}: the surveyed path of each hole.")

    def write_holes_str(self, fn):
        from ..surpac import SurpacString, write_surpac_str

        out = []
        for bh in self.project:
            if pd.notna(bh.x) and pd.notna(bh.y) and bh.depth > 0:
                out.append(SurpacString(len(out) + 1, [tuple(p) for p in bh.path()], desc=bh.id))
        return write_surpac_str(fn, out, title=self.project.name)

    def dialog_surpac_dtm(self):
        """A surface (map on show, pit or ground) as a Surpac DTM."""
        if not self.need_project():
            return
        choices = {}
        if self._current_map is not None:
            g = self._current_map
            choices["The map on show"] = lambda: (g.x, g.y, g.z)
        if self.pit is not None and self.pit.mined.any():
            choices["The ultimate pit"] = lambda: (self.pit.x, self.pit.y, self.pit.floor)
        if self.model is not None and self.model.ground is not None:
            m = self.model
            choices["The ground surface of the model"] = lambda: (m.x, m.y, np.where(m.inside, m.ground, np.nan))
        if not choices:
            QMessageBox.information(self, "Surpac DTM", "Draw a map or build a 3D model first.")
            return
        pick, ok = QInputDialog.getItem(self, "Surpac DTM", "Surface to save:", list(choices), 0, False)
        if not ok:
            return
        fn, _ = QFileDialog.getSaveFileName(self, "Save the surface for Surpac", f"{self._stem()}_surface.dtm", "Surpac DTM (*.dtm)")
        if not fn:
            return
        from ..surpac import write_surpac_dtm

        V, F = grid_triangles(*choices[pick]())
        if not len(F):
            QMessageBox.information(self, "Surpac DTM", "That surface has no triangles.")
            return
        a, b = write_surpac_dtm(fn, V, F)
        self.log(f"Saved {a.name} and {b.name}: {len(F):,} triangles. Keep the two files together.")


def grid_triangles(x, y, z):
    """Vertices and triangles of a grid, leaving out cells with a missing corner."""
    X, Y = np.meshgrid(x, y)
    ok = np.isfinite(z)
    n = np.arange(z.size).reshape(z.shape)
    a, b, c, d = n[:-1, :-1], n[:-1, 1:], n[1:, 1:], n[1:, :-1]
    t1 = np.column_stack([q.ravel() for q in (a, b, c)])
    t2 = np.column_stack([q.ravel() for q in (a, c, d)])
    F = np.vstack([t1, t2])
    F = F[ok.ravel()[F].all(axis=1)]
    used = np.unique(F)
    remap = np.full(z.size, -1)
    remap[used] = np.arange(len(used))
    V = np.column_stack([X.ravel(), Y.ravel(), z.ravel()])[used]
    return V, remap[F]
