"""Rapport de lag en Markdown, à donner à une IA pour qu'elle trouve la cause et propose quoi régler.

Le rapport décrit, il ne juge pas : la configuration de la machine, puis chaque partie mesurée (figeages du
jeu, charge du PC, pings, coupures). Ni pseudo, ni identifiant, ni adresse IP : seulement des mesures, des
noms de processus et des réglages.
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from . import APP_NAME, __version__
from .ranks import playlist_name
from .store import Store
from .sysprobe import WAN_TARGET, machine_info

RESULTS = {"W": "victoire", "L": "défaite", "A": "abandon"}
MAX_HITCH_ROWS = 30

PROMPT = f"""\
## Consigne pour l'IA

Ce rapport vient de {APP_NAME}, un overlay perso pour Rocket League. Pendant chaque partie, il mesure sans
rien injecter dans le jeu : les figeages du jeu, la charge du PC, un ping par seconde vers la box et vers
internet, le ping que le jeu mesure lui-même avant la partie, et les coupures avec le serveur.

Le joueur ressent du lag et veut le régler. Réponds en français :
1. **Diagnostic** : les causes probables, classées (PC, Windows, Wi-Fi ou réseau local, connexion internet,
   serveurs du jeu), chacune avec les mesures du rapport qui l'appuient ou la contredisent.
2. **Corrections** : concrètes, de la plus simple à la plus lourde, avec où cliquer ou quelle commande lancer,
   et ce qui devrait changer dans le prochain rapport si elles marchent.
3. **Angles morts** : ce que ces mesures ne permettent pas de trancher, et comment le vérifier autrement.
"""

GLOSSARY = f"""\
## Comment lire les mesures

- **Figeage** : le jeu envoie normalement son état à l'overlay à cadence fixe depuis sa boucle principale
  (voir PacketSendRate). Un silence de plus de 0,15 s est une image qui a tardé : saccade ou gel visible.
  Les silences causés par l'overlay lui-même, les buts, ralentis et pauses sont écartés.
- **CPU, GPU, RAM** : charge de tout le PC, une mesure par seconde (moyenne / pic sur la partie). « RL » est
  la part de tout le CPU utilisée par Rocket League ; 100 % divisé par le nombre de threads = un cœur plein.
  GPU : moteur 3D de la carte la plus chargée. RAM : mémoire utilisée en %.
- **Au moment du figeage** : la mesure de la seconde où le figeage a commencé.
- **Ping box** : vers la passerelle (la box). Pertes ou gigue ici = Wi-Fi, câble, carte réseau ou box.
- **Ping internet** : vers {WAN_TARGET}. Mauvais alors que la box va bien = connexion internet ou fournisseur.
- **Gigue** : écart moyen entre deux pings successifs. **p95** : 95 % des pings sont en dessous.
- **Matchmaking** : ping mesuré par le jeu vers son serveur le plus proche juste avant la partie ;
  « habituel » = médiane des 20 recherches précédentes.
- **Coupure** : liaison avec le serveur de partie fermée pour une autre raison qu'une fin de partie.
- **Non mesuré** : images par seconde, ping et pertes entre le jeu et le serveur de partie (le jeu ne les
  expose pas), températures. Les compteurs de Windows peuvent manquer sur certaines machines (« – »).
