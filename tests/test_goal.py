"""Objectif de session : calcul dans le moteur, déclenchement unique du carillon, son généré (jamais joué ici)."""

import io
import tempfile
import time
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace

from rloverlay import chime
from rloverlay.engine import Engine
from rloverlay.launchlog import LogEvent
from rloverlay.ranks import RankTable
from rloverlay.store import Store
from tests.test_core import ME_ID, ROSTER, upd


class TestGoalInView(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "t.db")
        self.cfg = {"count_casual": True, "postgame_seconds": 25,
                    "overlays": {"ingame": True, "postgame": True, "session": True, "players": True}}
        self.e = Engine(self.store, RankTable(), self.cfg)
        self.e.on_log_event(LogEvent("account", {"id": ME_ID, "name": "Moi"}), False)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def win(self, i: int, mu: float):
        self.e.on_log_event(LogEvent("mmr", {"mu": mu, "tier": 16, "playlist": 11, "at": time.time(),
                                             "party_size": 1}), False)
        self.e.on_stats_event("MatchCreated", {"MatchGuid": f"G{i}"})
        self.e.on_stats_event("UpdateState", upd(f"G{i}", ROSTER))
        self.e.on_stats_event("UpdateState", upd(f"G{i}", ROSTER, (2, 0)))
        self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": 0})

    def test_off_by_default_and_with_zero_target(self):
        self.assertIsNone(self.e.view()["goal"])
        self.cfg["session_goal"] = {"enabled": True, "kind": "wins", "target": 0}
        self.assertIsNone(self.e.view()["goal"])

    def test_unreadable_target_disables_the_goal_instead_of_breaking_the_view(self):
        # config.json modifié à la main : la vue entière (donc l'overlay) ne doit pas tomber
        for bad in ("abc", [1], {"x": 1}, float("nan"), float("inf"), float("-inf"), -3):
            self.cfg["session_goal"] = {"enabled": True, "kind": "wins", "target": bad}
            self.assertIsNone(self.e.view()["goal"], bad)
        self.cfg["session_goal"] = "oui"
        self.assertIsNone(self.e.view()["goal"])
        self.cfg["session_goal"] = {"enabled": True, "kind": "wins", "target": "7"}
        self.assertEqual(self.e.view()["goal"]["target"], 7)

    def test_unreadable_tilt_settings_do_not_break_the_view(self):
        for bad in ({"losses": "abc"}, {"mmr_drop": [1]}, "oui", {"losses": float("inf")}):
            self.cfg["tilt"] = bad
            self.e.view()  # ne doit pas lever

    def test_wins_goal_counts_session_wins(self):
        self.cfg["session_goal"] = {"enabled": True, "kind": "wins", "target": 2}
        self.assertEqual(self.e.view()["goal"], {"kind": "wins", "target": 2, "value": 0, "done": False})
        self.win(1, 50)
        self.assertEqual(self.e.view()["goal"]["value"], 1)
        self.win(2, 50.5)
        self.assertTrue(self.e.view()["goal"]["done"])
        self.e.reset_session()
        self.assertEqual(self.e.view()["goal"], {"kind": "wins", "target": 2, "value": 0, "done": False})

    def test_mmr_goal_follows_session_delta(self):
        self.cfg["session_goal"] = {"enabled": True, "kind": "mmr", "target": 15}
        self.win(1, 50)
        self.e.on_log_event(LogEvent("mmr", {"mu": 50.5, "tier": 16, "playlist": 11, "at": time.time(),
                                             "party_size": 1}), False)  # MMR exact : +10
        g = self.e.view()["goal"]
        self.assertEqual((g["kind"], g["value"], g["done"]), ("mmr", 10, False))
        self.win(2, 50.5)
        self.e.on_log_event(LogEvent("mmr", {"mu": 51, "tier": 16, "playlist": 11, "at": time.time(),
                                             "party_size": 1}), False)  # +20 sur la session
        self.assertTrue(self.e.view()["goal"]["done"])


class TestChimeTrigger(unittest.TestCase):
    """App._check_goal : un seul carillon, au passage à « atteint » (sans lancer l'app ni jouer de son)."""

    def make(self):
        from rloverlay.app import App

        played = []
        app = SimpleNamespace(_goal_seen=None, play_chime=lambda: played.append(True))
        return (lambda goal: App._check_goal(app, goal)), played

    def test_only_on_transition(self):
        check, played = self.make()
        g = lambda value, target=3: {"kind": "wins", "target": target, "value": value,  # noqa: E731
                                     "done": value >= target}
        check(g(3))           # déjà atteint au démarrage : rien
        check(g(3))
        self.assertEqual(played, [])
        check(g(0, 5))        # objectif changé : on repart, rien
        check(g(4, 5))
        check(g(5, 5))        # atteint : un carillon
        check(g(6, 5))        # et pas un de plus
        self.assertEqual(played, [True])
        check(None)           # objectif coupé puis remis alors qu'il est dépassé : rien
        check(g(6, 5))
        self.assertEqual(played, [True])
        check(g(0, 5))        # « Nouvelle session »
        check(g(5, 5))
        self.assertEqual(played, [True, True])


class TestChimeSound(unittest.TestCase):
    def test_wav_is_short_soft_and_ends_in_silence(self):
        data = chime.wav_bytes()
        with wave.open(io.BytesIO(data)) as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, chime.RATE))
            frames = w.readframes(w.getnframes())
            duration = w.getnframes() / w.getframerate()
        self.assertAlmostEqual(duration, chime.DURATION_SEC, places=2)
        values = [int.from_bytes(frames[i:i + 2], "little", signed=True) for i in range(0, len(frames), 2)]
        peak = max(abs(v) for v in values) / 32767
        self.assertLessEqual(peak, chime.PEAK + 0.001)   # jamais à pleine échelle
        self.assertGreater(peak, 0.3)
        self.assertEqual(values[-1], 0)                  # pas de clic à la fin
        self.assertLess(abs(values[0]), 200)             # ni au début

    def test_written_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sons" / "chime.wav"
            chime.write_wav(path)
            mtime = path.stat().st_mtime_ns
            chime.write_wav(path)
            self.assertEqual(path.stat().st_mtime_ns, mtime)


if __name__ == "__main__":
    unittest.main()
