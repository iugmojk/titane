"""Fenêtres Qt de l'app : l'overlay (transparent, toujours au premier plan, les clics passent au travers) et le
panneau de statistiques. Toutes deux affichent une page de web/ dans un QWebEngineView.

L'overlay est une fenêtre Windows normale posée au-dessus du jeu : rien n'est injecté dans Rocket League.
Le jeu doit être en mode « Fenêtré sans bordure » (le plein écran exclusif cache toute autre fenêtre).
"""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from . import APP_NAME

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
ICON_PATH = Path(__file__).resolve().parent / "assets" / "rloverlay.ico"


def make_icon() -> QIcon:
    return QIcon(str(ICON_PATH))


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


class StatsWindow(QWidget):
    """Panneau de statistiques : web/stats.html rempli avec tout l'historique local, relu à chaque ouverture."""

    def __init__(self, data):
        super().__init__(None)
        self.setWindowTitle(f"{APP_NAME} — Statistiques")
        self.setWindowIcon(make_icon())
        self.resize(1220, 900)
        self.data = data
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.view = QWebEngineView(self)
        self.view.page().setBackgroundColor(QColor("#0a0d17"))  # pas d'éclair blanc au chargement
        lay.addWidget(self.view)
        self.ready = False
        self.view.loadFinished.connect(self._loaded)
        self.view.load(QUrl.fromLocalFile(str(WEB_DIR / "stats.html")))

    def _loaded(self, ok: bool) -> None:
        self.ready = ok
        self.refresh()

    def refresh(self) -> None:
        if self.ready:
            self.view.page().runJavaScript(f"window.rlStats({json.dumps(self.data(), ensure_ascii=False)})")
