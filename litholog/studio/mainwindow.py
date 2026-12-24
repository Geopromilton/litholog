"""Main window of LithoLog Studio: the frame, project tree, properties, project files and the 3D model.

The commands live in three mixins: analysis.py (groundwater, properties, chemistry, validation),
mining.py (grades, pit, earthworks, surveys, wells, geotechnics) and output.py (saving and exporting).
"""

from __future__ import annotations

import copy
import json
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd
from PySide6.QtCore import QSettings, QSize, Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSplitter,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..paths import crash_log_path
from . import dialogs as dl
from . import theme
from .analysis import AnalysisTools
from .chemdoc import ChemDoc
from .dialogs import MAP_KINDS, swatch  # noqa: F401 - MAP_KINDS is part of this module's interface
from .gradedoc import GradeDoc
from .logo import app_icon
from .mining import MiningTools
from .output import OutputTools
from .panels import BoreholeList, LogSettings, SectionList, SectionSettings
from .sections import SectionTools
from .shell import Commands, Documents, Menu, Palette, SidePanel, TopBar
from .startpage import HomePanel, StartPage, recent, remember, thumbnail_path
from .viewer3d import Viewer3D
from .widgets import EmptyPage, FigureDoc, Job

DATA = Path(__file__).resolve().parents[1] / "data"
DEMO = DATA / "sample_project.xlsx"
PAGES = ("Home", "Boreholes", "Sections", "Maps", "3D Model", "Analysis", "View")
TUTORIAL = DATA / "tutorial"
OLD_DATUM = {"ground": "depth", "sea_level": "elevation"}     # names in project files of earlier versions


