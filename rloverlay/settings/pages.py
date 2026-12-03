"""Pages de réglages : affichage, raccourcis, rangs des joueurs (serveurs MMR) et avancé."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Callable
from PySide6.QtCore import QStandardPaths, QTimer, QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLineEdit, QMessageBox, QPushButton,
    QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)
from shiboken6 import isValid

from .. import APP_NAME, backup, config as config_mod, gamemode
from ..config import ACTION_LABELS, ANCHORS, ANCHOR_LABELS, OVERLAY_LABELS, STYLES
from ..gamepad import binding_label
from .theme import PREVIEW_FOR
from .widgets import (
    AnchorPicker, KeyCaptureButton, PadCaptureButton, ResponsiveRow, StylePicker, card, label, scroll_page, set_tone,
    slider_row,
)

LUMA_PROFILE_PREFIX = "Profil Luma pendant la partie : "


def _fill_luma_profiles(combo: QComboBox, keep: str, profiles: list[dict] | None) -> None:
    """Remplit la liste ; `profiles` None = réponse de Luma pas encore arrivée. Garde le choix `keep`.
    Les données ne changent pas d'un remplissage à l'autre : rien ne passe pour une modification."""
    combo.blockSignals(True)
    try:
        combo.clear()
        combo.addItem(LUMA_PROFILE_PREFIX + "ne pas changer", "")
        for p in profiles or []:
            combo.addItem(LUMA_PROFILE_PREFIX + str(p.get("name") or p["id"]), str(p["id"]))
        if keep and combo.findData(keep) < 0:
            combo.addItem(LUMA_PROFILE_PREFIX + keep + ("" if profiles is None else " (Luma fermé)"), keep)
        combo.setCurrentIndex(max(0, combo.findData(keep)))
    finally:
        combo.blockSignals(False)


def _load_luma_profiles(combo: QComboBox, fetch: Callable[[], list[dict]] = gamemode.luma_profiles,
                        poll_ms: int = 100) -> threading.Thread:
    """Lit les profils dans un thread, puis remplit la liste depuis la boucle Qt."""
    box: dict = {}
    th = threading.Thread(target=lambda: box.update(profiles=fetch()), daemon=True, name="Profils Luma")
    th.start()

    def check() -> None:
        if th.is_alive():
            QTimer.singleShot(poll_ms, check)
        elif isValid(combo):  # la page a pu être reconstruite (Annuler) entre-temps
            _fill_luma_profiles(combo, str(combo.currentData() or ""), box.get("profiles") or [])

    QTimer.singleShot(poll_ms, check)
    return th


class SettingsPages:
    """Partie de SettingsWindow : les pages de réglages et leurs actions (voir window.SettingsWindow)."""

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
            defaults.clicked.connect(
                lambda _=False, k=key: self._set_overlay_form(k, config_mod.DEFAULTS["overlays"][k]))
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
        self.rm_url.setPlaceholderText("https://mmr.example.org")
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
            main = " (principal)" if s == QApplication.primaryScreen() else ""
            self.g_screen.addItem(f"Écran {i + 1} · {g.width()}×{g.height()}{main}", i)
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
        if self.on_lag_data is not None:
            lag_data = QPushButton("Mesures brutes du lag…")
            lag_data.setToolTip("Toutes les mesures de lag, seconde par seconde, de toutes tes parties (JSON)")
            lag_data.clicked.connect(self._lag_data)
            data_row.addWidget(lag_data)
        restore = QPushButton("Restaurer une sauvegarde…")
        restore.setToolTip("Remplace l'historique par une des sauvegardes quotidiennes, au prochain démarrage")
        restore.clicked.connect(self._restore)
        data_row.addWidget(restore)
        data_row.addStretch(1)
        self.export_result = label("Exporter : toutes tes parties (score, stats, joueurs, buts), l'évolution du "
                                   "MMR et les pings dans un seul fichier JSON qui s'explique lui-même, prêt à "
                                   "donner à une IA. Ni réglages ni clés API.<br>Rapport de lag : figeages du "
                                   "jeu, charge du PC, pings vers ta box et internet, coupures, sur tout "
                                   "l'historique semaine par semaine, avec les changements de config du PC et du "
                                   "jeu. Ni pseudo ni adresse.<br>Mesures brutes : tout ce qui a été mesuré, "
                                   "seconde par seconde, pour aller plus loin. Rien n'est jamais effacé.", "hint")
        note = label("Le port doit correspondre à « Port » dans TAStatsAPI.ini (49123 par défaut). Le port et le "
                     "fichier log s'appliquent au prochain démarrage de l'app ; le reste est immédiat.", "hint")
        luma_note = label("Demande que Luma tourne avec une scène appliquée. Rien n'est envoyé au jeu.",
                          "hint")
        self.g_music = QCheckBox("Relever la musique écoutée pendant les parties, pour les statistiques")
        self.g_music.setChecked(bool((self.cfg.get("music") or {}).get("enabled", True)))
        music_note = label("Titre et artiste lus par Luma (sessions média de Windows), ou dans la fenêtre de "
                           "Spotify si Luma est fermé, toutes les 5 secondes en partie. Rien ne met en pause ni ne "
                           "change de morceau ; l'historique reste sur ce PC et n'entre pas dans l'export.", "hint")
        self.g_autostart = QCheckBox("Ouvrir RLOverlay quand Rocket League démarre")
        self.g_autostart.setChecked(bool(self.cfg.get("open_with_game", False)))
        autostart_note = label("Un petit veilleur démarre avec Windows et lance l'app à l'ouverture du jeu ; il ne "
                               "la ferme jamais. Il lit seulement la liste des processus, comme le Gestionnaire "
                               "des tâches : rien n'est ouvert ni injecté dans le jeu.", "hint")
        with_game = self.cfg.get("with_game") or {}
        self.g_with_spotify = QCheckBox("Ouvrir aussi Spotify, agrandi sur le 2e écran")
        self.g_with_spotify.setChecked(bool(with_game.get("spotify", False)))
        self.g_with_luma = QCheckBox("Ouvrir aussi Luma")
        self.g_with_luma.setChecked(bool(with_game.get("luma", False)))
        self.g_with_dashboard = QCheckBox("Ouvrir aussi ce Dashboard sur le 2e écran")
        self.g_with_dashboard.setChecked(bool(with_game.get("dashboard", False)))
        self.g_with_lmstudio = QCheckBox("Décharger les modèles de LM Studio")
        self.g_with_lmstudio.setChecked(bool(with_game.get("unload_lmstudio", False)))
        self.g_with_yoru = QCheckBox("Mettre en pause l'upscale manga de Yoru pendant la partie")
        self.g_with_yoru.setChecked(bool(with_game.get("pause_yoru", False)))
        # Profils lus dans Luma en arrière-plan (Luma fermé : Windows met 2 s à refuser la connexion) ; en
        # attendant, et si Luma est fermé, le choix enregistré reste proposé.
        self.g_with_luma_profile = QComboBox()
        _fill_luma_profiles(self.g_with_luma_profile, str(with_game.get("luma_profile") or ""), None)
        _load_luma_profiles(self.g_with_luma_profile)
        for box in (self.g_with_spotify, self.g_with_luma, self.g_with_dashboard, self.g_with_lmstudio,
                    self.g_with_yoru, self.g_with_luma_profile):
            self.g_autostart.toggled.connect(box.setEnabled)
            box.setEnabled(self.g_autostart.isChecked())
        with_game_note = label("À chaque lancement du jeu, même si RLOverlay est déjà ouvert. Avec un seul écran, "
                               "Spotify s'ouvre sans être déplacé. Luma s'ouvre là où tu l'as laissé. LM Studio reste "
                               "ouvert : ses modèles libèrent la mémoire vidéo et se rechargent quand tu "
                               "t'en sers. À la fin de la "
                               "partie, Yoru reprend l'upscale et Luma revient au profil d'avant, sauf si tu en as "
                               "changé entre-temps.",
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
        goal_fields = self._goal_fields()
        tilt_note = label("Un message discret sur l'écran de fin et l'overlay de session. Il s'efface dès que la "
                          "session repart (victoire, MMR qui remonte) ou avec « Nouvelle session ».", "hint")
        return scroll_page(card(label("Session", "h2"), self.g_casual,
                                label("Décoche pour ne compter que les matchs classés.", "hint")),
                           card(label("Objectif de session", "h2"), self.g_goal, goal_fields),
                           card(label("Pause conseillée", "h2"), self.g_tilt, tilt_fields, tilt_note),
                           card(label("Démarrage", "h2"), self.g_autostart, autostart_note,
                                self.g_with_spotify, self.g_with_luma, self.g_with_dashboard, self.g_with_lmstudio,
                                self.g_with_yoru, self.g_with_luma_profile, with_game_note),
                           card(label("Affichage", "h2"), self.g_focus, display),
                           card(label("Connexion au jeu", "h2"), game, note),
                           card(label("Éclairage (Luma)", "h2"), self.g_luma, luma_note),
                           card(label("Musique", "h2"), self.g_music, music_note),
                           card(label("Données", "h2"), data_row, self.export_result))

    def _goal_fields(self) -> QWidget:
        """Objectif de session et carillon : crée self.g_goal (case) et renvoie les champs qu'elle active."""
        goal, chime = self.cfg.get("session_goal") or {}, self.cfg.get("chime") or {}
        self.g_goal = QCheckBox("Me fixer un objectif pour la session")
        self.g_goal.setChecked(bool(goal.get("enabled", False)))
        self.g_goal_kind = QComboBox()
        self.g_goal_kind.addItem("MMR gagné", "mmr")
        self.g_goal_kind.addItem("Victoires", "wins")
        self.g_goal_kind.setCurrentIndex(max(0, self.g_goal_kind.findData(goal.get("kind", "mmr"))))
        self.g_goal_target = QSpinBox()
        self.g_goal_target.setRange(1, 500)
        self.g_goal_target.setMinimumWidth(130)
        self.g_goal_target.setValue(int(goal.get("target", 50)))
        self.g_chime = QCheckBox("Carillon discret quand l'objectif est atteint")
        self.g_chime.setChecked(bool(chime.get("enabled", True)))
        self.g_chime_volume = QSlider(Qt.Horizontal)
        self.g_chime_volume.setRange(5, 100)
        self.g_chime_volume.setSingleStep(5)
        self.g_chime_volume.setValue(int(chime.get("volume", 25)))
        listen = QPushButton("Écouter")
        listen.setEnabled(self.on_chime_test is not None)
        listen.clicked.connect(lambda: self.on_chime_test and self.on_chime_test(self.g_chime_volume.value()))
        volume = slider_row(self.g_chime_volume, "%")
        volume.addWidget(listen)
        fields = QWidget()
        fields.setObjectName("plain")
        grid = QGridLayout(fields)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        what = QHBoxLayout()
        what.setSpacing(8)
        what.addWidget(self.g_goal_kind)
        what.addWidget(self.g_goal_target)
        what.addStretch(1)
        grid.addWidget(label("Objectif", "hint"), 0, 0)
        grid.addLayout(what, 0, 1)
        grid.addWidget(self.g_chime, 1, 0, 1, 2)
        grid.addWidget(label("Volume du carillon", "hint"), 2, 0)
        grid.addLayout(volume, 2, 1)
        grid.addWidget(label("Une jauge sur l'overlay de session et l'écran de fin. Le MMR se compte dans le mode "
                             "suivi ; « Nouvelle session » remet l'objectif à zéro.", "hint"), 3, 0, 1, 2)
        grid.setColumnStretch(1, 1)
        self.g_goal.toggled.connect(fields.setEnabled)
        fields.setEnabled(self.g_goal.isChecked())
        self.g_chime.toggled.connect(self.g_chime_volume.setEnabled)
        self.g_chime_volume.setEnabled(self.g_chime.isChecked())
        return fields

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

    def _lag_data(self) -> None:
        self._save_data("mesures-lag", "Mesures brutes du lag", "JSON (*.json)", self.on_lag_data, "exportée")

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

    def _restore(self) -> None:
        ddir = config_mod.data_dir()
        pending = backup.pending_restore(ddir)
        if pending is not None:
            if QMessageBox.question(self, "Restauration prévue",
                                    f"La sauvegarde {pending.name} sera restaurée au prochain démarrage.\n"
                                    "Annuler cette restauration ?") == QMessageBox.Yes:
                backup.cancel_restore(ddir)
                self.export_result.setText("Restauration annulée : l'historique reste tel quel.")
                set_tone(self.export_result, "ok")
            return
        folder = ddir / "backups"
        path, _ = QFileDialog.getOpenFileName(self, "Restaurer une sauvegarde", str(folder),
                                              "Sauvegarde (history-*.db)")
        if not path:
            return
        if QMessageBox.question(self, "Restaurer une sauvegarde",
                                f"Remplacer tout l'historique par {Path(path).name} ?\n\n"
                                "Les parties jouées depuis cette sauvegarde disparaîtront de l'historique. "
                                "L'historique actuel sera gardé à part dans le dossier backups."
                                ) != QMessageBox.Yes:
            return
        try:
            backup.request_restore(ddir, Path(path))
        except (backup.BackupError, OSError) as e:
            self.export_result.setText(f"Restauration impossible : {e}")
            set_tone(self.export_result, "err")
            return
        self.export_result.setText(f"Restauration de {Path(path).name} prête : quitte RLOverlay (clic droit sur "
                                   "l'icône → Quitter) et relance-le.")
        set_tone(self.export_result, "ok")

    def _test_remote(self) -> None:
        from ..remote_mmr import fetch_players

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
