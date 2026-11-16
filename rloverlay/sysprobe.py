"""Mesures du PC et du réseau pendant les parties, pour le rapport de lag.

Tout est lu dans Windows, en lecture seule, sans ouvrir aucun processus (le jeu compris) :
- charge du CPU, de la mémoire et du GPU (les compteurs du Gestionnaire des tâches),
- temps CPU de chaque processus, pris dans l'instantané système (NtQuerySystemInformation),
- débit et erreurs de la carte réseau qui sort vers internet, signal Wi-Fi,
- un ping par seconde vers ta box et vers 1.1.1.1 : pertes et gigue sur le réseau local ou au-delà.
Rien ne tourne entre les parties.

Point d'entrée du reste de l'application : ce module garde l'échantillonneur (`Sampler`) et le thread (`Probe`), et
ré-exporte le contenu de `winprobe` (lectures Windows), `probesummary` (bilan) et `machineinfo` (configuration du PC).
"""

from __future__ import annotations

import os
import threading
import time

from .applog import swallowed
# Ré-exports : le reste du code importe tout cela depuis `sysprobe`
from .machineinfo import RL_KEYS, _gpus, _power_plan, _reg, machine_info, rl_settings  # noqa: F401
from .probesummary import _ping_stat, _stat, _top, summarize  # noqa: F401
from .winprobe import (  # noqa: F401
    GUID, ICMP_ECHO_REPLY, IF_TYPE, IS_WINDOWS, MEMORYSTATUSEX, MIB_IF_ROW2, NO_WINDOW, PDH_FMT_DOUBLE, PDH_FMT_ITEM,
    PDH_FMT_NOCAP100, PDH_FMT_VALUE, PDH_MORE_DATA, PING_TIMEOUT_MS, STATUS_INFO_LENGTH_MISMATCH,
    SYSTEM_PROCESS_INFORMATION, UNICODE_STRING, WAN_TARGET, GpuCounters, Pinger, ProcessTimes, _ipv4,
    interface, memory, route, system_times, wifi)

GAME_EXE = "rocketleague.exe"
PROC_MIN_PCT = 0.5          # processus plus discrets ignorés dans chaque mesure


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
