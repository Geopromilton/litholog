"""LithoLog Studio look and feel: a light and a dark theme, both with a navy top bar and teal buttons.

The colour names below are module globals read at call time, so switching the
theme (``set_mode``) and re-applying the style sheet updates the whole UI.
"""
from __future__ import annotations
from PySide6.QtGui import QColor, QPalette

THEMES = {
    'light': dict(
        ACCENT='#00796B',            # buttons, ticks and focus
        ACCENT_2='#1F6FB2',
        BG='#EEF3F8',
        PANEL='#FFFFFF',
        PANEL_2='#F4F7FB',
        BORDER='#D3DDE8',
        TEXT='#0B1B2B',
        TEXT_DIM='#56667A',
        SELECT='#A6F4E7',            # the chosen item of a list
        ALT='#F7F9FC',
        HEAD='#E1E8F1',              # headings of tables and settings
        VIEW_BG_BOTTOM='#03162B',
        VIEW_BG_TOP='#0B2C49',
        VIEW_INK='#E3ECF5',
        ON_ACCENT='#FFFFFF',
        HOVER='#00655A',
    ),
    'dark': dict(
        ACCENT='#2CCDB6',
        ACCENT_2='#5AB0EE',
        BG='#0A1624',
        PANEL='#0F2032',
        PANEL_2='#16293D',
        BORDER='#26394E',
        TEXT='#E7EEF6',
        TEXT_DIM='#94A7BC',
        SELECT='#11574F',
        ALT='#12253A',
        HEAD='#1A3047',
        VIEW_BG_BOTTOM='#03101F',
        VIEW_BG_TOP='#0A2640',
        VIEW_INK='#E3ECF5',
        ON_ACCENT='#03162B',
        HOVER='#57DECB',
    ),
}
# The bar at the top and the large picture of the start page are navy in both themes.
NAVY, NAVY_2, NAVY_TEXT, NAVY_DIM = '#03162B', '#12304D', '#F2F7FC', '#B9C8D8'
ORANGE, MINT = '#FF9F1C', '#7FF3DF'

MODE = 'light'
ACCENT = ACCENT_2 = BG = PANEL = PANEL_2 = BORDER = TEXT = TEXT_DIM = SELECT = ALT = HEAD = ''
VIEW_BG_BOTTOM = VIEW_BG_TOP = VIEW_INK = ON_ACCENT = HOVER = ''


def set_mode(mode: str = 'light'):
    global MODE
    MODE = mode if mode in THEMES else 'light'
    globals().update(THEMES[MODE])


set_mode('light')


def _marks() -> dict:
    """Small pictures for the style sheet (tick and arrows) in the colours of the theme."""
    from ..paths import app_data_dir

    folder = app_data_dir() / "marks"
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for key, name, colour in (("check", "mdi6.check-bold", ON_ACCENT), ("up", "mdi6.chevron-up", TEXT_DIM),
                              ("down", "mdi6.chevron-down", TEXT_DIM)):
        f = folder / f"{key}_{MODE}.png"
        try:
            icon(name, color=colour).pixmap(32, 32).save(str(f))
        except Exception:  # noqa: BLE001 - without the icon font the boxes are only filled
            pass
        out[key] = '"' + f.as_posix() + '"'
    return out


