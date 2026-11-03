"""Le cerveau : combine l'API de stats, le log, l'historique et le serveur MMR, et produit
l'état affiché par chaque overlay (en jeu, fin de partie, joueurs, session).

En trois parties : core.py (état partagé, log, serveur MMR, session), match.py (match en
cours) et view.py (affichage)."""

from .common import GOAL_SHOW_SEC, goal_kmh, hit_kmh
from .core import Engine

__all__ = ["Engine", "GOAL_SHOW_SEC", "goal_kmh", "hit_kmh"]
