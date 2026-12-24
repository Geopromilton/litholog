"""Dialogs of the Studio. Each one returns plain values; none carries figures of its own.

Where a number must come from the user (rainfall, draft, prices, density) the field starts empty or
says where its starting value comes from.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QTextBrowser,
    QVBoxLayout,
)

MAP_KINDS = {
    "ground": "Ground elevation",
    "top": "Top of unit",
    "base": "Base of unit",
    "depth": "Depth to unit",
    "thickness": "Thickness (isopach)",
    "water": "Water-table elevation",
    "dtw": "Depth to water",
    "total_depth": "Drilled depth",
}
GRIDDING = (("Inverse distance (IDW)", "idw"), ("Kriging", "kriging"), ("Linear (TIN)", "linear"),
            ("Smooth TIN", "smooth"))


def swatch(color: str, size: int = 14) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(QColor(color))
    return QIcon(pm)


def used_codes(project) -> list[str]:
    """Units of the project from the top down (by mean depth)."""
    li = project.lithology.dropna(subset=["code"])
    li = li[li["code"].astype(str).str.strip() != ""]
    return list(li.groupby("code", sort=False)["from"].mean().sort_values().index)


def unit_combo(project) -> QComboBox:
    c = QComboBox()
    for code in used_codes(project):
        lt = project.legend.get(code)
        c.addItem(swatch(lt.color), f"{lt.name} ({code})", code)
    return c


def spin(value=0.0, lo=0.0, hi=1e9, suffix="", decimals=2, step=None, tip="") -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setDecimals(decimals)
    s.setRange(lo, hi)
    s.setValue(value)
    s.setSuffix(suffix)
    if step:
        s.setSingleStep(step)
    if tip:
        s.setToolTip(tip)
    return s


def number(text: str):
    """The number typed, or None for an empty field; ValueError for anything else."""
    text = text.strip().replace(",", "")
    return None if not text else float(text)


class Form(QDialog):
    """A form with OK and Cancel; ``check`` may refuse with a ValueError and a plain message."""

    def __init__(self, title, parent=None, width=440):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(width, 100)
        self.outer = QVBoxLayout(self)
        self.f = QFormLayout()
        self.outer.addLayout(self.f)

    def note(self, text):
        lab = QLabel(text)
        lab.setObjectName("Dim")
        lab.setWordWrap(True)
        self.f.addRow(lab)
        return lab

    def finish(self):
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        self.outer.addWidget(bb)

    def check(self):
        pass

    def _ok(self):
        try:
            self.check()
        except ValueError as e:
            QMessageBox.information(self, self.windowTitle(), str(e))
            return
        self.accept()


class TextDialog(QDialog):
    """A text to read, written in Markdown."""

    def __init__(self, title, text, parent=None, width=640, height=560):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(width, height)
        v = QVBoxLayout(self)
        view = QTextBrowser()
        view.setMarkdown(text)
        view.setOpenExternalLinks(True)
        v.addWidget(view)
        b = QDialogButtonBox(QDialogButtonBox.Close)
        b.rejected.connect(self.reject)
        v.addWidget(b)


class SectionDialog(Form):
    def __init__(self, project, parent=None, ids=(), name="A-A'"):
        super().__init__("Cross-section", parent, 600)
        self.project = project
        head = QLabel("Boreholes in the section, in order along the line (double-click or use the buttons):")
        self.outer.insertWidget(0, head)
        row = QHBoxLayout()
        self.avail, self.sel = QListWidget(), QListWidget()
        self.avail.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.sel.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.sel.setDragDropMode(QAbstractItemView.InternalMove)
        has = set(project.lithology["borehole_id"])
        for bh in project:
            if pd.notna(bh.x) and pd.notna(bh.y) and bh.id in has:
                self.avail.addItem(bh.id)
        mid = QVBoxLayout()
        add, rem = QPushButton("Add >"), QPushButton("< Remove")
        mid.addStretch()
        mid.addWidget(add)
        mid.addWidget(rem)
        mid.addStretch()
        add.clicked.connect(self._add)
        rem.clicked.connect(self._remove)
        self.avail.itemDoubleClicked.connect(lambda it: self._put(it.text()))
        self.sel.itemDoubleClicked.connect(lambda it: self.sel.takeItem(self.sel.row(it)))
        row.addWidget(self.avail)
        row.addLayout(mid)
        row.addWidget(self.sel)
        self.outer.insertLayout(1, row)
        self.name = QLineEdit(name)
        self.f.addRow("Section name:", self.name)
        for bid in ids:
            self._put(bid)
        self.finish()

    def _put(self, bid):
        if bid not in self.ids():
            self.sel.addItem(bid)

    def _add(self):
        for it in self.avail.selectedItems():
            self._put(it.text())

    def _remove(self):
        for it in self.sel.selectedItems():
            self.sel.takeItem(self.sel.row(it))

    def ids(self):
        return [self.sel.item(i).text() for i in range(self.sel.count())]

    def check(self):
        if self.sel.count() < 2:
            raise ValueError("Add at least two boreholes.")

    def values(self) -> dict:
        return {"ids": self.ids(), "name": self.name.text().strip() or "Section"}


class MapDialog(Form):
    def __init__(self, project, has_boundary=False, parent=None):
        super().__init__("New contour map", parent)
        self.kind = QComboBox()
        for k, label in MAP_KINDS.items():
            self.kind.addItem(label, k)
        self.unit = unit_combo(project)
        self.method = QComboBox()
        for label, m in GRIDDING:
            self.method.addItem(label, m)
        self.cell = spin(0, 0, 5000, " m", 1)
        self.cell.setSpecialValueText("Automatic")
        self.clip = QCheckBox("Clip to the study-area boundary")
        self.clip.setEnabled(has_boundary)
        self.clip.setChecked(has_boundary)
        for label, w in (("Map:", self.kind), ("Unit:", self.unit), ("Gridding:", self.method),
                         ("Grid cell:", self.cell), ("", self.clip)):
            self.f.addRow(label, w)
        self.kind.currentIndexChanged.connect(self._units)
        self._units()
        self.finish()

    def _units(self):
        self.unit.setEnabled(self.kind.currentData() in ("top", "base", "depth", "thickness"))

    def values(self):
        k = self.kind.currentData()
        attr = f"{k}:{self.unit.currentData()}" if self.unit.isEnabled() else k
        return attr, self.method.currentData(), self.cell.value() or None, self.clip.isChecked()


class PropertyDialog(Form):
    """Downhole reading to model in 3D, and the range of values to show."""

    def __init__(self, params, ranges=None, parent=None):
        super().__init__("3D property model", parent)
        self.ranges = ranges or {}
        self.param = QComboBox()
        self.param.addItems(params)
        self.use_lo, self.use_hi = QCheckBox("Show values from"), QCheckBox("Show values up to")
        self.lo, self.hi = spin(0, -1e9, 1e9, "", 3), spin(0, -1e9, 1e9, "", 3)
        self.log = QCheckBox("Interpolate logarithms (resistivity, permeability)")
        self.f.addRow("Reading:", self.param)
        self.f.addRow(self.use_lo, self.lo)
        self.f.addRow(self.use_hi, self.hi)
        self.f.addRow(self.log)
        self.about = self.note("")
        self.param.currentTextChanged.connect(self._range)
        self._range(self.param.currentText())
        self.finish()

    def _range(self, p):
        r = self.ranges.get(p)
        if r:
            self.lo.setValue(r[0])
            self.hi.setValue(r[1])
            self.about.setText(f"The readings lie between {r[0]:g} and {r[1]:g}. For example, tick 'up to' to see only "
                               "the low-resistivity (weathered or fractured) zones.")
        self.log.setChecked("resist" in p.lower() or "perm" in p.lower())

    def values(self):
        return (self.param.currentText(), self.lo.value() if self.use_lo.isChecked() else None,
                self.hi.value() if self.use_hi.isChecked() else None, self.log.isChecked())


class StratDialog(Form):
    def __init__(self, project, parent=None):
        super().__init__("Stratigraphic order", parent, 400)
        lab = QLabel("Drag the units into stratigraphic order, youngest on top. Untick a unit to leave it out.")
        lab.setWordWrap(True)
        lab.setObjectName("Dim")
        self.outer.insertWidget(0, lab)
        self.list = QListWidget()
        self.list.setMinimumHeight(320)
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        for c in used_codes(project):
            lt = project.legend.get(c)
            it = QListWidgetItem(swatch(lt.color), f"{lt.name} ({c})")
            it.setData(Qt.UserRole, c)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
            self.list.addItem(it)
        self.outer.insertWidget(1, self.list)
        self.finish()

    def values(self):
        items = [self.list.item(i) for i in range(self.list.count())]
        return [it.data(Qt.UserRole) for it in items if it.checkState() == Qt.Checked]

    def check(self):
        if not self.values():
            raise ValueError("Tick at least one unit.")


class ExportImageDialog(Form):
    PRESETS = (("Journal column (90 mm)", 90), ("Journal page (180 mm)", 180), ("A4 landscape (277 mm)", 277),
               ("A3 landscape (400 mm)", 400), ("Custom", None))

    def __init__(self, is3d=False, size_in=None, parent=None):
        super().__init__("Save image", parent)
        self.is3d = is3d
        self.size_in = size_in
        self.views = None
        if is3d:
            self.views = QComboBox()
            for label, v in (("As on screen", "current"), ("Oblique from the south-west", "iso_sw"),
                             ("Oblique from the north-east", "iso_ne"), ("Top", "top"), ("Front", "front")):
                self.views.addItem(label, v)
            self.f.addRow("View:", self.views)
        self.size = QComboBox()
        for label, mm in self.PRESETS:
            self.size.addItem(label, mm)
        self.size.setCurrentIndex(1)
        self.width = spin(180, 20, 2000, " mm", 1)
        self.size.currentIndexChanged.connect(lambda: self.width.setValue(self.size.currentData() or self.width.value()))
        self.dpi = QComboBox()
        for d in (300, 600, 700, 1000, 1200):
            self.dpi.addItem(f"{d} DPI", d)
        self.dpi.setCurrentIndex(2)
        self.fmt = QComboBox()
        for label, ext in (("PNG", "png"), ("TIFF", "tif"), ("JPEG", "jpg")):
            self.fmt.addItem(label, ext)
        self.f.addRow("Size:", self.size)
        self.f.addRow("Width:", self.width)
        self.f.addRow("Resolution:", self.dpi)
        self.f.addRow("Format:", self.fmt)
        self.text = spin(9, 4, 36, " pt", 1)
        if is3d:
            self.f.addRow("Labels in print:", self.text)
            self.axes = QCheckBox("Coordinates along the edges")
            self.axes.setChecked(True)
            self.f.addRow("", self.axes)
            self.legend = QCheckBox("Legend below the picture")
            self.legend.setChecked(True)
            self.f.addRow("", self.legend)
            self.white = QCheckBox("White background")
            self.white.setChecked(True)
            self.f.addRow("", self.white)
        self.info = self.note("")
        self.width.valueChanged.connect(self._info)
        self.dpi.currentIndexChanged.connect(self._info)
        self._info()
        self.finish()

    def _info(self):
        self.info.setText(f"{self.width.value() / 25.4 * self.dpi.currentData():,.0f} pixels wide")

    def values(self) -> dict:
        return {"width": self.width.value(), "dpi": self.dpi.currentData(), "fmt": self.fmt.currentData(),
                "text": self.text.value(), "view": self.views.currentData() if self.views else "current",
                "axes": self.axes.isChecked() if self.is3d else None, "legend": self.legend.isChecked() if self.is3d else None,
                "white": self.white.isChecked() if self.is3d else None}


class InfluenceDialog(QDialog):
    """Interpolation settings with the experimental variogram of the project's own data."""

    def __init__(self, project, interp, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Borehole influence and interpolation")
        self.resize(860, 500)
        self.project = project
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        f = QFormLayout()
        self.method = QComboBox()
        for label, m in GRIDDING:
            self.method.addItem(label, m)
        self.method.setCurrentIndex(max(0, self.method.findData(interp.method)))
        self.power = spin(interp.power or 2.0, 0.5, 10, "", 1, 0.5, "Higher: each hole only influences what is near it")
        self.nbrs = QSpinBox()
        self.nbrs.setRange(0, 200)
        self.nbrs.setSpecialValueText("All boreholes")
        self.nbrs.setValue(interp.neighbours or 0)
        self.radius = spin(interp.radius or 0, 0, 1e6, " m", 0)
        self.radius.setSpecialValueText("Unlimited")
        self.kind = QComboBox()
        self.kind.addItems(["spherical", "exponential", "gaussian"])
        self.kind.setCurrentText(interp.variogram or "spherical")
        self.auto = QCheckBox("Fit range, sill and nugget to the data")
        self.auto.setChecked(interp.range is None)
        self.range_ = spin(interp.range or 1, 0.1, 1e7, " m", 1)
        self.sill = spin(interp.sill or 1, 0, 1e9, "", 4)
        self.nugget = spin(interp.nugget or 0, 0, 1e9, "", 4)
        self.target = QComboBox()
        self.target.addItem("Ground elevation", "ground")
        for c in used_codes(project):
            nm = project.legend.get(c).name
            self.target.addItem(f"Top of {nm} ({c})", f"top:{c}")
            self.target.addItem(f"Thickness of {nm} ({c})", f"thickness:{c}")
        for label, w in (("Method:", self.method), ("IDW power:", self.power), ("Nearest holes used:", self.nbrs),
                         ("Search radius:", self.radius), ("Variogram:", self.kind), ("", self.auto),
                         ("Range:", self.range_), ("Sill:", self.sill), ("Nugget:", self.nugget),
                         ("Shown at the right:", self.target)):
            f.addRow(label, w)
        left.addLayout(f)
        left.addStretch()
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        left.addWidget(bb)
        root.addLayout(left)

        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure

        self.fig = Figure(figsize=(5, 4), dpi=100, layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.fig)
        root.addWidget(self.canvas, 1)
        self.target.currentIndexChanged.connect(self._data)
        for w in (self.method, self.kind):
            w.currentIndexChanged.connect(self._update)
        self.auto.toggled.connect(self._update)
        for w in (self.range_, self.sill, self.nugget, self.radius):
            w.valueChanged.connect(self._update)
        self._data()

    def _data(self, *_):
        """Pairs of the chosen attribute."""
        from ..grid import borehole_values

        t = borehole_values(self.project, self.target.currentData()).dropna(subset=["x", "y", "value"])
        self.xyv = tuple(t[c].to_numpy(float) for c in ("x", "y", "value"))
        self._update()

    def experimental(self, n_lags=10):
        """(lag, semivariance, pairs) of the attribute on show."""
        x, y, v = self.xyv
        i, j = np.triu_indices(len(v), 1)
        d, g = np.hypot(x[i] - x[j], y[i] - y[j]), 0.5 * (v[i] - v[j]) ** 2
        if not len(d):
            return np.empty((0, 3))
        edges = np.linspace(0, d.max() * 0.7, n_lags + 1)
        k = np.digitize(d, edges)
        return np.array([(d[k == q].mean(), g[k == q].mean(), (k == q).sum()) for q in range(1, n_lags + 1) if (k == q).any()])

    def _update(self, *_):
        from ..grid import _variogram, fit_variogram

        kr, idw = self.method.currentData() == "kriging", self.method.currentData() == "idw"
        self.power.setEnabled(idw)
        for w in (self.nbrs, self.radius):
            w.setEnabled(kr or idw)
        for w in (self.kind, self.auto):
            w.setEnabled(kr)
        for w in (self.range_, self.sill, self.nugget):
            w.setEnabled(kr and not self.auto.isChecked())
        e = self.experimental()
        if self.auto.isChecked() and len(e) >= 3:
            n, s, r = fit_variogram(*self.xyv)
            for w, val in ((self.range_, r), (self.sill, s), (self.nugget, n)):
                w.blockSignals(True)
                w.setValue(val)
                w.blockSignals(False)
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        if len(e) < 3:
            ax.set_axis_off()
            ax.text(0.5, 0.5, f"Only {len(self.xyv[2])} holes have this value:\ntoo few for a variogram", ha="center",
                    va="center", transform=ax.transAxes)
        else:
            ax.scatter(e[:, 0], e[:, 1], s=20 + 100 * e[:, 2] / e[:, 2].max(), color="#2166AC", ec="black", lw=0.5,
                       label="Data, sized by pairs", zorder=3)
            h = np.linspace(e[:, 0].max() * 1e-3, e[:, 0].max() * 1.05, 200)
            ax.plot(h, _variogram(self.kind.currentText(), h, self.nugget.value(), self.sill.value(), self.range_.value()),
                    color="#B2182B", lw=2, label="Model" + (", fitted" if self.auto.isChecked() else ""))
            ax.axhline(np.var(self.xyv[2]), color="#7A8494", ls="--", lw=0.9, label="Variance")
            ax.set_xlim(left=0)
            ax.set_ylim(bottom=0)
            ax.set_xlabel("Distance between boreholes (m)")
            ax.set_ylabel("Semivariance (m$^2$)")
            ax.set_title(self.target.currentText() + ("" if kr else ": used by kriging only"), fontsize=10)
            ax.legend(frameon=False, fontsize=8)
        self.canvas.draw_idle()

    def value(self):
        from ..grid import Interp

        kr = self.method.currentData() == "kriging"
        manual = kr and not self.auto.isChecked()
        return Interp(method=self.method.currentData(), power=self.power.value(), neighbours=self.nbrs.value() or None,
                      radius=self.radius.value() or None, variogram=self.kind.currentText(),
                      range=self.range_.value() if manual else None, sill=self.sill.value() if manual else None,
                      nugget=self.nugget.value() if manual else None)


class RechargeDialog(Form):
    def __init__(self, readings, codes, legend, sy=None, parent=None):
        super().__init__("Recharge by water-table fluctuation", parent, 520)
        readings = [str(r) for r in readings]
        self.pre, self.post = QComboBox(), QComboBox()
        self.pre.addItems(readings)
        self.post.addItems(readings)
        self.post.setCurrentIndex(len(readings) - 1)
        self.rain, self.draft, self.other, self.rif = (QLineEdit() for _ in range(4))
        self.rain.setPlaceholderText("mm, optional")
        self.draft.setPlaceholderText("million m3 (MCM); empty = none")
        self.other.setPlaceholderText("million m3 (MCM); empty = none")
        self.rif.setPlaceholderText("fraction, such as the GEC norm of the rock; optional")
        self.surface = QComboBox()
        self.surface.addItem("Follows the ground (depth to water interpolated)", "depth")
        self.surface.addItem("Contoured from water-table elevations", "elevation")
        for label, w in (("Pre-season reading:", self.pre), ("Post-season reading:", self.post),
                         ("Rainfall of the season:", self.rain), ("Gross draft of the season:", self.draft),
                         ("Recharge from other sources:", self.other), ("Rainfall infiltration factor:", self.rif),
                         ("Water table:", self.surface)):
            self.f.addRow(label, w)
        self.f.addRow(QLabel("Specific yield of each unit (empty = not counted):"))
        self.sy = {}
        for c in codes:
            e = QLineEdit(str((sy or {}).get(c, "")))
            e.setPlaceholderText("fraction, 0 to 1")
            self.sy[c] = e
            self.f.addRow(f"  {legend.get(c).name} ({c}):", e)
        self.note("Specific yield, draft, other sources and the infiltration factor are your own figures "
                  "(field tests, GEC-2015 norms). Nothing is assumed for you.")
        self.finish()

    def check(self):
        self.values()

    def values(self) -> dict:
        def get(e, label, hi=None):
            try:
                v = number(e.text())
            except ValueError:
                raise ValueError(f"{label}: '{e.text()}' is not a number.") from None
            if v is not None and (v < 0 or (hi and v > hi)):
                raise ValueError(f"{label}: give a value from 0" + (f" to {hi:g}." if hi else " up."))
            return v

        sy = {c: get(e, f"Specific yield of {c}", 1) for c, e in self.sy.items()}
        if not any(v for v in sy.values()):
            raise ValueError("Give the specific yield of at least one unit.")
        if self.pre.currentText() == self.post.currentText():
            raise ValueError("Choose two different readings.")
        return {"pre": self.pre.currentText(), "post": self.post.currentText(),
                "sy": {c: v for c, v in sy.items() if v is not None}, "draft": get(self.draft, "Draft") or 0.0,
                "other": get(self.other, "Other sources") or 0.0, "rainfall": get(self.rain, "Rainfall"),
                "rif": get(self.rif, "Infiltration factor", 1), "surface": self.surface.currentData()}


class SceneItemDialog(Form):
    def __init__(self, label, kind, st, parent=None):
        super().__init__(f"Properties: {label}", parent, 360)
        self.color = st.get("color")
        self.btn = QPushButton()
        self.btn.clicked.connect(self._pick)
        self._paint()
        self.f.addRow("Colour:", self.btn)
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(5, 100)
        self.opacity.setValue(round(st.get("opacity", 1.0) * 100))
        self.f.addRow("Opacity:", self.opacity)
        self.width = None
        if kind in ("boundary", "constraints"):
            self.width = spin(st.get("width", 2.5), 0.5, 20, " px", 1)
            self.f.addRow("Line width:", self.width)
        self.finish()

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.color or "#C0392B"), self, "Colour")
        if c.isValid():
            self.color = c.name()
            self._paint()

    def _paint(self):
        if not self.color:
            self.btn.setText("As it is")
            return
        ink = "#1B1F26" if QColor(self.color).lightnessF() > 0.55 else "#FFFFFF"
        self.btn.setStyleSheet(f"background: {self.color}; color: {ink};")
        self.btn.setText(self.color.upper())

    def values(self) -> dict:
        v = {"opacity": self.opacity.value() / 100.0}
        if self.color:
            v["color"] = self.color
        if self.width is not None:
            v["width"] = self.width.value()
        return v


