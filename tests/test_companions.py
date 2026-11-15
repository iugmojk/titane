"""Tests de la logique pure des applis ouvertes avec le jeu (companions.py).

Rien de réel : processus, fenêtres, écrans, os.startfile et subprocess sont remplacés par des faux.
"""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rloverlay import companions, config


class TestSettings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "config.json"
        p = mock.patch.object(companions.config, "config_path", return_value=self.path)
        p.start()
        self.addCleanup(p.stop)

    def test_missing_file_gives_defaults(self):
        self.assertEqual(companions.settings(), config.DEFAULTS["with_game"])

    def test_user_values_override_defaults(self):
        self.path.write_text(json.dumps({"with_game": {"spotify": True, "luma_profile": "p1"}}), encoding="utf-8")
        s = companions.settings()
        self.assertTrue(s["spotify"])
        self.assertEqual(s["luma_profile"], "p1")
        self.assertFalse(s["dashboard"])  # les clés absentes gardent leur valeur par défaut
        self.assertEqual(set(s), set(config.DEFAULTS["with_game"]))

    def test_unknown_keys_are_kept(self):
        self.path.write_text(json.dumps({"with_game": {"futur": 1}}), encoding="utf-8")
        self.assertEqual(companions.settings()["futur"], 1)

    def test_corrupt_or_wrongly_typed_files(self):
        for text in ("{pas du json", "[1, 2]", "null", '{"with_game": 5}', '{"with_game": null}', ""):
            self.path.write_text(text, encoding="utf-8")
            self.assertEqual(companions.settings(), config.DEFAULTS["with_game"], text)

    def test_does_not_rewrite_the_file(self):
        self.path.write_text('{"with_game": {"spotify": true}}', encoding="utf-8")
        before = self.path.read_text(encoding="utf-8")
        companions.settings()
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)

    def test_defaults_dict_is_not_mutated(self):
        self.path.write_text('{"with_game": {"spotify": true}}', encoding="utf-8")
        companions.settings()
        self.assertFalse(config.DEFAULTS["with_game"]["spotify"])


class TestOpenAll(unittest.TestCase):
    def run_open_all(self, cfg):
        calls = []
        with mock.patch.object(companions, "unload_lmstudio", lambda pids: calls.append("lmstudio")), \
                mock.patch.object(companions, "open_luma", lambda: calls.append("luma")), \
                mock.patch.object(companions, "open_spotify", lambda pids: calls.append("spotify")):
            companions.open_all(cfg, lambda name: set(), lambda: calls.append("dashboard"))
        return calls

    def test_nothing_checked_opens_nothing(self):
        self.assertEqual(self.run_open_all({}), [])
        self.assertEqual(self.run_open_all({"luma": False, "spotify": False}), [])

    def test_order_is_lmstudio_luma_spotify_dashboard(self):
        cfg = {"dashboard": True, "spotify": True, "luma": True, "unload_lmstudio": True}
        self.assertEqual(self.run_open_all(cfg), ["lmstudio", "luma", "spotify", "dashboard"])

    def test_only_checked_apps(self):
        self.assertEqual(self.run_open_all({"spotify": True, "dashboard": True}), ["spotify", "dashboard"])
        self.assertEqual(self.run_open_all({"luma": True}), ["luma"])

    def test_default_dashboard_callback_is_harmless(self):
        with mock.patch.object(companions, "open_spotify"), mock.patch.object(companions, "open_luma"):
            companions.open_all({"dashboard": True}, lambda name: set())

    def test_pids_function_is_passed_through(self):
        pids = lambda name: {1}  # noqa: E731
        with mock.patch.object(companions, "unload_lmstudio") as u, mock.patch.object(companions, "open_spotify") as s:
            companions.open_all({"unload_lmstudio": True, "spotify": True}, pids)
        u.assert_called_once_with(pids)
        s.assert_called_once_with(pids)


