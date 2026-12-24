"""Groundwater, property, stratigraphy, chemistry, fracture and validation commands of the main window."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox

from . import dialogs as dl


class AnalysisTools:
    """Mixed into MainWindow."""

    # -- groundwater -----------------------------------------------------------------------------

    def _load_wells(self, path):
        from ..aquifer import load_wells

        b = self.project.boreholes.dropna(subset=["x", "y"])
        near = (b["x"].min(), b["x"].max(), b["y"].min(), b["y"].max()) if len(b) else None
        return load_wells(path, crs=self.project.crs or None, near=near)

    def _dem_wells(self, wells):
        """Compare the well elevations with the DEM; replace them when the collars are replaced too."""
        if self.dem is None or not self.p_usedem.isChecked():
            return
        from ..dem import _crs_of, sample

        t = wells.table
        ok = t["x"].notna() & t["y"].notna()
        z = np.full(len(t), np.nan)
        z[ok] = sample(self.dem, t.loc[ok, "x"], t.loc[ok, "y"], _crs_of(self.dem, t.loc[ok, "x"], t.loc[ok, "y"]))
        d = (t["ground"] - z).dropna()
        if len(d):
            self.log(f"Wells: elevation less DEM is {d.mean():+.1f} m on average (standard deviation {d.std(ddof=0):.1f} m)"
                     + ("; replaced by the DEM." if self.p_rectify.isChecked() else "."))
        if self.p_rectify.isChecked():
            wells.table["ground"] = np.where(np.isfinite(z), z, t["ground"])

    def aquifer(self):
        """Water table and saturated volumes from the WaterLevels sheet or a file of observation wells."""
        if not self._need_model():
            return
        from ..aquifer import saturated_volumes, water_table, wells_from_project
        from ..maps import map_figure

        own = wells_from_project(self.project)
        sources = (["The WaterLevels sheet"] if own is not None else []) + ["A file of observation wells..."]
        if self.wells is not None and self.wells_path:
            sources.insert(0, f"{Path(self.wells_path).name} (loaded)")
        pick = sources[0]
        if len(sources) > 1:
            pick, ok = QInputDialog.getItem(self, "Aquifer", "Water levels from:", sources, 0, False)
            if not ok:
                return
        if pick == sources[-1]:
            path, _ = QFileDialog.getOpenFileName(self, "Observation wells", "", "Wells (*.xlsx *.xls *.csv *.txt)")
            if not path:
                return
            try:
                wells = self._load_wells(path)
            except Exception as e:  # noqa: BLE001 - whatever is wrong with the file, say so
                QMessageBox.warning(self, "Aquifer", f"The wells could not be read: {e}")
                return
            self.wells_path = path
        elif pick.endswith("(loaded)"):
            wells = self.wells
        else:
            wells, self.wells_path = own, None
        self._dem_wells(wells)
        self.wells = wells
        if wells.note:
            self.log(f"Wells: {wells.note}")
        reading = wells.readings[-1]
        if len(wells.readings) > 1:
            reading, ok = QInputDialog.getItem(self, "Aquifer", "Water-level reading or season:",
                                               [str(r) for r in wells.readings], len(wells.readings) - 1, False)
            if not ok:
                return
            reading = next(r for r in wells.readings if str(r) == reading)
        try:
            wt = water_table(self.model, wells, reading)
        except ValueError as e:
            QMessageBox.information(self, "Aquifer", str(e))
            return
        v = saturated_volumes(self.model, wt, self._sy())
        vals = wt.wells.rename(columns={"well_id": "borehole_id"}).assign(value=wt.wells["wt"])

        def make():
            return map_figure(wt.grid, vals, "water", legend=self.project.legend, method="idw",
                              title=" ".join(x for x in (self._title(), str(reading)) if x))
        self._show_doc(self.doc_map, make)
        self._current_map = wt.grid
        self._water = wt.grid.z
        self.viewer.show_surface(self.model, wt.grid.z, name="water_table")
        if self.p_opacity.value() > 40:
            self.p_opacity.setValue(40)
        self._refresh_tree()
        self.log(f"Water table ({reading}) from {len(wt.wells)} wells; the map is under Map.")
        for _, r in v.iterrows():
            store = f", storage {r['storage_mcm']:,.2f} MCM" if r.get("storage_mcm", 0) > 0 else ""
            self.log(f"  {self._unit_name(r['code'])}: {r['saturated_mcm']:,.1f} of {r['volume_mcm']:,.1f} MCM saturated "
                     f"({r['saturated_pct']:.0f} %){store}")
        self.docs.setCurrentWidget(self.viewer)

    def recharge(self):
        if not self._need_model():
            return
        from ..aquifer import wells_from_project
        from ..recharge import wtf_recharge

        wells = self.wells or wells_from_project(self.project)
        if wells is None or len(wells.readings) < 2:
            QMessageBox.information(self, "Recharge", "The method needs a pre-season and a post-season water level: give both "
                                    "in the WaterLevels sheet, or load a wells file under Aquifer & storage.")
            return
        dlg = dl.RechargeDialog(wells.readings, self.model.codes, self.project.legend, self._sy(), self)
        if dlg.exec() != QDialog.Accepted:
            return
        v = dlg.values()
        pre, post = (next(r for r in wells.readings if str(r) == v[k]) for k in ("pre", "post"))

        def work():
            return wtf_recharge(self.model, wells, pre, post, v["sy"], v["draft"], v["other"], v["rainfall"], v["rif"],
                                "idw", v["surface"])

        def done(rr):
            self.recharge_result = rr
            self.log(f"Recharge by water-table fluctuation, {pre} to {post}:")
            for line in rr.summary():
                self.log("  " + line)
            skipped = [c for c in rr.table["code"] if c not in v["sy"]]
            if skipped:
                self.log(f"  not counted, no specific yield given: {', '.join(skipped)}")
            QMessageBox.information(self, "Recharge", "\n".join(rr.summary()))
        self.run("Estimating the recharge", work, done)

    # -- 3D properties ---------------------------------------------------------------------------

    def property_model(self):
        if not self._need_model():
            return
        from ..property3d import build_property, parameters

        params = parameters(self.project)
        if not params:
            QMessageBox.information(self, "Property model", "This project has no downhole readings (Downhole sheet or LAS).")
            return
        d = self.project.downhole
        ranges = d.dropna(subset=["value"]).groupby("parameter")["value"].agg(["min", "max"])
        dlg = dl.PropertyDialog(params, {k: (r["min"], r["max"]) for k, r in ranges.iterrows()}, self)
        if dlg.exec() != QDialog.Accepted:
            return
        param, lo, hi, log = dlg.values()
        if log and (d.loc[d["parameter"] == param, "value"] <= 0).any():
            self.log(f"{param} has values of zero or less, so it is interpolated without logarithms.")
            log = False

        def work():
            return build_property(self.project, self.model, param, datum=self.p_datum.currentData(), log=log)

        def done(pm):
            self.property = pm
            n = self.viewer.show_property(pm, lo=lo, hi=hi)
            st = pm.stats()
            rng = " to ".join(f"{x:g}" for x in (lo, hi) if x is not None)
            self.log(f"{param}: model mean {st['mean']:.3g}, from {st['min']:.3g} to {st['max']:.3g}; "
                     f"{n:,} cells on show" + (f" ({rng})" if rng else "")
                     + f", {pm.volume_between(lo, hi) / 1e6:,.2f} million m3.")
            self.docs.setCurrentWidget(self.viewer)
        self.run(f"Interpolating {param} in 3D", work, done)

    def strat_model(self):
        if not self.need_project():
            return
        dlg = dl.StratDialog(self.project, self)
        if dlg.exec() != QDialog.Accepted:
            return
        from ..strat import build_strat_model

        order = dlg.values()
        b = self.boundary if self.p_clipb.isChecked() else None

        def work():
            return build_strat_model(self.project, order, cell=self.p_cell.value() or None, dz=self.p_dz.value() or None, boundary=b)

        def done(model):
            self._set_model(model)
            self.log("Stratigraphic model, top to bottom: " + ", ".join(order))
        self.run("Building the stratigraphic model", work, done)

    # -- chemistry, fractures, validation --------------------------------------------------------

    def hydrochemistry(self):
        """The project's own WaterQuality sheet when it has one, else a file."""
        wq = self.project.water_quality if self.project is not None else None
        ions = ["ca", "mg", "na", "hco3", "cl", "so4"]
        if wq is not None and len(wq) and wq[ions].notna().any(axis=None):
            self._set_chemistry(wq, "the WaterQuality sheet")
        else:
            self.open_chemistry()

    def open_chemistry(self):
        path, _ = QFileDialog.getOpenFileName(self, "Water-quality data", "", "Chemistry (*.xlsx *.xls *.csv)")
        if path:
            self._load_chemistry(path)

    def _load_chemistry(self, path):
        from .. import hydrochem as lhc

        try:
            df = lhc.load_chemistry(path)
        except Exception as e:  # noqa: BLE001 - whatever is wrong with the file, say so
            QMessageBox.warning(self, "Hydrochemistry", f"The chemistry data could not be read: {e}")
            return
        self.chemistry_path = str(path)
        self._set_chemistry(df, Path(path).name)

    def _set_chemistry(self, df, source):
        from .. import hydrochem as lhc

        self.doc_chem.set_data(df, title=self._title(), project=self.project, boundary=self.boundary)
        self.chem_results = res = self.doc_chem.results
        self.docs.setCurrentWidget(self.doc_chem)
        types = ", ".join(f"{k}: {v}" for k, v in res["water_type"].value_counts().items())
        self.log(f"Hydrochemistry: {len(df)} samples from {source}; water types {types}")
        off = res["cbe_pct"].abs() > 5
        if off.any():
            names = [lhc.sample_label(r, i + 1) for i, (_, r) in enumerate(res.iterrows()) if off.iloc[i]]
            more = f" and {len(names) - 12} more" if len(names) > 12 else ""
            self.log(f"  ionic balance outside 5 %: {', '.join(names[:12])}{more}")

    def show_fractures(self):
        if not self.need_project():
            return
        from ..fractures import fracture_figure

        try:
            self._show_doc(self.doc_fract, lambda: fracture_figure(self.project, None, self._title()))
        except ValueError as e:
            QMessageBox.information(self, "Fractures", str(e))
            return
        self.log(f"Fractures: {len(self.project.fractures)} measurements.")

    def cross_validation(self):
        """Hide each borehole in turn and predict it from the others."""
        if not self.need_project():
            return
        from ..validation import METHODS, report_figure, validation_report

        codes = dl.used_codes(self.project)
        if len(self.project.ids) < 4 or not codes:
            QMessageBox.information(self, "Cross-validation", "At least four boreholes with lithology are needed.")
            return
        names = [self._unit_name(c) for c in codes]
        pick, ok = QInputDialog.getItem(self, "Cross-validation", "Unit to report in detail:", names, 0, False)
        if not ok:
            return
        unit = codes[names.index(pick)]
        folder = QFileDialog.getExistingDirectory(self, "Folder for the report and tables")
        if not folder:
            return
        b = self.boundary if self.p_clipb.isChecked() else None

        def work():
            from ..validation import distance_grid

            r = validation_report(self.project, folder, target=unit, boundary=b, title=self._title())
            r["dist"] = distance_grid(self.project, b)
            return r

        def done(r):
            self._show_doc(self.doc_valid, lambda: report_figure(r["per_hole"], r["summary"], r["per_unit"], r["dist"],
                                                                 self.project.legend, self._title(), unit, b, r["volumes"]))
            self.log(f"Cross-validation of {r['per_hole']['borehole_id'].nunique()} boreholes, share of the depth predicted correctly:")
            for _, row in r["summary"].iterrows():
                self.log(f"  {METHODS[row['method']]}: {row['match_mean']:.0f} %")
            self.log(f"Report and tables saved in {folder}")
        self.run("Cross-validating: each borehole hidden and predicted from the others", work, done)
