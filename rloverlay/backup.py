"""Sauvegarde quotidienne de l'historique : une copie de history.db par jour, les 7 dernières gardées.

Les copies restent sur ce PC, dans %APPDATA%\\RLOverlay\\backups. Pour en restaurer une : quitter RLOverlay,
copier la sauvegarde voulue à la place de history.db, relancer.
"""

from __future__ import annotations

import time
from pathlib import Path

from .store import Store

KEEP = 7
PATTERN = "history-????-??-??.db"


def daily_backup(store: Store, folder: Path, keep: int = KEEP, today: str | None = None) -> Path | None:
    """Sauvegarde du jour si elle n'existe pas encore ; retire les plus anciennes au-delà de `keep`.
    Renvoie le fichier écrit, ou None s'il y en avait déjà une aujourd'hui."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"history-{today or time.strftime('%Y-%m-%d')}.db"
    written = None
    if not target.exists():
        tmp = target.with_suffix(".db.tmp")
        tmp.unlink(missing_ok=True)
        store.backup(tmp)
        tmp.replace(target)  # jamais de sauvegarde à moitié écrite sous le nom final
        written = target
    for old in sorted(folder.glob(PATTERN))[:-keep]:
        old.unlink()
    return written
