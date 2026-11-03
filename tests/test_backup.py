import sqlite3
import tempfile
import unittest
from pathlib import Path

from rloverlay.backup import daily_backup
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


if __name__ == "__main__":
    unittest.main()
