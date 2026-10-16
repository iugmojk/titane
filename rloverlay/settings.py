"""Fenêtre de paramètres (séparée des overlays) : overlays, positions, touches clavier / manette,
serveur MMR, options générales. Les changements s'appliquent à l'enregistrement."""

from __future__ import annotations

import copy
import threading
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout,
    QWidget, QTabWidget,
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
            if (kind, val) == ("button", 14):
                self._timer.stop()
                self.setText("Pavé tactile réservé au freeplay")
                return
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
        self.setWindowTitle(f"{APP_NAME} — Paramètres")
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
        self.pages = QStackedWidget()
        page_specs = (("Session", "Tes statistiques, à ton rythme", self._page_session()),
                      ("Affichage", "Un overlay discret, à ta place", self._page_overlays()),
                      ("Raccourcis", "Clavier et manette", self._page_bindings()),
                      ("Rangs des joueurs", "Les rangs de tes adversaires", self._page_remote()),
                      ("Avancé", "Écran et connexion au jeu", self._page_general()))
        for name, description, page in page_specs:
            nav.addItem(QListWidgetItem(name))
            self.pages.addWidget(page)

        side = QVBoxLayout()
        side.addWidget(label("RLOVERLAY", "brand"))
        side.addSpacing(10)
        side.addWidget(nav)
        side.addStretch(1)
        side.addWidget(label(f"Version {__version__}", "hint"))

        self.status = label("", "hint")
        btn_cancel = QPushButton("Fermer")
        btn_cancel.clicked.connect(self.close)
        btn_save = self.btn_save = QPushButton("Enregistrer")
        btn_save.setObjectName("primary")
        btn_save.clicked.connect(self._save)
        btn_save.setEnabled(False)
        foot = QHBoxLayout()
        foot.addWidget(self.status, 1)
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

        def navigate(index):
            self.pages.setCurrentIndex(index)
            self.page_title.setText(page_specs[index][0])
            self.page_description.setText(page_specs[index][1])

        nav.currentRowChanged.connect(navigate)
        nav.setCurrentRow(0)
        for widget in self.findChildren(QWidget):
            if isinstance(widget, QCheckBox):
                widget.toggled.connect(self._mark_dirty)
            elif isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(self._mark_dirty)
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                widget.valueChanged.connect(self._mark_dirty)
            elif isinstance(widget, QLineEdit):
                widget.textChanged.connect(self._mark_dirty)
            elif isinstance(widget, (KeyCaptureButton, PadCaptureButton)):
                widget.changed.connect(self._mark_dirty)

        self._session_timer = QTimer(self)
        self._session_timer.timeout.connect(self._refresh_session)
        self._session_timer.start(1000)
        self._refresh_session()

        self._pad_timer = QTimer(self)
        self._pad_timer.timeout.connect(self._refresh_pads)
        self._pad_timer.start(100)
        self._refresh_pads()

    # --- pages ---------------------------------------------------------------------------------

    def _page_session(self) -> QWidget:
        self.session_metrics = {}
        metrics = QHBoxLayout()
        for key, title in (("wins", "Victoires"), ("losses", "Défaites"), ("mmr_delta", "MMR de la session")):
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
        self.g_casual = QCheckBox("Inclure les parties casual dans les statistiques de session")
        self.g_casual.setChecked(bool(self.cfg.get("count_casual", True)))
        return scroll_page(metric_row, self.session_info,
                           card(label("Une nouvelle session", "h2"),
                                label("Tu passes du casual au ranked ? Remets les victoires, défaites, séries et "
                                      "la progression de session à zéro. Tes rangs et ton historique sont conservés. "
                                      "Si une partie est en cours, son résultat comptera dans la nouvelle session.", "hint"),
                                self.reset_stats, self.session_feedback),
                           card(label("Parties comptabilisées", "h2"), self.g_casual,
                                label("Décoche cette option pour compter uniquement les matchs classés. "
                                      "Le bouton de remise à zéro agit immédiatement ; les réglages "
                                      "s'appliquent avec « Enregistrer ».", "hint")))

    def _refresh_session(self) -> None:
        if not self.session:
            self.session_info.setText("Les statistiques apparaîtront avec l'application en cours d'exécution.")
            return
        state = self.session()
        for key, widget in self.session_metrics.items():
            value = state.get(key)
            widget.setText("—" if value is None else f"{value:+d}" if key == "mmr_delta" else str(value))
        st = state.get("streak") or {}
        streak = f" · Série : {st['count']} {'victoires' if st.get('type') == 'W' else 'défaites'}" if st.get("count") else ""
        self.session_info.setText(f"{state.get('playlist', 'Mode inconnu')}{streak} · "
                                  f"{'Jeu connecté' if state.get('connected') else 'En attente du jeu'}")

    def _reset_session(self) -> None:
        if self.on_reset_session:
            self.on_reset_session()
            self._refresh_session()
            self.session_feedback.setText("Nouvelle session démarrée · historique conservé")

    def _mark_dirty(self, *args) -> None:
        dirty = self.collect() != self.cfg
        self.btn_save.setEnabled(dirty)
        self.status.setText("Modifications non enregistrées" if dirty else "")

    def _page_overlays(self) -> QWidget:
        self.ov_widgets: dict[str, dict] = {}
        tabs = QTabWidget()
        tabs.setMinimumHeight(350)
        for key, title in OVERLAY_LABELS.items():
            c = self.cfg["overlays"][key]
            en = QCheckBox("Activé")
            en.setChecked(bool(c.get("enabled", True)))
            anchor = QComboBox()
            for a in ANCHORS:
                anchor.addItem(ANCHOR_LABELS[a], a)
            anchor.setCurrentIndex(max(0, ANCHORS.index(c.get("anchor", "top-right"))
                                       if c.get("anchor") in ANCHORS else 0))
            x, y = QSpinBox(), QSpinBox()
            for sb, v in ((x, c.get("x", 0)), (y, c.get("y", 0))):
                sb.setRange(-2000, 2000)
                sb.setSuffix(" px")
                sb.setValue(int(v))
            scale = QSpinBox()
            scale.setRange(50, 200)
            scale.setSingleStep(5)
            scale.setSuffix(" %")
            scale.setValue(int(round(float(c.get("scale", 1.0)) * 100)))
            style = QComboBox()
            for st in STYLES:
                style.addItem(STYLE_LABELS[st], st)
            style.setCurrentIndex(STYLES.index(c.get("style")) if c.get("style") in STYLES else 0)
            opacity = QSpinBox()
            opacity.setRange(15, 100)
            opacity.setSingleStep(5)
            opacity.setSuffix(" %")
            opacity.setValue(int(round(float(c.get("opacity", 1.0)) * 100)))
            prev = QPushButton("Aperçu")
            prev.clicked.connect(lambda _=False, k=key: self._preview(k))
            w = {"enabled": en, "anchor": anchor, "x": x, "y": y, "scale": scale, "style": style,
                 "opacity": opacity}
            self.ov_widgets[key] = w
            for wd in (anchor, x, y, scale, style, opacity):
                sig = wd.currentIndexChanged if isinstance(wd, QComboBox) else wd.valueChanged
                sig.connect(lambda *_a, k=key: self._live_preview(k))

            head = QHBoxLayout()
            head.addWidget(label(title, "h2"), 1)
            head.addWidget(en)
            head.addWidget(prev)
            grid = QGridLayout()
            grid.setHorizontalSpacing(10)
            grid.addWidget(label("Style", "hint"), 0, 0)
            grid.addWidget(style, 0, 1, 1, 3)
            grid.addWidget(label("Position", "hint"), 1, 0)
            grid.addWidget(anchor, 1, 1, 1, 3)
            grid.addWidget(label("Décalage X", "hint"), 2, 0)
            grid.addWidget(x, 2, 1)
            grid.addWidget(label("Décalage Y", "hint"), 2, 2)
            grid.addWidget(y, 2, 3)
            grid.addWidget(label("Taille", "hint"), 3, 0)
            grid.addWidget(scale, 3, 1)
            grid.addWidget(label("Opacité", "hint"), 3, 2)
            grid.addWidget(opacity, 3, 3)
            tabs.addTab(card(head, grid), title)

        self.postgame_secs = QSpinBox()
        self.postgame_secs.setRange(5, 120)
        self.postgame_secs.setSuffix(" s")
        self.postgame_secs.setValue(int(self.cfg.get("postgame_seconds", 25)))
        row = QHBoxLayout()
        row.addWidget(label("Durée de l'écran de fin de partie", "h2"), 1)
        row.addWidget(self.postgame_secs)
        intro = label("Choisis le style, la place et l'opacité de chaque overlay. « Compact » et « Minimal » tiennent "
                      "sur une ligne pour ne pas gêner le jeu. « Aperçu » affiche l'overlay quelques secondes par-dessus "
                      "ton écran avec de fausses données, même sans le jeu, et suit tes réglages en direct.", "hint")
        return scroll_page(intro, tabs, card(row))

    def _page_bindings(self) -> QWidget:
        self.bind_widgets: dict[str, dict] = {}
        cards = []
        hints = {
            "players": "Montre les joueurs, leur MMR et ton bilan contre eux. Par défaut : Tab, "
                       "comme le tableau des scores du jeu.",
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
            row = QHBoxLayout()
            row.addWidget(key, 2)
            row.addWidget(pad, 3)
            row.addWidget(clear_pad)
            mrow = QHBoxLayout()
            mrow.addWidget(label("Mode", "hint"))
            mrow.addWidget(mode, 1)
            mrow.addStretch(1)
            cards.append(card(label(title, "h2"), label(hints[action], "hint"), row, mrow))
        self.pad_status = label("", "hint")
        info = label("Touche : clique sur ⌨ puis appuie sur la touche (Échap annule, Suppr efface). "
                     "Manette : clique sur 🎮 puis appuie sur le bouton. La DualSense est lue en passif, "
                     "comme le fait Rocket League : rien n'est envoyé à la manette.", "hint")
        return scroll_page(card(label("Pavé tactile · freeplay uniquement", "h2"),
                                label("Un appui affiche ou masque l'overlay de session en freeplay. "
                                      "Le pavé tactile n'agit sur aucun overlay en match, à la fin "
                                      "d'une partie ou dans les menus.", "hint")), info, self.pad_status, *cards)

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
        show.toggled.connect(lambda on: self.rm_key.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        test = QPushButton("Tester la connexion")
        test.clicked.connect(self._test_remote)
        self.rm_result = label("", "hint")
        grid = QGridLayout()
        grid.addWidget(label("Adresse", "hint"), 0, 0)
        grid.addWidget(self.rm_url, 0, 1, 1, 2)
        grid.addWidget(label("Clé API", "hint"), 1, 0)
        grid.addWidget(self.rm_key, 1, 1)
        grid.addWidget(show, 1, 2)
        trow = QHBoxLayout()
        trow.addWidget(test)
        trow.addWidget(self.rm_result, 1)
        explain = label(
            "Le MMR des autres joueurs vient du serveur de ton ami, utilisé avec son accord. Il demande une clé "
            "API personnelle (en-tête X-API-Key) : demande-lui la tienne. L'app s'identifie comme « RLOverlay » "
            "et n'envoie qu'une requête groupée quand les joueurs de la partie changent. Sans serveur, l'overlay "
            "affiche ton historique avec ces joueurs.", "hint")
        return scroll_page(card(self.rm_enabled, explain, grid, trow))

    def _page_general(self) -> QWidget:
        self.g_focus = QCheckBox("N'afficher les overlays que quand Rocket League est au premier plan")
        self.g_focus.setChecked(bool(self.cfg.get("only_when_game_focused", True)))
        self.g_screen = QComboBox()
        for i, s in enumerate(QApplication.screens()):
            g = s.geometry()
            self.g_screen.addItem(f"Écran {i + 1} · {g.width()}×{g.height()}{' (principal)' if s == QApplication.primaryScreen() else ''}", i)
        self.g_screen.setCurrentIndex(min(int(self.cfg.get("screen_index", 0)), self.g_screen.count() - 1))
        self.g_scale = QDoubleSpinBox()
        self.g_scale.setRange(0.5, 2.5)
        self.g_scale.setSingleStep(0.05)
        self.g_scale.setValue(float(self.cfg.get("ui_scale", 1.0)))
        self.g_log = QLineEdit(self.cfg.get("launch_log_path", ""))
        self.g_log.setPlaceholderText(str(config_mod.default_launch_log() or "Détection automatique"))
        browse = QPushButton("Parcourir…")
        browse.clicked.connect(self._browse_log)
        self.g_port = QSpinBox()
        self.g_port.setRange(1024, 65535)
        self.g_port.setValue(int(self.cfg.get("statsapi_port", 49123)))
        grid = QGridLayout()
        grid.addWidget(label("Écran des overlays", "hint"), 0, 0)
        grid.addWidget(self.g_screen, 0, 1, 1, 2)
        grid.addWidget(label("Taille générale", "hint"), 1, 0)
        grid.addWidget(self.g_scale, 1, 1)
        grid.addWidget(label("Launch.log", "hint"), 2, 0)
        grid.addWidget(self.g_log, 2, 1)
        grid.addWidget(browse, 2, 2)
        grid.addWidget(label("Port de l'API de stats", "hint"), 3, 0)
        grid.addWidget(self.g_port, 3, 1)
        data = QPushButton("Ouvrir le dossier des données")
        data.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(config_mod.data_dir()))))
        note = label("Le port doit correspondre à « Port » dans TAStatsAPI.ini (49123 par défaut). Le port et le "
                     "fichier log s'appliquent au prochain démarrage de l'app ; le reste est immédiat.", "hint")
        return scroll_page(card(self.g_focus), card(grid, note), card(data))

    # --- actions -------------------------------------------------------------------------------

    def _refresh_pads(self) -> None:
        # Windows garde une manette Bluetooth appairée « présente » même éteinte : seul un appui
        # prouve qu'elle est vraiment lue. On affiche donc les boutons enfoncés en direct.
        if not self.pad_count():
            self.pad_status.setText("Aucune manette vue par Windows (branche-la ou connecte-la en Bluetooth).")
            return
        pressed = self.pad_poll()
        if pressed:
            names = ", ".join(binding_label({k: v}) for k, v in sorted(pressed))
            self.pad_status.setText(f"🎮 Manette lue · bouton enfoncé : {names}")
        else:
            self.pad_status.setText("Manette connue de Windows · appuie sur un bouton pour vérifier qu'elle est "
                                    "bien lue (une manette éteinte reste « connue » si elle est appairée).")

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

    def _set_result(self, text: str, kind: str) -> None:
        self.rm_result.setText(text)
        self.rm_result.setObjectName(kind)
        self.rm_result.style().unpolish(self.rm_result)
        self.rm_result.style().polish(self.rm_result)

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
        cfg.update(count_casual=self.g_casual.isChecked(), only_when_game_focused=self.g_focus.isChecked(),
                   screen_index=self.g_screen.currentData() or 0, ui_scale=round(self.g_scale.value(), 2),
                   launch_log_path=self.g_log.text().strip(), statsapi_port=self.g_port.value())
        return cfg

    def _save(self) -> None:
        self.cfg = self.collect()
        self.on_save(copy.deepcopy(self.cfg))
        self.btn_save.setEnabled(False)
        self.status.setText("Enregistré ✓")
        QTimer.singleShot(2500, self._mark_dirty)
