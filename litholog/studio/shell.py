"""The frame of the window: top bar, tools of each page, the pages themselves and the search box."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QPainter
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme


def line(vertical=False, name="Line", length=None) -> QFrame:
    """A thin dividing line."""
    f = QFrame()
    f.setObjectName(name)
    if vertical:
        f.setFixedWidth(1)
        if length:
            f.setFixedHeight(length)
    else:
        f.setFixedHeight(1)
    return f


# -- top bar ---------------------------------------------------------------------------------------

class _NavTab(QPushButton):
    """A page name with an orange bar below it while its page is on show."""

    def __init__(self, text):
        super().__init__(text)
        self.setObjectName("NavTab")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        f = self.font()
        f.setPointSizeF(10)
        f.setBold(True)                    # room for the bold name, so that the others do not move
        from PySide6.QtGui import QFontMetrics

        self.setMinimumWidth(QFontMetrics(f).horizontalAdvance(text) + 28)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.isChecked():
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ORANGE))
            p.drawRoundedRect(QRect(12, self.height() - 4, self.width() - 24, 4), 1.5, 1.5)


class TopBar(QWidget):
    page_chosen = Signal(str)

    def __init__(self, pages, parent=None):
        super().__init__(parent)
        from .logo import pixmap

        self.setObjectName("TopBar")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedHeight(48)
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 0, 10, 0)
        h.setSpacing(0)
        h.setSizeConstraint(QLayout.SetNoConstraint)
        mark = QLabel()
        ratio = self.devicePixelRatioF()
        pm = pixmap(round(28 * ratio))
        pm.setDevicePixelRatio(ratio)
        mark.setPixmap(pm)
        self.name = QLabel("LithoLog Studio")
        self.name.setObjectName("AppName")
        h.addWidget(mark)
        h.addSpacing(10)
        h.addWidget(self.name)
        h.addSpacing(16)
        h.addWidget(line(True, "TopLine", 26))
        h.addSpacing(8)
        self.tabs, group = {}, QButtonGroup(self)
        for p in pages:
            b = self.tabs[p] = _NavTab(p)
            b.clicked.connect(lambda _=False, p=p: self.page_chosen.emit(p))
            group.addButton(b)
            h.addWidget(b)
        h.addStretch(1)
        self.tools = {}
        self.icons = {"search": "mdi6.magnify", "help": "mdi6.help-circle-outline", "settings": "mdi6.cog-outline"}
        for key, tip in (("search", "Find a tool, borehole or project (Ctrl+K)"), ("help", "Help"), ("settings", "Settings")):
            b = self.tools[key] = QToolButton()
            b.setObjectName("TopIcon")
            b.setIcon(theme.icon(self.icons[key], color=theme.NAVY_TEXT))
            b.setIconSize(QSize(21, 21))
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.setPopupMode(QToolButton.InstantPopup)
            h.addWidget(b)
            h.addSpacing(2)

    def minimumSizeHint(self):
        return QSize(400, 48)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        need = sum(b.minimumWidth() for b in self.tabs.values()) + 420
        self.name.setVisible(self.width() >= need)

    def show_page(self, page):
        if page in self.tabs:
            self.tabs[page].setChecked(True)


# -- tools of a page -------------------------------------------------------------------------------

class Command(QAction):
    """One tool. The same object stands on the bar, in the menus and in the search box."""

    def __init__(self, key, icon, text, call, checkable, page, parent):
        super().__init__(text, parent)
        self.key, self.icon_name, self.page = key, icon, page
        self.setIcon(theme.icon(icon))
        self.setToolTip(text)
        self.setCheckable(bool(checkable))
        if call and checkable:
            self.triggered.connect(lambda on: call(on))
        elif call:
            self.triggered.connect(lambda _=False: call())

    def click(self):
        self.trigger()


class Menu:
    """A group of tools under one name."""

    def __init__(self, title, icon, tools):
        self.title, self.icon, self.tools = title, icon, tools


class ToolStrip(QWidget):
    """The tools of one page in a row. What does not fit in the window moves into the More menu."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ToolStrip")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedHeight(52)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(12, 0, 14, 0)
        self.row.setSpacing(4)
        self.row.setSizeConstraint(QLayout.SetNoConstraint)
        self.items = []                  # (widget, line after it, Command or Menu)
        self.more = []                   # Menus that are always under More
        self.more_btn = self._button("More", None)
        self.more_btn.setProperty("menu", "yes")
        self.more_menu = QMenu(self)
        self.more_menu.aboutToShow.connect(self._fill_more)
        self.more_btn.setMenu(self.more_menu)
        self.more_btn.setPopupMode(QToolButton.InstantPopup)
        self.export = None
        self.row.addWidget(self.more_btn)
        self.row.addStretch(1)

    def _button(self, text, icon):
        b = QToolButton()
        b.setObjectName("Tool")
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if icon else Qt.ToolButtonTextOnly)
        b.setText(text.replace("&", "&&"))
        if icon:
            b.setIcon(theme.icon(icon))
        b.setIconSize(QSize(26, 19))
        return b

    def _put(self, b, what):
        rule = line(True, "ToolLine", 20)
        n = 2 * len(self.items)
        self.row.insertWidget(n, b)
        self.row.insertWidget(n + 1, rule)
        self.items.append((b, rule, what))

    def add(self, cmd: Command):
        b = self._button("", cmd.icon_name)
        b.setDefaultAction(cmd)
        b.setIconSize(QSize(26, 19))
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._put(b, cmd)

    def _menu(self, menu: Menu) -> QMenu:
        m = QMenu(menu.title, self)
        for c in menu.tools:
            if c is None:
                m.addSeparator()
            else:
                m.addAction(c)
        return m

    def add_menu(self, menu: Menu):
        b = self._button(menu.title, menu.icon)
        b.setProperty("menu", "yes")
        b.setMenu(self._menu(menu))
        b.setPopupMode(QToolButton.InstantPopup)
        self._put(b, menu)

    def set_export(self, title, tools):
        """The filled button at the right end: one tool, or several under it."""
        b = self.export = self._button(title, "mdi6.tray-arrow-down")
        b.setObjectName("Export")
        if len(tools) == 1:
            b.clicked.connect(lambda _=False: tools[0].trigger())
        else:
            b.setMenu(self._menu(Menu(title, None, tools)))
            b.setPopupMode(QToolButton.InstantPopup)
        self.row.addWidget(b)

    def minimumSizeHint(self):
        return QSize(300, 52)

    def refresh_icons(self):
        for b, _, what in self.items:
            if isinstance(what, Menu):
                b.setIcon(theme.icon(what.icon))
        if self.export is not None:
            self.export.setIcon(theme.icon("mdi6.tray-arrow-down", color=theme.ON_ACCENT))
        self._fit()

    def _fit(self):
        gap = self.row.spacing()
        room = self.width() - 26 - (self.export.sizeHint().width() + 2 * gap if self.export is not None else 0)
        widths = [b.sizeHint().width() + 2 * gap + 1 for b, _, _ in self.items]
        more = self.more_btn.sizeHint().width() + gap
        shown = len(widths)
        if self.more or sum(widths) > room:
            shown = next((k for k in range(len(widths) + 1) if sum(widths[:k + 1]) > room - more), len(widths))
        shown = min(shown, len(widths))
        self.more_btn.setVisible(bool(self.more) or shown < len(widths))
        last = shown - 1 if not self.more_btn.isVisibleTo(self) else shown
        for k, (b, rule, _) in enumerate(self.items):
            b.setVisible(k < shown)
            rule.setVisible(k < shown and k < last)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh_icons()

    def _fill_more(self):
        self.more_menu.clear()
        for b, _, what in self.items:
            if b.isVisibleTo(self):
                continue
            if isinstance(what, Menu):
                self.more_menu.addMenu(self._menu(what)).setIcon(theme.icon(what.icon))
            else:
                self.more_menu.addAction(what)
        if self.more_menu.actions() and self.more:
            self.more_menu.addSeparator()
        for m in self.more:
            self.more_menu.addMenu(self._menu(m)).setIcon(theme.icon(m.icon))


