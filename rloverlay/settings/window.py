"""Fenêtre principale de l'app (séparée des overlays) : accueil en direct (rang, session, dernières parties,
actions rapides), puis les réglages : overlays, positions, touches clavier / manette, serveur MMR, options
générales. Les réglages s'appliquent à l'enregistrement ; les actions de l'accueil, tout de suite.

La fenêtre elle-même : navigation, changements non enregistrés, enregistrement. L'accueil est
dans home.py, les pages de réglages dans pages.py."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Callable
from PySide6.QtCore import QSize, QTimer, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from .. import APP_NAME, __version__
from .theme import NAV_GLYPHS, QSS, glyph_icon
from .widgets import AnchorPicker, KeyCaptureButton, PadCaptureButton, StylePicker, label
from .home import HomePage
from .pages import SettingsPages


class SettingsWindow(HomePage, SettingsPages, QWidget):
    def __init__(self, cfg: dict, *, on_save: Callable[[dict], None], on_preview: Callable[[str, dict], None],
                 pad_poll: Callable[[], set], pad_count: Callable[[], int],
                 account: Callable[[], dict | None], icon=None,
                 session: Callable[[], dict] | None = None, on_reset_session: Callable[[], None] | None = None,
                 on_open_stats: Callable[[], None] | None = None, on_export: Callable[[Path], int] | None = None,
                 on_report: Callable[[Path], int] | None = None,
                 on_lag_data: Callable[[Path], int] | None = None,
                 on_session_card: Callable[[], Path | None] | None = None,
                 on_chime_test: Callable[[float], None] | None = None,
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
        self.on_lag_data = on_lag_data      # (chemin) -> nombre de parties dans les mesures brutes du lag
        self.on_session_card = on_session_card  # () -> image de la session enregistrée, ou None sans partie
        self.on_chime_test = on_chime_test  # (volume en %) -> joue le carillon une fois
        self.dashboard = dashboard          # () -> dernier état de l'overlay (Engine.view), ou None sans le jeu
        self.rank_icons = rank_icons or {}  # tier -> logo de rang fourni par l'utilisateur
        self.toggles = toggles              # actions cochables du menu de l'icône (masquer, toujours afficher)
        self._home_key = None
        self.setWindowTitle(f"{APP_NAME} — Titane")
        if icon is not None:
            self.setWindowIcon(icon)
        assets = Path(__file__).resolve().parent.parent / "assets"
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
        logo_path = Path(__file__).resolve().parent.parent / "assets" / "rloverlay.png"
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
        cfg.setdefault("music", {})["enabled"] = self.g_music.isChecked()
        cfg.setdefault("with_game", {}).update(spotify=self.g_with_spotify.isChecked(),
                                               luma=self.g_with_luma.isChecked(),
                                               dashboard=self.g_with_dashboard.isChecked(),
                                               unload_lmstudio=self.g_with_lmstudio.isChecked(),
                                               pause_yoru=self.g_with_yoru.isChecked(),
                                               luma_profile=self.g_with_luma_profile.currentData() or "")
        cfg.setdefault("session_goal", {}).update(enabled=self.g_goal.isChecked(),
                                                  kind=self.g_goal_kind.currentData() or "mmr",
                                                  target=self.g_goal_target.value())
        cfg.setdefault("chime", {}).update(enabled=self.g_chime.isChecked(), volume=self.g_chime_volume.value())
        cfg.setdefault("tilt", {}).update(enabled=self.g_tilt.isChecked(), losses=self.g_tilt_losses.value(),
                                          mmr_drop=self.g_tilt_drop.value())
        cfg.update(count_casual=self.g_casual.isChecked(), only_when_game_focused=self.g_focus.isChecked(),
                   open_with_game=self.g_autostart.isChecked(),
                   screen_index=self.g_screen.currentData() or 0, ui_scale=round(self.g_scale.value() / 100, 2),
                   launch_log_path=self.g_log.text().strip(), statsapi_port=self.g_port.value())
        return cfg

    def _save(self) -> None:
        self.cfg = self.collect()
        self.on_save(copy.deepcopy(self.cfg))
        self.btn_save.setEnabled(False)
        self.status.setText("Enregistré ✓")
        QTimer.singleShot(2500, self._mark_dirty)
