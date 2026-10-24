"""Lecture (seule) de Launch.log, le journal texte que Rocket League écrit dans Documents.

On n'y prend que :
- le compte connecté (pseudo + ID Epic/Steam),
- le MMR interne (mu) et le mode à chaque lancement de recherche,
- en groupe, la recherche lancée par un coéquipier et le mode de la partie rejointe,
- la fin des parties classées.

Le log contient aussi des jetons de connexion : on ne les lit pas, on ne les stocke jamais.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

RE_TS = re.compile(r"^\[(\d+\.\d+)\]\s*")
RE_CMDLINE_USER = re.compile(r"-epicusername=(\S+).*?-epicuserid=([0-9a-fA-F]+)")
RE_LOGIN = re.compile(
    r"HandleLocalPlayerLoginStatusChanged PlayerName=(.+?) PlayerID=(\w+)\|([^|\s]+)\|\d+ "
    r"LoginStatus=(\w+) IsPrimary=(True|False)"
)
RE_MU = re.compile(r"Matchmaking: Post-divide PartyLeaderMMR: (-?\d+(?:\.\d+)?)")
RE_TIER = re.compile(r"Matchmaking: PartyLeaderTier=\((\d+)\)")
RE_START_MM = re.compile(r"Matchmaking: StartMatchmaking at (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) .*? for playlists ([\d,]+)")
RE_PARTY = re.compile(r"Party\.GetOrderedPartyMemberIDs\(\)\.Length=\((\d+)\)")
RE_RANKED_DONE = re.compile(r"Party: Ranked Game Finished")
# Écrite seulement quand un autre membre du groupe lance la recherche (rien chez soi en solo)
RE_SEARCH_BY_OTHER = re.compile(r"Party: HandleSearchStatus StatusMessage\.SearchState=\(Searching\)")
# Écrite chez chaque joueur au moment de rejoindre la partie, chef de groupe ou non
RE_JOIN = re.compile(r"Online: TryToPlayOnlineWithAntiCheat .*?PlaylistId=\((\d+)\)")

PLATFORM_MAP = {
    "epic": "epic",
    "steam": "steam",
    "ps4": "psn",
    "ps5": "psn",
    "psn": "psn",
    "xboxone": "xbox",
    "xbox": "xbox",
    "switch": "switch",
}


def normalize_id(platform: str, pid: str) -> str:
    """'Epic', 'ABC…' -> 'epic:abc…' (format commun pour l'historique et le serveur MMR)."""
    plat = PLATFORM_MAP.get(platform.lower(), platform.lower())
    if plat == "epic":
        pid = pid.lower()
    return f"{plat}:{pid}"


def normalize_primary_id(primary_id: str | None) -> str | None:
    """'Epic|abc…|0' (format de l'API de stats) -> 'epic:abc…'. None pour les bots."""
    if not primary_id:
        return None
    parts = primary_id.split("|")
    if len(parts) < 2 or parts[0].lower() == "unknown" or parts[1] in ("", "0"):
        return None
    return normalize_id(parts[0], parts[1])


@dataclass
class LogEvent:
    kind: str  # "account" | "mmr" | "party_search" | "join" | "ranked_finished" | "new_file"
    data: dict = field(default_factory=dict)


class LogParser:
    """Transforme les lignes du log en événements. Sans état global : testable ligne par ligne."""

    def __init__(self) -> None:
        self._pending: dict | None = None

    def reset(self) -> None:
        self._pending = None

    def feed(self, line: str) -> list[LogEvent]:
        out: list[LogEvent] = []
        line = line.rstrip("\r\n")

        # En-tête : la ligne de commande donne le compte Epic dès l'ouverture.
        # (Elle contient aussi un mot de passe temporaire : on n'extrait QUE pseudo et ID.)
        if line.startswith("Log: Command line:"):
            m = RE_CMDLINE_USER.search(line)
            if m:
                out.append(LogEvent("account", {"id": normalize_id("epic", m.group(2)), "name": m.group(1)}))
            return out

        body = RE_TS.sub("", line, count=1)

        m = RE_LOGIN.search(body)
        if m:
            name, plat, pid, status, primary = m.groups()
            if status == "LS_LoggedIn" and primary == "True":
                out.append(LogEvent("account", {"id": normalize_id(plat, pid), "name": name}))
            return out

        m = RE_MU.search(body)
        if m:
            out.extend(self._flush())
            self._pending = {"mu": float(m.group(1)), "tier": None, "playlist": None, "at": None}
            return out

        if self._pending is not None:
            m = RE_TIER.search(body)
            if m:
                self._pending["tier"] = int(m.group(1))
                return out
            m = RE_START_MM.search(body)
            if m:
                self._pending["at"] = (
                    datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
                )
                # Une seule playlist en général ; si plusieurs, on garde la première
                self._pending["playlist"] = int(m.group(2).split(",")[0])
                return out
            m = RE_PARTY.search(body)
            if m:
                self._pending["party_size"] = int(m.group(1))
                out.extend(self._flush())
                return out

        if RE_SEARCH_BY_OTHER.search(body):
            out.append(LogEvent("party_search"))
            return out
        m = RE_JOIN.search(body)
        if m:
            out.append(LogEvent("join", {"playlist": int(m.group(1))}))
            return out

        if RE_RANKED_DONE.search(body):
            out.append(LogEvent("ranked_finished"))
        return out

    def _flush(self) -> list[LogEvent]:
        p, self._pending = self._pending, None
        if p is None or p["playlist"] is None:
            return []
        p.setdefault("party_size", None)
        return [LogEvent("mmr", p)]

    def finish(self) -> list[LogEvent]:
        return self._flush()


class LogTailer(threading.Thread):
    """Suit Launch.log comme `tail -f`, et repart du début quand le jeu crée un nouveau fichier."""

    def __init__(self, path: Path, on_event: Callable[[LogEvent, bool], None], poll: float = 0.5):
        super().__init__(daemon=True, name="LogTailer")
        self.path = path
        self.on_event = on_event  # (event, replay) — replay=True pendant la lecture de l'existant
        self.poll = poll
        self._stop = threading.Event()
        self.parser = LogParser()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        pos = 0
        ident = None
        replay = True
        buf = b""
        while not self._stop.is_set():
            try:
                st = self.path.stat()
            except OSError:
                self._stop.wait(2)
                continue
            # Sous Windows, st_birthtime = date de création : elle change quand le jeu recrée le fichier
            new_ident = getattr(st, "st_birthtime", None) or st.st_ctime
            if ident is not None and (new_ident != ident or st.st_size < pos):
                # Nouveau fichier (le jeu renomme l'ancien en Launch-backup-….log au lancement)
                pos, buf = 0, b""
                self.parser.reset()
                self.on_event(LogEvent("new_file"), False)
            ident = new_ident
            if st.st_size > pos:
                try:
                    with open(self.path, "rb") as f:
                        f.seek(pos)
                        chunk = f.read()
                        pos += len(chunk)
                except OSError:
                    self._stop.wait(1)
                    continue
                buf += chunk
                *lines, buf = buf.split(b"\n")
                for raw in lines:
                    for ev in self.parser.feed(raw.decode("utf-8", errors="replace")):
                        self.on_event(ev, replay)
            if replay:
                for ev in self.parser.finish():
                    self.on_event(ev, True)
                replay = False
            self._stop.wait(self.poll)
