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
    fixed = False                   # a tool uses the mouse now, so dragging does not move the page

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
        if self.fixed and e.type() != QEvent.Wheel:
            return False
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
        self._sheets = None              # function that shows another sheet of a drawing of several
        self.sheet = QLabel()
        self.sheet_buttons = []
        for step, icon, tip in ((-1, "mdi6.chevron-left", "Sheet before"), (1, "mdi6.chevron-right", "Next sheet")):
            b = QToolButton()
            b.setObjectName("Zoom")
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setProperty("icon_name", icon)
            b.clicked.connect(lambda _=False, d=step: self._turn(d))
            self.sheet_buttons.append(b)
        h.addWidget(self.sheet_buttons[0])
        h.addWidget(self.sheet)
        h.addWidget(self.sheet_buttons[1])
        self.set_sheets(1, 1, None)
        self.v.addWidget(self.bar)
        self.bar.hide()
        self.apply_theme()

    @property
    def filled(self):
        return self.figure is not None

    # -- pointing at the drawing: measuring and notes --

    def set_tool(self, tool=None):
        """``tool(kind, x, y)`` gets kind press, move or release in the units of the drawing; None ends it."""
        self.tool = tool
        self.scroll.fixed = tool is not None
        if self.canvas is not None:
            self.canvas.setCursor(Qt.CrossCursor if tool else Qt.OpenHandCursor)

    def _pointer(self, kind, e):
        ax = getattr(self.figure, "main_ax", None)
        if getattr(self, "tool", None) is None or ax is None or (kind != "move" and e.button != 1):
            return
        x, y = ax.transData.inverted().transform((e.x, e.y))
        (x0, x1), (y0, y1) = sorted(ax.get_xlim()), sorted(ax.get_ylim())
        if kind == "press" and not (x0 <= x <= x1 and y0 <= y <= y1):
            return
        self.tool(kind, float(min(max(x, x0), x1)), float(min(max(y, y0), y1)))

    def overlay(self, points=(), text=""):
        """A measured line over the drawing; without points it is taken away. It is not part of the figure's file."""
        for a in getattr(self, "_over", []):
            try:
                a.remove()
            except (ValueError, NotImplementedError):
                pass
        self._over = []
        ax = getattr(self.figure, "main_ax", None)
        if len(points) == 2 and ax is not None:
            (x0, y0), (x1, y1) = points
            px = ax.transData.transform(points)
            left = px[1][0] > ax.bbox.x0 + 0.72 * ax.bbox.width
            self._over = ax.plot([x0, x1], [y0, y1], color="#C2410C", lw=1.8, marker="o", ms=5, mfc="white", mew=1.6, zorder=30)
            if text:
                self._over.append(ax.annotate(
                    text, (x1, y1), xytext=(-12 if left else 12, 12), textcoords="offset points", fontsize=11, zorder=31, color="#0B1B2B",
                    ha="right" if left else "left", family="Inter", linespacing=1.45, annotation_clip=False,
                    bbox=dict(facecolor="white", edgecolor="#C2410C", lw=1, boxstyle="round,pad=0.5")))
        if self.canvas is not None:
            self.canvas.draw_idle()

    def set_sheets(self, now, n, turn):
        """The drawing has ``n`` sheets and shows sheet ``now``; ``turn(k)`` draws sheet k."""
        self._now, self._n, self._sheets = now, n, turn
        self.sheet.setText(f"Sheet {now} of {n}")
        for b, on in zip(self.sheet_buttons, (now > 1, now < n)):
            b.setVisible(n > 1)
            b.setEnabled(on)
        self.sheet.setVisible(n > 1)

    def _turn(self, step):
        if self._sheets is not None and 1 <= self._now + step <= self._n:
            self._sheets(self._now + step)

    def clear(self):
        """Back to the empty page."""
        if self.figure is None:
            return
        import matplotlib.pyplot as plt

        plt.close(self.figure)
        self.figure = self.canvas = None
        self.scroll.takeWidget().deleteLater()
        self.set_sheets(1, 1, None)
        for w, on in ((self.scroll, False), (self.bar, False), (self.hint, True)):
            w.setVisible(on)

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
        self._over = []
        for kind, name in (("press", "button_press_event"), ("move", "motion_notify_event"), ("release", "button_release_event")):
            self.canvas.mpl_connect(name, lambda e, k=kind: self._pointer(k, e))
        self.set_tool(getattr(self, "tool", None))
        self.inches = tuple(fig.get_size_inches())
        self.scroll.setWidget(self.canvas)
        self.set_zoom(None if self._fits else 1.0)

    def apply_theme(self):
        for b in [*self._zoom.values(), *self.sheet_buttons]:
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
