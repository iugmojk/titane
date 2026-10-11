"""Modes de jeu, conversion du MMR et calcul des rangs.

Les seuils de rangs ne sont pas publiés par Psyonix : ce sont des estimations communautaires
(saison 2026), qui bougent un peu à chaque saison. On peut les surcharger dans
%APPDATA%\\RLOverlay\\ranks.json (même format que DEFAULT_RANK_TABLES).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

# --- Modes de jeu (IDs de playlist écrits dans Launch.log) -------------------------------------

PLAYLISTS: dict[int, tuple[str, bool]] = {
    # id: (nom affiché, classé ?)
    1: ("1v1", False),
    2: ("2v2", False),
    3: ("3v3", False),
    4: ("Chaos", False),
    6: ("Partie privée", False),
    10: ("1v1", True),
    11: ("2v2", True),
    13: ("3v3", True),
    27: ("Hoops", True),
    28: ("Rumble", True),
    29: ("Dropshot", True),
    30: ("Snow Day", True),
    34: ("Tournoi", True),
}


def playlist_name(pid: int | None) -> str:
    if pid is None:
        return "Hors ligne"
    name, ranked = PLAYLISTS.get(pid, (f"Mode {pid}", False))
    return f"{name} {'classé' if ranked else 'casual'}" if pid in PLAYLISTS and pid != 6 else name


def is_ranked(pid: int | None) -> bool:
    return pid is not None and PLAYLISTS.get(pid, ("", False))[1]


def playlist_key(pid: int | None) -> str | None:
    """Clé courte du mode ('2v2', '1v1'…) utilisée pour les tables de rangs."""
    if pid is None or pid not in PLAYLISTS:
        return None
    return PLAYLISTS[pid][0]


# --- MMR ----------------------------------------------------------------------------------------

def mu_to_mmr(mu: float) -> int:
    """Le log contient la valeur interne (mu). Formule communautaire : MMR affiché = mu × 20 + 100."""
    return round(mu * 20 + 100)


# --- Rangs --------------------------------------------------------------------------------------

TIER_NAMES = [
    "Non classé",
    "Bronze I", "Bronze II", "Bronze III",
    "Argent I", "Argent II", "Argent III",
    "Or I", "Or II", "Or III",
    "Platine I", "Platine II", "Platine III",
    "Diamant I", "Diamant II", "Diamant III",
    "Champion I", "Champion II", "Champion III",
    "Grand Champion I", "Grand Champion II", "Grand Champion III",
    "Supersonic Legend",
]

# Famille de rang (pour la couleur du badge), index = tier
TIER_FAMILY = (
    ["unranked"]
    + ["bronze"] * 3 + ["silver"] * 3 + ["gold"] * 3 + ["platinum"] * 3
    + ["diamond"] * 3 + ["champion"] * 3 + ["gc"] * 3 + ["ssl"]
)

# MMR minimum de chaque tier (index 1..22). Estimations communautaires saison 2026.
DEFAULT_RANK_TABLES: dict[str, list[int]] = {
    "2v2": [
        0, 175, 235,          # Bronze
        295, 355, 415,        # Argent
        475, 535, 595,        # Or
        655, 715, 775,        # Platine
        835, 915, 995,        # Diamant
        1075, 1195, 1315,     # Champion
        1435, 1575, 1715,     # Grand Champion
        1863,                 # SSL
    ],
}

# Début de chaque division dans un tier, en fraction de la largeur du tier.
# Les divisions ne sont pas régulières (la div I est plus courte) : moyenne observée sur D3/C1/GC1.
DIVISION_STARTS = [0.0, 0.16, 0.43, 0.72]
DIVISION_NAMES = ["I", "II", "III", "IV"]


class RankTable:
    def __init__(self, tables: dict[str, list[int]] | None = None):
        self.tables = dict(DEFAULT_RANK_TABLES)
        if tables:
            self.tables.update(tables)

    @classmethod
    def load(cls, override_file: Path | None) -> "RankTable":
        if override_file and override_file.exists():
            try:
                return cls(json.loads(override_file.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError, TypeError):
                pass
        return cls()

    def has(self, key: str | None) -> bool:
        return key in self.tables

    def info(self, key: str | None, mmr: float | None, tier_hint: int | None = None) -> dict | None:
        """Rang, division et MMR restant avant la prochaine division / le prochain rang."""
        if mmr is None or key not in self.tables:
            return None
        mins = self.tables[key]
        tier = 1
        for i, m in enumerate(mins):
            if mmr >= m:
                tier = i + 1
        if tier_hint and 1 <= tier_hint <= len(mins) and abs(tier_hint - tier) == 1:
            # Le jeu donne parfois son propre tier (PartyLeaderTier). Près d'une frontière,
            # on lui fait confiance plutôt qu'à nos seuils estimés.
            tier = tier_hint
        lo = mins[tier - 1]
        hi = mins[tier] if tier < len(mins) else None
        out = {
            "tier": tier,
            "name": TIER_NAMES[tier],
            "family": TIER_FAMILY[tier],
            "division": None,
            "next_division_in": None,
            "next_rank": TIER_NAMES[tier + 1] if hi is not None else None,
            "next_rank_in": max(0, math.ceil(hi - mmr)) if hi is not None else None,
            "prev_rank_margin": max(0, math.floor(mmr - lo)),
            "progress": None,
        }
        if hi is not None:
            width = hi - lo
            starts = [lo + f * width for f in DIVISION_STARTS]
            div = max(i for i, s in enumerate(starts) if mmr >= s) if mmr >= lo else 0
            out["division"] = DIVISION_NAMES[div]
            nxt = starts[div + 1] if div + 1 < len(starts) else hi
            out["next_division_in"] = max(0, math.ceil(nxt - mmr))
            out["progress"] = round(min(1.0, max(0.0, (mmr - lo) / width)), 3)
        return out