"""


def _num(v, unit: str = "", digits: int = 0) -> str:
    if v is None:
        return "–"
    s = f"{v:,.{digits}f}".replace(",", " ").replace(".", ",")
    return f"{s}{unit}"


def _avgmax(st: dict | None, unit: str = " %") -> str:
    return f"{_num(st['avg'])} / {_num(st['max'])}{unit}" if st else "–"


def _ping(p: dict | None) -> str:
    if not p:
        return "–"
    lost = f", pertes {_num(100 * p['lost'] / p['sent'], ' %', 1)}" if p["lost"] else ""
    if "avg" not in p:
        return f"aucune réponse ({p['sent']} envois)"
    return f"{_num(p['avg'])} ms, p95 {_num(p['p95'])}, gigue {_num(p['jitter'], '', 1)}{lost}"


def _date(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d/%m %H:%M")


def _flag(v, on: str = "activé", off: str = "désactivé", default: str = "réglage par défaut de Windows") -> str:
    if v is None:
        return default
    return on if v in (1, True) else off


def machine_section(info: dict) -> str:
    lines = ["## Machine", ""]
    lines.append(f"- Windows : {info.get('windows') or '–'}")
    lines.append(f"- Processeur : {info.get('cpu') or '–'} ({info.get('threads')} threads)")
    lines.append(f"- Mémoire : {_num((info.get('ram_mb') or 0) / 1024, ' Go')}")
    for g in info.get("gpus") or []:
        vram = f" · {_num(g['vram_mb'] / 1024, ' Go')}" if g.get("vram_mb") else ""
        lines.append(f"- Carte graphique : {g['name']} · pilote {g.get('driver') or '–'} du "
                     f"{g.get('driver_date') or '–'}{vram}")
    lines.append(f"- Plan d'alimentation : {info.get('power_plan') or '–'}")
    lines.append(f"- Mode Jeu : {_flag(info.get('game_mode'))} · planification GPU à accélération matérielle : "
                 f"{_flag(info.get('gpu_scheduling'))}")
    lines.append(f"- Xbox Game Bar : captures {_flag(info.get('game_dvr'), 'autorisées', 'coupées')}, "
                 f"enregistrement en arrière-plan {_flag(info.get('background_recording'), 'activé', 'désactivé')}")
    net = info.get("network")
    if net:
        wifi = ""
        if net["type"] == "wifi":
            wifi = " · " + ", ".join(f"{k} {v}" for k, v in (("signal", f"{net['signal']} %" if "signal" in net
                                                              else None), ("canal", net.get("channel")),
                                                             ("bande", net.get("band")), ("norme", net.get("radio")))
                                     if v is not None)
        lines.append(f"- Réseau : {net['type']} « {net['adapter']} » ({net.get('description') or '–'}) · "
                     f"lien {_num(net.get('link_mbps'), ' Mbit/s')}{wifi}")
    rl = info.get("rocket_league") or {}
    if rl:
        lines.append("- Rocket League (TASystemSettings.ini, TAStatsAPI.ini) : "
                     + ", ".join(f"{k}={v}" for k, v in rl.items()))
    return "\n".join(lines) + "\n"


def summary_section(rows: list[dict]) -> str:
    measured = [r for r in rows if r["data"].get("system")]
    hitches = [h for r in rows for h in r["data"]["hitches"]]
    with_hitch = [r for r in rows if r["data"]["hitches"]]
    sysv = [r["data"]["system"] for r in measured]

    def mean_of(key, sub="avg"):
        v = [s[key][sub] for s in sysv if s.get(key)]
        return sum(v) / len(v) if v else None

    def peak(key):
        v = [s[key]["max"] for s in sysv if s.get(key)]
        return max(v) if v else None

    def pings(key):
        ps = [s[key] for s in sysv if s.get(key)]
        sent, lost = sum(p["sent"] for p in ps), sum(p["lost"] for p in ps)
        avgs = [p["avg"] for p in ps if "avg" in p]
        if not sent:
            return "–"
        worst = max((100 * p["lost"] / p["sent"] for p in ps), default=0)
        return (f"{_num(sum(avgs) / len(avgs) if avgs else None)} ms en moyenne, pertes "
                f"{_num(100 * lost / sent, ' %', 1)} (pire partie {_num(worst, ' %', 1)})")

    mm = [r["data"]["mm_ping"] for r in rows if r["data"].get("mm_ping")]
    usual = [p["usual"] for p in mm if p.get("usual") is not None]
    usual_txt = f", habituel {_num(usual[-1], ' ms')}" if usual else ""
    free_mb = min((s["avail_mb_min"] for s in sysv), default=None)
    disconnects = sum(r["data"].get("disconnects", 0) for r in rows)
    lines = ["## En bref", "", "| | |", "|---|---|",
             f"| Parties mesurées | {len(rows)} (charge du PC et réseau mesurés sur {len(measured)}) |",
             f"| Parties avec figeage | {len(with_hitch)} ({len(hitches)} figeage{'s' if len(hitches) > 1 else ''}, "
             f"le plus long "
             f"{_num(max((h['ms'] for h in hitches), default=None), ' ms')}) |",
             f"| CPU, moyenne des parties / pic | {_num(mean_of('cpu'))} / {_num(peak('cpu'), ' %')} |",
             f"| Rocket League, part du CPU | {_num(mean_of('rl_cpu'))} / {_num(peak('rl_cpu'), ' %')} |",
             f"| GPU | {_num(mean_of('gpu'))} / {_num(peak('gpu'), ' %')} |",
             f"| RAM au plus haut | {_num(peak('ram'), ' %')} ({_num(free_mb, ' Mo')} libres au plus bas) |",
             f"| Ping box | {pings('ping_lan')} |",
             f"| Ping internet | {pings('ping_wan')} |",
             f"| Ping matchmaking | {len(mm)} mesures, {_num(min((p['ms'] for p in mm), default=None))} à "
             f"{_num(max((p['ms'] for p in mm), default=None), ' ms')}{usual_txt} |",
             f"| Coupures | {disconnects} |"]
    procs: dict[str, list] = {}
    for s in sysv:
        for p in s.get("top") or []:
            procs.setdefault(p["name"], []).append(p)
    if procs:
        lines += ["", "### Processus les plus actifs pendant les parties (hors Rocket League)", "",
                  "| Processus | CPU moyen | Pic | Parties où il ressort |", "|---|---|---|---|"]
        ranked = sorted(procs.items(), key=lambda kv: -sum(p["avg"] for p in kv[1]) / len(measured))
        for name, ps in ranked[:10]:
            lines.append(f"| {name} | {_num(sum(p['avg'] for p in ps) / len(measured), ' %', 1)} | "
                         f"{_num(max(p['max'] for p in ps), ' %', 1)} | {len(ps)} |")
    return "\n".join(lines) + "\n"


def matches_section(rows: list[dict]) -> str:
    lines = ["## Parties", "",
             "| Début | Mode | Résultat | Durée | Figeages (plus long) | CPU moy / pic | RL | GPU moy / pic | RAM pic "
             "| Ping box | Ping internet | Débit ↓ / ↑ pic | Matchmaking | Coupure |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        d, s = r["data"], r["data"].get("system") or {}
        hs = d["hitches"]
        score = f" {r['score_my']}-{r['score_opp']}" if r.get("score_my") is not None else ""
        result = (RESULTS.get(r["result"], "fin non vue") + score) if not r["offline"] else "hors ligne"
        dur = r["ended_at"] - r["started_at"]
        net = s.get("net") or {}
        rate = (f"{_num((net['down_kbps'] or {}).get('max', 0) / 1000, '', 1)} / "
                f"{_num((net['up_kbps'] or {}).get('max', 0) / 1000, ' Mbit/s', 1)}") if net.get("down_kbps") else "–"
        mm = d.get("mm_ping")
        mm_txt = (f"{mm['region']} {_num(mm['ms'])} ms" + (f" (habituel {_num(mm['usual'])})" if mm.get("usual")
                                                         else "")) if mm else "–"
        lines.append(" | ".join([
            f"| {_date(r['started_at'])}", playlist_name(r["playlist"]), result, f"{int(dur // 60)}:{int(dur % 60):02d}",
            f"{len(hs)} ({_num(max(h['ms'] for h in hs), ' ms')})" if hs else "0",
            _avgmax(s.get("cpu")), _avgmax(s.get("rl_cpu")), _avgmax(s.get("gpu")),
            _num((s.get("ram") or {}).get("max"), " %"), _ping(s.get("ping_lan")), _ping(s.get("ping_wan")),
            rate, mm_txt, str(d.get("disconnects") or "") + " |"]))
    return "\n".join(lines) + "\n"


def hitches_section(rows: list[dict]) -> str:
    all_h = [(r, h) for r in rows for h in r["data"]["hitches"]]
    if not all_h:
        return "## Figeages\n\nAucun figeage mesuré.\n"
    all_h.sort(key=lambda rh: -rh[1]["ms"])
    lines = [f"## Figeages ({min(len(all_h), MAX_HITCH_ROWS)} plus longs sur {len(all_h)})", "",
             "| Partie | À | Durée | CPU | RL | GPU | RAM | Processus les plus actifs | Ping box | Ping internet |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r, h in all_h[:MAX_HITCH_ROWS]:
        top = ", ".join(f"{n} {_num(p, ' %', 1)}" for n, p in h.get("top") or []) or "–"
        ms = lambda v: "perdu" if v is None else f"{v} ms"  # noqa: E731
        lines.append(f"| {_date(r['started_at'])} | {int(h['t'] // 60)}:{int(h['t'] % 60):02d} | {h['ms']} ms | "
                     f"{_num(h.get('cpu'), ' %')} | {_num(h.get('rl'), ' %')} | {_num(h.get('gpu'), ' %')} | "
                     f"{_num(h.get('ram'), ' %')} | {top} | {ms(h['lan']) if 'lan' in h else '–'} | "
                     f"{ms(h['wan']) if 'wan' in h else '–'} |")
    return "\n".join(lines) + "\n"


def build_report(rows: list[dict], machine: dict, now: float | None = None) -> str:
    now = time.time() if now is None else now
    head = [f"# Rapport de lag · {APP_NAME} {__version__}", "",
            f"Généré le {datetime.fromtimestamp(now).strftime('%d/%m/%Y à %H:%M')} · "
            + (f"{len(rows)} parties, du {_date(rows[0]['started_at'])} au {_date(rows[-1]['started_at'])}"
               if rows else "aucune partie mesurée pour l'instant"), ""]
    parts = ["\n".join(head), PROMPT, GLOSSARY, machine_section(machine)]
    if rows:
        parts += [summary_section(rows), matches_section(rows), hitches_section(rows)]
    else:
        parts.append("## Parties\n\nAucune partie mesurée : lance RLOverlay, joue quelques parties, puis "
                     "régénère le rapport.\n")
    return "\n".join(parts)


def write_report(path: Path | str, store: Store, rl_config_dir: Path | None, limit: int = 50) -> int:
    """Écrit le rapport des `limit` dernières parties ; renvoie le nombre de parties."""
    rows = store.match_health(limit)
    Path(path).write_text(build_report(rows, machine_info(rl_config_dir)), encoding="utf-8")
    return len(rows)
