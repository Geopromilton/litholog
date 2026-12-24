"""Horizontal, editable legend under the 3D view, and the Layer Properties dialog."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from types import SimpleNamespace

from ..patterns import PATTERNS
from . import theme


def pattern_preview(lith=None, w=120, h=40) -> QPixmap:
    """The 2D fill pattern as it prints on logs and sections."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from ..patterns import draw_interval

    fig = Figure(figsize=(w / 100, h / 100), dpi=100)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1)
    ax.set_ylim(1, 0)
    ax.set_axis_off()
    if lith is not None:
        draw_interval(ax, 0, 1, 0, 1, lith)
    fig.canvas.draw()
    buf = fig.canvas.buffer_rgba()
    img = QImage(bytes(buf), int(fig.bbox.width), int(fig.bbox.height), QImage.Format_RGBA8888)
    return QPixmap.fromImage(img.copy())


class LegendBar(QWidget):
    edit_requested = Signal(str)
    visibility_changed = Signal(str, bool)
    updated = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.items = []
        self.title = "Lithology"
        self.show_volumes = True
        self.subtitle = ""
        self._hits = []
        self.enabled_bar = False
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.hide()

    def set_items(self, items: list, subtitle: str = ""):
        self.items = [SimpleNamespace(**it) if isinstance(it, dict) else it for it in items]
        self.subtitle = subtitle
        if self.items:
            self.setVisible(self.enabled_bar)
            self.setFixedHeight(12 + 26 * min(4, self._rows(max(self.width(), 400))))
        else:
            self.hide()
        self.updateGeometry()
        self.update()

    def set_enabled_bar(self, on: bool):
        self.enabled_bar = bool(on)
        self.setVisible(bool(on) and bool(self.items))

    def set_visible_code(self, code: str, visible: bool):
        for it in self.items:
            if getattr(it, "code", "") == code:
                it.visible = visible
        self.update()

    def _label(self, it) -> str:
        code = getattr(it, "code", "")
        name = getattr(it, "name", code)
        text = f"{name} ({code})" if name and name != code else code
        vol = getattr(it, "volume", None)
        return text + (f"  {vol:,.1f} MCM" if self.show_volumes and vol else "")

    def _rows(self, width: int) -> int:
        """Rows the items need at this width."""
        fm, x, n = QFontMetrics(self.font()), 12, 1
        for it in self.items:
            w = 42 + fm.horizontalAdvance(self._label(it))
            if x + w > width - 12 and x > 12:
                x, n = 12, n + 1
            x += w
        return n

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.setFixedHeight(12 + 26 * min(4, self._rows(self.width())))

    def sizeHint(self) -> QSize:
        return QSize(400, 38)

    def minimumSizeHint(self) -> QSize:
        return QSize(200, 32)

    def paintEvent(self, e):
        if not self.items:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.PANEL))

        # Draw items
        x = 12
        y = 8
        box_w = 20
        box_h = 18
        self._hits = []

        fm = p.fontMetrics()
        for it in self.items:
            code = getattr(it, "code", "")
            lbl = self._label(it)
            color = getattr(it, "color", "#888888")
            vis = getattr(it, "visible", True)

            text_w = fm.horizontalAdvance(lbl)
            item_w = box_w + 6 + text_w + 16

            if x + item_w > self.width() - 12 and x > 12:
                x, y = 12, y + 26

            rect = QRectF(x, y, box_w, box_h)
            p.fillRect(rect, QColor(color) if vis else QColor(theme.PANEL_2))
            p.setPen(QColor(theme.BORDER if not vis else theme.TEXT))
            p.drawRect(rect)

            p.setPen(QColor(theme.TEXT if vis else theme.TEXT_DIM))
            p.drawText(int(x + box_w + 6), int(y + 14), lbl)

            self._hits.append((QRectF(x, y, item_w, box_h), code, vis))
            x += item_w

        p.end()

    def _code_at(self, pos: QPoint) -> tuple[str, bool] | None:
        for r, code, vis in self._hits:
            if r.contains(pos):
                return code, vis
        return None

    def mouseReleaseEvent(self, e):
        hit = self._code_at(e.position().toPoint())
        if hit and e.button() == Qt.LeftButton:
            code, vis = hit
            self._toggle(code, not vis)

    def mouseDoubleClickEvent(self, e):
        hit = self._code_at(e.position().toPoint())
        if hit:
            code, vis = hit
            self._toggle(code, not vis)  # the first click of the pair switched it
            self.edit_requested.emit(code)

    def contextMenuEvent(self, e):
        hit = self._code_at(e.position().toPoint())
        menu = QMenu(self)
        if hit:
            code, vis = hit
            menu.addAction("Edit Properties...", lambda: self.edit_requested.emit(code))
            menu.addAction("Show Only This Unit", lambda: self._only(code))
        menu.addAction("Show All Units", self._show_all)
        menu.exec(e.globalPos())

    def _toggle(self, code: str, vis: bool):
        self.set_visible_code(code, vis)
        self.visibility_changed.emit(code, vis)

    def _only(self, code: str):
        for it in self.items:
            c = getattr(it, "code", "")
            self._toggle(c, c == code)

    def _show_all(self):
        for it in self.items:
            c = getattr(it, "code", "")
            self._toggle(c, True)


