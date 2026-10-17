"""Fenêtre de paramètres (séparée des overlays) : overlays, positions, touches clavier / manette,
serveur MMR, options générales. Les changements s'appliquent à l'enregistrement."""

from __future__ import annotations

import copy
import threading
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSlider,
    QSpinBox, QStackedWidget, QVBoxLayout, QWidget, QTabWidget,
)

from . import APP_NAME, __version__
from . import config as config_mod
from .config import ACTION_LABELS, ANCHOR_LABELS, ANCHORS, OVERLAY_LABELS, STYLE_LABELS, STYLES
from .gamepad import binding_label

# Démo affichée par le bouton « Aperçu » de chaque overlay
PREVIEW_FOR = {"ingame": "En jeu", "postgame": "Fin de partie", "players": "Joueurs (Tab)", "session": "Freeplay"}

QSS = """
QWidget { background: #050507; color: #C9C9D1; font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 13px; }
QLabel#title { color: #F4F4F6; font-size: 20px; font-weight: 600; }
QLabel#brand { color: #8B7CFF; font-size: 15px; font-weight: 700; letter-spacing: 1px; }
QLabel#metric { color: #F4F4F6; font-size: 30px; font-weight: 700; }
QLabel#metric[tone="up"] { color: #4ADE80; }
QLabel#metric[tone="down"] { color: #F87171; }
QLabel#warn { color: #FBBF24; background: transparent; }
QLabel#value { color: #F4F4F6; font-weight: 600; min-width: 48px; }
QTabWidget::pane { border: none; }
QTabBar::tab { background: #15151B; color: #A0A0AE; padding: 10px 14px; margin-right: 4px; border-radius: 6px; }
QTabBar::tab:selected { background: #2A2542; color: #D6CEFF; }
QLabel#h2 { color: #F4F4F6; font-size: 14px; font-weight: 600; background: transparent; }
QLabel#hint { color: #8E8E9A; font-size: 12px; background: transparent; }
QLabel#ok { color: #4ADE80; background: transparent; }
QLabel#err { color: #F87171; background: transparent; }
QLabel { background: transparent; }
QFrame#card { background: rgba(255,255,255,0.045); border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; }
QListWidget#nav { background: transparent; border: none; outline: none; }
QListWidget#nav::item { color: #C9C9D1; padding: 9px 12px; border-radius: 8px; margin: 2px 0; }
QListWidget#nav::item:hover { background: rgba(255,255,255,0.07); }
QListWidget#nav::item:selected { background: rgba(255,255,255,0.14); color: #F4F4F6; }
QPushButton { background: rgba(255,255,255,0.08); color: #F4F4F6; border: 1px solid rgba(255,255,255,0.14);
              border-radius: 8px; padding: 6px 12px; }
QPushButton:hover { background: rgba(255,255,255,0.14); }
QPushButton:pressed { background: rgba(255,255,255,0.2); }
QPushButton:disabled { background: #111115; color: #62626F; border-color: #26262D; }
QPushButton#primary { background: #F4F4F6; color: #0B0B0D; border: none; font-weight: 600; padding: 8px 18px; }
QPushButton#primary:hover { background: #FFFFFF; }
QPushButton#primary:disabled { background: #24242B; color: #767682; }
QPushButton[capturing="true"] { background: rgba(139,124,255,0.25); border-color: #8B7CFF; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: rgba(255,255,255,0.06); color: #F4F4F6;
              border: 1px solid rgba(255,255,255,0.14); border-radius: 7px; padding: 5px 8px; min-height: 18px; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: #F4F4F6; }
QWidget#plain { background: transparent; }
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled, QCheckBox:disabled, QLabel:disabled { color: #5C5C68; }
QSlider { background: transparent; min-height: 22px; }
QSlider::groove:horizontal { height: 4px; background: rgba(255,255,255,0.12); border-radius: 2px; }
QSlider::sub-page:horizontal { background: #8B7CFF; border-radius: 2px; }
QSlider::sub-page:horizontal:disabled { background: #3A3A44; }
QSlider::handle:horizontal { background: #F4F4F6; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }
QPushButton#anchor { padding: 0; min-width: 30px; max-width: 30px; min-height: 20px; max-height: 20px;
                     border-radius: 4px; background: rgba(255,255,255,0.05); }
QPushButton#anchor:checked { background: #8B7CFF; border-color: #8B7CFF; }
QPushButton#anchor:checked:disabled { background: #3A3A44; border-color: #3A3A44; }
QComboBox QAbstractItemView { background: #18181C; color: #F4F4F6; selection-background-color: rgba(255,255,255,0.15); }
QCheckBox { background: transparent; spacing: 8px; color: #F4F4F6; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px; border: 1px solid rgba(255,255,255,0.3);
                       background: rgba(255,255,255,0.05); }
QCheckBox::indicator:checked { background: #F4F4F6; border-color: #F4F4F6; image: url(__CHECK__); }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button { width: 0; border: none; }
QScrollArea { border: none; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,0.15); border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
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
                 session: Callable[[], dict] | None = None, on_reset_session: Callable[[], None] | None = None):
        super().__init__()
        self.cfg = copy.deepcopy(cfg)
        self.on_save, self.on_preview = on_save, on_preview
        self.pad_poll, self.pad_count, self.account = pad_poll, pad_count, account
        self.session, self.on_reset_session = session, on_reset_session
        self.setWindowTitle(f"{APP_NAME} — Titane")
        if icon is not None:
            self.setWindowIcon(icon)
        check = (Path(__file__).resolve().parent / "assets" / "check.svg").as_posix()
        self.setStyleSheet(QSS.replace("__CHECK__", check))
        self.resize(980, 720)
        self.setMinimumSize(820, 600)

        nav = self.nav = QListWidget()
        nav.setObjectName("nav")
        nav.setFixedWidth(200)
        nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        nav.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.page_specs = (("Session", "Tes statistiques, à ton rythme"),
                           ("Affichage", "Un overlay discret, à ta place"),
                           ("Raccourcis", "Clavier et manette"),
                           ("Rangs des joueurs", "Les rangs de tes adversaires"),
                           ("Avancé", "Écran et connexion au jeu"))
        for name, _description in self.page_specs:
            nav.addItem(QListWidgetItem(name))
        self.pages = QStackedWidget()
        self._build_pages()

        self.game_status = label("", "hint")
        side = QVBoxLayout()
        side.addWidget(label(f"{APP_NAME} — Titane", "brand"))
        side.addSpacing(10)
        side.addWidget(nav, 1)  # toute la hauteur : la liste ne défile jamais
        side.addWidget(self.game_status)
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
        foot = QHBoxLayout()
        foot.addWidget(self.status, 1)
        foot.addWidget(btn_revert)
        foot.addWidget(btn_cancel)
        foot.addWidget(btn_save)

        main = QVBoxLayout()
        self.page_title = label("", "title")
        self.page_description = label("", "hint")
        main.addWidget(self.page_title)
        main.addWidget(self.page_description)
        main.addWidget(self.pages, 1)
        main.addLayout(foot)

        root = QHBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 16)
        root.setSpacing(20)
        root.addLayout(side)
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
        current = max(0, self.nav.currentRow())
        while self.pages.count():
            old = self.pages.widget(0)
            self.pages.removeWidget(old)
            old.setParent(None)
            old.deleteLater()
        for page in (self._page_session(), self._page_overlays(), self._page_bindings(),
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
            elif isinstance(widget, (QComboBox, AnchorPicker)):
                widget.currentIndexChanged.connect(self._mark_dirty)
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox, QSlider)):
                widget.valueChanged.connect(self._mark_dirty)
            elif isinstance(widget, QLineEdit):
                widget.textChanged.connect(self._mark_dirty)
            elif isinstance(widget, (KeyCaptureButton, PadCaptureButton)):
                widget.changed.connect(self._mark_dirty)

    def _navigate(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        self.page_title.setText(self.page_specs[index][0])
        self.page_description.setText(self.page_specs[index][1])

    def _mark_dirty(self, *args) -> None:
        if not hasattr(self, "btn_save"):
            return  # pages en cours de construction
        dirty = self.collect() != self.cfg
        self.btn_save.setEnabled(dirty)
        self.btn_revert.setEnabled(dirty)
        self.status.setText("Modifications non enregistrées" if dirty else "")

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

    def _page_session(self) -> QWidget:
        self.session_metrics = {}
        metrics = QHBoxLayout()
        metrics.setContentsMargins(0, 0, 0, 0)
        for key, title in (("wins", "Victoires"), ("losses", "Défaites"), ("mmr_delta", "MMR de la session"),
                           ("streak", "Série en cours")):
            value = label("—", "metric")
            self.session_metrics[key] = value
            metrics.addWidget(card(label(title, "hint"), value), 1)
        metric_row = QWidget()
        metric_row.setLayout(metrics)
        self.session_info = label("", "hint")
        self.reset_stats = QPushButton("Réinitialiser les stats de session")
        self.reset_stats.setEnabled(self.on_reset_session is not None)
        self.reset_stats.clicked.connect(self._reset_session)
        self.session_feedback = label("", "ok")
        self.session_feedback.hide()
        reset_row = QHBoxLayout()
        reset_row.addWidget(self.reset_stats)
        reset_row.addWidget(self.session_feedback)
        reset_row.addStretch(1)
        self.g_casual = QCheckBox("Inclure les parties casual dans les statistiques de session")
        self.g_casual.setChecked(bool(self.cfg.get("count_casual", True)))
        return scroll_page(metric_row, self.session_info,
                           card(label("Une nouvelle session", "h2"),
                                label("Tu passes du casual au ranked ? Remets les victoires, défaites, série et "
                                      "progression à zéro, tout de suite. Tes rangs et ton historique sont conservés ; "
                                      "une partie en cours comptera dans la nouvelle session.", "hint"),
                                reset_row),
                           card(label("Parties comptabilisées", "h2"), self.g_casual,
                                label("Décoche pour ne compter que les matchs classés.", "hint")))

    def _refresh_session(self) -> None:
        if not self.session:
            self.session_info.setText("Les statistiques apparaîtront avec l'application en cours d'exécution.")
            self.game_status.setText("")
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
        set_tone(self.game_status, "ok" if connected else "hint")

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
        tabs = self.ov_tabs = QTabWidget()
        for i, (key, title) in enumerate(OVERLAY_LABELS.items()):
            en = QCheckBox("Afficher cet overlay")
            style = QComboBox()
            for st in STYLES:
                style.addItem(STYLE_LABELS[st], st)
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
            w = {"enabled": en, "anchor": anchor, "x": x, "y": y, "scale": scale, "style": style,
                 "opacity": opacity}
            self.ov_widgets[key] = w
            self._set_overlay_form(key, self.cfg["overlays"][key])
            anchor_name.setText(ANCHOR_LABELS[anchor.currentData()])
            for wd in (anchor, x, y, scale, style, opacity):
                sig = wd.currentIndexChanged if isinstance(wd, (QComboBox, AnchorPicker)) else wd.valueChanged
                sig.connect(lambda *_a, k=key: self._live_preview(k))

            prev = QPushButton("Aperçu")
            prev.setToolTip("Affiche l'overlay quelques secondes avec de fausses données ; il suit tes réglages")
            prev.clicked.connect(lambda _=False, k=key: self._preview(k))
            defaults = QPushButton("Valeurs par défaut")
            defaults.clicked.connect(lambda _=False, k=key: self._set_overlay_form(k, config_mod.DEFAULTS["overlays"][k]))
            head = QHBoxLayout()
            head.addWidget(en, 1)
            head.addWidget(defaults)
            head.addWidget(prev)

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

            body = QWidget()
            body.setObjectName("plain")
            grid = QGridLayout(body)
            grid.setContentsMargins(0, 6, 0, 0)
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(14)
            grid.setColumnMinimumWidth(0, 70)
            grid.addWidget(label("Style", "hint"), 0, 0)
            grid.addWidget(style, 0, 1)
            grid.addWidget(label("Position", "hint"), 1, 0, Qt.AlignTop)
            grid.addLayout(position, 1, 1)
            grid.addWidget(label("Taille", "hint"), 2, 0)
            grid.addLayout(slider_row(scale, "%"), 2, 1)
            grid.addWidget(label("Opacité", "hint"), 3, 0)
            grid.addLayout(slider_row(opacity, "%"), 3, 1)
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
        intro = label("« Compact » et « Minimal » tiennent sur une ligne pour ne pas gêner le jeu. Clique sur une case "
                      "de la grille pour placer l'overlay ; « Aperçu » le montre par-dessus ton écran, même sans le jeu.",
                      "hint")
        return scroll_page(intro, tabs, card(row))

    def _set_overlay_form(self, key: str, c: dict) -> None:
        w = self.ov_widgets[key]
        w["enabled"].setChecked(bool(c.get("enabled", True)))
        w["style"].setCurrentIndex(STYLES.index(c.get("style")) if c.get("style") in STYLES else 0)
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
        data_row.addStretch(1)
        note = label("Le port doit correspondre à « Port » dans TAStatsAPI.ini (49123 par défaut). Le port et le "
                     "fichier log s'appliquent au prochain démarrage de l'app ; le reste est immédiat.", "hint")
        return scroll_page(card(label("Affichage", "h2"), self.g_focus, display),
                           card(label("Connexion au jeu", "h2"), game, note), card(data_row))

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
        return {k: {"anchor": w["anchor"].currentData(), "x": w["x"].value(), "y": w["y"].value(),
                    "scale": w["scale"].value() / 100.0, "style": w["style"].currentData(),
                    "opacity": w["opacity"].value() / 100.0} for k, w in self.ov_widgets.items()}

    def _preview(self, key: str) -> None:
        self._previewing = key
        self.on_preview(PREVIEW_FOR[key], self._layout_from_form())

    def _live_preview(self, key: str) -> None:
        if getattr(self, "_previewing", None) == key:
            self.on_preview(PREVIEW_FOR[key], self._layout_from_form())

    def _browse_log(self) -> None:
        start = self.g_log.text() or str(config_mod.default_launch_log() or "")
        path, _ = QFileDialog.getOpenFileName(self, "Launch.log de Rocket League", start, "Log (*.log)")
        if path:
            self.g_log.setText(path)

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
                                      style=w["style"].currentData(), opacity=w["opacity"].value() / 100.0)
        cfg["postgame_seconds"] = self.postgame_secs.value()
        for a, w in self.bind_widgets.items():
            cfg["bindings"][a] = {"key": w["key"].vk, "key_label": w["key"].key_label, "pad": w["pad"].pad,
                                  "mode": w["mode"].currentData()}
        cfg["remote_mmr"].update(enabled=self.rm_enabled.isChecked(), url=self.rm_url.text().strip(),
                                 api_key=self.rm_key.text().strip())
        cfg.setdefault("tracker_mmr", {}).update(enabled=self.tr_enabled.isChecked(),
                                                 api_key=self.tr_key.text().strip())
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
