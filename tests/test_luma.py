import json
import tempfile
import unittest
from pathlib import Path

from rloverlay.engine import Engine
from rloverlay.launchlog import LogEvent
from rloverlay.luma import LumaLink, goal_event, normalize_colour
from rloverlay.ranks import RankTable
from rloverlay.store import Store
from tests.test_core import ME_ID, ROSTER, upd


class TestGoalEvent(unittest.TestCase):
    def test_side_and_team_follow_the_scorer(self):
        self.assertEqual(goal_event(0, 0), {"event": "goal", "side": "mine", "team": "blue"})
        self.assertEqual(goal_event(1, 0), {"event": "goal", "side": "opponent", "team": "orange"})
        self.assertEqual(goal_event(1, 1, "e06b00")["colour"], "#E06B00")
        self.assertNotIn("colour", goal_event(1, 1, "orange"))

    def test_unknown_teams_send_nothing(self):
        self.assertIsNone(goal_event(None, 0))
        self.assertIsNone(goal_event(0, None))
        self.assertIsNone(goal_event(2, 0))

    def test_colours_are_normalized(self):
        self.assertEqual(normalize_colour("#1873ff"), "#1873FF")
        self.assertEqual(normalize_colour(" 1873FF "), "#1873FF")
        self.assertIsNone(normalize_colour("#1873F"))
        self.assertIsNone(normalize_colour(0x1873FF))


class TestLumaLink(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.cfg = {"luma": {"goal_flash": True, "port": 43200}}
        self.link = LumaLink(self.cfg, post=lambda port, body: self.sent.append((port, json.loads(body))) or 200)

    def test_goal_is_sent_as_a_game_event(self):
        self.link.on_goal(0, 0, "1873FF").join(2)
        port, body = self.sent[0]
        self.assertEqual(port, 43200)
        self.assertEqual(body["action"], "game_event")
        self.assertEqual(body["parameters"], {"event": "goal", "side": "mine", "team": "blue",
                                              "colour": "#1873FF"})
        self.assertEqual(len(body["request_id"]), 36)

    def test_option_off_sends_nothing(self):
        self.cfg["luma"]["goal_flash"] = False
        self.assertIsNone(self.link.on_goal(0, 0))
        self.assertEqual(self.sent, [])

    def test_closed_luma_is_silent(self):
        def refuse(port, body):
            raise ConnectionRefusedError("Luma fermé")

        link = LumaLink({}, post=refuse)
        link.on_goal(1, 1).join(2)  # aucune exception ne remonte


class TestEngineGoal(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "t.db")
        self.e = Engine(self.store, RankTable(), {"count_casual": True, "postgame_seconds": 25,
                                                  "overlays": {}})
        self.e.on_log_event(LogEvent("account", {"id": ME_ID, "name": "DemoPlayer"}), False)
        self.goals = []
        self.e.on_goal = lambda *args: self.goals.append(args)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_goals_carry_my_team_and_the_game_colour(self):
        state = upd("g1", ROSTER)
        state["Game"]["Teams"][1]["ColorPrimary"] = "E06B00"
        self.e.on_stats_event("MatchCreated", {"MatchGuid": "g1"})
        self.e.on_stats_event("UpdateState", state)
        self.e.on_stats_event("GoalScored", {"MatchGuid": "g1", "Scorer": {"Name": "Mate", "TeamNum": 0}})
        self.e.on_stats_event("GoalScored", {"MatchGuid": "g1", "Scorer": {"Name": "Opp1", "TeamNum": 1}})
        self.assertEqual(self.goals, [(0, 0, None), (1, 0, "E06B00")])

    def test_no_goal_outside_a_match(self):
        self.e.on_stats_event("GoalScored", {"Scorer": {"Name": "Moi", "TeamNum": 0}})
        self.assertEqual(self.goals, [])


if __name__ == "__main__":
    unittest.main()
