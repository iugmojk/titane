"""Bilan d'une partie à partir des mesures du PC et des figeages : fonctions pures, sans lecture système.

Moyenne / maximum de la charge, processus les plus actifs, statistiques de ping (pertes, gigue) et, pour chaque
figeage, la mesure de la seconde où il a commencé.
"""

from __future__ import annotations

import statistics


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
