import os
import unittest
from unittest import mock

from rloverlay import autostart
from rloverlay.winutil import GAME_EXE, IS_WINDOWS


def run(states, app_running=False, enabled=None):
    """Joue le veilleur sur une suite d'états du jeu (True = lancé) ; renvoie le nombre de lancements."""
    seq = iter(states)
    launched = []
    flags = iter(enabled or [True] * len(states))
    autostart.watch_loop(lambda: {GAME_EXE} if next(seq) else {"explorer.exe"}, lambda: app_running,
                         lambda: launched.append(1), lambda: next(flags), sleep=lambda s: None, rounds=len(states))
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