def _log_crash(exc_type, exc_val, tb):
    """Keep unexpected errors in the crash log, and tell the user instead of failing silently."""
    try:
        with open(crash_log_path(), "a", encoding="utf-8") as f:
            f.write(f"\n--- EXCEPTION AT {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
            traceback.print_exception(exc_type, exc_val, tb, file=f)
    except OSError:
        pass
    sys.__excepthook__(exc_type, exc_val, tb)
    for w in QApplication.topLevelWidgets() if QApplication.instance() else []:
        if isinstance(w, MainWindow):
            w.log(f"Error: {exc_type.__name__}: {exc_val} (details in {crash_log_path()})")


sys.excepthook = _log_crash


def _sync_parent(item):
    """Tick of a group item from its children, without touching the children."""
    states = {item.child(k).checkState(0) for k in range(item.childCount())}
    item.setCheckState(0, states.pop() if len(states) == 1 else Qt.PartiallyChecked)


class MainWindow(AnalysisTools, MiningTools, OutputTools, SectionTools, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"LithoLog Studio {__version__}")
        self.setWindowIcon(app_icon())
        self.resize(1680, 980)
        self.pool = QThreadPool.globalInstance()
        from ..grid import Interp

        self.interp = Interp(method="idw")
        self.project = None
        self.project_path = None
        self._saved_key = None
        self._job = None
        self._redo = {}                  # page -> function that draws its figure again
        self._reset()

        self.well_of = self._log_of = None    # the borehole of the well and of the strip log on show
        self._listed = None              # the entry of this project in the list of recent projects
        self._build_commands()
        self._build_documents()
        self._build_explorer()
        self._build_properties()
        self._build_frame()
        self._build_status()
        self._later = QTimer(self)       # one redraw after a run of changes to a spin box
        self._later.setSingleShot(True)
        self._later.setInterval(200)
        self._later.timeout.connect(self.redraw)

        QShortcut(QKeySequence("Ctrl+K"), self).activated.connect(self.search)
        QShortcut(QKeySequence("F1"), self).activated.connect(self.show_manual)
        for n, page in enumerate(PAGES, 1):
            QShortcut(QKeySequence(f"Alt+{n}"), self).activated.connect(lambda p=page: self.show_page(p))
        QShortcut(QKeySequence.Save, self).activated.connect(self.save_project)
        QShortcut(QKeySequence.Open, self).activated.connect(self.open_project)
        QShortcut(QKeySequence("Ctrl+Shift+S"), self).activated.connect(lambda: self.save_project(save_as=True))
        self.log(f"LithoLog Studio {__version__} ready. Open borehole data (Home, Import borehole data) or the tutorial project.")

    def _reset(self):
        """Forget everything that belongs to the open project."""
        self.boundary = self.model = self.dem = self.constraints = self.wells = None
        self.grades = self.pit = self.property = self.solids = None
        self.data_path = self.legend_path = self.boundary_path = self.dem_path = None
        self.constraints_path = self.wells_path = self.chemistry_path = None
        self.las_files = []
        self.layer_edits = {}            # code -> name, color and pattern changed in the Studio
        self.layer_state = {}            # code -> visible and opacity
        self.hz_state = {}
        self._collars = None             # elevations as read, so that rectifying them can be undone
        self._current_map = None
        self.sections, self._sec_now = [], -1
        self._redo.clear()

    def _build_commands(self):
        """The tools of each page. A tool is (key, icon, name, function, can be ticked); a key alone repeats a tool."""
        r = self.ribbon = Commands()
        r.strip("Home", [
            ("proj_save", "mdi6.content-save-outline", "Save project", self.save_project),
            ("proj_saveas", "mdi6.content-save-edit-outline", "Save as", lambda: self.save_project(save_as=True)),
            ("proj_open", "mdi6.folder-open-outline", "Open project", self.open_project),
            ("open", "mdi6.file-import-outline", "Import boreholes", self.open_data),
            ("legend", "mdi6.palette-outline", "Legend file", self.open_legend),
            ("boundary", "mdi6.vector-polygon", "Boundary", self.open_boundary),
            Menu("Terrain", "mdi6.terrain", [
                ("dem", "mdi6.terrain", "Open an elevation model", self.open_dem),
                ("demget", "mdi6.cloud-download-outline", "Download Copernicus 30 m elevations", self.download_dem)]),
            ("demo", "mdi6.school-outline", "Tutorial project", self.open_demo),
        ], export=("Export", [
            ("dossier", "mdi6.folder-zip-outline", "Project dossier", self.export_project_dossier),
            ("savedata", "mdi6.microsoft-excel", "Data workbook", self.save_data),
        ]))
        r.strip("Boreholes", [
            ("import", "mdi6.file-import-outline", "Import data", self.open_data),
            ("validate", "mdi6.check-circle-outline", "Validate", self.validate),
            ("log", "mdi6.text-box-outline", "Strip log", self.show_striplog),
            ("casing", "mdi6.pipe", "Well casing", self.dialog_construction),
            ("survey", "mdi6.vector-curve", "3D survey", self.dialog_survey),
            ("spt", "mdi6.hammer", "SPT N60", self.dialog_spt),
            ("rqd", "mdi6.view-sequential-outline", "RQD", self.dialog_rqd),
            ("uscs", "mdi6.grain", "USCS soil", self.dialog_uscs),
            ("las", "mdi6.chart-bell-curve", "LAS curves", self.open_las),
        ], export=("Export PDF", [
            ("pdf", "mdi6.file-pdf-box", "This page as PDF or SVG", self.save_page),
            ("logs", "mdi6.file-multiple-outline", "All strip logs in one PDF", self.export_all_logs),
            ("shot", "mdi6.image-outline", "Picture of a set size", self.save_image),
        ]))
        r.strip("Sections", [
            ("section", "mdi6.plus", "New section", self.new_section),
            ("drawline", "mdi6.vector-line", "Draw line", self.draw_line, True),
            ("editsec", "mdi6.pencil-outline", "Edit boreholes", self.edit_section),
            ("fence", "mdi6.fence", "Fence diagram", self.show_fence),
            ("measure", "mdi6.ruler", "Measure", self.measure, True),
            ("note", "mdi6.comment-text-outline", "Annotate", self.add_note, True),
            ("clearnotes", "mdi6.comment-remove-outline", "Clear notes", self.clear_notes),
        ], export=("Export PDF", ["pdf", "shot"]))
        r.strip("Maps", [
            ("map", "mdi6.plus", "New map", self.new_map),
            ("map_measure", "mdi6.ruler", "Measure", self.measure, True),
        ], export=("Export map", [
            "pdf", "shot", None,
            ("asc", "mdi6.grid", "Grid (.asc)", self.export_grid),
            ("surpac_str", "mdi6.vector-polyline", "Surpac strings (.str)", self.dialog_surpac_str),
            ("surpac_dtm", "mdi6.vector-triangle", "Surpac surface (.dtm)", self.dialog_surpac_dtm),
        ]))
        r.strip("3D Model", [
            ("build", "mdi6.cube-outline", "Build model", self.build_model),
            ("clip", "mdi6.box-cutter", "Cut plane", self.toggle_clip, True),
            Menu("Look from", "mdi6.rotate-3d-variant", [
                ("v_iso", "mdi6.axis-arrow", "South-west, oblique", lambda: self.view("iso_sw")),
                ("v_ne", "mdi6.rotate-3d-variant", "North-east, oblique", lambda: self.view("iso_ne")),
                ("v_top", "mdi6.arrow-collapse-down", "Top", lambda: self.view("top")),
                ("v_front", "mdi6.arrow-up-bold-box-outline", "Front", lambda: self.view("front")),
                ("v_back", "mdi6.arrow-down-bold-box-outline", "Back", lambda: self.view("back")),
                ("v_left", "mdi6.arrow-right-bold-box-outline", "Left side", lambda: self.view("left")),
                ("v_right", "mdi6.arrow-left-bold-box-outline", "Right side", lambda: self.view("right"))]),
            ("layers", "mdi6.layers-edit", "Layers", lambda: self.layer_properties()),
            Menu("Horizons", "mdi6.layers-outline", [
                ("influence", "mdi6.tune-variant", "Influence of the boreholes", self.influence_settings),
                ("constraints", "mdi6.vector-polyline-edit", "Constraints", self.load_constraints)]),
            Menu("Mining", "mdi6.pickaxe", [
                ("blk", "mdi6.cube-unfolded", "Block model", self.dialog_block_model),
                ("gt", "mdi6.chart-areaspline", "Grade and tonnage", self.dialog_grade_tonnage),
                ("comp", "mdi6.chart-bar", "Compositing", self.dialog_composite),
                ("pit", "mdi6.stairs-down", "Ultimate pit", self.dialog_pit),
                ("cutfill", "mdi6.ruler-square", "Cut and fill", self.dialog_cut_fill)]),
            ("units", "mdi6.format-paint", "Lithology view", self.show_units),
        ], export=("Export model", [
            "shot",
            ("html", "mdi6.web", "3D web page", self.export_html),
            ("mesh", "mdi6.cube-send", "Solids (OBJ, STL)", self.export_meshes),
            ("vtk", "mdi6.database-export-outline", "ParaView", self.export_vtk),
            ("dxf", "mdi6.drawing", "AutoCAD DXF", self.export_dxf),
            ("kmz", "mdi6.google-earth", "Google Earth", self.export_kmz_action),
            ("csv", "mdi6.table-arrow-right", "Volumes", self.export_volumes),
        ]))
        r.strip("Analysis", [
            ("chem", "mdi6.flask-outline", "Hydrochemistry", self.hydrochemistry),
            ("aquifer", "mdi6.water-outline", "Aquifer and storage", self.aquifer),
            ("recharge", "mdi6.weather-pouring", "Recharge", self.recharge),
            ("prop", "mdi6.chart-bubble", "Property model", self.property_model),
            ("strat", "mdi6.layers-triple-outline", "Stratigraphy model", self.strat_model),
            ("fract", "mdi6.compass-outline", "Fractures", self.show_fractures),
            ("crossval", "mdi6.check-decagram-outline", "Cross-validation", self.cross_validation),
        ], export=("Export", ["pdf", "shot", "savedata"]))
        r.strip("View", [
            ("th_light", "mdi6.white-balance-sunny", "Light", lambda: self.set_theme("light")),
            ("th_dark", "mdi6.weather-night", "Dark", lambda: self.set_theme("dark")),
            Menu("3D background", "mdi6.gradient-vertical", [
                ("bg_theme", "mdi6.gradient-vertical", "Navy", lambda: self.set_bg("theme")),
                ("bg_white", "mdi6.square-outline", "White", lambda: self.set_bg("white")),
                ("bg_sky", "mdi6.weather-partly-cloudy", "Sky", lambda: self.set_bg("sky")),
                ("bg_black", "mdi6.square", "Black", lambda: self.set_bg("black"))]),
            ("sh_legend", "mdi6.format-list-bulleted-type", "Legend bar", self.toggle_legend, True),
            ("sh_grid", "mdi6.axis-arrow-info", "Axes", self.toggle_grid, True),
            ("sh_terrain", "mdi6.terrain", "Terrain", self.toggle_terrain, True),
            Menu("Look from", "mdi6.rotate-3d-variant", ["v_iso", "v_ne", "v_top", "v_front", "v_back", "v_left", "v_right"]),
            Menu("Rendering", "mdi6.palette-outline", [
                ("rn_grain", "mdi6.texture-box", "Rock texture", lambda on: self.set_texture("grain", on), True),
                ("rn_pattern", "mdi6.view-grid-outline", "Print patterns", lambda on: self.set_texture("pattern", on), True),
                None,
                ("rn_vivid", "mdi6.palette", "Vivid colours", lambda on: self.set_look("vivid", on), True),
                ("rn_edges", "mdi6.vector-polyline", "Contact lines", lambda on: self.set_look("edges", on), True),
                ("rn_smooth", "mdi6.blur", "Smooth surfaces", lambda on: self.set_look("smooth", on), True),
                ("rn_lights", "mdi6.lightbulb-on-outline", "Studio lighting", lambda on: self.set_look("lights", on), True)]),
        ], export=("Export picture", ["shot"]))
        for k in ("sh_legend", "sh_grid", "rn_smooth"):
            r.buttons[k].setChecked(True)

    def _empty(self, icon, title, text, button, call):
        """A page with nothing on it yet; without a project its button opens one."""
        w = EmptyPage(icon, title, text, button, lambda: call() if self.project is not None else self.open_data())
        self._empties.append((w, button))
        return w

    def _build_documents(self):
        self._empties = []
        self.docs = Documents()
        self.viewer = Viewer3D(self)
        self.viewer.message.connect(self.log)
        self.viewer.legend.edit_requested.connect(self.layer_properties)
        self.viewer.legend.visibility_changed.connect(self._set_unit_visible)
        self.viewer.set_empty(self._empty("mdi6.cube-outline", "No 3D model yet", "The model is built from the lithology of the "
                                          "boreholes.", "Build 3D model", self.build_model))

        def page(*spec):
            return FigureDoc(empty=self._empty(*spec))
        self.doc_log = page("mdi6.text-box-outline", "No strip log yet", "Lithology, description, tests and well construction of one "
                            "borehole on a printed page.", "Draw a strip log", self.show_striplog)
        self.doc_well = page("mdi6.pipe", "No well drawn yet", "Casing, screens and seals of a well, or the paths of surveyed holes.",
                             "Draw the well", self.dialog_construction)
        self.doc_sec = page("mdi6.chart-timeline-variant", "No section yet", "Choose the boreholes in order along the line; the layers "
                            "between them are correlated.", "New section", self.new_section)
        self.doc_fence = page("mdi6.fence", "No fence diagram yet", "Sections between neighbouring boreholes in one view.",
                              "Draw the fence", self.show_fence)
        self.doc_map = page("mdi6.map-outline", "No map yet", "Contours of the ground, water level, or the top, base and thickness "
                            "of a layer.", "New map", self.new_map)
        self.doc_fract = page("mdi6.compass-outline", "No fractures yet", "Needs a Fractures sheet in the data.", "Draw the fractures",
                              self.show_fractures)
        self.doc_valid = page("mdi6.check-decagram-outline", "Not validated yet", "Leaves out each borehole in turn and compares it with "
                              "the model of the others.", "Run cross-validation", self.cross_validation)
        self.doc_chem = ChemDoc(self._empty("mdi6.flask-outline", "No water samples yet", "Excel or CSV with the ions in mg/L, one "
                                            "sample per row.", "Open water samples", self.open_chemistry))
        self.doc_chem.open_requested.connect(self.open_chemistry)
        self.doc_mining = GradeDoc(self._empty("mdi6.cube-unfolded", "No block model yet", "Estimates the grades of the Assays sheet "
                                               "in blocks.", "Block model", self.dialog_block_model))
        self.doc_mining.show_blocks.connect(self.show_grades_3d)
        self.start = StartPage()
        self.start.open_recent.connect(self.open_path)
        self.start.tutorial.connect(self.open_demo)
        self.start.go_on.connect(lambda: self.show_page("3D Model"))
        for w, name, *pages in (
                (self.start, "Start", "Home"), (self.viewer, "3D Model", "3D Model", "View"), (self.doc_log, "Strip Log", "Boreholes"),
                (self.doc_well, "Wells and Survey", "Boreholes"), (self.doc_sec, "Cross-Section", "Sections"),
                (self.doc_fence, "Fence", "Sections"), (self.doc_map, "Map", "Maps"), (self.doc_chem, "Chemistry", "Analysis"),
                (self.doc_fract, "Fractures", "Analysis"), (self.doc_valid, "Validation", "Analysis"),
                (self.doc_mining, "Mining", "3D Model")):
            self.docs.add(w, name, *pages)
        self._tool_of = {self.doc_log: "log", self.doc_well: "casing", self.doc_fence: "fence", self.doc_chem: "chem",
                         self.doc_fract: "fract", self.doc_valid: "crossval"}
        self.docs.changed.connect(self._page_changed)

    def _build_explorer(self):
        self.home_panel = HomePanel(
            [("mdi6.folder-open-outline", "Open project", "Ctrl+O", self.open_project),
             ("mdi6.file-import-outline", "Import borehole data", "", self.open_data),
             ("mdi6.table-plus", "New workbook", "", self.new_workbook),
             ("mdi6.school-outline", "Tutorial project", "", self.open_demo)],
            [("mdi6.file-document-outline", "Documentation", "F1", self.show_manual),
             ("mdi6.text-box-check-outline", "Release notes", "", self.show_release_notes)])
        self.home_panel.place_chosen.connect(self.start.show_place)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setIconSize(QSize(18, 18))
        self.tree.itemChanged.connect(self._tree_changed)
        self.tree.itemDoubleClicked.connect(self._tree_double)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        panel = QWidget()
        v = QVBoxLayout(panel)
        v.setContentsMargins(12, 14, 6, 8)
        v.setSpacing(8)
        self.panel_title = QLabel("No project open")
        self.panel_title.setObjectName("PanelTitle")
        self.panel_title.setWordWrap(True)
        v.addWidget(self.panel_title)
        v.addWidget(self.tree, 1)
        self.left = SidePanel(250)
        self.left.add(self.home_panel, "Home")
        self.left.add(panel, *PAGES[3:])
        self.holes = BoreholeList()
        self.holes.chosen.connect(self._borehole_chosen)
        self.holes.edit.connect(self.edit_data)
        self.holes.reload.connect(self.reload_data)
        self.left.add(self.holes, "Boreholes")
        self.tree.currentItemChanged.connect(self._tree_current)
        self.sec_list = SectionList()
        self.sec_list.chosen.connect(self.show_section)
        self.sec_list.new.connect(self.new_section)
        self.sec_list.rename.connect(self.rename_section)
        self.sec_list.remove.connect(self.remove_section)
        self.sec_list.hole.connect(self.show_striplog)
        self.sec_list.plan.picked.connect(self.show_section)
        self.sec_list.plan.line_drawn.connect(self._line_drawn)
        self.left.add(self.sec_list, "Sections", width=270)
        self._refresh_tree()

    def _build_properties(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(10)
        
        # Model GroupBox
        g = QGroupBox("Model")
        f = QFormLayout(g)
        
        self.p_method = QComboBox()
        self.p_method.addItem("Horizons - correlated layers", "horizons")
        self.p_method.addItem("Voxel - indicator interpolation", "voxel")
        self.p_method.setToolTip(
            "Horizons: every layer is traced from hole to hole and its thickness interpolated, so thin repeated layers stay continuous, as in a layered groundwater model.\n"
            "Voxel: each cell takes the lithology most boreholes have at that depth (good for irregular bodies/lenses)."
        )
        
        self.p_grid = QComboBox()
        for label, val in (
            ("Inverse distance", "idw"),
            ("Kriging", "kriging"),
            ("Linear (TIN)", "linear"),
            ("Smooth TIN", "smooth"),
        ):
            self.p_grid.addItem(label, val)
        self.p_grid.currentIndexChanged.connect(self._method_changed)
        
        hb = QHBoxLayout()
        self.p_influence = QPushButton(theme.icon("mdi6.tune-variant"), " Influence…")
        self.p_influence.clicked.connect(self.influence_settings)
        self.p_cons = QPushButton(theme.icon("mdi6.vector-polyline-edit"), " Constraints…")
        self.p_cons.clicked.connect(self.load_constraints)
        hb.addWidget(self.p_influence)
        hb.addWidget(self.p_cons)
        
        self.p_usedem = QCheckBox("Use DEM for ground surface")
        self.p_rectify = QCheckBox("Rectify collar Z to DEM")
        self.p_rectify.setEnabled(False)
        self.p_usedem.toggled.connect(self.p_rectify.setEnabled)
        
        self.p_datum = QComboBox()
        self.p_datum.addItem("Depth below ground", "depth")
        self.p_datum.addItem("Elevation", "elevation")
        self.p_datum.setToolTip("Voxel and property models compare the holes at the same depth below ground "
                                "(weathering, fractures) or at the same elevation (flat-lying beds)")
        
        self.p_cell = QDoubleSpinBox()
        self.p_cell.setRange(0.0, 5000.0)
        self.p_cell.setSuffix(" m")
        self.p_cell.setSpecialValueText("Automatic")
        
        self.p_dz = QDoubleSpinBox()
        self.p_dz.setRange(0.0, 100.0)
        self.p_dz.setSuffix(" m")
        self.p_dz.setSpecialValueText("Automatic")
        
        self.p_clipb = QCheckBox("Clip model to boundary")
        self.p_clipb.setChecked(True)
        
        self.p_smooth = QSlider(Qt.Horizontal)
        self.p_smooth.setRange(0, 10)
        self.p_smooth.setValue(4)
        self.p_smooth.setToolTip("Voxel models only")
        self.p_smooth.sliderReleased.connect(self._redraw_soon)
        
        f.addRow("Algorithm:", self.p_method)
        f.addRow("Gridding:", self.p_grid)
        f.addRow(hb)
        f.addRow(self.p_usedem)
        f.addRow(self.p_rectify)
        f.addRow("Datum:", self.p_datum)
        f.addRow("Grid cell (xy):", self.p_cell)
        f.addRow("Vertical step (dz):", self.p_dz)
        f.addRow("", self.p_clipb)
        f.addRow("Smoothing:", self.p_smooth)
        
        self.build_btn = QPushButton("Build 3D Model")
        self.build_btn.setObjectName("Primary")
        self.build_btn.clicked.connect(self.build_model)
        f.addRow(self.build_btn)
        v.addWidget(g)
        
        # 3D View GroupBox
        gv = QGroupBox("3D View")
        fv = QFormLayout(gv)
        
        self.p_ve = QDoubleSpinBox()
        self.p_ve.setRange(0.1, 100.0)
        self.p_ve.setValue(5.0)
        self.p_ve.setSuffix(" x")
        self.p_ve.valueChanged.connect(self._redraw_soon)
        
        self.p_opacity = QSlider(Qt.Horizontal)
        self.p_opacity.setRange(0, 100)
        self.p_opacity.setValue(100)
        self.p_opacity.valueChanged.connect(lambda val: self.viewer.set_opacity(val / 100.0, self._unit_opacity()))
        
        self.p_cut = QComboBox()
        self.p_cut.addItem("None", "none")
        self.p_cut.addItem("Remove NE quarter", "ne")
        self.p_cut.addItem("Remove NW quarter", "nw")
        self.p_cut.addItem("Remove SE quarter", "se")
        self.p_cut.addItem("Remove SW quarter", "sw")
        self.p_cut.currentIndexChanged.connect(self._redraw_soon)
        
        self.p_holes = QCheckBox("Boreholes")
        self.p_holes.setChecked(True)
        self.p_holes.toggled.connect(self._redraw_soon)
        
        self.p_labels = QCheckBox("Labels")
        self.p_labels.setChecked(True)
        self.p_labels.toggled.connect(self._redraw_soon)
        
        self.p_bnd = QCheckBox("Boundary")
        self.p_bnd.setChecked(True)
        self.p_bnd.toggled.connect(self._redraw_soon)
        
        self.p_labsize = QSpinBox()
        self.p_labsize.setRange(6, 40)
        self.p_labsize.setValue(13)
        self.p_labsize.setSuffix(" px")
        self.p_labsize.setToolTip("Size of borehole labels in 3D view")
        self.p_labsize.valueChanged.connect(lambda v: self.viewer.set_text_sizes(label=v))
        
        self.p_axsize = QSpinBox()
        self.p_axsize.setRange(6, 40)
        self.p_axsize.setValue(11)
        self.p_axsize.setSuffix(" px")
        self.p_axsize.setToolTip("Size of axis coordinate numbers")
        self.p_axsize.valueChanged.connect(lambda v: self.viewer.set_text_sizes(axis=v))
        
        fv.addRow("Vertical exaggeration:", self.p_ve)
        fv.addRow("Overall opacity:", self.p_opacity)
        fv.addRow("Cut-away:", self.p_cut)
        fv.addRow(self.p_holes)
        fv.addRow(self.p_labels)
        fv.addRow(self.p_bnd)
        fv.addRow("Borehole label size:", self.p_labsize)
        fv.addRow("Axis text size:", self.p_axsize)
        v.addWidget(gv)
        
        # Volumes & Storage Tabs
        self.vtabs = QTabWidget()
        
        # Layer Volumes Tab
        w_vol = QWidget()
        v_vol = QVBoxLayout(w_vol)
        v_vol.setContentsMargins(4, 4, 4, 4)
        self.vol = QTableWidget()
        self.vol.setColumnCount(5)
        self.vol.setHorizontalHeaderLabels(["Unit", "Volume\n(MCM)", "%", "Specific\nyield", "Storage\n(MCM)"])
        self.vol.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.vol.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.vol.setMinimumHeight(190)
        self.vol.itemChanged.connect(self._sy_changed)
        v_vol.addWidget(self.vol)
        self.vtabs.addTab(w_vol, "By layer")
        
        # Horizon Volumes Tab
        w_hvol = QWidget()
        v_hvol = QVBoxLayout(w_hvol)
        v_hvol.setContentsMargins(4, 4, 4, 4)
        self.hvol = QTableWidget()
        self.hvol.setColumnCount(5)
        self.hvol.setHorizontalHeaderLabels(["Horizon, top to bottom", "Holes", "Mean\nthick. (m)", "Area\n(%)", "Volume\n(MCM)"])
        self.hvol.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.hvol.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.hvol.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.hvol.setMinimumHeight(190)
        v_hvol.addWidget(self.hvol)
        self.vtabs.addTab(w_hvol, "By horizon")
        
        v.addWidget(self.vtabs)
        
        self.vol_note = QLabel("Build a model to see volumes. Type a specific yield to estimate storage.")
        self.vol_note.setObjectName("Dim")
        self.vol_note.setWordWrap(True)
        v.addWidget(self.vol_note)
        v.addStretch()
        
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        w.setObjectName("SideInner")
        sc.setWidget(w)
        self.right = SidePanel(390)
        self.right.add(sc, "3D Model")
        self.log_settings = LogSettings()
        self.log_settings.changed.connect(self._log_changed)
        self.right.add(self.log_settings, "Boreholes", width=290)
        self.sec_settings = SectionSettings()
        self.sec_settings.changed.connect(self._sections_changed)
        self.right.add(self.sec_settings, "Sections", width=290)

    def _build_frame(self):
        """Top bar, tools of the page, and the panels on both sides of the drawing."""
        self.top = TopBar(PAGES)
        self.top.page_chosen.connect(self.show_page)
        self.top.tools["search"].clicked.connect(lambda _=False: self.search())
        self.top.tools["help"].setMenu(self._help_menu())
        self.top.tools["settings"].setMenu(self._settings_menu())
        self.palette_box = Palette(self)
        head = QWidget()
        v = QVBoxLayout(head)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.top)
        v.addWidget(self.ribbon)
        self.setMenuWidget(head)

        self.msgs = QPlainTextEdit()
        self.msgs.setReadOnly(True)
        self.msgs.setMaximumBlockCount(2000)
        self.msgs.hide()
        middle = QSplitter(Qt.Vertical)
        middle.addWidget(self.docs)
        middle.addWidget(self.msgs)
        middle.setStretchFactor(0, 1)
        middle.setSizes([800, 150])
        self.split = QSplitter(Qt.Horizontal)
        for part in (self.left, middle, self.right):
            self.split.addWidget(part)
        self.split.setStretchFactor(1, 1)
        for sp in (middle, self.split):
            sp.setHandleWidth(1)
            sp.setChildrenCollapsible(False)
        self.docs.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.docs.setMinimumWidth(360)
        self.split.splitterMoved.connect(self._panel_dragged)
        self.setCentralWidget(self.split)

    def _help_menu(self):
        m = QMenu(self)
        m.addAction("User manual", self.show_manual).setShortcut("F1")
        m.addAction("Keyboard shortcuts", self.show_shortcuts)
        m.addAction("Release notes", self.show_release_notes)
        m.addSeparator()
        m.addAction("About LithoLog Studio", self.show_about)
        return m

    def _settings_menu(self):
        m, group = QMenu(self), QActionGroup(self)
        self._modes = {}
        for mode, text in (("light", "Light"), ("dark", "Dark")):
            a = self._modes[mode] = QAction(text, self, checkable=True, checked=theme.MODE == mode)
            a.triggered.connect(lambda _=False, x=mode: self.set_theme(x))
            group.addAction(a)
            m.addAction(a)
        m.addSeparator()
        self.show_msgs = QAction("Show messages", self, checkable=True)
        self.show_msgs.toggled.connect(self._toggle_messages)
        m.addAction(self.show_msgs)
        m.addAction("Folder with logs and previews", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(crash_log_path().parent))))
        return m

    def _panel_dragged(self, *_):
        for p in (self.left, self.right):
            if p.isVisible():
                p.widths[p.currentWidget()] = p.width()

    def _fit_panels(self):
        """Give each panel the width of its present content."""
        a, b = (p.widths.get(p.currentWidget(), p.wide) if p.isVisibleTo(self.split) else 0 for p in (self.left, self.right))
        self.split.setSizes([a, max(360, self.split.width() - a - b), b])

    def _toggle_messages(self, on):
        self.msgs.setVisible(on)
        self.msg_btn.setChecked(on)
        self.show_msgs.setChecked(on)

    # -- pages and search ------------------------------------------------------------------------

    def show_page(self, page):
        """Go to a page of the top bar."""
        self.docs.show_page(page)
        if page == "Boreholes" and self.project is not None and self.docs.currentWidget() is self.doc_log and not self.doc_log.filled:
            self.show_striplog()
        elif page == "Sections" and self.project is not None and not self.doc_sec.filled and not self.doc_fence.filled:
            if self.sections:
                self.show_section(0)
            else:
                self.start_sections()

    def _page_changed(self, doc):
        page = self.docs.page
        self.top.show_page(page)
        self.left.show_page(page)
        self.right.show_page(None if doc in (self.doc_well, self.doc_fence) else page)
        self._fit_panels()
        self.ribbon.show_page(page)
        if page == "Home" and self.project is None:
            self.ribbon.hide()
        if any(self.ribbon.buttons[k].isChecked() for k in ("measure", "note", "map_measure")):
            self._pointing("measure", False, None)
        self.ribbon.mark(self._tool_of.get(doc))
        if doc is self.start:
            self.start.refresh()

    def search(self):
        """Find a tool, page, borehole or recent project by typing a part of its name."""
        out = [(c.icon_name, c.text(), c.page, c.trigger) for c in self.ribbon.buttons.values()]
        out += [("mdi6.arrow-right", f"Go to {p}", "Page", lambda p=p: self.show_page(p)) for p in PAGES]
        for bid in self.project.ids if self.project is not None else []:
            out.append(("mdi6.map-marker-outline", str(bid), "Strip log of the borehole", lambda b=bid: self.show_striplog(b)))
        for row in recent()[:20]:
            out.append(("mdi6.folder-outline", row.get("name") or Path(row["path"]).name, "Recent project",
                        lambda p=row["path"]: self.open_path(p)))
        self.palette_box.open(out)

    # -- help --------------------------------------------------------------------------------------

    def show_manual(self):
        f = Path(__file__).resolve().parents[2] / "docs" / "LithoLog_Studio_User_Manual.pdf"
        if not f.exists():
            QMessageBox.information(self, "User manual", "The manual was not found beside the program.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(f)))

    def show_release_notes(self):
        dl.TextDialog("Release notes", (DATA / "RELEASE_NOTES.md").read_text(encoding="utf-8"), self).exec()

    def show_shortcuts(self):
        rows = [("Ctrl+K", "Find a tool, borehole or project"), ("Ctrl+O", "Open a project"), ("Ctrl+S", "Save the project"),
                ("Ctrl+Shift+S", "Save it under another name"), ("Alt+1 to Alt+7", "Go to a page of the top bar"),
                ("Ctrl and the wheel", "Zoom a drawing"), ("Drag", "Move a drawing"), ("F1", "User manual")]
        dl.TextDialog("Keyboard shortcuts", "\n".join(["| Keys | What they do |", "|---|---|"] + [f"| {a} | {b} |" for a, b in rows]),
                      self, 460, 380).exec()

    def show_about(self):
        QMessageBox.about(self, "About LithoLog Studio", f"<h3>LithoLog Studio {__version__}</h3><p>Borehole logs, sections, maps, 3D "
                          "geology, groundwater, water chemistry and grades.</p><p>Open source, MIT licence.</p>")

    def _build_status(self):
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.busy = QProgressBar()
        self.busy.setFixedSize(140, 6)
        self.busy.setTextVisible(False)
        self.busy.setRange(0, 0)
        self.busy.hide()
        self.dot = QLabel()
        self.dot.setFixedSize(10, 10)
        self._set_dot(True)
        self.status = QLabel("Ready")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.msg_btn = QToolButton()
        self.msg_btn.setObjectName("StatusTool")
        self.msg_btn.setText("Messages")
        self.msg_btn.setCheckable(True)
        self.msg_btn.toggled.connect(self._toggle_messages)
        sb.setContentsMargins(12, 0, 12, 0)
        sb.addWidget(self.dot)
        sb.addWidget(self.status, 1)
        sb.addPermanentWidget(self.busy)
        sb.addPermanentWidget(self.msg_btn)
        sb.addPermanentWidget(QLabel(f"LithoLog Studio {__version__}   •   Open source (MIT)"))
        self.docs.setCurrentWidget(self.start)

    def _set_dot(self, ready):
        """Green when the program is ready, orange while it works."""
        self.dot.setStyleSheet(f"background: {'#16A34A' if ready else theme.ORANGE}; border-radius: 5px;")

    def log(self, text: str):
        self.msgs.appendPlainText(time.strftime("[%H:%M:%S] ") + str(text))
        self.status.setText(str(text).strip().splitlines()[0][:200] if str(text).strip() else "")

    def run(self, label: str, fn, done=None):
        """Run ``fn`` on a worker thread, then ``done(result)`` here. One job at a time."""
        if self._job is not None:
            self.log(f"{label}: wait until the present job has finished.")
            return False
        self.busy.show()
        self._set_dot(False)
        self.log(label + " ...")
        job = Job(fn)

        def ok(res):
            self.busy.hide()
            self._set_dot(True)
            self._job = None
            if done:
                done(res)

        def bad(err):
            self.busy.hide()
            self._set_dot(True)
            self._job = None
            first = str(err).split("\n\nTraceback")[0].strip()
            self.log(f"{label}: {first}")
            try:
                with open(crash_log_path(), "a", encoding="utf-8") as f:
                    f.write(f"\n--- {label} ---\n{err}\n")
            except OSError:
                pass
            QMessageBox.warning(self, label, first)
        job.signals.done.connect(ok)
        job.signals.failed.connect(bad)
        self._job = job
        self.pool.start(job)
        return True

    def need_project(self) -> bool:
        if self.project is None:
            QMessageBox.information(self, "LithoLog Studio", "Open borehole data first (Home, Import borehole data).")
            return False
        return True

    def _title(self) -> str:
        return self.project.name if self.project is not None and self.project.name else ""

    def _unit_name(self, code) -> str:
        n = self.project.legend.get(code).name
        return f"{n} ({code})" if n != code else str(code)

    def _show_doc(self, doc, make):
        """Draw a page and remember how, so that it can be drawn again after a change of legend."""
        doc.set_figure(make())
        self._redo[doc] = make
        self.docs.setCurrentWidget(doc)

    def _redraw_pages(self):
        for doc, make in list(self._redo.items()):
            try:
                doc.set_figure(make())
            except (ValueError, KeyError):
                pass

    # -- opening data ----------------------------------------------------------------------------

    def _may_close(self) -> bool:
        """Offer to save a changed project; False when the user cancels."""
        if not self.is_modified():
            return True
        m = QMessageBox(self)
        m.setIcon(QMessageBox.Warning)
        m.setWindowTitle("LithoLog Studio")
        name = Path(self.project_path).name if self.project_path else "this project"
        m.setText(f"Save the changes to {name}?")
        m.setInformativeText("The project file keeps the data, legend and colours, boundary, DEM, constraints and all settings.")
        m.setStandardButtons(QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        m.setDefaultButton(QMessageBox.Save)
        r = m.exec()
        if r == QMessageBox.Save:
            return self.save_project()
        return r == QMessageBox.Discard

    def open_data(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open borehole data", "",
                                              "Borehole data (*.xlsx *.xls *.csv *.ags *.txt *.dat *.tsv);;All files (*)")
        if path and self._may_close():
            if Path(path).suffix.lower() == ".csv" and _sheet_folder(Path(path)):
                path = str(Path(path).parent)      # one CSV per sheet: the folder is the data set
            self.load(path)

    def open_path(self, path):
        """A project or a borehole data file."""
        if Path(path).resolve() == DEMO.resolve():
            self.open_demo()
        elif self._may_close():
            if str(path).lower().endswith((".litholog", ".llproj")):
                self.load_project_file(path)
            else:
                self.load(path)

    def new_workbook(self):
        from ..io import write_template

        fn = self._ask("New workbook", "my_site.xlsx", "Excel workbook (*.xlsx)")
        if fn:
            write_template(fn)
            self._saved(f"{fn}. Fill in the sheets, then open it with Home, Open data.")

    def open_demo(self):
        if self._may_close():
            self.load(DEMO, name="Tutorial project (synthetic)", files={"boundary": TUTORIAL / "boundary.kml",
                                                                        "dem": TUTORIAL / "dem_surface.asc"})

    def load(self, path, legend=None, name=None, files=None, doc=None, after=None):
        """Open borehole data with the other files of a project: boundary, dem, constraints, wells."""
        from .. import io as lio

        files = {k: str(v) for k, v in (files or {}).items() if v}

        def work():
            p = lio.load_project(path, legend=legend, name=name)
            if doc and doc.get("crs"):
                p.crs = doc["crs"]
            got, problems = {}, []
            for k, reader in (("boundary", self._read_boundary), ("dem", self._read_dem), ("constraints", self._read_constraints)):
                if k in files:
                    try:
                        got[k] = reader(files[k], p)
                    except Exception as e:  # noqa: BLE001 - the boreholes still open; the file is reported
                        problems.append(f"{Path(files[k]).name}: {e}")
            return p, got, problems

        def done(res):
            p, got, problems = res
            self.viewer.clear()
            self.viewer.bounds, self.viewer.scene_state = None, {}
            for d in (self.doc_chem, self.doc_mining, self.doc_log, self.doc_well, self.doc_sec, self.doc_fence, self.doc_map,
                      self.doc_fract, self.doc_valid):
                d.clear()
            self._reset()
            self.project = p
            self.project_path = None
            if self.docs.currentWidget() is self.start:
                self.docs.setCurrentWidget(self.viewer)
            self.data_path, self.legend_path = str(path), str(legend) if legend else None
            for k, obj in got.items():
                setattr(self, k, obj)
                setattr(self, k + "_path", files[k])
            self._collars = p.boreholes["elevation"].copy()
            self._set_dem_crs()
            if doc:
                self.apply_settings(doc.get("settings", {}))
                self._restore(doc, files)
            else:
                self.p_ve.setValue(self.viewer.auto_ve(p))
            self.p_usedem.setEnabled(self.dem is not None)
            if self.dem is None:
                self.p_usedem.setChecked(False)
            if doc is None:
                self._list_project(path)
            self.setWindowTitle(f"LithoLog Studio - {p.name}")
            self._refresh_tree()
            self.log(f"Loaded {len(p.ids)} boreholes, {sum(bh.depth for bh in p):,.1f} m drilled.")
            for note in p.notes:
                self.log(f"  {note}")
            for text in problems:
                self.log(f"Not loaded, {text}")
            ready = p.boreholes.dropna(subset=["x", "y"])
            if not len(p.lithology):
                self.log("No lithology in this file: logs, assays and surveys can be used, a 3D model cannot be built.")
            elif len(ready) < 2 or (ready["x"].nunique() < 2 and ready["y"].nunique() < 2):
                self.log("The boreholes need X and Y coordinates for sections, maps and the 3D model.")
            else:
                self.build_model(after=after)
                return
            if after:
                after()
        self.run(f"Loading {Path(path).name}", work, done)

    def _list_project(self, path):
        """Enter the open project in the list of recent projects."""
        p, self._listed = self.project, str(path)
        used = dl.used_codes(p)
        remember(path, name=p.name, boreholes=len(p.ids), colours=[p.legend.get(c).color for c in used[:6]])
        self._list_model()

    def _list_model(self):
        """The number of units and a small picture of the 3D model, for the Start page."""
        if self._listed is None:
            return
        if self.model is not None:
            remember(self._listed, opened=False, model=len(self.model.codes))
            try:
                self.viewer.preview(thumbnail_path(self._listed))
            except Exception as e:  # noqa: BLE001 - only the picture on the Start page is missing
                self.log(f"No preview: {e}")
        row = next((x for x in recent() if x["path"] == str(Path(self._listed).resolve())), None)
        self.start.set_current(row)

    def _restore(self, doc, files):
        """What a project file holds besides the data and settings."""
        self.layer_edits = {str(c): dict(v) for c, v in (doc.get("layers") or {}).items()}
        self._apply_edits()
        self.layer_state = {str(c): dict(v) for c, v in (doc.get("layer_state") or {}).items()}
        for las, bid in doc.get("las") or []:
            try:
                self.add_las(las, bid)
            except (ValueError, OSError, KeyError) as e:
                self.log(f"Not loaded, {Path(las).name}: {e}")
        if files.get("wells"):
            try:
                self.wells, self.wells_path = self._load_wells(files["wells"]), files["wells"]
            except Exception as e:  # noqa: BLE001
                self.log(f"Not loaded, {Path(files['wells']).name}: {e}")
        for name in doc.get("missing", []):
            self.log(f"Not found, so left out: {name} ({doc.get(name + '_missing', '')})")

    def _apply_edits(self):
        if self.layer_edits:
            self.project.legend = self.project.legend.updated([{"code": c, **v} for c, v in self.layer_edits.items()])

    # -- project files ---------------------------------------------------------------------------

    def settings(self) -> dict:
        i = self.interp
        return {
            "method": self.p_method.currentData(), "grid": self.p_grid.currentData(), "cell": self.p_cell.value(),
            "dz": self.p_dz.value(), "ve": self.p_ve.value(), "smooth": self.p_smooth.value(),
            "clip": self.p_clipb.isChecked(), "datum": self.p_datum.currentData(), "cut": self.p_cut.currentData(),
            "opacity": self.p_opacity.value(), "holes": self.p_holes.isChecked(), "labels": self.p_labels.isChecked(),
            "bnd": self.p_bnd.isChecked(), "usedem": self.p_usedem.isChecked(), "rectify": self.p_rectify.isChecked(),
            "interp": {"power": i.power, "neighbours": i.neighbours, "radius": i.radius, "variogram": i.variogram,
                       "range": i.range, "sill": i.sill, "nugget": i.nugget},
            "sy": self._sy(), "log": self.log_settings.values(),
            "section": self.sec_settings.values(), "sections": copy.deepcopy(self.sections),
        }

    def apply_settings(self, st: dict):
        from ..grid import Interp

        for key, box in (("method", self.p_method), ("grid", self.p_grid), ("datum", self.p_datum), ("cut", self.p_cut)):
            if key in st:
                i = box.findData(OLD_DATUM.get(st[key], st[key]) if key == "datum" else st[key])
                if i >= 0:
                    box.setCurrentIndex(i)
        for key, w in (("cell", self.p_cell), ("dz", self.p_dz), ("ve", self.p_ve), ("smooth", self.p_smooth),
                       ("opacity", self.p_opacity)):
            if isinstance(st.get(key), (int, float)):
                w.setValue(st[key])
        for key, w in (("clip", self.p_clipb), ("holes", self.p_holes), ("labels", self.p_labels), ("bnd", self.p_bnd),
                       ("usedem", self.p_usedem), ("rectify", self.p_rectify)):
            if key in st:
                w.setChecked(bool(st[key]))
        if isinstance(st.get("interp"), dict):
            known = {k: v for k, v in st["interp"].items() if k in ("power", "neighbours", "radius", "variogram", "range",
                                                                    "sill", "nugget")}
            self.interp = Interp(method=self.p_grid.currentData(), **known)
        self.log_settings.apply(st.get("log") or {})
        self.sec_settings.apply(st.get("section") or {})
        self.sections = [x for x in copy.deepcopy(st.get("sections") or []) if x.get("name") and (x.get("ids") or x.get("line"))]
        self._saved_sy = {str(k): float(v) for k, v in (st.get("sy") or {}).items()}

    def _state_key(self):
        """Everything a project file stores, as text: compared with the last save to detect changes."""
        if self.project is None:
            return None
        return json.dumps([self.project.name, self.project.crs, self.settings(), self.layer_edits, self.layer_state,
                           self.las_files, *(getattr(self, k + "_path") for k in ("data", "legend", "boundary", "dem",
                                                                                  "constraints", "wells", "chemistry"))],
                          sort_keys=True, default=str)

    def is_modified(self) -> bool:
        return self.project is not None and self._state_key() != self._saved_key

    def save_project(self, save_as: bool = False) -> bool:
        """Save the project file; False when nothing was saved."""
        if not self.need_project():
            return False
        from . import projectfile

        path = self.project_path
        if save_as or not path:
            path = self._ask("Save project", f"{self._stem()}.litholog", "LithoLog project (*.litholog)")
            if not path:
                return False
        try:
            projectfile.save(path, self.project.name, self.data_path, self.settings(), legend=self.legend_path,
                             boundary=self.boundary_path, dem=self.dem_path, constraints=self.constraints_path,
                             wells=self.wells_path, chemistry=self.chemistry_path, las=self.las_files, crs=self.project.crs,
                             layers=self.layer_edits, layer_state=self.layer_state)
        except OSError as e:
            QMessageBox.warning(self, "Save project", f"The project was not saved: {e}")
            return False
        self.project_path = path
        self._saved_key = self._state_key()
        self._list_project(path)
        self.log(f"Project saved to {path}")
        return True

    def closeEvent(self, e):
        if not self._may_close():
            e.ignore()
            return
        self.viewer.plotter.close()
        e.accept()

    def open_project(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Open project", "", "LithoLog project (*.litholog *.llproj);;All files (*)")
        if fn and self._may_close():
            self.load_project_file(fn)

    def load_project_file(self, path):
        from . import projectfile

        try:
            doc = projectfile.load(path)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "Open project", str(e))
            return

        def after():
            self.project_path = str(path)
            self._saved_key = self._state_key()
            self._list_project(path)
        self.load(doc["data"], legend=doc.get("legend"), name=doc.get("name"),
                  files={k: doc.get(k) for k in ("boundary", "dem", "constraints", "wells")}, doc=doc, after=after)

    # -- other inputs ----------------------------------------------------------------------------

    def _near(self, project=None):
        b = (project or self.project).boreholes.dropna(subset=["x", "y"])
        return (b["x"].min(), b["x"].max(), b["y"].min(), b["y"].max()) if len(b) else None

    def _read_boundary(self, path, project):
        from ..boundary import load_boundary

        return load_boundary(path, crs=project.crs or None, near=self._near(project))

    def _read_dem(self, path, project):
        from ..dem import _crs_of, covers, load_dem

        d = load_dem(path)
        b = project.boreholes.dropna(subset=["x", "y"])
        if len(b) and covers(d, b["x"], b["y"], _crs_of(d, b["x"], b["y"], project.crs or None)) == 0:
            raise ValueError("the DEM does not cover any borehole; check its area and coordinate system")
        return d

    def _read_constraints(self, path, project):
        from ..constraints import load_constraints

        return load_constraints(path, crs=project.crs or None, near=self._near(project))

    def _set_dem_crs(self):
        from .. import dem as ldem

        ldem.MODEL_CRS["crs"] = self.project.crs or None

    def open_legend(self):
        if not self.need_project():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open legend", "", "Legend (*.csv *.xlsx)")
        if not path:
            return
        from ..io import load_legend

        try:
            self.project.legend = load_legend(path, self.project.legend)
        except (ValueError, OSError, KeyError) as e:
            QMessageBox.warning(self, "Legend", f"The legend could not be read: {e}")
            return
        self.legend_path = path
        self._apply_edits()
        self.log(f"Legend {Path(path).name} applied.")
        self._legend_changed()

    def _legend_changed(self):
        self._refresh_tree()
        self._fill_volumes()
        self._fill_horizons()
        self.redraw()
        self._redraw_pages()

    def _open_layer(self, key, title, kinds, reader, note):
        """Choose and read a boundary, DEM or constraints file; True when it was loaded."""
        if not self.need_project():
            return False
        path, _ = QFileDialog.getOpenFileName(self, title, "", kinds)
        return bool(path) and self._take_layer(key, title, path, reader, note)

    def _take_layer(self, key, title, path, reader, note):
        try:
            obj = reader(path, self.project)
        except Exception as e:  # noqa: BLE001 - whatever is wrong with the file, say so
            QMessageBox.warning(self, title, f"{Path(path).name} could not be used: {e}")
            return False
        setattr(self, key, obj)
        setattr(self, key + "_path", str(path))
        self.log(f"{Path(path).name}: {note(obj)}")
        return True

    def open_boundary(self):
        from ..boundary import BOUNDARY_TYPES

        if self._open_layer("boundary", "Study-area boundary", BOUNDARY_TYPES, self._read_boundary,
                            lambda b: f"study area of {b.area / 1e6:,.2f} km2" + (f", {b.crs_note}" if b.crs_note else "")):
            self._refresh_tree()
            self.build_model()

    def load_constraints(self):
        if self._open_layer("constraints", "Horizon constraints", "Constraints (*.csv *.xlsx *.kml *.kmz *.geojson);;All files (*)",
                            self._read_constraints, lambda c: c.summary()):
            if self.p_method.currentData() != "horizons":
                self.log("Constraints act on the Horizons algorithm only.")
            self._refresh_tree()
            self.build_model()

    def open_dem(self):
        if self._open_layer("dem", "Elevation model", "Elevation models (*.tif *.tiff *.asc *.txt *.hgt *.gz *.zip);;All files (*)",
                            self._read_dem, self._dem_note):
            self._dem_ready()

    @staticmethod
    def _dem_note(d):
        return f"elevations from {np.nanmin(d.z):.0f} to {np.nanmax(d.z):.0f} m"

    def _dem_ready(self):
        self._set_dem_crs()
        self.p_usedem.setEnabled(True)
        self.ribbon.buttons["sh_terrain"].setChecked(True)
        self._refresh_tree()
        self.redraw()
        self.log("Tick 'Use DEM for ground surface' to build the model up to the DEM.")

    def download_dem(self):
        """Copernicus 30 m elevations (ESA, free) for the area of the project."""
        if not self.need_project():
            return
        near = self._near()
        if near is None:
            QMessageBox.information(self, "Download DEM", "The boreholes have no coordinates.")
            return
        crs = self._ask_crs("The download needs the position of the boreholes on the globe.")
        if not crs:
            return
        folder = QFileDialog.getExistingDirectory(self, "Folder for the DEM", str(Path(self.data_path).parent))
        if not folder:
            return
        from pyproj import Transformer

        from ..dem import download_copernicus

        box = list(near)
        if self.boundary is not None:
            x0, x1, y0, y1 = self.boundary.bbox
            box = [min(box[0], x0), max(box[1], x1), min(box[2], y0), max(box[3], y1)]
        lon, lat = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform([box[0], box[1], box[0], box[1]],
                                                                                   [box[2], box[2], box[3], box[3]])
        m = 0.01

        def done(path):
            if self._take_layer("dem", "Download DEM", path, self._read_dem, self._dem_note):
                self._dem_ready()
        self.run("Downloading the Copernicus DEM", lambda: download_copernicus(min(lon) - m, max(lon) + m, min(lat) - m,
                                                                               max(lat) + m, folder), done)

    def validate(self, quiet: bool = False):
        if not self.need_project():
            return
        from ..validate import validate

        issues = validate(self.project)
        n = {k: sum(i.level == k for i in issues) for k in ("error", "warning", "info")}
        self.log(f"Data check: {n['error']} errors, {n['warning']} warnings, {n['info']} notes.")
        for i in issues:
            self.log(f"  {i.level}, {i.borehole or 'project'}: {i.message}")
        if not quiet:
            lines = [f"{i.level.capitalize()}, {i.borehole or 'project'}: {i.message}" for i in issues[:20]]
            if len(issues) > 20:
                lines.append(f"... and {len(issues) - 20} more in the Messages panel")
            QMessageBox.information(self, "Data check", "\n".join(lines) or "No problems found.")

    # -- project tree ----------------------------------------------------------------------------

    def _refresh_tree(self):
        t = self.tree
        t.blockSignals(True)
        t.clear()
        
        self.holes.set_project(self.project)
        self.sec_list.set_project(self.project)
        self._fill_plan()
        self._refresh_sections()
        for w, text in self._empties:
            w.button.setText(text if self.project is not None else "Import borehole data")
        self.panel_title.setText((self.project.name or "Project") if self.project else "No project open")
        if not self.project:
            t.blockSignals(False)
            return
        root = t.invisibleRootItem()
        
        sc = getattr(self.viewer, "scene_state", {})
        def scene_vis(kind, key):
            return Qt.Checked if sc.get((kind, key), {}).get("visible", True) else Qt.Unchecked
            
        def checkable(item, tag, kind, key):
            item.setData(0, Qt.UserRole, tag)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(0, scene_vis(kind, key))
            
        # 1. Boreholes
        bh = QTreeWidgetItem(root, [f"Boreholes ({len(self.project.ids)})"])
        bh.setIcon(0, theme.icon("mdi6.map-marker-multiple-outline", color=theme.ACCENT))
        bh.setData(0, Qt.UserRole, ("group", "boreholes"))
        bh.setFlags(bh.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
        for bid in self.project.ids:
            it = QTreeWidgetItem(bh, [bid])
            it.setIcon(0, theme.icon("mdi6.map-marker-outline", color=theme.TEXT_DIM))
            checkable(it, ("borehole", bid), "borehole", bid)
        _sync_parent(bh)
        
        # 2. Lithology Units
        used = dl.used_codes(self.project)
        lg = QTreeWidgetItem(root, [f"Lithology units ({len(used)})"])
        lg.setIcon(0, theme.icon("mdi6.palette-swatch-outline", color=theme.ACCENT_2))
        lg.setData(0, Qt.UserRole, ("group", "units"))
        lg.setFlags(lg.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
        for c in used:
            col = self.project.legend.get(c).color
            nm = self.project.legend.get(c).name
            it = QTreeWidgetItem(lg, [f"{nm} ({c})"])
            it.setIcon(0, swatch(col))
            it.setData(0, Qt.UserRole, ("unit", c))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked if self.layer_state.get(c, {}).get("visible", True) else Qt.Unchecked)
        _sync_parent(lg)
        
        # 3. Boundary
        if self.boundary:
            b_it = QTreeWidgetItem(root, [f"Study area ({self.boundary.area / 1e6:,.1f} km2)"])
            b_it.setIcon(0, theme.icon("mdi6.vector-polygon", color=theme.ACCENT))
            checkable(b_it, ("scene", "boundary"), "boundary", "")
            
        # 4. Terrain DEM
        if self.dem is not None:
            d_it = QTreeWidgetItem(root, [f"Terrain DEM ({np.nanmin(self.dem.z):.0f} - {np.nanmax(self.dem.z):.0f} m)"])
            d_it.setIcon(0, theme.icon("mdi6.terrain", color=theme.ACCENT))
            checkable(d_it, ("scene", "terrain"), "terrain", "")
            d_it.setCheckState(0, Qt.Checked if self.ribbon.buttons.get("sh_terrain", None) and self.ribbon.buttons["sh_terrain"].isChecked() else Qt.Unchecked)
            
        # 5. 3D Model Solids
        if self.model:
            mdl_it = QTreeWidgetItem(root, [f"3D Model ({len(getattr(self.model, 'codes', []))} units)"])
            mdl_it.setIcon(0, theme.icon("mdi6.cube-outline", color=theme.ACCENT))
            
            if getattr(self.model, "kind", "") == "horizon" and hasattr(self.model, "horizons"):
                hz = QTreeWidgetItem(mdl_it, [f"Horizons ({len(self.model.horizons)})"])
                hz.setIcon(0, theme.icon("mdi6.layers-outline", color=theme.ACCENT))
                hz.setData(0, Qt.UserRole, ("group", "horizons"))
                hz.setFlags(hz.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
                for k, lab in enumerate(getattr(self.model, "h_labels", [])):
                    h_it = QTreeWidgetItem(hz, [lab])
                    h_it.setIcon(0, theme.icon("mdi6.layers-outline", color=theme.TEXT_DIM))
                    h_it.setData(0, Qt.UserRole, ("horizon", k))
                    h_it.setFlags(h_it.flags() | Qt.ItemIsUserCheckable)
                    h_it.setCheckState(0, Qt.Checked if self.hz_state.get(k, {}).get("visible", True) else Qt.Unchecked)
                _sync_parent(hz)
                
        # 6. Constraints
        if self.constraints:
            c_it = QTreeWidgetItem(root, [f"Constraints ({len(self.constraints)} rules)"])
            c_it.setIcon(0, theme.icon("mdi6.vector-polyline-edit", color=theme.ACCENT))
            checkable(c_it, ("scene", "constraints"), "constraints", "")
            
        if self.viewer.actors.get(("water_table", "")):
            w_it = QTreeWidgetItem(root, ["Water table"])
            w_it.setIcon(0, theme.icon("mdi6.water-outline", color=theme.ACCENT_2))
            checkable(w_it, ("scene", "water_table"), "water_table", "")
        if self.grades is not None:
            g_it = QTreeWidgetItem(root, [f"Block model ({int(self.grades.mask.sum()):,} blocks)"])
            g_it.setIcon(0, theme.icon("mdi6.cube-unfolded", color=theme.ACCENT))
        if self.pit is not None and self.pit.mined.any():
            p_it = QTreeWidgetItem(root, ["Ultimate pit"])
            p_it.setIcon(0, theme.icon("mdi6.stairs-down", color=theme.ACCENT))
            checkable(p_it, ("scene", "pit"), "pit", "")
        bh.setExpanded(len(self.project.ids) <= 40)
        lg.setExpanded(True)
        t.blockSignals(False)

    def _tree_changed(self, it, col):
        tag = it.data(0, Qt.UserRole)
        if not tag:
            return
        on = it.checkState(0) == Qt.Checked
        kind, key = tag
        if kind == "borehole":
            self.viewer.set_borehole_visible(key, on)
        elif kind == "unit":
            self._set_unit_visible(key, on)
        elif kind == "horizon":
            self.hz_state.setdefault(key, {})["visible"] = on
            self.viewer.set_horizon_visible(key, on)
        elif kind == "scene" and key == "terrain":
            self.ribbon.buttons["sh_terrain"].setChecked(on)
            self.toggle_terrain(on)
        elif kind == "scene":
            self.viewer.set_scene(key, "", visible=on)

    def _tree_double(self, it, col):
        tag = it.data(0, Qt.UserRole)
        if tag and tag[0] == "borehole":
            self.show_striplog(tag[1])
        elif tag and tag[0] == "unit":
            self.layer_properties(tag[1])
        elif tag and tag[0] == "scene":
            self.scene_properties(tag[1], "", it.text(0))

    def _tree_menu(self, pos):
        it = self.tree.itemAt(pos)
        tag = it.data(0, Qt.UserRole) if it else None
        if not tag:
            return
        kind, key = tag
        menu = QMenu(self)
        if kind == "borehole":
            self.tree.setCurrentItem(it)
            menu.addAction("Strip log", lambda: self.show_striplog(key))
            menu.addAction("Well construction", self.dialog_construction)
        elif kind == "unit":
            menu.addAction("Layer properties...", lambda: self.layer_properties(key))
            menu.addAction("Show only this unit", lambda: self._show_units([key]))
            menu.addAction("Show all units", lambda: self._show_units(None))
        elif kind == "scene":
            menu.addAction("Properties...", lambda: self.scene_properties(key, "", it.text(0)))
        if menu.actions():
            menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _show_units(self, codes):
        for c in dl.used_codes(self.project):
            self._set_unit_visible(c, codes is None or c in codes)

    def scene_properties(self, kind, key="", label=None):
        dlg = dl.SceneItemDialog(label or kind, kind, self.viewer.scene_state.get((kind, key), {}), self)
        if dlg.exec() == QDialog.Accepted:
            self.viewer.set_scene(kind, key, **dlg.values())

    def _set_unit_visible(self, code: str, vis: bool):
        self.layer_state.setdefault(code, {})["visible"] = bool(vis)
        self.viewer.set_unit_visible(code, vis)
        self.tree.blockSignals(True)
        stack = [self.tree.invisibleRootItem()]
        while stack:
            it = stack.pop()
            stack += [it.child(k) for k in range(it.childCount())]
            if it.data(0, Qt.UserRole) == ("unit", code):
                it.setCheckState(0, Qt.Checked if vis else Qt.Unchecked)
        self.tree.blockSignals(False)

    def _unit_opacity(self) -> dict:
        return {c: st.get("opacity", 1.0) for c, st in self.layer_state.items()}

    def _selected_borehole(self) -> str | None:
        return self.holes.current() or (self.project.ids[0] if self.project is not None and self.project.ids else None)

    def _tree_current(self, it, _old=None):
        tag = it.data(0, Qt.UserRole) if it else None
        if tag and tag[0] == "borehole":
            self.holes.select(tag[1])

    def _borehole_chosen(self, bid):
        """A borehole was picked in the list: draw it the way the page shows now."""
        if self.docs.currentWidget() is self.doc_well and self.well_of:
            self.dialog_construction()
        else:
            self.show_striplog(bid)

    def edit_data(self):
        """Open the data file in the program that belongs to it, such as Excel."""
        if self.need_project():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.data_path)))
            self.log(f"Save {Path(self.data_path).name} there, then press Read the data file again.")

    def reload_data(self):
        """Read the data file again and keep every setting."""
        if not self.need_project():
            return
        path, saved = self.project_path, self._saved_key
        page, bid = self.docs.page, self._selected_borehole()
        doc = {"settings": self.settings(), "layers": self.layer_edits, "layer_state": self.layer_state, "las": self.las_files,
               "crs": self.project.crs}
        files = {k: getattr(self, k + "_path") for k in ("boundary", "dem", "constraints", "wells")}

        def after():
            self.project_path, self._saved_key = path, saved
            self.holes.select(bid)
            self.show_page(page)
            if page == "Boreholes":
                self.show_striplog(self._selected_borehole())
        self.load(self.data_path, legend=self.legend_path, name=self.project.name, files=files, doc=doc, after=after)

    # -- 3D model --------------------------------------------------------------------------------

    def _method_changed(self, idx=0):
        self.interp.method = self.p_grid.currentData()

    def influence_settings(self):
        if not self.need_project():
            return
        dlg = dl.InfluenceDialog(self.project, self.interp, self)
        if dlg.exec() != QDialog.Accepted:
            return
        interp = dlg.value()
        self.p_grid.setCurrentIndex(max(0, self.p_grid.findData(interp.method)))
        self.interp = interp
        self.log(f"Borehole influence: {interp.label()}.")
        self.build_model()

    def build_model(self, *_, after=None):
        if not self.need_project():
            return
        p = self.project
        b = p.boreholes.dropna(subset=["x", "y"])
        if not len(p.lithology) or not p.lithology["code"].notna().any():
            QMessageBox.information(self, "Build model", "This project has no lithology. Fill the Lithology sheet with borehole "
                                    "ID, from, to and code.")
            return
        if len(b) < 2 or (b["x"].nunique() < 2 and b["y"].nunique() < 2):
            QMessageBox.information(self, "Build model", "The boreholes need different X and Y coordinates.")
            return
        method, datum = self.p_method.currentData(), self.p_datum.currentData()
        cell, dz = self.p_cell.value() or None, self.p_dz.value() or None
        bnd = self.boundary if self.p_clipb.isChecked() else None
        dem = self.dem if self.p_usedem.isChecked() else None
        rectify, constraints = self.p_rectify.isChecked(), self.constraints
        grid = copy.copy(self.interp)
        if self._collars is not None:
            p.boreholes["elevation"] = self._collars
        self._dem_report = None

        def work():
            if dem is not None:
                from ..dem import rectify_collars

                d = rectify_collars(p, dem, replace=rectify)["difference"].dropna()
                self._dem_report = (len(d), float(d.mean()), float(d.abs().max())) if len(d) else None
            if method == "horizons":
                from ..horizons import build_horizon_model

                return build_horizon_model(p, cell, dz, method=grid, boundary=bnd, dem=dem, constraints=constraints)
            from ..model3d import build_model

            return build_model(p, cell, dz, power=grid.power, datum=datum, boundary=bnd, dem=dem)

        def done(m):
            self._set_model(m)
            self.log(f"3D model: {len(m.codes)} units, cells of {m.cell:g} x {m.cell:g} x {m.dz:g} m"
                     + (f", {len(m.horizons)} horizons, {grid.label()}" if method == "horizons" else ", voxel") + ".")
            if self._dem_report:
                n, mean, worst = self._dem_report
                self.log(f"  collars less DEM: {mean:+.1f} m on average, {worst:.1f} m at most, {n} holes"
                         + ("; collars set to the DEM." if rectify else "."))
            cov = getattr(m, "coverage", None)
            if cov is not None and cov < 0.8:
                self.log(f"  only {cov * 100:.0f} % of the study area lies between boreholes; the rest is extrapolated.")
            if after:
                after()
        self.run("Building the 3D model", work, done)

    def _set_model(self, m):
        """Take a new lithology model: tables, tree and 3D view."""
        self.model = m
        m.project = self.project
        self.property = None
        self._fill_volumes(getattr(self, "_saved_sy", None) or None)
        self._saved_sy = None
        self._fill_horizons()
        self.redraw(reset_view=True)
        self.docs.setCurrentWidget(self.viewer)
        self._list_model()

    def _redraw_soon(self, *_):
        self._later.start()

    def redraw(self, reset_view: bool = False):
        if self.model is None:
            return
        from ..solid import build_solids

        m = self.model
        cut = self.p_cut.currentData()
        cut = None if cut == "none" else cut
        self.solids = build_solids(m, self.p_smooth.value() / 4.0, cut, per_horizon=getattr(m, "kind", "") == "horizon")
        clip = self.ribbon.buttons["clip"]
        if clip.isChecked():
            clip.setChecked(False)
        if reset_view:
            self.viewer.bounds = None
        self.viewer.show_model(m, self.solids, self.project.legend, self.p_ve.value(), boreholes=self.p_holes.isChecked(),
                               labels=self.p_labels.isChecked(), boundary=self.p_bnd.isChecked(),
                               opacity=self.p_opacity.value() / 100.0, project=self.project, layer_state=self.layer_state)
        if self.dem is not None and self.ribbon.buttons["sh_terrain"].isChecked():
            self.viewer.show_terrain(self.dem)
        if self.constraints is not None and len(self.constraints):
            self.viewer.show_constraints(self.constraints)
        if self.pit is not None:
            self.viewer.show_pit(self.pit)
        self._update_legend()
        self._refresh_tree()

    def show_units(self):
        """Back from a block or property view to the lithology units."""
        if self._need_model():
            self.redraw()
            self.docs.setCurrentWidget(self.viewer)

    def view(self, name: str):
        self.docs.setCurrentWidget(self.viewer)
        self.viewer.set_view(name)

    def toggle_clip(self, on: bool):
        if self.model is None:
            self.ribbon.buttons["clip"].setChecked(False)
            return
        self.docs.setCurrentWidget(self.viewer)
        self.viewer.enable_clip() if on else self.viewer.disable_clip()

    def _sy(self) -> dict:
        """Specific yields typed in the volume table."""
        sy = {}
        for r in range(self.vol.rowCount()):
            a, b = self.vol.item(r, 0), self.vol.item(r, 3)
            try:
                v = float(b.text().strip())
            except (AttributeError, ValueError):
                continue
            if 0 <= v <= 1:
                sy[a.data(Qt.UserRole)] = v
        return sy

    @staticmethod
    def _cell(text, icon=None, editable=False, code=None):
        it = QTableWidgetItem(icon, text) if icon is not None else QTableWidgetItem(text)
        if icon is None:
            it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        if not editable:
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
        if code is not None:
            it.setData(Qt.UserRole, code)
        return it

    def _fill_volumes(self, sy: dict | None = None):
        if self.model is None:
            self.vol.setRowCount(0)
            return
        sy = self._sy() if sy is None else sy
        t = self.model.volumes(sy)
        self.vol.blockSignals(True)
        self.vol.setRowCount(len(t))
        for i, (_, r) in enumerate(t.iterrows()):
            c = r["code"]
            store = r.get("storage_mcm", np.nan)
            row = (self._cell(self._unit_name(c), swatch(self.project.legend.get(c).color), code=c),
                   self._cell(f"{r['volume_mcm']:,.2f}"), self._cell(f"{r['percent']:.1f}"),
                   self._cell(f"{sy[c]:g}" if c in sy else "", editable=True),
                   self._cell(f"{store:,.3f}" if pd.notna(store) else ""))
            for j, it in enumerate(row):
                self.vol.setItem(i, j, it)
        self.vol.blockSignals(False)
        total = t["storage_mcm"].sum() if "storage_mcm" in t else 0
        self.vol_note.setText(f"Total {t['volume_mcm'].sum():,.2f} million m3 (MCM)" + (f"; storage {total:,.3f} MCM if the units are "
                              "saturated" if total else ". Type a specific yield (0 to 1) to estimate storage") + ".")

    def _sy_changed(self, it):
        if it.column() == 3:
            t = it.text().strip()
            try:
                ok = not t or 0 <= float(t) <= 1
            except ValueError:
                ok = False
            if not ok:
                self.log(f"Specific yield '{t}' is not a fraction from 0 to 1.")
            self._fill_volumes()

    def _fill_horizons(self):
        m = self.model
        layered = getattr(m, "kind", "") == "horizon"
        self.vtabs.setTabEnabled(1, layered)
        if not layered:
            self.hvol.setRowCount(0)
            return
        from ..horizons import horizon_volumes

        t = horizon_volumes(m, self.project.legend)
        self.hvol.setRowCount(len(t))
        for i, (_, r) in enumerate(t.iterrows()):
            row = (self._cell(str(r["layer"]), swatch(self.project.legend.get(r["code"]).color)), self._cell(str(r["holes_present"])),
                   self._cell(f"{r['mean_thickness_m']:.1f}"), self._cell(f"{r['area_present_pct']:.0f}"),
                   self._cell(f"{r['volume_mcm']:,.2f}"))
            for j, it in enumerate(row):
                self.hvol.setItem(i, j, it)

    def _update_legend(self):
        t = self.model.volumes().set_index("code")["volume_mcm"]
        self.viewer.legend.set_items([
            {"code": c, "name": self.project.legend.get(c).name, "color": self.project.legend.get(c).color,
             "volume": float(t.get(c, 0.0)), "visible": self.layer_state.get(c, {}).get("visible", True)}
            for c in self.model.codes])

    def layer_properties(self, code: str | None = None):
        if not self.need_project():
            return
        from .legendbar import LayerPropertiesDialog

        vols = dict(self.model.volumes()[["code", "volume_mcm"]].to_numpy()) if self.model is not None else {}
        dlg = LayerPropertiesDialog(self.project.legend, dl.used_codes(self.project), self.layer_state, code, vols, self)
        dlg.applied.connect(self._apply_layers)
        dlg.exec()

    def _apply_layers(self, rows: dict):
        for c, r in rows.items():
            lt = self.project.legend.get(c)
            if (r["name"], r["color"], r["pattern"]) != (lt.name, lt.color, lt.pattern):
                self.layer_edits[c] = {k: r[k] for k in ("name", "color", "pattern")}
            self.layer_state[c] = {"visible": r["visible"], "opacity": r["opacity"]}
        self._apply_edits()
        self.viewer.unit_opacity = self._unit_opacity()
        self._legend_changed()

    # -- look of the 3D view ---------------------------------------------------------------------

    def set_theme(self, mode: str):
        theme.apply(QApplication.instance(), mode)
        theme.save_mode(mode)
        self.ribbon.refresh_icons()
        self.p_influence.setIcon(theme.icon("mdi6.tune-variant"))
        self.p_cons.setIcon(theme.icon("mdi6.vector-polyline-edit"))
        for part in (self.home_panel, self.holes, self.log_settings, self.sec_list, self.sec_settings):
            part.apply_theme()
        self._modes[theme.MODE].setChecked(True)
        for k in range(self.docs.count()):
            w = self.docs.widget(k)
            if hasattr(w, "apply_theme"):
                w.apply_theme()
        self._refresh_tree()

    def set_texture(self, kind: str, on: bool):
        for key, name in (("rn_grain", "grain"), ("rn_pattern", "pattern")):
            self.ribbon.buttons[key].setChecked(bool(on) and kind == name)
        self.viewer.look["texture"] = kind if on else "none"
        self.redraw()

    def set_look(self, kind: str, on: bool):
        self.viewer.look[kind] = bool(on)
        self.redraw()

    def set_bg(self, kind: str):
        self.viewer.set_background(kind)
        self.viewer._labels()
        self.viewer.plotter.render()

    def toggle_legend(self, on: bool):
        self.viewer.legend.set_enabled_bar(on)

    def toggle_grid(self, on: bool):
        self.viewer.set_axes_grid(on)

    def toggle_terrain(self, on: bool):
        b = self.ribbon.buttons["sh_terrain"]
        if on and self.dem is None:
            b.setChecked(False)
            QMessageBox.information(self, "Terrain", "Load an elevation model first (Home, Terrain).")
            return
        if self.model is None:
            return
        if on:
            self.viewer.scene_state.pop(("terrain", ""), None)
            self.viewer.show_terrain(self.dem)
        else:
            self.viewer.remove("terrain")
            self.viewer.plotter.render()

    # -- 2D pages --------------------------------------------------------------------------------

    def show_striplog(self, bid: str | None = None, sheet: int = 1):
        if not self.need_project():
            return
        from itertools import islice

        from ..striplog import striplog_pages

        bid = bid or self._selected_borehole()
        if not bid:
            return
        bh = self.project.borehole(bid)
        self.holes.select(bid)
        self.log_settings.show_borehole(bh)

        def make(k=sheet):
            return next(islice(striplog_pages(bh, self.project.legend, self.log_settings.style(self._title())), k - 1, None))
        self._log_of = bid
        self._show_doc(self.doc_log, make)
        style = self.log_settings.style()
        n = max(1, int(np.ceil(bh.depth / (style.body_h * style.scale / 1000) - 1e-9))) if style.scale else 1
        self.doc_log.set_sheets(sheet, n, lambda k: self.show_striplog(bid, k))
        self.log(f"Strip log of {bid}.")

    def _log_changed(self):
        """Draw the log again with the settings of the panel."""
        if self.doc_log.filled and self.project is not None:
            self.show_striplog(self._log_of)

    def show_fence(self):
        if not self.need_project():
            return
        from ..fence import fence_figure, network_edges

        try:
            edges = network_edges(self.project, method="mst")
            self._show_doc(self.doc_fence, lambda: fence_figure(self.project, edges, legend=self.project.legend, title=self._title()))
        except ValueError as e:
            QMessageBox.information(self, "Fence diagram", str(e))
            return
        self.log(f"Fence diagram: {len(edges)} panels.")

    def new_map(self):
        if not self.need_project():
            return
        dlg = dl.MapDialog(self.project, self.boundary is not None, self)
        if dlg.exec() != QDialog.Accepted:
            return
        self.draw_map(*dlg.values())

    def draw_map(self, attr, method="idw", cell=None, clip=False):
        from ..grid import grid_attribute
        from ..maps import map_figure

        try:
            g, vals = grid_attribute(self.project, attr, method=method, cell=cell, boundary=self.boundary if clip else None)
            self._show_doc(self.doc_map, lambda: map_figure(g, vals, attr, legend=self.project.legend, method=method,
                                                            title=self._title(), all_xy=self.project.boreholes))
        except ValueError as e:
            QMessageBox.information(self, "Map", str(e))
            return
        self._current_map = g
        self.log(f"Map: {attr}, {method}, cells of {g.cell:g} m.")


def _sheet_folder(path: Path) -> bool:
    """True when a CSV is one table of a project kept as a folder of CSV files."""
    from ..io import _match_table

    return _match_table(path.stem) is not None
