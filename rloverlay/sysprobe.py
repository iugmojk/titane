"""Mesures du PC et du réseau pendant les parties, pour le rapport de lag.

Tout est lu dans Windows, en lecture seule, sans ouvrir aucun processus (le jeu compris) :
- charge du CPU, de la mémoire et du GPU (les compteurs du Gestionnaire des tâches),
- temps CPU de chaque processus, pris dans l'instantané système (NtQuerySystemInformation),
- débit et erreurs de la carte réseau qui sort vers internet, signal Wi-Fi,
- un ping par seconde vers ta box et vers 1.1.1.1 : pertes et gigue sur le réseau local ou au-delà.
Rien ne tourne entre les parties.
"""

from __future__ import annotations

import ctypes
import os
import platform
import re
import socket
import statistics
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

from .applog import swallowed

IS_WINDOWS = sys.platform == "win32"
GAME_EXE = "rocketleague.exe"
WAN_TARGET = "1.1.1.1"      # résolveur DNS de Cloudflare : répond au ping, proche de partout
PING_TIMEOUT_MS = 700       # au-delà, le paquet compte comme perdu (en jeu, il l'est de fait)
PROC_MIN_PCT = 0.5          # processus plus discrets ignorés dans chaque mesure
NO_WINDOW = 0x08000000      # CREATE_NO_WINDOW : pas de console qui clignote

# Réglages du jeu qui jouent sur la fluidité, lus dans TASystemSettings.ini
RL_KEYS = ("ResX", "ResY", "Fullscreen", "Borderless", "UseVsync", "UncappedFramerate", "CustomFPS",
           "OneFrameThreadLag", "WaitForGPU", "AllowPerFrameSleep", "AllowPerFrameYield", "ScreenPercentage",
           "AllowDynamicResolution", "DetailMode", "MaxAnisotropy", "AmbientOcclusion", "DepthOfField", "Bloom",
           "DynamicShadows", "LightShafts", "MotionBlur")


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


class UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT), ("Buffer", ctypes.c_void_p)]


class SYSTEM_PROCESS_INFORMATION(ctypes.Structure):
    # Début de la structure seulement : on avance d'une entrée à l'autre avec NextEntryOffset
    _fields_ = [("NextEntryOffset", wintypes.ULONG), ("NumberOfThreads", wintypes.ULONG),
                ("WorkingSetPrivateSize", ctypes.c_longlong), ("HardFaultCount", wintypes.ULONG),
                ("NumberOfThreadsHighWatermark", wintypes.ULONG), ("CycleTime", ctypes.c_ulonglong),
                ("CreateTime", ctypes.c_longlong), ("UserTime", ctypes.c_longlong), ("KernelTime", ctypes.c_longlong),
                ("ImageName", UNICODE_STRING), ("BasePriority", ctypes.c_long),
                ("UniqueProcessId", ctypes.c_void_p)]


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


class MIB_IF_ROW2(ctypes.Structure):
    _fields_ = [("InterfaceLuid", ctypes.c_uint64), ("InterfaceIndex", wintypes.ULONG), ("InterfaceGuid", GUID),
                ("Alias", wintypes.WCHAR * 257), ("Description", wintypes.WCHAR * 257),
                ("PhysicalAddressLength", wintypes.ULONG), ("PhysicalAddress", ctypes.c_ubyte * 32),
                ("PermanentPhysicalAddress", ctypes.c_ubyte * 32), ("Mtu", wintypes.ULONG), ("Type", wintypes.ULONG),
                ("TunnelType", ctypes.c_int), ("MediaType", ctypes.c_int), ("PhysicalMediumType", ctypes.c_int),
                ("AccessType", ctypes.c_int), ("DirectionType", ctypes.c_int),
                ("InterfaceAndOperStatusFlags", ctypes.c_ubyte), ("OperStatus", ctypes.c_int),
                ("AdminStatus", ctypes.c_int), ("MediaConnectState", ctypes.c_int), ("NetworkGuid", GUID),
                ("ConnectionType", ctypes.c_int), ("TransmitLinkSpeed", ctypes.c_uint64),
                ("ReceiveLinkSpeed", ctypes.c_uint64)] + [
        (n, ctypes.c_uint64) for n in (
            "InOctets", "InUcastPkts", "InNUcastPkts", "InDiscards", "InErrors", "InUnknownProtos", "InUcastOctets",
            "InMulticastOctets", "InBroadcastOctets", "OutOctets", "OutUcastPkts", "OutNUcastPkts", "OutDiscards",
            "OutErrors", "OutUcastOctets", "OutMulticastOctets", "OutBroadcastOctets", "OutQLen")]


