"""What stands around the 3D scene: the cube that turns the view, the scale bar, the floor and the measuring line."""

from __future__ import annotations

import numpy as np
import pyvista as pv
from PySide6.QtCore import QEvent, QObject, Qt, Signal
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
from vtkmodules.vtkRenderingCore import vtkActor2D, vtkCellPicker, vtkPolyDataMapper2D, vtkRenderer, vtkTextActor

from ..section import compass
from . import render, theme

# Side of the cube: (outward direction, upward direction of its text, view it brings)
SIDES = {
    "TOP": ((0, 0, 1), (0, 1, 0), "top"),
    "BASE": ((0, 0, -1), (0, 1, 0), "bottom"),
    "SOUTH": ((0, -1, 0), (0, 0, 1), "front"),
    "NORTH": ((0, 1, 0), (0, 0, 1), "back"),
    "WEST": ((-1, 0, 0), (0, 0, 1), "left"),
    "EAST": ((1, 0, 0), (0, 0, 1), "right"),
}


def _side_picture(text, n=192):
    from PIL import Image, ImageDraw, ImageFont

    from ..typeface import available, path

    img = Image.new("RGB", (n, n), "#EEF3F8")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, n - 1, n - 1], outline="#9FB0C2", width=5)
    font = ImageFont.truetype(path("bold"), 47) if available() else ImageFont.load_default(47)
    d.text((n / 2, n / 2), text, font=font, fill=theme.NAVY, anchor="mm")
    return np.asarray(img)


def round_length(x):
    """The largest of 1, 2, 2.5, 5 x 10^n that is not above ``x``."""
    p = 10.0 ** np.floor(np.log10(x))
    return max(q * p for q in (1, 2, 2.5, 5) if q * p <= x * 1.0001)


