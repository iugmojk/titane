"""config : lecture / écriture, clés de local.json, config illisible ; cli : rapport de lag en lecture seule.

Tout passe par RLOVERLAY_HOME (dossier temporaire) et un local.json fictif : ni les vraies données ni la vraie
clé API ne sont touchées.
"""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rloverlay import cli, config
from rloverlay.store import Store


class TestApplyLocalSecrets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "local.json"

    def write(self, data):
        self.path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def cfg(self):
        return config._merge(config.DEFAULTS, {})

    def test_missing_or_broken_file_changes_nothing(self):
        c = self.cfg()
        self.assertFalse(config.apply_local_secrets(c, self.path))
        self.write("{pas du json")
        self.assertFalse(config.apply_local_secrets(c, self.path))
        self.write("[1, 2]")
        self.assertFalse(config.apply_local_secrets(c, self.path))
        self.assertEqual(c, self.cfg())

    def test_key_is_taken_and_section_enabled(self):
        c = self.cfg()
        self.write({"remote_mmr": {"api_key": "  cle-fictive  ", "url": "http://exemple.test:1"}})
        self.assertTrue(config.apply_local_secrets(c, self.path))
        self.assertEqual(c["remote_mmr"]["api_key"], "cle-fictive")
        self.assertTrue(c["remote_mmr"]["enabled"])
        self.assertEqual(c["remote_mmr"]["url"], "http://exemple.test:1")

    def test_explicit_enabled_false_is_kept(self):
        c = self.cfg()
        self.write({"remote_mmr": {"api_key": "k", "enabled": False}})
        config.apply_local_secrets(c, self.path)
        self.assertFalse(c["remote_mmr"]["enabled"])
        self.assertEqual(c["remote_mmr"]["url"], config.DEFAULT_REMOTE_URL)  # pas d'url locale : défaut gardé

    def test_existing_key_is_never_overwritten(self):
        c = self.cfg()
        c["remote_mmr"]["api_key"] = "choix-de-l-utilisateur"
        self.write({"remote_mmr": {"api_key": "autre"}})
        self.assertFalse(config.apply_local_secrets(c, self.path))
        self.assertEqual(c["remote_mmr"]["api_key"], "choix-de-l-utilisateur")

    def test_empty_key_is_ignored(self):
        c = self.cfg()
        self.write({"remote_mmr": {"api_key": "   "}})
        self.assertFalse(config.apply_local_secrets(c, self.path))
        self.assertEqual(c["remote_mmr"]["api_key"], "")

    def test_tracker_aliases_and_priority(self):
        # « tracker » passe avant « tracker_mmr », lui-même avant l'ancien nom « rlstats »
        c = self.cfg()
        self.write({"rlstats": {"api_key": "ancien"}, "tracker_mmr": {"api_key": "milieu"},
                    "tracker": {"api_key": "premier"}})
        config.apply_local_secrets(c, self.path)
        self.assertEqual(c["tracker_mmr"]["api_key"], "premier")
        c = self.cfg()
        self.write({"rlstats": {"api_key": "ancien"}})
        config.apply_local_secrets(c, self.path)
        self.assertEqual(c["tracker_mmr"]["api_key"], "ancien")

    def test_tracker_site_url_is_not_copied(self):
        # Le site tracker.gg est derrière Cloudflare : on garde l'URL de l'API publique par défaut
        default_url = config.DEFAULTS["tracker_mmr"]["url"]
        for url in ("https://api.tracker.gg", "https://tracker.gg/x"):
            c = self.cfg()
            self.write({"tracker": {"api_key": "k", "url": url}})
            self.assertTrue(config.apply_local_secrets(c, self.path))
            self.assertEqual(c["tracker_mmr"]["url"], default_url)
        c = self.cfg()
        self.write({"tracker": {"api_key": "k", "url": "https://proxy.exemple.test"}})
        config.apply_local_secrets(c, self.path)
        self.assertEqual(c["tracker_mmr"]["url"], "https://proxy.exemple.test")

    def test_non_dict_section_is_skipped(self):
        c = self.cfg()
        self.write({"remote_mmr": "texte", "tracker": ["x"]})
        self.assertFalse(config.apply_local_secrets(c, self.path))