class TestLumaShortcut(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def make_lnk(self, sub):
        d = self.root / sub / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        d.mkdir(parents=True)
        (d / "Luma.lnk").write_bytes(b"")
        return d / "Luma.lnk"

    def env(self, appdata, programdata):
        return mock.patch.dict(companions.os.environ, {"APPDATA": str(self.root / appdata),
                                                       "PROGRAMDATA": str(self.root / programdata)})

    def test_found_in_appdata(self):
        lnk = self.make_lnk("a")
        with self.env("a", "p"):
            self.assertEqual(companions.luma_shortcut(), lnk)

    def test_appdata_preferred_over_programdata(self):
        lnk = self.make_lnk("a")
        self.make_lnk("p")
        with self.env("a", "p"):
            self.assertEqual(companions.luma_shortcut(), lnk)

    def test_falls_back_to_programdata(self):
        lnk = self.make_lnk("p")
        with self.env("a", "p"):
            self.assertEqual(companions.luma_shortcut(), lnk)

    def test_missing(self):
        with self.env("a", "p"):
            self.assertIsNone(companions.luma_shortcut())

    def test_no_environment(self):
        with mock.patch.dict(companions.os.environ, clear=True):
            self.assertIsNone(companions.luma_shortcut())

    def test_open_luma_without_shortcut_or_off_windows(self):
        with mock.patch.object(companions, "luma_shortcut", return_value=None), \
                mock.patch.object(companions.os, "startfile", create=True) as start:
            self.assertFalse(companions.open_luma())
        start.assert_not_called()
        with mock.patch.object(companions, "luma_shortcut", return_value=Path("x.lnk")), \
                mock.patch.object(companions, "IS_WINDOWS", False), \
                mock.patch.object(companions.os, "startfile", create=True) as start:
            self.assertFalse(companions.open_luma())
        start.assert_not_called()

    def test_open_luma_starts_the_shortcut(self):
        lnk = Path("Luma.lnk")
        with mock.patch.object(companions, "luma_shortcut", return_value=lnk), \
                mock.patch.object(companions, "IS_WINDOWS", True), \
                mock.patch.object(companions.os, "startfile", create=True) as start:
            self.assertTrue(companions.open_luma())
        start.assert_called_once_with(lnk)


class TestUnloadLmStudio(unittest.TestCase):
    EXE = Path("lms.exe")

    def unload(self, pids, run, windows=True, exe=EXE):
        with mock.patch.object(companions, "IS_WINDOWS", windows), mock.patch.object(companions, "lms_exe",
                                                                                       return_value=exe):
            return companions.unload_lmstudio(pids, run)

    def test_runs_unload_when_lmstudio_is_running(self):
        asked, run = [], mock.Mock()
        self.assertTrue(self.unload(lambda name: asked.append(name) or {42}, run))
        self.assertEqual(asked, [companions.LMSTUDIO_EXE])
        args, kwargs = run.call_args
        self.assertEqual(args[0], [str(self.EXE), "unload", "--all"])
        self.assertEqual(kwargs["timeout"], companions.LMS_TIMEOUT_SEC)
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)

    def test_not_running_does_not_wake_the_service(self):
        run = mock.Mock()
        self.assertFalse(self.unload(lambda name: set(), run))
        run.assert_not_called()

    def test_no_lms_binary_or_not_windows(self):
        run = mock.Mock()
        self.assertFalse(self.unload(lambda name: {1}, run, exe=None))
        self.assertFalse(self.unload(lambda name: {1}, run, windows=False))
        run.assert_not_called()

    def test_failures_are_swallowed(self):
        for exc in (OSError("introuvable"), subprocess.TimeoutExpired("lms", 30), subprocess.SubprocessError()):
            self.assertFalse(self.unload(lambda name: {1}, mock.Mock(side_effect=exc)), repr(exc))

    def test_lms_exe_follows_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(companions.Path, "home", return_value=Path(tmp)):
                self.assertIsNone(companions.lms_exe())
                exe = Path(tmp) / ".lmstudio" / "bin" / "lms.exe"
                exe.parent.mkdir(parents=True)
                exe.write_bytes(b"")
                self.assertEqual(companions.lms_exe(), exe)


