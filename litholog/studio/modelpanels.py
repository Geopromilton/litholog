"""Side panels of the 3D Model page: the scene with its eyes and saved views, and the settings of the model."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSlider,
    QSpinBox,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QToolButton,
    QTreeWidget,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .panels import Section, SettingsPanel, Switch, choices

VIEWS = (("Perspective", "iso_sw", "mdi6.cube-outline"), ("Top", "top", "mdi6.arrow-collapse-down"),
         ("From the south", "front", "mdi6.arrow-up"), ("From the west", "left", "mdi6.arrow-right"))


class _Eyes(QStyledItemDelegate):
    """Shows the tick of an item as an eye that can be clicked, and a second text at the right."""

    WIDE = 24

    def initStyleOption(self, opt, index):
        super().initStyleOption(opt, index)
        opt.features &= ~opt.ViewItemFeature.HasCheckIndicator

    def _eye(self, rect):
        return QRect(rect.left(), rect.top(), self.WIDE, rect.height())

    def paint(self, p, opt, index):
        state = index.data(Qt.CheckStateRole)
        side = index.data(Qt.UserRole + 1)
        whole = QRect(opt.rect)
        o = type(opt)(opt)
        if opt.state & QStyle.State_Selected:
            p.fillRect(whole, QColor(theme.SELECT))
        if state is not None:
            on = Qt.CheckState(state) != Qt.Unchecked
            size = QSize(17, 17)
            r = self._eye(whole)
            theme.icon("mdi6.eye-outline" if on else "mdi6.eye-off-outline", color=theme.TEXT if on else theme.TEXT_DIM).paint(
                p, QRect(r.left() + 2, r.center().y() - 8, size.width(), size.height()))
            o.rect = whole.adjusted(self.WIDE, 0, 0, 0)
        if side:
            f = QFont(opt.font)
            w = QFontMetrics(f).horizontalAdvance(side) + 12
            p.save()
            p.setPen(QColor(theme.TEXT_DIM))
            p.drawText(whole.adjusted(0, 0, -6, 0), Qt.AlignRight | Qt.AlignVCenter, side)
            p.restore()
            o.rect = o.rect.adjusted(0, 0, -w, 0)
        super().paint(p, o, index)

    def sizeHint(self, opt, index):
        return QSize(super().sizeHint(opt, index).width() + self.WIDE, 28)

    def editorEvent(self, e, model, opt, index):
        state = index.data(Qt.CheckStateRole)
        if state is None or not (index.flags() & Qt.ItemIsUserCheckable):
            return False
        if e.type() == QEvent.MouseButtonRelease and self._eye(opt.rect).contains(e.position().toPoint()) \
                or e.type() == QEvent.KeyPress and e.key() == Qt.Key_Space:
            new = Qt.Unchecked if Qt.CheckState(state) == Qt.Checked else Qt.Checked
            return model.setData(index, new, Qt.CheckStateRole)
        return e.type() == QEvent.MouseButtonDblClick and self._eye(opt.rect).contains(e.position().toPoint())


class ScenePanel(QWidget):
    """What is in the 3D view, each with an eye to show or hide it, and the saved views."""

    view_chosen = Signal(str)            # one of VIEWS
    kept_chosen = Signal(int)            # a view saved by the user
    keep = Signal()
    rename = Signal(int)
    remove = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 14, 8, 8)
        v.setSpacing(8)
        self.title = QLabel("No project open")
        self.title.setObjectName("PanelTitle")
        self.title.setWordWrap(True)
        v.addWidget(self.title)
        self.scene = Section("Scene")
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        self.tree.setIconSize(QSize(18, 18))
        self.tree.setItemDelegate(_Eyes(self.tree))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scene.rows.setContentsMargins(0, 0, 0, 4)
        self.scene.add(self.tree)
        v.addWidget(self.scene, 1)
        self.views = Section("Saved views")
        self.plus = QToolButton()
        self.plus.setObjectName("RowIcon")
        self.plus.setToolTip("Keep the present view")
        self.plus.setAccessibleName("Keep the present view")
        self.plus.clicked.connect(lambda _=False: self.keep.emit())
        h = QHBoxLayout()
        h.setSpacing(4)
        h.addWidget(self.views.head, 1)
        h.addWidget(self.plus)
        self.views.layout().insertLayout(0, h)
        self.list = QListWidget()
        self.list.setIconSize(QSize(17, 17))
        self.list.itemClicked.connect(self._chosen)
        self.list.itemActivated.connect(self._chosen)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.views.rows.setContentsMargins(0, 0, 0, 0)
        self.views.add(self.list)
        v.addWidget(self.views)
        v.addStretch(0)
        self.show_views([])
        self.apply_theme()

    def show_views(self, names, now=None):
        """The standard views, then the ones the user kept."""
        self.list.clear()
        for k, (text, key, icon) in enumerate(VIEWS):
            it = QListWidgetItem(theme.icon(icon), text)
            it.setData(Qt.UserRole, key)
            self.list.addItem(it)
        for k, text in enumerate(names):
            it = QListWidgetItem(theme.icon("mdi6.bookmark-outline"), text)
            it.setData(Qt.UserRole, k)
            self.list.addItem(it)
        self.mark(now)
        n = self.list.count()
        self.list.setFixedHeight(min(7, n) * max(self.list.sizeHintForRow(0), 24) + 6)

    def mark(self, key):
        """Show which view is on; None after the scene was turned by hand."""
        row = next((k for k in range(self.list.count()) if self.list.item(k).data(Qt.UserRole) == key), -1) if key is not None else -1
        self.list.setCurrentRow(row)

    def _chosen(self, it):
        key = it.data(Qt.UserRole)
        (self.view_chosen if isinstance(key, str) else self.kept_chosen).emit(key)

    def _menu(self, pos):
        it = self.list.itemAt(pos)
        k = it.data(Qt.UserRole) if it else None
        if not isinstance(k, int):
            return
        m = QMenu(self)
        m.addAction(theme.icon("mdi6.pencil-outline"), "Rename", lambda: self.rename.emit(k))
        m.addAction(theme.icon("mdi6.trash-can-outline"), "Remove", lambda: self.remove.emit(k))
        m.exec(self.list.viewport().mapToGlobal(pos))

    def apply_theme(self):
        for s in (self.scene, self.views):
            s.apply_theme()
        self.plus.setIcon(theme.icon("mdi6.plus"))
        for k in range(self.list.count()):
            self.list.item(k).setIcon(theme.icon(VIEWS[k][2] if k < len(VIEWS) else "mdi6.bookmark-outline"))
        self.tree.viewport().update()


class Percent(QWidget):
    """A slider with its value beside it."""

    valueChanged = Signal(int)

    def __init__(self, lo=0, hi=100, value=100, suffix=" %", parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(lo, hi)
        self.words = QLabel()
        self.words.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.words.setMinimumWidth(40)
        self.suffix = suffix
        h.addWidget(self.slider, 1)
        h.addWidget(self.words)
        self.slider.valueChanged.connect(self._told)
        self.slider.setValue(value)
        self._told(value)

    def _told(self, v):
        self.words.setText(f"{v}{self.suffix}")
        self.valueChanged.emit(v)

    def value(self):
        return self.slider.value()

    def setValue(self, v):
        self.slider.setValue(int(v))

    def setAccessibleName(self, name):
        self.slider.setAccessibleName(name)


class ClipSettings:
    """The rows of the Clipping section: on or off, axis, place and side."""

    def __init__(self, section, changed):
        self.changed = changed
        self._quiet = False
        self.level = lambda axis, at: 0.0         # set by the window: the coordinate at a place
        self.on = section.add(Switch("Enabled"))
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.axes = QButtonGroup(row)
        self.axes.setExclusive(True)
        for k, (key, tip) in enumerate((("X", "Across the easting: a face seen from the west"),
                                        ("Y", "Across the northing: a face seen from the south"),
                                        ("Z", "Across the elevation: a level seen from above"))):
            b = QPushButton(key)
            b.setObjectName("Segment")
            b.setProperty("place", ("first", "middle", "last")[k])
            b.setCheckable(True)
            b.setToolTip(tip)
            self.axes.addButton(b, k)
            h.addWidget(b, 1)
        self.axes.button(0).setChecked(True)
        section.add(row, "Axis")
        place = QWidget()
        h = QHBoxLayout(place)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.setValue(500)
        self.slider.setAccessibleName("Position of the clip plane")
        self.words = QLabel("")
        self.words.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(self.slider, 1)
        h.addWidget(self.words)
        section.add(QLabel("Position"))
        section.add(place)
        self.other = section.add(QCheckBox("Keep the other side"))
        self._soon = QTimer(row)             # while the slider moves, the cut follows it at most 25 times a second
        self._soon.setSingleShot(True)
        self._soon.setInterval(40)
        self._soon.timeout.connect(self._tell)
        self.on.toggled.connect(lambda _: self._tell())
        self.axes.idClicked.connect(lambda _: self._start())
        self.slider.valueChanged.connect(self._moved)
        self.other.toggled.connect(lambda _: self._start())

    def _start(self):
        """A change to the plane shows it as well."""
        if self._quiet:
            return
        if self.on.isChecked():
            self._tell()
        else:
            self.on.setChecked(True)

    def _moved(self, _):
        self.show_level()
        if not self._quiet and not self._soon.isActive():
            self._soon.start()

    def _tell(self):
        self.show_level()
        if not self._quiet:
            if not self.on.isChecked() and self.slider.isSliderDown():
                self.on.setChecked(True)
                return
            self.changed()

    def show_level(self):
        axis, at, _ = self.value()
        v = self.level(axis, at)
        self.words.setText("" if v is None else f"{v:,.0f} m" if axis != "z" else f"{v:,.1f} m")

    def value(self):
        return "xyz"[self.axes.checkedId()], self.slider.value() / 1000, self.other.isChecked()

    def state(self) -> dict:
        axis, at, other = self.value()
        return {"on": self.on.isChecked(), "axis": axis, "at": at, "other": other}

    def apply(self, d: dict):
        self._quiet = True
        self.axes.button("xyz".index(d.get("axis", "x"))).setChecked(True)
        self.slider.setValue(int(round(1000 * float(d.get("at", 0.5)))))
        self.other.setChecked(bool(d.get("other", False)))
        self.on.setChecked(bool(d.get("on", False)))
        self._quiet = False


def _spin(lo, hi, suffix, special=None, decimals=1, value=None):
    b = QDoubleSpinBox()
    b.setRange(lo, hi)
    b.setDecimals(decimals)
    b.setSuffix(suffix)
    b.setKeyboardTracking(False)
    if special:
        b.setSpecialValueText(special)
    if value is not None:
        b.setValue(value)
    return b


class ModelSettings(SettingsPanel):
    """How the 3D model is made and shown. The window connects the controls."""

    def __init__(self, parent=None):
        super().__init__("Model settings", parent)
        s = self.section("Interpolation")
        self.method = s.add(choices([("Horizons", "horizons"), ("Voxel", "voxel")]), "Model",
                            "Horizons: every layer is traced from hole to hole and its thickness interpolated, so thin repeated layers "
                            "stay continuous, as in a layered groundwater model.\nVoxel: each cell takes the lithology most boreholes have "
                            "at that depth (good for irregular bodies and lenses).")
        self.grid = s.add(choices([("Inverse distance", "idw"), ("Kriging", "kriging"), ("Linear (TIN)", "linear"),
                                   ("Smooth TIN", "smooth")]), "Method")
        self.cell = s.add(_spin(0, 5000, " m", "Automatic"), "Cell size")
        self.dz = s.add(_spin(0, 100, " m", "Automatic", 2), "Vertical step")
        self.datum = s.add(choices([("Depth", "depth"), ("Elevation", "elevation")]), "Compare holes at",
                           "Voxel and property models compare the holes at the same depth below ground (weathering, fractures) or at the "
                           "same elevation (flat-lying beds)")
        self.smooth = s.add(Percent(0, 10, 4, ""), "Smoothing", "Voxel models only")
        self.clipb = s.add(QCheckBox("Clip to boundary"))
        self.clipb.setChecked(True)
        self.usedem = s.add(QCheckBox("Ground from the elevation model"))
        self.rectify = s.add(QCheckBox("Set collars to that ground"))
        self.rectify.setEnabled(False)
        self.usedem.toggled.connect(self.rectify.setEnabled)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.influence, self.constraints = QPushButton("Influence"), QPushButton("Constraints")
        self.influence.setToolTip("How far and how strongly each borehole acts")
        self.constraints.setToolTip("Lines where layers end, and measured thicknesses")
        h.addWidget(self.influence)
        h.addWidget(self.constraints)
        s.add(row)
        self.build = QPushButton(" Build 3D model")
        self.build.setObjectName("Primary")
        s.add(self.build)
        s = self.section("Display")
        self.ve = s.add(_spin(0.1, 200, " x", value=5.0), "Vertical exaggeration")
        self.opacity = s.add(Percent(), "Opacity")
        self.rock = s.add(choices([("Rock patterns", "pattern"), ("Rock grain", "grain"), ("Plain colours", "none")]), "Units")
        self.ground = s.add(choices([("Shaded relief", "relief"), ("Elevation colours", "elevation"),
                                     ("Satellite or map", "picture")]), "Ground",
                            "Shaded relief: green low, brown and grey high. These are heights, not land cover. For the real land cover "
                            "choose Satellite or map and open a GeoTIFF of the site.")
        self.view = s.add(choices([("Perspective", False), ("Parallel", True)]), "Projection")
        self.holes = s.add(Switch("Boreholes", True))
        self.labels = s.add(Switch("Borehole names", True))
        self.bnd = s.add(Switch("Study area outline", True))
        self.axes = s.add(Switch("Coordinates", False))
        s = self.section("Clipping")
        self.clip_section = s
        self.cut = choices([("None", "none"), ("South-west", "sw"), ("South-east", "se"), ("North-west", "nw"), ("North-east", "ne")])
        s = self.section("Cut-out corner")
        s.add(self.cut, "Corner", "Takes a quarter of the model out to show its inside")
        s = self.section("Volumes")
        self.total = QLabel("Build a model to see volumes.")
        self.total.setObjectName("Dim")
        self.total.setWordWrap(True)
        s.add(self.total)
        self.volumes = QPushButton("Show the tables")
        s.add(self.volumes)
        s = self.section("Text")
        self.labsize, self.axsize = QSpinBox(), QSpinBox()
        for b, n, text in ((self.labsize, 13, "Borehole names"), (self.axsize, 11, "Coordinates")):
            b.setRange(6, 40)
            b.setSuffix(" px")
            b.setValue(n)
            s.add(b, text)
        s.head.setChecked(False)
        self.apply_theme()

    def apply_theme(self):
        super().apply_theme()
        self.build.setIcon(theme.icon("mdi6.layers-outline", color=theme.ON_ACCENT))
        self.influence.setIcon(theme.icon("mdi6.tune-variant"))
        self.constraints.setIcon(theme.icon("mdi6.vector-polyline-edit"))


def volume_table(heads) -> QTableWidget:
    t = QTableWidget()
    t.setColumnCount(len(heads))
    t.setHorizontalHeaderLabels(heads)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    t.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
    t.verticalHeader().hide()
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    t.verticalHeader().setDefaultSectionSize(34)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    return t


class VolumesPage(QWidget):
    """The volumes of the model by unit and by horizon."""

    def __init__(self, empty, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.empty = empty
        v.addWidget(empty, 1)
        self.body = QWidget()
        self.body.setObjectName("Desk")
        self.body.setAttribute(Qt.WA_StyledBackground)
        v.addWidget(self.body, 1)
        b = QVBoxLayout(self.body)
        b.setContentsMargins(26, 20, 26, 20)
        b.setSpacing(10)
        self.vol = volume_table(["Unit", "Volume (MCM)", "Share (%)", "Specific yield", "Storage (MCM)"])
        self.hvol = volume_table(["Horizon, top to bottom", "Boreholes with it", "Mean thickness (m)", "Area (%)", "Volume (MCM)"])
        self.hvol.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.note = QLabel()
        self.note.setObjectName("Dim")
        self.note.setWordWrap(True)
        self.hhead = QLabel("Volumes by horizon")
        head = QLabel("Volumes by unit")
        for a in (head, self.hhead):
            a.setObjectName("PanelTitle")
        for w, k in ((head, 0), (self.vol, 1), (self.note, 0), (self.hhead, 0), (self.hvol, 1)):
            b.addWidget(w, k)
        self.show_filled(False)

    @property
    def filled(self):
        return self.body.isVisibleTo(self)

    def show_filled(self, on):
        self.empty.setVisible(not on)
        self.body.setVisible(on)
