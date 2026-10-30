"""Fenêtre principale de l'app (séparée des overlays) : accueil en direct (rang, session, dernières parties,
actions rapides), puis les réglages : overlays, positions, touches clavier / manette, serveur MMR, options
générales. Les réglages s'appliquent à l'enregistrement ; les actions de l'accueil, tout de suite."""

from __future__ import annotations

import copy
import threading
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEvent, QSize, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter, QPixmap,
                           QShortcut)
from PySide6.QtWidgets import (
    QApplication, QBoxLayout, QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLayout, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSlider,
    QSpinBox, QStackedWidget, QVBoxLayout, QWidget, QTabWidget,
)

from . import APP_NAME, __version__
from . import config as config_mod
from .config import ACTION_LABELS, ANCHOR_LABELS, ANCHORS, OVERLAY_LABELS, STYLE_LABELS, STYLES
from .gamepad import binding_label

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
                                        border: 1px solid rgba(139,124,255,0.30); border-radius: 8px; padding: 8px 10px; }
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
QPushButton#styleTile { background: #15151D; border: 2px solid rgba(255,255,255,0.06); border-radius: 12px; padding: 0; }
QPushButton#styleTile:hover { border-color: rgba(255,255,255,0.18); }
QPushButton#styleTile:checked { background: rgba(139,124,255,0.10); border-color: #8B7CFF; }
QPushButton#styleTile QWidget { background: transparent; }
QPushButton#styleTile QFrame#stage { border-radius: 8px; background: qradialgradient(cx:0.5, cy:0.6, radius:0.9, fx:0.5, fy:0.6,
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


def card(*rows: QWidget | QHBoxLayout) -> QFrame:
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(10)
    for r in rows:
        if isinstance(r, QWidget):
            lay.addWidget(r)
        else:
            lay.addLayout(r)
    return f


def label(text: str, obj: str = "") -> QLabel:
    lb = QLabel(text)
    lb.setWordWrap(True)
    if obj:
        lb.setObjectName(obj)
    return lb


def scroll_page(*widgets: QWidget) -> QScrollArea:
    inner = QWidget()
    lay = QVBoxLayout(inner)
    lay.setContentsMargins(4, 4, 12, 4)
    lay.setSpacing(12)
    for w in widgets:
        lay.addWidget(w)
    lay.addStretch(1)
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sa.setWidget(inner)
    return sa


def set_tone(widget: QLabel, kind: str) -> None:
    """Change la couleur d'un libellé (« hint », « ok », « warn », « err »)."""
    widget.setObjectName(kind)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def slider_row(slider: QSlider, unit: str) -> QHBoxLayout:
    """Curseur suivi de sa valeur, mise à jour en direct."""
    value = label("", "value")
    slider.valueChanged.connect(lambda v: value.setText(f"{v} {unit}"))
    value.setText(f"{slider.value()} {unit}")
    row = QHBoxLayout()
    row.addWidget(slider, 1)
    row.addWidget(value)
    return row


class ResponsiveGrid(QWidget):
    """Cases d'au moins `min_width` px : autant de colonnes que la largeur en permet, parmi `columns`.
    Sa largeur minimale reste celle d'une colonne : la fenêtre peut toujours rétrécir, et la grille
    perd alors des colonnes."""

    def __init__(self, widgets, min_width: int, columns=tuple(range(1, 9)), spacing: int = 10):
        super().__init__()
        self.setObjectName("plain")
        self.widgets, self.min_width, self.allowed = list(widgets), min_width, columns
        self.columns = 0
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(spacing)
        self.grid.setSizeConstraint(QLayout.SetNoConstraint)
        self._arrange(1)

    def _arrange(self, fit: int) -> None:
        columns = max([c for c in self.allowed if c <= max(1, fit)] or [1])
        columns = min(columns, len(self.widgets)) or 1
        if columns == self.columns:
            return
        for w in self.widgets:
            self.grid.removeWidget(w)
        for i, w in enumerate(self.widgets):
            self.grid.addWidget(w, i // columns, i % columns)
        for c in range(max(columns, self.columns)):
            self.grid.setColumnStretch(c, 1 if c < columns else 0)
        self.columns = columns
        self.updateGeometry()

    def _cell(self) -> int:
        # Jamais moins large que la plus large des cases (grosse police système)
        return max(self.min_width, *(w.minimumSizeHint().width() for w in self.widgets))

    def minimumSizeHint(self) -> QSize:
        return QSize(self._cell(), self.grid.minimumSize().height())

    def resizeEvent(self, e) -> None:
        sp = self.grid.horizontalSpacing()
        self._arrange((e.size().width() + sp) // (self._cell() + sp))
        super().resizeEvent(e)


class ResponsiveRow(QWidget):
    """Blocs côte à côte à partir de `breakpoint` px de large, l'un sous l'autre en dessous.
    `side_width` fixe la largeur du dernier bloc quand ils sont côte à côte. Les rangées de `peers`
    (onglets d'une même page) basculent ensemble : un onglet caché ne reçoit pas de redimensionnement,
    et sa hauteur d'une autre largeur laisserait un vide sous l'onglet affiché. Comme pour la grille,
    la largeur minimale est celle des blocs empilés, pour que la fenêtre puisse toujours rétrécir."""

    def __init__(self, breakpoint: int, *items: tuple[QWidget, int], side_width: int | None = None,
                 peers: list | None = None):
        super().__init__()
        self.setObjectName("plain")
        self.breakpoint, self.side_width = breakpoint, side_width
        self.peers = peers if peers is not None else []
        self.peers.append(self)
        self.box = QBoxLayout(QBoxLayout.TopToBottom, self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(12)
        self.box.setSizeConstraint(QLayout.SetNoConstraint)
        for w, stretch in items:
            self.box.addWidget(w, stretch, Qt.AlignTop)
        self.side = items[-1][0]
        self.items = [w for w, _stretch in items]

    def minimumSizeHint(self) -> QSize:
        return QSize(max(w.minimumSizeHint().width() for w in self.items), self.box.minimumSize().height())

    def _set_wide(self, wide: bool) -> None:
        direction = QBoxLayout.LeftToRight if wide else QBoxLayout.TopToBottom
        if self.box.direction() != direction:
            self.box.setDirection(direction)
            if self.side_width:
                self.side.setMinimumWidth(self.side_width if wide else 0)
                self.side.setMaximumWidth(self.side_width if wide else 16777215)
            # Caché, le layout ne se réactive pas tout seul : sans ça, les parents garderaient l'ancienne taille
            self.updateGeometry()

    def resizeEvent(self, e) -> None:
        wide = e.size().width() >= self.breakpoint
        for row in self.peers if self.isVisible() else [self]:
            row._set_wide(wide)
        super().resizeEvent(e)


class AnchorPicker(QWidget):
    """Grille 3 × 3 qui figure l'écran : un clic choisit le coin ou le bord où poser l'overlay.
    Même interface qu'une liste déroulante (currentIndex, currentData, currentIndexChanged)."""

    currentIndexChanged = Signal(int)

    def __init__(self):
        super().__init__()
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        for i, a in enumerate(ANCHORS):
            b = QPushButton()
            b.setObjectName("anchor")
            b.setCheckable(True)
            b.setToolTip(ANCHOR_LABELS[a])
            b.setCursor(Qt.PointingHandCursor)
            self.group.addButton(b, i)
            grid.addWidget(b, i // 3, i % 3)
        self.group.button(0).setChecked(True)
        self.group.idToggled.connect(lambda i, on: on and self.currentIndexChanged.emit(i))

    def currentIndex(self) -> int:
        return self.group.checkedId()

    def setCurrentIndex(self, i: int) -> None:
        self.group.button(i).setChecked(True)

    def currentData(self) -> str:
        return ANCHORS[self.currentIndex()]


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
    "contrast": ("background: #000000; border: 2px solid #FFFFFF; border-radius: 6px; color: #FFFFFF;", "#FFE14D", False),
    "pills": ("background: rgba(10,13,24,0.92); border: 1px solid rgba(255,255,255,0.12); border-radius: 14px; "
              "color: #EEF2FF;", "#94A0BF", False),
    "esport-team": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #163B7A, stop:0.7 #080C1E); " + _SW_ESPORT
                    + "border-left: 4px solid #3B8BFF; color: #EEF2FF;", "#9DB6E0", False),
    "esport-rank": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6A3AB8, stop:1 #2C1856); " + _SW_ESPORT
                    + "border-left: 4px solid #FFFFFF; color: #FFFFFF;", "#E2D4FF", False),
    "esport-light": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FFFFFF, stop:1 #DDE3F0); " + _SW_ESPORT
                     + "border-left: 4px solid #B06BFF; color: #121624;", "#4B5468", False),
    "esport-duo": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6A3AB8, stop:0.46 #6A3AB8, "
                   "stop:0.47 #080C1E, stop:1 #182454); " + _SW_ESPORT + "border-left: 4px solid #B06BFF; color: #FFFFFF;",
                   "#AEB8D6", False),
    "card-esport": (_SW_ESPORT_BG + _SW_ESPORT + "border-left: 4px solid #B06BFF; color: #EEF2FF;", "#AEB8D6", True),
    "esport-neon": ("background: rgba(4,6,16,0.9); " + _SW_ESPORT + "border-top: 1px solid #B06BFF; "
                    "border-bottom: 1px solid #B06BFF; border-left: 4px solid #B06BFF; color: #FFFFFF;", "#C9B6FF", False),
    "esport-gold": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0B0B0F, stop:1 #1F1C14); " + _SW_ESPORT
                    + "border-left: 4px solid #E8B931; color: #F5C542;", "#CBB67A", False),
    "esport-carbon": ("background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2A2E38, stop:1 #0C0E13); " + _SW_ESPORT
                      + "border-left: 4px solid #B06BFF; color: #EEF2FF;", "#AEB8D6", False),
    "esport-speed": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #080C1E, stop:0.6 #080C1E, "
                     "stop:1 #3A2466); " + _SW_ESPORT + "border-left: 4px dashed #B06BFF; color: #EEF2FF;",
                     "#AEB8D6", False),
    "esport-synth": ("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2B0B4A, stop:0.55 #6A1B6E, "
                     "stop:1 #C2410C); " + _SW_ESPORT + "border-left: 4px solid #FFD319; color: #FFFFFF;",
                     "#F5C9FF", False),
    "esport-outline": ("background: rgba(0,0,0,0.16); " + _SW_ESPORT + "border-top: 1px solid rgba(255,255,255,0.7); "
                       "border-bottom: 1px solid rgba(255,255,255,0.7); border-left: 4px solid #B06BFF; color: #EEF2FF;",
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


class StyleTile(QPushButton):
    """Tuile cliquable : miniature du style posée sur un terrain, nom et description."""

    def __init__(self, st: str):
        super().__init__()
        self.setObjectName("styleTile")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)  # même hauteur sur une rangée
        name, desc = style_parts(st)
        self.setToolTip(f"{name} · {desc}")
        qss, sub, two_lines = STYLE_SWATCH[st]
        gem = '<span style="color:#B06BFF">◆</span>'
        rank = f'<span style="color:{sub}; font-size:10px; font-weight:600">Champ I · II</span>'
        if st == "studio-banner":
            text = f'<span style="color:#33EF9B">5V</span>&nbsp; <span style="color:#FF575F">3D</span>&nbsp; {gem} 1 197'
        elif st == "studio-horizontal":
            text = '<span style="color:#33EF9B">5V</span>&nbsp;&nbsp; <span style="color:#FF575F">3D</span><br>◆ 1 197&nbsp;&nbsp; 3V'
        elif st == "studio-vertical":
            text = '<span style="color:#33EF9B">Victoires 5</span><br><span style="color:#FF575F">Défaites 3</span><br>◆ 1 197 · 3V'
        elif st == "studio-tower":
            text = f"{gem}<br>1 197<br>{rank}"
        elif st == "icon":
            text = f"{gem}&nbsp; 1 197"
        elif two_lines:
            text = f"{gem}&nbsp; 1 197<br>{rank}"
        else:
            text = f"{gem}&nbsp; 1 197&nbsp;&nbsp;{rank}"
        swatch = QLabel(text)
        swatch.setTextFormat(Qt.RichText)
        swatch.setStyleSheet(f"QLabel {{ {qss} padding: 5px 9px; font-family: Bahnschrift, 'Segoe UI'; "
                             "font-size: 14px; font-weight: 700; }")
        stage = self.stage = QFrame()
        stage.setObjectName("stage")
        sl = QHBoxLayout(stage)
        sl.setContentsMargins(6, 8, 6, 8)
        sl.addWidget(swatch, 0, Qt.AlignCenter)
        title = QLabel(name)
        title.setObjectName("tileName")
        sub_lb = label(desc, "hint")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 10)
        lay.setSpacing(4)
        lay.addWidget(stage)
        lay.addSpacing(4)
        lay.addWidget(title)
        lay.addWidget(sub_lb)
        lay.addStretch(1)
        for child in (swatch, stage, title, sub_lb):
            child.setAttribute(Qt.WA_TransparentForMouseEvents)  # le clic revient à la tuile

    def sizeHint(self):
        return self.layout().sizeHint()

    def minimumSizeHint(self):
        return self.layout().minimumSize()


