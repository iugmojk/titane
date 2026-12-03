import tempfile
import time
import unittest
from pathlib import Path

from rloverlay.engine import GOAL_SHOW_SEC, Engine, goal_kmh, hit_kmh
from rloverlay.launchlog import LogEvent
from rloverlay.ranks import RankTable
from rloverlay.stats import build_stats
from rloverlay.store import Store
from tests.test_core import ME_ID, ROSTER, upd


def roster(goals=0, saves=0, shots=0):
    me = {**ROSTER[0], "Goals": goals, "Assists": 1, "Saves": saves, "Shots": shots, "Demos": 0}
    return [me, *ROSTER[1:]]


class TestGoalSpeed(unittest.TestCase):
    def test_kmh_and_unreal_units(self):
        self.assertEqual(goal_kmh(87.3), 87.3)
        self.assertEqual(goal_kmh(3000), 108.0)  # uu/s (cm/s) -> km/h
        for bad in (None, 0, -5, True, float("nan"), "90"):
            self.assertIsNone(goal_kmh(bad))


class MatchCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "t.db")
        self.cfg = {"count_casual": True, "postgame_seconds": 25,
                    "overlays": {"ingame": True, "postgame": True, "session": True, "players": True}}
        self.e = Engine(self.store, RankTable(), self.cfg)
        self.e.on_log_event(LogEvent("account", {"id": ME_ID, "name": "DemoPlayer"}), False)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def queue(self, mu):
        self.e.on_log_event(LogEvent("mmr", {"mu": mu, "tier": 16, "playlist": 11, "at": time.time(),
                                             "party_size": 1}), False)

    def play(self, guid, winner=0, speeds=(), scorer=("DemoPlayer", 0)):
        self.e.on_stats_event("MatchCreated", {"MatchGuid": guid})
        self.e.on_stats_event("UpdateState", upd(guid, roster()))
        for sp in speeds:
            self.e.on_stats_event("GoalScored", {"MatchGuid": guid, "GoalSpeed": sp,
                                                 "Scorer": {"Name": scorer[0], "TeamNum": scorer[1]}})
        self.e.on_stats_event("UpdateState", upd(guid, roster(len(speeds), 3, 4), (len(speeds) + 1, 1)))
        self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": winner})


class TestMatchStats(MatchCase):
    def test_goal_speed_shows_in_game_then_fades(self):
        self.e.on_stats_event("MatchCreated", {"MatchGuid": "g1"})
        self.e.on_stats_event("UpdateState", upd("g1", roster()))
        self.e.on_stats_event("GoalScored", {"MatchGuid": "g1", "GoalSpeed": 3000,
                                             "Scorer": {"Name": "DemoPlayer", "TeamNum": 0}})
        goal = self.e.view()["ingame"]["goal"]
        self.assertEqual((goal["kmh"], goal["mine"], goal["record"]), (108.0, True, False))
        self.e.match["last_goal"]["at"] -= GOAL_SHOW_SEC + 1
        self.e.tick()
        self.assertTrue(self.e.dirty)
        self.assertIsNone(self.e.view()["ingame"]["goal"])

    def test_same_name_in_the_other_team_is_not_me(self):
        self.e.on_stats_event("MatchCreated", {"MatchGuid": "g1"})
        self.e.on_stats_event("UpdateState", upd("g1", roster()))
        self.e.on_stats_event("GoalScored", {"MatchGuid": "g1", "GoalSpeed": 95,
                                             "Scorer": {"Name": "DemoPlayer", "TeamNum": 1}})
        self.assertFalse(self.e.view()["ingame"]["goal"]["mine"])

    def test_postgame_stats_and_speed_record(self):
        self.play("g1", speeds=(80.0, 104.5))
        pg = self.e.view()["postgame"]
        self.assertEqual(pg["me"], {"score": 300, "goals": 2, "assists": 1, "saves": 3, "shots": 4, "demos": 0})
        self.assertEqual(pg["fastest_goal"], 104.5)
        self.assertFalse(pg["goal_record"])  # premier but mesuré : rien à battre

        self.play("g2", speeds=(90.0,))
        self.assertFalse(self.e.view()["postgame"]["goal_record"])
        self.play("g3", speeds=(112.0,))
        self.assertTrue(self.e.view()["postgame"]["goal_record"])
        self.assertEqual(self.store.fastest_goal(ME_ID), 112.0)

        rows = build_stats(self.store, RankTable(), {"id": ME_ID, "name": "DemoPlayer"})["matches"]
        self.assertEqual([(m["g"], m["sv"], m["sh"], m["fg"]) for m in rows],
                         [(2, 3, 4, 104.5), (1, 3, 4, 90.0), (1, 3, 4, 112.0)])

    def test_opponent_goals_are_kept_but_not_counted_as_mine(self):
        self.play("g1", winner=1, speeds=(130.0,), scorer=("Opp1", 1))
        self.assertIsNone(self.e.view()["postgame"]["fastest_goal"])
        self.assertIsNone(self.store.fastest_goal(ME_ID))

    def test_record_is_read_from_history_after_restart(self):
        self.play("g1", speeds=(100.0,))
        e2 = Engine(self.store, RankTable(), self.cfg)
        e2.on_log_event(LogEvent("account", {"id": ME_ID, "name": "DemoPlayer"}), False)
        e2.on_stats_event("MatchCreated", {"MatchGuid": "g2"})
        e2.on_stats_event("UpdateState", upd("g2", roster()))
        e2.on_stats_event("GoalScored", {"MatchGuid": "g2", "GoalSpeed": 101,
                                         "Scorer": {"Name": "DemoPlayer", "TeamNum": 0}})
        self.assertTrue(e2.view()["ingame"]["goal"]["record"])