def qss() -> str:
    marks = _marks()
    return f"""
* {{ font-family: 'Inter', 'Segoe UI', 'DejaVu Sans', sans-serif; font-size: 9.5pt; color: {TEXT}; }}
QMainWindow, QWidget {{ background: {BG}; }}
QToolTip {{ background: {NAVY}; color: {NAVY_TEXT}; border: 1px solid {NAVY_2}; padding: 5px 7px; }}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}

/* Top bar */
#TopBar {{ background: {NAVY}; }}
#TopBar QWidget {{ background: transparent; }}
#AppName {{ color: {NAVY_TEXT}; font-size: 13pt; font-weight: 700; }}
#TopLine {{ background: {NAVY_2}; }}
QPushButton#NavTab {{ background: transparent; border: none; border-radius: 0; color: #D3DFEB; font-size: 10pt;
                      font-weight: 400; padding: 0 14px; }}
QPushButton#NavTab:hover {{ background: {NAVY_2}; }}
QPushButton#NavTab:checked {{ font-weight: 700; color: #FFFFFF; }}
QPushButton#NavTab:focus {{ background: {NAVY_2}; }}
QToolButton#TopIcon {{ background: transparent; border: none; border-radius: 6px; padding: 6px; }}
QToolButton#TopIcon:hover, QToolButton#TopIcon:focus {{ background: {NAVY_2}; }}
QToolButton#TopIcon::menu-indicator {{ image: none; }}

/* Tools of the page */
#ToolStrip {{ background: {PANEL}; border-bottom: 1px solid {BORDER}; }}
#ToolLine {{ background: {BORDER}; }}
QToolButton#Tool {{ background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 6px 10px;
                    font-weight: 500; }}
QToolButton#Tool:hover {{ background: {PANEL_2}; border-color: {BORDER}; }}
QToolButton#Tool:pressed, QToolButton#Tool:checked, QToolButton#Tool[active="yes"] {{ background: {SELECT}; border-color: {SELECT}; }}
QToolButton#Tool:focus {{ border-color: {ACCENT}; }}
QToolButton#Tool:disabled {{ color: {TEXT_DIM}; }}
QToolButton#Tool::menu-indicator {{ image: none; }}
QToolButton#Tool[menu="yes"] {{ padding-right: 24px; }}
QToolButton#Tool[menu="yes"]::menu-indicator {{ image: url({marks['down']}); width: 11px; height: 11px;
    subcontrol-origin: padding; subcontrol-position: right center; right: 8px; }}
QToolButton#Export {{ background: {ACCENT}; color: {ON_ACCENT}; border: none; border-radius: 6px; font-weight: 700;
                      padding: 8px 16px; }}
QToolButton#Export:hover, QToolButton#Export:focus {{ background: {HOVER}; }}
QToolButton#Export::menu-indicator {{ image: none; }}

/* Side panels */
#SidePanel {{ background: {PANEL}; }}
#SidePanel > QWidget, #SideInner {{ background: {PANEL}; }}
#PanelTitle {{ font-size: 12pt; font-weight: 700; color: {TEXT}; }}
#Overline {{ color: {TEXT_DIM}; font-size: 8pt; font-weight: 700; letter-spacing: 1px; }}
#Line {{ background: {BORDER}; }}
QPushButton#SideItem {{ background: transparent; border: none; border-radius: 6px; text-align: left; padding: 8px 10px;
                        font-weight: 500; }}
QPushButton#SideItem:hover {{ background: {PANEL_2}; }}
QPushButton#SideItem:checked {{ background: {SELECT}; font-weight: 600; }}
QPushButton#SideItem:focus {{ border: 1px solid {ACCENT}; padding: 7px 9px; }}
#Shortcut {{ color: {TEXT_DIM}; font-size: 8.5pt; }}

QToolButton#SectionHead {{ background: {HEAD}; border: none; border-radius: 4px; font-weight: 600; padding: 5px 6px;
                            text-align: left; }}
QToolButton#SectionHead:hover, QToolButton#SectionHead:focus {{ background: {BORDER}; }}
#ListHead {{ font-weight: 700; }}
#Section, #SectionBody {{ background: transparent; }}

/* Start page */
#StartPage, #StartInner {{ background: {BG}; border: none; }}
#HeroOver {{ color: {NAVY_TEXT}; font-size: 9pt; font-weight: 700; letter-spacing: 1.5px; }}
#HeroName {{ color: {NAVY_TEXT}; font-size: 25pt; font-weight: 700; }}
#HeroFacts {{ color: {NAVY_DIM}; font-size: 10.5pt; }}
QPushButton#HeroButton {{ background: {MINT}; color: {NAVY}; border: none; border-radius: 7px; padding: 11px 20px;
                          font-size: 10.5pt; font-weight: 700; }}
QPushButton#HeroButton:hover, QPushButton#HeroButton:focus {{ background: #B5FAEE; }}
#StartTitle {{ font-size: 14pt; font-weight: 700; color: {TEXT}; }}
#TableHead {{ background: {HEAD}; border-radius: 4px; }}
#TableHead QLabel {{ font-weight: 600; font-size: 9pt; }}
#RecentRow {{ background: transparent; border-bottom: 1px solid {BORDER}; }}
#RecentRow:hover, #RecentRow:focus {{ background: {PANEL}; }}
#RecentName {{ font-weight: 600; font-size: 10pt; }}
QToolButton#RowIcon {{ background: transparent; border: none; border-radius: 5px; padding: 5px; }}
QToolButton#RowIcon:hover, QToolButton#RowIcon:focus {{ background: {HEAD}; }}
QToolButton#RowIcon::menu-indicator {{ image: none; }}

/* Pages of a tab */
#PageTabs {{ background: {PANEL}; border-bottom: 1px solid {BORDER}; }}
QPushButton#PageTab {{ background: transparent; border: none; border-bottom: 2px solid transparent; border-radius: 0;
                       color: {TEXT_DIM}; padding: 7px 12px 5px 12px; font-weight: 500; }}
QPushButton#PageTab:hover {{ color: {TEXT}; }}
QPushButton#PageTab:checked {{ color: {TEXT}; border-bottom-color: {ACCENT}; font-weight: 600; }}
#EmptyTitle {{ font-size: 14pt; font-weight: 700; }}
#ZoomBar {{ background: {PANEL}; border-top: 1px solid {BORDER}; }}
QToolButton#Zoom {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 5px; padding: 4px 7px; }}
QToolButton#Zoom:hover, QToolButton#Zoom:checked {{ border-color: {ACCENT}; background: {PANEL_2}; }}

/* Lists, trees and tables */
QTreeWidget, QListWidget, QTableWidget, QTextEdit, QPlainTextEdit, QTextBrowser {{
    background: {PANEL}; border: none; alternate-background-color: {ALT}; outline: 0; }}
QTreeWidget::item {{ padding: 4px 2px; border: none; }}
QListWidget::item {{ padding: 4px 6px; border: none; border-radius: 5px; }}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: {PANEL_2}; }}
QTreeWidget::item:selected, QListWidget::item:selected, QTableWidget::item:selected {{
    background: {SELECT}; color: {TEXT}; }}
QHeaderView::section {{ background: {HEAD}; color: {TEXT}; border: none; padding: 5px; font-weight: 600; }}
QTabWidget::pane {{ border: none; border-top: 1px solid {BORDER}; }}
QTabBar::tab {{ background: transparent; color: {TEXT_DIM}; padding: 6px 12px; border: none; font-weight: 500; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; font-weight: 600; }}

/* Inputs */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {PANEL}; border: 1px solid {BORDER};
    border-radius: 5px; padding: 5px 8px; selection-background-color: {ACCENT}; selection-color: {ON_ACCENT}; }}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color: {TEXT_DIM}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{ color: {TEXT_DIM}; background: {PANEL_2}; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {BORDER}; selection-background-color: {SELECT};
    selection-color: {TEXT}; }}
QPushButton {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 6px; padding: 7px 14px; font-weight: 500; }}
QPushButton:hover, QPushButton:focus {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: {TEXT_DIM}; background: {PANEL_2}; }}
QPushButton#Primary {{ background: {ACCENT}; color: {ON_ACCENT}; border: none; font-weight: 700; padding: 9px 16px; }}
QPushButton#Primary:hover, QPushButton#Primary:focus {{ background: {HOVER}; }}
QPushButton#Segment {{ border-radius: 0; padding: 5px 0; font-weight: 600; }}
QPushButton#Segment[place="first"] {{ border-top-left-radius: 5px; border-bottom-left-radius: 5px; border-right: none; }}
QPushButton#Segment[place="last"] {{ border-top-right-radius: 5px; border-bottom-right-radius: 5px; border-left: none; }}
QPushButton#Segment:checked {{ background: {SELECT}; border-color: {ACCENT}; }}
QCheckBox::indicator, QTreeView::indicator, QGroupBox::indicator {{ width: 14px; height: 14px;
    border: 1px solid {TEXT_DIM}; border-radius: 3px; background: {PANEL}; }}
QCheckBox::indicator:checked, QTreeView::indicator:checked, QGroupBox::indicator:checked {{ background: {ACCENT};
    border-color: {ACCENT}; image: url({marks['check']}); }}
QCheckBox::indicator:disabled {{ border-color: {BORDER}; background: {BG}; }}
QCheckBox:disabled {{ color: {TEXT_DIM}; }}
QTreeView::indicator:indeterminate {{ background: {ACCENT}; border-color: {ACCENT}; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{ width: 18px;
    border: none; background: transparent; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({marks['up']}); width: 11px; height: 11px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QComboBox::down-arrow {{ image: url({marks['down']}); width: 11px; height: 11px; }}
QComboBox::drop-down {{ width: 22px; border: none; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {ACCENT}; width: 14px; margin: -5px 0; border-radius: 7px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 8px; margin-top: 14px; padding: 10px 8px 8px 8px;
             background: {PANEL}; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {TEXT}; font-weight: 700; }}
QLabel#Dim {{ color: {TEXT_DIM}; }}
QLabel#H1 {{ font-size: 15pt; font-weight: 700; }}
QProgressBar {{ background: {HEAD}; border: none; border-radius: 3px; text-align: center; height: 6px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QStatusBar {{ background: {PANEL}; border-top: 1px solid {BORDER}; }}
QStatusBar QLabel {{ font-size: 9pt; }}
QStatusBar::item {{ border: none; }}
QToolButton#StatusTool {{ background: transparent; border: none; border-radius: 4px; padding: 3px 8px; font-size: 9pt; }}
QToolButton#StatusTool:hover, QToolButton#StatusTool:checked {{ background: {HEAD}; }}
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 28px; margin: 1px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 4px; min-width: 28px; margin: 1px; }}
QScrollBar::handle:hover {{ background: {TEXT_DIM}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QMenu {{ background: {PANEL}; border: 1px solid {BORDER}; padding: 5px; }}
QMenu::item {{ padding: 7px 26px 7px 10px; border-radius: 5px; background: transparent; }}
QMenu::item:selected {{ background: {SELECT}; }}
QMenu::item:disabled {{ color: {TEXT_DIM}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 4px; }}
QMenu::icon {{ padding-left: 8px; }}
QSplitter::handle {{ background: {BORDER}; }}
QSplitter::handle:hover {{ background: {ACCENT}; }}
#Palette {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 10px; }}
#Palette QLineEdit {{ border: none; font-size: 12pt; padding: 10px 6px; background: {PANEL}; }}
#Palette QListWidget::item {{ padding: 8px 10px; border-radius: 6px; }}
"""


