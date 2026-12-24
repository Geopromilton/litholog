"""Reusable Studio widgets: 2D figure page, empty page, background worker."""
from __future__ import annotations

import traceback

from PySide6.QtCore import QEvent, QObject, QRunnable, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme


class EmptyPage(QWidget):
    """What a page says before anything is drawn on it, with the button that draws it."""

    def __init__(self, icon="mdi6.file-outline", title="", text="", button="", call=None, parent=None):
        super().__init__(parent)
        self._icon = icon
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 24, 24, 24)
        v.setSpacing(8)
        v.addStretch(2)
        self.mark, a, b = QLabel(), QLabel(title), QLabel(text)
        a.setObjectName("EmptyTitle")
        b.setObjectName("Dim")
        b.setWordWrap(True)
        b.setFixedWidth(420)
        b.setMinimumHeight(b.heightForWidth(420))
        self.mark.setVisible(bool(title))
        a.setVisible(bool(title))
        for w in (self.mark, a, b):
            w.setAlignment(Qt.AlignCenter)
            v.addWidget(w, 0, Qt.AlignHCenter)
        if button:
            self.button = QPushButton(button)
            self.button.setObjectName("Primary")
            self.button.setCursor(Qt.PointingHandCursor)
            self.button.clicked.connect(lambda _=False: call())
            v.addSpacing(8)
            v.addWidget(self.button, 0, Qt.AlignHCenter)
        v.addStretch(3)
        self.apply_theme()

    def apply_theme(self):
        self.mark.setPixmap(theme.icon(self._icon, color=theme.ACCENT).pixmap(QSize(54, 54)))


class _Desk(QScrollArea):
    """The desk under a drawing: drag to move it, Ctrl and the wheel to zoom."""

    zoomed = Signal(float)

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setFrameShape(QFrame.NoFrame)
        self._from = None

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.zoomed.emit(1.15 if e.angleDelta().y() > 0 else 1 / 1.15)
            e.accept()
        else:
            super().wheelEvent(e)

    def eventFilter(self, obj, e):
        bars = self.horizontalScrollBar(), self.verticalScrollBar()
        if e.type() == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            self._from = e.globalPosition(), [b.value() for b in bars]
            obj.setCursor(Qt.ClosedHandCursor)
        elif e.type() == QEvent.MouseMove and self._from:
            d = e.globalPosition() - self._from[0]
            for b, at, by in zip(bars, self._from[1], (d.x(), d.y())):
                b.setValue(int(at - by))
        elif e.type() == QEvent.MouseButtonRelease:
            self._from = None
            obj.setCursor(Qt.OpenHandCursor)
        elif e.type() == QEvent.Wheel:
            self.wheelEvent(e)
            return True
        return super().eventFilter(obj, e)


class FigureDoc(QWidget):
    """A matplotlib figure shown as a page of true proportions, with the zoom under it."""

    def __init__(self, placeholder: str = "", parent: QWidget | None = None, empty: QWidget | None = None):
        super().__init__(parent)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(0)
        self.canvas = None
        self.figure = None
        self.zoom = 1.0
        self._fits = True              # follow the size of the window until the user zooms

        self.hint = empty or EmptyPage(text=placeholder)
        self.scroll = _Desk()
        self.scroll.zoomed.connect(self.set_zoom)
        self.scroll.hide()
        self.v.addWidget(self.hint, 1)
        self.v.addWidget(self.scroll, 1)

        self.bar = QWidget()
        self.bar.setObjectName("ZoomBar")
        self.bar.setAttribute(Qt.WA_StyledBackground)
        h = QHBoxLayout(self.bar)
        h.setContentsMargins(10, 6, 10, 6)
        h.setSpacing(6)
        self._zoom = {}
        h.addStretch(1)
        for key, icon, tip, call in (("out", "mdi6.magnify-minus-outline", "Smaller", lambda: self.set_zoom(1 / 1.25)),
                                     ("now", None, "Printed size (100 %)", lambda: self.set_zoom(1 / self.zoom)),
                                     ("in", "mdi6.magnify-plus-outline", "Larger", lambda: self.set_zoom(1.25)),
                                     ("fit", "mdi6.fit-to-page-outline", "Whole page", lambda: self.set_zoom(None)),
                                     ("wide", "mdi6.arrow-expand-horizontal", "Width of the window", self.fit_width)):
            b = self._zoom[key] = QToolButton()
            b.setObjectName("Zoom")
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setProperty("icon_name", icon)
            if key == "now":
                b.setMinimumWidth(62)
            b.clicked.connect(lambda _=False, f=call: f())
            h.addWidget(b)
        h.addStretch(1)
        self.v.addWidget(self.bar)
        self.bar.hide()
        self.apply_theme()

    @property
    def filled(self):
        return self.figure is not None

    def set_figure(self, fig):
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg

        self.hint.hide()
        self.scroll.show()
        self.bar.show()
        if self.figure is not None and self.figure is not fig:
            import matplotlib.pyplot as plt

            plt.close(self.figure)
        self.figure = fig
        self.canvas = FigureCanvasQTAgg(fig)
        self.canvas.setCursor(Qt.OpenHandCursor)
        self.canvas.installEventFilter(self.scroll)
        self.inches = tuple(fig.get_size_inches())
        self.scroll.setWidget(self.canvas)
        self.set_zoom(None if self._fits else 1.0)

    def apply_theme(self):
        for b in self._zoom.values():
            if b.property("icon_name"):
                b.setIcon(theme.icon(b.property("icon_name")))
        if hasattr(self.hint, "apply_theme"):
            self.hint.apply_theme()

    def fit_width(self):
        if self.figure is not None:
            self.set_zoom((max(self.scroll.viewport().width(), 400) - 28) / self.inches[0] / 100.0 / self.zoom)

    def set_zoom(self, factor: float | None = None):
        """Multiply the zoom by ``factor``; None shows the whole page."""
        if self.figure is None:
            return
        wi, hi = self.inches
        vw = max(self.scroll.viewport().width(), 400) - 28
        vh = max(self.scroll.viewport().height(), 300) - 28
        self._fits = factor is None
        if factor is None:
            self.zoom = min(vw / wi, vh / hi) / 100.0
        else:
            self.zoom = min(max(self.zoom * factor, 0.2), 6.0)
        dpi = 100.0 * self.zoom
        self.figure._original_dpi = dpi            # matplotlib multiplies this by the scaling of the screen
        self.figure._set_dpi(dpi * self.canvas.device_pixel_ratio, forward=False)
        self.canvas.setFixedSize(int(wi * dpi), int(hi * dpi))
        self.canvas.draw_idle()
        self._zoom["now"].setText(f"{self.zoom * 100:.0f} %")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.figure is not None and self._fits:
            self.set_zoom(None)

    def showEvent(self, e):
        super().showEvent(e)
        if self.figure is not None and self._fits:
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
