"""Thème de la fenêtre : couleurs, feuille de style Qt, aperçus des styles d'overlay, icônes du menu."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap

from ..config import STYLE_LABELS


# Démo affichée par le bouton « Aperçu » de chaque overlay
PREVIEW_FOR = {"ingame": "En jeu", "postgame": "Fin de partie", "players": "Joueurs (Tab)", "session": "Freeplay",
               "all": "Galerie"}


# Couleurs des familles de rang, comme --r-* dans web/common.css
RANK_COLORS = {"unranked": "#8a93a8", "bronze": "#c27c45", "silver": "#c9d3de", "gold": "#f2c14e",
               "platinum": "#5fe0d0", "diamond": "#4f8dff", "champion": "#b06bff", "gc": "#ff4d5e", "ssl": "#ffffff"}


RESULT_MARKS = {"W": ("V", "#4ADE80"), "L": ("D", "#F87171"), "A": ("A", "#8E8E9A")}


QSS = """
QWidget { background: #0A0A0F; color: #C9C9D1; font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 13px; }
QLabel { background: transparent; }
QFrame#sidebar { background: #111118; border-right: 1px solid rgba(255,255,255,0.06); }
QFrame#sidebar QWidget { background: transparent; }
QLabel#brand { color: #F4F4F6; font-size: 15px; font-weight: 700; }
QLabel#brandSub { color: #8B7CFF; font-size: 11px; font-weight: 600; }
QLabel#title { color: #F4F4F6; font-size: 22px; font-weight: 600; }
QLabel#metric { color: #F4F4F6; font-size: 30px; font-weight: 700; }
QLabel#metric[tone="up"] { color: #4ADE80; }
QLabel#metric[tone="down"] { color: #F87171; }
QLabel#kicker { color: #8E8E9A; font-size: 11px; font-weight: 600; }
QLabel#warn { color: #FBBF24; }
QLabel#value { color: #F4F4F6; font-weight: 600; min-width: 48px; }
QLabel#h2 { color: #F4F4F6; font-size: 14px; font-weight: 600; }
QLabel#hint { color: #8E8E9A; font-size: 12px; }
QLabel#ok { color: #4ADE80; }
QLabel#err { color: #F87171; }
QLabel#pill { color: #8E8E9A; background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.08);
              border-radius: 10px; padding: 4px 10px; font-size: 12px; }
QLabel#pill[tone="ok"] { color: #4ADE80; background: rgba(74,222,128,0.08); border-color: rgba(74,222,128,0.25); }
QFrame#card { background: #121219; border: 1px solid rgba(255,255,255,0.07); border-radius: 12px; }
QFrame#hero { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1A1630, stop:1 #121219);
              border: 1px solid rgba(139,124,255,0.25); border-radius: 14px; }
QLabel#heroMmr { color: #F4F4F6; font-size: 40px; font-weight: 700; }
QLabel#heroRank { color: #F4F4F6; font-size: 16px; font-weight: 600; }
QLabel#matchRow { color: #C9C9D1; padding: 5px 0; border-bottom: 1px solid rgba(255,255,255,0.05); }
QPushButton#quick { text-align: left; padding: 9px 14px; }
QPushButton#quick:checked { background: rgba(139,124,255,0.18); border-color: #8B7CFF; color: #E4DEFF; }
QFrame#sep { background: rgba(255,255,255,0.07); border: none; max-height: 1px; min-height: 1px; }
QTabWidget::pane { border: none; }
QTabBar::tab { background: transparent; color: #8E8E9A; padding: 8px 14px; margin-right: 4px; border-radius: 8px;
               border: 1px solid transparent; }
