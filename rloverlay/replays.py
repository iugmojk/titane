"""Stats tirées des replays que tu sauvegardes : boost, vitesse, placement.

L'API de stats de Psyonix ne donne ni le boost ni la position des voitures hors mode spectateur ; les
fichiers `.replay` du jeu (Documents\\My Games\\Rocket League\\TAGame\\Demos et DemosEpic) les contiennent.
Ils sont lus hors ligne, en lecture seule, par la bibliothèque `subtr-actor-py` : rien ne touche au jeu.
Sans elle, cette partie de l'app reste simplement inactive.

Le jeu ne sauvegarde un replay que sur demande : seules ces parties-là reçoivent ces stats. Un replay est
rattaché à la partie enregistrée qui a commencé au même moment (`MatchStartEpoch`) avec le même score.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Callable

from .applog import swallowed
from .store import Store

MODULES = ["boost", "movement", "positioning"]
START_TOLERANCE = 180.0     # écart maximal entre le début du replay et celui de la partie enregistrée (s)
BOOST_PCT = 100 / 255       # le boost va de 0 à 255 dans le replay, de 0 à 100 à l'écran
PLATFORMS = {"epic": "epic", "steam": "steam", "playstation": "psn", "psn": "psn", "ps4": "psn",
             "xbox": "xbox", "xboxone": "xbox", "switch": "switch"}


def available() -> bool:
    try:
        import subtr_actor  # noqa: F401
    except Exception:  # absente, ou bibliothèque native impossible à charger
        return False
    return True


def replay_dirs(log_path: Path | None) -> list[Path]:
    """Dossiers de replays du jeu, voisins du dossier Logs de Launch.log."""
    if not log_path:
        return []
    game = log_path.parent.parent
    return [d for d in (game / "DemosEpic", game / "Demos") if d.is_dir()]


def _plain(v):
    """Valeur d'en-tête : parfois nue, parfois enveloppée dans son type ({'QWord': …})."""
    while isinstance(v, dict) and len(v) == 1:
        v = next(iter(v.values()))
    return v


def _number(v) -> float | None:
    try:
        return float(_plain(v))
    except (TypeError, ValueError):
        return None


def player_key(remote_id) -> str | None:
    """{'Epic': 'abc'} -> 'epic:abc', comme les identifiants de l'historique."""
    if not isinstance(remote_id, dict) or len(remote_id) != 1:
        return None
    (platform, raw), = remote_id.items()
    slug = PLATFORMS.get(str(platform).lower())
    raw = _plain(raw)
    if slug is None or isinstance(raw, (dict, list)) or raw in (None, ""):
        return None
    return f"{slug}:{str(raw).lower()}"


def _by_player(module: dict | None) -> dict[str, dict]:
    out = {}
    for entry in (module or {}).get("player_stats") or []:
        key = player_key(entry.get("player_id"))
        if key:
            out[key] = entry.get("stats") or {}
    return out


def _r(v, nd: int = 1):
    return round(float(v or 0), nd)


def compact(boost: dict, move: dict, pos: dict) -> dict:
    """Ce qu'on garde d'un joueur : des durées (s) et des quantités, pour pouvoir les additionner entre parties.
    Le boost est en points sur 100, les distances en mètres."""
    return {
        "bt": _r(boost.get("tracked_time")),                       # temps mesuré pour le boost
        "bc": _r((boost.get("amount_collected") or 0) * BOOST_PCT),  # boost ramassé
        "bu": _r((boost.get("amount_used") or 0) * BOOST_PCT),       # boost dépensé
        "bi": _r((boost.get("boost_integral") or 0) * BOOST_PCT),    # boost × temps (moyenne = bi / bt)
        "b0": _r(boost.get("time_zero_boost")),                     # temps à sec
        "b100": _r(boost.get("time_hundred_boost")),                # temps à 100
        "big": int(boost.get("big_pads_collected") or 0),
        "small": int(boost.get("small_pads_collected") or 0),
        "stolen": int(boost.get("big_pads_stolen") or 0),           # gros boosts pris chez l'adversaire
        "over": _r((boost.get("overfill_total") or 0) * BOOST_PCT),  # boost gâché (ramassé au-delà de 100)
        "mt": _r(move.get("tracked_time")),                         # temps mesuré pour les déplacements
        "dist": _r((move.get("total_distance") or 0) / 100, 0),
        "ss": _r(move.get("time_supersonic_speed")),
        "gr": _r(move.get("time_on_ground")),
        "la": _r(move.get("time_low_air")),
        "ha": _r(move.get("time_high_air")),
        "d3": _r(pos.get("time_defensive_third")),
        "n3": _r(pos.get("time_neutral_third")),
        "o3": _r(pos.get("time_offensive_third")),
        "bb": _r(pos.get("time_behind_ball")),
        "fb": _r(pos.get("time_in_front_of_ball")),
        "lb": _r(pos.get("time_level_with_ball")),
        "back": _r(pos.get("time_most_back")),                      # dernier défenseur de ton équipe
        "fwd": _r(pos.get("time_most_forward")),
        "pt": _r(pos.get("tracked_time")),                          # temps mesuré pour le placement
    }


