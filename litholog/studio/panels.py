"""Parts of the side panels: headings that fold, switches, rows of settings, and the panels of the Boreholes page."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStyle,
    QStyledItemDelegate,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

import numpy as np

from . import theme


class Switch(QCheckBox):
    """An on-off switch."""

    def __init__(self, text="", on=False, parent=None):
        super().__init__(text, parent)
        self.setChecked(on)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(super().sizeHint().width() + 30, 28)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h, on = 36, 20, self.isChecked()
        x, y = self.width() - w - 1, (self.height() - h) / 2
        ok = self.isEnabled()
        p.setPen(QColor(theme.TEXT if ok else theme.TEXT_DIM))
        p.drawText(QRect(0, 0, x - 6, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.ACCENT if on and ok else theme.BORDER if not ok else "#8A98A8"))
        p.drawRoundedRect(QRectF(x, y, w, h), h / 2, h / 2)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(x + (w - h + 3 if on else 3), y + 3, h - 6, h - 6))
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QColor(theme.ACCENT))
            p.drawRoundedRect(QRectF(x - 1.5, y - 1.5, w + 3, h + 3), h / 2 + 1, h / 2 + 1)
        p.end()


class Section(QWidget):
    """A heading with its settings below it; a click on the heading folds them away."""

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setObjectName("Section")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.head = QToolButton()
        self.head.setObjectName("SectionHead")
        self.head.setText(title)
        self.head.setCheckable(True)
        self.head.setChecked(True)
        self.head.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.head.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.head.setIconSize(QSize(16, 16))
        self.head.setCursor(Qt.PointingHandCursor)
        self.body = QWidget()
        self.body.setObjectName("SectionBody")
        self.rows = QVBoxLayout(self.body)
        self.rows.setContentsMargins(6, 0, 2, 6)
        self.rows.setSpacing(7)
        self.head.toggled.connect(self._fold)
        v.addWidget(self.head)
        v.addWidget(self.body)
        self.apply_theme()

    def _fold(self, on):
        self.body.setVisible(on)
        self.apply_theme()

    def apply_theme(self):
        self.head.setIcon(theme.icon("mdi6.chevron-down" if self.head.isChecked() else "mdi6.chevron-right"))

    def add(self, widget, label=None, tip=None):
        """A setting, with its name at the left when ``label`` is given."""
        if tip:
            widget.setToolTip(tip)
        if label is None:
            self.rows.addWidget(widget)
            return widget
        h = QHBoxLayout()
        h.setSpacing(8)
        a = QLabel(label)
        a.setWordWrap(True)
        a.setBuddy(widget)
        widget.setAccessibleName(label)
        h.addWidget(a, 9)
        h.addWidget(widget, 13)
        self.rows.addLayout(h)
        return widget

    def clear(self):
        while self.rows.count():
            it = self.rows.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()


class SettingsPanel(QScrollArea):
    """A titled panel of sections."""

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("SideInner")
        self.setWidget(inner)
        self.v = QVBoxLayout(inner)
        self.v.setContentsMargins(12, 14, 12, 12)
        self.v.setSpacing(8)
        a = QLabel(title)
        a.setObjectName("PanelTitle")
        self.v.addWidget(a)
        self.v.addStretch(1)
        self.sections = []

    def section(self, title) -> Section:
        s = Section(title)
        self.sections.append(s)
        self.v.insertWidget(self.v.count() - 1, s)
        return s

    def apply_theme(self):
        for s in self.sections:
            s.apply_theme()


def choices(pairs, call=None) -> QComboBox:
    """A drop-down list of (text, value)."""
    b = QComboBox()
    for text, value in pairs:
        b.addItem(text, value)
    b.setMinimumWidth(60)
    b.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    if call:
        b.currentIndexChanged.connect(lambda _: call())
    return b


def pick(box: QComboBox, value):
    k = box.findData(value)
    if k >= 0:
        box.setCurrentIndex(k)


# -- lists -------------------------------------------------------------------------------------------

class _TwoSides(QStyledItemDelegate):
    """A line with a second text at its right end."""

    def paint(self, p, opt, index):
        super().paint(p, opt, index)
        text = index.data(Qt.UserRole + 1)
        if text:
            p.save()
            on = bool(opt.state & QStyle.State_Selected)
            f = QFont(opt.font)
            f.setBold(on)
            p.setFont(f)
            p.setPen(QColor(theme.TEXT if on else theme.TEXT_DIM))
            p.drawText(opt.rect.adjusted(0, 0, -10, 0), Qt.AlignRight | Qt.AlignVCenter, text)
            p.restore()

    def sizeHint(self, opt, index):
        return QSize(super().sizeHint(opt, index).width(), 31)


class BoreholeList(QWidget):
    """The boreholes with their depths, a search, and the way back to the workbook they came from."""

    chosen = Signal(str)
    edit = Signal()
    reload = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 14, 8, 8)
        v.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.mark = QLabel()
        self.title = QLabel("No project open")
        self.title.setObjectName("PanelTitle")
        self.title.setWordWrap(True)
        top.addWidget(self.mark, 0, Qt.AlignTop)
        top.addWidget(self.title, 1)
        v.addLayout(top)
        row = QHBoxLayout()
        row.setSpacing(2)
        self.count = QLabel("Boreholes")
        self.count.setObjectName("ListHead")
        row.addWidget(self.count, 1)
        self.buttons = {}
        for key, icon, tip, sig in (("edit", "mdi6.table-edit", "Open the data file to add or correct boreholes", self.edit),
                                    ("reload", "mdi6.refresh", "Read the data file again", self.reload)):
            b = self.buttons[key] = QToolButton()
            b.setObjectName("RowIcon")
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setProperty("icon_name", icon)
            b.clicked.connect(lambda _=False, s=sig: s.emit())
            row.addWidget(b)
        v.addLayout(row)
        self.find = QLineEdit()
        self.find.setPlaceholderText("Search boreholes")
        self.find.setClearButtonEnabled(True)
        self._glass = self.find.addAction(theme.icon("mdi6.magnify"), QLineEdit.LeadingPosition)
        self.find.textChanged.connect(self._filter)
        v.addWidget(self.find)
        self.list = QListWidget()
        self.list.setItemDelegate(_TwoSides(self.list))
        self.list.setIconSize(QSize(17, 17))
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.currentItemChanged.connect(self._moved)
        v.addWidget(self.list, 1)
        self.apply_theme()

    def set_project(self, project):
        now = self.current()
        self.title.setText((project.name or "Project") if project is not None else "No project open")
        n = len(project.ids) if project is not None else 0
        self.count.setText(f"Boreholes ({n})" if n else "Boreholes")
        for b in self.buttons.values():
            b.setEnabled(project is not None)
        self.list.blockSignals(True)
        self.list.clear()
        for bh in project or []:
            it = QListWidgetItem(self._icon, str(bh.id))
            it.setData(Qt.UserRole, bh.id)
            it.setData(Qt.UserRole + 1, f"{bh.depth:,.1f} m" if bh.depth else "")
            it.setToolTip(f"{bh.id}: {bh.depth:g} m deep")
            self.list.addItem(it)
        self.list.blockSignals(False)
        self.select(now)
        self._filter(self.find.text())

    def current(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def select(self, bid):
        """Mark a borehole without drawing it."""
        self.list.blockSignals(True)
        for k in range(self.list.count()):
            if self.list.item(k).data(Qt.UserRole) == bid:
                self.list.setCurrentRow(k)
                self.list.scrollToItem(self.list.item(k))
        self.list.blockSignals(False)

    def _moved(self, it, _old):
        if it is not None:
            self.chosen.emit(it.data(Qt.UserRole))

    def _filter(self, text):
        words = text.lower().split()
        for k in range(self.list.count()):
            it = self.list.item(k)
            it.setHidden(not all(w in it.text().lower() for w in words))

    def apply_theme(self):
        self._icon = theme.icon("mdi6.map-marker-outline", color=theme.TEXT_DIM)
        self.mark.setPixmap(theme.icon("mdi6.folder-outline").pixmap(QSize(22, 22)))
        self._glass.setIcon(theme.icon("mdi6.magnify", color=theme.TEXT_DIM))
        for b in self.buttons.values():
            b.setIcon(theme.icon(b.property("icon_name")))
        for k in range(self.list.count()):
            self.list.item(k).setIcon(self._icon)


class LogSettings(SettingsPanel):
    """How strip logs are drawn. ``style`` gives the choices to the log; every change redraws it."""

    changed = Signal()
    SCALES = [("Fit the page", None)] + [(f"1:{n:,}", n) for n in (50, 100, 200, 250, 500, 1000, 2000)]

    def __init__(self, parent=None):
        super().__init__("Log settings", parent)
        self.hidden, self.shown = set(), set()        # tracks the user has switched off, and curves switched on
        self._quiet, self._extra = False, set()
        s = self.section("Layout")
        self.scale = s.add(choices(self.SCALES, self._tell), "Scale", "Vertical scale of the printed page")
        self.unit = s.add(choices([("Metres", "m"), ("Feet", "ft")], self._tell), "Depth unit")
        from ..striplog import PAPER

        self.page = s.add(choices([("A4 portrait", "A4"), ("A4 landscape", "A4 landscape"), ("A3 portrait", "A3"),
                                   ("A3 landscape", "A3 landscape")], self._tell), "Page")
        assert all(self.page.itemData(k) in PAPER for k in range(self.page.count()))
        self.tracks = self.section("Visible tracks")
        s = self.section("Display")
        self.switches = {}
        for key, text in (("patterns", "Rock patterns"), ("grid", "Depth grid"), ("water", "Water level"), ("legend", "Legend")):
            b = self.switches[key] = s.add(Switch(text, True))
            b.toggled.connect(lambda _: self._tell())
        self.reset = QPushButton("Reset to standard")
        self.reset.clicked.connect(lambda _=False: self.apply({}))
        s.add(self.reset)

    def _tell(self):
        if not self._quiet:
            self.changed.emit()

    def show_borehole(self, bh):
        """The tracks this borehole has data for."""
        from ..striplog import tracks

        self.tracks.clear()
        curves = 0
        self._extra = set()               # only three curves are drawn unless more are asked for
        for key, name in tracks(bh).items():
            curves += key.startswith("curve:")
            if curves > 3 and key.startswith("curve:") and key not in self.shown:
                self._extra.add(key)
            c = QCheckBox(name)
            c.setChecked(key not in self.hidden | self._extra)
            c.toggled.connect(lambda on, k=key: self._track(k, on))
            self.tracks.add(c)

    def _track(self, key, on):
        self.hidden.discard(key) if on else self.hidden.add(key)
        self.shown.add(key) if on else self.shown.discard(key)
        self._tell()

    def style(self, project_name=""):
        from ..striplog import Style

        return Style(project_name=project_name, hide=tuple(sorted(self.hidden | self._extra)), max_curves=12, unit=self.unit.currentData(),
                     scale=self.scale.currentData(), **{k: b.isChecked() for k, b in self.switches.items()}
                     ).on_page(self.page.currentData())

    def values(self) -> dict:
        return {"scale": self.scale.currentData(), "unit": self.unit.currentData(), "page": self.page.currentData(),
                "hide": sorted(self.hidden), "show": sorted(self.shown), **{k: b.isChecked() for k, b in self.switches.items()}}

    def apply(self, v: dict):
        """Take saved choices; what is missing goes back to the standard."""
        before, self._quiet = self.values(), True
        pick(self.scale, v.get("scale"))
        pick(self.unit, v.get("unit", "m"))
        pick(self.page, v.get("page", "A4"))
        self.hidden, self.shown = set(v.get("hide", ())), set(v.get("show", ()))
        for k, b in self.switches.items():
            b.setChecked(bool(v.get(k, True)))
        self._quiet = False
        if self.values() != before:
            self.changed.emit()


# -- sections ------------------------------------------------------------------------------------------

def relief(z, x0, x1, y0, y1, light=True) -> QImage:
    """A picture of the ground: tints by height, shading and contour lines. ``z`` runs south to north."""
    from scipy.ndimage import distance_transform_edt, gaussian_filter, zoom

    z = np.asarray(z, float)
    ok = np.isfinite(z)
    if not ok.any():
        return QImage()
    z = np.where(ok, z, z[tuple(distance_transform_edt(~ok, return_distances=False, return_indices=True))])
    k = max(1.0, 260 / max(z.shape))
    big = gaussian_filter(zoom(z, k, order=1), 1.2)
    lo, hi = float(big.min()), float(big.max())
    t = (big - lo) / max(hi - lo, 1e-9)
    stops = np.array([[202, 224, 196], [222, 232, 196], [240, 232, 200], [228, 210, 176], [206, 184, 156]], float)
    at = np.linspace(0, 1, len(stops))
    rgb = np.stack([np.interp(t, at, stops[:, c]) for c in range(3)], axis=-1)
    gy, gx = np.gradient(big, max(y1 - y0, 1e-9) / big.shape[0], max(x1 - x0, 1e-9) / big.shape[1])
    steep = max(float(np.percentile(np.hypot(gx, gy), 95)), 1e-9)
    rgb *= (1 + 0.16 * np.clip((gx - gy) / steep, -1, 1))[..., None]
    from ..maps import nice_levels

    step = np.diff(nice_levels(lo, hi)[:2])[0] / 2 if hi - lo > 1e-6 else 1.0
    f = big / step
    near = np.abs(f - np.round(f)) / np.maximum(np.hypot(*np.gradient(f)), 1e-4)
    rgb = rgb * (1 - 0.22 * np.clip(1.1 - near, 0, 1))[..., None]
    a = np.clip(rgb if light else rgb * 0.72, 0, 255).astype(np.uint8)[::-1].copy()
    return QImage(a.data, a.shape[1], a.shape[0], 3 * a.shape[1], QImage.Format_RGB888).copy()


class PlanView(QWidget):
    """The boreholes and section lines from above. A line can be drawn on it by dragging."""

    line_drawn = Signal(object)          # [(x, y), (x, y)]
    picked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(214)
        self.setMouseTracking(True)
        self.setAccessibleName("Plan of the boreholes and section lines")
        self.holes, self.lines, self.now, self.outline = [], [], -1, []
        self.image, self.box = None, None
        self.drawing, self._drag = False, None

    def set_data(self, holes, outline=(), image=None, box=None):
        """``holes``: [(id, x, y)]; ``image`` covers ``box`` (x0, x1, y0, y1)."""
        self.holes, self.outline, self.image, self.box = list(holes), list(outline), image, box
        self.update()

    def set_lines(self, lines, now):
        """``lines``: [(name, vertices, [ids on it])]."""
        self.lines, self.now = lines, now
        self.update()

    def set_drawing(self, on):
        self.drawing, self._drag = bool(on), None
        self.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
        self.update()

    def _frame(self):
        """Scale and origin: the boreholes fill the picture."""
        xs, ys = [h[1] for h in self.holes], [h[2] for h in self.holes]
        for _, v, _ in self.lines:
            xs += [p[0] for p in v]
            ys += [p[1] for p in v]
        if not xs:
            return None
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        k = min((self.width() - 76) / max(max(xs) - min(xs), 1e-9), (self.height() - 64) / max(max(ys) - min(ys), 1e-9))
        return k, cx, cy

    def _to(self, x, y):
        k, cx, cy = self._at
        return QPointF(self.width() / 2 + (x - cx) * k, self.height() / 2 - (y - cy) * k)

    def _from(self, pos):
        k, cx, cy = self._at
        return (cx + (pos.x() - self.width() / 2) / k, cy - (pos.y() - self.height() / 2) / k)

    def _tag(self, p, at, text):
        f = QFont(self.font())
        f.setPointSizeF(8.5)
        f.setBold(True)
        p.setFont(f)
        w = p.fontMetrics().horizontalAdvance(text) + 8
        r = QRectF(at.x() - w / 2, at.y() - 9, w, 17)
        r.moveLeft(min(max(r.left(), 2), self.width() - w - 2))
        r.moveTop(min(max(r.top(), 2), self.height() - 19))
        p.setPen(QColor("#33475B"))
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(r, 2, 2)
        p.setPen(QColor("#0B1B2B"))
        p.drawText(r, Qt.AlignCenter, text)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 5, 5)
        p.setClipPath(clip)
        p.fillRect(self.rect(), QColor("#E9EFE4"))
        self._at = self._frame()
        if self._at is None:
            p.end()
            return
        if self.image is not None and not self.image.isNull():
            x0, x1, y0, y1 = self.box
            p.drawImage(QRectF(self._to(x0, y1), self._to(x1, y0)), self.image)
        if len(self.outline):
            p.setPen(QPen(QColor("#8B0000"), 1.2, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            for ring in self.outline:
                p.drawPolygon(QPolygonF([self._to(*q) for q in ring]))
        self._scale(p)
        for k, (_, v, _) in enumerate(self.lines):
            if k != self.now:
                p.setPen(QPen(QColor("#5B6B7C"), 1.4))
                p.drawPolyline(QPolygonF([self._to(*q) for q in v]))
        on = set(self.lines[self.now][2]) if 0 <= self.now < len(self.lines) else set()
        for bid, x, y in self.holes:
            if bid not in on:
                p.setPen(QPen(QColor("#33475B"), 1.3))
                p.setBrush(QColor("#FFFFFF"))
                p.drawEllipse(self._to(x, y), 3.2, 3.2)
        if on:
            name, v, _ = self.lines[self.now]
            path = QPolygonF([self._to(*q) for q in v])
            p.setPen(QPen(QColor("#FFFFFF"), 5))
            p.drawPolyline(path)
            p.setPen(QPen(QColor(theme.ORANGE), 2.8))
            p.drawPolyline(path)
            p.setPen(QPen(QColor("#FFFFFF"), 1.2))
            p.setBrush(QColor("#E07B00"))
            for bid, x, y in self.holes:
                if bid in on:
                    p.drawEllipse(self._to(x, y), 4.6, 4.6)
            a, dash, b = name.partition("-")
            d = path[len(v) - 1] - path[0]
            n = max((d.x() ** 2 + d.y() ** 2) ** 0.5, 1)
            off = QPointF(d.x() / n * 16, d.y() / n * 16)
            self._tag(p, path[0] - off, a.strip() or "A")
            self._tag(p, path[len(v) - 1] + off, b.strip() if dash else "A'")
        if self._drag:
            p.setPen(QPen(QColor("#C2410C"), 2.2, Qt.DashLine))
            p.drawLine(self._to(*self._drag[0]), self._to(*self._drag[1]))
        p.end()

    def _scale(self, p):
        """Scale bar and north arrow."""
        k = self._at[0]
        raw = 0.34 * self.width() / k
        mag = 10 ** np.floor(np.log10(raw))
        length = max(m for m in (1, 2, 5) if m * mag <= raw) * mag
        w, x1, y = length * k, self.width() - 10, self.height() - 7
        box = QRectF(x1 - w - 10, y - 17, w + 18, 25)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 225))
        p.drawRoundedRect(box, 3, 3)
        p.setPen(QPen(QColor("#0B1B2B"), 1.6))
        p.drawPolyline(QPolygonF([QPointF(x1 - w, y - 4), QPointF(x1 - w, y), QPointF(x1, y), QPointF(x1, y - 4)]))
        f = QFont(self.font())
        f.setPointSizeF(7.5)
        p.setFont(f)
        p.drawText(QRectF(x1 - w - 10, y - 17, w + 18, 13), Qt.AlignCenter, f"{length / 1000:g} km" if length >= 1000 else f"{length:g} m")
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 225))
        p.drawRoundedRect(QRectF(5, 5, 20, 33), 3, 3)
        p.setBrush(QColor("#0B1B2B"))
        p.drawPolygon(QPolygonF([QPointF(15, 19), QPointF(19.5, 33), QPointF(15, 30), QPointF(10.5, 33)]))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#0B1B2B"))
        p.drawText(QRectF(5, 6, 20, 12), Qt.AlignCenter, "N")

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or self._frame() is None:
            return
        self._at = self._frame()
        if self.drawing:
            q = self._from(e.position())
            self._drag = [q, q]
            return
        best = min(((self._far(e.position(), v), k) for k, (_, v, _) in enumerate(self.lines)), default=(99, 0))
        if best[0] < 9:
            self.picked.emit(best[1])

    def _far(self, pos, v):
        """Pixels from a point to a line."""
        q, out = np.array([pos.x(), pos.y()]), 1e9
        pts = [np.array([a.x(), a.y()]) for a in (self._to(*w) for w in v)]
        for a, b in zip(pts, pts[1:]):
            d = b - a
            t = np.clip(np.dot(q - a, d) / max(np.dot(d, d), 1e-9), 0, 1)
            out = min(out, float(np.hypot(*(q - a - t * d))))
        return out

    def mouseMoveEvent(self, e):
        if self._drag:
            self._drag[1] = self._from(e.position())
            self.update()
        elif self.holes and self._frame():
            self._at = self._frame()
            near = min(self.holes, key=lambda h: (self._to(h[1], h[2]) - e.position()).manhattanLength())
            self.setToolTip(str(near[0]) if (self._to(near[1], near[2]) - e.position()).manhattanLength() < 9 else "")

    def mouseReleaseEvent(self, e):
        if self._drag:
            line, self._drag = self._drag, None
            self.update()
            if (self._to(*line[0]) - self._to(*line[1])).manhattanLength() > 14:
                self.line_drawn.emit([tuple(map(float, q)) for q in line])


class SectionList(QWidget):
    """The sections of the project, the plan with their lines and the boreholes on the present one."""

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
        a = self.group = Section("Sections")
        self.add = QToolButton()
        self.add.setObjectName("RowIcon")
        self.add.setToolTip("New section")
        self.add.setAccessibleName("New section")
        self.add.clicked.connect(lambda _=False: self.new.emit())
        h = QHBoxLayout()
        h.setSpacing(4)
        h.addWidget(a.head, 1)
        h.addWidget(self.add)
        a.layout().insertLayout(0, h)
        self.list = QListWidget()
        self.list.setIconSize(QSize(20, 17))
        self.list.setMaximumHeight(170)
        self.list.currentRowChanged.connect(lambda k: k >= 0 and self.chosen.emit(k))
        self.list.itemDoubleClicked.connect(lambda it: self.rename.emit(self.list.row(it)))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        a.add(self.list)
        v.addWidget(a)
        b = self.group2 = Section("Plan view")
        self.plan = PlanView()
        b.add(self.plan)
        v.addWidget(b)
        c = self.group3 = Section("Boreholes")
        self.on_line = QListWidget()
        self.on_line.setItemDelegate(_TwoSides(self.on_line))
        self.on_line.setIconSize(QSize(17, 17))
        self.on_line.itemDoubleClicked.connect(lambda it: self.hole.emit(it.text()))
        c.add(self.on_line)
        v.addWidget(c, 1)
        v.addStretch(0)
        self.apply_theme()

    def set_project(self, project):
        self.title.setText((project.name or "Project") if project is not None else "No project open")
        self.add.setEnabled(project is not None)

    def show_sections(self, names, now, stations=()):
        """``stations``: [(id, offset from the line)] of the present section."""
        self.group.head.setText(f"Sections ({len(names)})" if names else "Sections")
        self.list.blockSignals(True)
        self.list.clear()
        for n in names:
            self.list.addItem(QListWidgetItem(self._icon, n))
        self.list.setCurrentRow(now)
        self.list.blockSignals(False)
        self.list.setFixedHeight(min(170, max(1, len(names)) * (self.list.sizeHintForRow(0) if names else 28) + 6))
        self.on_line.clear()
        for bid, off in stations:
            it = QListWidgetItem(self._hole, str(bid))
            it.setData(Qt.UserRole + 1, f"{abs(off):,.0f} m off" if abs(off) >= 1 else "")
            self.on_line.addItem(it)

    def _menu(self, pos):
        k = self.list.indexAt(pos).row()
        if k < 0:
            return
        m = QMenu(self)
        m.addAction(theme.icon("mdi6.pencil-outline"), "Rename", lambda: self.rename.emit(k))
        m.addAction(theme.icon("mdi6.trash-can-outline"), "Remove", lambda: self.remove.emit(k))
        m.exec(self.list.viewport().mapToGlobal(pos))

    def apply_theme(self):
        self._icon = theme.icon("mdi6.vector-line", color=theme.TEXT_DIM)
        self._hole = theme.icon("mdi6.map-marker-outline", color=theme.TEXT_DIM)
        self.add.setIcon(theme.icon("mdi6.plus"))
        for s in (self.group, self.group2, self.group3):
            s.apply_theme()
        for w, i in ((self.list, self._icon), (self.on_line, self._hole)):
            for k in range(w.count()):
                w.item(k).setIcon(i)
        self.plan.update()


class SectionSettings(SettingsPanel):
    """How sections are drawn."""

    changed = Signal()
    VES = [("Fit the page", None)] + [(f"{n:g}x", float(n)) for n in (1, 2, 3, 5, 8, 10, 15, 20, 30, 50, 100)]

    def __init__(self, parent=None):
        super().__init__("Section settings", parent)
        from ..section import LAYERS

        self._quiet = False
        s = self.section("Geometry")
        self.source = s.add(choices([("Boreholes", "holes"), ("3D model", "model")], self._tell), "Layers from",
                            "Boreholes: straight contacts between neighbouring holes. 3D model: the model cut along the line.")
        self.datum = s.add(choices([("Mean sea level", "elevation"), ("Ground, as depth", "depth")], self._tell), "Datum")
        self.ve = s.add(choices(self.VES, self._tell), "Vertical exaggeration")
        self.corridor = QDoubleSpinBox()
        self.corridor.setRange(0, 1e6)
        self.corridor.setDecimals(0)
        self.corridor.setSingleStep(50)
        self.corridor.setSuffix(" m")
        self.corridor.setSpecialValueText("Automatic")
        self.corridor.setKeyboardTracking(False)
        self.corridor.valueChanged.connect(lambda _: self._tell())
        s.add(self.corridor, "Corridor width", "Boreholes within half this width on either side are brought onto the line. "
              "Automatic: only the chosen holes, or 5 % of the site for a line drawn on the plan.")
        s = self.section("Layers")
        self.boxes = {}
        for key, text in LAYERS.items():
            b = self.boxes[key] = s.add(QCheckBox(text))
            b.setChecked(True)
            b.toggled.connect(lambda _: self._tell())
        s = self.section("Appearance")
        self.plan = s.add(Switch("Location plan on the page"))
        self.plan.toggled.connect(lambda _: self._tell())
        self.page = s.add(choices([("A3 landscape", "A3"), ("A4 landscape", "A4")], self._tell), "Page")
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(20, 100)
        self.opacity.setValue(100)
        self.opacity.sliderReleased.connect(self._tell)
        s.add(self.opacity, "Opacity")

    def _tell(self):
        if not self._quiet:
            self.changed.emit()

    def values(self) -> dict:
        return {"source": self.source.currentData(), "datum": self.datum.currentData(), "ve": self.ve.currentData(),
                "corridor": self.corridor.value(), "hide": sorted(k for k, b in self.boxes.items() if not b.isChecked()),
                "plan": self.plan.isChecked(), "page": self.page.currentData(), "opacity": self.opacity.value()}

    def apply(self, v: dict):
        before, self._quiet = self.values(), True
        pick(self.source, v.get("source", "holes"))
        pick(self.datum, v.get("datum", "elevation"))
        pick(self.ve, v.get("ve"))
        pick(self.page, v.get("page", "A3"))
        self.corridor.setValue(float(v.get("corridor", 0)))
        for k, b in self.boxes.items():
            b.setChecked(k not in v.get("hide", ()))
        self.plan.setChecked(bool(v.get("plan", False)))
        self.opacity.setValue(int(v.get("opacity", 100)))
        self._quiet = False
        if self.values() != before:
            self.changed.emit()
