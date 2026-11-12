import tempfile
import unittest
from pathlib import Path

from rloverlay import autostart, config, gamemode
from rloverlay.winutil import GAME_EXE


class FakeServices:
    """Yoru et Luma simulés : enregistre les appels et tient le profil actif de Luma."""

    def __init__(self, profiles=("calme", "jeu", "nuit"), active="calme", luma_up=True, yoru_up=True):
        self.profiles, self.active, self.luma_up, self.yoru_up = list(profiles), active, luma_up, yoru_up
        self.calls = []

    def __call__(self, target, method, path, body):
        self.calls.append((target, method, path, body))
        if target == gamemode.YORU:
            return (200, {"manga_upscale_paused": body["active"]}) if self.yoru_up else (0, None)
        if not self.luma_up:
            return 0, None
        if method == "GET" and path == "/v1/profiles":
            return 200, {"profiles": [{"id": p, "name": p.title(), "active": p == self.active} for p in self.profiles]}
        if method == "POST" and path == "/v1/actions":
            self.active = body["parameters"]["profile_id"]
            return 202, {"accepted": True}
        return 404, None

    def yoru_states(self):
        return [body["active"] for target, _, _, body in self.calls if target == gamemode.YORU]


class TestGameMode(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name) / "with_game_state.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaults_change_nothing(self):
        fake = FakeServices()
        cfg = config.DEFAULTS["with_game"]
        self.assertEqual(gamemode.start(cfg, fake, self.state), {"yoru": False, "luma": None})
        self.assertEqual(gamemode.stop(cfg, fake, self.state), {"yoru": False, "luma": None})
        self.assertEqual(fake.calls, [])

    def test_yoru_paused_for_the_game_then_resumed(self):
        fake = FakeServices()
        cfg = {"pause_yoru": True}
        self.assertTrue(gamemode.start(cfg, fake, self.state)["yoru"])
        self.assertTrue(gamemode.stop(cfg, fake, self.state)["yoru"])
        self.assertEqual(fake.yoru_states(), [True, False])
        ttl = fake.calls[0][3]["ttl_seconds"]
        self.assertGreaterEqual(ttl, 3600)  # une pause oubliée expire seule côté Yoru

    def test_luma_profile_applied_then_previous_one_restored(self):
        fake = FakeServices(active="calme")
        cfg = {"luma_profile": "jeu"}
        self.assertEqual(gamemode.start(cfg, fake, self.state)["luma"], "jeu")
        self.assertEqual(fake.active, "jeu")
        self.assertTrue(self.state.exists())
        self.assertEqual(gamemode.stop(cfg, fake, self.state)["luma"], "calme")
        self.assertEqual(fake.active, "calme")
        self.assertFalse(self.state.exists())

    def test_a_profile_changed_by_hand_during_the_game_is_kept(self):
        fake = FakeServices(active="calme")
        cfg = {"luma_profile": "jeu"}
        gamemode.start(cfg, fake, self.state)
        fake.active = "nuit"  # choisi à la main pendant la partie
        self.assertIsNone(gamemode.stop(cfg, fake, self.state)["luma"])
        self.assertEqual(fake.active, "nuit")
        self.assertFalse(self.state.exists())

    def test_already_on_the_game_profile_or_unknown_profile_changes_nothing(self):
        fake = FakeServices(active="jeu")
        self.assertIsNone(gamemode.start({"luma_profile": "jeu"}, fake, self.state)["luma"])
        self.assertIsNone(gamemode.start({"luma_profile": "disparu"}, FakeServices(), self.state)["luma"])
        self.assertFalse(self.state.exists())
        self.assertIsNone(gamemode.stop({"luma_profile": "jeu"}, fake, self.state)["luma"])

    def test_luma_still_opening_is_waited_for_then_given_up(self):
        fake = FakeServices(luma_up=False)
        waits = []

        def sleep(seconds):
            waits.append(seconds)
            if len(waits) == 2:
                fake.luma_up = True  # Luma vient de s'ouvrir

        self.assertEqual(gamemode.start({"luma_profile": "jeu"}, fake, self.state, sleep=sleep, wait_sec=60)["luma"], "jeu")
        never = FakeServices(luma_up=False)
        self.assertIsNone(gamemode.start({"luma_profile": "jeu"}, never, self.state, sleep=lambda s: None,
                                         wait_sec=0)["luma"])

    def test_services_down_never_raise(self):
        fake = FakeServices(luma_up=False, yoru_up=False)
        cfg = {"pause_yoru": True, "luma_profile": "jeu"}
        self.assertEqual(gamemode.start(cfg, fake, self.state, sleep=lambda s: None, wait_sec=0),
                         {"yoru": False, "luma": None})
        self.assertEqual(gamemode.stop(cfg, fake, self.state), {"yoru": False, "luma": None})

    def test_real_request_to_a_closed_port_returns_zero(self):
        self.assertEqual(gamemode.request(("127.0.0.1", 9), "GET", "/v1/profiles"), (0, None))


class TestWatcherGameEnd(unittest.TestCase):
    def test_game_end_is_signalled_once_per_game(self):
        states = iter([False, True, True, False, False, True, False])
        starts, stops = [], []
        autostart.watch_loop(lambda: {GAME_EXE} if next(states) else set(), lambda: True, lambda: None,
                             lambda: True, sleep=lambda s: None, rounds=7,
                             on_game_start=lambda: starts.append(1), on_game_stop=lambda: stops.append(1))
        self.assertEqual((len(starts), len(stops)), (2, 2))


if __name__ == "__main__":
    unittest.main()