# ---------------------------------------------------------------------------------------------
# Mining and earthworks


class BlockModelDialog(Form):
    """Grade estimation from the Assays sheet."""

    def __init__(self, project, spacing=None, has_model=False, parent=None):
        super().__init__("Block model from the assays", parent, 500)
        self.elements = QListWidget()
        self.elements.setMaximumHeight(130)
        for k, c in enumerate(project.grade_columns):
            it = QListWidgetItem(c)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if k == 0 else Qt.Unchecked)
            self.elements.addItem(it)
        a = project.assays
        length = float((a["to"] - a["from"]).median())
        cell = max(1.0, float(f"{(spacing or 100) / 8:.1g}"))
        self.method = QComboBox()
        for label, m in (("Ordinary kriging, variogram fitted to the assays", "ok"), ("Inverse distance squared", "idw"),
                         ("Nearest neighbour (check)", "nn")):
            self.method.addItem(label, m)
        self.cell = spin(cell, 0.5, 5000, " m", 1, tip="An eighth to a quarter of the hole spacing is usual")
        self.dz = spin(max(1.0, round(length * 2)), 0.1, 500, " m", 1)
        self.comp = spin(length, 0.1, 100, " m", 2, tip="Starts at the median sample length")
        self.density = spin(2.7, 0.5, 8, " t/m3", 2, tip="Bulk density: use your own measurements")
        self.domain = unit_combo(project)
        self.domain.insertItem(0, "The whole drilled volume", None)
        self.domain.setCurrentIndex(0)
        if not has_model:
            self.domain.setEnabled(False)
            self.domain.setToolTip("Build the 3D lithology model first to estimate inside one unit")
        self.cuts = QLineEdit()
        self.cuts.setPlaceholderText("such as au_gpt=25, cu_pct=3 (optional)")
        for label, w in (("Grades:", self.elements), ("Method:", self.method), ("Block size, plan:", self.cell),
                         ("Block height:", self.dz), ("Composite length:", self.comp), ("Bulk density:", self.density),
                         ("Estimate inside:", self.domain), ("Top cuts:", self.cuts)):
            self.f.addRow(label, w)
        self.note("Density 2.7 t/m3 is only a starting value. The result is an estimate from the drilling, not a "
                  "reported mineral resource: that needs a competent person.")
        self.finish()

    def check(self):
        self.values()

    def values(self) -> dict:
        el = [self.elements.item(i).text() for i in range(self.elements.count())
              if self.elements.item(i).checkState() == Qt.Checked]
        if not el:
            raise ValueError("Tick at least one grade.")
        cuts = {}
        for part in filter(str.strip, self.cuts.text().split(",")):
            name, _, v = part.partition("=")
            try:
                cuts[name.strip()] = float(v)
            except ValueError:
                raise ValueError(f"Top cut '{part.strip()}': write it as name=value.") from None
            if name.strip() not in el:
                raise ValueError(f"Top cut '{name.strip()}' is not one of the ticked grades.")
        return {"elements": el, "method": self.method.currentData(), "cell": self.cell.value(), "dz": self.dz.value(),
                "composite_len": self.comp.value(), "default_density": self.density.value(),
                "domain": self.domain.currentData(), "top_cuts": cuts or None}


