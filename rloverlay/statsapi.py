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
import time
from typing import Callable

from .applog import swallowed

HITCH_SEC = 0.15  # au-delà, l'image qui tarde se voit à l'écran
PAUSE_SEC = 5.0   # au-delà, c'est un chargement ou une pause, pas un figeage
RECONNECT_MIN_SEC = 1.0  # attente avant de retenter la connexion, multipliée par 1,5 à chaque échec
RECONNECT_MAX_SEC = 5.0
# Envoyés en plein jeu : ils ne coupent pas la mesure entre deux UpdateState (but, ralenti, pause… si)
IN_PLAY_EVENTS = frozenset({"UpdateState", "BallHit", "ClockUpdatedSeconds", "StatfeedEvent", "CrossbarHit"})


_LITERALS = ("true", "false", "null", "NaN", "Infinity", "-Infinity")
_NUMBER_CHARS = frozenset("0123456789.eE+-")


def _maybe_incomplete(buf: str, e: json.JSONDecodeError) -> bool:
    """L'erreur peut-elle venir d'un objet coupé en fin de buffer (et non d'un objet invalide) ?"""
    tail = buf[e.pos:]
    return (e.pos >= len(buf) or e.msg.startswith("Unterminated string")
            or (e.msg.startswith("Invalid \\uXXXX escape") and len(tail) < 6)
            or any(lit.startswith(tail) for lit in _LITERALS)
            or set(tail) <= _NUMBER_CHARS)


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
            except json.JSONDecodeError as e:
                # Invalide (accolade parasite…) : on se resynchronise sur le prochain "{". Incomplet : on attend
                # la suite ; s'il grossit trop sans jamais se terminer, même resynchronisation.
                if not _maybe_incomplete(self._buf, e) or len(self._buf) - start > 4_000_000:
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


class GapMeter:
    """Figeages du jeu, vus de l'extérieur : le jeu envoie UpdateState à cadence fixe (PacketSendRate)
    depuis sa boucle principale, donc un trou dans le flux est une image qui a tardé. Si le retard vient
    de l'app, les messages s'accumulent dans le socket et arrivent groupés : ce trou-là ne compte pas."""

    def __init__(self) -> None:
        self.last: float | None = None

    def feed(self, at: float, events: list[str]) -> float | None:
        """Événements d'un paquet reçu à `at` (horloge monotone, s) ; renvoie la durée du figeage ou None."""
        if not events:
            return None
        if any(e not in IN_PLAY_EVENTS for e in events):
            self.last = None
            return None
        gap, self.last = (at - self.last if self.last is not None else None), at
        if gap is None or not HITCH_SEC <= gap <= PAUSE_SEC or events.count("UpdateState") > 1:
            return None
        return gap


class StatsApiClient(threading.Thread):
    """Se connecte à l'API, se reconnecte tout seul (le jeu peut être lancé après l'app)."""

    def __init__(
        self,
        host: str,
        port: int,
        on_event: Callable[[str, dict], None],
        on_status: Callable[[bool], None] | None = None,
        on_hitch: Callable[[float], None] | None = None,
    ):
        super().__init__(daemon=True, name="StatsApiClient")
        self.host, self.port = host, port
        self.on_event = on_event
        self.on_status = on_status or (lambda connected: None)
        self.on_hitch = on_hitch or (lambda sec: None)  # figeage du jeu (durée en s), voir GapMeter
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
        delay = RECONNECT_MIN_SEC
        while not self._stop.is_set():
            try:
                with socket.create_connection((self.host, self.port), timeout=3) as s:
                    self._sock = s
                    s.settimeout(1.0)
                    self.on_status(True)
                    delay = RECONNECT_MIN_SEC
                    self._read_loop(s)
            except OSError:
                pass
            finally:
                if self._sock is not None:
                    self._sock = None
                    self.on_status(False)
            self._stop.wait(delay)
            delay = min(delay * 1.5, RECONNECT_MAX_SEC)

    def _read_loop(self, s: socket.socket) -> None:
        framer = JsonStreamFramer()
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        meter = GapMeter()
        while not self._stop.is_set():
            try:
                chunk = s.recv(65536)
            except socket.timeout:
                continue
            if not chunk:
                return  # le jeu a fermé la connexion
            at = time.perf_counter()
            envs = [env for env in map(decode_envelope, framer.feed(decoder.decode(chunk))) if env]
            hitch = meter.feed(at, [name for name, _ in envs])
            calls = ([(self.on_hitch, (hitch,))] if hitch is not None else []) + [(self.on_event, env) for env in envs]
            for fn, args in calls:
                try:
                    fn(*args)
                except Exception:  # un bug d'affichage ne doit pas couper la connexion
                    swallowed(f"API de stats ({getattr(fn, '__name__', fn)})")
