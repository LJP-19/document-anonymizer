"""Visual design tokens and the application stylesheet.

Kept in one place so the whole app shares a single type scale, spacing rhythm
and palette rather than accumulating ad-hoc widget styling.
"""

from __future__ import annotations

# Two palettes (0.45.0: light/dark toggle). The names below are MODULE GLOBALS that
# every widget reads at the moment it paints or styles itself; set_mode() rewrites
# them and rebuilds STYLESHEET, so a switch only needs a restyle, not a restart.
# Either way the red replacement text and the amber review highlights stay the
# only saturated colour in the window.
PALETTES = {
    "dark": {
        "BG": "#12141a", "SURFACE": "#191c24", "SURFACE_2": "#20242e", "SURFACE_3": "#272c38",
        "BORDER": "#2e3441", "TEXT": "#e7eaf0", "TEXT_DIM": "#98a0b0", "TEXT_FAINT": "#6b7385",
        "ACCENT": "#5b8cff", "ACCENT_HOVER": "#6f9bff", "ON_ACCENT": "#0b0e14",
        "DANGER": "#ff5c5c", "WARN": "#f0b23c", "OK": "#3ecf8e", "CANVAS": "#0c0e13",
    },
    "light": {
        "BG": "#f4f5f8", "SURFACE": "#ffffff", "SURFACE_2": "#f2f4f7", "SURFACE_3": "#e8ebf1",
        "BORDER": "#d8dde6", "TEXT": "#161a22", "TEXT_DIM": "#4c5566", "TEXT_FAINT": "#7b8494",
        "ACCENT": "#3a6df0", "ACCENT_HOVER": "#2c5ddc", "ON_ACCENT": "#ffffff",
        "DANGER": "#d93636", "WARN": "#b8780a", "OK": "#14915a", "CANVAS": "#dfe3ea",
    },
}
_TYPE_COLORS = {
    "dark": {
        "PERSON": "#7aa2ff", "SSN": "#ff7a7a", "EIN": "#ff9f7a", "ITIN": "#ff9f7a",
        "EMAIL": "#7ad4ff", "PHONE": "#7ad4ff", "ADDRESS": "#9ee37d", "STREET": "#9ee37d",
        "CITY_STATE": "#9ee37d", "POSTAL_CODE": "#9ee37d", "BANK_ACCOUNT": "#ffc46b",
        "ROUTING_NUMBER": "#ffc46b", "CARD_NUMBER": "#ffc46b", "UNCLASSIFIED_GROUP_VALUE": "#b39ddb",
        "_default": "#9aa4b8",
    },
    "light": {
        "PERSON": "#2f5fd6", "SSN": "#c93434", "EIN": "#c4561f", "ITIN": "#c4561f",
        "EMAIL": "#0f7fb0", "PHONE": "#0f7fb0", "ADDRESS": "#3d8a1f", "STREET": "#3d8a1f",
        "CITY_STATE": "#3d8a1f", "POSTAL_CODE": "#3d8a1f", "BANK_ACCOUNT": "#a86a00",
        "ROUTING_NUMBER": "#a86a00", "CARD_NUMBER": "#a86a00", "UNCLASSIFIED_GROUP_VALUE": "#7552b8",
        "_default": "#5a6478",
    },
}

MODE = "dark"
BG = SURFACE = SURFACE_2 = SURFACE_3 = BORDER = TEXT = TEXT_DIM = TEXT_FAINT = ""
ACCENT = ACCENT_HOVER = ON_ACCENT = DANGER = WARN = OK = CANVAS = ""

# Detection highlight colours drawn over the page render (the page itself is
# always white paper, so these are the same in both modes).
HL_REDACT = (255, 92, 92, 58)
HL_REDACT_EDGE = (255, 92, 92, 200)
HL_REVIEW = (240, 178, 60, 58)
HL_REVIEW_EDGE = (240, 178, 60, 200)
HL_KEEP = (110, 120, 140, 40)
HL_KEEP_EDGE = (130, 140, 160, 150)
HL_FOCUS_EDGE = (91, 140, 255, 255)

TYPE_COLORS: dict = {}
DEFAULT_TYPE_COLOR = ""



