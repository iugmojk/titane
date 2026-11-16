"""Configuration de la machine qui compte pour le lag : Windows, CPU, RAM, GPU, plan d'alimentation, réglages du jeu.

Lue dans le registre, `powercfg` et les fichiers .ini de Rocket League. Rien d'identifiant (ni nom de PC, ni adresse).
"""

from __future__ import annotations

import os
import platform
import re
import subprocess
import sys
from pathlib import Path

from .winprobe import IF_TYPE, NO_WINDOW, interface, memory, route, wifi

# Réglages du jeu qui jouent sur la fluidité, lus dans TASystemSettings.ini
RL_KEYS = ("ResX", "ResY", "Fullscreen", "Borderless", "UseVsync", "UncappedFramerate", "CustomFPS",
           "OneFrameThreadLag", "WaitForGPU", "AllowPerFrameSleep", "AllowPerFrameYield", "ScreenPercentage",
           "AllowDynamicResolution", "DetailMode", "MaxAnisotropy", "AmbientOcclusion", "DepthOfField", "Bloom",
           "DynamicShadows", "LightShafts", "MotionBlur")

def _reg(root, path: str, name: str):
    import winreg
    try:
        with winreg.OpenKey(root, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def _gpus() -> list[dict]:
    import winreg
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    out = []
    for i in range(16):
        path = rf"{base}\{i:04d}"
        name = _reg(winreg.HKEY_LOCAL_MACHINE, path, "DriverDesc")
        if name is None:
            continue
        mem = _reg(winreg.HKEY_LOCAL_MACHINE, path, "HardwareInformation.qwMemorySize")
        out.append({"name": name, "driver": _reg(winreg.HKEY_LOCAL_MACHINE, path, "DriverVersion"),
                    "driver_date": _reg(winreg.HKEY_LOCAL_MACHINE, path, "DriverDate"),
                    "vram_mb": round(int.from_bytes(mem, "little") / 2 ** 20) if isinstance(mem, bytes)
                    else round(mem / 2 ** 20) if isinstance(mem, int) else None})
    return out


def _power_plan() -> str | None:
    try:
        out = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, timeout=5,
                             creationflags=NO_WINDOW).stdout.decode("cp850", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"\((.+)\)", out)
    return m.group(1) if m else None


def rl_settings(config_dir: Path | None) -> dict:
    """Réglages graphiques du jeu ([SystemSettings] de TASystemSettings.ini) et cadence de l'API de stats."""
    out: dict = {}
    if not config_dir:
        return out
    try:
        text = (config_dir / "TASystemSettings.ini").read_text(encoding="utf-8", errors="replace")
        section = text.split("[SystemSettings]", 1)[1].split("\n[", 1)[0]
        for line in section.splitlines():
            key, _, value = line.partition("=")
            if key.strip() in RL_KEYS:
                out[key.strip()] = value.strip()
    except (OSError, IndexError):
        pass
    try:
        m = re.search(r"PacketSendRate\s*=\s*(\d+)", (config_dir / "TAStatsAPI.ini").read_text(errors="replace"))
        if m:
            out["PacketSendRate"] = int(m.group(1))
    except OSError:
        pass
    return out


def machine_info(rl_config_dir: Path | None = None) -> dict:
    """Configuration de la machine qui compte pour le lag. Rien d'identifiant (ni nom de PC, ni adresse)."""
    import winreg
    hklm, hkcu = winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER
    cur = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    name = _reg(hklm, cur, "ProductName") or "Windows"
    if sys.getwindowsversion().build >= 22000:
        name = name.replace("Windows 10", "Windows 11")  # le registre garde « Windows 10 » sur Windows 11
    info: dict = {
        "windows": " ".join(str(v) for v in (name, _reg(hklm, cur, "DisplayVersion")) if v)
                   + f" (build {platform.version()})",
        "cpu": (_reg(hklm, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString") or "").strip(),
        "threads": os.cpu_count(), "ram_mb": memory()[2], "gpus": _gpus(), "power_plan": _power_plan(),
        # Absent = valeur par défaut de Windows (mode Jeu activé, enregistrement en arrière-plan coupé)
        "game_mode": _reg(hkcu, r"Software\Microsoft\GameBar", "AutoGameModeEnabled"),
        "gpu_scheduling": {2: True, 1: False}.get(_reg(hklm, r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
                                                       "HwSchMode")),
        "background_recording": _reg(hkcu, r"Software\Microsoft\Windows\CurrentVersion\GameDVR",
                                     "HistoricalCaptureEnabled"),
        "game_dvr": _reg(hkcu, r"System\GameConfigStore", "GameDVR_Enabled"),
        "rocket_league": rl_settings(rl_config_dir),
    }
    _, index = route()
    row = interface(index) if index else None
    if row is not None:
        kind = IF_TYPE.get(row.Type, "autre")
        info["network"] = {"adapter": row.Alias, "description": row.Description, "type": kind,
                           "link_mbps": round(row.ReceiveLinkSpeed / 1e6), **(wifi() if kind == "wifi" else {})}
    return info
