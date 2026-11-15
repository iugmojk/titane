"""Ouverture de RLOverlay quand Rocket League démarre (jamais de fermeture quand il s'arrête).

Un petit veilleur sans interface, lancé à l'ouverture de session Windows (clé Run de l'utilisateur), lit la
liste des processus toutes les quelques secondes : c'est un instantané du système, aucun processus n'est
ouvert, le jeu non plus. Quand le jeu démarre et que RLOverlay ne tourne pas, il lance l'app ; il ouvre
aussi les applis cochées dans les paramètres (voir companions.py).
Décocher l'option retire la clé ; le veilleur le voit et s'arrête.
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Callable

from . import applog, companions, gamemode
from .applog import swallowed
from .winutil import GAME_EXE, IS_WINDOWS

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WATCH_SCRIPT = PROJECT_ROOT / "scripts" / "watch-game.pyw"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "RLOverlay"
APP_MUTEX = "Local\\Carbone.RLOverlay"          # tenu par l'app tant qu'elle tourne
WATCH_MUTEX = "Local\\Carbone.RLOverlay.watch"  # un seul veilleur à la fois
DASHBOARD_EVENT = "Local\\Carbone.RLOverlay.dashboard"  # le veilleur demande à l'app d'afficher le Dashboard
POLL_SEC = 5

TH32CS_SNAPPROCESS = 0x2
SYNCHRONIZE = 0x00100000
ERROR_ALREADY_EXISTS = 183
INVALID_HANDLE = ctypes.c_void_p(-1).value


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


if IS_WINDOWS:
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    _k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    _k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    _k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    _k32.CreateMutexW.restype = wintypes.HANDLE
    _k32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    _k32.OpenMutexW.restype = wintypes.HANDLE
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    _k32.CreateEventW.restype = wintypes.HANDLE
    _k32.SetEvent.argtypes = [wintypes.HANDLE]
    _k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _k32.WaitForSingleObject.restype = wintypes.DWORD


def processes() -> list[tuple[int, str]]:
    """(pid, exécutable en minuscules) de chaque processus, lus dans un instantané du système."""
    if not IS_WINDOWS:
        return []
    snap = _k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE:
        return []
    out: list[tuple[int, str]] = []
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = _k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.append((e.th32ProcessID, e.szExeFile.lower()))
            ok = _k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        _k32.CloseHandle(snap)
    return out


def running_exes() -> set[str]:
    return {exe for _, exe in processes()}


def pids_of(exe: str) -> set[int]:
    return {pid for pid, name in processes() if name == exe}


def hold_mutex(name: str) -> tuple[int | None, bool]:
    """Crée (ou rejoint) un mutex nommé, gardé jusqu'à la fin du processus. Renvoie (handle, déjà pris ailleurs)."""
    if not IS_WINDOWS:
        return None, False
    h = _k32.CreateMutexW(None, False, name)
    return h, ctypes.get_last_error() == ERROR_ALREADY_EXISTS


def mutex_exists(name: str) -> bool:
    if not IS_WINDOWS:
        return False
    h = _k32.OpenMutexW(SYNCHRONIZE, False, name)
    if h:
        _k32.CloseHandle(h)
        return True
    return False


def event(name: str) -> int | None:
    """Événement nommé à réarmement automatique, partagé par le veilleur et l'app (créé par le premier venu).
    Un signal envoyé avant que l'app l'ouvre attend qu'elle le lise."""
    if not IS_WINDOWS:
        return None
    return _k32.CreateEventW(None, False, False, name) or None


def fire(handle: int | None) -> None:
    if handle:
        _k32.SetEvent(handle)


def fired(handle: int | None) -> bool:
    """Vrai une seule fois par signal (lire l'événement le réarme)."""
    return bool(handle) and _k32.WaitForSingleObject(handle, 0) == 0


def pythonw() -> Path:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return w if w.exists() else exe


def watch_command() -> str:
    return f'"{pythonw()}" "{WATCH_SCRIPT}"'