class TestTouchesAndHits(MatchCase):
    def hit(self, guid, uu, *who, replay=False):
        self.e.on_stats_event("BallHit", {"MatchGuid": guid, "Players": [
            {"Name": n, "TeamNum": t, "Shortcut": sc} for n, t, sc in who], "Ball": {"PostHitSpeed": uu}})

    def test_hit_kmh(self):
        self.assertEqual(hit_kmh(3000), 108.0)
        self.assertEqual(hit_kmh(87.3), 3.1)  # toujours des uu/s, même petites
        for bad in (None, 0, -1, True, float("nan"), 9000):
            self.assertIsNone(hit_kmh(bad))

    def test_touches_strongest_hit_and_demos_taken_are_saved(self):
        g = "g1"
        self.e.on_stats_event("MatchCreated", {"MatchGuid": g})
        me = {**roster()[0], "Touches": 4}
        self.e.on_stats_event("UpdateState", upd(g, [me, *roster()[1:]]))
        self.hit(g, 2000, ("DemoPlayer", 0, 1))
        self.hit(g, 3000, ("DemoPlayer", 0, 1))
        self.hit(g, 1500, ("DemoPlayer", 0, 1))
        self.hit(g, 5000, ("DemoPlayer", 0, 1), ("Opp1", 1, 3))  # 50/50 : à personne
        self.e.on_stats_event("GoalReplayStart", {"MatchGuid": g})
        self.hit(g, 5500, ("DemoPlayer", 0, 1))                   # ralenti du but : ignoré
        self.e.on_stats_event("GoalReplayEnd", {"MatchGuid": g})
        self.hit(g, 2500, ("Opp1", 1, 3))
        for _ in range(2):
            self.e.on_stats_event("StatfeedEvent", {"MatchGuid": g, "EventName": "Demolish",
                                                    "MainTarget": {"Name": "Opp1", "TeamNum": 1, "Shortcut": 3},
                                                    "SecondaryTarget": {"Name": "DemoPlayer", "TeamNum": 0, "Shortcut": 1}})
        self.e.on_stats_event("UpdateState", upd(g, [{**me, "Touches": 9}, *roster()[1:]], (1, 0)))
        self.e.on_stats_event("MatchEnded", {"MatchGuid": g, "WinnerTeamNum": 0})
        rows = {r["name"]: r for r in self.store.db.execute("SELECT * FROM match_players")}
        self.assertEqual((rows["DemoPlayer"]["touches"], rows["DemoPlayer"]["demoed"], rows["DemoPlayer"]["hit_max"]), (9, 2, 108.0))
        self.assertEqual((rows["Opp1"]["demoed"], rows["Opp1"]["hit_max"]), (None, 90.0))
        m = build_stats(self.store, RankTable(), {"id": ME_ID, "name": "DemoPlayer"})["matches"][0]
        self.assertEqual((m["tc"], m["dd"], m["hm"]), (9, 2, 108.0))

    def test_replay_flag_from_update_state(self):
        g = "g1"
        self.e.on_stats_event("MatchCreated", {"MatchGuid": g})
        state = upd(g, roster())
        state["Game"]["bReplay"] = True
        self.e.on_stats_event("UpdateState", state)
        self.hit(g, 3000, ("DemoPlayer", 0, 1))
        me = next(p for p in self.e.match["players"].values() if p["is_me"])
        self.assertIsNone(me.get("hit_max"))

class TestTilt(MatchCase):
    def test_loss_streak(self):
        for i in range(2):
            self.play(f"g{i}", winner=1)
        self.assertIsNone(self.e.view()["tilt"])
        self.play("g2", winner=1)
        self.assertEqual(self.e.view()["tilt"], {"reason": "streak", "losses": 3, "mmr_delta": None})
        self.cfg["tilt"] = {"enabled": False}
        self.assertIsNone(self.e.view()["tilt"])

    def test_win_ends_the_alert_and_threshold_is_configurable(self):
        self.cfg["tilt"] = {"enabled": True, "losses": 2, "mmr_drop": 0}
        self.play("g0", winner=1)
        self.play("g1", winner=1)
        self.assertEqual(self.e.view()["tilt"]["losses"], 2)
        self.play("g2", winner=0)
        self.assertIsNone(self.e.view()["tilt"])

    def test_mmr_drop_over_the_session(self):
        self.cfg["tilt"] = {"enabled": True, "losses": 0, "mmr_drop": 40}
        self.queue(50.1456)  # 1103
        self.play("g0", winner=1)
        self.queue(47.5)     # 1050
        tilt = self.e.view()["tilt"]
        self.assertEqual(tilt["reason"], "drop")
        self.assertLessEqual(tilt["mmr_delta"], -40)


if __name__ == "__main__":
    unittest.main()