class CompositeDialog(Form):
    def __init__(self, project, parent=None):
        super().__init__("Composite the assays", parent)
        a = project.assays
        self.element = QComboBox()
        self.element.addItems(project.grade_columns)
        self.length = spin(float((a["to"] - a["from"]).median()), 0.1, 100, " m", 2)
        self.contacts = QCheckBox("Start again at every lithological contact")
        self.contacts.setChecked(True)
        self.cut = QLineEdit()
        self.cut.setPlaceholderText("optional")
        self.f.addRow("Grade to show:", self.element)
        self.f.addRow("Composite length:", self.length)
        self.f.addRow("Top cut:", self.cut)
        self.f.addRow(self.contacts)
        self.finish()

    def check(self):
        try:
            number(self.cut.text())
        except ValueError:
            raise ValueError("The top cut must be a number.") from None

    def values(self) -> dict:
        return {"element": self.element.currentText(), "length": self.length.value(), "top_cut": number(self.cut.text()),
                "contacts": self.contacts.isChecked()}


class PitDialog(Form):
    def __init__(self, elements, units, parent=None):
        super().__init__("Ultimate pit", parent, 480)
        self.units = units
        self.element = QComboBox()
        self.element.addItems(elements)
        self.price, self.mining, self.processing = QLineEdit(), QLineEdit(), QLineEdit()
        self.mining.setPlaceholderText("per tonne of rock mined")
        self.processing.setPlaceholderText("per tonne of ore processed")
        self.recovery = spin(90, 1, 100, " %", 1)
        self.slope = spin(45, 15, 80, " degrees", 1)
        self.currency = QLineEdit("USD")
        for label, w in (("Grade:", self.element), ("Price:", self.price), ("Mining cost:", self.mining),
                         ("Processing cost:", self.processing), ("Recovery:", self.recovery),
                         ("Overall slope:", self.slope), ("Currency:", self.currency)):
            self.f.addRow(label, w)
        self.element.currentTextChanged.connect(self._unit)
        self._unit(self.element.currentText())
        self.note("Finds the shell with the highest undiscounted value that keeps the slope. Use your own prices and "
                  "costs. It is a screening result: no ramps, benches, schedule or discounting.")
        self.finish()

    def _unit(self, e):
        u = self.units.get(e, "%")
        self.price.setPlaceholderText("per gram of metal" if u == "g/t" else "per tonne of metal")

    def check(self):
        self.values()

    def values(self) -> dict:
        out = {}
        for key, w, label in (("price", self.price, "price"), ("mining_cost", self.mining, "mining cost"),
                              ("processing_cost", self.processing, "processing cost")):
            try:
                v = number(w.text())
            except ValueError:
                raise ValueError(f"The {label} must be a number.") from None
            if v is None or v < 0:
                raise ValueError(f"Give the {label}.")
            out[key] = v
        return {**out, "element": self.element.currentText(), "recovery": self.recovery.value() / 100,
                "slope": self.slope.value(), "currency": self.currency.text().strip()}


