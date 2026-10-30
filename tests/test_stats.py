import tempfile
import time
import unittest
from pathlib import Path

from rloverlay.ranks import RankTable
from rloverlay.stats import build_stats
from rloverlay.store import Store

ME = "epic:me"


def match(store, at, pl=11, result="W", before=1100, after=1109, exact=1, players=(), goals=()):
    return store.save_match({
        "guid": f"g{at}", "account_id": ME, "playlist": pl, "ranked": int(pl in (10, 11, 13)),
        "started_at": at - 300, "ended_at": at, "my_team": 0, "score_my": 3, "score_opp": 1, "overtime": 0,
        "result": result, "mmr_before": before, "mmr_after": after, "mmr_exact": exact, "arena": None,
    }, [{"id": ME, "name": "Moi", "team": 0, "is_me": True}, *players], goals)


class TestStats(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "t.db")
        self.store.upsert_account(ME, "Moi")
        self.t = time.time() - 3 * 86400

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def build(self):
        return build_stats(self.store, RankTable(), {"id": ME, "name": "Moi"})

    def test_peak_counts_real_and_manual_values_only(self):
        t = self.t
        self.store.add_snapshot(ME, 11, 1180, None, None, "log", t)
        self.store.add_snapshot(ME, 11, 1203, None, None, "manuel", t + 60)
        self.store.add_snapshot(ME, 11, 1183, None, None, "log", t + 120)
        # Une estimation de l'overlay ne vit que dans la partie : jamais un peak
        match(self.store, t + 200, before=1183, after=1250, exact=0)
        mode = self.build()["modes"][0]
        self.assertEqual(mode["peak"]["mmr"], 1203)
        self.assertTrue(mode["peak"]["approx"])
        self.assertEqual(mode["peak_rank"]["name"], "Champion II")
        self.assertEqual(mode["current"], {"mmr": 1183, "at": t + 120, "approx": False})

    def test_equal_real_value_replaces_a_manual_peak(self):
        self.store.add_snapshot(ME, 11, 1203, None, None, "manuel", self.t)
        self.store.add_snapshot(ME, 11, 1190, None, None, "log", self.t + 60)
        self.store.add_snapshot(ME, 11, 1203, None, None, "remote", self.t + 120)
        match(self.store, self.t + 200)
        self.assertFalse(self.build()["modes"][0]["peak"]["approx"])

    def test_casual_has_no_rank_and_modes_without_games_are_hidden(self):
        self.store.add_snapshot(ME, 2, 1400, None, None, "log", self.t)
        self.store.add_snapshot(ME, 65, 1407, None, None, "log", self.t)  # relevé de recherche seul
        match(self.store, self.t + 100, pl=2, before=None, after=None, exact=0)
        s = self.build()
        self.assertEqual([m["id"] for m in s["modes"]], [2])
        self.assertIsNone(s["modes"][0]["rank"])
        self.assertIsNone(s["modes"][0]["thresholds"])
        self.assertIn("65", s["points"])  # la courbe garde tous les relevés

    def test_matches_counts_and_points(self):
        match(self.store, self.t, result="W")
        match(self.store, self.t + 400, result="A")
        self.store.add_snapshot(ME, 11, 1109, None, None, "log", self.t + 10)
        s = self.build()
        m = s["modes"][0]
        self.assertEqual((m["games"], m["wins"], m["losses"]), (2, 1, 1))  # l'abandon compte en défaite
        self.assertEqual(len(s["matches"]), 2)
        self.assertEqual(s["matches"][0]["d"], time.strftime("%Y-%m-%d", time.localtime(self.t)))
        self.assertEqual(s["points"]["11"], [[self.t + 10, 1109, 0]])
        self.assertEqual(len(m["thresholds"]), 22)

    def test_frequent_players_need_two_games_and_keep_latest_name(self):
        mate = {"id": "psn:1", "name": "Ancien", "team": 0}
        opp = {"id": "steam:2", "name": "Adv", "team": 1}
        match(self.store, self.t, players=[mate, opp])
        match(self.store, self.t + 400, result="L", players=[{**mate, "name": "Nouveau"}])
        p = self.store.frequent_players(ME)
        self.assertEqual(p["mates"], [{"name": "Nouveau", "platform": "psn", "games": 2, "wins": 1,
                                       "last_at": self.t + 400}])
        self.assertEqual(p["opponents"], [])  # croisé une seule fois

    def test_match_sheet_lists_other_players_goals_and_known_mmr(self):
        mate = {"id": "psn:1", "name": "Pote", "team": 0, "score": 320, "goals": 1, "assists": 2, "saves": 0,
                "shots": 3, "demos": 1, "mmr": 1102.4}
        bot = {"id": None, "name": "Bot", "team": 1, "score": 90}
        match(self.store, self.t, players=[bot, mate],
              goals=[{"team": 0, "mine": True, "kmh": 98.26, "at": self.t - 250},
                     {"team": 1, "mine": False, "kmh": None, "at": self.t - 100}])
        self.store.save_player_mmr({"psn:1": {"2v2": {"mmr": 1130.6, "tier": "Champion II"}}}, at=self.t - 400 * 86400)
        s = self.build()
        m = s["matches"][0]
        self.assertEqual(m["ps"], [["psn:1", "Pote", 1, 320, 1, 2, 0, 3, 1, 1102],
                                   [None, "Bot", 0, 90, None, None, None, None, None, None]])
        self.assertEqual(m["gl"], [[50, 1, 1, 98.3], [200, 0, 0, None]])
        # Même ancien, le dernier MMR connu d'un joueur reste affiché dans sa fiche
        self.assertEqual(s["player_mmr"]["psn:1"]["2v2"]["mmr"], 1131)

    def test_no_account(self):
        self.assertEqual(build_stats(self.store, RankTable(), None)["matches"], [])
        self.assertEqual(self.store.last_account(), {"id": ME, "name": "Moi"})


if __name__ == "__main__":
    unittest.main()
