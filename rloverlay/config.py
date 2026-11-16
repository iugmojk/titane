"""Configuration utilisateur, stockée dans %APPDATA%\\RLOverlay\\config.json."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from urllib.parse import urlparse

from . import APP_NAME

CONFIG_VERSION = 5

# Serveur MMR de l'ami qui a autorisé son utilisation (une clé API personnelle est requise)
DEFAULT_REMOTE_URL = ""

ANCHORS = ["top-left", "top-center", "top-right", "middle-left", "center", "middle-right",
           "bottom-left", "bottom-center", "bottom-right"]
ANCHOR_LABELS = {
    "top-left": "En haut à gauche", "top-center": "En haut au centre", "top-right": "En haut à droite",
    "middle-left": "Au milieu à gauche", "center": "Au centre", "middle-right": "Au milieu à droite",
    "bottom-left": "En bas à gauche", "bottom-center": "En bas au centre", "bottom-right": "En bas à droite",
}
# L'ordre des trois premiers est stable (anciennes configs) ; les suivants habillent les mêmes mises en page
STYLES = ["compact", "minimal", "card", "esport", "neon", "light", "outline", "arcade", "icon",
          "card-neon", "card-light", "rank", "team", "stream", "ticker", "contrast", "pills",
          "esport-team", "esport-rank", "esport-light", "esport-duo", "card-esport",
          "esport-neon", "esport-gold", "esport-carbon", "esport-speed", "esport-synth",
          "esport-outline", "studio-banner", "studio-horizontal", "studio-vertical", "studio-tower"]
STYLE_LABELS = {
    "compact": "Compact (une ligne, fond discret)",
    "minimal": "Minimal (texte seul, sans fond)",
    "card": "Carte (détaillée)",
    "esport": "Esport (bandeau incliné, façon broadcast)",
    "neon": "Néon (contour lumineux à la couleur du rang)",
    "light": "Clair (verre blanc, texte sombre)",
    "outline": "Contour (presque transparent, liseré)",
    "arcade": "Arcade (rétro, pixel)",
    "icon": "Icône (logo de rang + MMR seulement)",
    "card-neon": "Carte néon (détaillée)",
    "card-light": "Carte claire (détaillée)",
    "rank": "Rang (fond teinté à la couleur du rang)",
    "team": "Équipe (liseré bleu ou orange de ton camp)",
    "stream": "Stream (gros chiffres cernés de noir)",
    "ticker": "Ticker (cotation boursière, chasse fixe)",
    "contrast": "Contraste élevé (noir, blanc, jaune)",
    "pills": "Pastilles (une capsule par info)",
    "esport-team": "Esport équipe (bandeau aux couleurs de ton camp)",
    "esport-rank": "Esport rang (bandeau plein à la couleur du rang)",
    "esport-light": "Esport clair (bandeau blanc, texte sombre)",
    "esport-duo": "Esport duo (chiffre clé dans un bloc coloré)",
    "card-esport": "Carte esport (détaillée)",
    "esport-neon": "Esport néon (lignes et chiffres lumineux)",
    "esport-gold": "Esport or (noir et or, façon finale)",
    "esport-carbon": "Esport carbone (fibre de carbone, liseré du rang)",
    "esport-speed": "Esport vitesse (traits de vitesse du rang)",
    "esport-synth": "Esport rétro (coucher de soleil synthwave)",
    "esport-outline": "Esport contour (bandeau incliné presque transparent, liseré)",
    "studio-banner": "Studio bandeau (quatre compteurs, lignes sobres)",
    "studio-horizontal": "Studio horizontal (capsules sur deux colonnes)",
    "studio-vertical": "Studio vertical (capsules empilées)",
    "studio-tower": "Studio tour (grand rang, anneau de progression)",
}
OVERLAY_LABELS = {
    "ingame": "En partie",
    "postgame": "Fin de partie",
    "players": "Joueurs de la partie",
    "session": "Session (freeplay)",
}
ACTION_LABELS = {
    "players": "Afficher les joueurs",
    "session": "Afficher la session",
    "hide_all": "Masquer / afficher tout",
}

DEFAULTS: dict = {
    "config_version": CONFIG_VERSION,
    # API de stats officielle de Rocket League (activée via TAStatsAPI.ini)
    "statsapi_host": "127.0.0.1",
    "statsapi_port": 49123,
    # Panneau de statistiques dans le navigateur : http://127.0.0.1:<port>/ (ce PC seulement)
    "stats_port": 8791,
    # Laisser vide = détection automatique de Documents\My Games\Rocket League\TAGame\Logs\Launch.log
    "launch_log_path": "",
    # Lire les replays sauvegardés (boost, vitesse, placement) pour les statistiques
    "replay_stats": True,
    # Compter aussi les parties casual dans les victoires / défaites / séries
    "count_casual": True,
    # Un seul style pour tous les overlays (voir STYLES)
    "overlay_style": "compact",
    # Overlays : activé, position (ancre + décalage en px), taille, opacité.
    # Par défaut : barres compactes rangées là où le HUD de Rocket League laisse de la place
    # (score en haut au centre, boost en bas à droite, chat en haut à gauche).
    "overlays": {
        "ingame": {"enabled": True, "anchor": "bottom-left", "x": 24, "y": 24, "scale": 1.0, "opacity": 1.0},
        "postgame": {"enabled": True, "anchor": "top-center", "x": 0, "y": 130, "scale": 1.0, "opacity": 1.0},
        "players": {"enabled": True, "anchor": "middle-right", "x": 24, "y": 0, "scale": 1.0, "opacity": 1.0},
        "session": {"enabled": True, "anchor": "middle-left", "x": 24, "y": 0, "scale": 1.0, "opacity": 1.0},
    },
    "postgame_seconds": 25,
    # Pause conseillée après N défaites d'affilée ou une chute de MMR sur la session (0 = critère ignoré)
    "tilt": {"enabled": True, "losses": 3, "mmr_drop": 40},
    # Objectif de la session : MMR gagné dans le mode suivi (« mmr ») ou nombre de victoires (« wins »)
    "session_goal": {"enabled": False, "kind": "mmr", "target": 50},
    # Carillon discret de l'app quand l'objectif est atteint ; volume propre, en %
    "chime": {"enabled": True, "volume": 25},
    # Actions : touche clavier (code VK Windows) et / ou bouton de manette, maintenir ou basculer
    "bindings": {
        "players": {"key": 0x09, "key_label": "Tab", "pad": {"button": 14}, "mode": "hold"},
        "session": {"key": 0, "key_label": "", "pad": None, "mode": "toggle"},
        "hide_all": {"key": 0x77, "key_label": "F8", "pad": None, "mode": "toggle"},
    },
    # Ouvrir l'app quand Rocket League démarre (veilleur inscrit au démarrage de Windows, voir autostart.py)
    "open_with_game": False,
    # Applis ouvertes en même temps par le veilleur : Spotify agrandi et Dashboard sur le 2e écran, Luma ; modèles
    # de LM Studio déchargés pour libérer la mémoire vidéo (voir companions.py)
    # Mode jeu (voir gamemode.py) : upscale manga de Yoru en pause et profil Luma (id, "" = inchangé) le temps
    # de la partie, puis retour à l'état d'avant
    "with_game": {"spotify": False, "luma": False, "dashboard": False, "unload_lmstudio": False,
                  "pause_yoru": False, "luma_profile": ""},
    # N'afficher les overlays que quand Rocket League est au premier plan
    "only_when_game_focused": True,
    # Écran utilisé (0 = principal)
    "screen_index": 0,
    "ui_scale": 1.0,
    # Luma (éclairage du PC) : flash aux couleurs de ton équipe quand elle marque (voir luma.py)
    "luma": {"goal_flash": True, "port": 43129},
    # Musique écoutée pendant les parties, pour les stats (lue par Luma, sinon dans la fenêtre Spotify ; music.py)
    "music": {"enabled": True},
    # Source de secours : API publique de Tracker Network (clé TRN-Api-Key validée pour Rocket League)
    "tracker_mmr": {
        "enabled": False,
        "url": "https://public-api.tracker.gg",
        "api_key": "",
        "timeout_sec": 8,
    },
    # Serveur MMR externe (optionnel, avec l'accord de son propriétaire et une clé API à toi)
    "remote_mmr": {
        "enabled": False,
        "url": DEFAULT_REMOTE_URL,
        "api_key": "",
        "min_interval_sec": 15,
        "cache_minutes": 10,
        "timeout_sec": 6,
    },
}


def data_dir() -> Path:
    # RLOVERLAY_HOME permet de lancer une copie isolée (tests, simulateur)
    override = os.environ.get("RLOVERLAY_HOME")
    d = Path(override) if override else Path(os.environ.get("APPDATA") or str(Path.home())) / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_path() -> Path:
    return data_dir() / "config.json"


def _merge(defaults: dict, user: dict) -> dict:
    out = copy.deepcopy(defaults)
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def migrate(user: dict) -> dict:
    """Met à jour une config écrite par une ancienne version (sans perdre les choix faits)."""
    user = copy.deepcopy(user)
    if user.get("config_version", 1) < 2:
        # v1 : overlays = {nom: bool}, touches à plat
        ov = user.get("overlays")
        if isinstance(ov, dict):
            user["overlays"] = {k: ({"enabled": v} if isinstance(v, bool) else v) for k, v in ov.items()}
        b = user.setdefault("bindings", {})
        if "players_hotkey_vk" in user:
            b.setdefault("players", {}).update(key=user.pop("players_hotkey_vk"),
                                               key_label=user.pop("players_hotkey_label", ""))
        if "toggle_hotkey_vk" in user:
            b.setdefault("hide_all", {}).update(key=user.pop("toggle_hotkey_vk"),
                                                key_label=user.pop("toggle_hotkey_label", ""))
        r = user.get("remote_mmr")
        if isinstance(r, dict) and not r.get("url"):
            r["url"] = DEFAULT_REMOTE_URL
        user["config_version"] = 2
    if user.get("config_version", 1) < 3:
        for binding in user.get("bindings", {}).values():
            if isinstance(binding, dict) and binding.get("pad") == {"button": 14}:
                binding["pad"] = None
        user["config_version"] = 3
    if user.get("config_version", 1) < 4:
        # v4 : le pavé tactile n'est plus réservé au freeplay. On lui rend « Afficher les joueurs »
        # (retiré par la v3), sauf si l'utilisateur a choisi un autre bouton ou l'utilise ailleurs.
        bindings = user.get("bindings", {})
        players = bindings.get("players")
        used = any(isinstance(b, dict) and b.get("pad") == {"button": 14} for b in bindings.values())
        if isinstance(players, dict) and not players.get("pad") and not used:
            players["pad"] = {"button": 14}
        user["config_version"] = 4
    if user.get("config_version", 1) < 5:
        # v5 : un style commun remplace le style de chaque overlay. On garde le plus utilisé
        # (à égalité, celui du premier overlay, « En partie »).
        ov = user.get("overlays")
        styles = ([v.pop("style") for v in ov.values() if isinstance(v, dict) and "style" in v]
                  if isinstance(ov, dict) else [])
        styles = [st for st in styles if st in STYLES]
        if styles and "overlay_style" not in user:
            user["overlay_style"] = max(styles, key=styles.count)
        user["config_version"] = 5
    return user


def load() -> dict:
    p = config_path()
    user: dict = {}
    if p.exists():
        try:
            user = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            # Config illisible : on la garde de côté et on repart des valeurs par défaut
            p.replace(p.with_suffix(".broken.json"))
    cfg = _merge(DEFAULTS, migrate(user))
    apply_local_secrets(cfg, LOCAL_SECRETS)
    save(cfg)  # écrit les nouvelles clés par défaut pour que l'utilisateur les voie
    return cfg


# Fichier du projet, exclu de git, pour déposer une clé API sans passer par la fenêtre de paramètres
LOCAL_SECRETS = Path(__file__).resolve().parent.parent / "local.json"


# Sections de local.json -> section de la config. « rlstats » est accepté comme ancien nom de la section Tracker.
LOCAL_SECTIONS = {"remote_mmr": ("remote_mmr",), "tracker_mmr": ("tracker", "tracker_mmr", "rlstats")}
# Hôte interne du site tracker.gg (protégé par Cloudflare) : les clés développeur passent par l'API publique
TRACKER_SITE_HOSTS = ("api.tracker.gg", "tracker.gg")


def apply_local_secrets(cfg: dict, path: Path) -> bool:
    """Reprend les clés API de local.json si la config n'en a pas encore (sans écraser un choix existant)."""
    if not path.exists():
        return False
    try:
        local_all = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(local_all, dict):
        return False
    changed = False
    for target, names in LOCAL_SECTIONS.items():
        dest = cfg.get(target)
        if not isinstance(dest, dict) or dest.get("api_key"):
            continue
        local = next((local_all[n] for n in names if isinstance(local_all.get(n), dict)), {})
        key = str(local.get("api_key") or "").strip()
        if not key:
            continue
        dest["api_key"] = key
        dest["enabled"] = bool(local.get("enabled", True))
        url = str(local.get("url") or "").strip()
        if url and not (target == "tracker_mmr" and urlparse(url).hostname in TRACKER_SITE_HOSTS):
            dest["url"] = url
        changed = True
    return changed


def save(cfg: dict) -> None:
    p = config_path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def default_launch_log() -> Path | None:
    """Cherche Launch.log dans Documents (y compris Documents redirigé vers OneDrive)."""
    home = Path.home()
    candidates = [
        home / "Documents" / "My Games" / "Rocket League" / "TAGame" / "Logs" / "Launch.log",
        home / "OneDrive" / "Documents" / "My Games" / "Rocket League" / "TAGame" / "Logs" / "Launch.log",
    ]
    existing = [c for c in candidates if c.exists()]
    if not existing:
        return None
    # Le plus récemment modifié = celui que le jeu utilise vraiment
    return max(existing, key=lambda c: c.stat().st_mtime)
