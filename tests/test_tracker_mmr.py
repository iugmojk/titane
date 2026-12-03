import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import unquote

from rloverlay import config as config_mod
from rloverlay.remote_mmr import RemoteMmr
from rloverlay.tracker_mmr import fetch_tracker, parse_profile, tracker_target


def segment(name, rating, tier, division, played=10):
    return {"type": "playlist", "metadata": {"name": name},
            "stats": {"rating": {"value": rating}, "matchesPlayed": {"value": played},
                      "tier": {"metadata": {"name": tier}}, "division": {"metadata": {"name": division}}}}


# Forme réelle d'une réponse de public-api.tracker.gg (valeurs fictives)
PROFILE = {"data": {"platformInfo": {"platformSlug": "epic", "platformUserHandle": "Joueur"}, "segments": [
    {"type": "overview", "stats": {"wins": {"value": 1200}}},
    segment("Casual", 1388, "Unranked", "Division I"),
    segment("Ranked Duel 1v1", 740, "Platinum III", "Division I"),
    segment("Ranked Doubles 2v2", 1147, "Champion I", "Division III"),
    segment("Ranked Standard 3v3", 795, "Platinum III", "Division II"),
    segment("Snowday", 750, "Platinum III", "Division III"),
    segment("Dropshot", 517, "Gold II", "Division II", played=0),
]}}


class TestTrackerParsing(unittest.TestCase):
    def test_targets(self):
        self.assertEqual(tracker_target("epic:0123abcd", "DemoPlayer"), ("epic", "DemoPlayer"))
        self.assertIsNone(tracker_target("epic:0123abcd", None))  # l'ID Epic seul renvoie 404 chez Tracker
        self.assertEqual(tracker_target("steam:7656119", None), ("steam", "7656119"))
        self.assertEqual(tracker_target("psn:123", "Pseudo_PS"), ("psn", "Pseudo_PS"))
        self.assertEqual(tracker_target("xbox:999", "Gamertag"), ("xbl", "Gamertag"))
        self.assertIsNone(tracker_target("switch:1", "Nom"))

    def test_parse_profile(self):
        r = parse_profile(PROFILE)
        self.assertEqual({k: v["mmr"] for k, v in r.items()},
                         {"1v1": 740, "2v2": 1147, "3v3": 795, "Snow Day": 750})  # casual et modes non joués exclus
        self.assertEqual((r["2v2"]["tier"], r["2v2"]["division"]), ("Champion I", "Division III"))


