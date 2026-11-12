"""Mode jeu piloté par le veilleur (autostart.py) : au début d'une partie, Yoru libère le GPU (upscale manga
en pause) et Luma passe sur le profil choisi ; à la fin, tout revient comme avant.

Seulement des appels aux API locales de Yoru (127.0.0.1:8766, POST /v1/gaming) et de Luma (127.0.0.1:43129,
GET /v1/profiles et POST /v1/actions), sans en-tête Origin, avec des délais courts : un service fermé ne gêne
jamais le veilleur. Rien ne touche au jeu.

Luma : le profil actif avant la partie est noté dans with_game_state.json (dossier de données de RLOverlay) et
remis à la fin, seulement si le profil de jeu est toujours actif (un profil changé à la main pendant la partie
est respecté). Luma peut être en train de s'ouvrir quand la partie commence : on l'attend un peu.
"""

from __future__ import annotations

import http.client
import json
import time
import uuid
from pathlib import Path
from typing import Callable

from . import config

YORU = ("127.0.0.1", 8766)
LUMA = ("127.0.0.1", 43129)
TIMEOUT_SEC = 2.0
YORU_TTL_SEC = 6 * 3600     # une pause oubliée (veilleur arrêté en pleine partie) expire seule côté Yoru
LUMA_WAIT_SEC = 30          # le temps que Luma s'ouvre quand le veilleur vient de le lancer
LUMA_POLL_SEC = 2.0

Request = Callable[[tuple[str, int], str, str, dict | None], tuple[int, dict | None]]


def request(target: tuple[str, int], method: str, path: str, body: dict | None = None) -> tuple[int, dict | None]:
    """Appel JSON sur la boucle locale ; (0, None) si le service ne répond pas."""
    conn = http.client.HTTPConnection(target[0], target[1], timeout=TIMEOUT_SEC)
    try:
        payload = json.dumps(body).encode() if body is not None else None
        conn.request(method, path, body=payload, headers={"Content-Type": "application/json"} if payload else {})
        resp = conn.getresponse()
        raw = resp.read()
        try:
            data = json.loads(raw) if raw else None
        except ValueError:
            data = None
        return resp.status, data if isinstance(data, dict) else None
    except (OSError, http.client.HTTPException):
        return 0, None
    finally:
        conn.close()


def state_path() -> Path:
    return config.config_path().with_name("with_game_state.json")


def _load_state(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_state(path: Path, data: dict) -> None:
    try:
        if data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data), encoding="utf-8")
        else:
            path.unlink(missing_ok=True)
    except OSError:
        pass


def pause_yoru(active: bool, req: Request = request) -> bool:
    status, _ = req(YORU, "POST", "/v1/gaming", {"active": active, "ttl_seconds": YORU_TTL_SEC})
    return status == 200


def luma_profiles(req: Request = request) -> list[dict]:
    """Profils de Luma [{id, name, active}] ; liste vide si Luma est fermé."""
    status, data = req(LUMA, "GET", "/v1/profiles", None)
    if status != 200 or not data:
        return []
    return [p for p in data.get("profiles") or [] if isinstance(p, dict) and p.get("id")]


def active_profile(profiles: list[dict]) -> str | None:
    return next((str(p["id"]) for p in profiles if p.get("active")), None)


def set_luma_profile(profile_id: str, req: Request = request) -> bool:
    status, _ = req(LUMA, "POST", "/v1/actions", {"request_id": str(uuid.uuid4()), "action": "set_profile",
                                                  "parameters": {"profile_id": profile_id}})
    return 200 <= status < 300


def start(cfg: dict, req: Request = request, path: Path | None = None,
          sleep: Callable[[float], None] = time.sleep, wait_sec: float = LUMA_WAIT_SEC) -> dict:
    """Début de partie. Renvoie ce qui a été fait (pour les tests et le journal)."""
    done = {"yoru": False, "luma": None}
    if cfg.get("pause_yoru"):
        done["yoru"] = pause_yoru(True, req)
    wanted = str(cfg.get("luma_profile") or "")
    if wanted:
        path = path or state_path()
        deadline = time.monotonic() + wait_sec
        profiles = luma_profiles(req)
        while not profiles and time.monotonic() < deadline:
            sleep(LUMA_POLL_SEC)
            profiles = luma_profiles(req)
        previous = active_profile(profiles)
        if profiles and any(str(p["id"]) == wanted for p in profiles) and previous != wanted:
            if set_luma_profile(wanted, req):
                _save_state(path, {"luma_previous": previous, "luma_applied": wanted})
                done["luma"] = wanted
    return done


def stop(cfg: dict, req: Request = request, path: Path | None = None) -> dict:
    """Fin de partie : Yoru reprend, Luma revient au profil d'avant si personne n'y a touché."""
    done = {"yoru": False, "luma": None}
    if cfg.get("pause_yoru"):
        done["yoru"] = pause_yoru(False, req)
    path = path or state_path()
    state = _load_state(path)
    previous, applied = state.get("luma_previous"), state.get("luma_applied")
    if applied:
        current = active_profile(luma_profiles(req))
        if previous and current == applied and set_luma_profile(str(previous), req):
            done["luma"] = str(previous)
        _save_state(path, {})
    return done
