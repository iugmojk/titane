import json
import tempfile
import time
import unittest
from pathlib import Path

from rloverlay.export import build_export, dumps, write_export
from rloverlay.ranks import RankTable
from rloverlay.store import Store

ME = "epic:me"


class TestExport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "t.db")
        self.store.upsert_account(ME, "Moi")
        t = self.t = time.time() - 86400
        self.store.save_match({
            "guid": "g1", "account_id": ME, "playlist": 11, "ranked": 1, "started_at": t - 330, "ended_at": t,
            "my_team": 0, "score_my": 3, "score_opp": 2, "overtime": 1, "result": "W",
            "mmr_before": 1100.0, "mmr_after": 1109.4, "mmr_exact": 1, "arena": "DFH Stadium",
        }, [
            {"id": ME, "name": "Moi", "team": 0, "is_me": True, "score": 420, "goals": 2, "assists": 1,
             "saves": 3, "shots": 4, "demos": 0},
            {"id": "steam:mate", "name": "Pote", "team": 0, "score": 300, "mmr": 1120},
            {"id": "epic:opp", "name": "Rival", "team": 1, "score": 250},
            {"id": None, "name": "Bot", "team": 1, "score": 50},
        ], [{"team": 0, "mine": True, "kmh": 98.26, "at": t - 300}, {"team": 1, "mine": False, "kmh": None, "at": t - 60}])
        self.store.add_snapshot(ME, 11, 1109.4, None, None, "log", t)
        self.store.add_region_ping("EU", 21.0, t - 400)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_match_is_readable_without_ids(self):
        data = build_export(self.store, RankTable())
        m = data["matches"][0]
        self.assertEqual((m["mode"], m["result"], m["duration_s"], m["mmr_change"]), ("2v2 classé", "win", 330, 9.4))
        self.assertTrue(m["overtime"])
        self.assertEqual(m["me"]["goals"], 2)
        self.assertEqual([p["name"] for p in m["teammates"]], ["Pote"])
        self.assertEqual([p["name"] for p in m["opponents"]], ["Rival", "Bot"])
        self.assertTrue(m["opponents"][1]["bot"])
        self.assertEqual(m["goals"][0], {"t": 30, "by_me": True, "team": "mine", "speed_kmh": 98.3})
        self.assertEqual(m["goals"][1]["team"], "opponents")
        self.assertIsNotNone(m["rank_after"])
        # Les identifiants de plateforme des autres joueurs ne sortent pas
        self.assertNotIn("steam:mate", dumps(data))
        self.assertNotIn("epic:opp", dumps(data))

    def test_summary_and_side_lists(self):
        data = build_export(self.store, RankTable())
        mode = data["summary"][0]["modes"][0]
        self.assertEqual((mode["mode"], mode["games"], mode["wins"], mode["peak_mmr"]), ("2v2 classé", 1, 1, 1109.4))
        self.assertEqual(data["mmr_history"][0]["source"], "log")
        self.assertEqual(data["pings"][0]["ms"], 21.0)
        self.assertTrue(data["notes"])

    def test_written_file_is_valid_json_one_match_per_line(self):
        path = Path(self.tmp.name) / "export.json"
        self.assertEqual(write_export(path, self.store, RankTable()), 1)
        text = path.read_text(encoding="utf-8")
        self.assertEqual(json.loads(text)["matches"][0]["arena"], "DFH Stadium")
        self.assertEqual(sum(1 for line in text.splitlines() if '"mode": "2v2 classé"' in line and '"me"' in line), 1)

    def test_empty_history(self):
        empty = Store(Path(self.tmp.name) / "vide.db")
        try:
            data = json.loads(dumps(build_export(empty, RankTable())))
        finally:
            empty.close()
        self.assertEqual((data["summary"], data["matches"], data["mmr_history"], data["pings"]), ([], [], [], []))