class StylePicker(QWidget):
    """Grille de tuiles : un seul style, appliqué à tous les overlays. Même interface que AnchorPicker."""

    currentIndexChanged = Signal(int)

    def __init__(self):
        super().__init__()
        self.setObjectName("plain")
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        tiles = [StyleTile(st) for st in STYLES]
        stage_h = max(68, *(t.stage.sizeHint().height() for t in tiles))  # Studio tient sur trois lignes
        for i, tile in enumerate(tiles):
            tile.stage.setFixedHeight(stage_h)
            self.group.addButton(tile, i)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(ResponsiveGrid(tiles, 210))
        self.group.button(0).setChecked(True)
        self.group.idToggled.connect(lambda i, on: on and self.currentIndexChanged.emit(i))

    def currentIndex(self) -> int:
        return self.group.checkedId()

    def setCurrentIndex(self, i: int) -> None:
        self.group.button(i).setChecked(True)

    def currentData(self) -> str:
        return STYLES[self.currentIndex()]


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


# --------------------------------------------------------------------------------- capture --

class KeyCaptureButton(QPushButton):
    """Clique, puis appuie sur une touche. Échap annule, Suppr / Retour arrière efface."""

    changed = Signal()

    def __init__(self, vk: int, text: str):
        super().__init__()
        self.vk, self.key_label = int(vk or 0), text or ""
        self.capturing = False
        self.clicked.connect(self._start)
        self._refresh()

    def _refresh(self) -> None:
        self.setProperty("capturing", self.capturing)
        self.style().unpolish(self)
        self.style().polish(self)
        if self.capturing:
            self.setText("Appuie sur une touche…")
        else:
            self.setText(f"⌨  {self.key_label}" if self.vk else "⌨  Aucune touche")

    def _start(self) -> None:
        self.capturing = True
        self.grabKeyboard()
        self._refresh()

    def _stop(self) -> None:
        self.capturing = False
        self.releaseKeyboard()
        self._refresh()

    def event(self, e: QEvent) -> bool:
        # Intercepte aussi Tab (sinon Qt l'utilise pour changer de champ)
        if self.capturing and e.type() == QEvent.KeyPress:
            key = e.key()
            if key == Qt.Key_Escape:
                self._stop()
            elif key in (Qt.Key_Delete, Qt.Key_Backspace):
                self.vk, self.key_label = 0, ""
                self._stop()
                self.changed.emit()
            else:
                vk = e.nativeVirtualKey()
                if vk:
                    names = {Qt.Key_Shift: "Shift", Qt.Key_Control: "Ctrl", Qt.Key_Alt: "Alt",
                             Qt.Key_CapsLock: "Verr. Maj", Qt.Key_Tab: "Tab", Qt.Key_Space: "Espace"}
                    self.vk = int(vk)
                    self.key_label = names.get(key) or QKeySequence(key).toString() or e.text().upper() or f"VK {vk}"
                    self._stop()
                    self.changed.emit()
            return True
        return super().event(e)

    def focusOutEvent(self, e) -> None:
        if self.capturing:
            self._stop()
        super().focusOutEvent(e)


