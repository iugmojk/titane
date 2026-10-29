"""Signale les buts à Luma (Bismuth) par son API locale, pour un flash de lumière du PC.

RLOverlay dit seulement qui a marqué ; Luma choisit l'effet (aujourd'hui : la couleur
de ton équipe pendant 2 s quand elle marque, puis retour à la scène). Rien ne part si
l'option est coupée. Luma fermé, occupé ou sans scène ne gêne jamais l'overlay :
l'envoi part dans un fil à part, sur la boucle locale, avec un délai court, et ses
erreurs sont ignorées. Rien ne touche au jeu.
"""

from __future__ import annotations

import http.client
import json
import re
import threading
import uuid
from typing import Callable

LUMA_HOST = "127.0.0.1"
DEFAULT_PORT = 43129
TIMEOUT_SEC = 1.0
TEAMS = ("blue", "orange")
_HEX = re.compile(r"#?([0-9A-Fa-f]{6})")


def normalize_colour(value) -> str | None:
    """« 1873FF » ou « #1873ff » -> « #1873FF » ; ``None`` pour tout le reste."""
    if not isinstance(value, str):
        return None
    m = _HEX.fullmatch(value.strip())
    return f"#{m.group(1).upper()}" if m else None


def goal_event(scorer_team, my_team, colour=None) -> dict | None:
    """Paramètres de l'action ``game_event`` de Luma pour un but, si les camps sont connus."""
    if scorer_team not in (0, 1) or my_team not in (0, 1):
        return None
    params = {"event": "goal", "side": "mine" if scorer_team == my_team else "opponent",
              "team": TEAMS[scorer_team]}
    hex_colour = normalize_colour(colour)
    if hex_colour:
        params["colour"] = hex_colour
    return params


def _post(port: int, body: bytes) -> int:
    # http.client plutôt qu'urllib : aucun proxy système ne s'intercale sur la boucle locale.
    conn = http.client.HTTPConnection(LUMA_HOST, port, timeout=TIMEOUT_SEC)
    try:
        conn.request("POST", "/v1/actions", body=body, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        resp.read()
        return resp.status
    finally:
        conn.close()


class LumaLink:
    def __init__(self, cfg: dict, post: Callable[[int, bytes], int] = _post):
        self.cfg = cfg  # partagé avec l'app : l'option s'applique dès l'enregistrement
        self._post = post

    def _settings(self) -> dict:
        return self.cfg.get("luma") or {}

    @property
    def enabled(self) -> bool:
        return bool(self._settings().get("goal_flash", True))

    def on_goal(self, scorer_team, my_team, colour=None) -> threading.Thread | None:
        """Appelé par le moteur à chaque but ; rend le fil d'envoi (pour les tests)."""
        params = goal_event(scorer_team, my_team, colour)
        if params is None or not self.enabled:
            return None
        port = int(self._settings().get("port") or DEFAULT_PORT)
        body = json.dumps({"request_id": str(uuid.uuid4()), "action": "game_event",
                           "parameters": params}).encode("utf-8")
        thread = threading.Thread(target=self._send, args=(port, body), name="RLOverlay-Luma", daemon=True)
        thread.start()
        return thread

    def _send(self, port: int, body: bytes) -> None:
        try:
            self._post(port, body)
        except (OSError, http.client.HTTPException):
            pass  # Luma fermé ou occupé : pas de flash, rien d'autre