QTabBar::tab:hover { color: #F4F4F6; background: rgba(255,255,255,0.05); }
QTabBar::tab:selected { background: rgba(139,124,255,0.16); color: #E4DEFF; border-color: rgba(139,124,255,0.35); }
QListWidget#nav { background: transparent; border: none; outline: none; }
QListWidget#nav::item { color: #A0A0AE; padding: 9px 10px; border-radius: 8px; margin: 1px 0;
                        border-left: 3px solid transparent; }
QListWidget#nav::item:hover { background: rgba(255,255,255,0.05); color: #F4F4F6; }
QListWidget#nav::item:selected { background: rgba(139,124,255,0.14); color: #F4F4F6; border-left-color: #8B7CFF; }
QFrame#sidebar QPushButton#sideAction { background: rgba(139,124,255,0.12); color: #E4DEFF; text-align: left;
                                        border: 1px solid rgba(139,124,255,0.30); border-radius: 8px;
                                        padding: 8px 10px; }
QFrame#sidebar QPushButton#sideAction:hover { background: rgba(139,124,255,0.22); border-color: #8B7CFF; }
QPushButton { background: rgba(255,255,255,0.07); color: #F4F4F6; border: 1px solid rgba(255,255,255,0.12);
              border-radius: 8px; padding: 7px 14px; }
