"""Icône de la zone de notification et son menu (clic droit), branchés sur les actions de l'app."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import APP_NAME, __version__
from . import config as config_mod
from .windows import make_icon

if TYPE_CHECKING:
    from .app import App


def _open(path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class Tray:
    def __init__(self, app: App):
        self.icon = QSystemTrayIcon(make_icon())
        self.icon.setToolTip(self._tip())
        menu = QMenu()
        self._actions: list[QAction] = []  # références gardées : sans elles, Qt retire les entrées du menu

        def add(text: str, slot) -> QAction:
            a = QAction(text)
            a.triggered.connect(slot)
            menu.addAction(a)
            self._actions.append(a)
            return a

        add("Dashboard", app.open_settings)
        add("Statistiques…", app.open_stats)
        add("Statistiques dans le navigateur", app.open_stats_web)
        add("Carte de session (image)", app.session_card_from_tray)
        add("Réinitialiser les stats de session", app.engine.reset_session)
        menu.addSeparator()
        self.icon.activated.connect(
            lambda reason: app.open_settings() if reason == QSystemTrayIcon.DoubleClick else None)
        self.act_hide = QAction("Masquer les overlays", checkable=True)
        self.act_hide.toggled.connect(app.set_hidden)
        self.act_preview = QAction("Toujours afficher (même hors du jeu)", checkable=True)
        self.act_preview.setChecked(app.preview)
        self.act_preview.toggled.connect(lambda v: setattr(app, "preview", v))
        menu.addAction(self.act_hide)
        menu.addAction(self.act_preview)
        menu.addSeparator()
        add("Ouvrir le dossier des données", lambda: _open(config_mod.data_dir()))
        add("Ouvrir la configuration", lambda: _open(config_mod.config_path()))
        act_log = add("Ouvrir le journal", lambda: _open(app.log_file))
        # Visible seulement quand la sauvegarde du jour a échoué
        self.act_backup_problem = add("", act_log.trigger)
        self.act_backup_problem.setVisible(False)
        menu.addSeparator()
        add("Quitter", QApplication.quit)
        self.menu = menu
        self.icon.setContextMenu(menu)
        self.icon.show()

    @staticmethod
    def _tip() -> str:
        return f"{APP_NAME} {__version__}"

    def message(self, text: str) -> None:
        """Bulle de notification, réservée à la réponse à un geste de l'utilisateur ou au démarrage."""
        self.icon.showMessage(APP_NAME, text)

    def show_backup_problem(self, problem: str | None) -> None:
        """Une sauvegarde ratée se voit sur l'icône (infobulle et menu), sans notification sonore."""
        self.icon.setToolTip(f"{self._tip()}\n{problem}" if problem else self._tip())
        self.act_backup_problem.setText(f"{problem} · voir le journal" if problem else "")
        self.act_backup_problem.setVisible(bool(problem))
