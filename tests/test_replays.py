import tempfile
import time
import unittest
from pathlib import Path

from rloverlay import replays
from rloverlay.ranks import RankTable
from rloverlay.stats import build_stats
from rloverlay.store import Store

ME = "epic:aaaa"
OTHER = "epic:bbbb"


def parsed(start=1000.0, scores=(3, 1)):
    """Forme renvoyée par subtr-actor (get_summed_stats), réduite à ce que l'app lit."""
    def players(stats):
        return [{"player_id": {"Epic": "AAAA"}, "stats": stats}, {"player_id": {"Epic": "bbbb"}, "stats": stats}]
    return {
        "replay_meta": {"all_headers": [["Team0Score", scores[0]], ["Team1Score", scores[1]],
                                        ["MatchStartEpoch", {"QWord": str(int(start))}]]},
        "modules": {
            "boost": {"player_stats": players({
                "tracked_time": 300.0, "amount_collected": 2550.0, "amount_used": 1275.0, "boost_integral": 38250.0,
                "time_zero_boost": 30.0, "time_hundred_boost": 15.0, "big_pads_collected": 12,
                "small_pads_collected": 40, "big_pads_stolen": 3, "overfill_total": 255.0})},
            "movement": {"player_stats": players({
                "tracked_time": 300.0, "total_distance": 450000.0, "time_supersonic_speed": 45.0,
                "time_on_ground": 180.0, "time_low_air": 100.0, "time_high_air": 20.0})},
            "positioning": {"player_stats": players({
                "tracked_time": 290.0, "time_defensive_third": 100.0, "time_neutral_third": 120.0,
                "time_offensive_third": 70.0, "time_behind_ball": 200.0, "time_in_front_of_ball": 60.0,
                "time_level_with_ball": 30.0, "time_most_back": 110.0, "time_most_forward": 120.0})},
        },
    }


def save_match(store, start, my_team=0, mine=3, theirs=1):
    return store.save_match({
        "guid": f"g{start}", "account_id": ME, "playlist": 11, "ranked": 1, "started_at": start,
        "ended_at": start + 330, "my_team": my_team, "score_my": mine, "score_opp": theirs, "overtime": 0,
        "result": "W" if mine > theirs else "L", "mmr_before": 1000, "mmr_after": 1009, "mmr_exact": 1,
        "arena": None,
    }, [{"id": ME, "name": "Moi", "team": my_team, "is_me": True}])


class TestSummarize(unittest.TestCase):
    def test_units_and_player_ids(self):
        s = replays.summarize(parsed())
        self.assertEqual(s["start"], 1000.0)
        self.assertEqual(s["scores"], [3, 1])
        self.assertEqual(sorted(s["players"]), [ME, OTHER])  # identifiants en minuscules, comme l'historique
        me = s["players"][ME]
        self.assertEqual(me["bc"], 1000.0)   # 2550 / 255 × 100
        self.assertEqual(me["bi"], 15000.0)  # 50 de boost en moyenne sur 300 s
        self.assertEqual(me["dist"], 4500)   # mètres
        self.assertEqual((me["big"], me["small"], me["stolen"]), (12, 40, 3))

    def test_missing_score_header_means_zero(self):
        p = parsed()
        p["replay_meta"]["all_headers"] = [["Team0Score", 2]]
        s = replays.summarize(p)
        self.assertEqual(s["scores"], [2, 0])
        self.assertIsNone(s["start"])  # vieux replay sans MatchStartEpoch : jamais rattaché

    def test_player_key(self):
        self.assertEqual(replays.player_key({"Steam": 76561198000000000}), "steam:76561198000000000")
        self.assertIsNone(replays.player_key({"SplitScreen": 0}))
        self.assertIsNone(replays.player_key(None))


