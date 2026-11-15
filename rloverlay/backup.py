"""Sauvegarde quotidienne de l'historique : une copie de history.db par jour, les 7 dernières gardées.

Les copies restent sur ce PC, dans %APPDATA%\\RLOverlay\\backups. Chaque copie est vérifiée
(`PRAGMA integrity_check`) avant de prendre son nom définitif : une copie abîmée n'en remplace aucune autre.

Restauration (bouton des paramètres) : la sauvegarde choisie est vérifiée puis notée dans `restore.json` ;
au démarrage suivant, avant d'ouvrir la base, l'historique actuel est mis de côté dans
`backups/history-avant-restauration-<date>.db` (jamais effacé automatiquement) et remplacé par la sauvegarde.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import time
from pathlib import Path

from .applog import log
from .store import Store

KEEP = 7
PATTERN = "history-????-??-??.db"
PENDING = "restore.json"


class BackupError(Exception):
    """Sauvegarde illisible ou abîmée."""


def check(path: Path) -> None:
    """Lève BackupError si le fichier n'est pas une base SQLite intacte contenant un historique."""
    try:
        # immutable : rien n'est écrit à côté (ni -wal ni -shm), même pour une ancienne copie en mode WAL
        db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
        try:
            res = [r[0] for r in db.execute("PRAGMA integrity_check")]
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            db.close()
    except sqlite3.Error as e:
        raise BackupError(f"{Path(path).name} illisible : {e}") from None
    if res != ["ok"]:
        raise BackupError(f"{Path(path).name} abîmée : {'; '.join(res[:3])}")
    if "matches" not in tables:
        raise BackupError(f"{Path(path).name} n'est pas un historique de RLOverlay")


def daily_backup(store: Store, folder: Path, keep: int = KEEP, today: str | None = None) -> Path | None:
    """Sauvegarde du jour si elle n'existe pas encore ; retire les plus anciennes au-delà de `keep`.
    Renvoie le fichier écrit, ou None s'il y en avait déjà une aujourd'hui. Lève BackupError si la copie
    est abîmée : elle est alors supprimée et les anciennes sont toutes gardées."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"history-{today or time.strftime('%Y-%m-%d')}.db"
    written = None
    if not target.exists():
        tmp = target.with_suffix(".db.tmp")
        tmp.unlink(missing_ok=True)
        store.backup(tmp)
        try:
            check(tmp)
        except BackupError:
            tmp.unlink(missing_ok=True)
            raise
        tmp.replace(target)  # jamais de sauvegarde à moitié écrite ou abîmée sous le nom final
        written = target
    for old in sorted(folder.glob(PATTERN))[:-keep]:
        old.unlink()
    return written


def list_backups(folder: Path) -> list[Path]:
    """Sauvegardes quotidiennes, la plus récente d'abord."""
    return sorted(folder.glob(PATTERN), reverse=True) if folder.is_dir() else []


def request_restore(data_dir: Path, source: Path) -> None:
    """Vérifie `source` puis la programme pour le prochain démarrage."""
    check_source(data_dir, source)
    (data_dir / PENDING).write_text(json.dumps({"source": str(Path(source).resolve()), "at": time.time()}),
                                    encoding="utf-8")


def check_source(data_dir: Path, source: Path) -> None:
    """Une sauvegarde à restaurer : intacte, et pas une base vivante (son -wal ne serait pas copié)."""
    source = Path(source)
    if source.resolve() == (data_dir / "history.db").resolve():
        raise BackupError("c'est l'historique actuel, pas une sauvegarde")
    if source.with_name(source.name + "-wal").exists():
        raise BackupError(f"{source.name} est en cours d'utilisation (fichier -wal à côté)")
    check(source)


def pending_restore(data_dir: Path) -> Path | None:
    try:
        return Path(json.loads((data_dir / PENDING).read_text(encoding="utf-8"))["source"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def cancel_restore(data_dir: Path) -> None:
    (data_dir / PENDING).unlink(missing_ok=True)


def apply_pending_restore(data_dir: Path, now: str | None = None) -> Path | None:
    """À appeler au démarrage, avant d'ouvrir history.db. Renvoie la sauvegarde restaurée, ou None.
    Lève BackupError (la demande est alors annulée et l'historique actuel laissé tel quel)."""
    if not (data_dir / PENDING).exists():
        return None
    source = pending_restore(data_dir)
    if source is None:
        log.warning("Demande de restauration illisible (%s) : ignorée", PENDING)
        cancel_restore(data_dir)
        return None
    try:
        check_source(data_dir, source)  # elle a pu changer ou disparaître depuis la demande
        db_path = data_dir / "history.db"
        if db_path.exists():
            aside = data_dir / "backups" / f"history-avant-restauration-{now or time.strftime('%Y-%m-%d-%H%M%S')}.db"
            aside.parent.mkdir(parents=True, exist_ok=True)
            # Copie par l'API de SQLite : elle inclut ce qui est encore dans le journal WAL. Le WAL est ensuite
            # reversé dans history.db : si le remplacement échoue plus bas, la base actuelle reste complète.
            cur, out = sqlite3.connect(str(db_path)), sqlite3.connect(str(aside))
            try:
                cur.backup(out)
                out.execute("PRAGMA journal_mode = DELETE")
                cur.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                out.close()
                cur.close()
        tmp = data_dir / "history.db.restore"
        shutil.copyfile(source, tmp)
        for extra in ("history.db-wal", "history.db-shm"):
            (data_dir / extra).unlink(missing_ok=True)
        tmp.replace(db_path)
    except (OSError, sqlite3.Error) as e:
        cancel_restore(data_dir)
        raise BackupError(f"restauration impossible : {e}") from None
    except BackupError:
        cancel_restore(data_dir)
        raise
    cancel_restore(data_dir)
    return source
