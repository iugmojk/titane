"""Lecture passive des manettes (DualSense comprise) via l'API joystick de Windows (winmm).

C'est la même couche (DirectInput / HID partagé) que celle par laquelle Rocket League lit la
manette : on lit seulement l'état des boutons, on n'envoie JAMAIS rien à la manette (aucun
rapport de sortie ni de fonctionnalité). Basculer une DualSense en mode étendu casse sa lecture
par Rocket League jusqu'au redémarrage de la manette : ce module ne le fait donc pas.
"""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes

IS_WINDOWS = sys.platform == "win32"

JOY_RETURNBUTTONS = 0x80
JOY_RETURNPOV = 0x40
JOY_RETURNPOVCTS = 0x200
JOYERR_NOERROR = 0
JOY_POVCENTERED = 0xFFFF


class JOYINFOEX(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
        ("dwXpos", wintypes.DWORD), ("dwYpos", wintypes.DWORD), ("dwZpos", wintypes.DWORD),
        ("dwRpos", wintypes.DWORD), ("dwUpos", wintypes.DWORD), ("dwVpos", wintypes.DWORD),
        ("dwButtons", wintypes.DWORD), ("dwButtonNumber", wintypes.DWORD),
        ("dwPOV", wintypes.DWORD), ("dwReserved1", wintypes.DWORD), ("dwReserved2", wintypes.DWORD),
    ]


if IS_WINDOWS:
    _winmm = ctypes.WinDLL("winmm")
    _winmm.joyGetNumDevs.restype = wintypes.UINT
    _winmm.joyGetPosEx.argtypes = [wintypes.UINT, ctypes.POINTER(JOYINFOEX)]
    _winmm.joyGetPosEx.restype = wintypes.UINT

# Boutons DirectInput d'une DualSense / DualShock 4 (numérotés à partir de 1, comme joy.cpl)
BUTTON_NAMES = {
    1: "Carré", 2: "Croix", 3: "Rond", 4: "Triangle", 5: "L1", 6: "R1", 7: "L2", 8: "R2",
    9: "Create", 10: "Options", 11: "L3", 12: "R3", 13: "PS", 14: "Pavé tactile",
}
POV_NAMES = {0: "Croix ↑", 9000: "Croix →", 18000: "Croix ↓", 27000: "Croix ←"}


def binding_label(pad: dict | None) -> str:
    if not pad:
        return "Aucun"
    if "button" in pad:
        return BUTTON_NAMES.get(pad["button"], f"Bouton {pad['button']}")
    if "pov" in pad:
        return POV_NAMES.get(pad["pov"], f"Croix {pad['pov'] // 100}°")
    return "Aucun"


def pressed_inputs(buttons: int, pov: int) -> set[tuple[str, int]]:
    """Convertit l'état brut en ensemble {('button', n), ('pov', angle)}."""
    out = {("button", i + 1) for i in range(32) if buttons & (1 << i)}
    if pov != JOY_POVCENTERED and pov <= 36000:
        # Diagonales : on garde la direction cardinale la plus proche
        out.add(("pov", int(round(pov / 9000.0)) * 9000 % 36000))
    return out


def binding_down(pad: dict | None, pressed: set[tuple[str, int]]) -> bool:
    if not pad:
        return False
    if "button" in pad:
        return ("button", int(pad["button"])) in pressed
    if "pov" in pad:
        return ("pov", int(pad["pov"])) in pressed
    return False


class Gamepads:
    """Lit toutes les manettes branchées. Appeler poll() régulièrement (≈ 12×/s)."""

    RESCAN_SEC = 3.0

    def __init__(self) -> None:
        self._ids: list[int] = []
        self._last_scan = 0.0
        self.pressed: set[tuple[str, int]] = set()

    def _read(self, jid: int) -> JOYINFOEX | None:
        info = JOYINFOEX()
        info.dwSize = ctypes.sizeof(JOYINFOEX)
        info.dwFlags = JOY_RETURNBUTTONS | JOY_RETURNPOV | JOY_RETURNPOVCTS
        if _winmm.joyGetPosEx(jid, ctypes.byref(info)) != JOYERR_NOERROR:
            return None
        return info

    def poll(self) -> set[tuple[str, int]]:
        if not IS_WINDOWS:
            return set()
        now = time.monotonic()
        if now - self._last_scan > self.RESCAN_SEC:
            self._last_scan = now
            n = min(int(_winmm.joyGetNumDevs()), 16)
            self._ids = [j for j in range(n) if self._read(j) is not None]
        pressed: set[tuple[str, int]] = set()
        for jid in list(self._ids):
            info = self._read(jid)
            if info is None:
                self._ids.remove(jid)
                continue
            pressed |= pressed_inputs(info.dwButtons, info.dwPOV)
        self.pressed = pressed
        return pressed

    @property
    def connected(self) -> int:
        return len(self._ids)
