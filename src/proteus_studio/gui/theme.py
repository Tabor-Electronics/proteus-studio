"""Tabor Electronics look and feel for Proteus Studio.

Colours and font follow taborelec.com. Change them here and every tab follows.
"""
from __future__ import annotations

from importlib import resources

from PySide6.QtGui import QFont, QIcon, QPixmap

# --- Tabor brand palette (taborelec.com) -----------------------------------------
BLUE = "#0072A1"        # primary: headers, TX accents, buttons
GREEN = "#92BF21"       # accent: RX, Run, highlights
NAVY = "#053A57"        # dark text and plot frames
NAVY_DEEP = "#01284F"   # plot background
GREY_BG = "#F6F6F6"
GREY_LINE = "#DAE6EB"
TEXT = "#363636"

# --- plot colours -----------------------------------------------------------------
PLOT_BG = "#0A1A2B"
PLOT_FG = "#C9D6DE"
TRACE = GREEN           # time trace
SPECTRUM = "#3BA9D9"    # FFT (light Tabor blue)
CURSOR_X = "#F5A623"    # vertical cursors (samples)
CURSOR_Y = "#E05FD0"    # horizontal cursors (ADC codes)
TRIGGER = "#FF6B35"

FONT_FAMILIES = ["Manrope", "Segoe UI", "Arial"]   # first one installed wins

STYLE = f"""
QWidget {{ color: {TEXT}; }}
QMainWindow, QWidget#root {{ background: {GREY_BG}; }}

QWidget#header {{ background: white; border-bottom: 3px solid {GREEN}; }}
QLabel#appTitle {{ color: {NAVY}; font-size: 18px; font-weight: 600; }}
QLabel#appSubtitle {{ color: {BLUE}; font-size: 11px; }}
QLabel#connStatus {{ color: {NAVY}; }}

QTabWidget::pane {{ border: 1px solid {GREY_LINE}; background: white; top: -1px; }}
QTabBar::tab {{
    background: {GREY_BG}; border: 1px solid {GREY_LINE}; border-bottom: none;
    padding: 6px 16px; margin-right: 2px; font-weight: 600;
    border-top-left-radius: 4px; border-top-right-radius: 4px;
}}
QTabBar::tab:selected {{ background: white; border-top: 3px solid {BLUE}; }}
QTabBar::tab:hover:!selected {{ background: {GREY_LINE}; }}

QPushButton {{
    background: {BLUE}; color: white; border: none; border-radius: 4px;
    padding: 6px 14px; font-weight: 600;
}}
QPushButton:hover {{ background: #0A86BA; }}
QPushButton:pressed {{ background: {NAVY}; }}
QPushButton:disabled {{ background: #9DB8C6; }}
QPushButton[role="run"] {{ background: {GREEN}; }}
QPushButton[role="run"]:hover {{ background: #A3D12B; }}
QPushButton[role="secondary"] {{ background: white; color: {BLUE}; border: 1px solid {BLUE}; }}
QPushButton[role="secondary"]:hover {{ background: #EAF4F8; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit {{
    background: white; border: 1px solid #C5D3DA; border-radius: 3px; padding: 3px 5px;
    selection-background-color: {BLUE};
}}
QSpinBox, QDoubleSpinBox {{ padding-right: 18px; min-width: 120px; }}
QComboBox {{ padding-right: 20px; min-width: 120px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    width: 16px; border: none; border-left: 1px solid {GREY_LINE}; background: #F1F6F8;
}}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: {GREY_LINE}; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url(ARROW_UP); width: 10px; height: 6px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QComboBox::down-arrow {{
    image: url(ARROW_DOWN); width: 10px; height: 6px;
}}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{ background: white; selection-background-color: {BLUE};
    selection-color: white; border: 1px solid {GREY_LINE}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border: 1px solid {BLUE}; }}
QCheckBox::indicator:checked {{ background: {GREEN}; border: 1px solid {GREEN}; border-radius: 2px; }}
QCheckBox::indicator:unchecked {{ background: white; border: 1px solid #9DB8C6; border-radius: 2px; }}
QCheckBox::indicator {{ width: 13px; height: 13px; }}

QLabel#sectionTitle {{ color: {NAVY}; font-weight: 700; padding-top: 6px; }}
QLabel#readout {{
    font-family: Consolas, "Courier New", monospace; background: {NAVY_DEEP}; color: #E8F1F5;
    border-radius: 4px; padding: 6px;
}}
"""


def _asset(name: str) -> QPixmap:
    data = resources.files(__package__).joinpath("assets", name).read_bytes()
    pm = QPixmap()
    pm.loadFromData(data)
    return pm


def _asset_path(name: str) -> str:
    """Filesystem path of an asset, with forward slashes as Qt style sheets expect."""
    return str(resources.files(__package__).joinpath("assets", name)).replace("\\", "/")


def logo(height: int = 36) -> QPixmap:
    from PySide6.QtCore import Qt

    return _asset("tabor_logo.png").scaledToHeight(height, Qt.SmoothTransformation)


def icon() -> QIcon:
    """Window icon: the 'TE' emblem on the left of the Tabor logo."""
    pm = _asset("tabor_logo.png")
    return QIcon(pm.copy(0, 0, pm.height(), pm.height()))


def apply(app) -> None:
    """Apply the Tabor theme to a QApplication (call before creating windows)."""
    import pyqtgraph as pg

    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPointSize(9)
    app.setFont(font)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE.replace("ARROW_UP", _asset_path("arrow_up.png"))
                      .replace("ARROW_DOWN", _asset_path("arrow_down.png")))
    app.setWindowIcon(icon())
    pg.setConfigOptions(background=PLOT_BG, foreground=PLOT_FG, antialias=False)


def scrolling(widget, width: int):
    """Wrap a settings column so it scrolls when the window is shorter than it."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFrame, QScrollArea

    area = QScrollArea()
    area.setWidget(widget)
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setFixedWidth(width + 14)          # room for the vertical scroll bar
    area.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: white; }")
    widget.setFixedWidth(width)
    return area
