import http.client
import json
import re
import tempfile
import unittest
from pathlib import Path

from rloverlay.webserver import StatsServer


class TestStatsServer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        icon = Path(self.tmp.name) / "16.png"
        icon.write_bytes(b"\x89PNG-test")
        self.srv = StatsServer(0, lambda: {"matches": [], "rank_icons": {"16": "file:///secret"}}, {"16": icon})
        self.srv.start()

    def tearDown(self):
        self.srv.stop()
        self.tmp.cleanup()

    def get(self, path, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=5)
        c.request("GET", path, headers={"Host": host or f"127.0.0.1:{self.srv.port}"})
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, r.getheader("Content-Type"), body

    def test_page_data_and_icons(self):
        code, ctype, body = self.get("/")
        self.assertEqual((code, ctype), (200, "text/html; charset=utf-8"))
        # Chaque fichier que la page charge (CSS, scripts, extras) est servi
        refs = re.findall(rb'(?:src|href)="([^"]+)"', body)
        self.assertGreater(len(refs), 10)
        for ref in refs:
            self.assertEqual(self.get("/" + ref.decode())[0], 200, ref)
        self.assertIn(b"api/stats", self.get("/stats-demo.js")[2])
        code, _, body = self.get("/api/stats?t=1")
        self.assertEqual(code, 200)
        # Les logos passent par le serveur : un navigateur n'ouvre pas les fichiers locaux
        self.assertEqual(json.loads(body)["rank_icons"], {"16": "/ranks/16.png"})
        self.assertEqual(self.get("/ranks/16.png")[1:], ("image/png", b"\x89PNG-test"))

    def test_extras_are_served_by_simple_name_only(self):
        from rloverlay import webserver
        extras = webserver.WEB_DIR / "extras"
        probe = extras / "zz-sonde-test.js"
        extras.mkdir(exist_ok=True)
        probe.write_text("// sonde", encoding="utf-8")
        try:
            self.assertEqual(self.get("/extras/zz-sonde-test.js")[:2], (200, "text/javascript; charset=utf-8"))
        finally:
            probe.unlink()
        for path in ("/extras/zz-sonde-test.js", "/extras/../stats.html", "/extras/..%2Fstats.html",
                     "/extras/Majuscule.js", "/extras/nom.py"):
            self.assertEqual(self.get(path)[0], 404, path)

    def test_everything_else_is_refused(self):
        for path in ("/ranks/16.webp", "/ranks/3.png", "/../rloverlay/app.py", "/overlay.html", "/web/stats.html"):
            self.assertEqual(self.get(path)[0], 404, path)
        # Un autre nom de domaine pointé vers 127.0.0.1 ne lit pas les stats
        self.assertEqual(self.get("/api/stats", host="exemple.test")[0], 403)
        self.assertEqual(self.get("/api/stats", host=f"localhost:{self.srv.port}")[0], 200)

    def test_busy_port_falls_back_to_a_free_one(self):
        other = StatsServer(self.srv.port, dict, {})
        other.start()
        try:
            self.assertNotEqual(other.port, self.srv.port)
            self.assertEqual(other.url, f"http://127.0.0.1:{other.port}/")
        finally:
            other.stop()


if __name__ == "__main__":
    unittest.main()