class _Tracker(BaseHTTPRequestHandler):
    calls: list = []
    mode = "ok"

    def do_GET(self):  # noqa: N802
        type(self).calls.append(unquote(self.path))
        if self.headers.get("TRN-Api-Key") != "cle-trn":
            code, body = 401, {"errors": [{"code": "Unauthorized", "message": "Invalid authentication credentials"}]}
        elif type(self).mode == "limit":
            code, body = 429, {"errors": [{"message": "rate limited"}]}
        elif self.path.endswith("/epic/Inconnu"):
            code, body = 404, {"errors": [{"code": "CollectorResultStatus::NotFound", "message": "not found"}]}
        else:
            code, body = 200, PROFILE
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class TestTrackerFetch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), _Tracker)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        _Tracker.calls.clear()
        _Tracker.mode = "ok"

    def test_fetch_by_name_and_steam_id_skipping_unknown(self):
        cfg = {"url": self.url, "api_key": "cle-trn"}
        ids = ["epic:aaa", "epic:bbb", "steam:7656119", "switch:1"]
        names = {"epic:aaa": "Joueur Un", "epic:bbb": "Inconnu", "switch:1": "Nom"}
        partial = []
        r = fetch_tracker(cfg, ids, names, on_partial=partial.append)
        self.assertEqual(set(r), {"epic:aaa", "steam:7656119"})
        self.assertEqual(r["epic:aaa"]["2v2"]["mmr"], 1147)
        self.assertEqual(_Tracker.calls, ["/v2/rocket-league/standard/profile/epic/Joueur Un",
                                          "/v2/rocket-league/standard/profile/epic/Inconnu",
                                          "/v2/rocket-league/standard/profile/steam/7656119"])
        self.assertEqual(len(partial), 2)  # résultats publiés au fil de l'eau

    def test_refused_key_or_rate_limit_stops_immediately(self):
        with self.assertRaises(RuntimeError):
            fetch_tracker({"url": self.url, "api_key": "mauvaise"}, ["epic:a", "epic:b"],
                          {"epic:a": "A", "epic:b": "B"})
        self.assertEqual(len(_Tracker.calls), 1)
        _Tracker.calls.clear()
        _Tracker.mode = "limit"
        with self.assertRaises(RuntimeError) as ctx:
            fetch_tracker({"url": self.url, "api_key": "cle-trn"}, ["epic:a", "epic:b"],
                          {"epic:a": "A", "epic:b": "B"})
        self.assertIn("429", str(ctx.exception))
        self.assertEqual(len(_Tracker.calls), 1)

    def test_remote_falls_back_to_tracker_when_primary_is_down(self):
        results, errors = {}, []

        def on_result(res, err):
            results.update(res)
            if err:
                errors.append(err)

        primary = {"enabled": True, "url": "http://127.0.0.1:9", "api_key": "x", "timeout_sec": 1,
                   "min_interval_sec": 0}
        tracker = {"enabled": True, "url": self.url, "api_key": "cle-trn"}
        with tempfile.TemporaryDirectory() as d:
            r = RemoteMmr(primary, Path(d) / "sample.json", on_result, tracker=tracker)
            r.start()
            try:
                r.request(["epic:aaa"], names={"epic:aaa": "Joueur Un"})
                deadline = time.time() + 10
                while "epic:aaa" not in results and time.time() < deadline:
                    time.sleep(0.05)
            finally:
                r.stop()
        self.assertEqual(results["epic:aaa"]["2v2"]["mmr"], 1147)
        self.assertEqual(errors, [])  # Tracker a pris le relais : pas d'avertissement

    def test_failed_primary_is_paused_then_retried(self):
        from unittest import mock

        from rloverlay import remote_mmr

        calls = {"primary": 0}

        def primary_down(*a, **k):
            calls["primary"] += 1
            raise RuntimeError("Serveur injoignable : timed out")

        r = RemoteMmr({"enabled": True, "url": "http://x", "api_key": "k"}, Path("x"), lambda *a: None,
                      tracker={"enabled": True, "url": self.url, "api_key": "cle-trn"})
        r._names["epic:aaa"] = "Joueur Un"
        with mock.patch.object(remote_mmr, "fetch_players", primary_down):
            self.assertIn("epic:aaa", r._fetch(["epic:aaa"]))
            self.assertIn("epic:aaa", r._fetch(["epic:aaa"]))  # en pause : pas de nouvelle attente
            self.assertEqual(calls["primary"], 1)
            r._primary_paused_until = 0.0  # pause écoulée : le principal est retenté
            r._fetch(["epic:aaa"])
            self.assertEqual(calls["primary"], 2)

    def test_own_account_goes_to_tracker_only_when_forced(self):
        from unittest import mock

        from rloverlay import remote_mmr

        def primary_down(*a, **k):
            raise RuntimeError("Serveur injoignable : timed out")

        r = RemoteMmr({"enabled": True, "url": "http://x", "api_key": "k"}, Path("x"), lambda *a: None,
                      tracker={"enabled": True, "url": self.url, "api_key": "cle-trn"})
        r.self_id = "epic:aaa"
        r._names["epic:aaa"] = "Joueur Un"
        with mock.patch.object(remote_mmr, "fetch_players", primary_down):
            with self.assertRaises(RuntimeError):
                r._fetch(["epic:aaa"])  # composition d'équipe : ton compte n'est pas demandé à Tracker
            self.assertEqual(_Tracker.calls, [])
            # Après une partie (force=True) : seule source possible si le log ne donne pas ton MMR
            self.assertEqual(r._fetch(["epic:aaa"], {"epic:aaa"})["epic:aaa"]["2v2"]["mmr"], 1147)

    def test_tracker_only_enables_remote(self):
        r = RemoteMmr({"enabled": False, "url": ""}, Path("x"), lambda *a: None,
                      tracker={"enabled": True, "api_key": "k"})
        self.assertTrue(r.enabled)
        self.assertFalse(r.primary_enabled)


class TestTrackerLocalSecrets(unittest.TestCase):
    def test_rlstats_section_feeds_tracker_and_site_host_is_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "local.json"
            p.write_text(json.dumps({"remote_mmr": {"api_key": "rls_x"},
                                     "rlstats": {"url": "https://api.tracker.gg", "api_key": "trn-key"}}),
                         encoding="utf-8")
            cfg = config_mod._merge(config_mod.DEFAULTS, {})
            self.assertTrue(config_mod.apply_local_secrets(cfg, p))
            self.assertEqual(cfg["remote_mmr"]["api_key"], "rls_x")
            self.assertEqual(cfg["tracker_mmr"]["api_key"], "trn-key")
            self.assertTrue(cfg["tracker_mmr"]["enabled"])
            # api.tracker.gg est l'API interne du site (Cloudflare) : on garde l'API publique
            self.assertEqual(cfg["tracker_mmr"]["url"], "https://public-api.tracker.gg")
            # Un choix déjà fait dans les paramètres n'est jamais écrasé
            cfg["tracker_mmr"].update(api_key="autre", enabled=False)
            config_mod.apply_local_secrets(cfg, p)
            self.assertEqual(cfg["tracker_mmr"]["api_key"], "autre")
            self.assertFalse(cfg["tracker_mmr"]["enabled"])