class Furniture(QObject):
    """Drawn in the window of the viewer only, never in saved pictures of a set size."""

    side = Signal(str)               # a side of the cube was clicked
    clicked = Signal(object)         # a point of the scene was clicked while ``listening``

    def __init__(self, viewer):
        super().__init__(viewer)
        self.viewer = viewer
        self.listening = False
        self._down = None
        p = viewer.plotter
        self.cube = vtkRenderer()
        self.cube.SetViewport(0.88, 0.84, 1.0, 1.0)
        layers = max(p.render_window.GetNumberOfLayers(), 1)
        p.render_window.SetNumberOfLayers(layers + 1)
        self.cube.SetLayer(layers)
        self.cube.InteractiveOff()
        self.cube.SetPreserveColorBuffer(True)
        self._views = {}
        for text, (n, up, view) in SIDES.items():
            n, up = np.array(n, float), np.array(up, float)
            right = np.cross(up, n)
            q = [n * 0.5 + a * right * 0.5 + b * up * 0.5 for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            m = pv.PolyData(np.array(q), [4, 0, 1, 2, 3])
            m.active_texture_coordinates = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], float)
            t = pv.Texture(_side_picture(text))
            t.interpolate = True
            a = pv.Actor(mapper=pv.DataSetMapper(m))
            a.texture = t
            a.prop.lighting = False
            a.prop.color = "white"
            self.cube.AddActor(a)
            self._views[a.GetAddressAsString("")] = view
        p.render_window.AddRenderer(self.cube)

        # The scale bar: a line with end marks, and its length above it.
        self._line = vtkPolyData()
        mapper = vtkPolyDataMapper2D()
        mapper.SetInputData(self._line)
        self.bar = vtkActor2D()
        self.bar.SetMapper(mapper)
        self.bar.GetProperty().SetLineWidth(2)
        self.words = vtkTextActor()
        self.words.GetTextProperty().SetJustificationToCentered()
        render.style_text(self.words.GetTextProperty(), 13)
        self.note = vtkTextActor()              # what was measured, at the upper left
        self.note.GetTextProperty().SetVerticalJustificationToTop()
        self.note.GetTextProperty().SetLineSpacing(1.35)
        render.style_text(self.note.GetTextProperty(), 13, color="#FFFFFF")
        self.note.GetTextProperty().SetBackgroundColor(*render.rgb(theme.NAVY_2))
        self.note.GetTextProperty().SetBackgroundOpacity(0.92)
        self.note.SetVisibility(False)
        for a in (self.bar, self.words, self.note):
            p.renderer.AddViewProp(a)
        p.renderer.AddObserver("StartEvent", lambda *_: self._follow())
        p.interactor.installEventFilter(self)
        self.show(False)

    def show(self, on):
        for a in (self.bar, self.words):
            a.SetVisibility(bool(on))
        self.cube.SetDraw(bool(on))

    def say(self, text):
        self.note.SetInput("\n".join(f"  {t}  " for t in text.split("\n")))
        self.note.SetVisibility(bool(text))

    def kept(self):
        """The scale bar again after the scene was cleared."""
        self.say("")
        for a in (self.bar, self.words, self.note):
            self.viewer.plotter.renderer.RemoveViewProp(a)
            self.viewer.plotter.renderer.AddViewProp(a)

    def _follow(self):
        """Before each drawing: turn the cube as the scene is turned, and fit the scale bar."""
        v = self.viewer
        if v.bounds is None:
            return
        cam = v.plotter.renderer.GetActiveCamera()
        w, h = v.plotter.render_window.GetSize()
        if w < 50 or h < 50:
            return
        side = min(120.0 * v.plotter.interactor.devicePixelRatioF(), 0.3 * h)
        self.cube.SetViewport(1 - side / w, 1 - side / h, 1, 1)
        d = np.array(cam.GetDirectionOfProjection())
        c = self.cube.GetActiveCamera()
        c.SetFocalPoint(0, 0, 0)
        c.SetPosition(*(-d * 4.6))
        c.SetViewUp(*cam.GetViewUp())
        c.SetViewAngle(26)
        self.cube.ResetCameraClippingRange()
        # Metres to a pixel at the middle of the view.
        if cam.GetParallelProjection():
            tall = 2 * cam.GetParallelScale()
        else:
            tall = 2 * cam.GetDistance() * np.tan(np.radians(cam.GetViewAngle()) / 2)
        per = tall / h
        if not np.isfinite(per) or per <= 0:
            return
        long = round_length(per * min(w * 0.2, 260))
        px, k = long / per, v.plotter.interactor.devicePixelRatioF()
        x1, y0 = w - 26 * k, 24 * k
        x0, t = x1 - px, 5 * k
        pts, cells = vtkPoints(), vtkCellArray()
        for a in ((x0, y0), (x1, y0), (x0, y0 - t), (x0, y0 + t), (x1, y0 - t), (x1, y0 + t), ((x0 + x1) / 2, y0), ((x0 + x1) / 2, y0 + t)):
            pts.InsertNextPoint(*a, 0)
        for i in range(0, 8, 2):
            cells.InsertNextCell(2)
            cells.InsertCellPoint(i)
            cells.InsertCellPoint(i + 1)
        self._line.SetPoints(pts)
        self._line.SetLines(cells)
        ink = render.rgb(v._ink())
        self.bar.GetProperty().SetColor(*ink)
        self.words.GetTextProperty().SetColor(*ink)
        self.words.GetTextProperty().SetFontSize(round(13 * k))
        self.words.SetInput(f"{long / 1000:g} km" if long >= 1000 else f"{long:g} m")
        self.note.GetTextProperty().SetFontSize(round(13 * k))
        self.note.SetDisplayPosition(round(16 * k), round(h - 16 * k))
        self.words.SetDisplayPosition(round((x0 + x1) / 2), round(y0 + 9 * k))

    # -- mouse -----------------------------------------------------------------------------------

    def _spot(self, e):
        w = self.viewer.plotter.interactor
        k = w.devicePixelRatioF()
        return round(e.position().x() * k), round((w.height() - 1 - e.position().y()) * k)

    def _on_cube(self, x, y):
        if not self.cube.GetDraw() or self.viewer.bounds is None:
            return None
        w, h = self.viewer.plotter.render_window.GetSize()
        a, b = self.cube.GetViewport()[:2]
        if x < a * w or y < b * h:
            return None
        pick = vtkCellPicker()
        pick.SetTolerance(0.002)
        pick.Pick(x, y, 0, self.cube)
        a = pick.GetActor()
        return self._views.get(a.GetAddressAsString("")) if a is not None else None

    def point(self, x, y):
        """The point of the scene (true coordinates) under a pixel, or None."""
        v = self.viewer
        pick = vtkCellPicker()
        pick.SetTolerance(0.0008)
        if not pick.Pick(x, y, 0, v.plotter.renderer):
            return None
        q = np.array(pick.GetPickPosition())
        q[2] /= v.ve
        return q + v.origin

    def eventFilter(self, _w, e):
        t = e.type()
        if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            x, y = self._spot(e)
            view = self._on_cube(x, y)
            if view:
                self._down = None
                self.side.emit(view)
                return True
            self._down = (x, y)
        elif t == QEvent.MouseButtonRelease and e.button() == Qt.LeftButton and self._down is not None:
            x, y = self._spot(e)
            still = np.hypot(x - self._down[0], y - self._down[1]) < 5
            self._down = None
            if still and self.listening:
                q = self.point(x, y)
                if q is not None:
                    self.clicked.emit(q)
        return False


def span(a, b) -> str:
    """The line between two points in words."""
    d = np.asarray(b, float) - np.asarray(a, float)
    flat = float(np.hypot(d[0], d[1]))
    full = float(np.linalg.norm(d))
    text = f"{full:,.1f} m long, {flat:,.1f} m on the map, {d[2]:+,.1f} m in elevation"
    if flat > 1e-6:
        az = float(np.degrees(np.arctan2(d[0], d[1])) % 360)
        text += f", towards {az:.0f}\u00b0 ({compass(d[0], d[1])}), {'up' if d[2] >= 0 else 'down'} {np.degrees(np.arctan2(abs(d[2]), flat)):.1f}\u00b0"
    return text
