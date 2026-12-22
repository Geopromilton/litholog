"""The first page: what can be opened, with the files used last."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from .. import __version__
from . import theme
from .logo import pixmap

KEEP = 6


def recent() -> list[str]:
    got = QSettings("LithoLog", "Studio").value("recent", [])
    got = [got] if isinstance(got, str) else list(got or [])
    return [p for p in got if Path(p).exists()]


def remember(path):
    path = str(Path(path).resolve())
    QSettings("LithoLog", "Studio").setValue("recent", ([path] + [p for p in recent() if p != path])[:KEEP])


class _Card(QPushButton):
    """A large button: icon, title and one line of text."""

    def __init__(self, icon, title, text, call):
        super().__init__()
        self.setObjectName("StartCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(250, 96)
        self.setAccessibleName(title)
        self._icon = icon
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(14)
        self.mark = QLabel()
        row.addWidget(self.mark, 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(3)
        a, b = QLabel(title), QLabel(text)
        a.setObjectName("StartTitle")
        b.setObjectName("Dim")
        b.setWordWrap(True)
        col.addStretch(1)
        col.addWidget(a)
        col.addWidget(b)
        col.addStretch(1)
        row.addLayout(col, 1)
        for w in (self.mark, a, b):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.clicked.connect(lambda _=False: call())
        self.refresh()

    def refresh(self):
        self.mark.setPixmap(theme.icon(self._icon, color=theme.ACCENT).pixmap(QSize(36, 36)))


class StartPage(QScrollArea):
    open_recent = Signal(str)

    def __init__(self, cards, parent=None):
        """``cards``: (icon, title, text, function) for each large button."""
        super().__init__(parent)
        self.setObjectName("StartPage")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner.setObjectName("StartInner")
        self.setWidget(inner)
        out = QHBoxLayout(inner)
        out.addStretch(1)
        body = QWidget()
        body.setMaximumWidth(860)
        out.addWidget(body, 8)
        out.addStretch(1)
        v = QVBoxLayout(body)
        v.setContentsMargins(20, 26, 20, 20)
        v.setSpacing(16)

        head = QHBoxLayout()
        head.setSpacing(18)
        logo = QLabel()
        logo.setPixmap(pixmap(76))
        head.addWidget(logo)
        words = QVBoxLayout()
        words.setSpacing(2)
        a, b = QLabel("LithoLog Studio"), QLabel(f"Boreholes, sections, 3D geology, groundwater and grades. Version {__version__}")
        a.setObjectName("StartName")
        b.setObjectName("Dim")
        b.setWordWrap(True)
        words.addWidget(a)
        words.addWidget(b)
        head.addLayout(words, 1)
        v.addLayout(head)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards = [_Card(*c) for c in cards]
        for i, c in enumerate(self.cards):
            grid.addWidget(c, i // 2, i % 2)
        v.addLayout(grid)
        self.recent_title = QLabel("Recent files")
        self.recent_title.setObjectName("StartTitle")
        v.addWidget(self.recent_title)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(4)
        v.addLayout(self.recent_box)
        v.addStretch(1)
        self.refresh()

    def apply_theme(self):
        self.refresh()

    def refresh(self):
        """Colours after a theme change, and the list of recent files."""
        for c in self.cards:
            c.refresh()
        while self.recent_box.count():
            old = self.recent_box.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        files = recent()
        self.recent_title.setVisible(bool(files))
        for p in files:
            b = QPushButton(f"{Path(p).name}     {Path(p).parent}")
            b.setObjectName("StartRecent")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(p)
            b.clicked.connect(lambda _=False, p=p: self.open_recent.emit(p))
            self.recent_box.addWidget(b)
