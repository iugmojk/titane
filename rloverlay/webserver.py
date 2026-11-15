"""Serveur local du panneau de statistiques, pour l'ouvrir dans un navigateur.

N'écoute que 127.0.0.1 : aucun autre appareil n'y accède. On ne sert que la page et ses fichiers
(CSS, scripts), les logos de rang et les données (/api/stats) ; tout autre chemin répond 404. L'en-tête Host
est vérifié pour qu'un site ouvert dans le navigateur ne puisse pas lire les stats par un autre nom
de domaine pointé vers 127.0.0.1.
"""

from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import re
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
PAGES = {"/": "stats.html", "/stats": "stats.html", "/stats.html": "stats.html",
         "/common.js": "common.js", "/common.css": "common.css", "/statscore.js": "statscore.js",
         "/stats.css": "stats.css", "/stats.js": "stats.js", "/stats-sheets.js": "stats-sheets.js",
         "/stats-demo.js": "stats-demo.js"}
EXTRA_NAME = re.compile(r"^[a-z0-9-]+\.js$")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
         ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".jpg": "image/jpeg"}


class _Server(ThreadingHTTPServer):
    # Sous Windows, SO_REUSEADDR laisse un second programme écouter le même port : port exclusif
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class StatsServer:
    def __init__(self, port: int, data: Callable[[], dict], icons: dict[str, Path]):
        self.port = port
        self.data = data      # () -> données du panneau, comme pour la fenêtre
        self.icons = icons    # tier -> fichier du logo de rang
        self.httpd: _Server | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def start(self) -> None:
        handler = type("Handler", (_Handler,), {"server_ref": self})
        try:
            self.httpd = _Server(("127.0.0.1", self.port), handler)
        except OSError:
            # Port déjà pris : un port libre au hasard, le menu ouvre la bonne adresse
            self.httpd = _Server(("127.0.0.1", 0), handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="StatsServer").start()

    def stop(self) -> None:
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None

    def payload(self) -> bytes:
        d = dict(self.data())
        d["rank_icons"] = {t: f"/ranks/{t}{f.suffix}" for t, f in self.icons.items()}
        return json.dumps(d, ensure_ascii=False).encode("utf-8")


class _Handler(BaseHTTPRequestHandler):
    server_ref: StatsServer

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:  # noqa: N802
        srv = self.server_ref
        if self.headers.get("Host") not in (f"127.0.0.1:{srv.port}", f"localhost:{srv.port}"):
            return self._send(403, b"", ".html")
        path = urlsplit(self.path).path
        if path == "/api/stats":
            return self._send(200, srv.payload(), ".json")
        if path in PAGES:
            f = WEB_DIR / PAGES[path]
            return self._send(200, f.read_bytes(), f.suffix)
        if path.startswith("/extras/"):
            # Fonctions ajoutées au panneau, une par fichier (web/extras/*.js) : nom simple, pas de chemin
            name = path[len("/extras/"):]
            f = WEB_DIR / "extras" / name
            if EXTRA_NAME.match(name) and f.is_file():
                return self._send(200, f.read_bytes(), f.suffix)
        if path.startswith("/ranks/"):
            name = path[len("/ranks/"):]
            tier, _, ext = name.partition(".")
            f = srv.icons.get(tier)
            if f is not None and f.suffix == f".{ext}" and f.is_file():
                return self._send(200, f.read_bytes(), f.suffix)
        self._send(404, b"", ".html")

    def _send(self, code: int, body: bytes, suffix: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", TYPES.get(suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)