class TestFindMatch(unittest.TestCase):
    M = [{"id": 1, "started_at": 1008.0, "my_team": 0, "score_my": 3, "score_opp": 1},
         {"id": 2, "started_at": 2000.0, "my_team": 1, "score_my": 3, "score_opp": 1},
         {"id": 3, "started_at": 5000.0, "my_team": None, "score_my": 2, "score_opp": 4}]

    def test_same_start_and_score(self):
        self.assertEqual(replays.find_match(1000.0, [3, 1], self.M), 1)
        self.assertEqual(replays.find_match(2005.0, [1, 3], self.M), 2)  # tu étais orange : scores inversés
        self.assertEqual(replays.find_match(5000.0, [4, 2], self.M), 3)  # camp inconnu : les deux sens passent

    def test_rejects_other_score_or_time(self):
        self.assertIsNone(replays.find_match(1000.0, [1, 3], self.M))
        self.assertIsNone(replays.find_match(1000.0 + replays.START_TOLERANCE + 20, [3, 1], self.M))
        self.assertIsNone(replays.find_match(None, [3, 1], self.M))


class TestScan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store = Store(root / "t.db")
        self.store.upsert_account(ME, "Moi")
        self.dir = root / "DemosEpic"
        self.dir.mkdir()
        self.start = time.time() - 3600
        self.calls = []

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def fake(self, path):
        self.calls.append(path.name)
        if path.name.startswith("bad"):
            raise ValueError("replay illisible")
        return replays.summarize(parsed(self.start))

    def test_reads_once_links_and_feeds_the_stats_panel(self):
        match_id = save_match(self.store, self.start + 8)
        (self.dir / "a.replay").write_bytes(b"x")
        (self.dir / "bad.replay").write_bytes(b"y")
        self.assertEqual(replays.scan(self.store, [self.dir], self.fake), {"read": 1, "failed": 1, "linked": 1})
        self.assertEqual(self.store.replay_stats_by_match(ME)[match_id]["big"], 12)
        # Deuxième passage : rien n'est relu, pas même le fichier illisible
        self.assertEqual(replays.scan(self.store, [self.dir], self.fake), {"read": 0, "failed": 0, "linked": 0})
        self.assertEqual(sorted(self.calls), ["a.replay", "bad.replay"])
        stats = build_stats(self.store, RankTable({}), {"id": ME, "name": "Moi"})
        self.assertEqual(stats["matches"][0]["rp"]["bc"], 1000.0)

    def test_replay_saved_before_its_match_is_linked_later(self):
        (self.dir / "a.replay").write_bytes(b"x")
        self.assertEqual(replays.scan(self.store, [self.dir], self.fake)["linked"], 0)
        match_id = save_match(self.store, self.start + 8)
        self.assertEqual(replays.scan(self.store, [self.dir], self.fake), {"read": 0, "failed": 0, "linked": 1})
        self.assertIn(match_id, self.store.replay_stats_by_match(ME))

    def test_one_replay_per_match_and_none_for_another_score(self):
        save_match(self.store, self.start + 8)
        other = save_match(self.store, self.start + 4000, mine=0, theirs=5)
        (self.dir / "a.replay").write_bytes(b"x")
        (self.dir / "b.replay").write_bytes(b"xx")  # même partie sauvegardée deux fois
        self.assertEqual(replays.scan(self.store, [self.dir], self.fake)["linked"], 1)
        self.assertNotIn(other, self.store.replay_stats_by_match(ME))

    def test_changed_file_is_read_again(self):
        f = self.dir / "a.replay"
        f.write_bytes(b"x")
        replays.scan(self.store, [self.dir], self.fake)
        f.write_bytes(b"xxxx")
        self.assertEqual(replays.scan(self.store, [self.dir], self.fake)["read"], 1)

    def test_replay_dirs_sit_next_to_the_logs(self):
        game = Path(self.tmp.name) / "TAGame"
        (game / "Logs").mkdir(parents=True)
        (game / "DemosEpic").mkdir()
        self.assertEqual(replays.replay_dirs(game / "Logs" / "Launch.log"), [game / "DemosEpic"])
        self.assertEqual(replays.replay_dirs(None), [])


if __name__ == "__main__":
    unittest.main()