class Commands(QStackedWidget):
    """The tools of every page. ``buttons`` holds each one by its key."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.buttons, self.strips = {}, {}
        self.setFixedHeight(52)

    def _cmd(self, page, spec):
        if spec is None or isinstance(spec, Command):
            return spec
        if isinstance(spec, str):
            return self.buttons[spec]
        key, icon, text, call, *check = spec
        c = self.buttons[key] = Command(key, icon, text, call, bool(check and check[0]), page, self)
        return c

    def _resolve(self, page, m: Menu) -> Menu:
        return Menu(m.title, m.icon, [self._cmd(page, t) for t in m.tools])

    def strip(self, page, tools, more=(), export=None):
        """``tools`` and ``more``: tuples (key, icon, text, function, checkable), keys of tools made before, or Menus."""
        s = self.strips[page] = ToolStrip(self)
        for t in tools:
            if isinstance(t, Menu):
                s.add_menu(self._resolve(page, t))
            else:
                s.add(self._cmd(page, t))
        s.more = [self._resolve(page, m) for m in more]
        if export:
            s.set_export(export[0], [self._cmd(page, t) for t in export[1]])
        self.addWidget(s)
        return s

    def mark(self, key):
        """Show which tool drew the page on show."""
        for s in self.strips.values():
            for b, _, what in s.items:
                on = "yes" if isinstance(what, Command) and what.key == key else "no"
                if b.property("active") != on:
                    b.setProperty("active", on)
                    b.style().unpolish(b)
                    b.style().polish(b)

    def show_page(self, page):
        self.setVisible(page in self.strips)
        if page in self.strips:
            self.setCurrentWidget(self.strips[page])

    def refresh_icons(self):
        """Re-colour the icons after a theme change."""
        for c in self.buttons.values():
            c.setIcon(theme.icon(c.icon_name))
        for s in self.strips.values():
            s.refresh_icons()


# -- pages -----------------------------------------------------------------------------------------

class Documents(QWidget):
    """The drawings and views. Each belongs to a page of the top bar; a page with several shows their names."""

    changed = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.bar = QWidget()
        self.bar.setObjectName("PageTabs")
        self.bar.setAttribute(Qt.WA_StyledBackground)
        self.bar_row = QHBoxLayout(self.bar)
        self.bar_row.setContentsMargins(10, 0, 10, 0)
        self.bar_row.setSpacing(2)
        self.bar_row.addStretch(1)
        self.stack = QStackedWidget()
        v.addWidget(self.bar)
        v.addWidget(self.stack, 1)
        self._names, self._pages, self._tabs, self._last = [], [], [], {}
        self.page = None
        self.stack.currentChanged.connect(self._moved)

    def add(self, widget, name, *pages):
        """``pages``: where it can be seen, its own page first."""
        self._names.append(name)
        self._pages.append(pages)
        b = QPushButton(name)
        b.setObjectName("PageTab")
        b.setCheckable(True)
        b.setAutoExclusive(False)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False, w=widget: self.setCurrentWidget(w))
        self._tabs.append(b)
        self.bar_row.insertWidget(len(self._tabs) - 1, b)
        self.stack.addWidget(widget)

    def count(self):
        return self.stack.count()

    def widget(self, k):
        return self.stack.widget(k)

    def indexOf(self, w):
        return self.stack.indexOf(w)

    def tabText(self, k):
        return self._names[k] if 0 <= k < len(self._names) else ""

    def currentIndex(self):
        return self.stack.currentIndex()

    def currentWidget(self):
        return self.stack.currentWidget()

    @staticmethod
    def _filled(w):
        return bool(getattr(w, "filled", True))

    def setCurrentWidget(self, w):
        """Show a drawing, on the present page when it can be seen there and otherwise on its own page."""
        k = self.indexOf(w)
        if k < 0:
            return
        self.page = self.page if self.page in self._pages[k] else self._pages[k][0]
        if k == self.currentIndex():
            self._moved()
        else:
            self.stack.setCurrentIndex(k)

    def show_page(self, page):
        """The drawing last seen on this page."""
        here = [k for k, p in enumerate(self._pages) if page in p]
        if here:
            self.page = page
            k = self._last.get(page, here[0])
            if not self._filled(self.widget(k)):
                k = next((j for j in here if self._filled(self.widget(j))), here[0])
            self.setCurrentWidget(self.widget(k))

    def _moved(self, *_):
        k = self.currentIndex()
        if k < 0 or k >= len(self._pages):
            return
        if self.page not in self._pages[k]:
            self.page = self._pages[k][0]
        self._last[self.page] = k
        self.refresh_tabs()
        self.changed.emit(self.currentWidget())

    def refresh_tabs(self):
        """Names of the drawings of this page: only those that hold something, and none when there is one."""
        now = self.currentIndex()
        here = [k for k, p in enumerate(self._pages) if self.page in p and (k == now or self._filled(self.widget(k)))]
        for k, b in enumerate(self._tabs):
            b.setVisible(k in here)
            b.setChecked(k == now)
        self.bar.setVisible(len(here) > 1)


class SidePanel(QStackedWidget):
    """A panel beside the drawing with its own content for each page."""

    def __init__(self, width, parent=None):
        super().__init__(parent)
        self.setObjectName("SidePanel")
        self.pages, self.wide = {}, width
        self.widths = {}                  # widget -> its width, changed when the user drags the edge

    def add(self, widget, *pages, width=None):
        self.widths[widget] = width or self.wide
        widget.setObjectName(widget.objectName() or "SideInner")
        widget.setAttribute(Qt.WA_StyledBackground)
        self.addWidget(widget)
        for p in pages:
            self.pages[p] = widget

    def show_page(self, page):
        w = self.pages.get(page)
        self.setVisible(w is not None)
        if w is not None:
            self.setCurrentWidget(w)

    def sizeHint(self):
        return QSize(self.wide, 400)

    def minimumSizeHint(self):
        return QSize(min(200, self.wide), 100)


# -- search ----------------------------------------------------------------------------------------

class Palette(QFrame):
    """Type a few letters of a tool, borehole or project and press Enter."""

    def __init__(self, parent):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("Palette")
        self.setAttribute(Qt.WA_StyledBackground)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 6, 10, 10)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Find a tool, borehole or project")
        self.list = QListWidget()
        self.list.setIconSize(QSize(19, 19))
        v.addWidget(self.edit)
        v.addWidget(line())
        v.addWidget(self.list)
        self.entries = []
        self.edit.textChanged.connect(self._filter)
        self.edit.returnPressed.connect(self._go)
        self.edit.installEventFilter(self)
        self.list.itemClicked.connect(lambda _: self._go())

    def open(self, entries):
        """``entries``: (icon, text, where, function)."""
        self.entries = entries
        self.edit.clear()
        self._filter("")
        box = self.parentWidget()
        w = min(620, box.width() - 40)
        self.setFixedSize(w, 430)
        self.move(box.mapToGlobal(QPoint((box.width() - w) // 2, 60)))
        self.show()
        self.edit.setFocus()

    @staticmethod
    def _score(words, text):
        """Lower is better; None when a word is missing."""
        at = [text.find(w) for w in words]
        if any(a < 0 for a in at):
            return None
        return sum(0 if a == 0 or text[a - 1] == " " else 1 for a in at), len(text)

    def _filter(self, text):
        words = text.lower().split()
        ranked = []
        for n, e in enumerate(self.entries):
            s = self._score(words, f"{e[1]} {e[2]}".lower())
            if s is not None:
                ranked.append(((s if words else (0, 0)), n, e))
        self.list.clear()
        for _, _, (icon, name, where, call) in sorted(ranked, key=lambda r: r[:2])[:60]:
            it = QListWidgetItem(theme.icon(icon, color=theme.TEXT_DIM), f"{name}      {where}")
            it.setData(Qt.UserRole, call)
            self.list.addItem(it)
        self.list.setCurrentRow(0)

    def eventFilter(self, obj, e):
        if e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Down, Qt.Key_Up):
            n = max(self.list.count(), 1)
            self.list.setCurrentRow((self.list.currentRow() + (1 if e.key() == Qt.Key_Down else -1)) % n)
            return True
        return super().eventFilter(obj, e)

    def _go(self):
        it = self.list.currentItem()
        if it is not None:
            self.hide()
            it.data(Qt.UserRole)()