class ICMP_ECHO_REPLY(ctypes.Structure):
    _fields_ = [("Address", wintypes.ULONG), ("Status", wintypes.ULONG), ("RoundTripTime", wintypes.ULONG),
                ("DataSize", wintypes.USHORT), ("Reserved", wintypes.USHORT), ("Data", ctypes.c_void_p),
                ("Ttl", ctypes.c_ubyte), ("Tos", ctypes.c_ubyte), ("Flags", ctypes.c_ubyte),
                ("OptionsSize", ctypes.c_ubyte), ("OptionsData", ctypes.c_void_p)]


class PDH_FMT_VALUE(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("longValue", ctypes.c_long), ("doubleValue", ctypes.c_double),
                    ("largeValue", ctypes.c_longlong), ("ptr", ctypes.c_void_p)]
    _fields_ = [("CStatus", wintypes.DWORD), ("u", _U)]


class PDH_FMT_ITEM(ctypes.Structure):
    _fields_ = [("szName", ctypes.c_wchar_p), ("FmtValue", PDH_FMT_VALUE)]


IF_TYPE = {6: "ethernet", 71: "wifi"}
STATUS_INFO_LENGTH_MISMATCH = -1073741820  # 0xC0000004
PDH_MORE_DATA = 0x800007D2
PDH_FMT_DOUBLE, PDH_FMT_NOCAP100 = 0x200, 0x8000

if IS_WINDOWS:
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll")
    _iphlp = ctypes.WinDLL("iphlpapi")
    _pdh = ctypes.WinDLL("pdh")
    _k32.GetSystemTimes.argtypes = [ctypes.POINTER(ctypes.c_ulonglong)] * 3
    _k32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]
    _ntdll.NtQuerySystemInformation.argtypes = [ctypes.c_int, ctypes.c_void_p, wintypes.ULONG,
                                                ctypes.POINTER(wintypes.ULONG)]
    _ntdll.NtQuerySystemInformation.restype = ctypes.c_long
    _iphlp.GetBestRoute.argtypes = [wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD * 14)]
    _iphlp.GetBestRoute.restype = wintypes.DWORD
    _iphlp.GetIfEntry2.argtypes = [ctypes.POINTER(MIB_IF_ROW2)]
    _iphlp.GetIfEntry2.restype = wintypes.DWORD
    _iphlp.IcmpCreateFile.restype = wintypes.HANDLE
    _iphlp.IcmpCloseHandle.argtypes = [wintypes.HANDLE]
    _iphlp.IcmpSendEcho.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.WORD, ctypes.c_void_p,
                                    ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD]
    _iphlp.IcmpSendEcho.restype = wintypes.DWORD
    _pdh.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE)]
    _pdh.PdhAddEnglishCounterW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, ctypes.c_size_t,
                                           ctypes.POINTER(wintypes.HANDLE)]
    _pdh.PdhCollectQueryData.argtypes = [wintypes.HANDLE]
    _pdh.PdhGetFormattedCounterArrayW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                                  ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    _pdh.PdhCloseQuery.argtypes = [wintypes.HANDLE]
    for _f in (_pdh.PdhOpenQueryW, _pdh.PdhAddEnglishCounterW, _pdh.PdhCollectQueryData,
               _pdh.PdhGetFormattedCounterArrayW, _pdh.PdhCloseQuery):
        _f.restype = wintypes.DWORD


def _ipv4(ip: str) -> int:
    return int.from_bytes(socket.inet_aton(ip), "little")


# ---------------------------------------------------------------------------------- lectures --

def system_times() -> tuple[int, int]:
    """(temps d'inactivité, temps total) de tous les cœurs, en centaines de ns."""
    idle, kernel, user = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
    _k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    return idle.value, kernel.value + user.value  # le temps noyau comprend l'inactivité


def memory() -> tuple[int, int, int]:
    """(charge en %, Mo libres, Mo au total)."""
    m = MEMORYSTATUSEX(dwLength=ctypes.sizeof(MEMORYSTATUSEX))
    _k32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.dwMemoryLoad, m.ullAvailPhys >> 20, m.ullTotalPhys >> 20


