"""The Start page: the project used last, the recent projects and the panel beside them."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QRectF, QSettings, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QImage, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..paths import app_data_dir
from . import theme
from .shell import line

ART = Path(__file__).resolve().parent / "art"
KEEP = 40


# -- the list of recent projects ---------------------------------------------------------------------

def _store() -> Path:
    return app_data_dir() / "recent.json"


def _read() -> list[dict]:
    try:
        rows = json.loads(_store().read_text(encoding="utf-8"))
        rows = [r for r in rows if isinstance(r, dict) and r.get("path")]
    except (OSError, ValueError, TypeError):
        old = QSettings("LithoLog", "Studio").value("recent", [])       # the list of version 6
        rows = [{"path": p} for p in ([old] if isinstance(old, str) else list(old or []))]
    return rows


def _write(rows):
    try:
        _store().write_text(json.dumps(rows[:KEEP], ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def recent() -> list[dict]:
    """Projects that still exist, the last one first."""
    return [r for r in _read() if Path(r["path"]).exists()]


def remember(path, opened: bool = True, **facts):
    """Put a file at the head of the list, or with ``opened=False`` only add to what is known about it."""
    path = str(Path(path).resolve())
    rows = _read()
    row = next((r for r in rows if r["path"] == path), None)
    if row is None and not opened:
        return
    row = {**(row or {"path": path}), **facts}
    if opened:
        row["opened"] = datetime.now().isoformat(timespec="seconds")
        rows = [row] + [r for r in rows if r["path"] != path]
    else:
        rows = [row if r["path"] == path else r for r in rows]
    _write(rows)


def forget(path):
    _write([r for r in _read() if r["path"] != path])


def thumbnail_path(path) -> Path:
    import hashlib

    folder = app_data_dir() / "previews"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / (hashlib.sha1(str(Path(path).resolve()).encode()).hexdigest()[:20] + ".png")


def _name(row) -> str:
    return row.get("name") or Path(row["path"]).stem.replace("_", " ")


def when(text) -> str:
    """Today, Yesterday, or the date."""
    try:
        d = datetime.fromisoformat(text).date()
    except (TypeError, ValueError):
        return ""
    ago = (date.today() - d).days
    return "Today" if ago == 0 else "Yesterday" if ago == 1 else f"{d.day} {d:%b %Y}"


def count(n, one, many=None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def facts(row) -> str:
    out = [count(row["boreholes"], "borehole")] if row.get("boreholes") else []
    if row.get("samples"):
        out.append(count(row["samples"], "water sample"))
    if row.get("model"):
        out.append(count(row["model"], "unit") + " in the 3D model")
    return "   •   ".join(out)


def strata(size: QSize, colours, ratio=1.0) -> QPixmap:
    """A small drawing of layers in the colours of a project, for projects without a 3D model."""
    import math

    w, h = size.width(), size.height()
    pm = QPixmap(round(w * ratio), round(h * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(QColor(theme.NAVY))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    n = len(colours)
    for k, c in enumerate(colours):
        path = QPainterPath()
        top = h * (0.14 + 0.86 * k / n)
        path.moveTo(0, h)
        for i in range(0, w + 3, 3):
            path.lineTo(i, top + h * 0.07 * math.sin(i / w * 5 + k * 0.7) + h * 0.03 * math.sin(i / w * 13 + k))
        path.lineTo(w + 3, h)
        p.setBrush(QColor(c))
        p.drawPath(path)
    p.end()
    return pm


# -- the panel on the left ---------------------------------------------------------------------------

class HomePanel(QWidget):
    """Places of the workspace, the actions used most and the help."""

    place_chosen = Signal(str)
    PLACES = (("start", "mdi6.home-outline", "Start"), ("recent", "mdi6.clock-outline", "Recent projects"),
              ("pinned", "mdi6.pin-outline", "Pinned"))

    def __init__(self, actions, help_actions, parent=None):
        """``actions``, ``help_actions``: (icon, text, shortcut, function)."""
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 18, 14, 14)
        v.setSpacing(3)
        self._icons, self.places, group = [], {}, QButtonGroup(self)
        v.addWidget(self._over("WORKSPACE"))
        v.addSpacing(6)
        for key, icon, text in self.PLACES:
            b = self.places[key] = self._item(icon, text, "", lambda k=key: self.place_chosen.emit(k))
            b.setCheckable(True)
            group.addButton(b)
            v.addWidget(b)
        v.addSpacing(12)
        v.addWidget(line())
        v.addSpacing(12)
        v.addWidget(self._over("QUICK ACTIONS"))
        v.addSpacing(6)
        for a in actions:
            v.addWidget(self._item(*a))
        v.addStretch(1)
        v.addWidget(line())
        v.addSpacing(6)
        for a in help_actions:
            v.addWidget(self._item(*a))
        self.places["start"].setChecked(True)
        self.apply_theme()

    @staticmethod
    def _over(text):
        a = QLabel(text)
        a.setObjectName("Overline")
        return a

    def _item(self, icon, text, keys, call):
        b = QPushButton("  " + text)
        b.setObjectName("SideItem")
        b.setIconSize(QSize(19, 19))
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False: call())
        if keys:
            h = QHBoxLayout(b)
            h.setContentsMargins(0, 0, 10, 0)
            h.addStretch(1)
            k = QLabel(keys)
            k.setObjectName("Shortcut")
            k.setAttribute(Qt.WA_TransparentForMouseEvents)
            h.addWidget(k)
        self._icons.append((b, icon))
        return b

    def apply_theme(self):
        for b, icon in self._icons:
            b.setIcon(theme.icon(icon))


# -- the page ------------------------------------------------------------------------------------------

class Hero(QWidget):
    """The large picture with the project to go on with."""

    def __init__(self, call, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(230)
        self.setMaximumHeight(330)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.back, self.block = QImage(str(ART / "start_back.png")), QImage(str(ART / "start_block.png"))
        self.preview = None
        h = QHBoxLayout(self)
        h.setContentsMargins(34, 26, 34, 26)
        v = QVBoxLayout()
        v.setSpacing(8)
        h.addLayout(v, 0)
        h.addStretch(1)
        bar = QFrame()
        bar.setFixedSize(46, 4)
        bar.setStyleSheet(f"background: {theme.ORANGE}; border-radius: 2px;")
        self.over, self.name, self.facts = QLabel(), QLabel(), QLabel()
        for w, n in ((self.over, "HeroOver"), (self.name, "HeroName"), (self.facts, "HeroFacts")):
            w.setObjectName(n)
        self.name.setWordWrap(True)
        self.facts.setWordWrap(True)
        self.button = QPushButton()
        self.button.setObjectName("HeroButton")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.setIcon(theme.icon("mdi6.folder-open-outline", color=theme.NAVY))
        self.button.setIconSize(QSize(20, 20))
        self.button.clicked.connect(lambda _=False: call())
        v.addStretch(1)
        v.addWidget(bar)
        v.addSpacing(6)
        v.addWidget(self.over)
        v.addWidget(self.name)
        v.addWidget(self.facts)
        v.addSpacing(12)
        v.addWidget(self.button, 0, Qt.AlignLeft)
        v.addStretch(1)

    def sizeHint(self):
        return QSize(800, 290)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = max(230, int(self.width() * 0.36))
        self.name.setFixedWidth(w)
        self.facts.setFixedWidth(w)

    def show_project(self, over, name, text, button, preview=None):
        self.over.setText(over)
        self.name.setText(name)
        self.facts.setText(text)
        self.facts.setVisible(bool(text))
        self.button.setText(f"  {button}   →")
        self.preview = QImage(str(preview)) if preview and Path(preview).exists() else None
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 10, 10)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor(theme.NAVY))
        w, h = self.width(), self.height()
        if not self.back.isNull():
            k = max(w / self.back.width(), h / self.back.height())
            p.drawImage(QRectF(-4, -4, self.back.width() * k + 8, self.back.height() * k + 8), self.back)
        img = self.preview if self.preview is not None and not self.preview.isNull() else self.block
        if not img.isNull():
            left = w * 0.36 + 60
            k = min((w - left - 18) / img.width(), (h - 16) / img.height())
            iw, ih = img.width() * k, img.height() * k
            fade = QLinearGradient(left - 40, 0, left + 60, 0)
            fade.setColorAt(0, QColor(3, 22, 43, 0))
            fade.setColorAt(1, QColor(3, 22, 43, 150))
            p.fillRect(QRectF(left - 40, 0, w - left + 40, h), fade)
            ratio = self.devicePixelRatioF()
            small = img.scaled(round(iw * ratio), round(ih * ratio), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            p.drawImage(QRectF(left + (w - left - 18 - iw) / 2, (h - ih) / 2, iw, ih), small)
        p.end()


class _Row(QFrame):
    opened = Signal(str)
    changed = Signal()
    THUMB = QSize(96, 36)

    def __init__(self, row, parent=None):
        super().__init__(parent)
        self.row = row
        self.setObjectName("RecentRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setFixedHeight(54)
        self.setToolTip(row["path"])
        self.setAccessibleName(_name(row))
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 0, 8, 0)
        h.setSpacing(14)
        pic = QLabel()
        pic.setFixedSize(self.THUMB)
        pic.setPixmap(self._picture())
        h.addWidget(pic)
        a = QLabel(_name(row))
        a.setObjectName("RecentName")
        h.addWidget(a, 1)
        n = row.get("boreholes")
        for text, w in ((f"{n:,}" if n else "", 100), (when(row.get("opened")), 120)):
            c = QLabel(text)
            c.setFixedWidth(w)
            h.addWidget(c)
        on = bool(row.get("pinned"))
        pin = self._icon("mdi6.pin" if on else "mdi6.pin-outline", theme.ORANGE if on else theme.TEXT_DIM,
                         "Unpin" if on else "Pin to the top of the list")
        pin.clicked.connect(self._pin)
        more = self._icon("mdi6.dots-horizontal", theme.TEXT, "More")
        menu = QMenu(more)
        menu.addAction(theme.icon("mdi6.folder-open-outline"), "Open", lambda: self.opened.emit(row["path"]))
        menu.addAction(theme.icon("mdi6.folder-search-outline"), "Show in folder",
                       lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(row["path"]).parent))))
        menu.addAction(theme.icon("mdi6.playlist-remove"), "Remove from this list", self._forget)
        more.setMenu(menu)
        more.setPopupMode(QToolButton.InstantPopup)
        h.addWidget(pin)
        h.addWidget(more)

    @staticmethod
    def _icon(name, colour, tip):
        b = QToolButton()
        b.setObjectName("RowIcon")
        b.setIcon(theme.icon(name, color=colour))
        b.setIconSize(QSize(19, 19))
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.setFixedWidth(34)
        return b

    def _picture(self) -> QPixmap:
        s, ratio = self.THUMB, self.devicePixelRatioF()
        out = QPixmap(round(s.width() * ratio), round(s.height() * ratio))
        out.setDevicePixelRatio(ratio)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, s.width(), s.height()), 5, 5)
        p.setClipPath(path)
        img = QImage(str(thumbnail_path(self.row["path"])))
        if img.isNull():
            p.drawPixmap(0, 0, strata(s, self.row.get("colours") or ["#CB6A43", "#E9B06A", "#F3EAD2", "#82B9B2", "#5B6070"], ratio))
        else:
            p.fillRect(QRectF(0, 0, s.width(), s.height()), QColor(theme.NAVY))
            wide = img.scaled(round(s.width() * 1.12 * ratio), 4000, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            iw, ih = wide.width() / ratio, wide.height() / ratio
            p.drawImage(QRectF((s.width() - iw) / 2, (s.height() - ih) / 2, iw, ih), wide)
        p.end()
        return out

    def _pin(self, *_):
        remember(self.row["path"], opened=False, pinned=not self.row.get("pinned"))
        self.changed.emit()

    def _forget(self):
        forget(self.row["path"])
        self.changed.emit()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.opened.emit(self.row["path"])

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.opened.emit(self.row["path"])
        else:
            super().keyPressEvent(e)


class StartPage(QScrollArea):
    open_recent = Signal(str)
    tutorial = Signal()
    go_on = Signal()                  # back to the project that is open

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StartPage")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner.setObjectName("StartInner")
        self.setWidget(inner)
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(14)
        self.place, self.current = "start", None
        self.hero = Hero(self._go)
        v.addWidget(self.hero, 3)

        top = QHBoxLayout()
        self.title = QLabel("Recent projects")
        self.title.setObjectName("StartTitle")
        self.find = QLineEdit()
        self.find.setPlaceholderText("Search projects")
        self.find.setClearButtonEnabled(True)
        self.find.setFixedWidth(260)
        self._find_icon = self.find.addAction(theme.icon("mdi6.magnify"), QLineEdit.LeadingPosition)
        self.find.textChanged.connect(lambda _: self._fill())
        top.addWidget(self.title)
        top.addStretch(1)
        top.addWidget(self.find)
        v.addLayout(top)

        self.table = QWidget()
        t = QVBoxLayout(self.table)
        t.setContentsMargins(0, 0, 0, 0)
        t.setSpacing(0)
        head = QWidget()
        head.setObjectName("TableHead")
        head.setAttribute(Qt.WA_StyledBackground)
        head.setFixedHeight(32)
        h = QHBoxLayout(head)
        h.setContentsMargins(12, 0, 8, 0)
        h.setSpacing(14)
        h.addWidget(QLabel("Project"), 1)
        for text, w in (("Boreholes", 100), ("Last opened", 120), ("", 34), ("", 34)):
            c = QLabel(text)
            c.setFixedWidth(w)
            h.addWidget(c)
        t.addWidget(head)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        t.addLayout(self.rows)
        v.addWidget(self.table)
        self.nothing = QLabel()
        self.nothing.setObjectName("Dim")
        v.addWidget(self.nothing)
        v.addStretch(1)
        self.refresh()

    def show_place(self, place):
        self.place = place
        self.refresh()

    def set_current(self, row):
        """The project that is open now, or None."""
        self.current = row
        self.refresh()

    def _go(self):
        if self.current is not None:
            self.go_on.emit()
        elif self._first:
            self.open_recent.emit(self._first["path"])
        else:
            self.tutorial.emit()

    def apply_theme(self):
        self._find_icon.setIcon(theme.icon("mdi6.magnify"))
        self.refresh()

    def refresh(self):
        every = recent()
        self._first = every[0] if every else None
        row = self.current or self._first
        if row is None:
            self.hero.show_project("WELCOME", "From boreholes to 3D geology",
                                   "Try every tool on the tutorial project, a synthetic site of 16 boreholes.", "Open the tutorial")
        else:
            self.hero.show_project("OPEN PROJECT" if self.current else "RESUME PROJECT", _name(row), facts(row),
                                   "Continue" if self.current else "Open project", thumbnail_path(row["path"]))
        self.hero.setVisible(self.place == "start")
        self.title.setText("Pinned projects" if self.place == "pinned" else "Recent projects")
        self._fill()

    def _fill(self):
        while self.rows.count():
            old = self.rows.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        every = recent()
        words = self.find.text().lower().split()
        rows = [r for r in every if (self.place != "pinned" or r.get("pinned"))
                and all(w in f"{_name(r)} {r['path']}".lower() for w in words)]
        if self.place != "pinned":
            rows.sort(key=lambda r: not r.get("pinned"))             # pinned first, otherwise the order of use
        if self.place == "start":
            rows = rows[:6]
        for r in rows:
            w = _Row(r)
            w.opened.connect(self.open_recent)
            w.changed.connect(self.refresh)
            self.rows.addWidget(w)
        self.table.setVisible(bool(rows))
        self.find.setVisible(bool(every))
        self.title.setVisible(bool(every) or self.place != "start")
        self.nothing.setVisible(not rows and (bool(every) or self.place != "start"))
        self.nothing.setText("No project matches the search." if words else
                             "Nothing is pinned yet. Press the pin beside a project to keep it here." if self.place == "pinned" else
                             "Projects and borehole files that you open will be listed here.")