class CutFillDialog(Form):
    """Two surfaces to compare."""

    def __init__(self, project, ground=0.0, parent=None):
        super().__init__("Cut and fill between two surfaces", parent, 520)
        self.rows = []
        for label, start in (("From (existing):", "ground"), ("To (design):", "level")):
            kind = QComboBox()
            from ..earthworks import SURFACES

            for k, name in SURFACES.items():
                kind.addItem(name, k)
            unit, level, file = unit_combo(project), spin(ground, -1e4, 1e4, " m", 2), QPushButton("Choose file...")
            path = []
            file.clicked.connect(lambda _=False, b=file, p=path: self._file(b, p))
            box = QHBoxLayout()
            for w in (kind, unit, level, file):
                box.addWidget(w)
            self.f.addRow(label, box)
            row = (kind, unit, level, file, path)
            kind.currentIndexChanged.connect(lambda _=0, r=row: self._kind(r))
            kind.setCurrentIndex(kind.findData(start))
            self._kind(row)
            self.rows.append(row)
        self.cell = spin(20, 0.5, 1000, " m", 1)
        self.density = spin(2.0, 0.5, 8, " t/m3", 2)
        self.f.addRow("Grid cell:", self.cell)
        self.f.addRow("Bulk density:", self.density)
        self.note("The level starts at the mean ground level. A surface file may be a DEM (.tif, .asc, .hgt) or a Surpac "
                  "string file (.str) of levels or contours.")
        self.finish()

    def _kind(self, row):
        k = row[0].currentData()
        row[1].setVisible(k in ("top", "base"))
        row[2].setVisible(k == "level")
        row[3].setVisible(k == "file")

    def _file(self, button, path):
        fn, _ = QFileDialog.getOpenFileName(self, "Surface", "", "Surfaces (*.tif *.tiff *.asc *.hgt *.str)")
        if fn:
            path[:] = [fn]
            button.setText(fn.replace("\\", "/").rsplit("/", 1)[-1])

    def _spec(self, row):
        k = row[0].currentData()
        if k == "file":
            if not row[4]:
                raise ValueError("Choose the surface file.")
            return f"file:{row[4][0]}", row[3].text()
        if k == "level":
            return f"level:{row[2].value()}", f"level {row[2].value():g} m"
        if k in ("top", "base"):
            return f"{k}:{row[1].currentData()}", f"{k} of {row[1].currentText()}"
        return "ground", "the ground"

    def check(self):
        v = self.values()
        if v["before"] == v["after"]:
            raise ValueError("Choose two different surfaces.")

    def values(self) -> dict:
        (a, an), (b, bn) = (self._spec(r) for r in self.rows)
        return {"before": a, "after": b, "before_name": an, "after_name": bn, "cell": self.cell.value(),
                "density": self.density.value()}