class ProcessTimes:
    """Temps CPU cumulé de chaque processus, par nom, sans ouvrir aucun processus."""

    def __init__(self) -> None:
        self._buf = ctypes.create_string_buffer(1 << 20)

    def read(self) -> dict[str, int]:
        needed = wintypes.ULONG()
        while True:
            st = _ntdll.NtQuerySystemInformation(5, self._buf, len(self._buf), ctypes.byref(needed))
            if st != STATUS_INFO_LENGTH_MISMATCH:
                break
            self._buf = ctypes.create_string_buffer(max(needed.value, len(self._buf)) * 2)
        if st != 0:
            return {}
        out: dict[str, int] = {}
        off = 0
        while True:
            p = SYSTEM_PROCESS_INFORMATION.from_buffer(self._buf, off)
            if p.UniqueProcessId and p.ImageName.Buffer:  # le processus 0 est l'inactivité du système
                name = ctypes.wstring_at(p.ImageName.Buffer, p.ImageName.Length // 2)
                out[name] = out.get(name, 0) + p.UserTime + p.KernelTime
            if not p.NextEntryOffset:
                return out
            off += p.NextEntryOffset


class GpuCounters:
    """Charge du moteur 3D et mémoire vidéo utilisée, comme le Gestionnaire des tâches."""

    def __init__(self) -> None:
        self.query = wintypes.HANDLE()
        if _pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.query)):
            raise OSError("compteurs GPU indisponibles")
        self.engine = self._add(r"\GPU Engine(*)\Utilization Percentage")
        self.vram = self._add(r"\GPU Adapter Memory(*)\Dedicated Usage")
        _pdh.PdhCollectQueryData(self.query)

    def _add(self, path: str):
        c = wintypes.HANDLE()
        return c if _pdh.PdhAddEnglishCounterW(self.query, path, 0, ctypes.byref(c)) == 0 else None

    @staticmethod
    def _values(counter) -> list[tuple[str, float]]:
        size, count = wintypes.DWORD(0), wintypes.DWORD(0)
        fmt = PDH_FMT_DOUBLE | PDH_FMT_NOCAP100
        if counter is None or _pdh.PdhGetFormattedCounterArrayW(counter, fmt, size, count, None) != PDH_MORE_DATA:
            return []
        buf = ctypes.create_string_buffer(size.value)
        if _pdh.PdhGetFormattedCounterArrayW(counter, fmt, size, count, buf):
            return []
        items = ctypes.cast(buf, ctypes.POINTER(PDH_FMT_ITEM))
        return [(items[i].szName or "", items[i].FmtValue.u.doubleValue) for i in range(count.value)
                if items[i].FmtValue.CStatus in (0, 1)]

    def read(self) -> tuple[float | None, float | None]:
        """(charge 3D en %, Mo de mémoire vidéo utilisés) de la carte la plus chargée."""
        if _pdh.PdhCollectQueryData(self.query):
            return None, None
        per_card: dict[str, float] = {}
        for name, v in self._values(self.engine):
            if name.endswith("engtype_3D"):
                card = name.split("_phys_")[0].split("luid_")[-1]
                per_card[card] = per_card.get(card, 0.0) + v
        vram = [v for _, v in self._values(self.vram)]
        return (min(100.0, max(per_card.values())) if per_card else None,
                max(vram) / 2 ** 20 if vram else None)

    def close(self) -> None:
        _pdh.PdhCloseQuery(self.query)


def route() -> tuple[str | None, int | None]:
    """(adresse de la box, index de la carte réseau) de la route vers internet."""
    row = (wintypes.DWORD * 14)()
    if _iphlp.GetBestRoute(_ipv4(WAN_TARGET), 0, ctypes.byref(row)):
        return None, None
    hop = socket.inet_ntoa(int(row[3]).to_bytes(4, "little"))
    return (hop if hop != "0.0.0.0" else None), int(row[4])


def interface(index: int) -> MIB_IF_ROW2 | None:
    r = MIB_IF_ROW2(InterfaceIndex=index)
    return r if _iphlp.GetIfEntry2(ctypes.byref(r)) == 0 else None


class Pinger:
    def __init__(self) -> None:
        self.handle = _iphlp.IcmpCreateFile()
        self._data = ctypes.create_string_buffer(b"RLOverlay-ping".ljust(32, b"."), 32)
        self._reply = ctypes.create_string_buffer(ctypes.sizeof(ICMP_ECHO_REPLY) + 32 + 8)

    def ping(self, ip: str) -> int | None:
        """Aller-retour en ms, None si perdu."""
        n = _iphlp.IcmpSendEcho(self.handle, _ipv4(ip), self._data, 32, None, self._reply, len(self._reply),
                                PING_TIMEOUT_MS)
        r = ICMP_ECHO_REPLY.from_buffer(self._reply)
        return int(r.RoundTripTime) if n and r.Status == 0 else None

    def close(self) -> None:
        _iphlp.IcmpCloseHandle(self.handle)


