"""Source MMR de secours : API publique de Tracker Network (public-api.tracker.gg).

Utilisée avec une clé `TRN-Api-Key` validée pour Rocket League par Tracker Network, seulement pour les
joueurs que le serveur principal n'a pas renvoyés (ou quand il ne répond pas).

Tracker identifie les joueurs par leur pseudo (Epic, PlayStation, Xbox) ou par leur SteamID64 :
l'ID Epic seul renvoie 404. Le pseudo vient de l'API de stats du jeu.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

from .remote_mmr import USER_AGENT, HttpError, _alias

DEFAULT_TRACKER_URL = "https://public-api.tracker.gg"
MAX_CALLS = 6  # une partie : 3 autres joueurs en 2v2, 5 en 3v3, toi compris au besoin

# Plateforme de nos IDs -> segment d'URL de Tracker, et identifiant utilisé (« name » ou « id »)
PLATFORMS = {"epic": ("epic", "name"), "steam": ("steam", "id"), "psn": ("psn", "name"), "xbox": ("xbl", "name")}


def tracker_target(pid: str, name: str | None) -> tuple[str, str] | None:
    """('epic', 'DemoPlayer') pour 'epic:…' + pseudo ; None si on ne peut pas le chercher sur Tracker."""
    plat, _, raw = pid.partition(":")
    spec = PLATFORMS.get(plat)
    if spec is None or not raw:
        return None
    slug, by = spec
    ident = raw if by == "id" else (name or "").strip()
    return (slug, ident) if ident else None


def parse_profile(payload: dict) -> dict[str, dict]:
    """Segments « playlist » de Tracker -> {'2v2': {'mmr', 'tier', 'division'}, …} (modes joués seulement)."""
    out: dict[str, dict] = {}
    data = payload.get("data") if isinstance(payload, dict) else None
    for seg in (data or {}).get("segments") or []:
        if not isinstance(seg, dict) or seg.get("type") != "playlist":
            continue
        key = _alias((seg.get("metadata") or {}).get("name"))
        stats = seg.get("stats") or {}
        rating = (stats.get("rating") or {}).get("value")
        played = (stats.get("matchesPlayed") or {}).get("value")
        if key is None or not isinstance(rating, (int, float)) or isinstance(rating, bool) or played == 0:
            continue
        entry = {"mmr": float(rating)}
        tier = ((stats.get("tier") or {}).get("metadata") or {}).get("name")
        division = ((stats.get("division") or {}).get("metadata") or {}).get("name")
        if isinstance(tier, str):
            entry["tier"] = tier
        if isinstance(division, str):
            entry["division"] = division
        out[key] = entry
    return out


def _get(cfg: dict, url: str) -> dict:
    headers = {"TRN-Api-Key": str(cfg.get("api_key") or "").strip(), "Accept": "application/json",
               "User-Agent": USER_AGENT}
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=float(cfg.get("timeout_sec", 8))) as r:
            return json.loads(r.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:400]
        try:
            errs = json.loads(detail).get("errors") or [{}]
            detail = str(errs[0].get("message") or errs[0].get("code") or "")
        except (json.JSONDecodeError, AttributeError, IndexError):
            detail = "" if detail.lstrip().startswith("<") else detail
        raise HttpError(e.code, detail) from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"Tracker injoignable : {e.reason}") from None


def fetch_tracker(cfg: dict, ids: list[str], names: dict[str, str],
                  on_partial: Callable[[dict[str, dict]], None] | None = None,
                  cancelled: Callable[[], bool] | None = None,
                  allow_call: Callable[[], bool] | None = None,
                  on_not_found: Callable[[str], None] | None = None) -> dict[str, dict]:
    """Un appel par joueur (au plus MAX_CALLS). Clé refusée ou limite atteinte : arrêt immédiat.

    allow_call() est consulté avant chaque appel (budget horaire) ; on_not_found(id) reçoit les joueurs
    inconnus de Tracker, pour ne pas les redemander tout de suite."""
    if not cfg.get("api_key"):
        raise RuntimeError("Clé Tracker absente")
    base = str(cfg.get("url") or DEFAULT_TRACKER_URL).rstrip("/")
    cancelled = cancelled or (lambda: False)
    out: dict[str, dict] = {}
    last_error: Exception | None = None
    for pid in list(dict.fromkeys(ids))[:MAX_CALLS]:
        if cancelled():
            break
        target = tracker_target(pid, names.get(pid))
        if target is None:
            continue
        if allow_call is not None and not allow_call():
            break  # budget horaire atteint : on n'insiste pas
        slug, ident = target
        url = f"{base}/v2/rocket-league/standard/profile/{slug}/{urllib.parse.quote(ident, safe='')}"
        try:
            pls = parse_profile(_get(cfg, url))
        except HttpError as e:
            if e.code in (401, 403, 429):
                raise  # clé refusée ou limite de Tracker : inutile d'insister
            if e.code == 404 and on_not_found is not None:
                on_not_found(pid)  # joueur introuvable (pseudo changé, compte privé…)
            last_error = e
            continue
        except (RuntimeError, ValueError) as e:
            last_error = e
            continue
        if pls:
            out[pid] = pls
            if on_partial and not cancelled():
                on_partial({pid: pls})
    if not out and last_error is not None and not isinstance(last_error, HttpError):
        raise last_error  # réseau : signalé ; un simple 404 ne l'est pas
    return out

