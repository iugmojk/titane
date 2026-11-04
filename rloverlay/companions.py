"""Applis ouvertes avec Rocket League par le veilleur (voir autostart.py) : Spotify agrandi sur le 2e écran, Luma,
et le Dashboard de RLOverlay (l'app l'affiche elle-même sur le 2e écran quand le veilleur le lui demande).
Il peut aussi décharger les modèles de LM Studio, qui sinon gardent jusqu'à 10 Go de mémoire vidéo pendant les parties.

Rien ne touche au jeu : Spotify est lancé par son propre exécutable puis sa fenêtre est déplacée et agrandie,
Luma est ouvert par son raccourci du menu Démarrer (le même que celui qu'on clique), qui affiche sa fenêtre.
La fenêtre de Luma tourne en administrateur : Windows interdit de la déplacer depuis ici, elle s'ouvre là où
elle était. LM Studio est déchargé par sa propre commande (`lms unload --all`), seulement s'il tourne : la commande
réveillerait son service sinon. L'appli reste ouverte.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import time
from ctypes import wintypes
from pathlib import Path
from typing import Callable

from . import config
from .winutil import IS_WINDOWS

SPOTIFY_EXE = "spotify.exe"
LMSTUDIO_EXE = "lm studio.exe"
LMS_TIMEOUT_SEC = 30
NO_WINDOW = 0x08000000   # CREATE_NO_WINDOW : pas de console qui clignote
PLACE_TIMEOUT_SEC = 30   # le temps que Spotify ouvre sa fenêtre
SETTLE_CHECKS = 4        # la fenêtre doit rester en place ce nombre de tours (Spotify remet parfois sa position)
CHECK_SEC = 0.5

MONITORINFOF_PRIMARY = 1
SW_RESTORE = 9
SW_MAXIMIZE = 3
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
GW_OWNER = 4
MONITOR_DEFAULTTONEAREST = 2
DPI_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


if IS_WINDOWS:
    _u32 = ctypes.WinDLL("user32", use_last_error=True)
    _MonitorEnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                          ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    _WndEnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _u32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), _MonitorEnumProc,
                                         wintypes.LPARAM]
    _u32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
    _u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    _u32.MonitorFromWindow.restype = wintypes.HMONITOR
    _u32.EnumWindows.argtypes = [_WndEnumProc, wintypes.LPARAM]
    _u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    _u32.GetWindow.restype = wintypes.HWND
    _u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _u32.IsWindowVisible.argtypes = [wintypes.HWND]
    _u32.IsZoomed.argtypes = [wintypes.HWND]
    _u32.IsIconic.argtypes = [wintypes.HWND]
    _u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, wintypes.UINT]


def settings() -> dict:
    """Réglage « with_game » lu sans réécrire la config (l'app peut l'écrire en même temps)."""
    try:
        user = json.loads(config.config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        user = {}
    picked = user.get("with_game") if isinstance(user, dict) else None
    return {**config.DEFAULTS["with_game"], **(picked if isinstance(picked, dict) else {})}


def open_all(cfg: dict, pids: Callable[[str], set[int]], show_dashboard: Callable[[], None] = lambda: None) -> None:
    """Décharge LM Studio puis ouvre les applis cochées. Luma d'abord (rapide), puis Spotify, qu'on attend pour
    le placer, et le Dashboard en dernier pour qu'il passe devant Spotify sur le 2e écran."""
    if cfg.get("unload_lmstudio"):
        unload_lmstudio(pids)
    if cfg.get("luma"):
        open_luma()
    if cfg.get("spotify"):
        open_spotify(pids)
    if cfg.get("dashboard"):
        show_dashboard()


def luma_shortcut() -> Path | None:
    roots = [os.environ.get("APPDATA"), os.environ.get("PROGRAMDATA")]
    for root in filter(None, roots):
        lnk = Path(root) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Luma.lnk"
        if lnk.exists():
            return lnk
    return None


def open_luma() -> bool:
    lnk = luma_shortcut()
    if lnk is None or not IS_WINDOWS:
        return False
    os.startfile(lnk)
    return True


def lms_exe() -> Path | None:
    exe = Path.home() / ".lmstudio" / "bin" / "lms.exe"
    return exe if exe.exists() else None


