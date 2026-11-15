"""Petits widgets de la fenêtre : cartes, grilles adaptatives, choix de position et de style,
capture de touche et de bouton de manette."""

from __future__ import annotations

from typing import Callable
from PySide6.QtCore import QEvent, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QBoxLayout, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout, QPushButton, QScrollArea,
    QSizePolicy, QSlider, QVBoxLayout, QWidget,
)

from ..config import ANCHORS, ANCHOR_LABELS, STYLES
from ..gamepad import binding_label
from .theme import STYLE_SWATCH, style_parts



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
            text = (f'<span style="color:#33EF9B">5V</span>&nbsp; <span style="color:#FF575F">3D</span>&nbsp; '
                    f'{gem} 1 197')
        elif st == "studio-horizontal":
            text = ('<span style="color:#33EF9B">5V</span>&nbsp;&nbsp; <span style="color:#FF575F">3D</span><br>'
                    '◆ 1 197&nbsp;&nbsp; 3V')
        elif st == "studio-vertical":
            text = ('<span style="color:#33EF9B">Victoires 5</span><br>'
                    '<span style="color:#FF575F">Défaites 3</span><br>◆ 1 197 · 3V')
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
