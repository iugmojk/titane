import sqlite3
import tempfile
import unittest
from pathlib import Path

from unittest import mock

from rloverlay import backup
from rloverlay.backup import BackupError, daily_backup
from rloverlay.store import Store


class TestBackup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "history.db")
        self.store.upsert_account("epic:me", "Moi")
        self.folder = Path(self.tmp.name) / "backups"

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_one_readable_copy_per_day(self):
        first = daily_backup(self.store, self.folder, today="2026-11-01")
        self.assertEqual(first.name, "history-2026-11-01.db")
        self.assertIsNone(daily_backup(self.store, self.folder, today="2026-11-01"))  # déjà faite
        db = sqlite3.connect(first)
        self.assertEqual(db.execute("SELECT name FROM accounts").fetchone()[0], "Moi")
        db.close()
        self.assertEqual(list(self.folder.glob("*.tmp")), [])

    def test_keeps_the_latest(self):
        (self.folder).mkdir()
        (self.folder / "notes.txt").write_text("à moi")  # rien d'autre n'est touché
        for day in range(1, 10):
            daily_backup(self.store, self.folder, keep=7, today=f"2026-11-{day:02d}")
        names = sorted(p.name for p in self.folder.iterdir())
        self.assertEqual(names, [f"history-2026-11-{d:02d}.db" for d in range(3, 10)] + ["notes.txt"])

    def test_damaged_copy_replaces_nothing(self):
        for day in range(1, 4):
            daily_backup(self.store, self.folder, keep=2, today=f"2026-11-{day:02d}")
        with mock.patch("rloverlay.backup.check", side_effect=BackupError("abîmée")):
            with self.assertRaises(BackupError):
                daily_backup(self.store, self.folder, keep=2, today="2026-11-04")
        # Ni copie abîmée sous le nom final, ni ancienne retirée
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()),
                         ["history-2026-11-02.db", "history-2026-11-03.db"])

    def test_copy_is_a_single_checked_file(self):
        first = daily_backup(self.store, self.folder, today="2026-11-01")
        backup.check(first)
        self.assertEqual([p.name for p in self.folder.iterdir()], [first.name])  # ni -wal ni -shm

    def test_check_rejects_garbage_and_foreign_bases(self):
        junk = Path(self.tmp.name) / "junk.db"
        junk.write_bytes(b"pas une base" * 100)
        with self.assertRaises(BackupError):
            backup.check(junk)
        other = Path(self.tmp.name) / "other.db"
        db = sqlite3.connect(other)
        db.execute("CREATE TABLE t (x)")
        db.close()
        with self.assertRaises(BackupError):
            backup.check(other)


class TestRestore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ddir = Path(self.tmp.name)
        store = Store(self.ddir / "history.db")
        store.upsert_account("epic:me", "Ancien")
        self.saved = daily_backup(store, self.ddir / "backups", today="2026-11-01")
        store.upsert_account("epic:me", "Actuel")  # écrit après la sauvegarde (encore dans le WAL)
        store.close()

    def tearDown(self):
        self.tmp.cleanup()

    def name(self, path: Path) -> str:
        db = sqlite3.connect(path)
        try:
            return db.execute("SELECT name FROM accounts").fetchone()[0]
        finally:
            db.close()

    def test_restore_on_next_start_keeps_current_aside(self):
        self.assertIsNone(backup.apply_pending_restore(self.ddir))  # rien de prévu
        backup.request_restore(self.ddir, self.saved)
        self.assertEqual(backup.pending_restore(self.ddir), self.saved.resolve())
        self.assertEqual(backup.apply_pending_restore(self.ddir, now="2026-11-02-100000"), self.saved.resolve())
        self.assertEqual(self.name(self.ddir / "history.db"), "Ancien")
        aside = self.ddir / "backups" / "history-avant-restauration-2026-11-02-100000.db"
        self.assertEqual(self.name(aside), "Actuel")
        self.assertIsNone(backup.pending_restore(self.ddir))
        # La copie mise de côté n'entre pas dans la rotation des 7 sauvegardes
        self.assertEqual(backup.list_backups(self.ddir / "backups"), [self.saved])
        Store(self.ddir / "history.db").close()  # la base restaurée s'ouvre normalement

    def test_vanished_backup_cancels_and_keeps_history(self):
        backup.request_restore(self.ddir, self.saved)
        self.saved.unlink()
        with self.assertRaises(BackupError):
            backup.apply_pending_restore(self.ddir)
        self.assertIsNone(backup.pending_restore(self.ddir))
        self.assertEqual(self.name(self.ddir / "history.db"), "Actuel")

    def test_request_refuses_the_live_history(self):
        with self.assertRaises(BackupError):
            backup.request_restore(self.ddir, self.ddir / "history.db")
        store = Store(self.ddir / "history.db")  # ouverte : un -wal existe à côté
        try:
            copy = self.ddir / "copie.db"
            copy.write_bytes((self.ddir / "history.db").read_bytes())
            (self.ddir / "copie.db-wal").write_bytes(b"")
            with self.assertRaises(BackupError):
                backup.request_restore(self.ddir, copy)
        finally:
            store.close()

    def test_unreadable_request_is_dropped(self):
        (self.ddir / backup.PENDING).write_text("pas du json", encoding="utf-8")
        with self.assertLogs("rloverlay", "WARNING"):
            self.assertIsNone(backup.apply_pending_restore(self.ddir))
        self.assertFalse((self.ddir / backup.PENDING).exists())
        self.assertEqual(self.name(self.ddir / "history.db"), "Actuel")

    def test_request_refuses_a_damaged_backup(self):
        bad = self.ddir / "backups" / "history-2026-11-05.db"
        bad.write_bytes(b"x" * 4096)
        with self.assertRaises(BackupError):
            backup.request_restore(self.ddir, bad)
        self.assertIsNone(backup.pending_restore(self.ddir))


if __name__ == "__main__":
    unittest.main()
