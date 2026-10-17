"""Fenêtre d'overlay (Qt) : transparente, toujours au premier plan, les clics passent au travers.

C'est une fenêtre Windows normale posée au-dessus du jeu : rien n'est injecté dans Rocket League.
Le jeu doit être en mode « Fenêtré sans bordure » (le plein écran exclusif cache toute autre fenêtre).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QVBoxLayout, QWidget

from . import APP_NAME, __version__
from . import config as config_mod
from .bindings import BindingTracker
from .engine import Engine
from .gamepad import Gamepads
from .launchlog import LogTailer
from .ranks import RankTable
from .remote_mmr import RemoteMmr
from .statsapi import StatsApiClient
from .store import Store
from .settings import SettingsWindow
from .winutil import game_focused, key_down

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


PROJECT_RANKS_DIR = Path(__file__).resolve().parent.parent / "ranks"


def load_rank_icons(*folders: Path) -> dict[str, str]:
    """Logos de rang fournis par l'utilisateur : <dossier>/0.png … 22.png (0 = non classé, 22 = SSL).
    Cherchés dans %APPDATA%\\RLOverlay\\ranks puis dans <projet>\\ranks (exclu de git : images de Psyonix).
    Sans eux, l'overlay dessine ses propres badges."""
    folders[0].mkdir(parents=True, exist_ok=True)
    icons: dict[str, str] = {}
    for tier in range(23):
        for folder in folders:
            f = next((folder / f"{tier}.{ext}" for ext in ("png", "webp", "svg", "jpg")
                      if (folder / f"{tier}.{ext}").exists()), None)
            if f is not None:
                icons[str(tier)] = QUrl.fromLocalFile(str(f)).toString()
                break
    return icons


def make_icon() -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.moveTo(32, 3)
    path.lineTo(58, 13)
    path.lineTo(58, 36)
    path.cubicTo(58, 50, 46, 58, 32, 62)
    path.cubicTo(18, 58, 6, 50, 6, 36)
    path.lineTo(6, 13)
    path.closeSubpath()
    p.fillPath(path, QColor("#b06bff"))
    p.setPen(QColor("#ffffff"))
    f = p.font()
    f.setBold(True)
    f.setPixelSize(26)
    p.setFont(f)
    p.drawText(pm.rect().adjusted(0, -2, 0, 0), Qt.AlignCenter, "RL")
    p.end()
    return QIcon(pm)


class OverlayWindow(QWidget):
    def __init__(self, screen_index: int, scale: float):
        super().__init__(None)
        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
            | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet("background: transparent;")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.view = QWebEngineView(self)
        self.view.setAttribute(Qt.WA_TranslucentBackground)
        self.view.setStyleSheet("background: transparent;")
        self.view.page().setBackgroundColor(Qt.transparent)
        self.view.setZoomFactor(scale)
        lay.addWidget(self.view)

        self.ready = False
        self.pushed_once = False
        self.view.loadFinished.connect(self._loaded)
        self.view.load(QUrl.fromLocalFile(str(WEB_DIR / "overlay.html")))

        self.place(screen_index)

    def place(self, screen_index: int) -> None:
        screens = QApplication.screens()
        scr = screens[screen_index] if 0 <= screen_index < len(screens) else QApplication.primaryScreen()
        self.setGeometry(scr.geometry())

    def _loaded(self, ok: bool) -> None:
        self.ready = ok

    def push(self, payload: str) -> None:
        if self.ready:
            self.view.page().runJavaScript(f"window.rlUpdate({payload})")
            self.pushed_once = True


