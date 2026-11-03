"""Fenêtre principale de l'app (séparée des overlays) : accueil en direct (rang, session, dernières parties,
actions rapides), puis les réglages : overlays, positions, touches clavier / manette, serveur MMR, options
générales. Les réglages s'appliquent à l'enregistrement ; les actions de l'accueil, tout de suite.

En parties : window.py (la fenêtre), home.py (accueil), pages.py (réglages), widgets.py, theme.py."""

from .widgets import KeyCaptureButton, PadCaptureButton, ResponsiveGrid, ResponsiveRow
from .window import SettingsWindow

__all__ = ["KeyCaptureButton", "PadCaptureButton", "ResponsiveGrid", "ResponsiveRow", "SettingsWindow"]
