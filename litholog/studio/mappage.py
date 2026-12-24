"""The Maps page: a list of maps, the values at the boreholes and the settings of the map on show."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import dialogs as dl
from . import theme
from .panels import Section, SettingsPanel, _TwoSides, choices, pick

ICONS = {"ground": "mdi6.terrain", "water": "mdi6.waves", "dtw": "mdi6.water-outline", "total_depth": "mdi6.arrow-expand-down",
         "thickness": "mdi6.arrow-expand-vertical", "top": "mdi6.format-align-top", "base": "mdi6.format-align-bottom",
         "depth": "mdi6.arrow-collapse-down"}
OF_UNIT = ("top", "base", "depth", "thickness")


class MapList(QWidget):
    """The maps of the project, and the values the present one is drawn from."""

    chosen = Signal(int)
    new = Signal()
    rename = Signal(int)
    remove = Signal(int)
    hole = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 14, 12, 8)
        v.setSpacing(8)
        self.title = QLabel("No project open")
        self.title.setObjectName("PanelTitle")
        self.title.setWordWrap(True)
        v.addWidget(self.title)
        self.group = Section("Maps")
        self.add = QToolButton()
        self.add.setObjectName("RowIcon")
        self.add.setToolTip("New map")
        self.add.setAccessibleName("New map")
        self.add.clicked.connect(lambda _=False: self.new.emit())
        h = QHBoxLayout()
        h.setSpacing(4)
        h.addWidget(self.group.head, 1)
        h.addWidget(self.add)
        self.group.layout().insertLayout(0, h)
        self.list = QListWidget()
        self.list.setIconSize(QSize(17, 17))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.currentRowChanged.connect(lambda k: k >= 0 and self.chosen.emit(k))
        self.list.itemDoubleClicked.connect(lambda it: self.rename.emit(self.list.row(it)))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.group.rows.setContentsMargins(0, 0, 0, 4)
        self.group.add(self.list)
        v.addWidget(self.group)
        self.group2 = Section("Values at the boreholes")
        self.values = QListWidget()
        self.values.setItemDelegate(_TwoSides(self.values))
        self.values.setIconSize(QSize(17, 17))
        self.values.itemDoubleClicked.connect(lambda it: self.hole.emit(it.data(Qt.UserRole)))
        self.group2.rows.setContentsMargins(0, 0, 0, 0)
        self.group2.add(self.values)
        v.addWidget(self.group2, 1)
        v.addStretch(0)
        self._icons = []
        self.apply_theme()

    def set_project(self, project):
        self.title.setText((project.name or "Project") if project is not None else "No project open")
        self.add.setEnabled(project is not None)

    def show_maps(self, maps, now, values=(), unit=""):
        """``maps``: [(name, icon)]; ``values``: [(borehole, value or None)] of the present one."""
        self.group.head.setText(f"Maps ({len(maps)})" if maps else "Maps")
        self._icons = [i for _, i in maps]
        self.list.blockSignals(True)
        self.list.clear()
        for name, icon in maps:
            it = QListWidgetItem(theme.icon(icon, color=theme.TEXT_DIM), name)
            it.setToolTip(name)
            self.list.addItem(it)
        self.list.setCurrentRow(now)
        self.list.blockSignals(False)
        self.list.setFixedHeight(min(260, max(1, len(maps)) * (self.list.sizeHintForRow(0) if maps else 28) + 6))
        self.values.clear()
        for bid, x in values:
            it = QListWidgetItem(self._hole, str(bid))
            it.setData(Qt.UserRole, bid)
            it.setData(Qt.UserRole + 1, f"{x:,.1f} {unit}" if x is not None else "no value")
            self.values.addItem(it)

    def _menu(self, pos):
        k = self.list.indexAt(pos).row()
        if k < 0:
            return
        m = QMenu(self)
        m.addAction(theme.icon("mdi6.pencil-outline"), "Rename", lambda: self.rename.emit(k))
        m.addAction(theme.icon("mdi6.trash-can-outline"), "Remove", lambda: self.remove.emit(k))
        m.exec(self.list.viewport().mapToGlobal(pos))

    def apply_theme(self):
        self._hole = theme.icon("mdi6.map-marker-outline", color=theme.TEXT_DIM)
        self.add.setIcon(theme.icon("mdi6.plus"))
        for s in (self.group, self.group2):
            s.apply_theme()
        for k, i in enumerate(self._icons):
            self.list.item(k).setIcon(theme.icon(i, color=theme.TEXT_DIM))
        for k in range(self.values.count()):
            self.values.item(k).setIcon(self._hole)


class MapSettings(SettingsPanel):
    """What the present map shows (kept with that map) and how all maps are drawn."""

    changed = Signal()
    COLOURS = [("To suit the map", None), ("Relief", "relief"), ("Blues", "Blues"), ("Viridis", "viridis"), ("Cividis", "cividis"),
               ("Yellow to brown", "YlOrBr"), ("Blue to red", "RdBu_r"), ("Greys", "Greys")]

    def __init__(self, parent=None):
        super().__init__("Map settings", parent)
        from ..maps import LAYERS

        self._quiet = False
        s = self.surface = self.section("Surface")
        self.kind = s.add(choices([(b, a) for a, b in dl.MAP_KINDS.items()], self._kind), "Map of")
        self.unit = s.add(choices([], self._tell), "Unit")
        self.method = s.add(choices([("Inverse distance", "idw"), ("Kriging", "kriging"), ("Linear (TIN)", "linear"),
                                     ("Smooth TIN", "smooth"), ("Elevation model", "dem")], self._tell), "Method",
                            "Elevation model: the ground as it is in the elevation model, not interpolated between the boreholes")
        self.cell = self._number(5000, "Automatic")
        s.add(self.cell, "Cell size")
        self.clip = s.add(QCheckBox("Clip to boundary"), tip="Draws the whole study area. Values beyond the boreholes are extrapolated.")
        self.clip.toggled.connect(lambda _: self._tell())
        s = self.section("Layers")
        self.boxes = {}
        for key, text in LAYERS.items():
            b = self.boxes[key] = s.add(QCheckBox(text))
            b.setChecked(key != "sections")
            b.toggled.connect(lambda _: self._tell())
        s = self.section("Appearance")
        self.colours = s.add(choices(self.COLOURS, self._tell), "Colours")
        self.interval = self._number(1e5, "Automatic")
        s.add(self.interval, "Contour interval")
        self.page = s.add(choices([("A3 landscape", "A3"), ("A4 landscape", "A4")], self._tell), "Page")
        self.apply_theme()

    def _number(self, top, special):
        b = QDoubleSpinBox()
        b.setRange(0, top)
        b.setDecimals(1)
        b.setSuffix(" m")
        b.setSpecialValueText(special)
        b.setKeyboardTracking(False)
        b.valueChanged.connect(lambda _: self._tell())
        return b

    def _kind(self):
        self.unit.setEnabled(self.kind.currentData() in OF_UNIT)
        self._tell()

    def _tell(self):
        if not self._quiet:
            self.changed.emit()

    def set_project(self, units, boundary):
        """``units``: [(name, code)]."""
        self._quiet = True
        keep = self.unit.currentData()
        self.unit.clear()
        for name, code in units:
            self.unit.addItem(name, code)
        pick(self.unit, keep)
        self.clip.setEnabled(boundary)
        self._quiet = False

    def entry(self) -> dict:
        k = self.kind.currentData()
        return {"attr": f"{k}:{self.unit.currentData()}" if k in OF_UNIT else k, "method": self.method.currentData(),
                "cell": self.cell.value() or None, "clip": self.clip.isChecked()}

    def show_entry(self, m):
        """The surface settings of a map; a map made by another tool has none."""
        self._quiet = True
        fixed = "attr" not in m
        self.surface.body.setEnabled(not fixed)
        if not fixed:
            k, _, code = m["attr"].partition(":")
            pick(self.kind, k)
            if code:
                pick(self.unit, code)
            self.unit.setEnabled(k in OF_UNIT)
            pick(self.method, m.get("method", "idw"))
            self.cell.setValue(float(m.get("cell") or 0))
            self.clip.setChecked(bool(m.get("clip")) and self.clip.isEnabled())
        self._quiet = False

    def values(self) -> dict:
        return {"hide": sorted(k for k, b in self.boxes.items() if not b.isChecked()), "colours": self.colours.currentData(),
                "interval": self.interval.value(), "page": self.page.currentData()}

    def apply(self, v: dict):
        before, self._quiet = self.values(), True
        for k, b in self.boxes.items():
            b.setChecked(k not in v.get("hide", ("sections",)))
        pick(self.colours, v.get("colours"))
        self.interval.setValue(float(v.get("interval") or 0))
        pick(self.page, v.get("page", "A3"))
        self._quiet = False
        if self.values() != before:
            self.changed.emit()

    def style(self) -> dict:
        v = self.values()
        return {"hide": v["hide"], "cmap": v["colours"], "interval": v["interval"] or None, "page": v["page"]}


class MapTools:
    """Part of the main window. ``self.maps``: [{name, attr, method, cell, clip}], saved with the project; a map made by another tool
    holds ``made``: (grid, values, attribute, title) instead and lives until the program closes."""

    def _map_name(self, attr) -> str:
        from ..grid import attribute_label

        return attribute_label(attr, self.project.legend)[0]

    def _refresh_maps(self, values=(), unit=""):
        self.map_list.show_maps([(m["name"], ICONS.get((m.get("attr") or "water").partition(":")[0], "mdi6.map-outline"))
                                 for m in self.maps], self._map_now, values, unit)

    def _refresh_map_names(self):
        if len(self.maps) != self.map_list.list.count():
            self._refresh_maps()

    def _maps_project(self):
        """The project was opened or changed."""
        self.map_list.set_project(self.project)
        if self.project is not None:
            self.map_settings.set_project([(self._unit_name(c), c) for c in dl.used_codes(self.project)], self.boundary is not None)

    def start_maps(self):
        """The first visit to the page."""
        for attr in ("ground", "water", "total_depth"):
            if not self.maps and self._can_map(attr):
                self.draw_map(attr, "dem" if attr == "ground" and self.dem is not None else "idw",
                              clip=self.boundary is not None and self.dem is not None)

    def _can_map(self, attr) -> bool:
        from ..grid import borehole_values

        v = borehole_values(self.project, attr).dropna(subset=["x", "y", "value"])
        return len(v) >= 2 and v["value"].nunique() > 1

    def new_map(self):
        if not self.need_project():
            return
        dlg = dl.MapDialog(self.project, self.boundary is not None, self)
        if dlg.exec() == QDialog.Accepted:
            self.draw_map(*dlg.values())

    def draw_map(self, attr, method="idw", cell=None, clip=False):
        """Add a map to the list (or go to the same one) and show it."""
        e = {"attr": attr, "method": method, "cell": cell, "clip": bool(clip)}
        k = next((i for i, m in enumerate(self.maps) if {q: m.get(q) for q in e} == e), None)
        if k is None:
            self.maps.append({"name": self._free_name(self._map_name(attr)), **e})
            k = len(self.maps) - 1
            if not self.show_map(k):
                del self.maps[k]
                self._refresh_maps()
            return
        self.show_map(k)

    def _free_name(self, name) -> str:
        used, n = {m["name"] for m in self.maps}, 2
        first = name
        while name in used:
            name, n = f"{first} ({n})", n + 1
        return name

    def add_made_map(self, name, grid, vals, attr, title):
        """A map with a grid made elsewhere, such as the water table of the observation wells."""
        self.maps.append({"name": self._free_name(name), "made": (grid, vals, attr, title)})
        self.show_map(len(self.maps) - 1, go=False)

    def show_map(self, k: int, go=True) -> bool:
        from ..grid import attribute_label, grid_attribute
        from ..maps import map_figure

        m = self.maps[k]
        try:
            if "made" in m:
                g, vals, attr, title = m["made"]
            else:
                attr, title = m["attr"], self._title()
                dem = m["method"] == "dem"
                if dem and (attr != "ground" or self.dem is None):
                    raise ValueError("This method draws the ground from an elevation model." if attr != "ground" else
                                     "Open an elevation model first (Home, Terrain).")
                g, vals = grid_attribute(self.project, attr, method="idw" if dem else m["method"], cell=m["cell"],
                                         boundary=self.boundary if m["clip"] else None)
                if dem:
                    from ..dem import sample_on_grid

                    g.z = np.where(np.isfinite(g.z), sample_on_grid(self.dem, g.x, g.y, self.project.crs or None), np.nan)
                    if not np.isfinite(g.z).any():
                        raise ValueError("The elevation model does not cover the boreholes.")
            lines = []
            for s in self.sections:
                try:
                    lines.append((s["name"], self._line_of(s).vertices))
                except (ValueError, KeyError):
                    pass

            def make():
                return map_figure(g, vals, attr, legend=self.project.legend, method=m.get("method", "idw"), title=title,
                                  all_xy=self.project.boreholes, lines=lines, **self.map_settings.style())
            self._show_doc(self.doc_map, make)
        except ValueError as e:
            QMessageBox.information(self, "Map", str(e))
            return False
        self._map_now, self._current_map = k, g
        self.map_settings.show_entry(m)
        self._refresh_maps([(r["borehole_id"], float(r["value"]) if r["value"] == r["value"] else None) for _, r in vals.iterrows()],
                           attribute_label(attr, self.project.legend)[1].split()[0])
        if go:
            self.log(f"Map: {m['name']}, cells of {g.cell:g} m.")
        return True

    def _map_changed(self):
        """A setting beside the map was changed."""
        if self.project is None or not 0 <= self._map_now < len(self.maps):
            return
        m = self.maps[self._map_now]
        if "made" not in m:
            old, e = dict(m), self.map_settings.entry()
            if e["attr"] != m["attr"] and m["name"].partition(" (")[0] == self._map_name(m["attr"]):
                m["name"] = ""
                m["name"] = self._free_name(self._map_name(e["attr"]))
            m.update(e)
            if not self.show_map(self._map_now):
                m.clear()
                m.update(old)
                self.map_settings.show_entry(m)
            return
        self.show_map(self._map_now)

    def rename_map(self, k: int):
        name, ok = QInputDialog.getText(self, "Rename map", "Name:", text=self.maps[k]["name"])
        if ok and name.strip():
            self.maps[k]["name"] = name.strip()
            self.show_map(self._map_now)

    def remove_map(self, k: int):
        del self.maps[k]
        if self.maps:
            self.show_map(min(self._map_now - (k < self._map_now), len(self.maps) - 1))
        else:
            self._map_now, self._current_map = -1, None
            self._redo.pop(self.doc_map, None)
            self.doc_map.clear()
            self._refresh_maps()