# ---------------------------------------------------------------------------------------------
# Geotechnics


class USCSDialog(Form):
    def __init__(self, parent=None):
        super().__init__("Soil class (USCS, ASTM D2487)", parent)
        self.gravel, self.sand, self.fines = (spin(0, 0, 100, " %", 1) for _ in range(3))
        self.ll, self.pl, self.cu, self.cc = (QLineEdit() for _ in range(4))
        self.organic = QCheckBox("Organic soil")
        for w, t in ((self.ll, "for more than 5 % fines"), (self.pl, "for more than 5 % fines"),
                     (self.cu, "D60 / D10, for less than 12 % fines"), (self.cc, "D30^2 / (D10 x D60), for less than 12 % fines")):
            w.setPlaceholderText(t)
        for label, w in (("Gravel (4.75 to 75 mm):", self.gravel), ("Sand (0.075 to 4.75 mm):", self.sand),
                         ("Fines (below 0.075 mm):", self.fines), ("Liquid limit:", self.ll), ("Plastic limit:", self.pl),
                         ("Uniformity Cu:", self.cu), ("Curvature Cc:", self.cc), ("", self.organic)):
            self.f.addRow(label, w)
        self.finish()

    def check(self):
        v = self.values()
        total = v["gravel_pct"] + v["sand_pct"] + v["fines_pct"]
        if abs(total - 100) > 1:
            raise ValueError(f"Gravel, sand and fines add up to {total:g} %, not 100 %.")
        if v["fines_pct"] > 12 and (v["ll"] is None or v["pl"] is None):
            raise ValueError("With more than 12 % fines the class needs the liquid and plastic limits.")
        if v["ll"] is not None and v["pl"] is not None and v["pl"] > v["ll"]:
            raise ValueError("The plastic limit cannot be above the liquid limit.")
        if v["fines_pct"] < 12 and (v["cu"] is None or v["cc"] is None):
            raise ValueError("With less than 12 % fines the class needs Cu and Cc.")

    def values(self) -> dict:
        try:
            ll, pl, cu, cc = (number(w.text()) for w in (self.ll, self.pl, self.cu, self.cc))
        except ValueError:
            raise ValueError("The limits, Cu and Cc must be numbers.") from None
        return {"gravel_pct": self.gravel.value(), "sand_pct": self.sand.value(), "fines_pct": self.fines.value(),
                "ll": ll, "pl": pl, "cu": cu, "cc": cc, "organic": self.organic.isChecked()}


