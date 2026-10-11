"""Client de l'API de stats officielle de Rocket League (MatchStatsExporter_TA).

Le jeu écoute en TCP sur 127.0.0.1:<Port> (49123 par défaut) et envoie des objets JSON
collés les uns aux autres : {"Event": "UpdateState", "Data": "<JSON encodé en chaîne>"}.
Rien n'est injecté dans le jeu : c'est l'export prévu par Psyonix pour les overlays.
"""

from __future__ import annotations

import codecs
import json
import socket
import threading
import traceback
from typing import Callable


class JsonStreamFramer:
    """Découpe un flux de JSON concaténés en objets complets."""

    def __init__(self) -> None:
        self._buf = ""
        self._dec = json.JSONDecoder()

    def feed(self, text: str) -> list[object]:
        self._buf += text
        out: list[object] = []
        while True:
            start = self._buf.find("{")
            if start < 0:
                self._buf = ""
                break
            try:
                obj, end = self._dec.raw_decode(self._buf, start)
            except json.JSONDecodeError:
                # Objet incomplet : on attend la suite. S'il est corrompu et que le buffer grossit
                # trop, on se resynchronise sur le prochain "{".
                if len(self._buf) - start > 4_000_000:
                    self._buf = self._buf[start + 1:]
                    continue
                self._buf = self._buf[start:]
                break
            out.append(obj)
            self._buf = self._buf[end:]
        return out


def decode_envelope(obj: object) -> tuple[str, dict] | None:
    if not isinstance(obj, dict):
        return None
    event = obj.get("Event")
    if not isinstance(event, str):
        return None
    data = obj.get("Data")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            data = {"raw": data}
    if not isinstance(data, dict):
        data = {} if data is None else {"value": data}
    return event, data


class StatsApiClient(threading.Thread):
    """Se connecte à l'API, se reconnecte tout seul (le jeu peut être lancé après l'app)."""

    def __init__(
        self,
        host: str,
        port: int,
        on_event: Callable[[str, dict], None],
        on_status: Callable[[bool], None] | None = None,
    ):
        super().__init__(daemon=True, name="StatsApiClient")
        self.host, self.port = host, port
        self.on_event = on_event
        self.on_status = on_status or (lambda connected: None)
        self._stop = threading.Event()
        self._sock: socket.socket | None = None

    def stop(self) -> None:
        self._stop.set()
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass

    def run(self) -> None:
        delay = 1.0
        while not self._stop.is_set():
            try:
                with socket.create_connection((self.host, self.port), timeout=3) as s:
                    self._sock = s
                    s.settimeout(1.0)
                    self.on_status(True)
                    delay = 1.0
                    self._read_loop(s)
            except OSError:
                pass
            finally:
                if self._sock is not None:
                    self._sock = None
                    self.on_status(False)
            self._stop.wait(delay)
            delay = min(delay * 1.5, 5.0)

    def _read_loop(self, s: socket.socket) -> None:
        framer = JsonStreamFramer()
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        while not self._stop.is_set():
            try:
                chunk = s.recv(65536)
            except socket.timeout:
                continue
            if not chunk:
                return  # le jeu a fermé la connexion
            for obj in framer.feed(decoder.decode(chunk)):
                env = decode_envelope(obj)
                if env:
                    try:
                        self.on_event(*env)
                    except Exception:  # un bug d'affichage ne doit pas couper la connexion
                        traceback.print_exc()
