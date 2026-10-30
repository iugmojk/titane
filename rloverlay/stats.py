"""Données du panneau de statistiques : tout l'historique local, mis en forme pour web/stats.html.

Les filtres (période, mode) sont appliqués par la page ; ici on ne garde que ce qui demande la base
ou une règle métier, comme le peak : seuls les MMR réels (log, serveur) ou saisis à la main comptent,
jamais une estimation faite par l'overlay.
"""

from __future__ import annotations

import time
from datetime import datetime

from .ranks import TIER_FAMILY, TIER_NAMES, RankTable, is_ranked, playlist_key, playlist_name
from .store import Store

APPROX_SOURCES = {"manuel"}


def _day(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


def _round(v: float | None, nd: int | None = None) -> float | None:
    return None if v is None else round(v, nd)


def build_stats(store: Store, ranks: RankTable, account: dict | None) -> dict:
    out = {"account": account, "generated_at": time.time(), "today": _day(time.time()),
           "modes": [], "matches": [], "points": {}, "players": {"mates": [], "opponents": []}}
    if not account:
        return out
    matches, points = store.stats_rows(account["id"])
    sheets, goals, player_mmr = store.match_sheets(account["id"])

    modes: dict[int, dict] = {}

    def mode(pl: int) -> dict:
        if pl not in modes:
            key = playlist_key(pl)
            mins = ranks.tables.get(key) if key and is_ranked(pl) else None
            modes[pl] = {
                "id": pl, "name": playlist_name(pl), "ranked": is_ranked(pl), "games": 0, "wins": 0, "losses": 0,
                "current": None, "peak": None, "rank": None, "peak_rank": None,
                "thresholds": [{"tier": i + 1, "name": TIER_NAMES[i + 1], "family": TIER_FAMILY[i + 1], "mmr": v}
                               for i, v in enumerate(mins)] if mins else None,
            }
        return modes[pl]

    for m in matches:
        pl = m["playlist"]
        if pl is not None:
            e = mode(pl)
            e["games"] += 1
            e["wins"] += m["result"] == "W"
            e["losses"] += m["result"] in ("L", "A")
        out["matches"].append({
            "at": m["ended_at"], "d": _day(m["ended_at"]), "start": m["started_at"], "pl": pl,
            "ranked": bool(m["ranked"]), "res": m["result"], "my": m["score_my"], "opp": m["score_opp"],
            "ot": bool(m["overtime"]), "before": m["mmr_before"], "after": m["mmr_after"],
            "exact": bool(m["mmr_exact"]),
            # Tes stats de la partie ; fg (but le plus rapide) seulement pour les parties récentes
            "sc": m["score"], "g": m["goals"], "as": m["assists"], "sv": m["saves"], "sh": m["shots"],
            "dm": m["demos"], "fg": m["fastest"], "id": m["id"], "arena": m["arena"],
            # Feuille de match, sans toi : [id, nom, coéquipier (None si camp inconnu), score, buts,
            # passes, arrêts, tirs, démos, MMR]
            "ps": [[p["player_id"], p["name"], p["mate"], p["score"], p["goals"], p["assists"],
                    p["saves"], p["shots"], p["demos"], _round(p["mmr"])] for p in sheets.get(m["id"], [])],
            # Buts : [secondes depuis le début, par toi, ton équipe, km/h]
            "gl": [[round(g["at"] - g["started_at"]), 1 if g["mine"] else 0,
                    None if g["team"] is None or g["my_team"] is None else int(g["team"] == g["my_team"]),
                    _round(g["speed_kmh"], 1)] for g in goals.get(m["id"], [])],
        })

    for p in points:
        e = mode(p["playlist"])
        approx = p["source"] in APPROX_SOURCES
        e["current"] = {"mmr": p["mmr"], "at": p["at"], "approx": approx}
        peak = e["peak"]
        if peak is None or p["mmr"] > peak["mmr"] or (p["mmr"] == peak["mmr"] and peak["approx"] and not approx):
            e["peak"] = {"mmr": p["mmr"], "at": p["at"], "approx": approx}
        out["points"].setdefault(str(p["playlist"]), []).append([p["at"], p["mmr"], 1 if approx else 0])

    for e in modes.values():
        key = playlist_key(e["id"]) if e["ranked"] else None  # le MMR casual n'a pas de rang
        if e["current"]:
            e["rank"] = ranks.info(key, e["current"]["mmr"])
        if e["peak"]:
            e["peak_rank"] = ranks.info(key, e["peak"]["mmr"])
    # Un mode sans partie enregistrée (seulement des relevés de recherche) n'a rien à montrer
    out["modes"] = sorted((e for e in modes.values() if e["games"]), key=lambda e: (-e["games"], e["id"]))
    out["players"] = store.frequent_players(account["id"])
    out["player_mmr"] = {pid: {pl: {**e, "mmr": round(e["mmr"])} for pl, e in pls.items()}
                         for pid, pls in player_mmr.items()}
    return out