def summarize(parsed: dict) -> dict:
    """Résultat de subtr-actor -> {'start', 'scores', 'players': {id: stats compactes}}."""
    meta = parsed.get("replay_meta") or {}
    headers = {k: v for k, v in (pair for pair in meta.get("all_headers") or [] if len(pair) == 2)}
    modules = parsed.get("modules") or {}
    boost, move, pos = (_by_player(modules.get(m)) for m in MODULES)
    s0, s1 = _number(headers.get("Team0Score")), _number(headers.get("Team1Score"))
    return {
        "start": _number(headers.get("MatchStartEpoch")),
        # Un camp resté à 0 n'a pas d'en-tête de score
        "scores": [int(s0 or 0), int(s1 or 0)],
        "players": {pid: compact(boost.get(pid, {}), move.get(pid, {}), pos.get(pid, {}))
                    for pid in sorted(set(boost) | set(move) | set(pos))},
    }


def analyze(path: Path) -> dict:
    import subtr_actor
    return summarize(subtr_actor.get_summed_stats(str(path), module_names=MODULES))


def find_match(start: float | None, scores: list[int], matches: list[dict]) -> int | None:
    """La partie enregistrée qui a commencé au même moment, si son score est bien celui du replay."""
    if start is None:
        return None
    near = [m for m in matches if abs(m["started_at"] - start) <= START_TOLERANCE]
    if not near:
        return None
    m = min(near, key=lambda m: abs(m["started_at"] - start))
    if m["score_my"] is None or m["score_opp"] is None:
        return None
    mine, theirs = m["score_my"], m["score_opp"]
    expected = {0: [[mine, theirs]], 1: [[theirs, mine]]}.get(m["my_team"], [[mine, theirs], [theirs, mine]])
    return m["id"] if list(scores) in expected else None


def scan(store: Store, dirs: list[Path], analyze_fn: Callable[[Path], dict] = analyze,
         stop: threading.Event | None = None) -> dict[str, int]:
    """Lit les replays pas encore vus, puis rattache aux parties ceux qui ne le sont pas encore (un replay
    peut être sauvegardé avant que sa partie soit enregistrée). Renvoie le nombre de replays lus, illisibles
    et rattachés pendant ce passage."""
    done = store.replay_files()
    counts = {"read": 0, "failed": 0, "linked": 0}
    for folder in dirs:
        for f in sorted(folder.glob("*.replay")):
            if stop is not None and stop.is_set():
                return counts
            try:
                st = f.stat()
            except OSError:
                continue
            if done.get(f.name) == (st.st_mtime, st.st_size):
                continue
            try:
                r = analyze_fn(f)
            except Exception:  # replay tronqué ou d'une version que la bibliothèque ne lit pas
                swallowed("Replay illisible")
                store.save_replay(f.name, st.st_mtime, st.st_size, None)
                counts["failed"] += 1
                continue
            store.save_replay(f.name, st.st_mtime, st.st_size, r)
            counts["read"] += 1
    matches = store.replay_candidates()
    for r in store.unlinked_replays():
        match_id = find_match(r["start"], [r["score0"], r["score1"]], matches)
        if match_id is not None and store.link_replay(r["name"], match_id):
            counts["linked"] += 1
    return counts


class ReplayWatcher:
    """Passe sur les dossiers de replays en arrière-plan, au lancement puis à intervalle régulier."""

    def __init__(self, store: Store, dirs: list[Path], every_sec: float = 300.0):
        self.store, self.dirs, self.every = store, dirs, every_sec
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread or not self.dirs or not available():
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name="Replays")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)

    def _run(self) -> None:
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                scan(self.store, self.dirs, stop=self._stop)
            except Exception:  # base fermée pendant l'arrêt, dossier retiré… : on réessaie au passage suivant
                if not self._stop.is_set():
                    swallowed("Lecture des replays")
            self._stop.wait(max(5.0, self.every - (time.monotonic() - started)))
