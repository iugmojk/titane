"""Export de tout l'historique local dans un seul fichier JSON, pensé pour être donné à une IA.

Le fichier s'explique lui-même (« notes ») : dates lisibles, noms de modes et de rangs plutôt que des
identifiants, une partie par ligne. Rien de la configuration n'y entre (clés API), ni les identifiants
de plateforme des autres joueurs : leur pseudo suffit pour repérer ceux qu'on croise souvent.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from . import APP_NAME, __version__
from .arenas import arena_name
from .ranks import RankTable, is_ranked, playlist_key, playlist_name
from .stats import build_stats
from .store import Store

FORMAT = "rloverlay-export"
VERSION = 1
RESULTS = {"W": "win", "L": "loss", "A": "quit"}
PARTY = {1: "solo", 0: "group"}
STAT_KEYS = ("score", "goals", "assists", "saves", "shots", "demos", "touches", "demoed", "hit_max_kmh")
ROW_LISTS = ("matches", "mmr_history", "pings")  # une entrée par ligne : compact et lisible

NOTES = [
    f"Export complet de l'historique local de {APP_NAME}, un overlay perso pour Rocket League. "
    "Données lues dans l'API de stats officielle du jeu et dans son Launch.log.",
    "Dates en heure locale du PC (ISO 8601). Listes de la plus ancienne à la plus récente.",
    "summary : par compte et par mode, parties jouées, victoires, défaites (abandons compris), MMR actuel, "
    "peak et rang ; frequent_players : coéquipiers et adversaires les plus croisés avec ton bilan.",
    "matches : une partie par ligne. result = win | loss | quit (partie quittée, compte comme une défaite) ; "
    "null si la fin n'a pas été vue. ranked = partie classée. duration_s = durée réelle, prolongation comprise.",
    "mmr_before / mmr_after : MMR du mode avant et après la partie ; mmr_exact = false quand mmr_after est une "
    "estimation de l'overlay (la vraie valeur n'a pas été relue). Le MMR casual n'a pas de rang.",
    "party : solo = recherche lancée seul, group = en groupe ; null pour les parties d'avant cette mesure ou "
    "sans recherche (partie privée). arena : nom de la carte, variante entre parenthèses.",
    "rank : rang déduit du MMR avec des seuils communautaires estimés, donc approximatif près d'une frontière.",
    "me : tes stats de match (score, buts, passes, arrêts, tirs, démolitions). teammates / opponents : pseudo et "
    "stats des autres joueurs, mmr quand un serveur MMR externe l'a donné ; bot = joueur contrôlé par le jeu.",
    "touches = touches de balle, demoed = démolitions subies, hit_max_kmh = frappe la plus forte (vitesse de la "
    "balle juste après la touche, 50/50 exclus) ; null pour les parties d'avant leur mesure.",
    "goals : t = secondes depuis le début de la partie, by_me = but marqué par toi, team = mine | opponents, "
    "speed_kmh = vitesse de la balle sur la ligne.",
    "mmr_history : relevés de MMR. source = log (lu dans le jeu, exact), remote (serveur MMR externe), "
    "manuel (saisi à la main, approximatif).",
    "pings : ping (ms) vers le serveur de matchmaking le plus proche, mesuré par le jeu à chaque recherche.",
]


def _iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts).isoformat(timespec="seconds") if ts else None


def _rank(ranks: RankTable, pl: int | None, mmr: float | None) -> str | None:
    info = ranks.info(playlist_key(pl), mmr) if is_ranked(pl) else None
    if not info:
        return None
    return f"{info['name']} · {info['division']}" if info.get("division") else info["name"]


def _num(v):
    return round(v, 1) if isinstance(v, float) else v


def build_export(store: Store, ranks: RankTable) -> dict:
    rows = store.export_rows()
    names = {a["id"]: a["name"] for a in rows["accounts"]}
    players: dict[int, list[dict]] = {}
    for p in rows["players"]:
        players.setdefault(p["match_id"], []).append(p)
    goals: dict[int, list[dict]] = {}
    for g in rows["goals"]:
        goals.setdefault(g["match_id"], []).append(g)

    matches = []
    for m in rows["matches"]:
        pl, start, end = m["playlist"], m["started_at"], m["ended_at"]
        before, after = m["mmr_before"], m["mmr_after"]
        entry = {
            "id": m["id"], "account": names.get(m["account_id"], m["account_id"]), "mode": playlist_name(pl),
            "ranked": bool(m["ranked"]), "start": _iso(start), "end": _iso(end),
            "duration_s": round(end - start) if start and end else None, "arena": arena_name(m["arena"]),
            "party": PARTY.get(m["party_size"], "group") if m["party_size"] is not None else None,
            "result": RESULTS.get(m["result"]), "score_my_team": m["score_my"], "score_opponents": m["score_opp"],
            "overtime": bool(m["overtime"]), "mmr_before": _num(before), "mmr_after": _num(after),
            "mmr_change": _num(after - before) if before is not None and after is not None else None,
            "mmr_exact": bool(m["mmr_exact"]), "rank_after": _rank(ranks, pl, after if after is not None else before),
            "me": None, "teammates": [], "opponents": [],
        }
        for p in players.get(m["id"], []):
            stats = {k: _num(p["hit_max"] if k == "hit_max_kmh" else p[k]) for k in STAT_KEYS}
            if p["is_me"]:
                entry["me"] = stats
                continue
            other = {"name": p["name"], **stats, "mmr": _num(p["mmr"])}
            if p["player_id"] is None:
                other["bot"] = True
            mate = m["my_team"] is not None and p["team"] == m["my_team"]
            entry["teammates" if mate else "opponents"].append(other)
        entry["goals"] = [
            {"t": round(g["at"] - start) if start else None, "by_me": bool(g["mine"]),
             "team": None if g["team"] is None or m["my_team"] is None
             else "mine" if g["team"] == m["my_team"] else "opponents",
             "speed_kmh": _num(g["speed_kmh"])}
            for g in goals.get(m["id"], [])]
        matches.append(entry)

    summary = []
    for acc in reversed(rows["accounts"]):  # le compte le plus récent d'abord
        st = build_stats(store, ranks, {"id": acc["id"], "name": acc["name"]})
        summary.append({
            "account": acc["name"], "platform": acc["id"].split(":")[0], "last_seen": _iso(acc["last_seen"]),
            "modes": [{
                "mode": e["name"], "ranked": e["ranked"], "games": e["games"], "wins": e["wins"],
                "losses": e["losses"],
                "current_mmr": _num(e["current"]["mmr"]) if e["current"] else None,
                "current_rank": e["rank"]["name"] if e["rank"] else None,
                "peak_mmr": _num(e["peak"]["mmr"]) if e["peak"] else None,
                "peak_date": _iso(e["peak"]["at"]) if e["peak"] else None,
                "peak_rank": e["peak_rank"]["name"] if e["peak_rank"] else None,
            } for e in st["modes"]],
            "frequent_players": {side: [{**p, "last_at": _iso(p["last_at"])} for p in lst]
                                 for side, lst in st["players"].items()},
        })

    return {
        "format": FORMAT, "version": VERSION, "app": f"{APP_NAME} {__version__}",
        "exported_at": _iso(time.time()), "notes": NOTES, "summary": summary, "matches": matches,
        "mmr_history": [
            {"at": _iso(s["at"]), "account": names.get(s["account_id"], s["account_id"]),
             "mode": playlist_name(s["playlist"]), "mmr": _num(s["mmr"]), "rank": _rank(ranks, s["playlist"], s["mmr"]),
             "source": s["source"]}
            for s in rows["snapshots"]],
        "pings": [{"at": _iso(p["at"]), "region": p["region"], "ms": _num(p["ms"])} for p in rows["pings"]],
    }


def dumps(data: dict) -> str:
    """JSON indenté, sauf les longues listes : une entrée par ligne."""
    parts = []
    for key, value in data.items():
        if key in ROW_LISTS and value:
            body = "[\n" + ",\n".join("    " + json.dumps(v, ensure_ascii=False) for v in value) + "\n  ]"
        else:
            body = json.dumps(value, ensure_ascii=False, indent=2).replace("\n", "\n  ")
        parts.append(f"  {json.dumps(key)}: {body}")
    return "{\n" + ",\n".join(parts) + "\n}\n"


def write_export(path: Path | str, store: Store, ranks: RankTable) -> int:
    """Écrit l'export ; renvoie le nombre de parties."""
    data = build_export(store, ranks)
    Path(path).write_text(dumps(data), encoding="utf-8")
    return len(data["matches"])
