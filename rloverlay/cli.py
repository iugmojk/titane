"""Commandes sans interface : rapport de lag et mesures brutes (--report, --lag-data). Rien de Qt ici."""

from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

from . import APP_NAME
from . import config as config_mod
from .lagreport import write_lag_data, write_report
from .store import Store


def rl_config_dir(log_path: Path | None) -> Path | None:
    """Dossier Config du jeu, voisin du dossier Logs de Launch.log."""
    return log_path.parent.parent / "Config" if log_path else None


def report_cli(target: str, raw: bool = False) -> int:
    """--report (ou --lag-data avec raw) : écrit le rapport de lag (ou toutes les mesures brutes) sans lancer
    l'overlay ni rien modifier (base en lecture seule, config lue sans config.load() qui la réécrit)."""
    try:
        saved = json.loads(config_mod.config_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        saved = {}
    log = Path(saved["launch_log_path"]) if saved.get("launch_log_path") else config_mod.default_launch_log()
    downloads = Path.home() / "Downloads"
    path = Path(target) if target else (downloads if downloads.is_dir() else Path.home()) / \
        (f"{APP_NAME}-mesures-lag-{time.strftime('%Y-%m-%d')}.json" if raw
         else f"{APP_NAME}-rapport-lag-{time.strftime('%Y-%m-%d')}.md")
    try:
        store = Store(config_mod.data_dir() / "history.db", readonly=True)
    except sqlite3.Error as e:
        print(f"Historique illisible ({e}) : lance RLOverlay au moins une fois.", file=sys.stderr)
        return 1
    try:
        n = write_lag_data(path, store) if raw else write_report(path, store, rl_config_dir(log))
    finally:
        store.close()
    print(f"{n} partie{'s' if n > 1 else ''} -> {path}")
    return 0
