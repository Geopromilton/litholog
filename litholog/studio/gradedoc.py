"""Mining tab: the figures and tables of the block model, and of the pit and earthworks made from it."""

from __future__ import annotations

import pandas as pd
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import gradeplots as gp
from ..grade_model import guess_unit
from .analysispage import figure_panel
from .widgets import FigureDoc

TABLES = ("Grade-tonnage table", "Search passes table", "Composites table")


class GradeDoc(QWidget):
    show_blocks = Signal(str, object)     # element, cut-off or None

    def __init__(self, empty=None, parent=None):
        super().__init__(parent)
        self.gm = None
        self.title = ""
        self.extra = {}                   # name -> function that draws the figure
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.combo, self.element = QComboBox(), QComboBox()
        p = self.panel = figure_panel("Block model", self.combo)
        s = p.section("Grade")
        self.element.setMinimumWidth(60)
        self.element.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        s.add(self.element, "Grade")
        self.cut = QLineEdit()
        self.cut.setPlaceholderText("all blocks")
        s.add(self.cut, "Cut-off", "Only blocks at or above this grade are shown in 3D")
        self.btn_3d = QPushButton("Show blocks in 3D")
        s.add(self.btn_3d)
        s = p.section("Files")
        self.btn_fig = QPushButton("Save figure, 700 DPI")
        self.btn_out = QPushButton("Save blocks and tables")
        s.add(self.btn_fig)
        s.add(self.btn_out)
        self.fig = FigureDoc(empty=empty)
        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.hide()
        v.addWidget(self.fig, 1)
        v.addWidget(self.table, 1)
        self.combo.currentIndexChanged.connect(self._show)
        self.element.currentIndexChanged.connect(self._show)
        self.btn_3d.clicked.connect(self._blocks)
        self.btn_fig.clicked.connect(self.save_figure)
        self.btn_out.clicked.connect(self.save_blocks)
        self._fill()

    @property
    def filled(self):
        return self.gm is not None

    @property
    def figure(self):
        return self.fig.figure

    def apply_theme(self):
        self.fig.apply_theme()
        self.panel.apply_theme()

    def clear(self):
        self.gm, self.extra = None, {}
        self.fig.clear()
        self._fill()

    def set_model(self, gm, title=""):
        self.gm, self.title = gm, title
        self.extra.pop("Ultimate pit", None)   # it belonged to the earlier model
        self.element.blockSignals(True)
        self.element.clear()
        self.element.addItems(gm.elements)
        self.element.blockSignals(False)
        self._fill()
        self.show_figure("Grade-tonnage")

    def add_figure(self, name, make):
        """Put a figure made elsewhere (pit, cut and fill, composites) on the list and show it."""
        self.extra[name] = make
        self._fill()
        self.show_figure(name)

    def show_figure(self, name):
        i = self.combo.findText(name)
        if i < 0:
            return
        if i == self.combo.currentIndex():
            self._show()
        else:
            self.combo.setCurrentIndex(i)

    def _fill(self):
        keep = self.combo.currentText()
        self.combo.blockSignals(True)
        self.combo.clear()
        if self.gm is not None:
            self.combo.addItems([*gp.FIGURES, *TABLES])
        self.combo.addItems(list(self.extra))
        self.combo.setCurrentIndex(max(0, self.combo.findText(keep)))
        self.combo.blockSignals(False)
        on = self.gm is not None
        for w in (self.element, self.cut, self.btn_3d, self.btn_out):
            w.setEnabled(on)
        self.btn_fig.setEnabled(on or bool(self.extra))

    def cutoff(self):
        t = self.cut.text().strip()
        return float(t) if t else None

    def _blocks(self):
        try:
            c = self.cutoff()
        except ValueError:
            QMessageBox.information(self, "Block model", "The cut-off must be a number.")
            return
        self.show_blocks.emit(self.element.currentText(), c)

    def make_figure(self):
        name = self.combo.currentText()
        if name in self.extra:
            return self.extra[name]()
        return gp.draw(name, self.gm, self.element.currentText(), self.title)

    def _show(self, *_):
        name = self.combo.currentText()
        if not name:
            return
        if name in TABLES:
            e = self.element.currentText()
            t = {TABLES[0]: lambda: self.gm.grade_tonnage(element=e), TABLES[1]: lambda: self.gm.pass_table(e),
                 TABLES[2]: lambda: self.gm.composites}[name]()
            self._table(t)
            self.fig.hide()
            self.table.show()
            return
        self.table.hide()
        self.fig.show()
        try:
            self.fig.set_figure(self.make_figure())
        except ValueError as e:
            from ..chemplots import _message

            self.fig.set_figure(_message(str(e), name))

    def _table(self, df: pd.DataFrame):
        df = df.head(5000)
        self.table.clear()
        self.table.setRowCount(len(df))
        self.table.setColumnCount(len(df.columns))
        self.table.setHorizontalHeaderLabels([str(c).replace("_", " ") for c in df.columns])
        for i, row in enumerate(df.itertuples(index=False)):
            for j, x in enumerate(row):
                num = isinstance(x, (int, float)) and not isinstance(x, bool)
                it = QTableWidgetItem("" if pd.isna(x) else f"{x:,.6g}" if num else str(x))
                if num:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(i, j, it)
        self.table.resizeColumnsToContents()

    def save_figure(self):
        name = self.combo.currentText()
        if not name or name in TABLES:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save figure", f"{name.lower().replace(' ', '_')}.png",
                                              "PNG, 700 DPI (*.png);;TIFF, 700 DPI (*.tif);;PDF (*.pdf);;SVG (*.svg)")
        if not path:
            return
        import matplotlib.pyplot as plt

        try:
            fig = self.make_figure()
            fig.savefig(path, dpi=700, facecolor="white")
            plt.close(fig)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "Save figure", f"The figure was not saved: {e}")

    def save_blocks(self):
        path, kind = QFileDialog.getSaveFileName(
            self, "Save the block model", "block_model.csv",
            "Blocks, CSV for mine-planning software (*.csv);;Blocks for ParaView (*.vtk);;Tables, Excel (*.xlsx)")
        if not path:
            return
        try:
            low = path.lower()
            if low.endswith(".vtk"):
                self.gm.write_vtk(path)
            elif low.endswith(".xlsx"):
                with pd.ExcelWriter(path) as xl:
                    for e in self.gm.elements:
                        self.gm.grade_tonnage(element=e).to_excel(xl, sheet_name=f"GT {e}"[:31], index=False)
                        self.gm.pass_table(e).to_excel(xl, sheet_name=f"Passes {e}"[:31], index=False)
                    self.gm.composites.to_excel(xl, sheet_name="Composites", index=False)
            else:
                self.gm.write_csv(path)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "Save blocks", f"The file was not saved: {e}")

    def unit(self):
        return guess_unit(self.element.currentText())