def _run_key(write: bool):
    import winreg
    access = winreg.KEY_READ | (winreg.KEY_SET_VALUE if write else 0)
    return winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, access)


def registered() -> str | None:
    """Commande inscrite au démarrage de Windows, ou None."""
    if not IS_WINDOWS:
        return None
    import winreg
    try:
        with _run_key(False) as k:
            return winreg.QueryValueEx(k, RUN_VALUE)[0]
    except OSError:
        return None


def set_enabled(on: bool) -> None:
    """Inscrit ou retire le veilleur du démarrage de Windows. À l'activation, le lance tout de suite."""
    if not IS_WINDOWS:
        return
    import winreg
    with _run_key(True) as k:
        if on:
            winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, watch_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_VALUE)
            except FileNotFoundError:
                pass
    if on and not mutex_exists(WATCH_MUTEX):
        _spawn([str(pythonw()), str(WATCH_SCRIPT)])


def sync(on: bool) -> None:
    """Met la clé Run d'accord avec le réglage (projet déplacé, venv recréé : la commande est réécrite)."""
    current = registered()
    if on and current != watch_command():
        set_enabled(True)
    elif not on and current is not None:
        set_enabled(False)


def _spawn(args: list[str]) -> None:
    flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if IS_WINDOWS else 0
    subprocess.Popen(args, cwd=PROJECT_ROOT, creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def launch_app() -> None:
    _spawn([str(pythonw()), "-m", "rloverlay"])


def open_companions(dashboard: int | None = None) -> None:
    try:
        companions.open_all(companions.settings(), pids_of, show_dashboard=lambda: fire(dashboard))
    except Exception:  # noqa: BLE001 — une appli introuvable ne doit pas arrêter le veilleur
        swallowed("Ouverture des applis compagnes")


def start_game_mode() -> None:
    try:
        gamemode.start(companions.settings())
    except Exception:  # noqa: BLE001 — Yoru ou Luma introuvables ne doivent pas arrêter le veilleur
        swallowed("Mode jeu (début)")


def stop_game_mode() -> None:
    try:
        gamemode.stop(companions.settings())
    except Exception:  # noqa: BLE001
        swallowed("Mode jeu (fin)")


def watch_loop(exes: Callable[[], set[str]], app_running: Callable[[], bool], launch: Callable[[], None],
               enabled: Callable[[], bool], sleep: Callable[[float], None] = time.sleep,
               rounds: int | None = None, on_game_start: Callable[[], None] = lambda: None,
               on_game_stop: Callable[[], None] = lambda: None) -> None:
    """Lance l'app quand le jeu apparaît (un front montant : si tu quittes l'app pendant que le jeu tourne,
    elle n'est pas relancée avant le prochain démarrage du jeu), puis les applis qui vont avec (Spotify,
    Luma), même si l'app tournait déjà. S'arrête quand l'option est décochée."""
    was_running = False
    n = 0
    while rounds is None or n < rounds:
        if not enabled():
            return
        game = GAME_EXE in exes()
        if game and not was_running:
            if not app_running():
                launch()
            on_game_start()
        elif was_running and not game:
            on_game_stop()
        was_running = game
        sleep(POLL_SEC)
        n += 1


def main() -> int:
    handle, taken = hold_mutex(WATCH_MUTEX)
    if taken:
        return 0  # un veilleur tourne déjà
    try:
        from .config import data_dir

        applog.setup(data_dir() / "logs", applog.WATCHER_LOG_NAME)
    except OSError:
        pass  # sans journal, le veilleur fonctionne quand même
    dashboard = event(DASHBOARD_EVENT)  # gardé ouvert : un signal survit au démarrage de l'app
    # Le mode jeu attend parfois Luma (jusqu'à 30 s) : dans un fil à part, pour que le veilleur continue de voir le jeu.
    watch_loop(running_exes, lambda: mutex_exists(APP_MUTEX), launch_app, lambda: registered() is not None,
               on_game_start=lambda: (open_companions(dashboard),
                                      threading.Thread(target=start_game_mode, daemon=True).start()),
               on_game_stop=stop_game_mode)
    return 0
