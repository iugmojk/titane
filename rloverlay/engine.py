"""Le cerveau : combine l'API de stats, le log, l'historique et le serveur MMR, et produit
l'état affiché par chaque overlay (en jeu, fin de partie, joueurs, session)."""

from __future__ import annotations

import threading
import time
import math
from typing import Callable

from .launchlog import LogEvent, normalize_primary_id
from .ranks import RankTable, is_ranked, mu_to_mmr, playlist_key, playlist_name
from .store import Store

QUEUE_WINDOW_SEC = 15 * 60  # une recherche de partie plus vieille que ça ne compte plus pour la suivante
REMOTE_SELF_DELAY_SEC = 6   # après la fin d'un match, délai avant de redemander son propre MMR
REMOTE_SELF_RETRY_SEC = 20  # la source n'a pas encore la nouvelle valeur : un seul nouvel essai
OWN_REFRESH_MIN_SEC = 120   # en groupe, ton MMR redemandé au plus une fois par recherche
LEAVE_GRACE_SEC = 2        # laisse arriver MatchEnded après la sortie du serveur
MAX_REMOTE_MATCH_DELTA = 40  # au-delà, impossible d'attribuer la valeur serveur à une seule partie
REMOTE_ROSTER_RETRY_SEC = 30
PLAYER_MMR_MEMORY_SEC = 6 * 3600  # MMR d'un autre joueur réutilisé sans requête pendant ce délai
MAX_ROSTER_RETRIES = 2
GOAL_SHOW_SEC = 6           # vitesse du but affichée en partie pendant ce délai
UU_PER_SEC_MIN = 250        # au-delà, GoalSpeed est en unités Unreal/s (cm/s), pas en km/h
MY_STATS = ("score", "goals", "assists", "saves", "shots", "demos")
# Diagnostic de lag : la fin de partie ne signale que ce qui sort de l'ordinaire
LAG_HITCHES = 3             # figeages du jeu dans une partie avant de les signaler…
LAG_WORST_SEC = 0.4         # … ou un seul, s'il dure au moins ça
PING_SAMPLES = 5            # mesures nécessaires pour connaître ton ping habituel
PING_EXTRA_MS = 15          # ping signalé s'il dépasse l'habituel de 15 ms et de moitié
DISCONNECT_LATE_SEC = 30    # une coupure lue juste après la fin compte pour la partie qui vient de finir


def goal_kmh(speed) -> float | None:
    """Vitesse du but en km/h. La doc Psyonix annonce des unités Unreal/s, ses exemples (87,3) ressemblent
    à des km/h : la balle ne dépassant pas ~6000 uu/s (216 km/h), une valeur au-delà de 250 est en uu/s."""
    if not isinstance(speed, (int, float)) or isinstance(speed, bool) or not math.isfinite(speed) or speed <= 0:
        return None
    return round(speed * 0.036 if speed > UU_PER_SEC_MIN else float(speed), 1)


