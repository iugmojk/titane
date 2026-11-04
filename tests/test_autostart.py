import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rloverlay import autostart, companions
from rloverlay.winutil import GAME_EXE, IS_WINDOWS


def run(states, app_running=False, enabled=None, extras=None):
    """Joue le veilleur sur une suite d'états du jeu (True = lancé) ; renvoie le nombre de lancements."""
    seq = iter(states)
    launched = []
    flags = iter(enabled or [True] * len(states))
    autostart.watch_loop(lambda: {GAME_EXE} if next(seq) else {"explorer.exe"}, lambda: app_running,
                         lambda: launched.append(1), lambda: next(flags), sleep=lambda s: None, rounds=len(states),
                         on_game_start=(lambda: extras.append(1)) if extras is not None else (lambda: None))
    return len(launched)


class TestWatchLoop(unittest.TestCase):
    def test_launches_once_when_the_game_starts(self):
        self.assertEqual(run([False, True, True, True]), 1)

    def test_game_already_running_when_the_watcher_starts(self):
        self.assertEqual(run([True, True]), 1)

    def test_not_relaunched_while_the_same_game_runs_but_again_next_time(self):
        self.assertEqual(run([True, True, False, True]), 2)

    def test_app_already_open(self):
        self.assertEqual(run([False, True], app_running=True), 0)

    def test_stops_when_the_option_is_unchecked(self):
        self.assertEqual(run([False, True], enabled=[True, False]), 0)

    def test_companions_open_at_each_game_start_even_if_the_app_is_open(self):
        extras = []
        run([False, True, True, False, True], app_running=True, extras=extras)
        self.assertEqual(len(extras), 2)


class TestCompanions(unittest.TestCase):
    def test_settings_read_without_rewriting_the_config(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"RLOVERLAY_HOME": d}):
            self.assertEqual(companions.settings(), {"spotify": False, "luma": False, "dashboard": False, "unload_lmstudio": False})
            path = Path(d) / "config.json"
            path.write_text(json.dumps({"with_game": {"spotify": True}}), encoding="utf-8")
            self.assertEqual(companions.settings(), {"spotify": True, "luma": False, "dashboard": False, "unload_lmstudio": False})
            path.write_text("{abîmé", encoding="utf-8")
            self.assertEqual(companions.settings(), {"spotify": False, "luma": False, "dashboard": False, "unload_lmstudio": False})
            self.assertTrue(path.exists())  # la config illisible reste à sa place

    def test_opens_only_what_is_checked(self):
        with mock.patch.object(companions, "open_luma") as luma, \
                mock.patch.object(companions, "open_spotify") as spotify:
            companions.open_all({"spotify": False, "luma": True}, lambda exe: set())
        luma.assert_called_once()
        spotify.assert_not_called()

    def test_dashboard_comes_last_so_it_stays_in_front_of_spotify(self):
        order = []
        with mock.patch.object(companions, "open_luma", side_effect=lambda: order.append("luma")), \
                mock.patch.object(companions, "open_spotify", side_effect=lambda p: order.append("spotify")):
            companions.open_all({"spotify": True, "luma": True, "dashboard": True}, lambda exe: set(),
                                show_dashboard=lambda: order.append("dashboard"))
            companions.open_all({"spotify": False, "luma": False, "dashboard": False}, lambda exe: set(),
                                show_dashboard=lambda: order.append("dashboard"))
        self.assertEqual(order, ["luma", "spotify", "dashboard"])

    def test_lmstudio_unloaded_only_when_checked_and_running(self):
        calls = []
        run = lambda args, **kw: calls.append(args)
        with mock.patch.object(companions, "IS_WINDOWS", True),                 mock.patch.object(companions, "lms_exe", return_value=Path("lms.exe")):
            self.assertFalse(companions.unload_lmstudio(lambda exe: set(), run=run))
            self.assertEqual(calls, [])  # LM Studio fermé : la commande réveillerait son service
            self.assertTrue(companions.unload_lmstudio(lambda exe: {1} if exe == "lm studio.exe" else set(),
                                                       run=run))
        self.assertEqual(calls, [["lms.exe", "unload", "--all"]])
        with mock.patch.object(companions, "unload_lmstudio") as unload,                 mock.patch.object(companions, "open_spotify"), mock.patch.object(companions, "open_luma"):
            companions.open_all({"spotify": False, "luma": False}, lambda exe: set())
            unload.assert_not_called()
            companions.open_all({"unload_lmstudio": True}, lambda exe: set())
            unload.assert_called_once()

    def test_lmstudio_unload_failure_is_harmless(self):
        def run(args, **kw):
            raise subprocess.TimeoutExpired(args, 30)
        with mock.patch.object(companions, "IS_WINDOWS", True),                 mock.patch.object(companions, "lms_exe", return_value=Path("lms.exe")):
            self.assertFalse(companions.unload_lmstudio(lambda exe: {1}, run=run))

    def place(self, windows, placed_after):
        """Joue le placement : windows = fenêtre trouvée à chaque tour, placed_after = tours où elle est en place."""
        seq = iter(windows)
        moves = []
        state = {"n": 0}

        def placed(hwnd, hmon):
            state["n"] += 1
            return state["n"] > placed_after

        ok = companions.keep_in_place(lambda: next(seq, 7), (1, (0, 0, 10, 10)), sleep=lambda s: None,
                                      place=lambda hwnd, work: moves.append(hwnd), placed=placed)
        return ok, moves

    def test_waits_for_the_window_then_places_it_once(self):
        ok, moves = self.place([None, None, 7], placed_after=1)
        self.assertTrue(ok)
        self.assertEqual(moves, [7])

    def test_puts_it_back_when_the_app_moves_it(self):
        ok, moves = self.place([7], placed_after=3)
        self.assertTrue(ok)
        self.assertEqual(moves, [7, 7, 7])

    def test_gives_up_when_the_window_never_comes(self):
        self.assertFalse(companions.keep_in_place(lambda: None, (1, (0, 0, 10, 10)), sleep=lambda s: None,
                                                  place=lambda h, w: None, placed=lambda h, m: False))