class SPTDialog(Form):
    def __init__(self, parent=None):
        super().__init__("SPT corrections (N60 and (N1)60)", parent)
        self.n = spin(0, 0, 300, " blows/300 mm", 0)
        self.depth = spin(0, 0, 300, " m", 2)
        self.water = QLineEdit()
        self.water.setPlaceholderText("m below ground; empty = below the test")
        self.energy = spin(60, 20, 120, " %", 0, tip="Hammer energy ratio, measured or for the hammer type")
        self.dia = spin(100, 50, 300, " mm", 0)
        self.stick = spin(1.5, 0, 5, " m", 1, tip="Rod above ground; added to the test depth for the rod length")
        self.sampler = QComboBox()
        self.sampler.addItem("Standard", "standard")
        self.sampler.addItem("Without liner", "without_liner")
        self.gamma = spin(18, 10, 25, " kN/m3", 1)
        self.gsat = spin(20, 10, 25, " kN/m3", 1)
        for label, w in (("Field N:", self.n), ("Test depth:", self.depth), ("Water table:", self.water),
                         ("Hammer energy:", self.energy), ("Borehole diameter:", self.dia), ("Rod above ground:", self.stick),
                         ("Sampler:", self.sampler), ("Unit weight, moist:", self.gamma), ("Unit weight, saturated:", self.gsat)):
            self.f.addRow(label, w)
        self.note("The unit weights and 60 % energy are starting values: replace them with your own.")
        self.finish()

    def check(self):
        self.values()

    def values(self) -> dict:
        try:
            w = number(self.water.text())
        except ValueError:
            raise ValueError("The water table must be a number.") from None
        if self.n.value() <= 0 or self.depth.value() <= 0:
            raise ValueError("Give the field N and the depth of the test.")
        return {"n": self.n.value(), "depth": self.depth.value(), "water": w, "energy": self.energy.value(),
                "dia": self.dia.value(), "rod": self.depth.value() + self.stick.value(),
                "sampler": self.sampler.currentData(), "gamma": self.gamma.value(), "gsat": self.gsat.value()}
