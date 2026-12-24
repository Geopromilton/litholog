"""The Sections page: a list of cross-sections, lines drawn on the plan, measuring and notes."""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox

from . import dialogs as dl
from .panels import relief


class SectionTools:
    """Part of the main window. ``self.sections``: [{name, ids or line, notes}], saved with the project."""

    # -- the list ----------------------------------------------------------------------------------

    def _next_name(self) -> str:
        used = {s["name"] for s in self.sections}
        for k in range(26 * 26):
            a = chr(65 + k % 26) + (str(k // 26) if k >= 26 else "")
            if f"{a}-{a}'" not in used:
                return f"{a}-{a}'"
        return f"Section {len(self.sections) + 1}"

    def _with_logs(self):
        """Boreholes that can stand in a section: placed and logged."""
        p = self.project
        b = p.boreholes.dropna(subset=["x", "y"])
        return b[b["borehole_id"].isin(set(p.lithology["borehole_id"]))]

    def _line_of(self, s):
        """The section line of an entry, with the boreholes on it."""
        from ..section import along_line, through_boreholes

        width = self.sec_settings.corridor.value()
        if s.get("line"):
            b = self._with_logs()
            if not width:
                width = 0.10 * max(np.ptp(b["x"].to_numpy(float)), np.ptp(b["y"].to_numpy(float)), 1.0)
            line = along_line(self.project, [tuple(q) for q in s["line"]], width / 2, s["name"])
        else:
            line = through_boreholes(self.project, s["ids"], name=s["name"])
            if width:
                line = along_line(self.project, line.vertices, width / 2, s["name"])
        logged = set(self._with_logs()["borehole_id"])
        line.stations = [st for st in line.stations if st.id in logged]
        if len(line.stations) < 2:
            raise ValueError("Fewer than two logged boreholes lie on this line. Widen the corridor or draw another line.")
        return line

    def start_sections(self):
        """The first visit to the page: a section between the two boreholes farthest apart."""
        b = self._with_logs()
        if self.sections or len(b) < 2:
            return
        xy = b[["x", "y"]].to_numpy(float)
        d = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])
        i, k = np.unravel_index(int(np.argmax(d)), d.shape)
        if d[i, k] <= 0:
            return
        ends = sorted((tuple(map(float, xy[i])), tuple(map(float, xy[k]))))
        clean = not self.is_modified()
        self.sections.append({"name": "A-A'", "line": [list(q) for q in ends]})
        self.show_section(0)
        if clean:                              # nothing of the user's to save
            self._saved_key = self._state_key()

    def show_section(self, k: int | None = None):
        """Draw a section of the list."""
        from ..section import section_figure

        k = self._sec_now if k is None else k
        if self.project is None or not 0 <= k < len(self.sections):
            return False
        s, v = self.sections[k], self.sec_settings.values()
        try:
            line = self._line_of(s)
            model = self.model if v["source"] == "model" else None
            if v["source"] == "model" and model is None:
                self.log("There is no 3D model yet, so the layers are joined between the boreholes.")

            def make():
                return section_figure(self.project, line, legend=self.project.legend, ve=v["ve"], page=v["page"], title=self._title(),
                                      datum=v["datum"], model=model, hide=tuple(v["hide"]), opacity=v["opacity"] / 100, plan=v["plan"],
                                      notes=[tuple(n) for n in s.get("notes", [])])
            self._show_doc(self.doc_sec, make)
        except ValueError as e:
            QMessageBox.information(self, "Section", str(e))
            return False
        self._sec_now = k
        self._refresh_sections(line)
        self.log(f"Section {s['name']}: {len(line.stations)} boreholes, {line.length:,.0f} m.")
        return True

    def _refresh_sections(self, line=None):
        """The list, the plan and the boreholes beside the drawing."""
        now = self._sec_now if 0 <= self._sec_now < len(self.sections) else -1
        lines = []
        for k, s in enumerate(self.sections):
            try:
                ln = line if line is not None and k == now else self._line_of(s)
                lines.append((s["name"], ln.vertices, [st.id for st in ln.stations]))
            except (ValueError, KeyError):
                lines.append((s["name"], [tuple(q) for q in s.get("line", [])], []))
        at = [(st.id, st.offset) for st in line.stations] if line is not None else []
        self.sec_list.show_sections([s["name"] for s in self.sections], now, at)
        self.sec_list.plan.set_lines(lines, now)

    def _fill_plan(self):
        """Boreholes, study area and the shape of the ground for the plan."""
        plan = self.sec_list.plan
        if self.project is None:
            plan.set_data([])
            plan.set_lines([], -1)
            return
        b = self.project.boreholes.dropna(subset=["x", "y"])
        holes = list(zip(b["borehole_id"], b["x"].astype(float), b["y"].astype(float)))
        rings = [np.asarray(r)[:: max(1, len(r) // 400)].tolist() for r in self.boundary.rings] if self.boundary is not None else []
        image = box = None
        if len(b) > 1 and (self.dem is not None or self.model is not None):
            x0, x1, y0, y1 = b["x"].min(), b["x"].max(), b["y"].min(), b["y"].max()
            pad = 0.6 * max(x1 - x0, y1 - y0, 1.0)
            if self.dem is not None:
                from ..dem import sample_on_grid

                gx, gy = np.linspace(x0 - pad, x1 + pad, 170), np.linspace(y0 - pad, y1 + pad, 170)
                try:
                    z = np.asarray(sample_on_grid(self.dem, gx, gy, crs=self.project.crs or None), float)
                    inside = z[(gy >= y0) & (gy <= y1)][:, (gx >= x0) & (gx <= x1)]
                    if inside.size and np.isfinite(inside).mean() > 0.97:         # a relief that stops short looks wrong
                        i, j = np.flatnonzero(np.isfinite(z).any(axis=1)), np.flatnonzero(np.isfinite(z).any(axis=0))
                        z = z[i[0]:i[-1] + 1, j[0]:j[-1] + 1]
                        image, box = relief(z, gx[j[0]], gx[j[-1]], gy[i[0]], gy[i[-1]]), (gx[j[0]], gx[j[-1]], gy[i[0]], gy[i[-1]])
                except (ValueError, TypeError) as e:
                    self.log(f"The plan has no relief: {e}")
            if image is None and self.model is not None and self.model.ground is not None:
                m, h = self.model, self.model.cell / 2
                box = (m.x[0] - h, m.x[-1] + h, m.y[0] - h, m.y[-1] + h)
                image = relief(m.ground, *box)
        plan.set_data(holes, rings, image, box)

    # -- commands ------------------------------------------------------------------------------------

    def new_section(self):
        """Choose boreholes in order along the line."""
        if not self.need_project():
            return
        dlg = dl.SectionDialog(self.project, self, name=self._next_name())
        if dlg.exec() == QDialog.Accepted:
            v = dlg.values()
            self.draw_section(v["ids"], v["name"])

    def draw_section(self, ids, name=None):
        """Add a section through these boreholes, or replace the one of that name, and draw it."""
        self._put_section({"name": name or self._next_name(), "ids": [str(i) for i in ids]})

    def _put_section(self, s):
        k = next((i for i, o in enumerate(self.sections) if o["name"] == s["name"]), len(self.sections))
        before = list(self.sections)
        self.sections[k:k + 1] = [s]
        if not self.show_section(k):
            self.sections[:] = before

    def draw_line(self, on: bool):
        """Drag a line on the plan at the left."""
        self.sec_list.plan.set_drawing(bool(on) and self.project is not None)
        if on and self.need_project():
            self.show_page("Sections")
            self.sec_list.group2.head.setChecked(True)
            self.log("Drag a line on the plan at the left. The boreholes in the corridor are brought onto it.")
        elif on:
            self.ribbon.buttons["drawline"].setChecked(False)

    def _line_drawn(self, line):
        self.ribbon.buttons["drawline"].setChecked(False)
        self.sec_list.plan.set_drawing(False)
        self._put_section({"name": self._next_name(), "line": [list(q) for q in line]})

    def edit_section(self):
        """Change the boreholes of the section on show."""
        if not self.need_project():
            return
        if not 0 <= self._sec_now < len(self.sections):
            self.new_section()
            return
        s = self.sections[self._sec_now]
        ids = s.get("ids") or [st.id for st in self._line_of(s).stations]
        dlg = dl.SectionDialog(self.project, self, ids=ids, name=s["name"])
        if dlg.exec() == QDialog.Accepted:
            v = dlg.values()
            old = dict(s)
            self.sections[self._sec_now] = {"name": v["name"], "ids": v["ids"], "notes": s.get("notes", [])}
            if not self.show_section():
                self.sections[self._sec_now] = old

    def rename_section(self, k):
        name, ok = QInputDialog.getText(self, "Rename the section", "Name, such as A-A':", text=self.sections[k]["name"])
        if ok and name.strip():
            self.sections[k]["name"] = name.strip()
            self.show_section(k)

    def remove_section(self, k):
        self.sections.pop(k)
        if self.sections:
            self.show_section(min(k, len(self.sections) - 1))
        else:
            self._sec_now = -1
            self._redo.pop(self.doc_sec, None)
            self.doc_sec.clear()
            self._refresh_sections()

    def _sections_changed(self):
        """A setting of the panel was changed."""
        if self.sections and self.doc_sec.filled:
            self.show_section()

    # -- measuring and notes ---------------------------------------------------------------------------

    def _pointing(self, key, on, tool):
        """Give the mouse to a tool of the drawing, or take it back."""
        for k in ("measure", "note", "map_measure"):
            if k in self.ribbon.buttons:
                self.ribbon.buttons[k].setChecked(bool(on) and k == key)
        doc = self.docs.currentWidget()
        for d in (self.doc_sec, self.doc_map):
            d.set_tool(None)
            if not on or d is not doc:
                d.overlay()
        if on and getattr(getattr(doc, "figure", None), "main_ax", None) is not None:
            doc.set_tool(tool)
            return True
        if on:
            self.ribbon.buttons[key].setChecked(False)
            QMessageBox.information(self, "LithoLog Studio", "Draw a section or map first.")
        return False

    def measure(self, on):
        """Drag from one point to another on the drawing."""
        first = []

        def tool(kind, x, y):
            doc = self.docs.currentWidget()
            if kind == "press":
                first[:] = [(x, y)]
                doc.overlay()
            elif first:
                doc.overlay([first[0], (x, y)], self.measured(doc.figure, first[0], (x, y)))
                if kind == "release":
                    self.log("Measured: " + self.measured(doc.figure, first.pop(), (x, y)).replace("\n", ", "))
        key = "map_measure" if self.docs.currentWidget() is self.doc_map else "measure"
        if self._pointing(key, on, tool):
            self.log("Drag from one point to the other.")

    @staticmethod
    def measured(fig, a, b) -> str:
        """Distance and dip on a section, distance and bearing on a map; the exaggeration is taken out."""
        dx, dy = b[0] - a[0], b[1] - a[1]
        if fig.kind == "section":
            dip = math.degrees(math.atan2(abs(dy), abs(dx))) if dx or dy else 0.0
            return f"Along {abs(dx):,.1f} m\nVertical {abs(dy):,.1f} m\nTrue length {math.hypot(dx, dy):,.1f} m\nApparent dip {dip:.1f}°"
        return f"Distance {math.hypot(dx, dy):,.1f} m\nBearing {math.degrees(math.atan2(dx, dy)) % 360:.1f}°"

    def add_note(self, on):
        """Click on the section and type a note."""
        def tool(kind, x, y):
            if kind != "press":
                return
            self._pointing("note", False, None)
            text, ok = QInputDialog.getText(self, "Note on the section", "Text:")
            if ok and text.strip():
                self.sections[self._sec_now].setdefault("notes", []).append([round(x, 2), round(y, 2), text.strip()])
                self.show_section()
        if self._pointing("note", on, tool):
            self.log("Click the point the note belongs to.")

    def clear_notes(self):
        if 0 <= self._sec_now < len(self.sections) and self.sections[self._sec_now].pop("notes", None):
            self.show_section()
