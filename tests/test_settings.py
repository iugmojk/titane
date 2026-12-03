import json
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from rloverlay import config as config_mod  # noqa: E402
from rloverlay.bindings import BindingTracker  # noqa: E402
from rloverlay.gamepad import binding_down, binding_label, pressed_inputs  # noqa: E402
from rloverlay.remote_mmr import fetch_players  # noqa: E402

# Config v1 telle qu'écrite par la première version (celle présente chez l'utilisateur)
V1 = {
    "statsapi_host": "127.0.0.1", "statsapi_port": 49123, "launch_log_path": "", "count_casual": False,
    "overlays": {"ingame": True, "postgame": False, "session": True, "players": True},
    "postgame_seconds": 30, "players_hotkey_vk": 9, "players_hotkey_label": "Tab",
    "toggle_hotkey_vk": 0x78, "toggle_hotkey_label": "F9", "only_when_game_focused": True,
    "screen_index": 0, "ui_scale": 1.0,
    "remote_mmr": {"enabled": False, "url": "", "api_key": "", "min_interval_sec": 15, "cache_minutes": 10,
                   "timeout_sec": 6},
}


class TestConfigMigration(unittest.TestCase):
    def test_v2_removes_touchpad_only_and_preserves_other_bindings(self):
        cfg = config_mod.migrate({"config_version": 2, "bindings": {
            "hide_all": {"pad": {"button": 14}, "key": 0x77, "mode": "toggle"},
            "players": {"pad": {"button": 2}, "key": 9, "mode": "hold"}}})
        self.assertIsNone(cfg["bindings"]["hide_all"]["pad"])
        self.assertEqual(cfg["bindings"]["hide_all"]["key"], 0x77)
        self.assertEqual(cfg["bindings"]["players"]["pad"], {"button": 2})

    def test_v3_gives_touchpad_back_to_players(self):
        # La v3 avait réservé le pavé tactile au freeplay ; la v4 le rend à « Afficher les joueurs »
        cfg = config_mod.migrate({"config_version": 3, "bindings": {
            "players": {"pad": None, "key": 9, "mode": "hold"}, "hide_all": {"pad": None, "key": 0x77}}})
        self.assertEqual(cfg["config_version"], config_mod.CONFIG_VERSION)
        self.assertEqual(cfg["bindings"]["players"]["pad"], {"button": 14})
        self.assertIsNone(cfg["bindings"]["hide_all"]["pad"])
        # Un autre bouton déjà choisi est conservé
        cfg = config_mod.migrate({"config_version": 3, "bindings": {"players": {"pad": {"button": 2}}}})
        self.assertEqual(cfg["bindings"]["players"]["pad"], {"button": 2})
        # Pavé déjà utilisé par une autre action : on ne crée pas de doublon
        cfg = config_mod.migrate({"config_version": 3, "bindings": {
            "players": {"pad": None}, "session": {"pad": {"button": 14}}}})
        self.assertIsNone(cfg["bindings"]["players"]["pad"])

    def test_v4_merges_overlay_styles_into_one(self):
        # v5 : le style le plus utilisé devient le style commun ; à égalité, celui de « En partie »
        cfg = config_mod.migrate({"config_version": 4, "overlays": {
            "ingame": {"style": "neon", "x": 10}, "postgame": {"style": "card"},
            "players": {"style": "card"}, "session": {"style": "neon"}}})
        self.assertEqual(cfg["config_version"], 5)
        self.assertEqual(cfg["overlay_style"], "neon")
        self.assertNotIn("style", cfg["overlays"]["players"])
        self.assertEqual(cfg["overlays"]["ingame"]["x"], 10)
        cfg = config_mod.migrate({"config_version": 4, "overlays": {
            "ingame": {"style": "minimal"}, "postgame": {"style": "esport"}, "players": {"style": "esport"}}})
        self.assertEqual(cfg["overlay_style"], "esport")
        # Style inconnu ou absent : le défaut s'applique
        cfg = config_mod._merge(config_mod.DEFAULTS, config_mod.migrate(
            {"config_version": 4, "overlays": {"ingame": {"style": "disparu"}}}))
        self.assertEqual(cfg["overlay_style"], "compact")

    def test_v1_to_v4_keeps_choices(self):
        cfg = config_mod._merge(config_mod.DEFAULTS, config_mod.migrate(V1))
        self.assertEqual(cfg["config_version"], config_mod.CONFIG_VERSION)
        self.assertFalse(cfg["count_casual"])
        self.assertEqual(cfg["postgame_seconds"], 30)
        self.assertFalse(cfg["overlays"]["postgame"]["enabled"])
        self.assertEqual(cfg["overlays"]["postgame"]["anchor"], "top-center")  # défaut ajouté
        self.assertTrue(cfg["overlays"]["ingame"]["enabled"])
        self.assertEqual(cfg["bindings"]["hide_all"]["key"], 0x78)
        self.assertEqual(cfg["bindings"]["hide_all"]["key_label"], "F9")
        self.assertEqual(cfg["bindings"]["players"]["key"], 9)
        self.assertEqual(cfg["bindings"]["players"]["pad"], {"button": 14})  # pavé tactile par défaut
        self.assertEqual(cfg["remote_mmr"]["url"], config_mod.DEFAULT_REMOTE_URL)
        self.assertFalse(cfg["remote_mmr"]["enabled"])
        self.assertNotIn("players_hotkey_vk", cfg)

    def test_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["RLOVERLAY_HOME"] = d
            saved_secrets = config_mod.LOCAL_SECRETS
            config_mod.LOCAL_SECRETS = Path(d) / "absent.json"  # n'utilise pas le local.json du projet
            try:
                Path(d, "config.json").write_text(json.dumps(V1), encoding="utf-8")
                cfg = config_mod.load()
                again = json.loads(Path(d, "config.json").read_text(encoding="utf-8"))
                self.assertEqual(cfg, again)
                self.assertEqual(config_mod.load(), cfg)  # stable une fois migrée
            finally:
                del os.environ["RLOVERLAY_HOME"]
                config_mod.LOCAL_SECRETS = saved_secrets