class PadCaptureButton(QPushButton):
    """Clique, puis appuie sur un bouton de la manette (lecture passive, rien n'est envoyé)."""

    changed = Signal()

    def __init__(self, pad: dict | None, poll: Callable[[], set]):
        super().__init__()
        self.pad = pad
        self.poll = poll
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._baseline: set = set()
        self._ticks = 0
        self.clicked.connect(self._start)
        self._refresh()

    def _refresh(self, capturing: bool = False) -> None:
        self.setProperty("capturing", capturing)
        self.style().unpolish(self)
        self.style().polish(self)
        self.setText("Appuie sur un bouton de la manette…" if capturing else f"🎮  {binding_label(self.pad)}")

    def _start(self) -> None:
        self._baseline = set(self.poll())
        self._ticks = 0
        self._timer.start(40)
        self._refresh(True)

    def _tick(self) -> None:
        self._ticks += 1
        now = set(self.poll())
        new = now - self._baseline
        self._baseline &= now  # un bouton relâché puis ré-appuyé compte
        if new:
            kind, val = sorted(new)[0]
            self.pad = {kind: val}
            self._timer.stop()
            self._refresh()
            self.changed.emit()
        elif self._ticks > 200:  # 8 s sans appui : on abandonne
            self._timer.stop()
            self._refresh()

    def clear(self) -> None:
        self.pad = None
        self._refresh()
        self.changed.emit()


# ---------------------------------------------------------------------------------- fenêtre --