def type_color(name: str) -> str:
    return TYPE_COLORS.get(name, DEFAULT_TYPE_COLOR)


def rgba(hex_color: str, alpha: float) -> str:
    """Qt stylesheets do not honour 8-digit hex alpha; they need rgba()."""
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def build_stylesheet() -> str:
    WARN_BG = rgba(WARN, 0.12)
    WARN_BORDER = rgba(WARN, 0.45)
    sheet = f"""
QWidget {{
    background: {BG};
    color: {TEXT};
    font-family: "Inter", "Segoe UI", "SF Pro Text", "Helvetica Neue", sans-serif;
    font-size: 13px;
}}

/* Labels must not paint the window background over their card. */
QLabel {{ background: transparent; }}

#Header {{
    background: {SURFACE};
    border-bottom: 1px solid {BORDER};
}}
#DocTitle    {{ font-size: 15px; font-weight: 600; }}
#DocSubtitle {{ font-size: 12px; color: {TEXT_FAINT}; }}

#StatusPill {{
    background: {SURFACE_3};
    color: {TEXT_DIM};
    border: 1px solid {BORDER};
    border-radius: 11px;
    padding: 3px 12px;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.4px;
}}

QPushButton {{
    background: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 14px;
    color: {TEXT};
}}
QPushButton:hover  {{ background: {SURFACE_3}; border-color: {TEXT_FAINT}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: {TEXT_FAINT}; background: {SURFACE}; }}

QPushButton#Primary {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
    color: {ON_ACCENT};
    font-weight: 600;
}}
QPushButton#Primary:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#Primary:pressed {{ background: {ACCENT}; padding-top: 8px; padding-bottom: 6px; }}
QPushButton#Primary:disabled {{ background: {SURFACE_2}; border-color: {BORDER}; color: {TEXT_FAINT}; }}

QPushButton#Ghost {{
    background: transparent;
    border: 1px solid transparent;
    color: {TEXT_DIM};
    padding: 5px 10px;
}}
QPushButton#Ghost:hover {{ background: {SURFACE_2}; color: {TEXT}; }}

QPushButton#Warning {{
    background: {WARN_BG};
    border: 1px solid {WARN_BORDER};
    color: {WARN};
    text-align: left;
    font-weight: 600;
}}
QPushButton#Warning:hover {{ border-color: {WARN}; }}

QCheckBox, QRadioButton {{ spacing: 7px; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 15px; height: 15px;
    border: 1px solid {TEXT_FAINT};
    background: {SURFACE_2};
}}
QCheckBox::indicator {{ border-radius: 3px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background: {ACCENT}; border-color: {ACCENT};
}}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
    background: {SURFACE}; border-color: {BORDER};
}}
QCheckBox:disabled, QRadioButton:disabled {{ color: {TEXT_FAINT}; }}
QGroupBox {{
    border: 1px solid {BORDER}; border-radius: 8px;
    margin-top: 14px;
    font-weight: 600;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; }}

#Sidebar {{ background: {SURFACE}; border-right: 1px solid {BORDER}; }}

QLineEdit {{
    background: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus {{ border-color: {ACCENT}; }}

QPushButton#Chip {{
    background: transparent;
    border: 1px solid {BORDER};
    border-radius: 13px;
    padding: 4px 9px;
    color: {TEXT_DIM};
    font-size: 12px;
    /* Constant weight: switching to bold on :checked resizes the button and
       clips its own label. */
    font-weight: 600;
}}
QPushButton#Chip:hover {{ color: {TEXT}; border-color: {TEXT_FAINT}; }}
QPushButton#Chip:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
    color: {ON_ACCENT};
}}

#Card {{
    background: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 11px;
}}
#Card:hover {{ border-color: {TEXT_DIM}; background: {SURFACE_3}; }}
#Card[selected="true"] {{ border-color: {ACCENT}; background: {SURFACE_3}; }}
#CardValue {{ font-size: 13px; font-weight: 600; }}
#CardMeta  {{ font-size: 11px; color: {TEXT_FAINT}; }}
#CardReason {{ font-size: 11px; color: {WARN}; }}

#TypeBadge {{
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.4px;
    padding: 2px 7px;
    border-radius: 4px;
}}

#SectionLabel {{
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.8px;
    color: {TEXT_FAINT};
}}

#Toolbar {{ background: {SURFACE}; border-bottom: 1px solid {BORDER}; }}
#Canvas  {{ background: {CANVAS}; }}

QScrollArea {{ border: none; }}
QScrollBar:vertical   {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {SURFACE_3}; border-radius: 5px; min-height: 30px; min-width: 30px; }}
QScrollBar::handle:hover {{ background: {BORDER}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: none; border: none; height: 0; width: 0;
}}

#Footer {{ background: {SURFACE}; border-top: 1px solid {BORDER}; color: {TEXT_DIM}; }}
#EmptyState {{ color: {TEXT_FAINT}; font-size: 13px; }}

QSpinBox {{
    background: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 4px 6px;
}}
QSlider::groove:horizontal {{ height: 3px; background: {BORDER}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {TEXT_DIM}; width: 13px; height: 13px;
    margin: -5px 0; border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{ background: {ACCENT}; }}

QToolTip {{
    background: {SURFACE_3};
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 5px 8px;
    border-radius: 6px;
}}
"""

    sheet += f"""
QPushButton#ThemeToggle {{
    background: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 18px;
    padding: 0;
    font-size: 17px;
    color: {TEXT_DIM};
}}
QPushButton#ThemeToggle:hover {{ border-color: {ACCENT}; color: {ACCENT}; background: {SURFACE_3}; }}
QTextBrowser#ChatTranscript {{ background: transparent; border: none; padding: 0; }}
QPushButton#ChatHeader {{
    text-align: left;
    font-weight: 600;
    padding: 8px 12px;
    background: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QPushButton#ChatHeader:hover {{ border-color: {ACCENT}; background: {SURFACE_3}; }}
QPushButton:focus, QLineEdit:focus {{ outline: none; }}
"""
    sheet += f"""
QSplitter::handle {{ background: {BORDER}; }}
QSplitter::handle:hover {{ background: {ACCENT}; }}
QProgressBar {{ background: {SURFACE_2}; border: none; border-radius: 4px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
"""

    sheet += f"""
QTabBar::tab {{
    background: {SURFACE};
    color: {TEXT_DIM};
    border: 1px solid {BORDER};
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    padding: 7px 14px;
    margin-right: 2px;
}}
QTabBar::tab:selected {{ background: {SURFACE_2}; color: {TEXT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabWidget::pane {{ border: none; background: {BG}; }}
QTableWidget {{
    background: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 8px;
    gridline-color: {BORDER};
}}
QHeaderView::section {{
    background: {SURFACE_3};
    color: {TEXT_DIM};
    border: none;
    padding: 6px 8px;
    font-weight: 600;
}}
QTableWidget::item:selected {{ background: {ACCENT}; color: {ON_ACCENT}; }}
"""
    return sheet


