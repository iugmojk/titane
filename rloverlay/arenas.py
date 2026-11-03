"""Noms lisibles des arènes : le jeu donne le nom du fichier de la carte (« NeoTokyo_Arcade_P »).

Les variantes (nuit, orage…) d'une même arène sont regroupées sous son nom pour les stats. Une carte
inconnue garde un nom tiré de son fichier, sans variante reconnue.
"""

from __future__ import annotations

# Début du nom de fichier (en minuscules, découpé sur « _ ») -> nom de l'arène
BASES = {
    ("stadium",): "DFH Stadium", ("eurostadium",): "Mannfield", ("cs",): "Champions Field",
    ("park",): "Beckwith Park", ("trainstation",): "Urban Central", ("utopiastadium",): "Utopia Coliseum",
    ("beach",): "Salty Shores", ("wasteland",): "Wasteland", ("neotokyo",): "Neo Tokyo", ("arc",): "Starbase ARC",
    ("underwater",): "AquaDome", ("farm",): "Farmstead", ("chn", "stadium"): "Forbidden Temple",
    ("music",): "Neon Fields", ("outlaw",): "Deadeye Canyon", ("street",): "Sovereign Heights",
    ("ff",): "Estadio Vida", ("woods",): "Drift Woods", ("mall",): "Boostfield Mall",
    ("throwbackstadium",): "Throwback Stadium", ("haunted", "trainstation"): "Urban Central",
}
VARIANTS = {
    "day": "jour", "night": "nuit", "dusk": "crépuscule", "dawn": "aube", "rainy": "orage", "foggy": "orage",
    "snow": "neige", "snowy": "neige", "snownight": "neige", "winter": "neige", "grs": "pitched", "lux": "doré",
    "arcade": "arcade", "toon": "BD", "hax": "piraté", "hw": "Halloween", "haunted": "hanté", "oasis": "oasis",
    "darc": "aftermath", "race": "circuit",
}
IGNORED = {"p", "s", "standard"}  # suffixes de fichier sans sens pour le joueur


def _tokens(asset: str) -> list[str]:
    return [t for t in asset.lower().split("_") if t]


def _base(tokens: list[str]) -> tuple[str, list[str]]:
    for n in (2, 1):
        if tuple(tokens[:n]) in BASES:
            return BASES[tuple(tokens[:n])], tokens[n:] + (["haunted"] if tokens[0] == "haunted" else [])
    if not tokens:
        return "?", []
    return (tokens[0].upper() if len(tokens[0]) <= 3 else tokens[0].capitalize()), tokens[1:]


def arena_base(asset: str | None) -> str | None:
    """Arène sans sa variante : « Neo Tokyo » pour NeoTokyo_Arcade_P."""
    if not asset or " " in asset:  # déjà un nom affiché
        return asset
    return _base(_tokens(asset))[0]


def arena_name(asset: str | None) -> str | None:
    """Nom affiché : « Neo Tokyo (arcade) », « Urban Central (aube) », « DFH Stadium »."""
    if not asset or " " in asset:
        return asset
    base, rest = _base(_tokens(asset))
    labels = []
    for t in rest:
        if t in IGNORED:
            continue
        label = VARIANTS.get(t, t)
        if label not in labels:
            labels.append(label)
    return f"{base} ({', '.join(labels)})" if labels else base