class TestGamepadAndBindings(unittest.TestCase):
    def test_touchpad_is_an_ordinary_button(self):
        # Plus de réservation au freeplay : le pavé déclenche l'action à laquelle il est associé
        b = {"players": {"pad": {"button": 14}, "mode": "hold"},
             "session": {"pad": {"button": 14}, "mode": "toggle"}}
        t = BindingTracker()
        st = t.update(b, lambda k: False, {("button", 14)})
        self.assertTrue(st["players"])
        self.assertTrue(st["session"])
        st = t.update(b, lambda k: False, set())
        self.assertFalse(st["players"])
        self.assertTrue(st["session"])  # bascule : reste affiché après relâchement

    def test_pressed_inputs(self):
        # Croix (bouton 2) + pavé tactile (14) + croix directionnelle vers le haut
        p = pressed_inputs((1 << 1) | (1 << 13), 0)
        self.assertEqual(p, {("button", 2), ("button", 14), ("pov", 0)})
        self.assertEqual(pressed_inputs(0, 0xFFFF), set())
        self.assertIn(("pov", 9000), pressed_inputs(0, 9000))
        self.assertIn(("pov", 0), pressed_inputs(0, 31500 + 4499))  # diagonale haut-gauche -> haut

    def test_labels(self):
        self.assertEqual(binding_label({"button": 14}), "Pavé tactile")
        self.assertEqual(binding_label({"pov": 18000}), "Croix ↓")
        self.assertEqual(binding_label(None), "Aucun")
        self.assertTrue(binding_down({"button": 3}, {("button", 3)}))
        self.assertFalse(binding_down(None, {("button", 3)}))

    def test_tracker_hold_and_toggle(self):
        b = {"players": {"key": 9, "pad": {"button": 14}, "mode": "hold"},
             "session": {"key": 0, "pad": {"pov": 0}, "mode": "toggle"},
             "hide_all": {"key": 0x77, "pad": None, "mode": "toggle"}}
        t = BindingTracker()
        keys: set[int] = set()

        def kd(vk):
            return vk in keys

        self.assertEqual(t.update(b, kd, set()), {"players": False, "session": False, "hide_all": False})
        self.assertTrue(t.update(b, kd, {("button", 14)})["players"])  # pavé tactile maintenu
        self.assertFalse(t.update(b, kd, set())["players"])
        keys.add(9)
        self.assertTrue(t.update(b, kd, set())["players"])  # Tab maintenu
        keys.clear()
        # Bascule : un appui = un changement, maintenir ne refait pas basculer
        self.assertTrue(t.update(b, kd, {("pov", 0)})["session"])
        self.assertTrue(t.update(b, kd, {("pov", 0)})["session"])
        self.assertTrue(t.update(b, kd, set())["session"])
        self.assertFalse(t.update(b, kd, {("pov", 0)})["session"])
        keys.add(0x77)
        self.assertTrue(t.update(b, kd, set())["hide_all"])
        # Jeu pas au premier plan : les touches maintenues ne comptent pas
        self.assertFalse(t.update(b, kd, {("button", 14)}, enabled=False)["players"])


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.headers.get("X-API-Key") != "cle-de-test":
            body = {"ok": False, "error": {"code": "MISSING_API_KEY", "message": "An API key is required."}}
            code = 401
        else:
            self.server.seen_ua = self.headers.get("User-Agent")
            body = {"ok": True, "data": [{"id": "epic:abc", "playlists": {"2v2": {"mmr": 1103}, "1v1": 768}}]}
            code = 200
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class TestRemoteFetch(unittest.TestCase):
    def setUp(self):
        # Ce serveur de test reste sur la boucle locale et utilise des clés fictives.
        patcher = patch("rloverlay.remote_mmr._require_https")
        patcher.start()
        self.addCleanup(patcher.stop)

    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_requires_key(self):
        with self.assertRaises(RuntimeError) as ctx:
            fetch_players({"url": self.url}, ["epic:abc"])
        self.assertIn("MISSING_API_KEY", str(ctx.exception))
        self.assertIn("401", str(ctx.exception))

    def test_with_key(self):
        with tempfile.TemporaryDirectory() as d:
            sample = Path(d) / "sample.json"
            r = fetch_players({"url": self.url, "api_key": "cle-de-test"}, ["epic:abc"], sample)
            self.assertEqual(r["epic:abc"]["2v2"]["mmr"], 1103)
            self.assertTrue(sample.exists())
        self.assertTrue(self.srv.seen_ua.startswith("RLOverlay/"))

    def test_unreachable(self):
        with self.assertRaises(RuntimeError) as ctx:
            fetch_players({"url": "http://127.0.0.1:9", "timeout_sec": 0.3}, ["epic:abc"])
        self.assertIn("injoignable", str(ctx.exception))


