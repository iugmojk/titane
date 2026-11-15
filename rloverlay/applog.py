"""Journal de l'app : %APPDATA%\\RLOverlay\\logs\\rloverlay.log, tournant (1 Mo × 4 fichiers au plus).

L'app tourne sous pythonw, sans console : sans ce journal, une erreur avalée ou une exception d'un thread
disparaît sans laisser de trace. Rien de personnel n'y est écrit volontairement (ni jeton, ni clé API).
"""

from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_NAME = "rloverlay.log"
WATCHER_LOG_NAME = "veilleur.log"
MAX_BYTES = 1_000_000
BACKUPS = 3

log = logging.getLogger("rloverlay")
_seen: set[tuple[str, str]] = set()
_seen_lock = threading.Lock()


def setup(folder: Path, name: str = LOG_NAME) -> Path:
    """Branche le journal tournant et les exceptions non rattrapées (fil principal et threads).
    Un fichier par processus (`name`) : sous Windows, deux processus ne peuvent pas faire tourner le même."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    if not any(isinstance(h, RotatingFileHandler) for h in log.handlers):
        h = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8", delay=True)
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(threadName)s · %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)

    def on_main(kind, value, tb) -> None:
        log.critical("Exception non rattrapée", exc_info=(kind, value, tb))

    def on_thread(a: threading.ExceptHookArgs) -> None:
        if a.exc_type is not SystemExit:
            log.error("Exception non rattrapée dans le thread %s", a.thread.name if a.thread else "?",
                      exc_info=(a.exc_type, a.exc_value, a.exc_traceback))

    sys.excepthook = on_main
    threading.excepthook = on_thread
    return path


def swallowed(where: str, exc: BaseException | None = None) -> None:
    """Note une erreur volontairement avalée. Seule la première de chaque type (par endroit) est écrite,
    avec sa pile : une erreur qui se répète toutes les 5 s ne remplit pas le journal."""
    exc = exc if exc is not None else sys.exc_info()[1]
    key = (where, type(exc).__name__)
    with _seen_lock:
        if key in _seen:
            return
        _seen.add(key)
    log.warning("%s : %s (suivantes du même type non notées)", where, exc,
                exc_info=(type(exc), exc, exc.__traceback__) if exc is not None else None)


def reset_seen() -> None:
    """Pour les tests."""
    with _seen_lock:
        _seen.clear()
