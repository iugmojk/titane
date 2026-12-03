import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from rloverlay import sessioncard  # noqa: E402
from rloverlay.ranks import RankTable  # noqa: E402
from rloverlay.store import Store  # noqa: E402

ME = {"id": "epic:me", "name": "DemoPlayer"}


def play(store, at, result, before, after, pl=11, goals=1, kmh=None, hit=None):
    mid = store.save_match({
        "guid": f"g{at}", "account_id": ME["id"], "playlist": pl, "ranked": int(pl == 11), "started_at": at - 300,
        "ended_at": at, "my_team": 0, "score_my": 3, "score_opp": 1, "overtime": 0, "result": result,
        "mmr_before": before, "mmr_after": after, "mmr_exact": 1, "arena": None,
    }, [{"id": ME["id"], "name": ME["name"], "team": 0, "is_me": True, "goals": goals, "assists": 1, "saves": 2,
         "shots": 3, "hit_max": hit}],
        [{"team": 0, "mine": True, "kmh": kmh, "at": at - 100}] if kmh else [])
    store.add_snapshot(ME["id"], pl, after, None, None, "log", at + 30)
    return mid


class TestSessionCard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "t.db")
        self.t = time.time() - 3600

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_nothing_to_show(self):
        self.assertIsNone(sessioncard.card_data(self.store, RankTable(), ME, self.t, 11))
        self.assertIsNone(sessioncard.card_data(self.store, RankTable(), None, self.t, 11))

    def test_data_and_image(self):
        play(self.store, self.t - 7200, "W", 1000, 1009)  # session précédente : ignorée
        play(self.store, self.t + 400, "W", 1100, 1109, kmh=101.5, hit=140.2)
        play(self.store, self.t + 800, "W", 1109, 1118, goals=2)
        play(self.store, self.t + 1200, "L", 1118, 1110)
        play(self.store, self.t + 1600, "W", 1, 1, pl=2)  # casual : compte dans le bilan, pas dans le MMR
        d = sessioncard.card_data(self.store, RankTable.load(Path(self.tmp.name) / "absent.json"), ME, self.t, 11)
        self.assertEqual((d["games"], d["wins"], d["losses"], d["best_streak"]), (4, 3, 1, 2))
        self.assertEqual((d["mmr_start"], d["mmr_end"], d["mmr_delta"]), (1100, 1110, 10))
        self.assertEqual(d["curve"], [1100, 1109, 1118, 1110])
        self.assertEqual((d["goals"], d["saves"], d["fastest_goal"], d["hit_max"]), (5, 8, 101.5, 140.2))
        self.assertIsNotNone(d["rank"])
        img = sessioncard.render(d, Path(__file__).resolve().parent.parent / "ranks" / f"{d['rank']['tier']}.webp")
        self.assertEqual((img.width(), img.height()), (sessioncard.W, sessioncard.H))
        out = os.environ.get("RLOVERLAY_CARD_SAMPLE")  # pour regarder l'image : chemin d'un .png
        if out:
            img.save(out, "PNG")


if __name__ == "__main__":
    unittest.main()
