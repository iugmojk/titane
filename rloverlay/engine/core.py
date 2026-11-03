"""Le cerveau : combine l'API de stats, le log, l'historique et le serveur MMR, et produit
l'état affiché par chaque overlay (en jeu, fin de partie, joueurs, session).

Ici : l'état partagé, le log du jeu, le serveur MMR externe, l'horloge et la session ;
le match en cours dans match.py, l'affichage dans view.py."""

from __future__ import annotations

import math
import threading
import time
from typing import Callable

from ..launchlog import LogEvent
from ..ranks import RankTable, is_ranked, mu_to_mmr, playlist_key, playlist_name
from ..store import Store
from .match import MatchEvents
from .view import EngineView
from .common import (
    QUEUE_WINDOW_SEC, REMOTE_SELF_RETRY_SEC, OWN_REFRESH_MIN_SEC, LEAVE_GRACE_SEC, MAX_REMOTE_MATCH_DELTA,
    REMOTE_ROSTER_RETRY_SEC, MAX_ROSTER_RETRIES, GOAL_SHOW_SEC, PING_SAMPLES, DISCONNECT_LATE_SEC,
)


class Engine(MatchEvents, EngineView):
    def __init__(self, store: Store, ranks: RankTable, cfg: dict, remote=None,
                 on_dirty: Callable[[], None] | None = None, probe=None):
        self.store = store
        self.ranks = ranks
        self.cfg = cfg
        self.remote = remote
        self.probe = probe  # sysprobe.Probe : mesures du PC et du réseau pendant les parties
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
        # Dernière recherche, seul ou en groupe : {"size", "at"} ; size = 1 seul, n en groupe de n,
        # 0 en groupe de taille inconnue (recherche lancée par un coéquipier), None si le log ne le dit pas
        self.party: dict | None = None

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
                self.party = {"size": 0, "at": time.time()}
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
        self.party = {"size": d.get("party_size"), "at": at}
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
        elif lf and lf.get("health_id") and time.time() - lf["ended_at"] < DISCONNECT_LATE_SEC:
            lf["health"]["disconnects"] += 1
            self.store.set_match_health(lf["health_id"], lf["health"])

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

    def session_scope(self) -> tuple[dict | None, float, int | None, bool]:
        """Pour la carte de session : compte, début de la session, mode suivi, casual comptées ou non."""
        with self.lock:
            return self.account, self.session_start, self._focus_playlist(), self._count_casual()
