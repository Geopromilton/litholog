"""3D scene of the Studio (VTK through PyVista): solids, drillholes, surfaces, grades and pits.

Everything is drawn relative to the middle of the model, because the graphics card works in single
precision and UTM coordinates would make the surfaces shimmer. ``z`` is multiplied by the vertical
exaggeration; the axes show the true coordinates and elevations.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pyvista as pv
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget
from pyvistaqt import QtInteractor

from ..gradeplots import _label
from ..survey import interpolate_path, minimum_curvature
from . import render, theme
from .legendbar import LegendBar

BACKGROUNDS = {
    "theme": None,
    "white": ("#FFFFFF", None),
    "black": ("#000000", None),
    "sky": ("#FFFFFF", "#9DB9D8"),
    "graphite": ("#15181E", "#3A4353"),
}

VIEW_DIRS = {
    "iso_sw": ((-1, -1.1, 0.9), (0, 0, 1)),
    "iso_se": ((1.1, -1, 0.9), (0, 0, 1)),
    "iso_ne": ((1, 1.1, 0.9), (0, 0, 1)),
    "iso_nw": ((-1.1, 1, 0.9), (0, 0, 1)),
    "top": ((0, 0, 1), (0, 1, 0)),
    "bottom": ((0, 0, -1), (0, 1, 0)),
    "front": ((0, -1, 0), (0, 0, 1)),
    "back": ((0, 1, 0), (0, 0, 1)),
    "left": ((-1, 0, 0), (0, 0, 1)),
    "right": ((1, 0, 0), (0, 0, 1)),
}

DEFAULT_LOOK = {"texture": "none", "vivid": False, "edges": False, "smooth": True, "lights": False, "ssao": False}
CONSTRAINT_COLORS = {"pinchout": "#E0524F", "absent": "#8E44AD", "thickness": "#1B7837"}


def solid_to_mesh(solid, split: bool = False):
    """Triangle mesh of a solid, in its own coordinates."""
    faces = np.hstack([np.full((len(solid.faces), 1), 3, np.int64), solid.faces.astype(np.int64)]).ravel()
    mesh = pv.PolyData(np.asarray(solid.verts, float), faces)
    return mesh.compute_normals(split_vertices=split, feature_angle=45, auto_orient_normals=True)


def _round_limits(lo, hi, target):
    """((low, high), number of labels): limits widened to round numbers, so that the labels are round too."""
    raw = max(hi - lo, 1e-6) / target
    p = 10.0 ** np.floor(np.log10(raw))
    step = next(q * p for q in (1, 2, 2.5, 5, 10) if q * p >= raw * 0.999)
    a, b = np.floor(lo / step + 1e-9) * step, np.ceil(hi / step - 1e-9) * step
    return (a, b), int(round((b - a) / step)) + 1


def _bar(title):
    return dict(title=title, vertical=True, position_x=0.90, position_y=0.22, height=0.5, width=0.045,
                title_font_size=14, label_font_size=12, n_labels=5, fmt="%.3g")


class Viewer3D(QWidget):
    message = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.plotter = QtInteractor(self, auto_update=False)
        lay.addWidget(self.plotter.interactor, 1)
        self.legend = LegendBar(self)
        lay.addWidget(self.legend)

        self.background = "theme"
        self.show_axes_grid = True
        self.look = dict(DEFAULT_LOOK)
        self.label_size, self.axis_size = 13, 11
        self._print = 1.0         # how much larger than the screen a picture is being drawn
        self.scene_state = {}     # (kind, key) -> {visible, color, opacity, width}; survives a redraw
        self.actors = {}          # (kind, key) -> [actor, ...]
        self.unit_opacity = {}
        self.opacity = 1.0
        self.ve = 1.0
        self.origin = np.zeros(3)
        self.bounds = None        # true x0, x1, y0, y1, z0, z1 of what is on show
        self._model = self._legend = None
        self._bars = set()
        self._clip = None
        try:
            self.plotter.enable_anti_aliasing("msaa", multi_samples=8)
        except Exception:  # noqa: BLE001 - some drivers have none; the picture is only less smooth
            pass
        self.apply_theme(render=False)
        self._orientation()

    # -- frame -----------------------------------------------------------------------------------

    def set_empty(self, widget):
        """What stands in place of the view while there is nothing to see."""
        self.empty = widget
        self.layout().insertWidget(0, widget, 1)
        self.plotter.interactor.hide()

    def _filled(self, on):
        if getattr(self, "empty", None) is not None and self.empty.isHidden() != on:
            self.empty.setVisible(not on)
            self.plotter.interactor.setVisible(on)

    def _orientation(self):
        try:
            self.plotter.add_axes(xlabel="E", ylabel="N", zlabel="Z", color=self._ink())
        except Exception:  # noqa: BLE001 - decoration only
            pass

    def _ink(self):
        """Text colour that reads on the present background."""
        return {"white": "#1E2530", "sky": "#1E2530", "black": "#E6E9EE",
                "graphite": "#E6E9EE"}.get(self.background, theme.VIEW_INK)

    def apply_theme(self, render: bool = True, render_now: bool | None = None):
        bg = BACKGROUNDS.get(self.background)
        if bg is None:
            self.plotter.set_background(theme.VIEW_BG_BOTTOM, top=theme.VIEW_BG_TOP)
        elif bg[1] is None:
            self.plotter.set_background(bg[0])
        else:
            self.plotter.set_background(bg[0], top=bg[1])
        self.legend.update()
        if self.bounds is not None:
            self._axes()
            self._labels()
        if render if render_now is None else render_now:
            self.plotter.render()

    def set_background(self, name: str):
        self.background = name
        self.apply_theme()

    def clear(self):
        self.disable_clip()
        for title in list(self._bars):
            self._drop_bar(title)
        self.plotter.clear()
        self.actors.clear()
        self.legend.set_items([])
        self._orientation()
        self._filled(False)

    def world(self, xyz):
        """True coordinates to scene coordinates."""
        p = (np.asarray(xyz, float).reshape(-1, 3) - self.origin)
        p[:, 2] *= self.ve
        return p

    def set_frame(self, x, y, z, ve: float):
        """Centre and true limits of the scene."""
        self._filled(True)
        self.bounds = np.array([min(x), max(x), min(y), max(y), min(z), max(z)], float)
        self.origin = np.array([np.mean(self.bounds[:2]), np.mean(self.bounds[2:4]), self.bounds[4]])
        self.ve = float(ve)

    @staticmethod
    def auto_ve(project) -> float:
        """Exaggeration that makes the depth about a third of the width."""
        b = project.boreholes.dropna(subset=["x", "y"])
        if len(b) < 2:
            return 1.0
        span = max(np.ptp(b["x"].to_numpy(float)), np.ptp(b["y"].to_numpy(float)))
        deep = max((bh.depth for bh in project), default=0.0)
        rough = np.ptp(b["elevation"].dropna().to_numpy(float)) if b["elevation"].notna().any() else 0.0
        v = 0.3 * span / max(deep + rough, 1.0)
        return 1.0 if v < 1.5 else float(f"{v:.1g}")

    # -- actors ----------------------------------------------------------------------------------

    def _add(self, kind, key, mesh, **kw):
        """Add a mesh as part of scene item (kind, key), with whatever the user set for it."""
        st = self.scene_state.get((kind, key), {})
        if "color" in st and "scalars" not in kw and "texture" not in kw:
            kw["color"] = st["color"]
        kw["opacity"] = st.get("opacity", kw.get("opacity", 1.0))
        if "width" in st and "line_width" in kw:
            kw["line_width"] = st["width"]
        n = len(self.actors.get((kind, key), []))
        a = self.plotter.add_mesh(mesh, name=f"{kind}|{key}|{n}", reset_camera=False, render=False, **kw)
        a.SetVisibility(bool(st.get("visible", True)))
        self.actors.setdefault((kind, key), []).append(a)
        if self._clip is not None and kind in ("unit", "grade", "property"):
            a.mapper.AddClippingPlane(self._clip)
        return a

    def remove(self, kind, key=None):
        for k in [k for k in self.actors if k[0] == kind and (key is None or k[1] == key)]:
            for a in self.actors.pop(k):
                self.plotter.remove_actor(a, reset_camera=False, render=False)
        for title in [t for t in self._bars if t.startswith(kind + ":")]:
            self._drop_bar(title)

    def _drop_bar(self, tag):
        self._bars.discard(tag)
        try:
            self.plotter.remove_scalar_bar(tag.split(":", 1)[1])
        except (KeyError, StopIteration):
            pass

    def _scalar_bar(self, kind, title):
        title += "\n"         # room between the title and the highest label
        for t in list(self._bars):  # one bar at a time: they share the place
            self._drop_bar(t)
        self._bars.add(f"{kind}:{title}")
        return dict(_bar(title), color=self._ink())

    def set_scene(self, kind, key="", visible=None, color=None, opacity=None, width=None):
        """Show, hide or restyle one item of the scene; remembered when the scene is drawn again."""
        st = self.scene_state.setdefault((kind, key), {})
        for name, v in (("visible", visible), ("color", color), ("opacity", opacity), ("width", width)):
            if v is not None:
                st[name] = v
        for a in self.actors.get((kind, key), []):
            if visible is not None:
                a.SetVisibility(bool(visible))
            pr = getattr(a, "prop", None)
            if pr is None:
                continue
            if color is not None:
                a.mapper.scalar_visibility = False
                pr.color = color
            if opacity is not None:
                pr.opacity = float(opacity)
            if width is not None and kind != "borehole":
                pr.line_width = float(width)
        self.plotter.render()

    def set_unit_visible(self, code: str, visible: bool):
        self.scene_state.setdefault(("unit", code), {})["visible"] = bool(visible)
        for (kind, key), acts in self.actors.items():
            if kind == "unit" and str(key).split("#")[0] == str(code):
                hz = self.scene_state.get(("horizon", int(str(key).split("#")[1])), {}) if "#" in str(key) else {}
                for a in acts:
                    a.SetVisibility(bool(visible) and hz.get("visible", True))
        self.legend.set_visible_code(code, visible)
        self._cap()
        self.plotter.render()

    def set_horizon_visible(self, k: int, visible: bool):
        self.scene_state.setdefault(("horizon", int(k)), {})["visible"] = bool(visible)
        for (kind, key), acts in self.actors.items():
            if kind == "unit" and str(key).endswith(f"#{k}"):
                unit = self.scene_state.get(("unit", str(key).split("#")[0]), {}).get("visible", True)
                for a in acts:
                    a.SetVisibility(bool(visible) and unit)
        self.plotter.render()

    def set_opacity(self, overall: float, per_unit: dict | None = None):
        self.opacity = float(overall)
        if per_unit is not None:
            self.unit_opacity = dict(per_unit)
        for (kind, key), acts in self.actors.items():
            if kind == "unit":
                for a in acts:
                    a.prop.opacity = self.opacity * self.unit_opacity.get(str(key).split("#")[0], 1.0)
        self.plotter.render()

    def set_text_sizes(self, label: int | None = None, axis: int | None = None):
        if label:
            self.label_size = int(label)
            self._labels()
        if axis:
            self.axis_size = int(axis)
            self._axes()
        self.plotter.render()

    # -- the model -------------------------------------------------------------------------------

    def show_model(self, model, solids, legend, ve: float = 1.0, boreholes=True, labels=True, boundary=True,
                   opacity: float = 1.0, project=None, layer_state=None):
        """Draw a lithology model: its solids, the drillholes and the study area."""
        solids = list(solids.values()) if isinstance(solids, dict) else list(solids or [])
        cam = self.plotter.camera_position if self.bounds is not None else None
        old = (self.bounds.copy(), self.ve) if self.bounds is not None else None
        self.clear()
        self._model, self._legend = model, legend
        self.project = project if project is not None else getattr(model, "project", None)
        g = model.ground[np.isfinite(model.ground)] if model.ground is not None else np.array([model.z[-1]])
        self.set_frame(model.x, model.y, [model.z[0], model.z[-1], float(g.max()) if len(g) else model.z[-1]], ve)
        self.opacity = float(opacity)
        for code, st in (layer_state or {}).items():
            self.scene_state.setdefault(("unit", code), {})["visible"] = st.get("visible", True)
            self.unit_opacity[code] = st.get("opacity", 1.0)
        for s in solids:
            self._add_solid(s, legend)
        if boreholes and self.project is not None:
            self.show_boreholes(self.project, legend, labels)
        if boundary and getattr(model, "boundary", None) is not None:
            self.show_boundary(model.boundary)
        self._lights()
        self._axes()
        if cam is not None and old is not None and old[1] == self.ve and np.allclose(old[0], self.bounds):
            self.plotter.camera_position = cam
        else:
            self.set_view("iso_sw", render=False)
        self.plotter.render()

    def _add_solid(self, s, legend):
        lt = legend.get(s.code)
        key = s.code if s.horizon is None else f"{s.code}#{s.horizon}"
        color = render.enhance(lt.color, 1.35, 1.0) if self.look.get("vivid") else lt.color
        mesh = solid_to_mesh(s, split=getattr(self._model, "kind", "") == "horizon")
        mesh.points = self.world(mesh.points)
        kw = dict(opacity=self.opacity * self.unit_opacity.get(s.code, 1.0), ambient=0.22, diffuse=0.85, specular=0.06,
                  smooth_shading=bool(self.look.get("smooth", True)))
        tex = self.look.get("texture", "none")
        if tex in ("grain", "pattern") and mesh.n_cells:
            tri = mesh.faces.reshape(-1, 4)[:, 1:]
            P = mesh.points[tri].reshape(-1, 3)
            N = np.asarray(mesh.point_data["Normals"])[tri].reshape(-1, 3)
            flat = np.repeat(np.cross(P[1::3] - P[0::3], P[2::3] - P[0::3]), 3, axis=0)  # one side per triangle
            m = pv.PolyData(P, np.column_stack([np.full(len(tri), 3), np.arange(len(P)).reshape(-1, 3)]).ravel())
            m.point_data["Normals"] = N
            m.point_data.active_normals_name = "Normals"
            size = max(np.ptp(self.bounds[:2]), np.ptp(self.bounds[2:4]))
            tile = size / (6.0 if tex == "grain" else 9.0)
            m.active_texture_coordinates = render.triplanar_tcoords(P, flat, tile, tile)
            img = (render.grain_texture(color, abs(hash(s.code)) % 1000) if tex == "grain"
                   else render.pattern_texture(lt.code, lt.name, color, lt.pattern))
            t = pv.Texture(np.ascontiguousarray(img[..., :3]))
            t.repeat, t.interpolate = True, True
            a = self._add("unit", key, m, texture=t, **kw)
        else:
            a = self._add("unit", key, mesh, color=color, **kw)
        st = self.scene_state.get(("unit", s.code), {}).get("visible", True)
        if s.horizon is not None:
            st = st and self.scene_state.get(("horizon", int(s.horizon)), {}).get("visible", True)
        a.SetVisibility(bool(st))
        if self.look.get("edges"):
            e = mesh.extract_feature_edges(35, boundary_edges=True, non_manifold_edges=False, manifold_edges=False)
            if e.n_cells:
                b = self._add("unit", key, e, color=render.darker(lt.color, 0.35), line_width=1.4, lighting=False)
                b.SetVisibility(bool(st))

    def _lights(self):
        p = self.plotter
        p.remove_all_lights()
        if self.look.get("lights"):
            p.add_light(pv.Light(position=(-1, -1.2, 2.2), focal_point=(0, 0, 0), intensity=0.85, light_type="camera light"))
            p.add_light(pv.Light(position=(1.6, 0.4, 0.6), focal_point=(0, 0, 0), intensity=0.35, light_type="camera light"))
            p.add_light(pv.Light(light_type="headlight", intensity=0.25))
        else:
            p.enable_lightkit()

    def set_ssao(self, on: bool):
        try:
            (self.plotter.enable_ssao if on else self.plotter.disable_ssao)()
        except Exception as e:  # noqa: BLE001 - depends on the graphics driver
            self.message.emit(f"Ambient shadows are not available on this graphics card: {e}")
        self.plotter.render()

    # -- drillholes ------------------------------------------------------------------------------

    def show_boreholes(self, project, legend, labels=True):
        """Each hole along its surveyed path, coloured by the logged lithology."""
        self.remove("borehole")
        size = max(np.ptp(self.bounds[:2]), np.ptp(self.bounds[2:4]), 1.0)
        base = self.scene_state.get(("borehole", "*"), {}).get("width", 1.0) * size / 260
        self._tags = []
        for bh in project:
            if not (np.isfinite(bh.x) and np.isfinite(bh.y)) or bh.depth <= 0:
                continue
            parts, cols = [], []
            li = bh.lithology.dropna(subset=["from", "to"])
            iv = [(float(a), float(b), legend.get(c).color) for a, b, c in zip(li["from"], li["to"], li["code"])]
            if not iv or iv[-1][1] < bh.depth - 0.01:
                iv.append((iv[-1][1] if iv else 0.0, float(bh.depth), "#B0B4BA"))
            sv = bh.survey_table()
            z0 = bh.elevation if bh.has_elevation else self._ground_at(bh.x, bh.y)
            stations = minimum_curvature(bh.x, bh.y, z0, sv)
            bends = len(sv) and (sv["dip"] > -89.5).any()
            for a, b, c in iv:
                if b <= a:
                    continue
                n = 2 if not bends else max(2, int((b - a) / max(bh.depth / 40, 0.5)) + 1)
                q = interpolate_path(stations, np.linspace(a, b, n))
                tube = pv.lines_from_points(self.world(q)).tube(radius=base, n_sides=12)
                parts.append(tube)
                cols.append(np.tile((np.array(render.rgb(c)) * 255).astype(np.uint8), (tube.n_cells, 1)))
            if not parts:
                continue
            m = parts[0].merge(parts[1:], merge_points=False) if len(parts) > 1 else parts[0]
            m = m.extract_surface(algorithm=None) if not isinstance(m, pv.PolyData) else m
            m.cell_data["rgb"] = np.vstack(cols)
            self._add("borehole", bh.id, m, scalars="rgb", rgb=True, smooth_shading=False, ambient=0.3, show_scalar_bar=False)
            self._tags.append((bh.id, self.world([[bh.x, bh.y, z0]])[0] + np.array([0, 0, base * 5])))
        self._want_labels = bool(labels)
        self._labels()

    def _ground_at(self, x, y):
        m = self._model
        if m is None or m.ground is None:
            return 0.0
        v = m.ground[int(np.argmin(abs(m.y - y))), int(np.argmin(abs(m.x - x)))]
        return float(v) if np.isfinite(v) else 0.0

    def _labels(self):
        self.plotter.remove_actor("borehole_labels", render=False)
        tags = [t for t in getattr(self, "_tags", []) if self.scene_state.get(("borehole", t[0]), {}).get("visible", True)]
        if not tags or not getattr(self, "_want_labels", True) or self._print > 1:      # in print: see _write
            return
        self.plotter.add_point_labels(np.array([t[1] for t in tags]), [t[0] for t in tags], name="borehole_labels",
                                      point_size=0, font_size=self.label_size,
                                      text_color=self._ink(), shape="rounded_rect", margin=2, shape_opacity=0.7,
                                      shape_color="white" if pv.Color(self._ink()).float_rgb[0] < 0.5 else "#1B2330",
                                      always_visible=True, show_points=False, reset_camera=False, render=False)

    def set_borehole_visible(self, bid, visible):
        self.set_scene("borehole", bid, visible=visible)
        self._labels()
        self.plotter.render()

    # -- surfaces and lines ----------------------------------------------------------------------

    def _sheet(self, x, y, z):
        X, Y = np.meshgrid(x, y)
        ok = np.isfinite(z)
        g = pv.StructuredGrid()
        g.points = self.world(np.column_stack([X.ravel(), Y.ravel(), np.where(ok, z, self.bounds[4]).ravel()]))
        g.dimensions = (len(x), len(y), 1)
        g.point_data["elevation"] = np.where(ok, z, np.nan).ravel()
        g.point_data["ok"] = ok.ravel().astype(np.uint8)
        return g.threshold(0.5, scalars="ok", all_scalars=True).extract_surface(algorithm=None)

    def show_surface(self, model, z, ve=None, color="lightblue", opacity=0.45, name="surface", label=""):
        """A gridded surface on the model's nodes, such as the water table."""
        self.remove(name)
        s = self._sheet(model.x, model.y, np.where(model.inside, z, np.nan) if model.inside is not None else z)
        if s.n_cells:
            self._add(name, "", s, color=color, opacity=opacity, smooth_shading=True)
        if label:
            self.message.emit(f"{label}: added to the 3D view.")
        self.plotter.render()

    def show_terrain(self, dem, model=None, ve=None, crs=None):
        from ..dem import sample_on_grid

        self.remove("terrain")
        b = self.bounds
        nx = int(np.clip(np.ptp(b[:2]) / max(np.ptp(b[2:4]), 1) * 160, 60, 260))
        x, y = np.linspace(b[0], b[1], nx), np.linspace(b[2], b[3], 160)
        s = self._sheet(x, y, sample_on_grid(dem, x, y, crs))
        if not s.n_cells:
            self.message.emit("The DEM does not cover the model area: check the coordinate systems.")
            return False
        bar = self._scalar_bar("terrain", "DEM elevation (m)")
        self._add("terrain", "", s, scalars="elevation", cmap="gist_earth", opacity=0.75, smooth_shading=True,
                  scalar_bar_args=bar)
        self.plotter.render()
        return True

    def show_boundary(self, boundary):
        self.remove("boundary")
        for r in boundary.rings:
            q = np.vstack([r, r[:1]])
            z = np.array([self._ground_at(*p) for p in q])
            for zz in (z, np.full(len(q), self.bounds[4])):
                self._add("boundary", "", pv.lines_from_points(self.world(np.column_stack([q, zz]))), color="#C0392B",
                          line_width=2.5, lighting=False)

    def show_constraints(self, constraints, ve=None):
        self.remove("constraints")
        for c in constraints.items:
            z = np.array([self._ground_at(*p) for p in c.xy]) + 0.01 * np.ptp(self.bounds[4:])
            P = self.world(np.column_stack([c.xy, z]))
            col = CONSTRAINT_COLORS[c.kind]
            if c.kind == "thickness" or len(P) < 2:
                self._add("constraints", "", pv.PolyData(P), color=col, point_size=11, render_points_as_spheres=True)
            else:
                P = np.vstack([P, P[:1]]) if c.kind == "absent" else P
                self._add("constraints", "", pv.lines_from_points(P), color=col, line_width=4, lighting=False)
        self.plotter.render()

    def show_pit(self, shell):
        """The floor of an optimised pit."""
        self.remove("pit")
        dug = shell.mined.any(axis=0)
        if not dug.any():
            return
        from scipy.ndimage import binary_dilation

        rim = binary_dilation(dug, np.ones((3, 3), bool))
        s = self._sheet(shell.x, shell.y, np.where(dug, shell.floor, np.where(rim, shell.ground, np.nan)))
        self._add("pit", "", s, color="#D8C3A5", opacity=1.0, smooth_shading=False, show_edges=False, ambient=0.25)
        self.plotter.render()

    # -- block values ----------------------------------------------------------------------------

    def _blocks(self, x, y, z, cell, dz, values, keep):
        """Outer faces of the kept blocks as a surface with the block values."""
        ex = np.r_[x - cell / 2, x[-1] + cell / 2] - self.origin[0]
        ey = np.r_[y - cell / 2, y[-1] + cell / 2] - self.origin[1]
        ez = (np.r_[z - dz / 2, z[-1] + dz / 2] - self.origin[2]) * self.ve
        g = pv.RectilinearGrid(ex, ey, ez)
        g.cell_data["value"] = np.where(keep, values, np.nan).ravel()
        ids = np.flatnonzero(keep.ravel())
        return g.extract_cells(ids).extract_surface(algorithm=None) if len(ids) else None

    def show_property(self, pm, ve=None, lo=None, hi=None, kind="property"):
        """Voxels of a 3D property whose value lies between ``lo`` and ``hi``."""
        v = pm.values
        keep = np.isfinite(v) & (v >= (-np.inf if lo is None else lo)) & (v <= (np.inf if hi is None else hi))
        m = pm.model
        return self._show_blocks(kind, m.x, m.y, m.z, m.cell, m.dz, v, keep, f"{pm.parameter}" + (f" ({pm.unit})" if pm.unit else ""))

    def show_grades(self, gm, element, cutoff=None, unit=""):
        """Blocks of a grade model above a cut-off."""
        v = gm.grades[element]
        keep = gm.mask & np.isfinite(v) & (v >= (-np.inf if cutoff is None else cutoff))
        return self._show_blocks("grade", gm.x, gm.y, gm.z, gm.cell, gm.dz, v, keep,
                                 f"{_label(element)} ({unit})" if unit else _label(element))

    def _show_blocks(self, kind, x, y, z, cell, dz, v, keep, title):
        for k in ("property", "grade"):
            self.remove(k)
        s = self._blocks(x, y, z, cell, dz, v, keep)
        if s is None:
            self.message.emit(f"{title}: no block lies in that range.")
            self.plotter.render()
            return 0
        a, b = np.percentile(v[keep], [2, 98])
        for (kd, _), acts in self.actors.items():  # see the blocks through the units
            if kd == "unit":
                for act in acts:
                    act.SetVisibility(False)
        self._add(kind, "", s, scalars="value", cmap="turbo" if kind == "grade" else "viridis", clim=(a, b if b > a else a + 1),
                  smooth_shading=False, ambient=0.3, scalar_bar_args=self._scalar_bar(kind, title), nan_opacity=0)
        self.plotter.render()
        return int(keep.sum())

    def show_units(self, on: bool = True):
        """Bring the units back after a block view."""
        for (kind, key), acts in self.actors.items():
            if kind == "unit":
                code, _, hz = str(key).partition("#")
                ok = on and self.scene_state.get(("unit", code), {}).get("visible", True) \
                    and (not hz or self.scene_state.get(("horizon", int(hz)), {}).get("visible", True))
                for a in acts:
                    a.SetVisibility(bool(ok))
        self.plotter.render()

    # -- view ------------------------------------------------------------------------------------

    def set_view(self, name: str, render: bool = True):
        if name not in VIEW_DIRS:
            return
        pos, up = VIEW_DIRS[name]
        self.plotter.view_vector(pos, viewup=up)
        self.plotter.reset_camera(render=False)
        self.plotter.camera.zoom(1.08 if self.show_axes_grid else 1.2)      # room for the numbers of the axes
        if render:
            self.plotter.render()

    def _axes(self):
        self.plotter.remove_bounds_axes()
        if not self.show_axes_grid or self.bounds is None:
            return
        lims, counts = zip(*(_round_limits(*self.bounds[k:k + 2], n) for k, n in ((0, 5), (2, 5), (4, 3))))
        b = np.ravel(lims)
        w = self.world([[b[0], b[2], b[4]], [b[1], b[3], b[5]]])
        axes = self.plotter.show_bounds(bounds=(w[0, 0], w[1, 0], w[0, 1], w[1, 1], w[0, 2], w[1, 2]), axes_ranges=list(b),
                                        xtitle="Easting (m)", ytitle="Northing (m)", ztitle="Elevation (m)", grid="back",
                                        location="outer", color=self._ink(), font_size=self.axis_size, fmt="%.0f",
                                        n_xlabels=counts[0], n_ylabels=counts[1], n_zlabels=counts[2], use_3d_text=False,
                                        render=False)
        # Easting and northing meet at a corner of the box: only the northing is written there.
        from vtkmodules.vtkCommonCore import vtkStringArray

        names = vtkStringArray()
        ticks = np.linspace(b[0], b[1], counts[0])
        for i, v in enumerate(ticks):
            names.InsertNextValue(f"{v:.0f}" if 0 < i < len(ticks) - 1 else " ")
        axes.SetAxisLabels(0, names)
        high = vtkStringArray()                    # the lowest elevation sits on the northing at the corner
        for i, v in enumerate(np.linspace(b[4], b[5], counts[2])):
            high.InsertNextValue(f"{v:.0f}" if i else " ")
        axes.SetAxisLabels(2, high)
        self._axis_marks = [np.linspace(b[2 * k], b[2 * k + 1], counts[k]) for k in range(3)], w
        if self._print > 1:             # _write puts the numbers on the finished picture
            for k in range(3):
                empty = vtkStringArray()
                for _ in range(counts[k]):
                    empty.InsertNextValue(" ")
                axes.SetAxisLabels(k, empty)
            axes.SetXTitle(" ")
            axes.SetYTitle(" ")
            axes.SetZTitle(" ")

    def set_axes_grid(self, on: bool):
        self.show_axes_grid = bool(on)
        self._axes()
        self.plotter.render()

    def enable_clip(self, normal: str = "x"):
        """A plane to drag through the model; the cut face is coloured by the units it crosses."""
        from vtkmodules.vtkCommonDataModel import vtkPlane

        if self._clip is not None or self._model is None:
            return
        self._clip = vtkPlane()
        self._clip.SetOrigin(0, 0, 0)
        self._clip.SetNormal(1, 0, 0)
        for (kind, _), acts in self.actors.items():
            if kind in ("unit", "grade", "property"):
                for a in acts:
                    a.mapper.AddClippingPlane(self._clip)

        def moved(n, o):
            if self._clip is None:
                return
            self._clip.SetNormal(*n)
            self._clip.SetOrigin(*o)
            self._cap()

        w = self.world([[self.bounds[0], self.bounds[2], self.bounds[4]], [self.bounds[1], self.bounds[3], self.bounds[5]]])
        self.plotter.add_plane_widget(moved, normal=normal, origin=(0, 0, float(w[:, 2].mean())), factor=1.05,
                                      bounds=(w[0, 0], w[1, 0], w[0, 1], w[1, 1], w[0, 2], w[1, 2]), color=theme.ACCENT,
                                      outline_translation=False, origin_translation=False, implicit=True)
        self._cap()
        self.plotter.render()

    def _cap(self):
        """The cut face: units of the model sampled on the plane."""
        self.remove("cut")
        m = self._model
        if self._clip is None or m is None or ("grade", "") in self.actors or ("property", "") in self.actors:
            return
        n, o = np.array(self._clip.GetNormal(), float), np.array(self._clip.GetOrigin(), float)
        w = self.world([[self.bounds[0], self.bounds[2], self.bounds[4]], [self.bounds[1], self.bounds[3], self.bounds[5]]])
        c = w.mean(axis=0)
        c = c - n * np.dot(c - o, n)
        size = float(np.linalg.norm(w[1] - w[0]))
        res = 260
        p = pv.Plane(center=c, direction=n, i_size=size, j_size=size, i_resolution=res, j_resolution=res)
        q = p.cell_centers().points
        i = np.round((q[:, 0] + self.origin[0] - m.x[0]) / m.cell).astype(int)
        j = np.round((q[:, 1] + self.origin[1] - m.y[0]) / m.cell).astype(int)
        k = np.round((q[:, 2] / self.ve + self.origin[2] - m.z[0]) / m.dz).astype(int)
        ok = (i >= 0) & (i < len(m.x)) & (j >= 0) & (j < len(m.y)) & (k >= 0) & (k < len(m.z))
        u = np.full(len(q), -1)
        u[ok] = m.lith[k[ok], j[ok], i[ok]]
        hidden = [a for a, code in enumerate(m.codes) if not self.scene_state.get(("unit", code), {}).get("visible", True)]
        ids = np.flatnonzero((u >= 0) & ~np.isin(u, hidden))
        if not len(ids):
            return
        s = p.extract_cells(ids).extract_surface(algorithm=None)
        table = (np.array([render.rgb(self._legend.get(code).color) for code in m.codes]) * 255).astype(np.uint8)
        s.cell_data["rgb"] = table[u[ids]]
        self._add("cut", "", s, scalars="rgb", rgb=True, lighting=False, show_scalar_bar=False)

    def disable_clip(self):
        if self._clip is None:
            return
        for acts in self.actors.values():
            for a in acts:
                a.mapper.RemoveAllClippingPlanes()
        self._clip = None
        self.remove("cut")
        self.plotter.clear_plane_widgets()
        self.plotter.render()

    def screenshot(self, path, width_mm: float | None = None, dpi: int = 300, text_pt: float = 9, view: str | None = None,
                   legend: bool = True):
        """Save the scene. With ``width_mm`` the picture has exactly that width at ``dpi`` and labels of ``text_pt``."""
        from PIL import Image

        if width_mm:
            px = int(round(width_mm / 25.4 * dpi))
            shown = min(px, 8000)          # larger than most graphics cards can draw: enlarged afterwards
            img = Image.fromarray(self._render(shown, text_pt / 72 * dpi * shown / px, view))
            if legend and self.legend.items and self.legend.enabled_bar:
                img = self._with_legend(img, width_mm / 25.4, text_pt)
            if shown != px:
                img = img.resize((px, round(px * img.height / img.width)), Image.LANCZOS)
        else:
            img = Image.fromarray(self.plotter.screenshot(return_img=True))
        path = Path(path)
        img = img.convert("RGB")
        ext = path.suffix.lower()
        kw = {"quality": 95} if ext in (".jpg", ".jpeg") else {"compression": "tiff_lzw"} if ext in (".tif", ".tiff") else {}
        img.save(path, dpi=(dpi, dpi), **kw)
        return img.size

    def _with_legend(self, img, width_in: float, text_pt: float):
        """The picture with the units in it and their colours in a row below."""
        import matplotlib.pyplot as plt
        from matplotlib.patches import Patch
        from PIL import Image

        from ..style import publication_style

        shown = [it for it in self.legend.items if getattr(it, "visible", True)]
        if not shown:
            return img
        paper = "#%02x%02x%02x" % img.convert("RGB").getpixel((2, img.height - 3))
        with publication_style():
            cols = 3 if width_in > 5 else 2
            high = (0.2 + 0.021 * text_pt * -(-len(shown) // cols))
            fig = plt.figure(figsize=(width_in, high), dpi=img.width / width_in, facecolor=paper)
            fig.legend(handles=[Patch(fc=it.color, ec="black", lw=0.5, label=it.name) for it in shown], loc="center",
                       ncols=cols, frameon=False, fontsize=text_pt, labelcolor=self._ink())
            fig.canvas.draw()
            strip = Image.fromarray(np.asarray(fig.canvas.buffer_rgba())).convert("RGB")
            plt.close(fig)
        out = Image.new("RGB", (img.width, img.height + strip.height), paper)
        out.paste(img, (0, 0))
        out.paste(strip.resize((img.width, strip.height)), (0, img.height))
        return out

    def _write(self, img, text_px: float):
        """Coordinates and borehole names on a printed picture, in the typeface of the figures.

        Each name has a light ground and a line to its hole, and keeps clear of the others."""
        import matplotlib.pyplot as plt
        from PIL import Image

        from ..style import publication_style

        high, wide = img.shape[:2]
        ren = self.plotter.renderer

        def page(points):
            out = []
            for q in np.atleast_2d(np.asarray(points, float)):
                ren.SetWorldPoint(*q, 1.0)
                ren.WorldToDisplay()
                out.append(ren.GetDisplayPoint()[:2])
            return np.array(out)

        paper = tuple(img[-1, 0, :3] / 255)
        em, ink = text_px, self._ink()
        size = em * 72 / 100
        with publication_style():
            fig = plt.figure(figsize=(wide / 100, high / 100), dpi=100)
            fig.patch.set_alpha(0)
            ax = fig.add_axes([0, 0, 1, 1])
            ax.set(xlim=(0, wide), ylim=(0, high))
            ax.axis("off")
            if self.show_axes_grid and self.bounds is not None:
                marks, w = self._axis_marks
                middle = page([w.mean(axis=0)])[0]
                for k, name in enumerate(("Easting (m)", "Northing (m)", "Elevation (m)")):
                    edges = []
                    for u in (0, 1):
                        for v in (0, 1):
                            ends = np.empty((2, 3))
                            ends[:, k] = w[:, k]
                            ends[:, (k + 1) % 3], ends[:, (k + 2) % 3] = w[u, (k + 1) % 3], w[v, (k + 2) % 3]
                            edges.append((page(ends), ends))
                    if k == 2:                       # elevations at the left, coordinates along the lower edges
                        flat, ends = min(edges, key=lambda e: e[0][:, 0].mean())
                    else:
                        flat, ends = min(edges, key=lambda e: e[0][:, 1].mean())
                    along = flat[1] - flat[0]
                    length = np.hypot(*along)
                    if length < 6 * em:              # seen end on
                        continue
                    out = np.array([along[1], -along[0]]) / length
                    if np.dot(out, flat.mean(axis=0) - middle) < 0:
                        out = -out
                    n = len(marks[k])
                    texts = [f"{m:.0f}" for m in marks[k]]
                    reach = 0.0
                    for t, text in zip(np.linspace(0, 1, n), texts):
                        half = np.array([0.25 * em * len(text), 0.45 * em])          # half the size of the number
                        gap = 0.5 * em + abs(out) @ half
                        reach = max(reach, gap + abs(out) @ half)
                        if (k < 2 and t in (0, 1)) or (k == 2 and t == 0):          # corners belong to two axes
                            continue
                        at = page([ends[0] + t * (ends[1] - ends[0])])[0]
                        ax.plot(*np.array([at, at + out * 0.35 * em]).T, color=ink, lw=size * 0.06)
                        ax.text(*(at + out * gap), text, fontsize=size * 0.85, color=ink, ha="center", va="center")
                    turn = (np.degrees(np.arctan2(along[1], along[0])) + 90) % 180 - 90
                    turn += 180 if k == 2 and turn < 0 else 0        # elevations read upwards
                    ax.text(*(flat.mean(axis=0) + out * (reach + 1.0 * em)), name, fontsize=size, color=ink, ha="center",
                            va="center", rotation=turn, rotation_mode="anchor")
            tags = [t for t in getattr(self, "_tags", [])
                    if self.scene_state.get(("borehole", t[0]), {}).get("visible", True)]
            if tags and getattr(self, "_want_labels", True):
                tops = page([t[1] for t in tags])
                lines = []
                for (kind, _), acts in self.actors.items():
                    if kind == "boundary":
                        for a in acts:
                            c = page(a.mapper.dataset.points)
                            lines.append(c)
                lines = np.concatenate(lines) if lines else np.empty((0, 2))
                if len(lines) > 1:                   # points close enough together along the outline to be felt
                    steps = np.linspace(0, 1, 40)[:, None, None]
                    lines = (lines[:-1] + steps * np.diff(lines, axis=0)).reshape(-1, 2)
                boxes = []
                for i in np.argsort(-tops[:, 1]):
                    name, at = str(tags[i][0]), tops[i]
                    half = np.array([0.29 * em * len(name) + 0.25 * em, 0.62 * em])
                    best = None
                    for up in (1.3, 2.1, 3.0, 4.0):
                        for side in (0, 0.7, -0.7, 1.5, -1.5):
                            c = at + np.array([side * half[0], up * em])
                            cost = 0.35 * up + 0.3 * abs(side)
                            cost += 8 * sum(np.all(np.abs(c - b) < half + h) for b, h in boxes)
                            cost += 3 * int(np.any(np.all(np.abs(tops - c) < half, axis=1)))
                            cost += 2 * int(len(lines) and np.any(np.all(np.abs(lines - c) < half, axis=1)))
                            if best is None or cost < best[0]:
                                best = (cost, c)
                    c = best[1]
                    boxes.append((c, half))
                    ax.plot([at[0], c[0]], [at[1], c[1]], color=ink, lw=size * 0.07, zorder=3)
                    ax.plot(*at, "o", ms=size * 0.28, color=ink, zorder=3)
                    ax.text(*c, name, fontsize=size * 0.95, color=ink, ha="center", va="center_baseline", zorder=5,
                            bbox=dict(boxstyle="round,pad=0.18", fc=(*paper, 0.92), ec=ink, lw=size * 0.045))
            fig.canvas.draw()
            over = Image.fromarray(np.asarray(fig.canvas.buffer_rgba())).resize((wide, high))
            plt.close(fig)
        base = Image.fromarray(img[..., :3]).convert("RGBA")
        return np.asarray(Image.alpha_composite(base, over).convert("RGB"))

    def preview(self, path, size=(1300, 760)):
        """A small picture of the ground with one corner taken out, on a clear background, for the Start page."""
        from PIL import Image

        from ..solid import build_solids

        m, legend, project = self._model, self._legend, self._model.project
        solids = build_solids(m, 1.0, "sw", per_horizon=getattr(m, "kind", "") == "horizon")
        wide = max(np.ptp(self.bounds[:2]), np.ptp(self.bounds[2:4]), 1.0)
        up = 0.27 * wide / max(np.ptp(self.bounds[4:]), 1.0)
        p = pv.Plotter(off_screen=True, window_size=size, lighting="none")
        try:
            def world(xyz):
                return (np.asarray(xyz, float).reshape(-1, 3) - self.origin) * [1, 1, up]
            for s in solids:
                mesh = solid_to_mesh(s, split=getattr(m, "kind", "") == "horizon")
                mesh.points = world(mesh.points)
                p.add_mesh(mesh, color=render.enhance(legend.get(s.code).color, 1.15, 1.04), ambient=0.42, diffuse=0.68, specular=0.04,
                           smooth_shading=True, split_sharp_edges=False)
            r = wide / 190
            for bh in project:
                if not (np.isfinite(bh.x) and np.isfinite(bh.y)) or bh.depth <= 0:
                    continue
                z = bh.elevation if bh.has_elevation else self._ground_at(bh.x, bh.y)
                top, foot = world([[bh.x, bh.y, z], [bh.x, bh.y, z - bh.depth]])
                p.add_mesh(pv.Tube(pointa=foot, pointb=top + [0, 0, 2 * r], radius=r * 0.62, n_sides=16), color="#FFFFFF", lighting=False)
                p.add_mesh(pv.Cylinder(center=top + [0, 0, 1.8 * r], direction=(0, 0, 1), radius=2.7 * r, height=1.6 * r, resolution=40),
                           color=theme.ORANGE, ambient=0.6, diffuse=0.5)
            p.add_light(pv.Light(position=(-0.4, 0.9, 1.2), focal_point=(0, 0, 0), intensity=0.95, light_type="camera light"))
            p.add_light(pv.Light(position=(1.2, 0.2, 0.6), focal_point=(0, 0, 0), intensity=0.35, light_type="camera light"))
            p.view_vector((-0.72, -1.25, 0.72), viewup=(0, 0, 1))
            p.reset_camera(render=False)
            p.camera.zoom(1.25)
            p.enable_anti_aliasing("ssaa")
            img = Image.fromarray(p.screenshot(return_img=True, transparent_background=True)).convert("RGBA")
            img.crop(img.getbbox()).save(path)
        finally:
            p.close()

    def _render(self, width: int, text_px: float, view: str | None = None):
        """The scene drawn again off screen, ``width`` pixels wide, with text and lines to match."""
        screen, sizes = self.plotter, (self.label_size, self.axis_size)
        w, h = screen.window_size
        k = width / w
        tall = round(h * k) if not view or view == "current" else round(width * 0.8)      # trimmed again below
        big = pv.Plotter(off_screen=True, window_size=(width, max(1, tall)), lighting="none")
        try:
            self.plotter, self.label_size, self.axis_size = big, max(6, round(text_px)), max(6, round(text_px * 0.8))
            self._print = max(k, 1.001)
            try:
                big.enable_anti_aliasing("msaa", multi_samples=4)
            except Exception:  # noqa: BLE001 - some drivers have none
                pass
            self.apply_theme(render=False)
            self._lights()
            bars = {t.split(":", 1)[0]: t.split(":", 1)[1] for t in self._bars}
            for (kind, _), acts in self.actors.items():
                for a in acts:
                    if not a.GetVisibility():
                        continue
                    m = pv.DataSetMapper()
                    m.ShallowCopy(a.mapper)
                    m.dataset = a.mapper.dataset
                    b = pv.Actor(mapper=m, prop=a.prop.copy())
                    b.prop.line_width, b.prop.point_size = a.prop.line_width * k, a.prop.point_size * k
                    if a.texture is not None:
                        t = pv.Texture(a.texture.to_array())
                        t.repeat, t.interpolate = True, True
                        b.texture = t
                    big.add_actor(b, reset_camera=False, render=False)
                    if kind in bars:
                        big.add_scalar_bar(mapper=m, **dict(_bar(bars[kind]), color=self._ink(), font_family="times", title_font_size=round(text_px),
                                                            label_font_size=round(text_px * 0.9)))
            self._axes()
            self._labels()
            if view and view != "current":
                self.set_view(view, render=False)
                for _ in range(3):       # fill the page but leave a margin for the text
                    small = big.screenshot(return_img=True)[::8, ::8].astype(int)
                    ink = np.abs(small - small[-1, 0]).sum(axis=2) > 24
                    fit = [0.80 * n / 2 / max(np.abs(np.flatnonzero(ink.any(axis=1 - ax)) - n / 2).max(), 1)
                           for ax, n in enumerate(small.shape[:2]) if ink.any()]
                    if not fit or 0.98 < min(fit) < 1.03:
                        break
                    big.camera.zoom(float(np.clip(min(fit), 0.6, 2.5)))
                    big.render()
            else:
                big.camera_position = screen.camera_position
                big.camera.view_angle = screen.camera.view_angle
                big.camera.parallel_projection = screen.camera.parallel_projection
                big.renderer.ResetCameraClippingRange()
            img = self._write(big.screenshot(return_img=True), text_px)
            used = np.flatnonzero((np.abs(img.astype(int) - img[-1, 0]).sum(axis=2) > 24).any(axis=1))
            if view and view != "current" and len(used):                       # and no empty bands above and below
                pad = round(text_px)
                img = img[max(0, used[0] - pad):used[-1] + pad]
            return img
        finally:
            self.plotter, (self.label_size, self.axis_size) = screen, sizes
            self._print = 1.0
            big.close()