STYLESHEET = ""


def set_mode(mode: str) -> None:
    """Switch every colour token to `mode` ("dark" or "light") and rebuild STYLESHEET."""
    global MODE, TYPE_COLORS, DEFAULT_TYPE_COLOR, STYLESHEET, WARN_BG, WARN_BORDER
    mode = mode if mode in PALETTES else "dark"
    MODE = mode
    globals().update(PALETTES[mode])
    colours = dict(_TYPE_COLORS[mode])
    DEFAULT_TYPE_COLOR = colours.pop("_default")
    TYPE_COLORS = colours
    WARN_BG = rgba(WARN, 0.12)
    WARN_BORDER = rgba(WARN, 0.45)
    STYLESHEET = build_stylesheet()


def system_mode() -> str:
    """The operating system's light/dark preference, when Qt can tell (6.5+)."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication

        scheme = QGuiApplication.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Light:
            return "light"
    except Exception:  # noqa: BLE001 - older Qt, no app yet: keep the dark default
        pass
    return "dark"


def preferred_mode() -> str:
    """The saved choice, or the system's when none was made."""
    try:
        from .. import settings

        saved = settings.get("theme")
    except Exception:  # noqa: BLE001
        saved = None
    return saved if saved in PALETTES else system_mode()


WARN_BG = WARN_BORDER = ""
set_mode("dark")