if __name__ == "__main__":
    unittest.main()


class TestSobriety(unittest.TestCase):
    """Pas de rafales : budget horaire, joueurs introuvables oubliés, pause après un refus."""

    def make(self, tracker_calls, behaviour=None):
        from unittest import mock

        from rloverlay import remote_mmr, tracker_mmr

        def fake_tracker(cfg, ids, names, on_partial=None, cancelled=None, allow_call=None, on_not_found=None):
            out = {}
            for pid in ids:
                if allow_call is not None and not allow_call():
                    break
                tracker_calls.append(pid)
                if behaviour == "429":
                    raise remote_mmr.HttpError(429, "rate limited")
                if pid.endswith("inconnu"):
                    on_not_found(pid)
                    continue
                out[pid] = {"2v2": {"mmr": 1000.0}}
            return out

        r = RemoteMmr({"enabled": False}, Path("x"), lambda *a: None, tracker={"enabled": True, "api_key": "k"})
        patcher = mock.patch.object(tracker_mmr, "fetch_tracker", fake_tracker)
        patcher.start()
        self.addCleanup(patcher.stop)
        return r

    def test_never_asks_tracker_for_own_profile(self):
        calls = []
        r = self.make(calls)
        r.self_id = "epic:moi"
        self.assertEqual(r._fetch(["epic:moi", "epic:autre"]), {"epic:autre": {"2v2": {"mmr": 1000.0}}})
        self.assertEqual(calls, ["epic:autre"])

    def test_unknown_player_not_asked_again(self):
        calls = []
        r = self.make(calls)
        r._fetch(["epic:inconnu"])
        r._fetch(["epic:inconnu"])
        self.assertEqual(calls, ["epic:inconnu"])

    def test_hourly_budget(self):
        from rloverlay import remote_mmr

        calls = []
        r = self.make(calls)
        for i in range(remote_mmr.HOURLY_BUDGET["tracker"] + 10):
            r._fetch([f"epic:j{i}"])
        self.assertEqual(len(calls), remote_mmr.HOURLY_BUDGET["tracker"])

    def test_rate_limit_pauses_tracker(self):
        calls = []
        r = self.make(calls, behaviour="429")
        with self.assertRaises(RuntimeError) as ctx:
            r._fetch(["epic:a", "epic:b"])
        self.assertIn("429", str(ctx.exception))
        self.assertEqual(calls, ["epic:a"])  # arrêt au premier refus
        self.assertEqual(r._fetch(["epic:c"]), {})  # en pause : aucun appel
        self.assertEqual(calls, ["epic:a"])


class TestLocalMemory(unittest.TestCase):
    def test_recent_player_mmr_served_without_request(self):
        from rloverlay.engine import Engine
        from rloverlay.launchlog import LogEvent
        from rloverlay.ranks import RankTable
        from rloverlay.store import Store

        class Remote:
            enabled = True

            def __init__(self):
                self.asked = []

            def request(self, ids, force=False, names=None):
                self.asked.append(list(ids))

        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "t.db")
            try:
                store.save_player_mmr({"epic:e1": {"2v2": {"mmr": 1180, "tier": "Champion I",
                                                           "division": "Division III"}}})
                remote = Remote()
                cfg = {"count_casual": True, "postgame_seconds": 25, "overlays": {}}
                e = Engine(store, RankTable(), cfg, remote=remote)
                e.on_log_event(LogEvent("account", {"id": "epic:moi", "name": "Moi"}), False)
                e.on_log_event(LogEvent("mmr", {"mu": 50, "tier": 16, "playlist": 11, "at": time.time(),
                                                "party_size": 1}), False)
                players = [{"Name": "Moi", "PrimaryId": "Epic|moi|0", "TeamNum": 0, "Shortcut": 1},
                           {"Name": "Opp1", "PrimaryId": "Epic|e1|0", "TeamNum": 1, "Shortcut": 2},
                           {"Name": "Opp2", "PrimaryId": "Steam|42|0", "TeamNum": 1, "Shortcut": 3}]
                e.on_stats_event("UpdateState", {"MatchGuid": "G1", "Players": players, "Game": {
                    "Teams": [{"TeamNum": 0, "Score": 0}, {"TeamNum": 1, "Score": 0}], "TimeSeconds": 300}})
                self.assertNotIn("epic:e1", remote.asked[0])  # déjà en mémoire : pas de requête
                self.assertIn("steam:42", remote.asked[0])
                self.assertEqual(e.remote_mmr["epic:e1"]["2v2"]["mmr"], 1180)
                self.assertEqual(store.cached_player_mmr(["epic:e1"], max_age_sec=0.0), {})  # expirée
            finally:
                store.close()