class TestLoadSave(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        for p in (mock.patch.dict(os.environ, {"RLOVERLAY_HOME": str(self.home)}),
                  mock.patch.object(config, "LOCAL_SECRETS", Path(self.tmp.name) / "absent.json")):
            p.start()
            self.addCleanup(p.stop)

    def test_first_load_writes_defaults(self):
        cfg = config.load()
        self.assertEqual(cfg, config.DEFAULTS)
        self.assertEqual(json.loads(config.config_path().read_text(encoding="utf-8")), config.DEFAULTS)
        self.assertFalse(config.config_path().with_suffix(".tmp").exists())

    def test_user_choice_survives_and_new_keys_are_added(self):
        config.config_path().write_text(
            json.dumps({"config_version": config.CONFIG_VERSION, "remote_mmr": {"min_interval_sec": 99}}),
            encoding="utf-8")
        cfg = config.load()
        self.assertEqual(cfg["remote_mmr"]["min_interval_sec"], 99)
        self.assertEqual(cfg["remote_mmr"]["timeout_sec"], config.DEFAULTS["remote_mmr"]["timeout_sec"])

    def test_broken_config_is_kept_aside(self):
        config.config_path().write_text("{cassé", encoding="utf-8")
        cfg = config.load()
        self.assertEqual(cfg, config.DEFAULTS)
        self.assertEqual(config.config_path().with_suffix(".broken.json").read_text(encoding="utf-8"), "{cassé")

    def test_local_secret_is_saved_in_config(self):
        local = Path(self.tmp.name) / "local.json"
        local.write_text(json.dumps({"remote_mmr": {"api_key": "cle-fictive"}}), encoding="utf-8")
        with mock.patch.object(config, "LOCAL_SECRETS", local):
            cfg = config.load()
        self.assertEqual(cfg["remote_mmr"]["api_key"], "cle-fictive")
        saved = json.loads(config.config_path().read_text(encoding="utf-8"))
        self.assertEqual(saved["remote_mmr"]["api_key"], "cle-fictive")
        self.assertTrue(saved["remote_mmr"]["enabled"])

    def test_merge_is_deep_and_does_not_alias_defaults(self):
        merged = config._merge({"a": {"x": 1, "y": [1]}, "b": 2}, {"a": {"x": 5}, "c": 3})
        self.assertEqual(merged, {"a": {"x": 5, "y": [1]}, "b": 2, "c": 3})
        defaults = {"a": {"y": [1]}}
        config._merge(defaults, {})["a"]["y"].append(2)
        self.assertEqual(defaults, {"a": {"y": [1]}})
        # une valeur non dict remplace un dict par défaut
        self.assertEqual(config._merge({"a": {"x": 1}}, {"a": None}), {"a": None})


class TestDefaultLaunchLog(unittest.TestCase):
    def test_none_then_most_recent(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with mock.patch.object(Path, "home", return_value=home):
                self.assertIsNone(config.default_launch_log())
                rel = Path("Documents/My Games/Rocket League/TAGame/Logs/Launch.log")
                plain, onedrive = home / rel, home / "OneDrive" / rel
                for p, mtime in ((plain, 1_000), (onedrive, 2_000)):
                    p.parent.mkdir(parents=True)
                    p.write_text("", encoding="utf-8")
                    os.utime(p, (mtime, mtime))
                self.assertEqual(config.default_launch_log(), onedrive)
                os.utime(plain, (3_000, 3_000))
                self.assertEqual(config.default_launch_log(), plain)


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        for p in (mock.patch.dict(os.environ, {"RLOVERLAY_HOME": str(self.home)}),
                  mock.patch.object(Path, "home", return_value=self.root / "profil"),  # ni vrai Launch.log ni vrai Downloads
                  mock.patch("rloverlay.lagreport.machine_info", return_value={"windows": "Windows test"})):
            p.start()
            self.addCleanup(p.stop)

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.report_cli(*args)
        return code, out.getvalue(), err.getvalue()

    def test_rl_config_dir(self):
        self.assertIsNone(cli.rl_config_dir(None))
        log = Path("X/TAGame/Logs/Launch.log")
        self.assertEqual(cli.rl_config_dir(log), Path("X/TAGame/Config"))

    def test_missing_history_fails_without_creating_it(self):
        code, out, err = self.run_cli(str(self.root / "r.md"))
        self.assertEqual(code, 1)
        self.assertIn("Historique illisible", err)
        self.assertFalse((self.home / "history.db").exists())
        self.assertFalse((self.root / "r.md").exists())

    def test_report_and_raw_export_on_empty_history(self):
        Store(config.data_dir() / "history.db").close()
        target = self.root / "rapport.md"
        code, out, _ = self.run_cli(str(target))
        self.assertEqual(code, 0)
        self.assertTrue(target.read_text(encoding="utf-8").strip())
        self.assertIn(f"0 partie -> {target}", out)
        raw = self.root / "mesures.json"
        code, out, _ = self.run_cli(str(raw), True)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(raw.read_text(encoding="utf-8"))["format"], "rloverlay-lag-data")

    def test_default_target_goes_to_downloads(self):
        Store(config.data_dir() / "history.db").close()
        fake_home = self.root / "profil"
        (fake_home / "Downloads").mkdir(parents=True)
        code, out, _ = self.run_cli("")
        self.assertEqual(code, 0)
        (made,) = (fake_home / "Downloads").iterdir()
        self.assertTrue(made.name.startswith("RLOverlay-rapport-lag-"))
        self.assertTrue(made.name.endswith(".md"))
        self.assertIn(str(made), out)

    def test_default_target_falls_back_to_home_without_downloads(self):
        Store(config.data_dir() / "history.db").close()
        (self.root / "profil").mkdir()
        code, _, _ = self.run_cli("", True)
        self.assertEqual(code, 0)
        (made,) = (self.root / "profil").iterdir()
        self.assertTrue(made.name.startswith("RLOverlay-mesures-lag-") and made.name.endswith(".json"))

    def test_configured_log_gives_game_config_dir(self):
        Store(config.data_dir() / "history.db").close()
        log = self.root / "Jeu" / "TAGame" / "Logs" / "Launch.log"
        (self.home / "config.json").write_text(json.dumps({"launch_log_path": str(log)}), encoding="utf-8")
        with mock.patch("rloverlay.cli.write_report", return_value=3) as wr:
            code, out, _ = self.run_cli(str(self.root / "r.md"))
        self.assertEqual(code, 0)
        self.assertEqual(wr.call_args.args[2], log.parent.parent / "Config")
        self.assertIn("3 parties", out)


if __name__ == "__main__":
    unittest.main()
