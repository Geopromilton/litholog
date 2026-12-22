"""Chemistry tab: every water-quality figure, the map and the results table of one set of samples."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import chemplots as cp
from .. import hydrochem as hc
from .widgets import FigureDoc

TABLE = "Results table"
LIMITS = "Limits table"
GROUP_NAMES = {"sample": "Sample", "borehole_id": "Borehole", "year": "Year"}
PLAIN = {"ph": "pH", "ec": "EC", "tds": "TDS", "hardness": "Hardness", "f": "Fluoride", "no3": "Nitrate",
         "cl": "Chloride", "so4": "Sulphate", "na": "Sodium", "ca": "Calcium", "mg": "Magnesium",
         "hco3": "Bicarbonate", "k": "Potassium", "ewqi": "EWQI", "iwqi": "IWQI", "stiff": "Stiff diagrams"}


class ChemDoc(QWidget):
    DIAGRAMS = (*cp.DIAGRAMS, cp.MAP, TABLE, LIMITS)
    open_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.df = None
        self.results = None
        self.title = ""
        self.project = None
        self.boundary = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 6, 0, 0)

        top = QHBoxLayout()
        top.setContentsMargins(8, 0, 8, 0)
        top.addWidget(QLabel("Figure"))
        self.combo = QComboBox()
        self.combo.addItems(self.DIAGRAMS)
        self.combo.setMaxVisibleItems(20)
        self.combo.setMinimumWidth(210)
        top.addWidget(self.combo)
        self.by_label = QLabel("Colour by")
        self.by = QComboBox()
        self.by.setMinimumWidth(120)
        self.by.setToolTip("Mark the points by sample, or by a column of the table such as aquifer or year")
        top.addWidget(self.by_label)
        top.addWidget(self.by)
        self.par_label = QLabel("Show")
        self.par = QComboBox()
        self.par.setMinimumWidth(120)
        top.addWidget(self.par_label)
        top.addWidget(self.par)
        self.median = QCheckBox("Median of each well")
        self.median.setToolTip("One point per well (and per group), so that wells sampled often do not dominate")
        top.addWidget(self.median)
        top.addStretch()
        self.btn_open = QPushButton("Open data...")
        self.btn_save = QPushButton("Save figure...")
        self.btn_table = QPushButton("Save results...")
        for b in (self.btn_open, self.btn_save, self.btn_table):
            top.addWidget(b)
        v.addLayout(top)

        self.fig = FigureDoc("Open water-quality data (Excel or CSV, ions in mg/L) to draw the figures.")
        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.hide()
        v.addWidget(self.fig, 1)
        v.addWidget(self.table, 1)

        self.combo.currentIndexChanged.connect(self._show)
        self.by.currentIndexChanged.connect(self._show)
        self.par.currentIndexChanged.connect(self._show)
        self.median.toggled.connect(self._show)
        self.btn_open.clicked.connect(self.open_requested)
        self.btn_save.clicked.connect(self.save_figure)
        self.btn_table.clicked.connect(self.save_results)
        self._controls()

    @property
    def figure(self):
        """The figure on show, for the Export commands of the main window."""
        return self.fig.figure

    def set_zoom(self, factor=None):
        self.fig.set_zoom(factor)

    def apply_theme(self):
        self.fig.apply_theme()

    def set_data(self, df, title="", project=None, boundary=None):
        self.df = hc.with_year(df)
        self.results = hc.analyse(self.df)
        self.title, self.project, self.boundary = title, project, boundary
        for box in (self.by, self.par):
            box.blockSignals(True)
            box.clear()
        for g in hc.group_choices(self.df):
            self.by.addItem(GROUP_NAMES.get(g, g.replace("_", " ").capitalize()), g)
        if len(self.df) > hc.MAX_SAMPLES_NAMED:
            self.by.setCurrentIndex(1 if self.by.count() > 1 else 0)
        for p in cp.mappable(self.df):
            self.par.addItem(PLAIN.get(p, p), p)
        for box in (self.by, self.par):
            box.blockSignals(False)
        many = "borehole_id" in self.df and self.df["borehole_id"].duplicated().any()
        self.median.setEnabled(bool(many))
        if not many:
            self.median.setChecked(False)
        self._show()

    def clear(self):
        self.df = self.results = None
        self._controls()

    def _controls(self):
        name = self.combo.currentText()
        table, is_map = name in (TABLE, LIMITS), name == cp.MAP
        for w in (self.par_label, self.par):
            w.setVisible(is_map)
        for w in (self.by_label, self.by):
            w.setVisible(not is_map and not table)
        self.median.setVisible(not table)
        self.btn_save.setEnabled(self.df is not None and not table)
        self.btn_table.setEnabled(self.df is not None)

    def make_figure(self):
        """The chosen figure, new; raises ValueError with a plain message when it cannot be drawn."""
        name = self.combo.currentText()
        if name == cp.MAP and self.project is None:
            raise ValueError("Open the borehole data first: the map needs the coordinates of the wells")
        title = None
        if name == "Piper" and self.title:
            title = f"Piper diagram - {self.title}"
        return cp.draw(name, self.df, by=self.by.currentData(), title=title, use_medians=self.median.isChecked(),
                       project=self.project, parameter=self.par.currentData() or "ewqi", boundary=self.boundary)

    def _show(self, *_):
        self._controls()
        if self.df is None:
            return
        import matplotlib.pyplot as plt

        name = self.combo.currentText()
        if name in (TABLE, LIMITS):
            from ..quality import exceedance

            self._fill(self.results.drop(columns=[c for c in self.results if c.endswith("_meq") and c != "rsc_meq"])
                       if name == TABLE else exceedance(self.df).round(2))
            self.fig.hide()
            self.table.show()
            return
        self.table.hide()
        self.fig.show()
        old = self.fig.figure
        try:
            fig = self.make_figure()
        except ValueError as e:
            fig = cp._message(str(e), name)
        self.fig.set_figure(fig)
        if old is not None:
            plt.close(old)

    def _fill(self, df):
        df = df.dropna(axis=1, how="all")
        self.table.clear()
        self.table.setRowCount(len(df))
        self.table.setColumnCount(len(df.columns))
        self.table.setHorizontalHeaderLabels([str(c).replace("_", " ") for c in df.columns])
        for i, row in enumerate(df.itertuples(index=False)):
            for j, x in enumerate(row):
                num = isinstance(x, (int, float)) and not isinstance(x, bool)
                if pd.isna(x):
                    text = ""
                elif num:
                    text = f"{x:g}"
                elif isinstance(x, pd.Timestamp):
                    text = x.strftime("%Y-%m-%d")
                else:
                    text = {"True": "yes", "False": "no"}.get(str(x), str(x))
                it = QTableWidgetItem(text)
                if num:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(i, j, it)
        self.table.resizeColumnsToContents()

    def save_figure(self):
        if self.fig.figure is None or self.combo.currentText() in (TABLE, LIMITS):
            return
        stem = self.combo.currentText().split(" (")[0].replace(" ", "_").lower()
        path, _ = QFileDialog.getSaveFileName(self, "Save figure", f"{stem}.png",
                                              "PNG, 700 DPI (*.png);;TIFF, 700 DPI (*.tif);;PDF (*.pdf);;SVG (*.svg)")
        if not path:
            return
        import matplotlib.pyplot as plt

        try:
            fig = self.make_figure()          # a fresh one: the page on screen has been scaled to the window
            fig.savefig(path, dpi=700, facecolor="white")
            plt.close(fig)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "Save figure", f"The figure was not saved: {e}")

    def save_results(self):
        if self.results is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save results", "water_chemistry_results.xlsx",
                                              "Excel (*.xlsx);;CSV (*.csv)")
        if not path:
            return
        from ..quality import ewqi, exceedance

        try:
            if Path(path).suffix.lower() == ".csv":
                self.results.to_csv(path, index=False)
            else:
                with pd.ExcelWriter(path) as xl:
                    self.results.to_excel(xl, sheet_name="Results", index=False)
                    exceedance(self.df).round(3).to_excel(xl, sheet_name="Limits", index=False)
                    w = ewqi(self.df)[1]
                    if len(w):
                        w.round(4).to_excel(xl, sheet_name="EWQI weights", index=False)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "Save results", f"The table was not saved: {e}")
