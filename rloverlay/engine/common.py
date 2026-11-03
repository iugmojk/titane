"""Réglages du moteur et conversions (vitesses, temps d'écoute), partagés par ses parties."""

from __future__ import annotations

import math

from ..music import POLL_SEC as MUSIC_POLL_SEC


QUEUE_WINDOW_SEC = 15 * 60  # une recherche de partie plus vieille que ça ne compte plus pour la suivante
REMOTE_SELF_DELAY_SEC = 6   # après la fin d'un match, délai avant de redemander son propre MMR
REMOTE_SELF_RETRY_SEC = 20  # la source n'a pas encore la nouvelle valeur : un seul nouvel essai
OWN_REFRESH_MIN_SEC = 120   # en groupe, ton MMR redemandé au plus une fois par recherche
LEAVE_GRACE_SEC = 2        # laisse arriver MatchEnded après la sortie du serveur
MAX_REMOTE_MATCH_DELTA = 40  # au-delà, impossible d'attribuer la valeur serveur à une seule partie
REMOTE_ROSTER_RETRY_SEC = 30
PLAYER_MMR_MEMORY_SEC = 6 * 3600  # MMR d'un autre joueur réutilisé sans requête pendant ce délai
MAX_ROSTER_RETRIES = 2
GOAL_SHOW_SEC = 6           # vitesse du but affichée en partie pendant ce délai
UU_PER_SEC_MIN = 250        # au-delà, GoalSpeed est en unités Unreal/s (cm/s), pas en km/h
MAX_HIT_KMH = 250           # la balle plafonne vers 6000 uu/s (216 km/h) : au-delà, mesure aberrante
MY_STATS = ("score", "goals", "assists", "saves", "shots", "demos")
# Rapport de lag : chaque partie garde ses figeages, coupures, ping et la charge du PC (voir lagreport)
PING_SAMPLES = 5            # mesures nécessaires pour connaître ton ping habituel
DISCONNECT_LATE_SEC = 30    # une coupure lue juste après la fin compte pour la partie qui vient de finir


def hit_kmh(speed) -> float | None:
    """Vitesse de la balle après une touche (BallHit), donnée en unités Unreal/s (cm/s), en km/h."""
    if not isinstance(speed, (int, float)) or isinstance(speed, bool) or not math.isfinite(speed) or speed <= 0:
        return None
    kmh = round(speed * 0.036, 1)
    return kmh if kmh <= MAX_HIT_KMH else None


def music_totals(samples: list[dict], poll_sec: float = MUSIC_POLL_SEC) -> list[dict]:
    """Relevés de musique d'une partie -> temps d'écoute par morceau, silence compris (artiste et titre vides).
    Chaque relevé vaut le temps écoulé jusqu'au suivant, au plus deux intervalles (une lecture ratée n'étire
    pas un morceau sur toute la partie) ; le dernier vaut un intervalle."""
    totals: dict[tuple, float] = {}
    for i, s in enumerate(samples):
        nxt = samples[i + 1]["at"] if i + 1 < len(samples) else s["at"] + poll_sec
        key = (s.get("artist"), s.get("title"), s.get("source")) if s.get("playing") else (None, None, None)
        totals[key] = totals.get(key, 0.0) + min(max(0.0, nxt - s["at"]), 2 * poll_sec)
    return [{"artist": a, "title": t, "source": src, "seconds": round(sec)}
            for (a, t, src), sec in sorted(totals.items(), key=lambda kv: -kv[1]) if sec >= 1]


def goal_kmh(speed) -> float | None:
    """Vitesse du but en km/h. La doc Psyonix annonce des unités Unreal/s, ses exemples (87,3) ressemblent
    à des km/h : la balle ne dépassant pas ~6000 uu/s (216 km/h), une valeur au-delà de 250 est en uu/s."""
    if not isinstance(speed, (int, float)) or isinstance(speed, bool) or not math.isfinite(speed) or speed <= 0:
        return None
    return round(speed * 0.036 if speed > UU_PER_SEC_MIN else float(speed), 1)
