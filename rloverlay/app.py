"""Application : relie les sources (API de stats, Launch.log, MMR distant, manettes) au moteur, pousse son état
vers l'overlay toutes les 80 ms et gère les fenêtres, l'icône de notification, les sauvegardes et l'historique.

Fenêtres : windows.py ; menu de l'icône : tray.py ; commandes sans interface (--report, --lag-data) : cli.py.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QApplication

from . import APP_NAME, __version__
from . import applog, autostart, backup, sessioncard
from .applog import log, swallowed
from . import config as config_mod
from .bindings import BindingTracker
from .chime import Chime
from .cli import report_cli, rl_config_dir
from .engine import Engine
from .export import write_export
from .gamepad import Gamepads
from .lagreport import write_lag_data, write_report
from .launchlog import LogTailer
from .luma import LumaLink
from .music import MusicWatcher
from .replays import ReplayWatcher, replay_dirs
from .ranks import RankTable, find_rank_icons
from .remote_mmr import RemoteMmr
from .statsapi import StatsApiClient
from .store import Store
from .settings import SettingsWindow
from .stats import build_stats
from .sysprobe import Probe, machine_info
from .tray import Tray
from .webserver import StatsServer
from .windows import OverlayWindow, StatsWindow, make_icon
from .winutil import game_focused, key_down

MACHINE_CHECK_MS = 15 * 60 * 1000
BACKUP_CHECK_MS = 60 * 60 * 1000
PROJECT_RANKS_DIR = Path(__file__).resolve().parent.parent / "ranks"


class App:
    def __init__(self, args: argparse.Namespace, log_file: Path | None = None):
        self.args = args
        self.log_file = log_file or config_mod.data_dir() / "logs" / applog.LOG_NAME
        self.cfg = config_mod.load()
        if args.port:
            self.cfg["statsapi_port"] = args.port
        ddir = config_mod.data_dir()
        self.notes: list[str] = []  # messages du démarrage, montrés une fois l'icône posée
        try:
            restored = backup.apply_pending_restore(ddir)
        except backup.BackupError as e:
            log.error("Restauration annulée : %s", e)
            self.notes.append(f"Restauration annulée : {e}. L'historique actuel est gardé.")
        else:
            if restored:
                log.info("Historique restauré depuis %s", restored.name)
                self.notes.append(f"Historique restauré depuis {restored.name}. L'ancien est gardé dans backups.")
        self.store = Store(ddir / "history.db")
        self.backup_problem: str | None = None  # écrit par le thread de sauvegarde, lu par le timer lent
        self._shown_backup_problem: str | None = None
        self.ranks = RankTable.load(ddir / "ranks.json")
        self.rank_icon_files = find_rank_icons(ddir / "ranks", PROJECT_RANKS_DIR)
        self.rank_icons = {t: QUrl.fromLocalFile(str(f)).toString() for t, f in self.rank_icon_files.items()}

        self.ddir = ddir
        self.remote = None
        self.probe = Probe()
        self.engine = Engine(self.store, self.ranks, self.cfg, remote=None, probe=self.probe)
        self.engine.on_goal = LumaLink(self.cfg).on_goal
        self.music = MusicWatcher(self.cfg, self.engine.in_match, self.engine.on_music)
        self._make_remote(start=False)

        log_path = Path(args.log) if args.log else (
            Path(self.cfg["launch_log_path"]) if self.cfg["launch_log_path"] else config_mod.default_launch_log())
        self.log_path = log_path
        self.tailer = LogTailer(log_path, self.engine.on_log_event) if log_path else None
        # Replays sauvegardés : boost, vitesse et placement des parties qui en ont un
        self.replays = ReplayWatcher(self.store, replay_dirs(log_path) if self.cfg.get("replay_stats", True) else [])
        self.stats = StatsApiClient(self.cfg["statsapi_host"], int(self.cfg["statsapi_port"]),
                                    self.engine.on_stats_event, self.engine.on_stats_status, self.engine.on_hitch)

        self.window = OverlayWindow(int(self.cfg.get("screen_index", 0)), float(self.cfg.get("ui_scale", 1.0)))
        self.hidden = False          # « Masquer / afficher tout »
        self.preview = args.show_always
        self.pads = Gamepads()
        self.tracker = BindingTracker()
        self.settings_win: SettingsWindow | None = None
        self.stats_win: StatsWindow | None = None
        self.stats_server = StatsServer(int(self.cfg.get("stats_port", 8791)), self._stats_data, self.rank_icon_files)
        self._demo: tuple[str, dict, float] | None = None  # aperçu demandé par les paramètres
        self._base: dict | None = None
        self._last_push: dict | None = None
        self._last_json = ""
        self._shown = False
        # Carillon quand l'objectif de session est atteint ; (objectif, atteint) vu au tick précédent
        try:
            self.chime: Chime | None = Chime(ddir / "chime.wav")
        except Exception:  # QtMultimedia indisponible, dossier protégé… : l'app reste muette
            swallowed("Carillon")
            self.chime = None
        self._goal_seen: tuple | None = None

        self.tray = Tray(self)
        for note in self.notes:
            self.tray.message(note)
        if not self.log_path:
            self.tray.message("Launch.log introuvable : ouvre Rocket League une fois, "
                              "ou indique son chemin dans la configuration.")
        self.fast = QTimer()
        self.fast.timeout.connect(self._fast_tick)
        self.fast.start(80)
        self.slow = QTimer()
        self.slow.timeout.connect(self.engine.tick)
        self.slow.timeout.connect(self._show_backup_status)
        self.slow.start(1000)
        # Config du PC et du jeu, gardée à chaque changement pour relier le lag à un pilote, un réglage…
        self.machine = QTimer()
        self.machine.timeout.connect(self._record_machine)
        self.machine.start(MACHINE_CHECK_MS)
        # Copie quotidienne de l'historique (vérifiée toutes les heures : l'app peut tourner plusieurs jours)
        self.backups = QTimer()
        self.backups.timeout.connect(self._backup)
        self.backups.start(BACKUP_CHECK_MS)
        # Dashboard demandé par le veilleur au lancement du jeu (option « Ouvrir aussi ce Dashboard »)
        self.dashboard_event = autostart.event(autostart.DASHBOARD_EVENT)
        self.requests = QTimer()
        self.requests.timeout.connect(self._check_requests)
        self.requests.start(500)

    # ------------------------------------------------------------------------------------------

    def start(self) -> None:
        if self.tailer:
            self.tailer.start()
        self.probe.start()
        self.music.start()
        self.replays.start()
        self.stats.start()
        self.stats_server.start()
        self._record_machine()
        self._backup()
        if self.remote:
            self.remote.start()
        if self.cfg.get("open_with_game"):
            self._sync_autostart()  # projet déplacé, venv recréé : la commande inscrite est remise à jour
        if self.args.settings:
            self.open_settings()

    def _make_remote(self, start: bool = True) -> None:
        if self.remote is not None:
            self.remote.stop()
        r, t = self.cfg["remote_mmr"], self.cfg.get("tracker_mmr") or {}
        self.remote = None
        if (r.get("enabled") and r.get("url")) or (t.get("enabled") and t.get("api_key")):
            self.remote = RemoteMmr(dict(r), self.ddir / "remote_sample.json", self.engine.on_remote_result,
                                    tracker=dict(t))
            if start:
                self.remote.start()
        self.engine.remote = self.remote
        self.engine.remote_error = None

    def apply_config(self, new: dict) -> None:
        """Appelé par la fenêtre de paramètres. Le dict est modifié sur place : le moteur le partage."""
        old_remote = (dict(self.cfg["remote_mmr"]), dict(self.cfg.get("tracker_mmr") or {}))
        old_screen, old_scale = self.cfg.get("screen_index"), self.cfg.get("ui_scale")
        old_autostart = bool(self.cfg.get("open_with_game"))
        self.cfg.clear()
        self.cfg.update(new)
        config_mod.save(self.cfg)
        if (dict(self.cfg["remote_mmr"]), dict(self.cfg.get("tracker_mmr") or {})) != old_remote:
            self._make_remote()
        if self.cfg.get("ui_scale") != old_scale:
            self.window.view.setZoomFactor(float(self.cfg.get("ui_scale", 1.0)))
        if self.cfg.get("screen_index") != old_screen:
            self.window.place(int(self.cfg.get("screen_index", 0)))
        if bool(self.cfg.get("open_with_game")) != old_autostart:
            self._sync_autostart()
        for action, b in self.cfg["bindings"].items():
            if b.get("mode") != "toggle" and action != "hide_all":
                self.tracker.set(action, False)
        with self.engine.lock:
            self.engine._touch(derived=True)

    def _record_machine(self) -> None:
        def run() -> None:
            try:
                self.store.add_machine_snapshot(machine_info(rl_config_dir(self.log_path)))
            except Exception:  # une mesure ratée ne doit jamais gêner l'app
                swallowed("Config du PC")
        threading.Thread(target=run, daemon=True, name="Machine").start()

    def _backup(self) -> None:
        def run() -> None:
            try:
                written = backup.daily_backup(self.store, self.ddir / "backups")
            except Exception as e:  # disque plein, dossier protégé, copie abîmée… : l'app continue
                log.error("Sauvegarde impossible : %s", e, exc_info=not isinstance(e, backup.BackupError))
                self.backup_problem = f"Sauvegarde du jour impossible : {e}"
            else:
                self.backup_problem = None
                if written:
                    log.info("Sauvegarde vérifiée : %s", written.name)
        threading.Thread(target=run, daemon=True, name="Backup").start()

    def _show_backup_status(self) -> None:
        if self.backup_problem != self._shown_backup_problem:
            self._shown_backup_problem = self.backup_problem
            self.tray.show_backup_problem(self.backup_problem)

    def _sync_autostart(self) -> None:
        try:
            autostart.sync(bool(self.cfg.get("open_with_game")))
        except OSError as e:
            self.tray.message(f"Ouverture avec Rocket League : réglage impossible ({e}).")

    def open_settings(self) -> None:
        if self.settings_win is None:
            self.settings_win = SettingsWindow(
                self.cfg, on_save=self.apply_config, on_preview=self.preview_layout,
                pad_poll=lambda: self.pads.pressed, pad_count=lambda: self.pads.connected,
                account=lambda: self.engine.account, icon=make_icon(),
                session=self.engine.session_summary, on_reset_session=self.engine.reset_session,
                on_open_stats=self.open_stats_web, dashboard=lambda: self._base,
                on_export=lambda path: write_export(path, self.store, self.ranks),
                on_report=lambda path: write_report(path, self.store, rl_config_dir(self.log_path)),
                on_lag_data=lambda path: write_lag_data(path, self.store),
                on_session_card=self.save_session_card, on_chime_test=self.play_chime,
                rank_icons=self.rank_icon_files, toggles=(self.tray.act_hide, self.tray.act_preview))
        self.settings_win.show()
        self.settings_win.raise_()
        self.settings_win.activateWindow()

    def _check_requests(self) -> None:
        if autostart.fired(self.dashboard_event):
            self.open_dashboard_on_side_screen()

    def open_dashboard_on_side_screen(self) -> None:
        """Dashboard centré sur le 2e écran : sur l'écran du jeu, il passerait derrière Rocket League (Windows ne
        laisse pas une appli d'arrière-plan prendre le premier plan)."""
        self.open_settings()
        primary = QGuiApplication.primaryScreen()
        side = next((s for s in QGuiApplication.screens() if s is not primary), None)
        if side is None:
            return
        win = self.settings_win
        if win.isMaximized() or win.isMinimized():
            win.showNormal()
        area = side.availableGeometry()
        frame = win.frameGeometry()
        win.move(area.center().x() - frame.width() // 2, area.center().y() - frame.height() // 2)
        win.raise_()

    def save_session_card(self) -> Path | None:
        """Carte de la session en PNG : enregistrée dans Téléchargements, copiée et ouverte. None sans partie."""
        account, since, pl, casual = self.engine.session_scope()
        data = sessioncard.card_data(self.store, self.ranks, account or self.store.last_account(), since, pl, casual)
        if data is None:
            self.tray.message("Aucune partie terminée dans cette session : la carte attendra.")
            return None
        icon = self.rank_icon_files.get(str(data["rank"]["tier"])) if data["rank"] else None
        img = sessioncard.render(data, icon)
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation) or Path.home())
        path = folder / sessioncard.default_name()
        img.save(str(path), "PNG")
        QApplication.clipboard().setImage(img)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        return path

    def session_card_from_tray(self) -> None:
        path = self.save_session_card()
        if path is not None:
            self.tray.message(f"Carte de session copiée : colle-la où tu veux. Fichier : {path.name}, "
                                            f"dans {path.parent.name}.")

    def open_stats(self) -> None:
        if self.stats_win is None:
            self.stats_win = StatsWindow(self._stats_data)
        else:
            self.stats_win.refresh()
        self.stats_win.show()
        self.stats_win.raise_()
        self.stats_win.activateWindow()

    def open_stats_web(self) -> None:
        QDesktopServices.openUrl(QUrl(self.stats_server.url))

    def _stats_data(self) -> dict:
        # Sans le jeu lancé, le dernier compte vu suffit
        account = self.engine.account or self.store.last_account()
        return {**build_stats(self.store, self.ranks, account), "rank_icons": self.rank_icons}

    def _check_goal(self, goal: dict | None) -> None:
        """Carillon au moment où l'objectif est atteint : pas au démarrage, ni quand on vient de le changer."""
        key = (goal["kind"], goal["target"]) if goal else None
        done = bool(goal and goal["done"])
        if self._goal_seen == (key, False) and done:
            self.play_chime()
        self._goal_seen = (key, done)

    def play_chime(self, volume: float | None = None) -> None:
        """Carillon au volume réglé, ou à `volume` (bouton « Écouter » des paramètres, même carillon coupé)."""
        c = self.cfg.get("chime") or {}
        if self.chime is None or (volume is None and not c.get("enabled", True)):
            return
        self.chime.play(c.get("volume", 25) if volume is None else volume)

    def preview_layout(self, demo: str, layout: dict) -> None:
        """Affiche quelques secondes une démo à la position réglée (même sans le jeu)."""
        self._demo = (demo, layout, time.monotonic() + 6)

    def stop(self) -> None:
        self.stats.stop()
        self.probe.stop()
        self.music.stop()
        self.replays.stop()
        self.stats_server.stop()
        if self.tailer:
            self.tailer.stop()
        if self.remote:
            self.remote.stop()
        self.store.close()

    def set_hidden(self, v: bool) -> None:
        self.hidden = v
        self.tracker.set("hide_all", v)
        if self.tray.act_hide.isChecked() != v:
            self.tray.act_hide.setChecked(v)

    def _fast_tick(self) -> None:
        focused = self.preview or not self.cfg.get("only_when_game_focused", True) or game_focused()

        pressed = self.pads.poll()
        st = self.tracker.update(self.cfg.get("bindings", {}), key_down, pressed, enabled=focused)
        if st["hide_all"] != self.hidden:
            self.set_hidden(st["hide_all"])
        self.engine.set_flag("players", st["players"])
        self.engine.set_flag("session", st["session"])

        if self.engine.dirty or self._base is None:
            self._base = self.engine.view()
            self._check_goal(self._base.get("goal"))
        state = {**self._base, "show_status": self.preview, "rank_icons": self.rank_icons}
        if self.hidden or not focused:
            state["visible"] = {k: False for k in state["visible"]}
        if self._demo is not None:
            demo, layout, until = self._demo
            if time.monotonic() < until:
                state = {"demo": demo, "layout": layout, "rank_icons": self.rank_icons,
                         "hotkeys": self._base["hotkeys"], "visible": {"demo": True}, "connected": True}
            else:
                self._demo = None
        self._last_push = state

        any_visible = any(state["visible"].values()) or (self.preview and not state["connected"])
        if any_visible and not self._shown:
            self.window.show()
            self._shown = True
        payload = json.dumps(state, ensure_ascii=False)
        if payload != self._last_json or not self.window.pushed_once:
            self.window.push(payload)
            self._last_json = payload
        if not any_visible and self._shown:
            # Laisse le temps à l'animation de disparition avant de cacher la fenêtre
            QTimer.singleShot(400, self._maybe_hide)

    def _maybe_hide(self) -> None:
        s = self._last_push
        if s and not any(s["visible"].values()) and not (self.preview and not s["connected"]):
            self.window.hide()
            self._shown = False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rloverlay", description="Overlay perso pour Rocket League")
    ap.add_argument("--log", help="chemin de Launch.log (sinon détection automatique)")
    ap.add_argument("--port", type=int, help="port de l'API de stats (défaut : config, 49123)")
    ap.add_argument("--show-always", action="store_true", help="afficher même si le jeu n'est pas au premier plan")
    ap.add_argument("--settings", action="store_true", help="ouvrir la fenêtre de paramètres au démarrage")
    ap.add_argument("--lag-data", nargs="?", const="", metavar="CHEMIN",
                    help="exporter toutes les mesures de lag (JSON, dans Téléchargements par défaut) et quitter")
    ap.add_argument("--report", nargs="?", const="", metavar="CHEMIN",
                    help="écrire le rapport de lag (Markdown, dans Téléchargements par défaut) et quitter")
    args = ap.parse_args(argv)
    if args.report is not None:
        return report_cli(args.report)
    if args.lag_data is not None:
        return report_cli(args.lag_data, raw=True)

    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-logging")
    if sys.platform == "win32":
        # Distinct de Python pour l'icône et le regroupement dans la barre des tâches.
        shell32 = ctypes.WinDLL("shell32")
        shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.c_wchar_p]
        shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
        shell32.SetCurrentProcessExplicitAppUserModelID("Carbone.RLOverlay")
    # Signale au veilleur (ouverture avec Rocket League) que l'app tourne déjà. Le handle n'est jamais
    # fermé : le mutex vit jusqu'à la fin du processus.
    autostart.hold_mutex(autostart.APP_MUTEX)
    log_file = applog.setup(config_mod.data_dir() / "logs")
    log.info("Démarrage de %s %s", APP_NAME, __version__)
    qapp = QApplication(sys.argv[:1])
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setApplicationName(APP_NAME)
    qapp.setWindowIcon(make_icon())
    app = App(args, log_file)
    app.start()
    try:
        return qapp.exec()
    finally:
        app.stop()