class App:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.cfg = config_mod.load()
        if args.port:
            self.cfg["statsapi_port"] = args.port
        ddir = config_mod.data_dir()
        self.store = Store(ddir / "history.db")
        self.ranks = RankTable.load(ddir / "ranks.json")
        self.rank_icons = load_rank_icons(ddir / "ranks", PROJECT_RANKS_DIR)

        self.ddir = ddir
        self.remote = None
        self.engine = Engine(self.store, self.ranks, self.cfg, remote=None)
        self._make_remote(start=False)

        log_path = Path(args.log) if args.log else (
            Path(self.cfg["launch_log_path"]) if self.cfg["launch_log_path"] else config_mod.default_launch_log())
        self.log_path = log_path
        self.tailer = LogTailer(log_path, self.engine.on_log_event) if log_path else None
        self.stats = StatsApiClient(self.cfg["statsapi_host"], int(self.cfg["statsapi_port"]),
                                    self.engine.on_stats_event, self.engine.on_stats_status)

        self.window = OverlayWindow(int(self.cfg.get("screen_index", 0)), float(self.cfg.get("ui_scale", 1.0)))
        self.hidden = False          # « Masquer / afficher tout »
        self.preview = args.show_always
        self.pads = Gamepads()
        self.tracker = BindingTracker()
        self.settings_win: SettingsWindow | None = None
        self._demo: tuple[str, dict, float] | None = None  # aperçu demandé par les paramètres
        self._base: dict | None = None
        self._last_push: dict | None = None
        self._last_json = ""
        self._shown = False

        self._build_tray()
        self.fast = QTimer()
        self.fast.timeout.connect(self._fast_tick)
        self.fast.start(80)
        self.slow = QTimer()
        self.slow.timeout.connect(self.engine.tick)
        self.slow.start(1000)

    # ------------------------------------------------------------------------------------------

    def start(self) -> None:
        if self.tailer:
            self.tailer.start()
        self.stats.start()
        if self.remote:
            self.remote.start()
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
        self.cfg.clear()
        self.cfg.update(new)
        config_mod.save(self.cfg)
        if (dict(self.cfg["remote_mmr"]), dict(self.cfg.get("tracker_mmr") or {})) != old_remote:
            self._make_remote()
        if self.cfg.get("ui_scale") != old_scale:
            self.window.view.setZoomFactor(float(self.cfg.get("ui_scale", 1.0)))
        if self.cfg.get("screen_index") != old_screen:
            self.window.place(int(self.cfg.get("screen_index", 0)))
        for action, b in self.cfg["bindings"].items():
            if b.get("mode") != "toggle" and action != "hide_all":
                self.tracker.set(action, False)
        with self.engine.lock:
            self.engine._touch(derived=True)

    def open_settings(self) -> None:
        if self.settings_win is None:
            self.settings_win = SettingsWindow(
                self.cfg, on_save=self.apply_config, on_preview=self.preview_layout,
                pad_poll=lambda: self.pads.pressed, pad_count=lambda: self.pads.connected,
                account=lambda: self.engine.account, icon=make_icon(),
                session=self.engine.session_summary, on_reset_session=self.engine.reset_session)
        self.settings_win.show()
        self.settings_win.raise_()
        self.settings_win.activateWindow()

    def preview_layout(self, demo: str, layout: dict) -> None:
        """Affiche quelques secondes une démo à la position réglée (même sans le jeu)."""
        self._demo = (demo, layout, time.monotonic() + 6)

    def stop(self) -> None:
        self.stats.stop()
        if self.tailer:
            self.tailer.stop()
        if self.remote:
            self.remote.stop()
        self.store.close()

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(make_icon())
        self.tray.setToolTip(f"{APP_NAME} {__version__}")
        menu = QMenu()
        act_settings = QAction("Paramètres…")
        act_settings.triggered.connect(self.open_settings)
        menu.addAction(act_settings)
        act_reset = QAction("Réinitialiser les stats de session")
        act_reset.triggered.connect(self.engine.reset_session)
        menu.addAction(act_reset)
        menu.addSeparator()
        self.tray.activated.connect(
            lambda reason: self.open_settings() if reason == QSystemTrayIcon.DoubleClick else None)
        self.act_hide = QAction("Masquer les overlays", checkable=True)
        self.act_hide.toggled.connect(self._set_hidden)
        self.act_preview = QAction("Toujours afficher (même hors du jeu)", checkable=True)
        self.act_preview.setChecked(self.preview)
        self.act_preview.toggled.connect(lambda v: setattr(self, "preview", v))
        act_data = QAction("Ouvrir le dossier des données")
        act_data.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(config_mod.data_dir()))))
        act_cfg = QAction("Ouvrir la configuration")
        act_cfg.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(config_mod.config_path()))))
        act_quit = QAction("Quitter")
        act_quit.triggered.connect(QApplication.quit)
        for a in (self.act_hide, self.act_preview):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(act_data)
        menu.addAction(act_cfg)
        menu.addSeparator()
        menu.addAction(act_quit)
        self._actions = [act_settings, act_reset, act_data, act_cfg, act_quit]  # garder des références
        self.tray.setContextMenu(menu)
        self.tray.show()
        if not self.log_path:
            self.tray.showMessage(APP_NAME, "Launch.log introuvable : ouvre Rocket League une fois, "
                                            "ou indique son chemin dans la configuration.")

    def _set_hidden(self, v: bool) -> None:
        self.hidden = v
        self.tracker.set("hide_all", v)
        if self.act_hide.isChecked() != v:
            self.act_hide.setChecked(v)

    def _fast_tick(self) -> None:
        focused = self.preview or not self.cfg.get("only_when_game_focused", True) or game_focused()

        pressed = self.pads.poll()
        st = self.tracker.update(self.cfg.get("bindings", {}), key_down, pressed, enabled=focused)
        if st["hide_all"] != self.hidden:
            self._set_hidden(st["hide_all"])
        self.engine.set_flag("players", st["players"])
        self.engine.set_flag("session", st["session"])

        if self.engine.dirty or self._base is None:
            self._base = self.engine.view()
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
    args = ap.parse_args(argv)

    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-logging")
    qapp = QApplication(sys.argv[:1])
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setApplicationName(APP_NAME)
    app = App(args)
    app.start()
    try:
        return qapp.exec()
    finally:
        app.stop()
