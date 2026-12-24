"""The 3D Model page: the scene and its eyes, saved views, clip plane, measuring and what the settings do."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QInputDialog, QMenu, QTreeWidgetItem

from . import dialogs as dl
from . import theme
from .dialogs import swatch
from .furniture import span
from .modelpanels import ClipSettings, ModelSettings

TAG, SIDE = Qt.UserRole, Qt.UserRole + 1


def _sync_parent(item):
    """A group's eye from the eyes of its items."""
    on = [item.child(k).checkState(0) == Qt.Checked for k in range(item.childCount())]
    item.setCheckState(0, Qt.Checked if on and all(on) else Qt.PartiallyChecked if any(on) else Qt.Unchecked)


class ModelTools:
    """Part of the main window."""

    # -- settings --------------------------------------------------------------------------------

    def _build_model_settings(self) -> ModelSettings:
        m = self.model_settings = ModelSettings()
        self.p_method, self.p_grid, self.p_cell, self.p_dz, self.p_datum = m.method, m.grid, m.cell, m.dz, m.datum
        self.p_smooth, self.p_clipb, self.p_usedem, self.p_rectify = m.smooth, m.clipb, m.usedem, m.rectify
        self.p_ve, self.p_opacity, self.p_cut, self.p_holes, self.p_labels, self.p_bnd = (m.ve, m.opacity, m.cut, m.holes, m.labels,
                                                                                           m.bnd)
        self.p_labsize, self.p_axsize, self.build_btn = m.labsize, m.axsize, m.build
        m.grid.currentIndexChanged.connect(self._method_changed)
        m.influence.clicked.connect(self.influence_settings)
        m.constraints.clicked.connect(self.load_constraints)
        m.build.clicked.connect(self.build_model)
        m.smooth.valueChanged.connect(self._redraw_soon)
        m.ve.valueChanged.connect(self._redraw_soon)
        for w in (m.holes, m.labels, m.bnd):
            w.toggled.connect(self._redraw_soon)
        m.cut.currentIndexChanged.connect(self._redraw_soon)
        m.opacity.valueChanged.connect(lambda v: self.viewer.set_opacity(v / 100.0, self._unit_opacity()))
        m.rock.currentIndexChanged.connect(lambda _: self._rock_chosen())
        m.ground.currentIndexChanged.connect(lambda _: self._ground_chosen())
        m.view.currentIndexChanged.connect(lambda _: self.viewer.set_parallel(m.view.currentData()))
        m.axes.toggled.connect(lambda on: self.ribbon.buttons["sh_grid"].isChecked() == on or self.ribbon.buttons["sh_grid"].click())
        m.labsize.valueChanged.connect(lambda v: self.viewer.set_text_sizes(label=v))
        m.axsize.valueChanged.connect(lambda v: self.viewer.set_text_sizes(axis=v))
        m.volumes.clicked.connect(lambda _=False: self.docs.setCurrentWidget(self.doc_volumes))
        self.clip = ClipSettings(m.clip_section, self._clip_changed)
        self.clip.level = lambda axis, at: self.viewer.clip_level(axis, at) if self.viewer.bounds is not None else None
        return m

    def _rock_chosen(self):
        kind = self.model_settings.rock.currentData()
        self.viewer.look["texture"] = kind
        for key, name in (("rn_grain", "grain"), ("rn_pattern", "pattern")):
            self.ribbon.buttons[key].setChecked(kind == name)
        self.redraw()

    def _ground_chosen(self):
        look = self.model_settings.ground.currentData()
        if look == "picture" and self.viewer.picture is None and not self.open_picture():
            box = self.model_settings.ground
            box.blockSignals(True)
            box.setCurrentIndex(max(0, box.findData(self.viewer.ground_look)))
            box.blockSignals(False)
            return
        self.viewer.ground_look = look
        self.toggle_terrain(True)

    def _read_picture(self, path, project):
        from ..imagery import load_picture

        return load_picture(path)

    def open_picture(self) -> bool:
        """A satellite image or scanned map to lay over the ground."""
        if not self._open_layer("picture", "Satellite or map image", "Georeferenced pictures (*.tif *.tiff *.png *.jpg *.jpeg)",
                                self._read_picture, lambda p: f"picture of {p.rgb.shape[1]:,} x {p.rgb.shape[0]:,} pixels"
                                + (f", {p.crs.name}" if p.crs is not None else ", taken to be in the system of the boreholes")):
            return False
        self._picture_ready()
        return True

    def _picture_ready(self):
        self.viewer.picture, self.viewer.crs = self.picture, self.project.crs or None
        self.viewer.ground_look = "picture"
        box = self.model_settings.ground
        box.blockSignals(True)
        box.setCurrentIndex(box.findData("picture"))
        box.blockSignals(False)
        self.toggle_terrain(True)

    # -- drawing ---------------------------------------------------------------------------------

    def _redraw_soon(self, *_):
        self._later.start()

    def redraw(self, reset_view: bool = False):
        if self.model is None:
            return
        from ..solid import build_solids

        m = self.model
        cut = self.p_cut.currentData()
        cut = None if cut == "none" else cut
        self.solids = build_solids(m, self.p_smooth.value() / 4.0, cut, per_horizon=getattr(m, "kind", "") == "horizon")
        if reset_view:
            self.viewer.bounds = None
        self.viewer.dem = self.dem
        self.viewer.crs = self.project.crs or None
        self.viewer.show_model(m, self.solids, self.project.legend, self.p_ve.value(), boreholes=self.p_holes.isChecked(),
                               labels=self.p_labels.isChecked(), boundary=self.p_bnd.isChecked(),
                               opacity=self.p_opacity.value() / 100.0, project=self.project, layer_state=self.layer_state,
                               cut=cut, terrain=self.ribbon.buttons["sh_terrain"].isChecked())
        if self._water is not None:
            self.viewer.show_surface(m, self._water, name="water_table", render=False)
        if self.constraints is not None and len(self.constraints):
            self.viewer.show_constraints(self.constraints)
        if self.pit is not None:
            self.viewer.show_pit(self.pit)
        for name in list(self._lines_on):
            self._show_line(name)
        self._update_legend()
        self._refresh_tree()
        self.clip.show_level()
        if self.clip.on.isChecked():
            self.viewer.set_clip(*self.clip.value())

    def show_units(self):
        """Back from a block or property view to the lithology units."""
        if self._need_model():
            self.redraw()
            self.docs.setCurrentWidget(self.viewer)

    def set_texture(self, kind: str, on: bool):
        box = self.model_settings.rock
        box.setCurrentIndex(box.findData(kind if on else "none"))

    def set_look(self, kind: str, on: bool):
        self.viewer.look[kind] = bool(on)
        self.redraw()

    def set_bg(self, kind: str):
        self.viewer.set_background(kind)

    def toggle_legend(self, on: bool):
        self.viewer.legend.set_enabled_bar(on)

    def toggle_grid(self, on: bool):
        self.model_settings.axes.setChecked(on)
        self.viewer.set_axes_grid(on)

    def toggle_terrain(self, on: bool):
        self.ribbon.buttons["sh_terrain"].setChecked(on)
        if self.model is None:
            return
        self.viewer.scene_state.pop(("terrain", ""), None)
        if on:
            self.viewer.dem = self.dem
            self.viewer.show_terrain()
        else:
            self.viewer.remove("terrain")
            self.viewer.plotter.render()
        self._refresh_tree()

    # -- turning, cutting, measuring -------------------------------------------------------------

    def view(self, name: str):
        self.docs.setCurrentWidget(self.viewer)
        self.viewer.set_view(name)
        self.scene_panel.mark(name)

    def fit_view(self):
        if self.viewer.bounds is not None:
            self.docs.setCurrentWidget(self.viewer)
            self.viewer.fit()

    def set_mouse(self, mode: str):
        """Orbit or pan with the left button."""
        for k in ("orbit", "pan"):
            self.ribbon.buttons[k].setChecked(k == mode)
        self.viewer.set_mouse(mode)

    def toggle_clip(self, on: bool):
        if self.model is None and self.viewer.bounds is None:
            self.ribbon.buttons["clip"].setChecked(False)
            return
        self.docs.setCurrentWidget(self.viewer)
        self.clip.on.setChecked(on)

    def _clip_changed(self):
        on = self.clip.on.isChecked()
        self.ribbon.buttons["clip"].setChecked(on)
        if self.viewer.bounds is None:
            return
        if on:
            self.viewer.set_clip(*self.clip.value())
        else:
            self.viewer.disable_clip()

    def measure_3d(self, on: bool):
        """Two clicks in the 3D view: length, bearing and slope of the line between them."""
        if on and self.viewer.bounds is None:
            on = False
            self.ribbon.buttons["measure3d"].setChecked(False)
        self._ends = []
        self.viewer.furniture.listening = bool(on)
        self.viewer.plotter.interactor.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
        if on:
            self.docs.setCurrentWidget(self.viewer)
            self.log("Click two points of the model.")
        elif self.viewer.actors.get(("measure", "")):
            self.viewer.measured(None, None)

    def _point_clicked(self, q):
        if len(self._ends) != 1:
            self._ends = [q]
            self.viewer.measured(q, q, f"{q[0]:,.0f} E, {q[1]:,.0f} N, {q[2]:,.1f} m")
            return
        a, self._ends = self._ends[0], []
        text = span(a, q)
        self.viewer.measured(a, q, text.replace(", ", "\n"))
        self.log("Measured: " + text + ".")

    def snapshot(self):
        """The view as it is on the screen, to be pasted in a document."""
        if self.viewer.bounds is None:
            return
        from PySide6.QtGui import QImage

        a = np.ascontiguousarray(self.viewer.plotter.screenshot(return_img=True)[..., :3])
        QApplication.clipboard().setImage(QImage(a.data, a.shape[1], a.shape[0], 3 * a.shape[1], QImage.Format_RGB888).copy())
        self.log(f"The view ({a.shape[1]:,} x {a.shape[0]:,} pixels) is on the clipboard, ready to paste. For print, use Export model, "
                 "Picture of a set size.")

    # -- saved views -----------------------------------------------------------------------------

    def keep_view(self):
        if self.viewer.bounds is None:
            return
        name, ok = QInputDialog.getText(self, "Keep view", "Name of this view:", text=f"View {len(self.views) + 1}")
        if ok and name.strip():
            self.views.append({"name": name.strip(), **self.viewer.camera()})
            self.scene_panel.show_views([v["name"] for v in self.views], len(self.views) - 1)

    def show_kept_view(self, k: int):
        if 0 <= k < len(self.views) and self.viewer.bounds is not None:
            v = self.views[k]
            self.docs.setCurrentWidget(self.viewer)
            box = self.model_settings.view
            box.setCurrentIndex(box.findData(bool(v.get("parallel"))))
            self.viewer.set_camera(v)

    def rename_view(self, k: int):
        name, ok = QInputDialog.getText(self, "Rename view", "Name:", text=self.views[k]["name"])
        if ok and name.strip():
            self.views[k]["name"] = name.strip()
            self.scene_panel.show_views([v["name"] for v in self.views], k)

    def remove_view(self, k: int):
        del self.views[k]
        self.scene_panel.show_views([v["name"] for v in self.views])

    # -- section lines in the model --------------------------------------------------------------

    def _show_line(self, name):
        s = next((x for x in self.sections if x["name"] == name), None)
        if s is None:
            self._lines_on.discard(name)
            return
        try:
            self.viewer.show_line(name, self._line_of(s))
        except (ValueError, KeyError) as e:
            self.log(f"{name}: {e}")

    # -- the scene tree --------------------------------------------------------------------------

    def _refresh_tree(self):
        t = self.tree
        folded = {t.topLevelItem(k).data(0, TAG): t.topLevelItem(k).isExpanded() for k in range(t.topLevelItemCount())}
        t.blockSignals(True)
        t.clear()
        self.holes.set_project(self.project)
        self.sec_list.set_project(self.project)
        self._maps_project()
        self._refresh_map_names()
        self.analyses.set_project(self.project, self.doc_chem.df)
        self._fill_plan()
        self._refresh_sections()
        for w, text in self._empties:
            w.button.setText(text if self.project is not None else "Import borehole data")
        self.scene_panel.title.setText((self.project.name or "Project") if self.project else "No project open")
        self.scene_panel.plus.setEnabled(self.project is not None)
        if not self.project:
            t.blockSignals(False)
            return
        sc = self.viewer.scene_state

        def item(parent, text, tag, on=None, icon=None, side=""):
            it = QTreeWidgetItem(parent, [text])
            it.setData(0, TAG, tag)
            it.setData(0, SIDE, side)
            if icon is not None:
                it.setIcon(0, icon if not isinstance(icon, str) else theme.icon(icon, color=theme.TEXT_DIM))
            if on is not None:
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(0, Qt.Checked if on else Qt.Unchecked)
            return it

        def shown(kind, key=""):
            return sc.get((kind, key), {}).get("visible", True)

        def group(it, unfold):
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
            _sync_parent(it)
            it.setExpanded(folded.get(it.data(0, TAG), unfold))

        if self.model is not None:
            low = f"{np.nanmin(self.dem.z):.0f} to {np.nanmax(self.dem.z):.0f} m" if self.dem is not None else ""
            it = item(t, "Terrain", ("scene", "terrain"), self.ribbon.buttons["sh_terrain"].isChecked() and shown("terrain"))
            it.setToolTip(0, f"Elevation model, {low}" if low else "The ground of the 3D model")
        g = item(t, f"Boreholes ({len(self.project.ids)})", ("group", "boreholes"))
        for bid in self.project.ids:
            item(g, str(bid), ("borehole", bid), shown("borehole", bid))
        group(g, False)
        used = dl.used_codes(self.project)
        g = item(t, "Lithology", ("group", "units"))
        for c in used:
            lt = self.project.legend.get(c)
            item(g, lt.name, ("unit", c), self.layer_state.get(c, {}).get("visible", True), swatch(lt.color)).setToolTip(0, f"{lt.name} ({c})")
        group(g, True)
        if self.model is not None and getattr(self.model, "kind", "") == "horizon":
            g = item(t, f"Horizons ({len(self.model.horizons)})", ("group", "horizons"))
            for k, lab in enumerate(self.model.h_labels):
                item(g, lab, ("horizon", k), self.hz_state.get(k, {}).get("visible", True))
            group(g, False)
        if self.viewer.actors.get(("water_table", "")):
            item(t, "Water table", ("scene", "water_table"), shown("water_table"))
        if self.sections and self.model is not None:
            g = item(t, f"Sections ({len(self.sections)})", ("group", "sections"))
            for s in self.sections:
                item(g, s["name"], ("line", s["name"]), s["name"] in self._lines_on)
            group(g, False)
        if self.boundary:
            item(t, "Study area", ("scene", "boundary"), shown("boundary"), side=f"{self.boundary.area / 1e6:,.1f} km\u00b2")
        if self.constraints:
            item(t, f"Constraints ({len(self.constraints)})", ("scene", "constraints"), shown("constraints"))
        if self.grades is not None:
            item(t, "Block model", ("info", "grades"), side=f"{int(self.grades.mask.sum()):,}")
        if self.pit is not None and self.pit.mined.any():
            item(t, "Ultimate pit", ("scene", "pit"), shown("pit"))
        t.blockSignals(False)

    def _tree_changed(self, it, col):
        tag = it.data(0, TAG)
        if not tag:
            return
        on = it.checkState(0) == Qt.Checked
        kind, key = tag
        if kind == "borehole":
            self.viewer.set_borehole_visible(key, on)
        elif kind == "unit":
            self._set_unit_visible(key, on)
        elif kind == "horizon":
            self.hz_state.setdefault(key, {})["visible"] = on
            self.viewer.set_horizon_visible(key, on)
        elif kind == "line":
            (self._lines_on.add if on else self._lines_on.discard)(key)
            if on:
                self._show_line(key)
            else:
                self.viewer.remove("section", key)
            self.viewer.plotter.render()
        elif kind == "scene" and key == "terrain":
            self.ribbon.buttons["sh_terrain"].setChecked(on)
            self.viewer.scene_state.pop(("terrain", ""), None)
            self.viewer.show_terrain() if on else self.viewer.remove("terrain")
            self.viewer.plotter.render()
        elif kind == "scene":
            self.viewer.set_scene(key, "", visible=on)
            for k, sub in list(self.viewer.actors):
                if k == key and sub:
                    self.viewer.set_scene(k, sub, visible=on)

    def _tree_double(self, it, col):
        tag = it.data(0, TAG)
        if tag and tag[0] == "borehole":
            self.show_striplog(tag[1])
        elif tag and tag[0] == "unit":
            self.layer_properties(tag[1])
        elif tag and tag[0] == "line":
            self.show_section(next(k for k, s in enumerate(self.sections) if s["name"] == tag[1]))
        elif tag and tag[0] == "scene":
            self.scene_properties(tag[1], "", it.text(0))

    def _tree_menu(self, pos):
        it = self.tree.itemAt(pos)
        tag = it.data(0, TAG) if it else None
        if not tag:
            return
        kind, key = tag
        menu = QMenu(self)
        if kind == "borehole":
            self.tree.setCurrentItem(it)
            menu.addAction("Strip log", lambda: self.show_striplog(key))
            menu.addAction("Well construction", self.dialog_construction)
        elif kind == "unit":
            menu.addAction("Layer properties", lambda: self.layer_properties(key))
            menu.addAction("Show only this unit", lambda: self._show_units([key]))
            menu.addAction("Show all units", lambda: self._show_units(None))
        elif kind == "line":
            menu.addAction("Open the section", lambda: self._tree_double(it, 0))
        elif kind == "scene":
            menu.addAction("Properties", lambda: self.scene_properties(key, "", it.text(0)))
            if key == "terrain":
                menu.addAction("Satellite or map image", self.open_picture)
        if menu.actions():
            menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _show_units(self, codes):
        for c in dl.used_codes(self.project):
            self._set_unit_visible(c, codes is None or c in codes)

    def scene_properties(self, kind, key="", label=None):
        dlg = dl.SceneItemDialog(label or kind, kind, self.viewer.scene_state.get((kind, key), {}), self)
        if dlg.exec() == QDialog.Accepted:
            self.viewer.set_scene(kind, key, **dlg.values())

    def _set_unit_visible(self, code: str, vis: bool):
        self.layer_state.setdefault(code, {})["visible"] = bool(vis)
        self.viewer.set_unit_visible(code, vis)
        self.tree.blockSignals(True)
        stack = [self.tree.invisibleRootItem()]
        while stack:
            it = stack.pop()
            stack += [it.child(k) for k in range(it.childCount())]
            if it.data(0, TAG) == ("unit", code):
                it.setCheckState(0, Qt.Checked if vis else Qt.Unchecked)
        self.tree.blockSignals(False)

    def _unit_opacity(self) -> dict:
        return {c: st.get("opacity", 1.0) for c, st in self.layer_state.items()}

    def _tree_current(self, it, _old=None):
        tag = it.data(0, TAG) if it else None
        if tag and tag[0] == "borehole":
            self.holes.select(tag[1])
