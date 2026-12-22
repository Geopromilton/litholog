"""Reusable Studio widgets: ribbon, 2D figure document, background worker."""
from __future__ import annotations

import traceback

from PySide6.QtCore import QObject, QRunnable, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme


class Ribbon(QWidget):
    """Office-style ribbon: tabs of titled groups of large icon buttons."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Ribbon")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        from .logo import pixmap
        badge = QWidget()
        bl = QHBoxLayout(badge)
        bl.setContentsMargins(12, 0, 10, 0)
        bl.setSpacing(6)
        mark = QLabel()
        mark.setPixmap(pixmap(26))
        name = QLabel("LithoLog Studio")
        name.setObjectName("AppBadge")
        bl.addWidget(mark)
        bl.addWidget(name)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("Ribbon")
        self.tabs.setCornerWidget(badge, Qt.TopLeftCorner)
        lay.addWidget(self.tabs)
        self.setFixedHeight(134)
        self.buttons = {}
        self._icons = {}

    def refresh_icons(self):
        """Re-colour the icons after a theme change."""
        for key, b in self.buttons.items():
            b.setIcon(theme.icon(self._icons[key]))

    def page(self, title: str) -> QWidget:
        w = QWidget()
        w.setObjectName("RibbonPage")
        h = QHBoxLayout(w)
        h.setContentsMargins(6, 4, 6, 2)
        h.setSpacing(0)
        h.addStretch(1)
        area = QScrollArea()          # a narrow window scrolls the ribbon instead of cutting its labels
        area.setObjectName("RibbonArea")
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setWidget(w)
        self.tabs.addTab(area, title.upper())
        return w

    @staticmethod
    def _two_lines(text: str) -> str:
        """Break a long label at the space nearest its middle."""
        if "\n" in text or len(text) < 10 or " " not in text:
            return text
        cut = min((i for i, ch in enumerate(text) if ch == " "), key=lambda i: abs(i - len(text) / 2))
        return text[:cut] + "\n" + text[cut + 1:]

    def group(self, page: QWidget, title: str, items: list, compact: bool = False) -> QFrame:
        """items: [(key, icon_name, text, callback, checkable)]; ``compact`` shows icons with the text as a tip."""
        g = QFrame()
        g.setObjectName("RibbonGroup")
        v = QVBoxLayout(g)
        v.setContentsMargins(6, 2, 6, 2)
        v.setSpacing(2)

        row = QHBoxLayout()
        row.setSpacing(2)
        for key, icon_name, text, cb, checkable in items:
            b = QToolButton()
            b.setIcon(theme.icon(icon_name))
            b.setIconSize(b.iconSize() * 1.6)
            b.setText(self._two_lines(text).replace("&", "&&"))
            b.setToolTip(text.replace("-\n", "").replace("\n", " "))
            b.setToolButtonStyle(Qt.ToolButtonIconOnly if compact else Qt.ToolButtonTextUnderIcon)
            b.setCheckable(bool(checkable))
            b.setMinimumWidth(30 if compact else 56)
            b.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Expanding)
            if cb and checkable:
                b.clicked.connect(lambda on, f=cb: f(on))
            elif cb:
                b.clicked.connect(lambda _=False, f=cb: f())
            row.addWidget(b)
            self.buttons[key] = b
            self._icons[key] = icon_name
        v.addLayout(row)

        t = QLabel(title)
        t.setObjectName("RibbonGroupTitle")
        t.setAlignment(Qt.AlignCenter)
        v.addWidget(t)

        lay = page.layout()
        lay.insertWidget(lay.count() - 1, g)
        return g


class FigureDoc(QWidget):
    """A matplotlib figure shown as a true-proportion page on a dark desk (like a PDF viewer)."""

    def __init__(self, placeholder: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        from PySide6.QtWidgets import QScrollArea
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(0)
        self.canvas = None
        self.toolbar = None
        self.figure = None
        self.zoom = 1.0

        self.scroll = QScrollArea()
        self.scroll.setAlignment(Qt.AlignCenter)
        self.scroll.setStyleSheet(f"QScrollArea {{ background: {theme.BG}; border: none; }}")
        self.scroll.setWidgetResizable(False)

        self.hint = QLabel(placeholder)
        self.hint.setObjectName("Dim")
        self.scroll.setWidget(self.hint)
        self.v.addWidget(self.scroll)

    def set_figure(self, fig):
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT

        if self.hint is not None:
            self.hint.setParent(None)
            self.hint = None
            self.v.addWidget(self.scroll, 1)

        if self.toolbar is not None:
            self.toolbar.setParent(None)
        if self.figure is not None and self.figure is not fig:
            import matplotlib.pyplot as plt

            plt.close(self.figure)

        self.figure = fig
        self.canvas = FigureCanvasQTAgg(fig)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        self.apply_theme()
        self.scroll.setWidget(self.canvas)
        self.v.addWidget(self.toolbar)
        self.set_zoom(None)

    def apply_theme(self):
        self.scroll.setStyleSheet(f"QScrollArea {{ background: {theme.BG}; border: none; }}")
        if self.toolbar is not None:
            self.toolbar.setStyleSheet(
                f"background: {theme.PANEL}; border-bottom: 1px solid {theme.BORDER};"
            )

    def set_zoom(self, factor: float | None = None):
        if self.figure is None:
            return
        wi, hi = self.figure.get_size_inches()
        vw = max(self.scroll.viewport().width(), 400) - 24
        vh = max(self.scroll.viewport().height(), 300) - 24
        if factor is None:
            self.zoom = min(vw / wi, vh / hi) / 100.0
        else:
            self.zoom = min(max(self.zoom * factor, 0.2), 6.0)
        dpi = 100.0 * self.zoom
        self.figure.set_dpi(dpi)
        self.canvas.setFixedSize(int(wi * dpi), int(hi * dpi))
        self.canvas.draw_idle()

    def showEvent(self, e):
        super().showEvent(e)
        if self.figure is not None:
            self.set_zoom(None)


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)


class Job(QRunnable):
    """Run ``fn`` on a worker thread; emits done(result) or failed(message)."""

    def __init__(self, fn, *args, **kw):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kw = kw
        self.signals = _Signals()

    def run(self):
        try:
            res = self.fn(*self.args, **self.kw)
            self.signals.done.emit(res)
        except Exception as e:
            self.signals.failed.emit(f"{e}\n\n{traceback.format_exc(limit=3)}")
