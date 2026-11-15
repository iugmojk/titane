"""La musique écoutée pendant les parties, pour les stats selon la musique.

Source principale : Luma (Bismuth), qui lit déjà les sessions média de Windows et les publie en lecture seule sur
`GET /v1/now_playing` (127.0.0.1:43129). Luma fermé ou trop ancien : repli sur le titre de la fenêtre Spotify
(« Artiste - Titre » pendant la lecture, « Spotify » en pause), lu sans ouvrir le processus. Rien ne met en pause
ni ne change de morceau, rien ne touche au jeu. L'historique d'écoute reste dans history.db.
"""

from __future__ import annotations

import ctypes
import http.client
import json
import threading
import time
from ctypes import wintypes
from typing import Callable

from .applog import swallowed
from .luma import DEFAULT_PORT, LUMA_HOST, TIMEOUT_SEC
from .winutil import IS_WINDOWS

POLL_SEC = 5  # une lecture toutes les 5 s pendant une partie : un morceau dure bien plus
SPOTIFY_EXE = "spotify.exe"
# Titres de la fenêtre Spotify quand rien ne joue (pause, accueil)
SPOTIFY_IDLE_TITLES = {"spotify", "spotify free", "spotify premium"}

if IS_WINDOWS:
    _u32 = ctypes.WinDLL("user32", use_last_error=True)
    _WndEnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _u32.EnumWindows.argtypes = [_WndEnumProc, wintypes.LPARAM]
    _u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    _u32.GetWindow.restype = wintypes.HWND
GW_OWNER = 4


def track(artist: str | None, title: str | None, source: str | None) -> dict:
    return {"playing": True, "artist": artist or None, "title": title or None, "source": source}


SILENCE = {"playing": False, "artist": None, "title": None, "source": None}


def from_luma(data: dict) -> dict | None:
    """Réponse de Luma -> morceau ou silence ; None si Luma ne sait pas lire la musique."""
    if not isinstance(data, dict) or not data.get("available"):
        return None
    if data.get("playing") and (data.get("title") or data.get("artist")):
        return track(data.get("artist"), data.get("title"), data.get("source"))
    return dict(SILENCE)


def from_spotify_titles(titles: list[str]) -> dict | None:
    """Titres des fenêtres de Spotify -> morceau, silence (pause), ou None si aucune n'est parlante."""
    paused = False
    for t in titles:
        t = t.strip()
        if t.lower() in SPOTIFY_IDLE_TITLES:
            paused = True
        elif " - " in t:
            artist, title = t.split(" - ", 1)  # le titre du morceau peut lui-même contenir « - »
            return track(artist.strip(), title.strip(), "spotify")
    return dict(SILENCE) if paused else None


def _get_luma(port: int) -> dict | None:
    # http.client plutôt qu'urllib : aucun proxy système ne s'intercale sur la boucle locale.
    conn = http.client.HTTPConnection(LUMA_HOST, port, timeout=TIMEOUT_SEC)
    try:
        conn.request("GET", "/v1/now_playing")
        resp = conn.getresponse()
        body = resp.read()
        return json.loads(body) if resp.status == 200 else None  # 404 : Luma d'avant cette adresse
    finally:
        conn.close()


def spotify_titles(pids: set[int]) -> list[str]:
    """Titres des fenêtres principales (sans propriétaire) de Spotify, même réduites ou cachées."""
    if not IS_WINDOWS or not pids:
        return []
    out: list[str] = []

    def visit(hwnd, _data):
        pid = wintypes.DWORD()
        _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and not _u32.GetWindow(hwnd, GW_OWNER):
            n = _u32.GetWindowTextLengthW(hwnd)
            if n > 0:
                buf = ctypes.create_unicode_buffer(n + 1)
                _u32.GetWindowTextW(hwnd, buf, n + 1)
                out.append(buf.value)
        return True

    _u32.EnumWindows(_WndEnumProc(visit), 0)
    return out


def read_now_playing(port: int = DEFAULT_PORT, luma: Callable[[int], dict | None] = _get_luma,
                     titles: Callable[[], list[str]] | None = None) -> dict | None:
    """Ce qui joue : {"playing", "artist", "title", "source"} ; None si on ne peut pas le savoir
    (ni Luma ni Spotify)."""
    try:
        got = from_luma(luma(port))
        if got is not None:
            return got
    except (OSError, http.client.HTTPException, ValueError):
        pass  # Luma fermé, occupé ou réponse illisible : repli sur Spotify
    if titles is None:
        from .autostart import pids_of
        titles = lambda: spotify_titles(pids_of(SPOTIFY_EXE))  # noqa: E731
    return from_spotify_titles(titles())


class MusicWatcher(threading.Thread):
    """Relève la musique toutes les POLL_SEC secondes, seulement quand le moteur est en partie."""

    def __init__(self, cfg: dict, in_match: Callable[[], bool], record: Callable[[dict], None],
                 read: Callable[[int], dict | None] = read_now_playing):
        super().__init__(daemon=True, name="RLOverlay-Music")
        self.cfg, self.in_match, self.record, self.read = cfg, in_match, record, read
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        while not self._stop.wait(POLL_SEC):
            if not (self.cfg.get("music") or {}).get("enabled", True) or not self.in_match():
                continue
            try:
                sample = self.read(int((self.cfg.get("luma") or {}).get("port") or DEFAULT_PORT))
            except Exception:  # une lecture ratée ne doit jamais gêner l'overlay
                swallowed("Musique")
                sample = None
            if sample is not None:
                self.record({**sample, "at": time.time()})
