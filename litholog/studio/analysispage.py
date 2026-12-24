"""Side panels of the Analysis page and of the figures of a table: what can be worked out, and which figure is on show."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QComboBox, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from . import theme
from .panels import Section, SettingsPanel, _TwoSides


class FigureList(QListWidget):
    """The entries of a drop-down box as an open list; the box stays the place where the choice is kept."""

    def __init__(self, box: QComboBox, parent=None):
        super().__init__(parent)
        self.box = box
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWordWrap(False)
        box.currentIndexChanged.connect(self._mark)
        for sig in (box.model().rowsInserted, box.model().rowsRemoved, box.model().modelReset):
            sig.connect(lambda *_: self.fill())
        self.currentRowChanged.connect(lambda k: k >= 0 and k != self.box.currentIndex() and self.box.setCurrentIndex(k))
        self.fill()

    def fill(self):
        self.blockSignals(True)
        self.clear()
        for k in range(self.box.count()):
            self.addItem(self.box.itemText(k))
        self.blockSignals(False)
        self._mark(self.box.currentIndex())
        self.setFixedHeight(max(1, self.count()) * max(self.sizeHintForRow(0), 24) + 6)

    def _mark(self, k):
        self.blockSignals(True)
        self.setCurrentRow(k)
        self.blockSignals(False)


class AnalysisPanel(QWidget):
    """The analyses with what they need, and the data of the project they can use."""

    chosen = Signal(str)                  # key of the tool
    ITEMS = (("chem", "mdi6.flask-outline", "Water chemistry"), ("aquifer", "mdi6.water-outline", "Aquifer and storage"),
             ("recharge", "mdi6.weather-pouring", "Recharge"), ("prop", "mdi6.chart-bubble", "Property model"),
             ("strat", "mdi6.layers-triple-outline", "Stratigraphy model"), ("fract", "mdi6.compass-outline", "Fractures"),
             ("crossval", "mdi6.check-decagram-outline", "Cross-validation"))

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 14, 12, 8)
        v.setSpacing(8)
        self.title = QLabel("No project open")
        self.title.setObjectName("PanelTitle")
        self.title.setWordWrap(True)
        v.addWidget(self.title)
        self.group = Section("Analyses")
        self.list = QListWidget()
        self.list.setIconSize(QSize(18, 18))
        for key, _, text in self.ITEMS:
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole, key)
            self.list.addItem(it)
        self.list.itemClicked.connect(lambda it: self.chosen.emit(it.data(Qt.UserRole)))
        self.list.itemActivated.connect(lambda it: self.chosen.emit(it.data(Qt.UserRole)))
        self.group.rows.setContentsMargins(0, 0, 0, 4)
        self.group.add(self.list)
        v.addWidget(self.group)
        self.group2 = Section("Data in this project")
        self.data = QListWidget()
        self.data.setItemDelegate(_TwoSides(self.data))
        self.data.setSelectionMode(QListWidget.NoSelection)
        self.data.setFocusPolicy(Qt.NoFocus)
        self.group2.rows.setContentsMargins(0, 0, 0, 0)
        self.group2.add(self.data)
        v.addWidget(self.group2)
        v.addStretch(1)
        self.apply_theme()
        self.list.setFixedHeight(len(self.ITEMS) * max(self.list.sizeHintForRow(0), 27) + 6)
        self.set_project(None)

    def set_project(self, project, chemistry=None):
        self.title.setText((project.name or "Project") if project is not None else "No project open")
        self.data.clear()
        rows = []
        if project is not None:
            def n(t):
                return 0 if t is None else len(t)
            wq = n(chemistry) or n(project.water_quality)
            down = project.downhole
            rows = [("Boreholes", len(project.ids)), ("Water samples", wq), ("Water levels", n(project.water_levels)),
                    ("Downhole readings", down["parameter"].nunique() if n(down) else 0), ("Fractures", n(project.fractures)),
                    ("Assays", n(getattr(project, "assays", None)))]
        for text, k in rows:
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole + 1, f"{k:,}" if k else "none")
            self.data.addItem(it)
        self.group2.setVisible(bool(rows))
        self.data.setFixedHeight(max(1, len(rows)) * max(self.data.sizeHintForRow(0), 27) + 6)

    def mark(self, key):
        self.list.setCurrentRow(next((k for k, x in enumerate(self.ITEMS) if x[0] == key), -1))

    def apply_theme(self):
        for k, (_, icon, _t) in enumerate(self.ITEMS):
            self.list.item(k).setIcon(theme.icon(icon))
        for s in (self.group, self.group2):
            s.apply_theme()


def figure_panel(title, box) -> SettingsPanel:
    """A settings panel that starts with the list of figures."""
    p = SettingsPanel(title)
    s = p.section("Figure")
    s.rows.setContentsMargins(0, 0, 0, 4)
    p.figures = s.add(FigureList(box))
    return p