class LayerPropertiesDialog(QDialog):
    """Name, colour, print pattern, visibility and opacity of each unit; ``applied`` carries the edits."""

    applied = Signal(dict)

    def __init__(self, legend, codes, state=None, current=None, volumes=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Layer properties")
        self.resize(720, 460)
        self.volumes = dict(volumes or {})
        state = state or {}
        self.edits = {}
        for c in dict.fromkeys(codes):
            lt, st = legend.get(c), state.get(c, {})
            self.edits[c] = {"name": lt.name, "color": lt.color, "pattern": lt.pattern,
                             "visible": st.get("visible", True), "opacity": st.get("opacity", 1.0)}
        self._row = None

        h = QHBoxLayout(self)
        self.list = QListWidget()
        self.list.setMinimumWidth(240)
        h.addWidget(self.list)
        right = QVBoxLayout()
        form = QFormLayout()
        self.code_lbl = QLabel()
        self.name_edit = QLineEdit()
        self.color_btn = QPushButton()
        self.color_btn.clicked.connect(self._pick_color)
        self.pattern_combo = QComboBox()
        self.pattern_combo.addItems(sorted(PATTERNS))
        self.preview = QLabel()
        self.visible_chk = QCheckBox("Show in the 3D view")
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.vol_lbl = QLabel()
        for label, w in (("Code:", self.code_lbl), ("Name:", self.name_edit), ("Colour:", self.color_btn),
                         ("Pattern on logs:", self.pattern_combo), ("", self.preview), ("", self.visible_chk),
                         ("Opacity:", self.opacity_slider), ("Volume:", self.vol_lbl)):
            form.addRow(label, w)
        right.addLayout(form)
        right.addStretch()
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Apply)
        btns.accepted.connect(self._ok)
        btns.rejected.connect(self.reject)
        self.apply_btn = btns.button(QDialogButtonBox.Apply)
        self.apply_btn.clicked.connect(lambda: self.applied.emit(self.rows()))
        right.addWidget(btns)
        h.addLayout(right)

        for c, d in self.edits.items():
            it = QListWidgetItem(self._swatch(d["color"]), f"{d['name']} ({c})")
            it.setData(Qt.UserRole, c)
            self.list.addItem(it)
        self.list.currentRowChanged.connect(self._show)
        self.pattern_combo.currentTextChanged.connect(self._pattern)
        keys = list(self.edits)
        if keys:
            self.list.setCurrentRow(keys.index(current) if current in self.edits else 0)

    @staticmethod
    def _swatch(color):
        pm = QPixmap(16, 16)
        pm.fill(QColor(color))
        return pm

    def _code(self):
        return None if self._row is None else self.list.item(self._row).data(Qt.UserRole)

    def _keep(self):
        """Store what the form says for the unit on show."""
        c = self._code()
        if c is None:
            return
        self.edits[c].update(name=self.name_edit.text().strip() or c, pattern=self.pattern_combo.currentText(),
                             visible=self.visible_chk.isChecked(), opacity=self.opacity_slider.value() / 100.0)
        self.list.item(self._row).setText(f"{self.edits[c]['name']} ({c})")

    def _show(self, row: int):
        self._keep()
        self._row = None
        if row < 0:
            return
        c = self.list.item(row).data(Qt.UserRole)
        d = self.edits[c]
        self.code_lbl.setText(c)
        self.name_edit.setText(d["name"])
        if self.pattern_combo.findText(d["pattern"]) < 0:
            self.pattern_combo.addItem(d["pattern"])
        self.pattern_combo.setCurrentText(d["pattern"])
        self.visible_chk.setChecked(bool(d["visible"]))
        self.opacity_slider.setValue(round(d["opacity"] * 100))
        v = self.volumes.get(c)
        self.vol_lbl.setText(f"{v:,.2f} million m3" if v is not None else "no model built")
        self._row = row
        self._paint()

    def _paint(self):
        from ..patterns import LithType

        c = self._code()
        if c is None:
            return
        d = self.edits[c]
        ink = "#1B1F26" if QColor(d["color"]).lightnessF() > 0.55 else "#FFFFFF"
        self.color_btn.setText(d["color"].upper())
        self.color_btn.setStyleSheet(f"background: {d['color']}; color: {ink};")
        self.preview.setPixmap(pattern_preview(LithType(c, d["name"], d["color"], d["pattern"]), 220, 60))
        self.list.item(self._row).setIcon(self._swatch(d["color"]))

    def _pattern(self, text):
        if self._code() is not None:
            self.edits[self._code()]["pattern"] = text
            self._paint()

    def _pick_color(self):
        c = self._code()
        if c is None:
            return
        col = QColorDialog.getColor(QColor(self.edits[c]["color"]), self, "Colour of the unit")
        if col.isValid():
            self.edits[c]["color"] = col.name()
            self._paint()

    def _ok(self):
        self.applied.emit(self.rows())
        self.accept()

    def rows(self) -> dict:
        """{code: {name, color, pattern, visible, opacity}}"""
        self._keep()
        return {c: dict(d) for c, d in self.edits.items()}