class TestSync(unittest.TestCase):
    def test_writes_only_what_changes(self):
        cmd = autostart.watch_command()
        for on, current, expected in ((True, None, [True]), (True, "ancien chemin", [True]), (True, cmd, []),
                                      (False, cmd, [False]), (False, None, [])):
            calls = []
            with mock.patch.object(autostart, "registered", return_value=current), \
                    mock.patch.object(autostart, "set_enabled", side_effect=calls.append):
                autostart.sync(on)
            self.assertEqual(calls, expected, (on, current))

    def test_command_runs_the_watch_script_without_console(self):
        cmd = autostart.watch_command()
        self.assertIn("watch-game.pyw", cmd)
        self.assertTrue(autostart.WATCH_SCRIPT.exists())


@unittest.skipUnless(IS_WINDOWS, "Windows seulement")
class TestWindows(unittest.TestCase):
    def test_process_snapshot_sees_this_process(self):
        exes = autostart.running_exes()
        self.assertTrue(any(e.startswith("python") for e in exes), sorted(exes)[:10])

    def test_pids_of_finds_this_process(self):
        exe = next(e for p, e in autostart.processes() if p == os.getpid())
        self.assertIn(os.getpid(), autostart.pids_of(exe))

    def test_second_monitor_is_not_the_primary(self):
        target = companions.second_monitor()
        if target is not None:
            left, top, right, bottom = target[1]
            self.assertTrue(right > left and bottom > top)

    def test_dashboard_event_is_read_once_even_if_sent_before_the_app_opens_it(self):
        name = f"Local\\Carbone.RLOverlay.test.event.{os.getpid()}"
        watcher = autostart.event(name)
        autostart.fire(watcher)
        app = autostart.event(name)  # l'app ouvre l'événement après le signal
        self.assertTrue(autostart.fired(app))
        self.assertFalse(autostart.fired(app))

    def test_named_mutex(self):
        name = f"Local\\Carbone.RLOverlay.test.{os.getpid()}"
        self.assertFalse(autostart.mutex_exists(name))
        handle, taken = autostart.hold_mutex(name)
        self.assertTrue(handle)
        self.assertFalse(taken)
        self.assertTrue(autostart.mutex_exists(name))
        self.assertTrue(autostart.hold_mutex(name)[1])  # déjà pris


if __name__ == "__main__":
    unittest.main()