def apply(app=None, mode=None):
    if isinstance(app, str) and mode is None:
        mode = app
        app = None
    if mode:
        set_mode(mode)
    from PySide6.QtWidgets import QApplication
    app = app or QApplication.instance()
    from litholog.typeface import use_in_qt
    if app:
        use_in_qt(app)
        app.setStyle('Fusion')
        pal = QPalette()
        for role, col in (
            (QPalette.Window, BG),
            (QPalette.WindowText, TEXT),
            (QPalette.Base, PANEL),
            (QPalette.AlternateBase, ALT),
            (QPalette.Text, TEXT),
            (QPalette.Button, PANEL_2),
            (QPalette.ButtonText, TEXT),
            (QPalette.Highlight, ACCENT),
            (QPalette.HighlightedText, ON_ACCENT),
            (QPalette.ToolTipBase, PANEL_2),
            (QPalette.ToolTipText, TEXT),
            (QPalette.PlaceholderText, TEXT_DIM),
        ):
            pal.setColor(role, QColor(col))
        app.setPalette(pal)
        app.setStyleSheet(qss())


def icon(name=None, color=None, active=None):
    """Material Design icon (via qtawesome), e.g. icon('mdi6.cube-outline')."""
    import qtawesome as qta
    return qta.icon(name, color=color or TEXT, color_active=active or color or TEXT, color_disabled=TEXT_DIM)


def saved_mode() -> str:
    """'look' is the choice made since version 7; the dark default of version 6 is not carried over."""
    from PySide6.QtCore import QSettings
    return str(QSettings('LithoLog', 'Studio').value('look', 'light'))


def save_mode(mode: str = 'light'):
    from PySide6.QtCore import QSettings
    QSettings('LithoLog', 'Studio').setValue('look', mode)
