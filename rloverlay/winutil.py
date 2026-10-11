"""Petits appels Windows en lecture seule : touches enfoncées et fenêtre au premier plan.

GetAsyncKeyState lit l'état du clavier sans l'intercepter (le jeu reçoit la touche normalement)
et sans rien injecter dans aucun processus.
"""

from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _user32.GetAsyncKeyState.restype = ctypes.c_short
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                     ctypes.POINTER(wintypes.DWORD)]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
GAME_EXE = "rocketleague.exe"

_cache = {"hwnd": None, "name": ""}


def key_down(vk: int) -> bool:
    if not IS_WINDOWS or not vk:
        return False
    return bool(_user32.GetAsyncKeyState(vk) & 0x8000)


def foreground_exe() -> str:
    """Nom de l'exécutable de la fenêtre active (en minuscules), ex. 'rocketleague.exe'."""
    if not IS_WINDOWS:
        return ""
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return ""
    if hwnd == _cache["hwnd"]:
        return _cache["name"]
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    name = ""
    h = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if h:
        try:
            buf = ctypes.create_unicode_buffer(520)
            size = wintypes.DWORD(len(buf))
            if _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                name = os.path.basename(buf.value).lower()
        finally:
            _kernel32.CloseHandle(h)
    _cache.update(hwnd=hwnd, name=name)
    return name


def game_focused() -> bool:
    return foreground_exe() == GAME_EXE


# Codes VK courants, pour la config (players_hotkey_vk / toggle_hotkey_vk)
VK_NAMES = {
    "Tab": 0x09, "Shift": 0x10, "Ctrl": 0x11, "Alt": 0x12, "CapsLock": 0x14,
    **{f"F{i}": 0x6F + i for i in range(1, 13)},
}