def unload_lmstudio(pids: Callable[[str], set[int]], run: Callable = subprocess.run) -> bool:
    """Décharge tous les modèles de LM Studio s'il tourne (il reste ouvert, on les recharge à la demande)."""
    exe = lms_exe()
    if not IS_WINDOWS or exe is None or not pids(LMSTUDIO_EXE):
        return False
    try:
        run([str(exe), "unload", "--all"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=LMS_TIMEOUT_SEC, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def spotify_exe() -> Path | None:
    exe = Path(os.environ.get("APPDATA") or "") / "Spotify" / "Spotify.exe"
    return exe if exe.exists() else None


def open_spotify(pids: Callable[[str], set[int]]) -> bool:
    """Lance Spotify (s'il tourne déjà, sa fenêtre réapparaît) puis l'agrandit sur le 2e écran."""
    if not IS_WINDOWS:
        return False
    exe = spotify_exe()
    if exe is not None:
        subprocess.Popen([str(exe)], close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    else:
        os.startfile("spotify:")  # version du Microsoft Store
    target = second_monitor()
    if target is None:
        return False  # un seul écran : pas question de couvrir le jeu
    _dpi_aware()
    return keep_in_place(lambda: main_window(pids(SPOTIFY_EXE)), target)


def keep_in_place(find: Callable[[], int | None], target: tuple[int, tuple[int, int, int, int]],
                  sleep: Callable[[float], None] = time.sleep, place: Callable | None = None,
                  placed: Callable | None = None) -> bool:
    """Place la fenêtre dès qu'elle apparaît, puis la remet en place si l'appli la déplace encore."""
    place = place or _place
    placed = placed or _is_placed
    steady = 0
    for _ in range(int(PLACE_TIMEOUT_SEC / CHECK_SEC)):
        hwnd = find()
        if hwnd:
            if placed(hwnd, target[0]):
                steady += 1
                if steady >= SETTLE_CHECKS:
                    return True
            else:
                steady = 0
                place(hwnd, target[1])
        sleep(CHECK_SEC)
    return False


def second_monitor() -> tuple[int, tuple[int, int, int, int]] | None:
    """(moniteur, zone de travail gauche-haut-droite-bas) du premier écran qui n'est pas le principal."""
    if not IS_WINDOWS:
        return None
    _dpi_aware()
    found: list[tuple[int, tuple[int, int, int, int]]] = []

    def visit(hmon, _hdc, _rect, _data):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(info)
        if _u32.GetMonitorInfoW(hmon, ctypes.byref(info)) and not info.dwFlags & MONITORINFOF_PRIMARY:
            w = info.rcWork
            found.append((hmon, (w.left, w.top, w.right, w.bottom)))
        return True

    _u32.EnumDisplayMonitors(None, None, _MonitorEnumProc(visit), 0)
    return found[0] if found else None


def main_window(pids: set[int]) -> int | None:
    """Plus grande fenêtre visible, sans propriétaire et titrée, d'un de ces processus."""
    if not IS_WINDOWS or not pids:
        return None
    best: list[tuple[int, int]] = []

    def visit(hwnd, _data):
        pid = wintypes.DWORD()
        _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if (pid.value in pids and _u32.IsWindowVisible(hwnd) and not _u32.GetWindow(hwnd, GW_OWNER)
                and _u32.GetWindowTextLengthW(hwnd) > 0):
            r = wintypes.RECT()
            _u32.GetWindowRect(hwnd, ctypes.byref(r))
            best.append(((r.right - r.left) * (r.bottom - r.top), hwnd))
        return True

    _u32.EnumWindows(_WndEnumProc(visit), 0)
    return max(best)[1] if best else None


def _is_placed(hwnd: int, hmon: int) -> bool:
    return bool(_u32.IsZoomed(hwnd)) and _u32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST) == hmon


def _place(hwnd: int, work: tuple[int, int, int, int]) -> None:
    left, top, right, bottom = work
    if _u32.IsZoomed(hwnd) or _u32.IsIconic(hwnd):
        _u32.ShowWindow(hwnd, SW_RESTORE)  # une fenêtre agrandie ne se déplace pas
    _u32.SetWindowPos(hwnd, None, left + 40, top + 40, (right - left) - 80, (bottom - top) - 80,
                      SWP_NOZORDER | SWP_NOACTIVATE)
    _u32.ShowWindow(hwnd, SW_MAXIMIZE)  # agrandie sur l'écran où elle se trouve


def _dpi_aware() -> None:
    """Coordonnées en vrais pixels, sinon un écran mis à l'échelle fausse le placement."""
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(DPI_PER_MONITOR_AWARE_V2)
    except (AttributeError, OSError):
        pass