class _RealShapeHandler(BaseHTTPRequestHandler):
    """Imite le serveur réel : /players en erreur 502 (vu dans les logs de RL Overlay Studio),
    /player/{plateforme}/{id}?skills=… au format {"data": {"ranks": [{"playlistId", "mmr"}]}}."""

    calls: list = []

    def do_GET(self):  # noqa: N802
        type(self).calls.append(self.path)
        if self.headers.get("X-API-Key") != "cle":
            code, body = 401, {"ok": False, "error": {"code": "MISSING_API_KEY", "message": "x"}}
        elif self.path.startswith("/players"):
            code, body = 502, {"ok": False, "error": {"code": "UPSTREAM_ERROR",
                                                      "message": "psynet-bridge HTTP 502: GetPlayersSkills: InvalidPlayer: "}}
        elif self.path.startswith("/player/epic/abc?skills=10,11,13"):
            code, body = 200, {"ok": True, "data": {"ranks": [{"playlistId": 10, "mmr": 768, "tier": 9},
                                                              {"playlistId": 11, "mmr": 1012, "tier": 15},
                                                              {"playlistId": 13, "mmr": 794}],
                                                    "leaderboard": {"11": {"rank": 4321}}}}
        else:
            code, body = 502, {"ok": False, "error": {"code": "UPSTREAM_ERROR", "message": "InvalidPlayer"}}
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class TestRemoteRealShape(unittest.TestCase):
    def test_batch_502_falls_back_to_single(self):
        srv = HTTPServer(("127.0.0.1", 0), _RealShapeHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{srv.server_address[1]}"
            with patch("rloverlay.remote_mmr._require_https"):
                r = fetch_players({"url": url, "api_key": "cle"}, ["epic:abc", "psn:999"])
            self.assertEqual(r["epic:abc"]["2v2"]["mmr"], 1012)
            self.assertEqual(r["epic:abc"]["1v1"]["mmr"], 768)
            self.assertEqual(r["epic:abc"]["3v3"]["mmr"], 794)
            self.assertNotIn("psn:999", r)  # joueur invalide : ignoré sans faire échouer les autres
            self.assertTrue(_RealShapeHandler.calls[0].startswith("/players?ids="))
            # Sans clé : refus immédiat, pas de rafale de requêtes joueur par joueur
            _RealShapeHandler.calls.clear()
            with patch("rloverlay.remote_mmr._require_https"), self.assertRaises(RuntimeError):
                fetch_players({"url": url}, ["epic:abc", "psn:999"])
            self.assertEqual(len(_RealShapeHandler.calls), 1)
        finally:
            srv.shutdown()
            srv.server_close()


FIXTURES = Path(__file__).parent / "fixtures"


class TestRealServerFormat(unittest.TestCase):
    """Réponse réelle du serveur MMR (anonymisée), capturée le 2026-10-11."""

    def setUp(self):
        from rloverlay.remote_mmr import parse_players_response

        self.payload = json.loads((FIXTURES / "rls_players_response.json").read_text(encoding="utf-8"))
        self.pid = "epic:0123456789abcdef0123456789abcdef"  # l'ID Epic est normalisé en minuscules
        self.res = parse_players_response(self.payload, [self.pid])

    def test_all_playlists(self):
        r = self.res[self.pid]
        self.assertEqual({k: v["mmr"] for k, v in r.items()},
                         {"1v1": 740, "2v2": 1139, "3v3": 795, "Hoops": 628, "Rumble": 732,
                          "Dropshot": 517, "Snow Day": 750})
        self.assertEqual((r["2v2"]["tier"], r["2v2"]["division"]), ("Champion I", "Division III"))

    def test_leaderboard_skill_is_not_mmr(self):
        # Le bloc leaderboard contient "skill": 11 (ID du mode) : il ne doit jamais devenir un MMR
        only_lb = {"data": {"players": [{"player": self.payload["data"]["players"][0]["player"],
                                         "leaderboard": self.payload["data"]["players"][0]["leaderboard"]}]}}
        from rloverlay.remote_mmr import parse_players_response

        self.assertEqual(parse_players_response(only_lb, [self.pid]), {})

    def test_never_played_mode_has_no_mmr(self):
        from rloverlay.remote_mmr import parse_players_response

        payload = {"ok": True, "data": {"players": [{"player": {"platform": "steam", "platformUserId": "1"},
                   "ranks": [{"playlistId": 11, "tier": "Unranked", "division": "Division I", "mmr": 100,
                              "played": False, "matchesPlayed": 0}]}]}}
        self.assertEqual(parse_players_response(payload, ["steam:1"]), {})

    def test_exact_rank_from_server(self):
        from rloverlay.ranks import RankTable

        r = RankTable().info_exact("2v2", 1139, "Champion I", "Division III")
        self.assertEqual((r["name"], r["division"], r["next_rank"]), ("Champion I", "III", "Champion II"))
        self.assertEqual(r["next_rank_in"], 56)
        # Le serveur fait foi même si nos seuils estimés disent autre chose
        r = RankTable().info_exact("2v2", 1070, "Champion I", "Division I")
        self.assertEqual(r["name"], "Champion I")
        self.assertIsNone(r["next_rank_in"])  # distances non fiables : on ne les invente pas
        self.assertIsNone(RankTable().info_exact("2v2", None, "Inconnu", None))


class TestLocalSecrets(unittest.TestCase):
    def test_apply_only_when_empty(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "local.json"
            p.write_text(json.dumps({"remote_mmr": {"api_key": "rls_test"}}), encoding="utf-8")
            cfg = config_mod._merge(config_mod.DEFAULTS, {})
            self.assertTrue(config_mod.apply_local_secrets(cfg, p))
            self.assertEqual(cfg["remote_mmr"]["api_key"], "rls_test")
            self.assertTrue(cfg["remote_mmr"]["enabled"])
            cfg["remote_mmr"].update(api_key="ma-cle", enabled=False)
            self.assertFalse(config_mod.apply_local_secrets(cfg, p))  # choix existant conservé
            self.assertEqual(cfg["remote_mmr"]["api_key"], "ma-cle")
            self.assertFalse(config_mod.apply_local_secrets(cfg, Path(d) / "absent.json"))


class TestSettingsWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_session_reset_is_immediate_without_saving_other_settings(self):
        from rloverlay.settings import SettingsWindow

        cfg = config_mod._merge(config_mod.DEFAULTS, {})
        saved = []
        state = {"wins": 3, "losses": 2, "mmr_delta": 9, "playlist": "2v2 classé"}
        resets = []

        def reset():
            resets.append(True)
            state.update(wins=0, losses=0, mmr_delta=0)

        w = SettingsWindow(cfg, on_save=saved.append, on_preview=lambda d, l: None,
                           pad_poll=lambda: set(), pad_count=lambda: 0, account=lambda: None,
                           session=lambda: state, on_reset_session=reset)
        self.assertEqual(w.nav.currentRow(), 0)
        self.assertEqual(w.page_title.text(), "Accueil")
        self.assertFalse(w.foot_bar.isVisibleTo(w))  # rien à enregistrer sur l'accueil
        self.assertEqual(w.session_metrics["wins"].text(), "3")
        self.assertFalse(w.btn_save.isEnabled())
        w.g_casual.setChecked(not cfg["count_casual"])
        self.assertTrue(w.btn_save.isEnabled())
        w.reset_stats.click()
        self.assertEqual(resets, [True])
        self.assertEqual(w.session_metrics["wins"].text(), "0")
        self.assertEqual(w.session_metrics["mmr_delta"].text(), "+0")
        self.assertFalse(saved)
        self.assertTrue(w.btn_save.isEnabled())
        self.assertTrue(w.foot_bar.isVisibleTo(w))
        w.show_page(1)
        self.assertEqual(w.page_title.text(), "Affichage")
        w._ask_unsaved = lambda: "discard"
        w.close()

    def test_home_shows_rank_matches_and_syncs_toggles(self):
        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QPushButton

        hide = QAction("Masquer les overlays", checkable=True)
        view = {"connected": True, "phase": "match", "account": {"name": "Nath"},
                "playlist": {"id": 11, "name": "2v2 classé"}, "mmr": 1103.4,
                "rank": {"tier": 16, "name": "Champion I", "family": "champion", "division": "II",
                         "next_division_in": 24, "next_rank_in": 92, "next_rank": "Champion II"},
                "ingame": {"score": [1, 2], "my_team": 1},
                "session": {"matches": [{"result": "W", "score_my": 3, "score_opp": 1, "playlist": "2v2 classé",
                                         "delta": 9, "exact": True, "at": 0}]}}
        _cfg, w = self._window(dashboard=lambda: view, toggles=(hide,))
        self.assertEqual(w.home_mmr.text(), "1 103")
        self.assertIn("Champion I", w.home_rank.text())
        self.assertIn("+92 pour Champion II", w.home_next.text())
        self.assertEqual(w.home_phase.text(), "● En partie · 2 – 1")
        self.assertEqual(w.home_matches.count(), 1)
        btn = next(b for b in w.findChildren(QPushButton) if b.text() == "Masquer les overlays")
        btn.click()
        self.assertTrue(hide.isChecked())
        hide.setChecked(False)  # F8 ou le menu de l'icône
        self.assertFalse(btn.isChecked())
        self.assertFalse(w.btn_save.isEnabled())  # les actions rapides ne touchent pas la config
        view = None
        w._refresh_home()
        self.assertEqual(w.home_mmr.text(), "—")
        self.assertIn("aucune partie", w.home_matches.itemAt(0).widget().text().lower())

    def test_layout_follows_window_width(self):
        from PySide6.QtWidgets import QBoxLayout

        from rloverlay.settings import ResponsiveGrid, ResponsiveRow

        _cfg, w = self._window()
        w.show_page(1)
        w.show()
        grid = w.ov_style.findChild(ResponsiveGrid)
        rows = [r for r in w.ov_tabs.findChildren(ResponsiveRow) if r.breakpoint == 760]  # position | curseurs
        seen = []
        for width, direction in ((900, QBoxLayout.TopToBottom), (1600, QBoxLayout.LeftToRight)):
            w.resize(width, 900)
            for _ in range(20):
                self.app.processEvents()
            page = w.pages.currentWidget()
            # Rien ne déborde : la page tient dans la fenêtre, quelle que soit la police
            self.assertLessEqual(page.widget().width(), page.viewport().width())
            seen.append(grid.columns)
            # Les onglets cachés suivent l'onglet affiché
            self.assertEqual({r.box.direction() for r in rows}, {direction})
        self.assertLess(seen[0], seen[1])
        w.close()

    def _window(self, saved=None, **kw):
        from rloverlay.settings import SettingsWindow

        cfg = config_mod._merge(config_mod.DEFAULTS, {})
        w = SettingsWindow(cfg, on_save=(saved if saved is not None else []).append,
                           on_preview=lambda d, l: None, pad_poll=lambda: set(), pad_count=lambda: 0,
                           account=lambda: None, **kw)
        return cfg, w

    def test_luma_profiles_load_in_background_without_marking_changes(self):
        from PySide6.QtWidgets import QComboBox

        from rloverlay.settings import pages

        combo = QComboBox()
        pages._fill_luma_profiles(combo, "jeu", None)  # en attendant Luma : le choix enregistré, sans mention
        self.assertEqual(combo.currentData(), "jeu")
        self.assertNotIn("fermé", combo.currentText())
        changes = []
        combo.currentIndexChanged.connect(changes.append)
        th = pages._load_luma_profiles(combo, lambda: [{"id": "calme", "name": "Calme"}, {"id": "jeu", "name": "Jeu"}],
                                       poll_ms=5)
        th.join(2)
        deadline = time.monotonic() + 2
        while combo.count() < 3 and time.monotonic() < deadline:
            self.app.processEvents()
        self.assertEqual([combo.itemData(i) for i in range(combo.count())], ["", "calme", "jeu"])
        self.assertEqual(combo.currentText(), pages.LUMA_PROFILE_PREFIX + "Jeu")
        self.assertEqual(changes, [])  # rien ne passe pour une modification
        pages._fill_luma_profiles(combo, "disparu", [])  # Luma fermé
        self.assertIn("(Luma fermé)", combo.currentText())

    def test_tilt_alert_settings(self):
        saved = []
        cfg, w = self._window(saved)
        self.assertEqual(w.collect()["tilt"], {"enabled": True, "losses": 3, "mmr_drop": 40})
        w.g_tilt_losses.setValue(5)
        w.g_tilt_drop.setValue(0)
        w.g_tilt.setChecked(False)
        self.assertFalse(w.g_tilt_losses.isEnabled())
        self.assertTrue(w.btn_save.isEnabled())
        w._save()  # sinon la fermeture demande d'enregistrer
        self.assertEqual(saved[-1]["tilt"], {"enabled": False, "losses": 5, "mmr_drop": 0})
        w.close()

    def test_music_option(self):
        saved = []
        cfg, w = self._window(saved)
        self.assertTrue(w.collect()["music"]["enabled"])
        w.g_music.setChecked(False)
        w._save()
        self.assertFalse(saved[-1]["music"]["enabled"])
        w.close()

    def test_open_with_game_and_session_card(self):
        saved, cards = [], []
        cfg, w = self._window(saved, on_session_card=lambda: cards.append(1) or Path("C:/Téléchargements/carte.png"))
        self.assertFalse(w.collect()["open_with_game"])
        w.g_autostart.setChecked(True)
        self.assertTrue(w.btn_save.isEnabled())
        w._save()
        self.assertTrue(saved[-1]["open_with_game"])
        w.session_card.click()
        self.assertEqual(cards, [1])
        self.assertIn("carte.png", w.session_feedback.text())
        w.close()
        _, w = self._window()
        self.assertFalse(w.session_card.isEnabled())  # sans l'app derrière
        w.close()

    def test_close_with_unsaved_changes_can_cancel_save_or_discard(self):
        saved = []
        cfg, w = self._window(saved)
        w.g_focus.setChecked(not cfg["only_when_game_focused"])
        self.assertTrue(w.btn_revert.isEnabled())
        w._ask_unsaved = lambda: "cancel"
        self.assertFalse(w.close())
        self.assertTrue(w.btn_save.isEnabled())
        w._ask_unsaved = lambda: "discard"
        self.assertTrue(w.close())
        self.assertEqual(w.collect(), cfg)
        self.assertFalse(w.btn_save.isEnabled())
        self.assertFalse(saved)
        w.g_focus.setChecked(not cfg["only_when_game_focused"])
        w._ask_unsaved = lambda: "save"
        self.assertTrue(w.close())
        self.assertEqual(saved[-1]["only_when_game_focused"], not cfg["only_when_game_focused"])

    def test_revert_rebuilds_form_from_saved_config(self):
        cfg, w = self._window()
        w.show_page(1)
        w.ov_widgets["ingame"]["anchor"].setCurrentIndex(8)
        w.g_scale.setValue(150)
        w.revert()
        self.assertEqual(w.collect(), cfg)
        self.assertEqual(w.pages.currentIndex(), 1)
        self.assertEqual(w.ov_widgets["ingame"]["anchor"].currentData(), "bottom-left")
        w.ov_widgets["ingame"]["opacity"].setValue(50)  # les nouveaux champs restent suivis
        self.assertTrue(w.btn_save.isEnabled())

    def test_overlay_tab_defaults_and_disabled_state(self):
        _cfg, w = self._window()
        ov = w.ov_widgets["players"]
        ov["anchor"].setCurrentIndex(0)
        ov["scale"].setValue(150)
        w.ov_style.setCurrentIndex(2)
        ov["enabled"].setChecked(False)
        self.assertIn("masqué", w.ov_tabs.tabText(2))
        self.assertFalse(ov["scale"].isEnabled())
        ov["enabled"].setChecked(True)
        self.assertEqual(w.ov_tabs.tabText(2), "Joueurs de la partie")
        w._set_overlay_form("players", config_mod.DEFAULTS["overlays"]["players"])
        self.assertEqual(w.collect()["overlays"]["players"], config_mod.DEFAULTS["overlays"]["players"])
        self.assertTrue(w.btn_save.isEnabled())  # le style commun reste modifié
        w.revert()
        self.assertEqual(w.ov_style.currentData(), "compact")

    def test_remote_fields_follow_checkbox_and_scale_is_a_percentage(self):
        _cfg, w = self._window()
        self.assertFalse(w.rm_enabled.isChecked())
        self.assertFalse(w.rm_fields.isEnabled())
        w.rm_enabled.setChecked(True)
        self.assertTrue(w.rm_fields.isEnabled())
        w.g_scale.setValue(125)
        self.assertEqual(w.collect()["ui_scale"], 1.25)

    def test_collect_roundtrip_and_preview(self):
        from rloverlay.settings import SettingsWindow

        cfg = config_mod._merge(config_mod.DEFAULTS, {})
        saved, previews = [], []
        w = SettingsWindow(cfg, on_save=saved.append, on_preview=lambda d, l: previews.append((d, l)),
                           pad_poll=lambda: set(), pad_count=lambda: 1, account=lambda: None)
        self.assertEqual(w.collect(), cfg)  # rien touché = rien changé

        ov = w.ov_widgets["players"]
        ov["anchor"].setCurrentIndex(4)  # centre
        ov["scale"].setValue(120)
        w.ov_widgets["postgame"]["enabled"].setChecked(False)
        w.bind_widgets["session"]["mode"].setCurrentIndex(0)
        w.rm_enabled.setChecked(True)
        w.rm_key.setText("  ma-cle  ")
        w._preview("players")
        ov["x"].setValue(40)  # l'aperçu suit le réglage en direct
        w.ov_style.setCurrentIndex(1)  # minimal, pour tous les overlays
        ov["opacity"].setValue(60)
        w._save()

        out = saved[-1]
        self.assertEqual(out["overlays"]["players"]["anchor"], "center")
        self.assertEqual(out["overlays"]["players"]["scale"], 1.2)
        self.assertEqual(out["overlays"]["players"]["x"], 40)
        self.assertFalse(out["overlays"]["postgame"]["enabled"])
        self.assertEqual(out["bindings"]["session"]["mode"], "hold")
        self.assertTrue(out["remote_mmr"]["enabled"])
        self.assertEqual(out["remote_mmr"]["api_key"], "ma-cle")
        self.assertEqual(previews[0][0], "Joueurs (Tab)")
        self.assertEqual(previews[-1][1]["players"]["x"], 40)
        self.assertEqual(out["overlay_style"], "minimal")
        self.assertNotIn("style", out["overlays"]["players"])
        self.assertEqual(out["overlays"]["players"]["opacity"], 0.6)
        # Changer de style montre tous les overlays dans ce style ; l'aperçu suit ensuite chaque réglage
        self.assertEqual(previews[-1][0], "Galerie")
        self.assertTrue(all(L["style"] == "minimal" for L in previews[-1][1].values()))
        self.assertEqual(previews[-1][1]["players"]["opacity"], 0.6)
        # Par défaut : barres compactes, en partie en bas à gauche (zone libre du HUD du jeu)
        self.assertEqual(config_mod.DEFAULTS["overlay_style"], "compact")
        self.assertEqual(out["overlays"]["ingame"]["anchor"], "bottom-left")

    def test_pad_status_shows_live_buttons(self):
        from rloverlay.settings import SettingsWindow

        state = {"count": 0, "pressed": set()}
        cfg = config_mod._merge(config_mod.DEFAULTS, {})
        w = SettingsWindow(cfg, on_save=lambda c: None, on_preview=lambda d, l: None,
                           pad_poll=lambda: state["pressed"], pad_count=lambda: state["count"],
                           account=lambda: None)
        w._refresh_pads()
        self.assertIn("Aucune manette", w.pad_status.text())
        state["count"] = 1  # appairée mais peut-être éteinte : on ne prétend pas qu'elle est lue
        w._refresh_pads()
        self.assertIn("appuie sur un bouton pour vérifier", w.pad_status.text())
        state["pressed"] = {("button", 14)}
        w._refresh_pads()
        self.assertIn("Pavé tactile", w.pad_status.text())

    def test_pad_capture(self):
        from rloverlay.settings import PadCaptureButton

        state = {"pressed": {("button", 1)}}  # Carré déjà enfoncé au début : ignoré
        b = PadCaptureButton(None, lambda: state["pressed"])
        b._start()
        b._tick()
        self.assertIsNone(b.pad)
        state["pressed"] = {("button", 1), ("button", 14)}
        b._tick()
        self.assertEqual(b.pad, {"button": 14})  # le pavé tactile s'associe comme n'importe quel bouton
        self.assertIn("Pavé tactile", b.text())


if __name__ == "__main__":
    unittest.main()


class TestStylesInSync(unittest.TestCase):
    def test_python_and_overlay_style_lists_match(self):
        import re

        web = Path(__file__).resolve().parent.parent / "web"
        html = "".join((web / n).read_text(encoding="utf-8") for n in ("overlay.html", "overlay.js", "overlay.css"))
        m = re.search(r"const ALL_STYLES = \[(.*?)\];", html, re.S)
        self.assertIsNotNone(m)
        js = re.findall(r'"([a-z-]+)"', m.group(1))
        self.assertEqual(js, config_mod.STYLES)
        self.assertEqual(set(config_mod.STYLE_LABELS), set(config_mod.STYLES))
        self.assertEqual(config_mod.STYLES[:3], ["compact", "minimal", "card"])  # ordre historique conservé
        for st in config_mod.STYLES:
            if st not in ("compact", "card"):
                self.assertIn(f".st-{st}", html, f"aucun habillage CSS pour le style {st}")
