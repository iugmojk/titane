import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from rloverlay import music
from rloverlay.engine import Engine
from rloverlay.engine.common import music_totals
from rloverlay.launchlog import LogEvent
from rloverlay.ranks import RankTable
from rloverlay.store import Store
from tests.test_core import ME_ID, ROSTER, upd

LUMA_PLAYING = {"available": True, "playing": True, "state": "playing", "title": "Nightcall", "artist": "Kavinsky",
                "album": "OutRun", "source": "spotify", "at": 1.0}


class TestSources(unittest.TestCase):
    def test_luma_answer(self):
        self.assertEqual(music.from_luma(LUMA_PLAYING),
                         {"playing": True, "artist": "Kavinsky", "title": "Nightcall", "source": "spotify"})
        self.assertEqual(music.from_luma({**LUMA_PLAYING, "playing": False, "state": "paused"})["playing"], False)
        self.assertIsNone(music.from_luma({"available": False}))  # Luma ne sait pas lire : repli
        self.assertIsNone(music.from_luma(None))

    def test_spotify_window_titles(self):
        self.assertEqual(music.from_spotify_titles(["Daft Punk - One More Time - Radio Edit"]),
                         {"playing": True, "artist": "Daft Punk", "title": "One More Time - Radio Edit",
                          "source": "spotify"})
        self.assertEqual(music.from_spotify_titles(["Spotify Premium"]), music.SILENCE)  # en pause
        self.assertIsNone(music.from_spotify_titles([]))                                  # Spotify fermé
        self.assertIsNone(music.from_spotify_titles(["Default IME"]))

    def test_luma_first_then_spotify(self):
        def down(port):
            raise ConnectionRefusedError()
        self.assertEqual(music.read_now_playing(luma=lambda p: LUMA_PLAYING, titles=lambda: ["X - Y"])["artist"],
                         "Kavinsky")
        self.assertEqual(music.read_now_playing(luma=down, titles=lambda: ["Justice - Genesis"])["title"], "Genesis")
        self.assertEqual(music.read_now_playing(luma=lambda p: None, titles=lambda: ["Justice - Genesis"])["artist"],
                         "Justice")  # Luma d'avant l'adresse (404)
        self.assertIsNone(music.read_now_playing(luma=down, titles=lambda: []))

    def test_real_http_call_to_luma(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = b'{"available": true, "playing": true, "title": "Genesis", "artist": "Justice"}' \
                    if self.path == "/v1/now_playing" else b"{}"
                self.send_response(200 if self.path == "/v1/now_playing" else 404)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            self.assertEqual(music.read_now_playing(srv.server_port, titles=lambda: [])["artist"], "Justice")
        finally:
            srv.shutdown()
            srv.server_close()


class TestTotals(unittest.TestCase):
    def test_seconds_per_track_with_silence_and_gaps(self):
        t0 = 1000.0
        samples = [{"at": t0, "playing": True, "artist": "A", "title": "1", "source": "spotify"},
                   {"at": t0 + 5, "playing": True, "artist": "A", "title": "1", "source": "spotify"},
                   {"at": t0 + 10, "playing": False},
                   {"at": t0 + 60, "playing": True, "artist": "B", "title": "2", "source": "spotify"}]
        self.assertEqual(music_totals(samples, poll_sec=5),
                         [{"artist": "A", "title": "1", "source": "spotify", "seconds": 10},
                          {"artist": None, "title": None, "source": None, "seconds": 10},   # plafonné : lecture ratée
                          {"artist": "B", "title": "2", "source": "spotify", "seconds": 5}])
        self.assertEqual(music_totals([]), [])


class TestEngineMusic(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "t.db")
        self.e = Engine(self.store, RankTable(), {"count_casual": True, "overlays": {}})
        self.e.on_log_event(LogEvent("account", {"id": ME_ID, "name": "DemoPlayer"}), False)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_music_heard_during_the_match_is_saved(self):
        self.assertFalse(self.e.in_match())
        self.e.on_music({"playing": True, "artist": "Avant", "title": "Menu", "at": time.time()})  # hors partie
        self.e.on_stats_event("UpdateState", upd("g1", ROSTER))
        self.assertTrue(self.e.in_match())
        now = time.time()
        for i in range(3):
            self.e.on_music({"playing": True, "artist": "Kavinsky", "title": "Nightcall", "source": "spotify",
                             "at": now + 5 * i})
        self.e.on_stats_event("UpdateState", upd("g1", ROSTER, (1, 0)))
        self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": 0})
        self.assertFalse(self.e.in_match())
        rows = [dict(r) for r in self.store.db.execute("SELECT artist, title, seconds FROM match_music")]
        self.assertEqual(rows, [{"artist": "Kavinsky", "title": "Nightcall", "seconds": 15}])


class TestWatcher(unittest.TestCase):
    def test_reads_only_in_match_and_when_enabled(self):
        got, reads = [], []
        cfg = {"music": {"enabled": True}}
        state = {"in": False}
        w = music.MusicWatcher(cfg, lambda: state["in"], got.append, read=lambda port: reads.append(port) or LUMA_PLAYING)
        old = music.POLL_SEC
        music.POLL_SEC = 0.01
        try:
            w.start()
            time.sleep(0.08)
            self.assertEqual(reads, [])          # pas en partie
            state["in"] = True
            time.sleep(0.08)
            self.assertTrue(got and got[0]["artist"] == "Kavinsky" and "at" in got[0])
            cfg["music"]["enabled"] = False
            n = len(reads)
            time.sleep(0.08)
            self.assertEqual(len(reads), n)      # option décochée
        finally:
            w.stop()
            w.join(1)
            music.POLL_SEC = old


if __name__ == "__main__":
    unittest.main()