class SettingsWindow(QWidget):
    def __init__(self, cfg: dict, *, on_save: Callable[[dict], None], on_preview: Callable[[str, dict], None],
                 pad_poll: Callable[[], set], pad_count: Callable[[], int],
                 account: Callable[[], dict | None], icon=None,
                 session: Callable[[], dict] | None = None, on_reset_session: Callable[[], None] | None = None,
                 on_open_stats: Callable[[], None] | None = None, on_export: Callable[[Path], int] | None = None,
                 on_report: Callable[[Path], int] | None = None,
                 dashboard: Callable[[], dict | None] | None = None, rank_icons: dict[str, Path] | None = None,
                 toggles: tuple[QAction, ...] = ()):
        super().__init__()
        self.cfg = copy.deepcopy(cfg)
        self.on_save, self.on_preview = on_save, on_preview
        self.pad_poll, self.pad_count, self.account = pad_poll, pad_count, account
        self.session, self.on_reset_session = session, on_reset_session
        self.on_open_stats = on_open_stats
        self.on_export = on_export          # (chemin) -> nombre de parties exportées
        self.on_report = on_report          # (chemin) -> nombre de parties dans le rapport de lag
        self.dashboard = dashboard          # () -> dernier état de l'overlay (Engine.view), ou None sans le jeu
        self.rank_icons = rank_icons or {}  # tier -> logo de rang fourni par l'utilisateur
        self.toggles = toggles              # actions cochables du menu de l'icône (masquer, toujours afficher)
        self._home_key = None
        self.setWindowTitle(f"{APP_NAME} — Titane")
        if icon is not None:
            self.setWindowIcon(icon)
        assets = Path(__file__).resolve().parent / "assets"
        self.setStyleSheet(QSS.replace("__CHECK__", (assets / "check.svg").as_posix())
                           .replace("__CHEVRON__", (assets / "chevron.svg").as_posix()))
        self.resize(980, 720)
        self.setMinimumSize(820, 600)

        nav = self.nav = QListWidget()
        nav.setObjectName("nav")
        nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        nav.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        nav.setIconSize(QSize(20, 20))
        self.page_specs = (("Accueil", "Ton rang, ta session et les raccourcis de l'app"),
                           ("Affichage", "Un style pour tous les overlays, chacun à sa place"),
                           ("Raccourcis", "Clavier et manette"),
                           ("Rangs des joueurs", "Les rangs de tes adversaires"),
                           ("Avancé", "Session, écran et connexion au jeu"))
        for index, ((name, _description), glyph) in enumerate(zip(self.page_specs, NAV_GLYPHS)):
            if index == 1:  # les réglages, sous l'accueil
                header = QListWidgetItem("RÉGLAGES")
                header.setFlags(Qt.NoItemFlags)
                header.setForeground(QColor("#6B6B78"))
                font = header.font()
                font.setPixelSize(11)
                font.setBold(True)
                header.setFont(font)
                header.setSizeHint(QSize(0, 40))
                header.setTextAlignment(Qt.AlignLeft | Qt.AlignBottom)
                nav.addItem(header)
            item = QListWidgetItem(glyph_icon(glyph), name)
            item.setData(Qt.UserRole, index)
            nav.addItem(item)
        self.pages = QStackedWidget()
        self._build_pages()

        self.game_status = QLabel("")
        self.game_status.setObjectName("pill")
        logo = QLabel()
        logo_path = Path(__file__).resolve().parent / "assets" / "rloverlay.png"
        if logo_path.exists():
            logo.setPixmap(QIcon(str(logo_path)).pixmap(QSize(34, 34)))
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label(APP_NAME, "brand"))
        names.addWidget(label("TITANE", "brandSub"))
        brand = QHBoxLayout()
        brand.setSpacing(10)
        brand.addWidget(logo)
        brand.addLayout(names, 1)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(224)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 20, 14, 16)
        side.addLayout(brand)
        side.addSpacing(18)
        side.addWidget(nav, 1)  # toute la hauteur : la liste ne défile jamais
        if on_open_stats is not None:
            stats_btn = QPushButton("  Statistiques détaillées")
            stats_btn.setObjectName("sideAction")
            stats_btn.setIcon(glyph_icon(""))  # ouvrir ailleurs (Segoe Fluent Icons)
            stats_btn.setIconSize(QSize(18, 18))
            stats_btn.setCursor(Qt.PointingHandCursor)
            stats_btn.setToolTip("Ouvre dans ton navigateur l'historique complet : courbe de MMR, jours joués, "
                                 "séries, modes et joueurs croisés")
            stats_btn.clicked.connect(on_open_stats)
            side.addWidget(stats_btn)
            side.addSpacing(10)
        side.addWidget(self.game_status, 0, Qt.AlignLeft)
        side.addSpacing(6)
        side.addWidget(label(f"Version {__version__}", "hint"))

        self.status = label("", "hint")
        btn_revert = self.btn_revert = QPushButton("Annuler les modifications")
        btn_revert.clicked.connect(self.revert)
        btn_revert.setEnabled(False)
        btn_cancel = QPushButton("Fermer")
        btn_cancel.clicked.connect(self.close)
        btn_save = self.btn_save = QPushButton("Enregistrer")
        btn_save.setObjectName("primary")
        btn_save.setToolTip("Ctrl+S")
        btn_save.clicked.connect(self._save)
        btn_save.setEnabled(False)
        QShortcut(QKeySequence.Save, self, activated=lambda: self.btn_save.isEnabled() and self._save())
        self.foot_bar = QWidget()
        self.foot_bar.setObjectName("plain")
        foot_col = QVBoxLayout(self.foot_bar)
        foot_col.setContentsMargins(0, 6, 0, 0)
        foot_col.setSpacing(8)
        sep = QFrame()
        sep.setObjectName("sep")
        foot_col.addWidget(sep)
        foot = QHBoxLayout()
        foot.addWidget(self.status, 1)
        foot.addWidget(btn_revert)
        foot.addWidget(btn_cancel)
        foot.addWidget(btn_save)
        foot_col.addLayout(foot)

        main = QVBoxLayout()
        main.setContentsMargins(24, 20, 20, 16)
        main.setSpacing(4)
        self.page_title = label("", "title")
        self.page_description = label("", "hint")
        main.addWidget(self.page_title)
        main.addWidget(self.page_description)
        main.addSpacing(10)
        main.addWidget(self.pages, 1)
        main.addWidget(self.foot_bar)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(sidebar)
        root.addLayout(main, 1)

        nav.currentRowChanged.connect(self._navigate)
        nav.setCurrentRow(0)

        self._session_timer = QTimer(self)
        self._session_timer.timeout.connect(self._refresh_session)
        self._session_timer.start(1000)
        self._refresh_session()

        self._pad_timer = QTimer(self)
        self._pad_timer.timeout.connect(self._refresh_pads)
        self._pad_timer.start(100)
        self._refresh_pads()

    # --- structure -----------------------------------------------------------------------------

    def _build_pages(self) -> None:
        """(Re)construit les pages depuis la config enregistrée : sert aussi à annuler les modifications."""
        current = max(0, self.pages.currentIndex())
        while self.pages.count():
            old = self.pages.widget(0)
            self.pages.removeWidget(old)
            old.setParent(None)
            old.deleteLater()
        self._home_key = None
        for page in (self._page_home(), self._page_overlays(), self._page_bindings(),
                     self._page_remote(), self._page_general()):
            self.pages.addWidget(page)
            self._wire_dirty(page)
        self.pages.setCurrentIndex(current)

    def _wire_dirty(self, page: QWidget) -> None:
        for widget in page.findChildren(QWidget):
            if isinstance(widget, (QSpinBox, QDoubleSpinBox)) and widget.findChild(QLineEdit):
                widget.findChild(QLineEdit).setTextMargins(6, 0, 0, 0)  # la feuille de style n'y suffit pas
            if isinstance(widget, QCheckBox):
                widget.toggled.connect(self._mark_dirty)
            elif isinstance(widget, (QComboBox, AnchorPicker, StylePicker)):
                widget.currentIndexChanged.connect(self._mark_dirty)
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox, QSlider)):
                widget.valueChanged.connect(self._mark_dirty)
            elif isinstance(widget, QLineEdit):
                widget.textChanged.connect(self._mark_dirty)
            elif isinstance(widget, (KeyCaptureButton, PadCaptureButton)):
                widget.changed.connect(self._mark_dirty)

    def _navigate(self, row: int) -> None:
        index = self.nav.item(row).data(Qt.UserRole) if row >= 0 else None
        if index is None:
            return  # titre de section
        self.pages.setCurrentIndex(index)
        self.page_title.setText(self.page_specs[index][0])
        self.page_description.setText(self.page_specs[index][1])
        self._update_footer()

    def show_page(self, index: int) -> None:
        """Ouvre une page par son numéro (0 = accueil), quel que soit le rang dans le menu."""
        for row in range(self.nav.count()):
            if self.nav.item(row).data(Qt.UserRole) == index:
                self.nav.setCurrentRow(row)
                return

    def _update_footer(self) -> None:
        # L'accueil n'a rien à enregistrer : la barre n'y revient que pour des réglages modifiés ailleurs
        if hasattr(self, "foot_bar"):
            self.foot_bar.setVisible(self.pages.currentIndex() != 0 or self.btn_save.isEnabled())

    def _mark_dirty(self, *args) -> None:
        if not hasattr(self, "btn_save"):
            return  # pages en cours de construction
        dirty = self.collect() != self.cfg
        self.btn_save.setEnabled(dirty)
        self.btn_revert.setEnabled(dirty)
        self.status.setText("Modifications non enregistrées" if dirty else "")
        self._update_footer()

    def revert(self) -> None:
        """Revient aux réglages enregistrés."""
        self._build_pages()
        self._refresh_session()
        self._refresh_pads()
        self._mark_dirty()

    def _ask_unsaved(self) -> str:
        box = QMessageBox(self)
        box.setWindowTitle(f"{APP_NAME} — Titane")
        box.setText("Tu as des modifications non enregistrées.")
        save = box.addButton("Enregistrer", QMessageBox.AcceptRole)
        discard = box.addButton("Ne pas enregistrer", QMessageBox.DestructiveRole)
        box.addButton("Annuler", QMessageBox.RejectRole)
        box.setDefaultButton(save)
        box.exec()
        return "save" if box.clickedButton() is save else "discard" if box.clickedButton() is discard else "cancel"

    def closeEvent(self, e) -> None:
        if self.btn_save.isEnabled():
            choice = self._ask_unsaved()
            if choice == "cancel":
                e.ignore()
                return
            if choice == "save":
                self._save()
            else:
                self.revert()
        super().closeEvent(e)

    # --- pages ---------------------------------------------------------------------------------

    def _page_home(self) -> QWidget:
        # Rang et MMR du mode suivi
        self.home_icon = QLabel()
        self.home_icon.setFixedSize(84, 84)
        self.home_icon.setAlignment(Qt.AlignCenter)
        self.home_mode = label("", "kicker")
        self.home_mmr = label("—", "heroMmr")
        self.home_rank = label("", "heroRank")
        self.home_rank.setTextFormat(Qt.RichText)
        self.home_next = label("", "hint")
        self.home_phase = QLabel("")
        self.home_phase.setObjectName("pill")
        ident = QVBoxLayout()
        ident.setSpacing(2)
        ident.addWidget(self.home_mode)
        ident.addWidget(self.home_mmr)
        ident.addWidget(self.home_rank)
        ident.addWidget(self.home_next)
        hero = QFrame()
        hero.setObjectName("hero")
        hero_row = QHBoxLayout(hero)
        hero_row.setContentsMargins(20, 18, 20, 18)
        hero_row.setSpacing(18)
        hero_row.addWidget(self.home_icon, 0, Qt.AlignTop)
        hero_row.addLayout(ident, 1)
        hero_row.addWidget(self.home_phase, 0, Qt.AlignTop)

        # Dernières parties de la session
        self.home_matches = QVBoxLayout()
        self.home_matches.setSpacing(0)
        matches = card(label("Dernières parties", "h2"), self.home_matches)

        # Actions immédiates, sans passer par « Enregistrer »
        self.reset_stats = QPushButton("Nouvelle session")
        self.reset_stats.setObjectName("quick")
        self.reset_stats.setToolTip("Remet victoires, défaites, série et progression à zéro, tout de suite. "
                                    "Tes rangs et ton historique sont conservés ; une partie en cours comptera "
                                    "dans la nouvelle session.")
        self.reset_stats.setEnabled(self.on_reset_session is not None)
        self.reset_stats.clicked.connect(self._reset_session)
        self.session_feedback = label("", "ok")
        self.session_feedback.hide()
        actions = [label("Actions rapides", "h2")]
        for action in self.toggles:
            btn = QPushButton(action.text().split(" (")[0])  # « Toujours afficher (même hors du jeu) » : trop long
            btn.setToolTip(action.text())
            btn.setObjectName("quick")
            btn.setCheckable(True)
            btn.setChecked(action.isChecked())
            btn.toggled.connect(action.setChecked)
            action.toggled.connect(btn.setChecked)  # F8 ou le menu de l'icône restent synchronisés
            actions.append(btn)
        actions += [self.reset_stats, self.session_feedback]
        quick = card(*actions)
        # Actions à droite des parties, ou dessous quand la fenêtre est étroite
        lower_row = ResponsiveRow(640, (matches, 1), (quick, 0), side_width=260)

        self.session_metrics = {}
        metric_cards = []
        for key, title in (("wins", "Victoires"), ("losses", "Défaites"), ("mmr_delta", "MMR de la session"),
                           ("streak", "Série en cours")):
            value = label("—", "metric")
            self.session_metrics[key] = value
            metric_cards.append(card(label(title.upper(), "kicker"), value))
        metric_row = ResponsiveGrid(metric_cards, 150, columns=(1, 2, 4), spacing=8)
        self.session_info = label("", "hint")
        return scroll_page(hero, metric_row, self.session_info, lower_row)

    def _refresh_home(self) -> None:
        """Rang, phase et dernières parties, depuis le dernier état envoyé à l'overlay."""
        view = self.dashboard() if self.dashboard else None
        if not view:
            key = None
        else:
            post = view.get("postgame") or {}
            key = (view.get("connected"), view.get("phase"), view.get("mmr"), view.get("playlist", {}).get("id"),
                   str(view.get("rank")), str((view.get("ingame") or {}).get("score")), post.get("delta"),
                   str((view.get("session") or {}).get("matches")))
        if key == self._home_key and self._home_key is not None:
            return
        self._home_key = key
        if not view:
            self.home_mode.setText("EN ATTENTE")
            self.home_mmr.setText("—")
            self.home_rank.setText("Lance Rocket League : ton rang s'affichera ici.")
            self.home_next.setText("")
            self.home_phase.hide()
            self.home_icon.clear()
            self._fill_matches([])
            return

        acc = view.get("account") or {}
        mode = (view.get("playlist") or {}).get("name") or ""
        self.home_mode.setText(" · ".join(p for p in (acc.get("name"), mode) if p).upper())
        mmr = view.get("mmr")
        self.home_mmr.setText("—" if mmr is None else f"{round(mmr):,}".replace(",", " "))
        rank = view.get("rank")
        if rank:
            color = RANK_COLORS.get(rank.get("family"), "#F4F4F6")
            div = f" · Div {rank['division']}" if rank.get("division") else ""
            self.home_rank.setText(f'<span style="color:{color}">{rank["name"]}</span>{div}')
            steps = []
            if rank.get("next_division_in") is not None:
                steps.append(f"+{rank['next_division_in']} pour la division suivante")
            if rank.get("next_rank_in") is not None:
                steps.append(f"+{rank['next_rank_in']} pour {rank['next_rank']}")
            self.home_next.setText(" · ".join(steps))
        else:
            self.home_rank.setText("Mode non classé" if mmr is not None or mode else "MMR pas encore connu")
            self.home_next.setText("")
        icon = self.rank_icons.get(str(rank["tier"])) if rank else None
        if icon:
            self.home_icon.setPixmap(QIcon(str(icon)).pixmap(QSize(84, 84)))
        else:
            self.home_icon.setPixmap(glyph_icon("").pixmap(QSize(40, 40)))  # étoile, sans logo officiel

        phase, ingame = view.get("phase"), view.get("ingame") or {}
        if not view.get("connected"):
            text = "○ Jeu non connecté"
        elif phase == "match":
            score = ingame.get("score") or []
            my = ingame.get("my_team")
            if len(score) == 2 and my in (0, 1):
                text = f"● En partie · {score[my]} – {score[1 - my]}"
            else:
                text = "● En partie"
        elif phase == "postgame":
            text = "● Fin de partie"
        elif phase == "freeplay":
            text = "● Freeplay"
        else:
            text = "● Au menu"
        self.home_phase.setText(text)
        self.home_phase.setProperty("tone", "ok" if view.get("connected") else "")
        self.home_phase.style().unpolish(self.home_phase)
        self.home_phase.style().polish(self.home_phase)
        self.home_phase.show()
        self._fill_matches((view.get("session") or {}).get("matches") or [])

    def _fill_matches(self, matches: list[dict]) -> None:
        while self.home_matches.count():
            w = self.home_matches.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        if not matches:
            self.home_matches.addWidget(label("Aucune partie dans cette session pour l'instant.", "hint"))
            return
        for m in matches:
            mark, color = RESULT_MARKS.get(m.get("result"), ("·", "#8E8E9A"))
            score = f"{m['score_my']} – {m['score_opp']}" if m.get("score_my") is not None else ""
            d = m.get("delta")
            delta = "" if d is None else (f'<span style="color:{"#4ADE80" if d > 0 else "#F87171" if d < 0 else "#8E8E9A"}">'
                                          f'{d:+d}{"" if m.get("exact") else " ≈"}</span>')
            at = time.strftime("%H:%M", time.localtime(m["at"])) if m.get("at") else ""
            row = QLabel(f'<table width="100%"><tr><td width="28"><b style="color:{color}">{mark}</b></td>'
                         f'<td>{m.get("playlist") or ""}</td><td width="70">{score}</td>'
                         f'<td width="60" align="right">{delta}</td>'
                         f'<td width="56" align="right" style="color:#8E8E9A">{at}</td></tr></table>')
            row.setObjectName("matchRow")
            self.home_matches.addWidget(row)

    def _refresh_session(self) -> None:
        self._refresh_home()
        if not self.session:
            self.session_info.setText("Les statistiques apparaîtront avec l'application en cours d'exécution.")
            self.game_status.hide()
            return
        state = self.session()
        for key in ("wins", "losses"):
            value = state.get(key)
            self.session_metrics[key].setText("—" if value is None else str(value))
        d = state.get("mmr_delta")
        self._metric("mmr_delta", "—" if d is None else f"{d:+d}", "up" if d and d > 0 else "down" if d and d < 0 else "")
        st = state.get("streak") or {}
        if st.get("count"):
            win = st.get("type") == "W"
            self._metric("streak", f"{st['count']} {'V' if win else 'D'}", "up" if win else "down")
        else:
            self._metric("streak", "—", "")
        self.session_info.setText(f"Mode suivi : {state.get('playlist') or 'inconnu'}")
        connected = bool(state.get("connected"))
        self.game_status.setText("● Jeu connecté" if connected else "○ En attente du jeu")
        if self.game_status.property("tone") != ("ok" if connected else ""):
            self.game_status.setProperty("tone", "ok" if connected else "")
            self.game_status.style().unpolish(self.game_status)
            self.game_status.style().polish(self.game_status)

    def _metric(self, key: str, text: str, tone: str) -> None:
        w = self.session_metrics[key]
        w.setText(text)
        if w.property("tone") != tone:
            w.setProperty("tone", tone)
            w.style().unpolish(w)
            w.style().polish(w)

    def _reset_session(self) -> None:
        if self.on_reset_session:
            self.on_reset_session()
            self._refresh_session()
            self.session_feedback.setText("✓ Nouvelle session démarrée · historique conservé")
            self.session_feedback.show()

    def _page_overlays(self) -> QWidget:
        self.ov_widgets: dict[str, dict] = {}
        style = self.ov_style = StylePicker()
        current = self.cfg.get("overlay_style")
        style.setCurrentIndex(STYLES.index(current) if current in STYLES else 0)
        style.currentIndexChanged.connect(lambda *_a: self._preview("all"))
        show_all = QPushButton("Aperçu sur l'écran")
        show_all.setToolTip("Montre tous les overlays quelques secondes avec de fausses données, dans ce style")
        show_all.clicked.connect(lambda: self._preview("all"))
        style_head = QHBoxLayout()
        style_head.addWidget(label("Style des overlays", "h2"), 1)
        style_head.addWidget(show_all)
        style_card = card(style_head,
                          label("Un seul style, appliqué à tous les overlays. Clique sur une tuile : l'aperçu "
                                "s'affiche par-dessus ton écran, même sans le jeu.", "hint"),
                          style)

        tabs = self.ov_tabs = QTabWidget()
        tabs.setDocumentMode(True)
        tab_rows: list[ResponsiveRow] = []
        head_rows: list[ResponsiveRow] = []
        for i, (key, title) in enumerate(OVERLAY_LABELS.items()):
            en = QCheckBox("Afficher cet overlay")
            anchor = AnchorPicker()
            anchor_name = label("", "value")
            anchor.currentIndexChanged.connect(lambda idx, lb=anchor_name: lb.setText(ANCHOR_LABELS[ANCHORS[idx]]))
            x, y = QSpinBox(), QSpinBox()
            for sb in (x, y):
                sb.setRange(-2000, 2000)
                sb.setSuffix(" px")
                sb.setMinimumWidth(110)
            scale = QSlider(Qt.Horizontal)
            scale.setRange(50, 200)
            scale.setSingleStep(5)
            scale.setPageStep(10)
            opacity = QSlider(Qt.Horizontal)
            opacity.setRange(15, 100)
            opacity.setSingleStep(5)
            opacity.setPageStep(10)
            w = {"enabled": en, "anchor": anchor, "x": x, "y": y, "scale": scale, "opacity": opacity}
            self.ov_widgets[key] = w
            self._set_overlay_form(key, self.cfg["overlays"][key])
            anchor_name.setText(ANCHOR_LABELS[anchor.currentData()])
            for wd in (anchor, x, y, scale, opacity):
                sig = wd.currentIndexChanged if isinstance(wd, (QComboBox, AnchorPicker)) else wd.valueChanged
                sig.connect(lambda *_a, k=key: self._live_preview(k))

            prev = QPushButton("Aperçu")
            prev.setToolTip("Affiche l'overlay quelques secondes avec de fausses données ; il suit tes réglages")
            prev.clicked.connect(lambda _=False, k=key: self._preview(k))
            defaults = QPushButton("Valeurs par défaut")
            defaults.clicked.connect(lambda _=False, k=key: self._set_overlay_form(k, config_mod.DEFAULTS["overlays"][k]))
            buttons = QWidget()
            buttons.setObjectName("plain")
            buttons_row = QHBoxLayout(buttons)
            buttons_row.setContentsMargins(0, 0, 0, 0)
            buttons_row.addWidget(defaults)
            buttons_row.addWidget(prev)
            head = ResponsiveRow(440, (en, 1), (buttons, 0), peers=head_rows)  # boutons dessous si étroit

            offsets = QGridLayout()
            offsets.setHorizontalSpacing(8)
            offsets.addWidget(label("Décalage X", "hint"), 0, 0)
            offsets.addWidget(x, 0, 1)
            offsets.addWidget(label("Décalage Y", "hint"), 1, 0)
            offsets.addWidget(y, 1, 1)
            where = QVBoxLayout()
            where.addWidget(anchor_name)
            where.addLayout(offsets)
            position = QHBoxLayout()
            position.addWidget(anchor, 0, Qt.AlignTop)
            position.addSpacing(18)
            position.addLayout(where)
            position.addStretch(1)

            # Position à gauche, taille et opacité à droite ; l'un sous l'autre si la fenêtre est étroite
            blocks = []
            for rows in ((("Position", position),), (("Taille", slider_row(scale, "%")),
                                                     ("Opacité", slider_row(opacity, "%")))):
                block = QWidget()
                block.setObjectName("plain")
                grid = QGridLayout(block)
                grid.setContentsMargins(0, 0, 0, 0)
                grid.setHorizontalSpacing(14)
                grid.setVerticalSpacing(14)
                grid.setColumnMinimumWidth(0, 70)
                grid.setColumnStretch(1, 1)
                for r, (name, lay) in enumerate(rows):
                    grid.addWidget(label(name, "hint"), r, 0, Qt.AlignTop if lay is position else Qt.AlignVCenter)
                    grid.addLayout(lay, r, 1)
                blocks.append(block)
            blocks[1].setMaximumWidth(560)  # des curseurs plus longs ne gagnent rien en précision
            sliders = QWidget()
            sliders.setObjectName("plain")
            sliders_row = QHBoxLayout(sliders)
            sliders_row.setContentsMargins(0, 0, 0, 0)
            sliders_row.addWidget(blocks[1], 1)
            sliders_row.addStretch(0)  # au-delà de 560 px, l'espace reste à droite
            body = ResponsiveRow(760, (blocks[0], 0), (sliders, 1), peers=tab_rows)
            body.setContentsMargins(0, 6, 0, 0)
            body.setEnabled(en.isChecked())

            def toggled(on, b=body, idx=i, t=title):
                b.setEnabled(on)
                tabs.setTabText(idx, t if on else f"{t} · masqué")

            en.toggled.connect(toggled)
            tabs.addTab(card(head, body), title)
            toggled(en.isChecked())

        self.postgame_secs = QSpinBox()
        self.postgame_secs.setRange(5, 120)
        self.postgame_secs.setSuffix(" s")
        self.postgame_secs.setMinimumWidth(90)
        self.postgame_secs.setValue(int(self.cfg.get("postgame_seconds", 25)))
        row = QHBoxLayout()
        row.addWidget(label("Durée de l'écran de fin de partie", "h2"), 1)
        row.addWidget(self.postgame_secs)
        place = label("Placement de chaque overlay : clique sur une case de la grille pour choisir le coin ou le "
                      "bord de l'écran ; « Aperçu » le montre à sa place.", "hint")
        return scroll_page(style_card, label("Overlays", "h2"), place, tabs, card(row))

    def _set_overlay_form(self, key: str, c: dict) -> None:
        w = self.ov_widgets[key]
        w["enabled"].setChecked(bool(c.get("enabled", True)))
        w["anchor"].setCurrentIndex(ANCHORS.index(c["anchor"]) if c.get("anchor") in ANCHORS else 0)
        w["x"].setValue(int(c.get("x", 0)))
        w["y"].setValue(int(c.get("y", 0)))
        w["scale"].setValue(int(round(float(c.get("scale", 1.0)) * 100)))
        w["opacity"].setValue(int(round(float(c.get("opacity", 1.0)) * 100)))

    def _page_bindings(self) -> QWidget:
        self.bind_widgets: dict[str, dict] = {}
        cards = []
        hints = {
            "players": "Montre les joueurs, leur MMR et ton bilan contre eux. Par défaut : Tab ou le pavé "
                       "tactile, comme le tableau des scores du jeu.",
            "session": "Montre le récap de ta session (courbe de MMR, dernières parties) à tout moment.",
            "hide_all": "Cache ou réaffiche tous les overlays.",
        }
        for action, title in ACTION_LABELS.items():
            b = self.cfg["bindings"].get(action) or {}
            key = KeyCaptureButton(b.get("key", 0), b.get("key_label", ""))
            pad = PadCaptureButton(b.get("pad"), self.pad_poll)
            clear_pad = QPushButton("✕")
            clear_pad.setToolTip("Retirer le bouton de manette")
            clear_pad.setFixedWidth(34)
            clear_pad.clicked.connect(pad.clear)
            mode = QComboBox()
            mode.addItem("Maintenir", "hold")
            mode.addItem("Appuyer pour basculer", "toggle")
            mode.setCurrentIndex(1 if b.get("mode") == "toggle" else 0)
            self.bind_widgets[action] = {"key": key, "pad": pad, "mode": mode}
            mode.setMinimumWidth(200)
            head = QHBoxLayout()
            head.addWidget(label(title, "h2"), 1)
            head.addWidget(mode)
            row = QHBoxLayout()
            row.addWidget(key, 2)
            row.addWidget(pad, 3)
            row.addWidget(clear_pad)
            cards.append(card(head, label(hints[action], "hint"), row))
        self.pad_status = label("", "hint")
        pad_card = card(label("Manette", "h2"), self.pad_status,
                        label("Clique sur ⌨ puis appuie sur une touche (Échap annule, Suppr efface), ou sur 🎮 puis "
                              "sur un bouton. La manette est lue en passif, comme le fait Rocket League : rien ne lui "
                              "est envoyé. Par défaut, maintenir le pavé tactile affiche les joueurs, comme le "
                              "tableau des scores du jeu.", "hint"))
        return scroll_page(pad_card, *cards)

    def _page_remote(self) -> QWidget:
        r = self.cfg["remote_mmr"]
        self.rm_enabled = QCheckBox("Récupérer le MMR des autres joueurs")
        self.rm_enabled.setChecked(bool(r.get("enabled")))
        self.rm_url = QLineEdit(r.get("url", ""))
        self.rm_key = QLineEdit(r.get("api_key", ""))
        self.rm_key.setEchoMode(QLineEdit.Password)
        self.rm_key.setPlaceholderText("Clé API donnée par le propriétaire du serveur")
        show = QPushButton("Afficher")
        show.setCheckable(True)
        show.setMinimumWidth(90)
        show.toggled.connect(lambda on: (self.rm_key.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password),
                                         show.setText("Masquer" if on else "Afficher")))
        test = QPushButton("Tester la connexion")
        test.clicked.connect(self._test_remote)
        self.rm_result = label("", "hint")
        fields = QWidget()
        fields.setObjectName("plain")
        grid = QGridLayout(fields)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.addWidget(label("Adresse", "hint"), 0, 0)
        grid.addWidget(self.rm_url, 0, 1, 1, 2)
        grid.addWidget(label("Clé API", "hint"), 1, 0)
        grid.addWidget(self.rm_key, 1, 1)
        grid.addWidget(show, 1, 2)
        grid.addWidget(test, 2, 1, Qt.AlignLeft)
        grid.addWidget(self.rm_result, 3, 1, 1, 2)
        self.rm_fields = fields
        self.rm_enabled.toggled.connect(fields.setEnabled)
        fields.setEnabled(self.rm_enabled.isChecked())
        explain = label(
            "Le MMR des autres joueurs vient du serveur de ton ami, utilisé avec son accord. Il demande une clé "
            "API personnelle (en-tête X-API-Key) : demande-lui la tienne. L'app s'identifie comme « RLOverlay » "
            "et n'envoie qu'une requête groupée quand les joueurs de la partie changent. Sans serveur, l'overlay "
            "affiche ton historique avec ces joueurs.", "hint")
        return scroll_page(card(self.rm_enabled, explain), card(fields), self._tracker_card())

    def _tracker_card(self) -> QWidget:
        t = self.cfg.get("tracker_mmr") or {}
        self.tr_enabled = QCheckBox("Utiliser Tracker Network en secours")
        self.tr_enabled.setChecked(bool(t.get("enabled")))
        self.tr_key = QLineEdit(t.get("api_key", ""))
        self.tr_key.setEchoMode(QLineEdit.Password)
        self.tr_key.setPlaceholderText("Clé TRN-Api-Key validée pour Rocket League")
        show = QPushButton("Afficher")
        show.setCheckable(True)
        show.setMinimumWidth(90)
        show.toggled.connect(lambda on: (self.tr_key.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password),
                                         show.setText("Masquer" if on else "Afficher")))
        test = QPushButton("Tester Tracker")
        test.clicked.connect(self._test_tracker)
        self.tr_result = label("", "hint")
        fields = QWidget()
        fields.setObjectName("plain")
        grid = QGridLayout(fields)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.addWidget(label("Clé API", "hint"), 0, 0)
        grid.addWidget(self.tr_key, 0, 1)
        grid.addWidget(show, 0, 2)
        grid.addWidget(test, 1, 1, Qt.AlignLeft)
        grid.addWidget(self.tr_result, 2, 1, 1, 2)
        self.tr_enabled.toggled.connect(fields.setEnabled)
        fields.setEnabled(self.tr_enabled.isChecked())
        explain = label(
            "Si le serveur ci-dessus ne répond pas, ou ne connaît pas un joueur, l'app interroge l'API publique de "
            "Tracker Network (public-api.tracker.gg), un joueur à la fois, recherché par son pseudo (SteamID pour "
            "Steam). Il faut une clé TRN-Api-Key validée pour Rocket League.", "hint")
        return card(label("Source de secours : Tracker Network", "h2"), self.tr_enabled, explain, fields)

    def _page_general(self) -> QWidget:
        self.g_focus = QCheckBox("N'afficher les overlays que quand Rocket League est au premier plan")
        self.g_focus.setChecked(bool(self.cfg.get("only_when_game_focused", True)))
        self.g_luma = QCheckBox("Quand ton équipe marque, l'éclairage du PC prend sa couleur 2 secondes")
        self.g_luma.setChecked(bool((self.cfg.get("luma") or {}).get("goal_flash", True)))
        self.g_screen = QComboBox()
        for i, s in enumerate(QApplication.screens()):
            g = s.geometry()
            self.g_screen.addItem(f"Écran {i + 1} · {g.width()}×{g.height()}{' (principal)' if s == QApplication.primaryScreen() else ''}", i)
        self.g_screen.setCurrentIndex(min(int(self.cfg.get("screen_index", 0)), self.g_screen.count() - 1))
        self.g_scale = QSlider(Qt.Horizontal)
        self.g_scale.setRange(50, 250)
        self.g_scale.setSingleStep(5)
        self.g_scale.setPageStep(10)
        self.g_scale.setValue(int(round(float(self.cfg.get("ui_scale", 1.0)) * 100)))
        self.g_log = QLineEdit(self.cfg.get("launch_log_path", ""))
        self.g_log.setPlaceholderText(str(config_mod.default_launch_log() or "Détection automatique"))
        browse = QPushButton("Parcourir…")
        browse.clicked.connect(self._browse_log)
        self.g_port = QSpinBox()
        self.g_port.setRange(1024, 65535)
        self.g_port.setValue(int(self.cfg.get("statsapi_port", 49123)))
        self.g_port.setMinimumWidth(110)
        display = QGridLayout()
        display.setHorizontalSpacing(14)
        display.addWidget(label("Écran des overlays", "hint"), 0, 0)
        display.addWidget(self.g_screen, 0, 1)
        display.addWidget(label("Taille générale", "hint"), 1, 0)
        display.addLayout(slider_row(self.g_scale, "%"), 1, 1)
        game = QGridLayout()
        game.setHorizontalSpacing(14)
        game.addWidget(label("Launch.log", "hint"), 0, 0)
        game.addWidget(self.g_log, 0, 1)
        game.addWidget(browse, 0, 2)
        game.addWidget(label("Port de l'API de stats", "hint"), 1, 0)
        game.addWidget(self.g_port, 1, 1, Qt.AlignLeft)
        data = QPushButton("Ouvrir le dossier des données")
        data.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(config_mod.data_dir()))))
        data_row = QHBoxLayout()
        data_row.addWidget(data)
        if self.on_export is not None:
            export = QPushButton("Exporter toutes les données…")
            export.setToolTip("Un fichier JSON avec tout l'historique, à donner à une IA pour avoir son avis")
            export.clicked.connect(self._export)
            data_row.addWidget(export)
        if self.on_report is not None:
            report = QPushButton("Rapport de lag…")
            report.setToolTip("Les problèmes mesurés pendant tes parties et la config du PC, à donner à une IA "
                              "pour trouver quoi régler")
            report.clicked.connect(self._report)
            data_row.addWidget(report)
        data_row.addStretch(1)
        self.export_result = label("Exporter : toutes tes parties (score, stats, joueurs, buts), l'évolution du "
                                   "MMR et les pings dans un seul fichier JSON qui s'explique lui-même, prêt à "
                                   "donner à une IA. Ni réglages ni clés API.<br>Rapport de lag : figeages du "
                                   "jeu, charge du PC, pings vers ta box et internet, coupures, partie par partie, "
                                   "avec la config du PC et du jeu. Ni pseudo ni adresse.", "hint")
        note = label("Le port doit correspondre à « Port » dans TAStatsAPI.ini (49123 par défaut). Le port et le "
                     "fichier log s'appliquent au prochain démarrage de l'app ; le reste est immédiat.", "hint")
        luma_note = label("Demande que Luma tourne avec une scène appliquée. Rien n'est envoyé au jeu.",
                          "hint")
        self.g_casual = QCheckBox("Inclure les parties casual dans les statistiques de session")
        self.g_casual.setChecked(bool(self.cfg.get("count_casual", True)))
        tilt = self.cfg.get("tilt") or {}
        self.g_tilt = QCheckBox("Conseiller une pause quand la session tourne mal")
        self.g_tilt.setChecked(bool(tilt.get("enabled", True)))
        self.g_tilt_losses = QSpinBox()
        self.g_tilt_losses.setRange(0, 10)
        self.g_tilt_losses.setSpecialValueText("jamais")
        self.g_tilt_losses.setSuffix(" défaites")
        self.g_tilt_losses.setValue(int(tilt.get("losses", 3)))
        self.g_tilt_drop = QSpinBox()
        self.g_tilt_drop.setRange(0, 300)
        self.g_tilt_drop.setSingleStep(5)
        self.g_tilt_drop.setSpecialValueText("jamais")
        self.g_tilt_drop.setPrefix("−")
        self.g_tilt_drop.setSuffix(" MMR")
        self.g_tilt_drop.setValue(int(tilt.get("mmr_drop", 40)))
        for spin in (self.g_tilt_losses, self.g_tilt_drop):
            spin.setMinimumWidth(130)
        tilt_fields = QWidget()
        tilt_fields.setObjectName("plain")
        tilt_grid = QGridLayout(tilt_fields)
        tilt_grid.setContentsMargins(0, 0, 0, 0)
        tilt_grid.setHorizontalSpacing(14)
        tilt_grid.addWidget(label("Défaites d'affilée", "hint"), 0, 0)
        tilt_grid.addWidget(self.g_tilt_losses, 0, 1, Qt.AlignLeft)
        tilt_grid.addWidget(label("Ou MMR perdu sur la session", "hint"), 1, 0)
        tilt_grid.addWidget(self.g_tilt_drop, 1, 1, Qt.AlignLeft)
        tilt_grid.setColumnStretch(2, 1)
        self.g_tilt.toggled.connect(tilt_fields.setEnabled)
        tilt_fields.setEnabled(self.g_tilt.isChecked())
        tilt_note = label("Un message discret sur l'écran de fin et l'overlay de session. Il s'efface dès que la "
                          "session repart (victoire, MMR qui remonte) ou avec « Nouvelle session ».", "hint")
        return scroll_page(card(label("Session", "h2"), self.g_casual,
                                label("Décoche pour ne compter que les matchs classés.", "hint")),
                           card(label("Pause conseillée", "h2"), self.g_tilt, tilt_fields, tilt_note),
                           card(label("Affichage", "h2"), self.g_focus, display),
                           card(label("Connexion au jeu", "h2"), game, note),
                           card(label("Éclairage (Luma)", "h2"), self.g_luma, luma_note),
                           card(label("Données", "h2"), data_row, self.export_result))

    # --- actions -------------------------------------------------------------------------------

    def _refresh_pads(self) -> None:
        # Windows garde une manette Bluetooth appairée « présente » même éteinte : seul un appui
        # prouve qu'elle est vraiment lue. On affiche donc les boutons enfoncés en direct.
        if not self.pad_count():
            self.pad_status.setText("○ Aucune manette vue par Windows (branche-la ou connecte-la en Bluetooth).")
            set_tone(self.pad_status, "warn")
            return
        pressed = self.pad_poll()
        if pressed:
            names = ", ".join(binding_label({k: v}) for k, v in sorted(pressed))
            self.pad_status.setText(f"● Manette lue · bouton enfoncé : {names}")
            set_tone(self.pad_status, "ok")
        else:
            self.pad_status.setText("○ Manette connue de Windows · appuie sur un bouton pour vérifier qu'elle est "
                                    "bien lue (une manette éteinte reste « connue » si elle est appairée).")
            set_tone(self.pad_status, "hint")

    def _layout_from_form(self) -> dict:
        style = self.ov_style.currentData()
        return {k: {"anchor": w["anchor"].currentData(), "x": w["x"].value(), "y": w["y"].value(),
                    "scale": w["scale"].value() / 100.0, "style": style,
                    "opacity": w["opacity"].value() / 100.0} for k, w in self.ov_widgets.items()}

    def _preview(self, key: str) -> None:
        self._previewing = key
        self.on_preview(PREVIEW_FOR[key], self._layout_from_form())

    def _live_preview(self, key: str) -> None:
        if getattr(self, "_previewing", None) in (key, "all"):
            self.on_preview(PREVIEW_FOR[self._previewing], self._layout_from_form())

    def _browse_log(self) -> None:
        start = self.g_log.text() or str(config_mod.default_launch_log() or "")
        path, _ = QFileDialog.getOpenFileName(self, "Launch.log de Rocket League", start, "Log (*.log)")
        if path:
            self.g_log.setText(path)

    def _export(self) -> None:
        self._save_data("export", "Exporter toutes les données", "JSON (*.json)", self.on_export, "exportée")

    def _report(self) -> None:
        self._save_data("rapport-lag", "Rapport de lag", "Markdown (*.md)", self.on_report, "dans le rapport")

    def _save_data(self, stem: str, title: str, filt: str, write: Callable[[Path], int], done: str) -> None:
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation) or Path.home())
        ext = filt.split("*")[1].rstrip(")")
        start = (folder if folder.is_dir() else Path.home()) / f"{APP_NAME}-{stem}-{time.strftime('%Y-%m-%d')}{ext}"
        path, _ = QFileDialog.getSaveFileName(self, title, str(start), filt)
        if not path:
            return
        try:
            n = write(Path(path))
        except Exception as e:  # disque plein, dossier protégé…
            self.export_result.setText(f"{title} impossible : {e}")
            set_tone(self.export_result, "err")
            return
        plural = "s" if n > 1 else ""
        verb = f"{done}{plural}" if done == "exportée" else done
        self.export_result.setText(f"{n} partie{plural} {verb} : {Path(path).name} ✓")
        set_tone(self.export_result, "ok")

    def _test_remote(self) -> None:
        from .remote_mmr import fetch_players

        acc = self.account()
        if not acc:
            self._set_result("Compte non détecté : lance Rocket League une fois.", "err")
            return
        cfg = {"url": self.rm_url.text().strip(), "api_key": self.rm_key.text().strip(), "timeout_sec": 8}
        self._set_result("Test en cours…", "hint")
        box: dict = {}

        def work() -> None:
            try:
                box["res"] = fetch_players(cfg, [acc["id"]], config_mod.data_dir() / "remote_sample.json")
            except Exception as e:  # message affiché tel quel
                box["err"] = str(e)

        t = threading.Thread(target=work, daemon=True)
        t.start()

        def check() -> None:
            if t.is_alive():
                QTimer.singleShot(150, check)
            elif "err" in box:
                self._set_result(f"Échec · {box['err']}", "err")
            else:
                mine = box["res"].get(acc["id"])
                if mine:
                    txt = " · ".join(f"{k} {round(v['mmr'])}" for k, v in mine.items())
                    self._set_result(f"Connexion OK · {acc['name']} : {txt}", "ok")
                else:
                    self._set_result("Connexion OK, mais format de réponse inconnu : réponse enregistrée dans "
                                     "remote_sample.json pour l'adapter.", "err")

        QTimer.singleShot(150, check)

    def _test_tracker(self) -> None:
        from .tracker_mmr import DEFAULT_TRACKER_URL, fetch_tracker

        acc = self.account()
        if not acc:
            self.tr_result.setText("Compte non détecté : lance Rocket League une fois.")
            set_tone(self.tr_result, "err")
            return
        url = (self.cfg.get("tracker_mmr") or {}).get("url") or DEFAULT_TRACKER_URL
        cfg = {"url": url, "api_key": self.tr_key.text().strip(), "timeout_sec": 10}
        self.tr_result.setText("Test en cours…")
        set_tone(self.tr_result, "hint")
        box: dict = {}

        def work() -> None:
            try:
                box["res"] = fetch_tracker(cfg, [acc["id"]], {acc["id"]: acc["name"]})
            except Exception as e:  # message affiché tel quel
                box["err"] = str(e)

        th = threading.Thread(target=work, daemon=True)
        th.start()

        def check() -> None:
            if th.is_alive():
                QTimer.singleShot(150, check)
                return
            mine = (box.get("res") or {}).get(acc["id"])
            if "err" in box:
                self.tr_result.setText(f"Échec · {box['err']}")
                set_tone(self.tr_result, "err")
            elif mine:
                txt = " · ".join(f"{k} {round(v['mmr'])}" for k, v in mine.items())
                self.tr_result.setText(f"Connexion OK · {acc['name']} : {txt}")
                set_tone(self.tr_result, "ok")
            else:
                self.tr_result.setText(f"Connexion OK, mais « {acc['name']} » est introuvable sur Tracker.")
                set_tone(self.tr_result, "err")

        QTimer.singleShot(150, check)

    def _set_result(self, text: str, kind: str) -> None:
        self.rm_result.setText(text)
        set_tone(self.rm_result, kind)

    def collect(self) -> dict:
        cfg = copy.deepcopy(self.cfg)
        for k, w in self.ov_widgets.items():
            cfg["overlays"][k].update(enabled=w["enabled"].isChecked(), anchor=w["anchor"].currentData(),
                                      x=w["x"].value(), y=w["y"].value(), scale=w["scale"].value() / 100.0,
                                      opacity=w["opacity"].value() / 100.0)
        cfg["overlay_style"] = self.ov_style.currentData()
        cfg["postgame_seconds"] = self.postgame_secs.value()
        for a, w in self.bind_widgets.items():
            cfg["bindings"][a] = {"key": w["key"].vk, "key_label": w["key"].key_label, "pad": w["pad"].pad,
                                  "mode": w["mode"].currentData()}
        cfg["remote_mmr"].update(enabled=self.rm_enabled.isChecked(), url=self.rm_url.text().strip(),
                                 api_key=self.rm_key.text().strip())
        cfg.setdefault("tracker_mmr", {}).update(enabled=self.tr_enabled.isChecked(),
                                                 api_key=self.tr_key.text().strip())
        cfg.setdefault("luma", {})["goal_flash"] = self.g_luma.isChecked()
        cfg.setdefault("tilt", {}).update(enabled=self.g_tilt.isChecked(), losses=self.g_tilt_losses.value(),
                                          mmr_drop=self.g_tilt_drop.value())
        cfg.update(count_casual=self.g_casual.isChecked(), only_when_game_focused=self.g_focus.isChecked(),
                   screen_index=self.g_screen.currentData() or 0, ui_scale=round(self.g_scale.value() / 100, 2),
                   launch_log_path=self.g_log.text().strip(), statsapi_port=self.g_port.value())
        return cfg

    def _save(self) -> None:
        self.cfg = self.collect()
        self.on_save(copy.deepcopy(self.cfg))
        self.btn_save.setEnabled(False)
        self.status.setText("Enregistré ✓")
        QTimer.singleShot(2500, self._mark_dirty)
