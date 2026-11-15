import sqlite3
import tempfile
import unittest
from pathlib import Path

from rloverlay.store import SCHEMA_VERSION, Store


def columns(path: Path, table: str) -> set[str]:
    db = sqlite3.connect(path)
    try:
        return {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
    finally:
        db.close()


def version(path: Path) -> int:
    db = sqlite3.connect(path)
    try:
        return db.execute("PRAGMA user_version").fetchone()[0]
    finally:
        db.close()


class TestSchemaVersion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "history.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_base_is_at_latest_version(self):
        Store(self.path).close()
        self.assertEqual(version(self.path), SCHEMA_VERSION)

    def test_base_from_before_numbering_gets_its_columns(self):
        """Base en version 0 à qui manquent des colonnes ajoutées après coup : elles reviennent, vides,
        et les parties déjà là restent."""
        store = Store(self.path)
        store.upsert_account("epic:me", "Moi")
        store.close()
        db = sqlite3.connect(self.path)
        db.execute("ALTER TABLE matches DROP COLUMN party_size")
        db.execute("ALTER TABLE match_players DROP COLUMN touches")
        db.execute("PRAGMA user_version = 0")
        db.commit()
        db.close()
        self.assertNotIn("party_size", columns(self.path, "matches"))
        store = Store(self.path)
        self.assertEqual(store.db.execute("SELECT name FROM accounts").fetchone()[0], "Moi")
        store.close()
        self.assertIn("party_size", columns(self.path, "matches"))
        self.assertIn("touches", columns(self.path, "match_players"))
        self.assertEqual(version(self.path), SCHEMA_VERSION)

    def test_newer_base_is_left_alone(self):
        Store(self.path).close()
        db = sqlite3.connect(self.path)
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 5}")
        db.commit()
        db.close()
        with self.assertLogs("rloverlay", "WARNING"):
            Store(self.path).close()
        self.assertEqual(version(self.path), SCHEMA_VERSION + 5)


if __name__ == "__main__":
    unittest.main()