class TestSpotify(unittest.TestCase):
    def patches(self, windows=True, exe=Path("Spotify.exe"), monitor=(7, (0, 0, 100, 100)), kept=True):
        return dict(
            IS_WINDOWS=mock.patch.object(companions, "IS_WINDOWS", windows),
            exe=mock.patch.object(companions, "spotify_exe", return_value=exe),
            popen=mock.patch.object(companions.subprocess, "Popen"),
            startfile=mock.patch.object(companions.os, "startfile", create=True),
            monitor=mock.patch.object(companions, "second_monitor", return_value=monitor),
            dpi=mock.patch.object(companions, "_dpi_aware"),
            keep=mock.patch.object(companions, "keep_in_place", return_value=kept),
        )

    def run_spotify(self, pids=lambda name: {5}, **kw):
        ps = self.patches(**kw)
        started = {k: p.start() for k, p in ps.items()}
        self.addCleanup(lambda: [p.stop() for p in ps.values()])
        return companions.open_spotify(pids), started

    def test_off_windows_does_nothing(self):
        ok, m = self.run_spotify(windows=False)
        self.assertFalse(ok)
        m["popen"].assert_not_called()
        m["startfile"].assert_not_called()

    def test_classic_install_is_launched_and_placed(self):
        ok, m = self.run_spotify()
        self.assertTrue(ok)
        self.assertEqual(m["popen"].call_args[0][0], [str(Path("Spotify.exe"))])
        m["startfile"].assert_not_called()
        self.assertEqual(m["keep"].call_args[0][1], (7, (0, 0, 100, 100)))

    def test_store_version_uses_protocol(self):
        ok, m = self.run_spotify(exe=None)
        self.assertTrue(ok)
        m["popen"].assert_not_called()
        m["startfile"].assert_called_once_with("spotify:")

    def test_single_screen_never_covers_the_game(self):
        ok, m = self.run_spotify(monitor=None)
        self.assertFalse(ok)
        m["keep"].assert_not_called()

    def test_find_callback_asks_for_spotify_pids(self):
        asked = []
        with mock.patch.object(companions, "main_window", return_value=99) as mw:
            ok, m = self.run_spotify(pids=lambda name: asked.append(name) or {5})
            find = m["keep"].call_args[0][0]
            self.assertEqual(find(), 99)
        mw.assert_called_once_with({5})
        self.assertEqual(asked, [companions.SPOTIFY_EXE])

    def test_spotify_exe_from_appdata(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(companions.os.environ, {"APPDATA": tmp}):
                self.assertIsNone(companions.spotify_exe())
                exe = Path(tmp) / "Spotify" / "Spotify.exe"
                exe.parent.mkdir()
                exe.write_bytes(b"")
                self.assertEqual(companions.spotify_exe(), exe)


class TestKeepInPlace(unittest.TestCase):
    TARGET = (7, (0, 0, 1000, 800))

    def run_keep(self, finds, placed_seq):
        finds, placed_seq = iter(finds), iter(placed_seq)
        sleeps, places = [], []
        ok = companions.keep_in_place(lambda: next(finds, None), self.TARGET, sleeps.append,
                                      lambda h, work: places.append((h, work)),
                                      lambda h, mon: next(placed_seq))
        return ok, sleeps, places

    def test_window_never_appears_times_out(self):
        ok, sleeps, places = self.run_keep([], [])
        self.assertFalse(ok)
        self.assertEqual(places, [])
        self.assertEqual(len(sleeps), int(companions.PLACE_TIMEOUT_SEC / companions.CHECK_SEC))
        self.assertTrue(all(s == companions.CHECK_SEC for s in sleeps))

    def test_already_in_place_needs_settle_checks(self):
        ok, sleeps, places = self.run_keep([1] * 20, [True] * 20)
        self.assertTrue(ok)
        self.assertEqual(places, [])  # déjà au bon endroit : on n'y touche pas
        self.assertEqual(len(sleeps), companions.SETTLE_CHECKS - 1)  # rend la main sans dormir le dernier tour

    def test_moved_then_stable(self):
        ok, sleeps, places = self.run_keep([None, None, 1, 1, 1, 1, 1, 1], [False, True, True, True, True])
        self.assertTrue(ok)
        self.assertEqual(places, [(1, self.TARGET[1])])
        self.assertEqual(len(sleeps), 2 + 1 + companions.SETTLE_CHECKS - 1)

    def test_app_moves_window_back_resets_the_streak(self):
        # deux tours en place, puis Spotify la déplace : on la replace et le compte repart de zéro
        seq = [True, True, False] + [True] * companions.SETTLE_CHECKS
        ok, sleeps, places = self.run_keep([1] * 30, seq)
        self.assertTrue(ok)
        self.assertEqual(len(places), 1)
        self.assertEqual(len(sleeps), 3 + companions.SETTLE_CHECKS - 1)

    def test_never_settles(self):
        ok, sleeps, places = self.run_keep([1] * 100, [False] * 100)
        self.assertFalse(ok)
        self.assertEqual(len(places), len(sleeps))  # replacée à chaque tour

    def test_default_place_and_placed_are_not_called_when_given(self):
        with mock.patch.object(companions, "_place") as place, mock.patch.object(companions, "_is_placed") as placed:
            self.run_keep([1] * 5, [True] * 5)
        place.assert_not_called()
        placed.assert_not_called()


class TestWindowsOnlyHelpersOffWindows(unittest.TestCase):
    def test_second_monitor_and_main_window_are_neutral(self):
        with mock.patch.object(companions, "IS_WINDOWS", False):
            self.assertIsNone(companions.second_monitor())
            self.assertIsNone(companions.main_window({1, 2}))

    def test_main_window_without_pids(self):
        with mock.patch.object(companions, "IS_WINDOWS", True):
            self.assertIsNone(companions.main_window(set()))

    def test_dpi_aware_tolerates_missing_api(self):
        with mock.patch.object(companions.ctypes, "windll", create=True) as win:
            win.user32.SetProcessDpiAwarenessContext.side_effect = AttributeError
            companions._dpi_aware()
            win.user32.SetProcessDpiAwarenessContext.side_effect = OSError
            companions._dpi_aware()


if __name__ == "__main__":
    unittest.main()