QPushButton:hover { background: rgba(255,255,255,0.12); border-color: rgba(255,255,255,0.2); }
QPushButton:pressed { background: rgba(255,255,255,0.18); }
QPushButton:disabled { background: transparent; color: #55555F; border-color: rgba(255,255,255,0.07); }
QPushButton#primary { background: #8B7CFF; color: #0B0B12; border: none; font-weight: 600; padding: 8px 20px; }
QPushButton#primary:hover { background: #A194FF; }
QPushButton#primary:disabled { background: #1C1C24; color: #55555F; }
QPushButton[capturing="true"] { background: rgba(139,124,255,0.25); border-color: #8B7CFF; }
QPushButton#styleTile { background: #15151D; border: 2px solid rgba(255,255,255,0.06); border-radius: 12px;
                        padding: 0; }
QPushButton#styleTile:hover { border-color: rgba(255,255,255,0.18); }
QPushButton#styleTile:checked { background: rgba(139,124,255,0.10); border-color: #8B7CFF; }
QPushButton#styleTile QWidget { background: transparent; }
QPushButton#styleTile QFrame#stage { border-radius: 8px;
               background: qradialgradient(cx:0.5, cy:0.6, radius:0.9, fx:0.5, fy:0.6,
               stop:0 #2A5A3A, stop:0.55 #15331F, stop:1 #0B1410); }
QLabel#tileName { color: #F4F4F6; font-weight: 600; }
QPushButton#styleTile:checked QLabel#tileName { color: #E4DEFF; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: #0D0D13; color: #F4F4F6;
              border: 1px solid rgba(255,255,255,0.12); border-radius: 7px; padding: 5px 8px; min-height: 18px; }
QLineEdit:hover, QSpinBox:hover, QComboBox:hover { border-color: rgba(255,255,255,0.22); }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: #8B7CFF; }
QWidget#plain { background: transparent; }
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled, QCheckBox:disabled, QLabel:disabled { color: #55555F; }
QSlider { background: transparent; min-height: 22px; }
QSlider::groove:horizontal { height: 4px; background: rgba(255,255,255,0.10); border-radius: 2px; }
QSlider::sub-page:horizontal { background: #8B7CFF; border-radius: 2px; }
QSlider::sub-page:horizontal:disabled { background: #3A3A44; }
QSlider::handle:horizontal { background: #F4F4F6; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }
QPushButton#anchor { padding: 0; min-width: 30px; max-width: 30px; min-height: 20px; max-height: 20px;
                     border-radius: 4px; background: rgba(255,255,255,0.05); }
QPushButton#anchor:checked { background: #8B7CFF; border-color: #8B7CFF; }
QPushButton#anchor:checked:disabled { background: #3A3A44; border-color: #3A3A44; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox::down-arrow { image: url(__CHEVRON__); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: #16161E; color: #F4F4F6; border: 1px solid rgba(255,255,255,0.1);
                              selection-background-color: rgba(139,124,255,0.25); outline: none; }
QCheckBox { background: transparent; spacing: 8px; color: #F4F4F6; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px; border: 1px solid rgba(255,255,255,0.3);
                       background: rgba(255,255,255,0.05); }
QCheckBox::indicator:hover { border-color: #8B7CFF; }
QCheckBox::indicator:checked { background: #8B7CFF; border-color: #8B7CFF; image: url(__CHECK__); }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button { width: 0; border: none; }
QToolTip { background: #1C1C24; color: #F4F4F6; border: 1px solid rgba(255,255,255,0.12); padding: 4px 6px; }
QScrollArea { border: none; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,0.12); border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: rgba(255,255,255,0.22); }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
"""


# Miniature de chaque style dans le sélecteur : (habillage, couleur du texte secondaire, sur deux lignes)
_SW_DARK = "background: rgba(12,16,28,0.88); border: 1px solid rgba(255,255,255,0.12); color: #EEF2FF;"


_SW_NEON = "background: rgba(4,6,16,0.88); border: 1px solid #B06BFF; color: #FFFFFF;"


_SW_LIGHT = "background: #F7F9FD; border: 1px solid #FFFFFF; color: #121624;"


_SW_ESPORT = "border: none; border-radius: 0; font-style: italic; "


_SW_ESPORT_BG = "background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #080C1E, stop:1 #182454); "


STYLE_SWATCH = {
    "compact": (_SW_DARK + "border-radius: 6px;", "#94A0BF", False),
    "minimal": ("background: transparent; border: none; color: #FFFFFF;", "#DFE5F5", False),
    "card": (_SW_DARK + "border-radius: 9px;", "#94A0BF", True),
    "esport": (_SW_ESPORT_BG + _SW_ESPORT + "border-left: 4px solid #B06BFF; color: #EEF2FF;", "#AEB8D6", False),
    "neon": (_SW_NEON + "border-radius: 6px;", "#C9B6FF", False),
    "light": (_SW_LIGHT + "border-radius: 6px;", "#4B5468", False),
    "outline": ("background: rgba(0,0,0,0.16); border: 1px solid rgba(255,255,255,0.7); border-radius: 6px; "
                "color: #FFFFFF;", "#DFE5F5", False),
    "arcade": ("background: #0B0B1A; border: 2px solid #B06BFF; border-radius: 0; color: #FFE066; "
               "font-family: Consolas;", "#C9C9D1", False),
    "icon": (_SW_DARK + "border-radius: 6px;", "", False),
    "card-neon": (_SW_NEON + "border-radius: 9px;", "#C9B6FF", True),
    "card-light": (_SW_LIGHT + "border-radius: 9px;", "#4B5468", True),
    "rank": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4A2A80, stop:1 #241640); "
             "border: 1px solid #A57BFF; border-radius: 6px; color: #F4ECFF;", "#D2BDFF", False),
    "team": ("background: rgba(8,11,20,0.92); border: none; border-left: 4px solid #3B8BFF; border-radius: 0; "
             "color: #EEF2FF;", "#9DB6E0", False),
    "stream": ("background: transparent; border: none; color: #FFFFFF;", "#FFFFFF", False),
    "ticker": ("background: #000000; border: none; border-top: 2px solid #B06BFF; border-radius: 2px; color: #FFFFFF;",
               "#A8A8A8", False),
    "contrast": ("background: #000000; border: 2px solid #FFFFFF; border-radius: 6px; color: #FFFFFF;",
                 "#FFE14D", False),
    "pills": ("background: rgba(10,13,24,0.92); border: 1px solid rgba(255,255,255,0.12); border-radius: 14px; "
              "color: #EEF2FF;", "#94A0BF", False),
    "esport-team": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #163B7A, stop:0.7 #080C1E); "
                    + _SW_ESPORT
                    + "border-left: 4px solid #3B8BFF; color: #EEF2FF;", "#9DB6E0", False),
    "esport-rank": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6A3AB8, stop:1 #2C1856); " + _SW_ESPORT
                    + "border-left: 4px solid #FFFFFF; color: #FFFFFF;", "#E2D4FF", False),
    "esport-light": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FFFFFF, stop:1 #DDE3F0); "
                     + _SW_ESPORT
                     + "border-left: 4px solid #B06BFF; color: #121624;", "#4B5468", False),
    "esport-duo": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6A3AB8, stop:0.46 #6A3AB8, "
                   "stop:0.47 #080C1E, stop:1 #182454); " + _SW_ESPORT
                   + "border-left: 4px solid #B06BFF; color: #FFFFFF;",
                   "#AEB8D6", False),
    "card-esport": (_SW_ESPORT_BG + _SW_ESPORT + "border-left: 4px solid #B06BFF; color: #EEF2FF;", "#AEB8D6", True),
    "esport-neon": ("background: rgba(4,6,16,0.9); " + _SW_ESPORT + "border-top: 1px solid #B06BFF; "
                    "border-bottom: 1px solid #B06BFF; border-left: 4px solid #B06BFF; color: #FFFFFF;",
                    "#C9B6FF", False),
    "esport-gold": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0B0B0F, stop:1 #1F1C14); " + _SW_ESPORT
                    + "border-left: 4px solid #E8B931; color: #F5C542;", "#CBB67A", False),
    "esport-carbon": ("background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2A2E38, stop:1 #0C0E13); "
                      + _SW_ESPORT
                      + "border-left: 4px solid #B06BFF; color: #EEF2FF;", "#AEB8D6", False),
    "esport-speed": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #080C1E, stop:0.6 #080C1E, "
                     "stop:1 #3A2466); " + _SW_ESPORT + "border-left: 4px dashed #B06BFF; color: #EEF2FF;",
                     "#AEB8D6", False),
    "esport-synth": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2B0B4A, stop:0.55 #6A1B6E, "
                     "stop:1 #C2410C); " + _SW_ESPORT + "border-left: 4px solid #FFD319; color: #FFFFFF;",
                     "#F5C9FF", False),
    "esport-outline": ("background: rgba(0,0,0,0.16); " + _SW_ESPORT + "border-top: 1px solid rgba(255,255,255,0.7); "
                       "border-bottom: 1px solid rgba(255,255,255,0.7); border-left: 4px solid #B06BFF; "
                       "color: #EEF2FF;",
                       "#C9D0E4", False),
}


for _studio_style, _studio_radius, _studio_two_lines in (
        ("studio-banner", 8, False), ("studio-horizontal", 14, True),
        ("studio-vertical", 14, True), ("studio-tower", 16, True)):
    STYLE_SWATCH[_studio_style] = (
        f"background: #10141D; border: 1px solid #303B4D; border-radius: {_studio_radius}px; "
        "border-left: 4px solid #B06BFF; color: #FFFFFF;", "#AAB7CA", _studio_two_lines)


def style_parts(st: str) -> tuple[str, str]:
    """« Compact (une ligne, fond discret) » -> (« Compact », « Une ligne, fond discret »)."""
    name, _, desc = STYLE_LABELS[st].partition(" (")
    desc = desc.rstrip(")")
    return name, desc[:1].upper() + desc[1:]


# Icônes de la navigation (police d'icônes de Windows : Segoe Fluent Icons, ou MDL2 sous Windows 10)
NAV_GLYPHS = ("", "", "", "", "")  # accueil, affichage, raccourcis, rangs, avancé


def glyph_icon(glyph: str) -> QIcon:
    icon = QIcon()
    for mode, color in ((QIcon.Normal, "#8E8E9A"), (QIcon.Selected, "#B4A9FF")):
        pm = QPixmap(40, 40)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        font = QFont()
        font.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
        font.setPixelSize(26)
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(pm.rect(), Qt.AlignCenter, glyph)
        p.end()
        icon.addPixmap(pm, mode)
    return icon