def wifi() -> dict:
    """Signal, canal et norme du Wi-Fi connecté (libellés de netsh en français ou en anglais)."""
    try:
        out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, timeout=5,
                             creationflags=NO_WINDOW).stdout.decode("cp850", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return {}
    info = {}
    for key, pattern in (("signal", r"^\s*Signal\s*:\s*(\d+)"), ("channel", r"^\s*(?:Canal|Channel)\s*:\s*(\d+)"),
                         ("band", r"^\s*(?:Bande|Band)\s*:\s*(.+?)\s*$"),
                         ("radio", r"^\s*(?:Type de radio|Radio type)\s*:\s*(.+?)\s*$")):
        m = re.search(pattern, out, re.MULTILINE)
        if m:
            info[key] = int(m.group(1)) if m.group(1).isdigit() else m.group(1)
    if "channel" in info and "band" not in info:
        info["band"] = "2,4 GHz" if info["channel"] <= 14 else "5 GHz ou plus"
    return info


# ------------------------------------------------------------------------------ échantillons --

class Sampler:
    """Une mesure par appel ; la première sert de point de départ et ne renvoie rien."""

    def __init__(self, ping: bool = True) -> None:
        self.ncpu = os.cpu_count() or 1
        self.procs = ProcessTimes()
        try:
            self.gpu = GpuCounters()
        except OSError:
            self.gpu = None
        self.gateway, self.if_index = route()
        row = interface(self.if_index) if self.if_index else None
        self.net = {}
        if row is not None:
            kind = IF_TYPE.get(row.Type, "autre")
            self.net = {"adapter": row.Alias, "type": kind, "link_mbps": round(row.ReceiveLinkSpeed / 1e6)}
            if kind == "wifi":
                self.net.update(wifi())
        self.pinger = Pinger() if ping else None
        self._prev = None

    def _counters(self) -> dict:
        row = interface(self.if_index) if self.if_index else None
        return {"t": time.perf_counter(), "sys": system_times(), "procs": self.procs.read(),
                "net": (row.InOctets, row.OutOctets, row.InErrors + row.InDiscards + row.OutErrors + row.OutDiscards)
                if row is not None else None}

    def sample(self) -> dict | None:
        cur, prev = self._counters(), self._prev
        self._prev = cur
        gpu, vram = self.gpu.read() if self.gpu else (None, None)
        if prev is None:
            return None
        dt = cur["t"] - prev["t"]
        idle, total = (c - p for c, p in zip(cur["sys"], prev["sys"]))
        load, avail_mb, _ = memory()
        scale = 100 / (dt * 1e7 * self.ncpu)  # centaines de ns -> % de tout le CPU
        procs, rl = {}, None
        for name, t in cur["procs"].items():
            pct = (t - prev["procs"].get(name, t)) * scale
            if name.lower() == GAME_EXE:
                rl = round(pct, 1)
            elif pct >= PROC_MIN_PCT:
                procs[name] = round(pct, 1)
        s = {"at": time.time(), "cpu": round(100 * (1 - idle / total), 1) if total else None, "ram": load,
             "avail_mb": avail_mb, "gpu": None if gpu is None else round(gpu, 1),
             "vram_mb": None if vram is None else round(vram), "rl": rl, "procs": procs}
        if cur["net"] and prev["net"]:
            s["down_kbps"] = round((cur["net"][0] - prev["net"][0]) * 8 / 1000 / dt)
            s["up_kbps"] = round((cur["net"][1] - prev["net"][1]) * 8 / 1000 / dt)
            s["net_errors"] = cur["net"][2] - prev["net"][2]
        if self.pinger:
            if self.gateway:
                s["lan"] = self.pinger.ping(self.gateway)
            s["wan"] = self.pinger.ping(WAN_TARGET)
        return s

    def close(self) -> None:
        if self.gpu:
            self.gpu.close()
        if self.pinger:
            self.pinger.close()


class Probe(threading.Thread):
    """Mesure le PC et le réseau une fois par seconde, seulement entre begin() et end()."""

    def __init__(self, period: float = 1.0):
        super().__init__(daemon=True, name="Probe")
        self.period = period
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._samples: list[dict] | None = None  # None : pas de partie en cours
        self._net: dict = {}

    def begin(self) -> None:
        with self._lock:
            self._samples, self._net = [], {}
        self._wake.set()

    def end(self) -> dict | None:
        """Mesures de la partie : {"samples": […], "net": {carte réseau}}, None si rien n'a tourné."""
        with self._lock:
            samples, self._samples = self._samples, None
            return {"samples": samples, "net": self._net} if samples is not None else None

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def run(self) -> None:
        sampler = None
        while not self._stop.is_set():
            if self._samples is None:
                if sampler:
                    sampler.close()
                    sampler = None  # la partie suivante relira la route et la carte réseau
                self._wake.wait(5)
                self._wake.clear()
                continue
            t0 = time.monotonic()
            try:
                if sampler is None:
                    sampler = Sampler()
                    with self._lock:
                        self._net = sampler.net
                s = sampler.sample()
            except Exception:  # une mesure ratée ne doit jamais gêner l'overlay
                swallowed("Mesure du PC")
                s = None
            if s:
                with self._lock:
                    if self._samples is not None:
                        self._samples.append(s)
            self._stop.wait(max(0.0, self.period - (time.monotonic() - t0)))
        if sampler:
            sampler.close()


# -------------------------------------------------------------------------------- bilan --

def _stat(values) -> dict | None:
    v = [x for x in values if x is not None]
    return {"avg": round(statistics.fmean(v), 1), "max": max(v)} if v else None


def _ping_stat(values: list[int | None]) -> dict | None:
    if not values:
        return None
    ok = [v for v in values if v is not None]
    out = {"sent": len(values), "lost": len(values) - len(ok)}
    if ok:
        q = sorted(ok)
        out.update(avg=round(statistics.fmean(ok), 1), p95=q[min(len(q) - 1, int(len(q) * 0.95))], max=q[-1])
        jumps = [abs(b - a) for a, b in zip(values, values[1:]) if a is not None and b is not None]
        out["jitter"] = round(statistics.fmean(jumps), 1) if jumps else 0.0
    return out


def _top(procs: dict[str, float], n: int = 3) -> list[list]:
    return [[k, v] for k, v in sorted(procs.items(), key=lambda kv: -kv[1])[:n]]


def summarize(capture: dict | None, hitches: list[dict], started_at: float) -> dict:
    """Bilan d'une partie : charge moyenne / maximale, processus les plus actifs, pings, et chaque
    figeage avec la mesure de la seconde où il a commencé."""
    samples = (capture or {}).get("samples") or []
    out: dict = {"hitches": []}
    for h in hitches:
        start = h["at"] - h["sec"]
        s = next((x for x in samples if x["at"] >= start), samples[-1] if samples else None)
        e = {"t": round(start - started_at, 1), "ms": round(h["sec"] * 1000)}
        if s:
            e.update({k: s.get(k) for k in ("cpu", "gpu", "ram", "rl", "lan", "wan", "down_kbps")},
                     top=_top(s["procs"]))
        out["hitches"].append(e)
    if not samples:
        return out
    n = len(samples)
    totals: dict[str, list[float]] = {}
    for s in samples:
        for name, pct in s["procs"].items():
            totals.setdefault(name, []).append(pct)
    busy = sorted(((name, sum(v) / n, max(v)) for name, v in totals.items()), key=lambda x: -x[1])
    out["system"] = {
        "samples": n, "cpu": _stat(s["cpu"] for s in samples), "gpu": _stat(s["gpu"] for s in samples),
        "ram": _stat(s["ram"] for s in samples), "avail_mb_min": min(s["avail_mb"] for s in samples),
        "vram_mb": _stat(s["vram_mb"] for s in samples), "rl_cpu": _stat(s["rl"] for s in samples),
        "top": [{"name": name, "avg": round(avg, 1), "max": peak} for name, avg, peak in busy[:6]
                if avg >= 1 or peak >= 10],
        "net": {**(capture.get("net") or {}),
                "down_kbps": _stat(s.get("down_kbps") for s in samples),
                "up_kbps": _stat(s.get("up_kbps") for s in samples),
                "errors": sum(s.get("net_errors") or 0 for s in samples)},
        "ping_lan": _ping_stat([s["lan"] for s in samples if "lan" in s]),
        "ping_wan": _ping_stat([s["wan"] for s in samples if "wan" in s]),
    }
    return out


# ------------------------------------------------------------------------------- machine --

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