class Engine:
    def __init__(self, store: Store, ranks: RankTable, cfg: dict, remote=None,
                 on_dirty: Callable[[], None] | None = None):
        self.store = store
        self.ranks = ranks
        self.cfg = cfg
        self.remote = remote
        self.on_dirty = on_dirty or (lambda: None)
        # But marqué : on_goal(équipe du buteur, ton équipe, couleur de l'équipe ou None)
        self.on_goal: Callable[[int | None, int | None, str | None], object] = lambda *_: None
        self.lock = threading.RLock()
        self.dirty = True

        self.session_start = time.time()
        self._session_history_since = self.session_start - 6 * 3600
        self.account: dict | None = None
        self.stats_connected = False
        self.queued: dict | None = None        # dernière recherche : {"playlist", "at"}
        self.mmr: dict[int, dict] = {}         # playlist -> {"mmr", "mu", "tier", "at", "source"}
        self.match: dict | None = None
        self.phase = "idle"                    # idle | match | postgame | freeplay
        self.last_finished: dict | None = None
        self.postgame_until = 0.0
        self.remote_mmr: dict[str, dict] = {}  # id joueur -> {"2v2": {"mmr": …}, …}
        self.remote_error: str | None = None
        self.flags = {"players": False, "session": False}  # touches / boutons maintenus ou basculés
        self._pending_exact: list[dict] = []   # parties terminées qui attendent leur vrai MMR
        self._remote_self_at = 0.0
        self._remote_self_retried = False
        self._own_refresh_at = 0.0
        self._derived: dict | None = None      # cache des stats tirées de la base
        self._finished_guids: list[str] = []
        self._goal_record: float | None = None  # ton but le plus rapide (km/h), lu une fois dans la base
        self._goal_record_loaded = False
        self.last_ping: dict | None = None     # ping de la dernière recherche : {"region", "ms", "usual", "at"}

    # ------------------------------------------------------------------ utilitaires internes --

    def _touch(self, derived: bool = False) -> None:
        self.dirty = True
        if derived:
            self._derived = None
        self.on_dirty()

    def _count_casual(self) -> bool:
        return bool(self.cfg.get("count_casual", True))

    # ------------------------------------------------------------------------------- le log --

    def on_log_event(self, ev: LogEvent, replay: bool) -> None:
        with self.lock:
            if ev.kind == "account":
                self._set_account(ev.data["id"], ev.data["name"])
            elif ev.kind == "mmr":
                self._on_mmr(ev.data, replay)
            elif ev.kind == "party_search" and not replay:
                self._refresh_own_mmr()
            elif ev.kind == "join" and not replay:
                self._on_join(ev.data["playlist"])
            elif ev.kind == "ping" and not replay:
                usual = self.store.usual_ping(PING_SAMPLES)  # avant d'y ajouter la mesure du jour
                self.store.add_region_ping(ev.data["region"], ev.data["ms"], time.time())
                self.last_ping = {**ev.data, "usual": usual, "at": time.time()}
            elif ev.kind == "disconnect" and not replay:
                self._on_disconnect()
            elif ev.kind == "new_file":
                self.queued = None

    def _set_account(self, acc_id: str, name: str) -> None:
        if self.account and self.account["id"] == acc_id and self.account["name"] == name:
            return
        self.account = {"id": acc_id, "name": name}
        self.store.upsert_account(acc_id, name)
        self.mmr = {pl: {"mmr": v, "mu": None, "tier": None, "at": 0, "source": "history"}
                    for pl, v in self.store.latest_mmr_by_playlist(acc_id).items()}
        self._goal_record_loaded = False
        self._touch(derived=True)

    def _on_mmr(self, d: dict, replay: bool) -> None:
        pl, at = d["playlist"], d.get("at") or time.time()
        self.queued = {"playlist": pl, "at": at}
        if not self.account:
            return
        if d.get("party_size") and d["party_size"] > 1:
            # En groupe, le log donne le MMR du chef / une moyenne : pas le tien.
            if not replay:
                self._refresh_own_mmr()
            self._touch()
            return
        mmr = float(mu_to_mmr(d["mu"]))
        self.store.add_snapshot(self.account["id"], pl, mmr, d["mu"], d.get("tier"), "log", at)
        prev = self.mmr.get(pl)
        if prev is None or at >= prev.get("at", 0):
            self.mmr[pl] = {"mmr": mmr, "mu": d["mu"], "tier": d.get("tier"), "at": at, "source": "log"}
        if not replay:
            self._resolve_exact(pl, mmr, at)
        self._touch(derived=True)

    def _on_join(self, pl: int) -> None:
        """Partie rejointe : seule trace du mode quand un coéquipier a lancé la recherche."""
        now = time.time()
        if self.match and not self.match.get("ended"):
            return
        q = self.queued
        if q is None or q["playlist"] != pl or now - q["at"] >= QUEUE_WINDOW_SEC:
            self.queued = {"playlist": pl, "at": now}

    def _on_disconnect(self) -> None:
        m, lf = self.match, self.last_finished
        if m and not m.get("ended"):
            m["health"]["disconnects"] += 1
        elif lf and time.time() - lf["ended_at"] < DISCONNECT_LATE_SEC:
            lf["health"]["disconnects"] += 1
            self._touch()

    def _refresh_own_mmr(self) -> None:
        """En groupe, le log ne donne pas ton MMR : on le redemande dès la recherche."""
        now = time.time()
        if self.remote is None or not self.account or now - self._own_refresh_at < OWN_REFRESH_MIN_SEC:
            return
        self._own_refresh_at = now
        self.remote.request([self.account["id"]], force=True, names={self.account["id"]: self.account["name"]})

    def _resolve_exact(self, pl: int, mmr: float, at: float) -> None:
        """Le vrai MMR après un match n'apparaît qu'à la recherche suivante : on corrige l'estimation."""
        for p in reversed(self._pending_exact):
            if p["playlist"] == pl and at >= p["ended_at"]:
                self.store.set_match_mmr_after(p["match_id"], mmr, True)
                if self.last_finished and self.last_finished["match_id"] == p["match_id"]:
                    self.last_finished["mmr_after"] = mmr
                    self.last_finished["exact"] = True
                self._pending_exact = [x for x in self._pending_exact if x is not p and x["playlist"] != pl]
                break

    # ----------------------------------------------------------------------- l'API de stats --

    def on_stats_status(self, connected: bool) -> None:
        with self.lock:
            self.stats_connected = connected
            if not connected and self.phase in ("match", "freeplay"):
                if self.match and not self.match.get("ended"):
                    self._on_destroyed()
                    self._touch()
                    return
                self.phase = "idle"
                self.match = None
            self._touch()

    def on_stats_event(self, name: str, data: dict) -> None:
        with self.lock:
            guid = data.get("MatchGuid") or ""
            if guid and guid in self._finished_guids:
                return
            if name not in ("UpdateState", "MatchCreated", "MatchInitialized") and guid \
                    and (not self.match or guid != self.match["guid"]):
                return  # un événement de l'ancien serveur ne concerne pas le nouveau match
            if name == "UpdateState":
                self._on_update(data)
            elif name == "MatchEnded":
                self._finish(data.get("WinnerTeamNum"))
            elif name == "MatchDestroyed":
                self._on_destroyed()
            elif name == "PodiumStart":
                self._finish_from_score()
            elif name in ("MatchCreated", "MatchInitialized"):
                guid = data.get("MatchGuid") or ""
                if self.match and self.match.get("ended") and guid != self.match["guid"]:
                    self.match = None  # la prochaine mise à jour démarrera une nouvelle partie
                elif self.match and guid and self.match["guid"] and guid != self.match["guid"]:
                    self._on_destroyed(defer=False)
            elif name == "GoalScored":
                if self.match:
                    self._on_goal(data)

    def on_hitch(self, sec: float) -> None:
        """Le flux de l'API s'est interrompu en pleine partie : le jeu a figé (voir statsapi.GapMeter)."""
        with self.lock:
            m = self.match
            if self.phase == "match" and m and not m.get("ended") and "left_at" not in m:
                m["health"]["hitches"].append(sec)

    def _on_goal(self, data: dict) -> None:
        m = self.match
        scorer = data.get("Scorer") or {}
        team, kmh = scorer.get("TeamNum"), goal_kmh(data.get("GoalSpeed"))
        # Le buteur n'a pas d'identifiant : on le reconnaît à son nom et à son équipe
        mine = any(p["is_me"] and p["name"] == scorer.get("Name") and p["team"] == team
                   for p in m["players"].values())
        record = False
        if mine and kmh is not None and self.account and not m["offline"]:  # les parties hors ligne ne sont pas gardées
            # Le record se bat contre les parties précédentes, pas contre un autre but du même match
            before = m.setdefault("goal_record_before", self._fastest_goal())
            record = before is not None and kmh > before
            if self._goal_record is None or kmh > self._goal_record:
                self._goal_record = kmh
        goal = {"scorer": scorer.get("Name"), "team": team, "speed": data.get("GoalSpeed"), "kmh": kmh,
                "mine": mine, "record": record, "at": time.time()}
        m["last_goal"] = goal
        m.setdefault("goals", []).append(goal)
        self.on_goal(team, m["my_team"], m["team_colours"].get(team))
        self._touch()

    def _fastest_goal(self) -> float | None:
        if not self._goal_record_loaded and self.account:
            self._goal_record = self.store.fastest_goal(self.account["id"])
            self._goal_record_loaded = True
        return self._goal_record

    def _on_update(self, d: dict) -> None:
        guid = d.get("MatchGuid") or ""
        players = d.get("Players") or []
        game = d.get("Game") or {}
        humans = [p for p in players if normalize_primary_id(p.get("PrimaryId"))]

        if not guid and len(players) <= 1:
            # Un état vide vient du menu ; seul un joueur local sans playlist de match est du freeplay.
            freeplay = (len(players) == 1 and bool(humans) and game.get("PlaylistId") in (None, 0)
                        and (not self.account or normalize_primary_id(players[0].get("PrimaryId")) == self.account["id"]))
            next_phase = "freeplay" if freeplay else "idle"
            if self.match is not None and not self.match.get("ended"):
                self._on_destroyed()  # on a quitté la partie sans recevoir MatchDestroyed
            if self.phase != next_phase and self.phase != "postgame":
                self.phase = next_phase
                if not self.match or self.match.get("ended"):
                    self.match = None
                self._touch()
            elif self.phase == "postgame" and time.time() >= self.postgame_until:
                self.phase = next_phase
                self._touch()
            return

        m = self.match
        if m is None or (guid and m["guid"] and guid != m["guid"]) or (m.get("ended") and guid != m["guid"]):
            if m is not None and not m.get("ended"):
                self._on_destroyed(defer=False)
            m = self._start_match(guid)

        if m.get("ended"):
            # Le jeu continue d'envoyer l'état pendant le podium : on fige le résultat
            return
        m.pop("left_at", None)
        actual_pl = game.get("PlaylistId")
        if isinstance(actual_pl, int) and not isinstance(actual_pl, bool) and actual_pl != m["playlist"]:
            m["playlist"], m["ranked"] = actual_pl, is_ranked(actual_pl)
            m["mmr_before"] = self.mmr.get(actual_pl, {}).get("mmr")

        roster_changed = False
        my_id = self.account["id"] if self.account else None
        for p in players:
            pid = normalize_primary_id(p.get("PrimaryId"))
            key = pid or f"bot:{p.get('TeamNum')}:{p.get('Shortcut')}:{p.get('Name')}"
            entry = m["players"].get(key)
            if entry is None:
                entry = m["players"][key] = {"id": pid, "name": p.get("Name", "?"), "team": p.get("TeamNum"),
                                             "is_me": bool(my_id and pid == my_id), "bot": pid is None}
                roster_changed = True
            entry.update({
                "team": p.get("TeamNum", entry["team"]),
                "score": p.get("Score"), "goals": p.get("Goals"), "assists": p.get("Assists"),
                "saves": p.get("Saves"), "shots": p.get("Shots"), "demos": p.get("Demos"),
                "boost": p.get("Boost"),
            })
            if entry["is_me"]:
                m["my_team"] = entry["team"]
        current = {normalize_primary_id(p.get("PrimaryId")) or
                   f"bot:{p.get('TeamNum')}:{p.get('Shortcut')}:{p.get('Name')}" for p in players}
        for key, entry in m["players"].items():
            entry["present"] = key in current

        teams = {t.get("TeamNum"): t for t in game.get("Teams") or []}
        m["score"] = [int(teams[i]["Score"]) if i in teams and teams[i].get("Score") is not None
                      else m["score"][i] for i in (0, 1)]
        for i, t in teams.items():
            if t.get("ColorPrimary"):
                m["team_colours"][i] = t["ColorPrimary"]
        m["time"] = game.get("TimeSeconds")
        m["overtime"] = bool(game.get("bOvertime"))
        m["arena"] = game.get("Arena") or m.get("arena")
        m["offline"] = m["offline"] and (not guid or not humans)
        if self.phase != "match":
            self.phase = "match"
        if roster_changed:
            self._on_roster_changed()
        if game.get("bHasWinner") is True:
            winner = next((t.get("TeamNum") for t in teams.values()
                           if t.get("Name") and t["Name"] == game.get("Winner")), None)
            if winner in (0, 1):
                self._finish(winner)
            else:
                self._finish_from_score()
        self._touch()

    def _start_match(self, guid: str) -> dict:
        now = time.time()
        pl = None
        if guid and self.queued and now - self.queued["at"] < QUEUE_WINDOW_SEC:
            pl = self.queued["playlist"]
            self.queued = None  # consommé : une partie privée suivante ne le réutilisera pas
        # Une valeur reçue après la prochaine partie ne peut plus corriger la précédente.
        self._pending_exact = [p for p in self._pending_exact if p["playlist"] != pl]
        before = self.mmr.get(pl, {}).get("mmr") if pl is not None else None
        ping = None
        if guid and self.last_ping and now - self.last_ping["at"] < QUEUE_WINDOW_SEC:
            ping, self.last_ping = self.last_ping, None  # mesuré à la recherche qui a mené ici
        self.match = {
            "guid": guid, "playlist": pl, "ranked": is_ranked(pl), "started_at": now, "players": {},
            "my_team": None, "team_colours": {}, "score": [0, 0], "overtime": False, "arena": None,
            "ended": False,
            "mmr_before": before, "offline": not guid, "encounters": {},
            "remote_retry_at": now + REMOTE_ROSTER_RETRY_SEC, "remote_retries": 0,
            "health": {"hitches": [], "disconnects": 0, "ping": ping},
        }
        self.phase = "match"
        return self.match

    def _on_roster_changed(self) -> None:
        m = self.match
        if not m or not self.account:
            return
        ids = [p["id"] for p in m["players"].values() if p["id"] and not p["is_me"]]
        m["encounters"] = self.store.encounters(self.account["id"], ids, exclude_match_guid=m["guid"] or None)
        if self.remote is not None and not m["offline"]:
            # Les adversaires passent avant notre propre profil dans le repli individuel.
            roster = sorted(m["players"].values(), key=lambda p: (
                p["team"] == m["my_team"], p["is_me"]))
            all_ids = [p["id"] for p in roster if p["id"] and p.get("present") is not False]
            # 3e source : un joueur déjà récupéré il y a peu ne coûte aucune requête.
            remembered = self.store.cached_player_mmr([i for i in all_ids if i != self.account["id"]],
                                                      PLAYER_MMR_MEMORY_SEC)
            for pid, pls in remembered.items():
                self.remote_mmr.setdefault(pid, pls)
            ask = [i for i in all_ids if i not in remembered]
            self.remote.self_id = self.account["id"]
            if ask:
                self.remote.request(ask, names={p["id"]: p["name"] for p in roster if p["id"]})

    def _finish(self, winner) -> None:
        m = self.match
        if not m or m.get("ended"):
            return
        result = None
        if winner in (0, 1) and m["score"][0] == m["score"][1]:
            # But en or en prolongation : MatchEnded peut arriver avant l'état avec le score final
            m["score"][winner] += 1
        if m["my_team"] is not None and winner in (0, 1):
            result = "W" if winner == m["my_team"] else "L"
        self._finalize(result)

    def _finish_from_score(self) -> None:
        m = self.match
        if m and not m.get("ended"):
            a, b = m["score"]
            self._finish((0 if a > b else 1) if a != b else None)

    def _on_destroyed(self, defer: bool = True) -> None:
        m = self.match
        if not m:
            if self.phase == "freeplay":
                self.phase = "idle"
                self._touch()
            return
        if not m.get("ended") and defer:
            # MatchDestroyed prouve une sortie, pas un forfait. Attendre la confirmation.
            m.setdefault("left_at", time.time())
            self.phase = "idle"
            self._touch()
            return
        if not m.get("ended"):
            self._finalize(None)
        self.match = None if self.phase != "postgame" else self.match
        if self.phase == "match":
            self.phase = "idle"
        self._touch()

    def _finalize(self, result: str | None) -> None:
        m = self.match
        now = time.time()
        m["ended"] = True
        m["result"] = result
        if m["guid"]:
            self._finished_guids.append(m["guid"])
            self._finished_guids = self._finished_guids[-100:]
        mine = m["my_team"]
        score_my = m["score"][mine] if mine in (0, 1) else None
        score_opp = m["score"][1 - mine] if mine in (0, 1) else None
        pl = m["playlist"]
        has_mmr = pl is not None and m["mmr_before"] is not None and result in ("W", "L", "A")
        est = None
        if has_mmr and self.account:
            typical = self.store.typical_delta(self.account["id"], pl)
            est = round(typical if result == "W" else -typical)

        match_id = None
        if self.account and result is not None and not m["offline"]:
            for p in m["players"].values():
                r = self.remote_mmr.get(p["id"] or "", {}).get(playlist_key(pl) or "", {})
                p["mmr"] = r.get("mmr")
            match_id = self.store.save_match({
                "guid": m["guid"] or None, "account_id": self.account["id"], "playlist": pl,
                "ranked": int(m["ranked"]), "started_at": m["started_at"], "ended_at": now, "my_team": mine,
                "score_my": score_my, "score_opp": score_opp, "overtime": int(m["overtime"]), "result": result,
                "mmr_before": m["mmr_before"],
                "mmr_after": (m["mmr_before"] + est) if est is not None else None,
                "mmr_exact": 0, "arena": m["arena"],
            }, list(m["players"].values()), m.get("goals", []))
            if has_mmr:
                self._pending_exact.append({"match_id": match_id, "playlist": pl, "ended_at": now})
                self._pending_exact = self._pending_exact[-5:]
                self._remote_self_at = now + REMOTE_SELF_DELAY_SEC
                self._remote_self_retried = False

        me = next((p for p in m["players"].values() if p["is_me"]), None)
        my_goals = [g["kmh"] for g in m.get("goals", []) if g["mine"] and g["kmh"] is not None]
        self.last_finished = {
            "match_id": match_id, "playlist": pl, "ranked": m["ranked"], "result": result,
            "me": {k: me.get(k) for k in MY_STATS} if me else None,
            "fastest_goal": max(my_goals) if my_goals else None,
            "goal_record": any(g["record"] for g in m.get("goals", [])),
            "score_my": score_my, "score_opp": score_opp, "overtime": m["overtime"],
            "mmr_before": m["mmr_before"], "estimate": est,
            "mmr_after": (m["mmr_before"] + est) if est is not None else None, "exact": False,
            "ended_at": now, "players": list(m["players"].values()), "my_team": mine,
            "health": m["health"],  # le même objet : une coupure lue en retard s'y ajoute encore
        }
        if self._ov_enabled("postgame"):
            self.phase = "postgame"
            self.postgame_until = now + float(self.cfg.get("postgame_seconds", 25))
        else:
            self.phase = "idle"
        self._touch(derived=True)

    # ----------------------------------------------------------------------- serveur externe --

    def on_remote_result(self, results: dict[str, dict], error: str | None) -> None:
        with self.lock:
            self.remote_error = error
            for pid, pls in results.items():
                self.remote_mmr[pid] = {k: v for k, v in pls.items()
                                        if isinstance(v.get("mmr"), (int, float))
                                        and math.isfinite(v["mmr"])}
            me = self.account["id"] if self.account else None
            # Mémorisés pour les prochaines parties (ton propre MMR vient du log, pas de cette mémoire)
            self.store.save_player_mmr({pid: self.remote_mmr[pid] for pid in results if pid != me})
            if me and me in results:
                self._apply_remote_self(self.remote_mmr[me])
            self._touch()

    def _apply_remote_self(self, pls: dict) -> None:
        now = time.time()
        modes = set(self.mmr)
        if "2v2" in pls:
            modes.add(11)  # le profil peut donner notre rang 2v2 avant toute recherche ranked
        if self.last_finished:
            modes.add(self.last_finished["playlist"])
        for pl in modes:
            if not is_ranked(pl):
                continue  # les endpoints serveur donnent du ranked, jamais le MMR casual
            cur = self.mmr.get(pl)
            key = playlist_key(pl)
            if key is None or key not in pls:
                continue
            val = float(pls[key]["mmr"])
            if not math.isfinite(val):
                continue
            lf = self.last_finished
            pending = lf and any(p["match_id"] == lf["match_id"] for p in self._pending_exact)
            active = self.match and not self.match.get("ended") and self.match["playlist"] == pl
            delta = val - lf["mmr_before"] if lf and lf["mmr_before"] is not None else None
            plausible = (delta is not None and 0.5 <= abs(delta) <= MAX_REMOTE_MATCH_DELTA
                         and ((lf["result"] == "W" and delta > 0) or (lf["result"] in ("L", "A") and delta < 0)))
            if pending and lf["playlist"] == pl and not lf["exact"] and not active \
                    and plausible and now - lf["ended_at"] < 60:
                lf["mmr_after"], lf["exact"] = val, True
                if lf["match_id"]:
                    self.store.set_match_mmr_after(lf["match_id"], val, True)
                self._pending_exact = [p for p in self._pending_exact if p["match_id"] != lf["match_id"]]
            if pending and lf["playlist"] == pl and not lf["exact"] and not plausible:
                if not self._remote_self_retried and not active and now - lf["ended_at"] < 60:
                    self._remote_self_retried = True
                    self._remote_self_at = now + REMOTE_SELF_RETRY_SEC
                continue
            if not active and (cur is None or cur.get("source") != "log" or now - cur.get("at", 0) > 60):
                self.mmr[pl] = {"mmr": val, "mu": None, "tier": None, "at": now, "source": "remote"}
                self.store.add_snapshot(self.account["id"], pl, val, None, None, "remote", now)
        self._derived = None

    # --------------------------------------------------------------------------- horloge / UI --

    def tick(self) -> None:
        """Appelé ~1×/s par l'interface : expirations et relances différées."""
        with self.lock:
            now = time.time()
            m = self.match
            if self.remote is not None and m and not m.get("ended") and not m["offline"] \
                    and "left_at" not in m and m["remote_retries"] < MAX_ROSTER_RETRIES \
                    and now >= m["remote_retry_at"]:
                missing = [p["id"] for p in m["players"].values()
                           if p["id"] and p.get("present") is not False and p["id"] not in self.remote_mmr]
                m["remote_retries"] += 1
                m["remote_retry_at"] = now + REMOTE_ROSTER_RETRY_SEC
                # Une clé refusée ou une limite serveur ne se résout pas en insistant.
                blocked = self.remote_error and any(f"HTTP {code}" in self.remote_error for code in (401, 403, 429))
                if missing and not blocked:
                    self.remote.request(missing)
            goal = self.match and self.match.get("last_goal")
            if goal and not goal.get("expired") and now - goal["at"] >= GOAL_SHOW_SEC:
                goal["expired"] = True
                self._touch()
            if self.match and not self.match.get("ended") and "left_at" in self.match \
                    and now - self.match["left_at"] >= LEAVE_GRACE_SEC:
                self._finalize(None)
            if self.phase == "postgame" and now >= self.postgame_until:
                self.phase = "idle"
                if self.match and self.match.get("ended"):
                    self.match = None
                self._touch()
            if self._remote_self_at and now >= self._remote_self_at:
                self._remote_self_at = 0.0
                if self.remote is not None and self.account:
                    self.remote.request([self.account["id"]], force=True,
                                        names={self.account["id"]: self.account["name"]})

    def set_flag(self, name: str, on: bool) -> None:
        with self.lock:
            if self.flags.get(name) != on:
                self.flags[name] = on
                self._touch()

    def set_players_key(self, down: bool) -> None:
        self.set_flag("players", down)

    def reset_session(self) -> None:
        """Nouvelle session de statistiques, sans modifier l'historique ni le match en cours."""
        with self.lock:
            self.session_start = time.time()
            self._session_history_since = self.session_start
            if self.phase == "postgame":
                self.phase = "idle"
            if self.match and self.match.get("ended"):
                self.match = None
            self._touch(derived=True)

    def session_summary(self) -> dict:
        with self.lock:
            pl = self._focus_playlist()
            return {**self._session_block(pl), "playlist": playlist_name(pl),
                    "streak": self._streak(pl), "connected": self.stats_connected,
                    "started_at": self.session_start}

    def _ov_enabled(self, name: str) -> bool:
        ov = self.cfg.get("overlays", {}).get(name, True)
        return bool(ov.get("enabled", True) if isinstance(ov, dict) else ov)

    def _binding_label(self, action: str) -> str:
        from .gamepad import binding_label  # import local : gamepad dépend de Windows
        b = self.cfg.get("bindings", {}).get(action) or {}
        parts = [b.get("key_label")] if b.get("key") else []
        if b.get("pad"):
            parts.append(binding_label(b["pad"]))
        return " / ".join(p for p in parts if p) or "—"

    # ------------------------------------------------------------------------------ affichage --

    def _rank(self, pl: int | None, mmr: float | None, tier: int | None = None) -> dict | None:
        if mmr is None or not is_ranked(pl):
            return None
        return self.ranks.info(playlist_key(pl), mmr, tier)

    def _derived_stats(self) -> dict:
        if self._derived is not None:
            return self._derived
        acc = self.account["id"] if self.account else None
        d = {"session": [], "streaks": {}}
        if acc:
            d["session"] = self.store.recent_matches(acc, since=self.session_start, limit=200,
                                                     include_casual=self._count_casual())
        self._derived = d
        return d

    def _streak(self, pl: int | None) -> dict:
        if not self.account:
            return {"type": None, "count": 0}
        cache = self._derived_stats()["streaks"]
        if pl not in cache:
            t, n = self.store.streak(self.account["id"], pl, include_casual=self._count_casual(),
                                     since=self.session_start)
            cache[pl] = {"type": t, "count": n}
        return cache[pl]

    def _focus_playlist(self) -> int | None:
        if self.match and self.match["playlist"] is not None:
            return self.match["playlist"]
        if self.last_finished and self.last_finished["playlist"] is not None:
            return self.last_finished["playlist"]
        if self.queued:
            return self.queued["playlist"]
        if 11 in self.mmr:
            return 11
        return max(self.mmr, key=lambda p: self.mmr[p].get("at", 0)) if self.mmr else None

    def _tilt(self, session: dict, streak: dict) -> dict | None:
        """Pause conseillée : assez de défaites d'affilée, ou une chute de MMR sur la session."""
        t = self.cfg.get("tilt") or {}
        if not t.get("enabled", True):
            return None
        losses, drop = int(t.get("losses", 3) or 0), int(t.get("mmr_drop", 40) or 0)
        if losses and streak.get("type") == "L" and streak.get("count", 0) >= losses:
            return {"reason": "streak", "losses": streak["count"], "mmr_delta": session.get("mmr_delta")}
        d = session.get("mmr_delta")
        if drop and d is not None and d <= -drop:
            return {"reason": "drop", "losses": None, "mmr_delta": d}
        return None

    @staticmethod
    def _lag(h: dict | None) -> dict | None:
        """Alerte de fin de partie : côté PC (figeages), réseau (ping) et coupures, seulement si anormal."""
        if not h:
            return None
        out = {}
        hitches = h["hitches"]
        if len(hitches) >= LAG_HITCHES or (hitches and max(hitches) >= LAG_WORST_SEC):
            out["pc"] = {"count": len(hitches), "worst_ms": round(max(hitches) * 1000)}
        p = h["ping"]
        if p and p["usual"] is not None and p["ms"] - p["usual"] >= max(PING_EXTRA_MS, p["usual"] / 2):
            out["net"] = {"region": p["region"], "ms": round(p["ms"]), "usual": round(p["usual"])}
        if h["disconnects"]:
            out["disconnects"] = h["disconnects"]
        return out or None

    def _session_block(self, pl: int | None) -> dict:
        matches = self._derived_stats()["session"]
        counted = [m for m in matches if m["result"] in ("W", "L", "A")]
        wins = sum(1 for m in counted if m["result"] == "W")
        losses = len(counted) - wins
        same = [m for m in counted if m["playlist"] == pl]
        delta = 0 if not same and self.mmr.get(pl) else None
        if same and self.mmr.get(pl):
            first_before = same[-1]["mmr_before"]
            if first_before is not None:
                delta = round(self.mmr[pl]["mmr"] - first_before)
        return {"wins": wins, "losses": losses, "mmr_delta": delta, "count": len(counted)}

    def view(self) -> dict:
        with self.lock:
            self.dirty = False
            now = time.time()
            pl = self._focus_playlist()
            cur = self.mmr.get(pl) if pl is not None else None
            my_mmr = cur["mmr"] if cur else None
            m = self.match
            session_block, streak = self._session_block(pl), self._streak(pl)

            base = {
                "account": self.account,
                "connected": self.stats_connected,
                "phase": self.phase,
                "playlist": {"id": pl, "name": playlist_name(pl), "ranked": is_ranked(pl)},
                "mmr": my_mmr,
                "mmr_source": cur["source"] if cur else None,
                "rank": self._rank(pl, my_mmr, cur.get("tier") if cur else None),
                "streak": streak,
                "session": session_block,
                "tilt": self._tilt(session_block, streak),
                "remote": {"enabled": bool(self.remote is not None and getattr(self.remote, "enabled", False)),
                           "error": self.remote_error},
                "hotkeys": {"players": self._binding_label("players"),
                            "session": self._binding_label("session"),
                            "toggle": self._binding_label("hide_all")},
                # Le style est commun à tous les overlays ; l'overlay le lit dans chaque entrée
                "layout": {k: {**{kk: v.get(kk) for kk in ("anchor", "x", "y", "scale", "opacity")},
                               "style": self.cfg.get("overlay_style", "compact")}
                           for k, v in self.cfg.get("overlays", {}).items() if isinstance(v, dict)},
            }

            in_match = self.phase == "match" and m is not None and not m.get("ended")
            players_on, session_on = self.flags["players"], self.flags["session"]
            visible = {
                "ingame": bool(in_match and self._ov_enabled("ingame")),
                "postgame": bool(self.phase == "postgame" and self.last_finished and self._ov_enabled("postgame")),
                "players": bool(players_on and m is not None and self._ov_enabled("players")),
                "session": bool(self._ov_enabled("session") and (
                    self.phase == "freeplay" or session_on or (players_on and m is None))),
            }

            ingame = None
            if m is not None:
                g = m.get("last_goal")
                goal = {k: g[k] for k in ("kmh", "mine", "record", "team", "scorer", "at")} \
                    if g and g["kmh"] is not None and now - g["at"] < GOAL_SHOW_SEC else None
                ingame = {"score": m["score"], "my_team": m["my_team"], "overtime": m["overtime"], "goal": goal,
                          "time": m.get("time"), "offline": m["offline"],
                          "playlist": {"id": m["playlist"], "name": playlist_name(m["playlist"]),
                                       "ranked": m["ranked"]}}

            postgame = None
            lf = self.last_finished
            if lf and lf["ended_at"] >= self.session_start:
                after = lf["mmr_after"]
                postgame = {
                    "result": lf["result"], "score_my": lf["score_my"], "score_opp": lf["score_opp"],
                    "overtime": lf["overtime"], "playlist": {"id": lf["playlist"], "name": playlist_name(lf["playlist"]),
                                                             "ranked": lf["ranked"]},
                    "mmr_before": lf["mmr_before"], "mmr_after": after, "exact": lf["exact"],
                    "delta": round(after - lf["mmr_before"]) if after is not None and lf["mmr_before"] is not None else None,
                    "rank_before": self._rank(lf["playlist"], lf["mmr_before"]),
                    "rank_after": self._rank(lf["playlist"], after),
                    "me": lf.get("me"), "fastest_goal": lf.get("fastest_goal"),
                    "goal_record": lf.get("goal_record", False),
                    "lag": self._lag(lf.get("health")),
                    "seconds_left": max(0, round(self.postgame_until - now)),
                }

            players = None
            src = m if m is not None else None
            if src is not None:
                rows = []
                for p in src["players"].values():
                    if p.get("present") is False and not src.get("ended"):
                        continue
                    r = self.remote_mmr.get(p["id"] or "", {})
                    # Le tableau compare tous les joueurs sur le même mode classé.
                    rank_pl = 11
                    key = playlist_key(rank_pl)
                    entry = r.get(key) if key and is_ranked(rank_pl) else None
                    pmmr = entry["mmr"] if entry else None
                    my_doubles_mmr = self.mmr.get(11, {}).get("mmr")
                    if p["is_me"] and my_doubles_mmr is not None:
                        if pmmr is None or abs(pmmr - my_doubles_mmr) >= 0.5:
                            entry = None
                        pmmr = my_doubles_mmr
                    if entry and entry.get("tier") and is_ranked(rank_pl):
                        prank = self.ranks.info_exact(key, pmmr, entry.get("tier"), entry.get("division"))
                    else:
                        prank = self._rank(rank_pl, pmmr)
                    enc = src["encounters"].get(p["id"] or "")
                    rows.append({
                        "name": p["name"], "team": p["team"], "is_me": p["is_me"], "bot": p["bot"],
                        "mate": src["my_team"] is not None and p["team"] == src["my_team"],
                        "platform": (p["id"] or "bot:").split(":")[0],
                        "score": p.get("score"), "goals": p.get("goals"),
                        "mmr": pmmr, "rank": prank, "rank_mode": "2v2" if not p["bot"] else None,
                        "other_modes": {k: round(v["mmr"]) for k, v in r.items() if k != key},
                        "encounters": enc,
                    })
                rows.sort(key=lambda x: (x["team"] if x["team"] is not None else 9, -(x["score"] or 0)))
                players = {"rows": rows, "my_team": src["my_team"],
                           "playlist": {"id": src["playlist"], "name": playlist_name(src["playlist"])}}

            session = None
            if self.account:
                hist = self.store.mmr_history(self.account["id"], pl, since=self._session_history_since) \
                    if pl is not None else []
                recent = self._derived_stats()["session"][:8]
                session = {
                    "history": [round(h["mmr"]) for h in hist][-40:],
                    "matches": [{
                        "result": x["result"], "score_my": x["score_my"], "score_opp": x["score_opp"],
                        "playlist": playlist_name(x["playlist"]),
                        "delta": round(x["mmr_after"] - x["mmr_before"])
                        if x["mmr_after"] is not None and x["mmr_before"] is not None else None,
                        "exact": bool(x["mmr_exact"]), "at": x["ended_at"],
                    } for x in recent],
                }

            return {**base, "visible": visible, "ingame": ingame, "postgame": postgame,
                    "players": players, "session_view": session}
