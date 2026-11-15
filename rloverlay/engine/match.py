"""Le match en cours, vu par l'API de stats : joueurs, score, buts, touches, fin de partie et enregistrement."""

from __future__ import annotations

import time

from ..launchlog import normalize_primary_id
from ..ranks import is_ranked, playlist_key
from ..sysprobe import summarize
from .common import (
    QUEUE_WINDOW_SEC, REMOTE_SELF_DELAY_SEC, REMOTE_ROSTER_RETRY_SEC, PLAYER_MMR_MEMORY_SEC, MY_STATS, hit_kmh,
    goal_kmh, music_totals,
)


class MatchEvents:
    """Partie d'Engine qui suit le match ; l'état partagé est créé par core.Engine."""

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
            elif name == "BallHit":
                if self.match and not self.match.get("replay"):
                    self._on_ball_hit(data)
            elif name == "StatfeedEvent":
                if self.match and data.get("EventName") == "Demolish":
                    victim = self._player_ref(data.get("SecondaryTarget"))
                    if victim is not None:
                        victim["demoed"] = (victim.get("demoed") or 0) + 1
            elif name == "GoalReplayStart":
                if self.match:
                    self.match["replay"] = True
            elif name in ("GoalReplayEnd", "CountdownBegin"):
                if self.match:
                    self.match["replay"] = False

    def on_hitch(self, sec: float) -> None:
        """Le flux de l'API s'est interrompu en pleine partie : le jeu a figé (voir statsapi.GapMeter)."""
        with self.lock:
            m = self.match
            if self.phase == "match" and m and not m.get("ended") and "left_at" not in m:
                m["health"]["hitches"].append({"at": time.time(), "sec": sec})

    def in_match(self) -> bool:
        """Une partie est en cours (pour les relevés qui ne tournent que pendant le jeu)."""
        with self.lock:
            m = self.match
            return self.phase == "match" and m is not None and not m.get("ended") and "left_at" not in m

    def on_music(self, sample: dict) -> None:
        """Relevé de music.MusicWatcher : {"playing", "artist", "title", "source", "at"}."""
        with self.lock:
            m = self.match
            if self.phase == "match" and m and not m.get("ended") and "left_at" not in m:
                m.setdefault("music", []).append(sample)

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

    def _player_ref(self, ref) -> dict | None:
        """Joueur du match désigné par un événement (nom, équipe, raccourci spectateur : pas d'identifiant)."""
        if not isinstance(ref, dict) or not self.match:
            return None
        for p in self.match["players"].values():
            same_shortcut = p.get("shortcut") is None or ref.get("Shortcut") is None or p["shortcut"] == ref["Shortcut"]
            if p["name"] == ref.get("Name") and p["team"] == ref.get("TeamNum") and same_shortcut:
                return p
        return None

    def _on_ball_hit(self, data: dict) -> None:
        """Frappe la plus forte de chaque joueur : vitesse de la balle juste après sa touche. Une touche
        partagée (50/50) n'est attribuée à personne."""
        hitters = data.get("Players") or []
        kmh = hit_kmh((data.get("Ball") or {}).get("PostHitSpeed"))
        if len(hitters) != 1 or kmh is None:
            return
        p = self._player_ref(hitters[0])
        if p is not None and (p.get("hit_max") is None or kmh > p["hit_max"]):
            p["hit_max"] = kmh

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
                        and (not self.account
                             or normalize_primary_id(players[0].get("PrimaryId")) == self.account["id"]))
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
                "touches": p.get("Touches", entry.get("touches")), "shortcut": p.get("Shortcut"),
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
        if isinstance(game.get("bReplay"), bool):
            m["replay"] = game["bReplay"]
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
        party = None
        if guid and self.party and now - self.party["at"] < QUEUE_WINDOW_SEC:
            party, self.party = self.party["size"], None  # seul ou en groupe à la recherche qui a mené ici
        self.match = {
            "guid": guid, "playlist": pl, "ranked": is_ranked(pl), "started_at": now, "players": {},
            "my_team": None, "team_colours": {}, "score": [0, 0], "overtime": False, "arena": None,
            "ended": False,
            "mmr_before": before, "offline": not guid, "encounters": {},
            "remote_retry_at": now + REMOTE_ROSTER_RETRY_SEC, "remote_retries": 0,
            "health": {"hitches": [], "disconnects": 0, "ping": ping}, "party_size": party,
        }
        self.phase = "match"
        if self.probe is not None:
            self.probe.begin()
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
                "mmr_exact": 0, "arena": m["arena"], "party_size": m["party_size"],
            }, list(m["players"].values()), m.get("goals", []), music_totals(m.get("music", [])))
            if has_mmr:
                self._pending_exact.append({"match_id": match_id, "playlist": pl, "ended_at": now})
                self._pending_exact = self._pending_exact[-5:]
                self._remote_self_at = now + REMOTE_SELF_DELAY_SEC
                self._remote_self_retried = False

        # Bilan pour le rapport de lag, gardé même pour une partie coupée ou hors ligne
        h = m["health"]
        capture = self.probe.end() if self.probe is not None else None
        health = {**summarize(capture, h["hitches"], m["started_at"]),
                  "disconnects": h["disconnects"],
                  "mm_ping": {k: h["ping"][k] for k in ("region", "ms", "usual")} if h["ping"] else None}
        health_id = self.store.add_match_health({
            "match_id": match_id, "started_at": m["started_at"], "ended_at": now, "playlist": pl, "result": result,
            "offline": int(m["offline"]), "data": health})
        if capture or h["hitches"]:
            # Tout ce qui a été mesuré, seconde par seconde, gardé pour diagnostiquer le lag plus tard
            self.store.add_match_samples(health_id, {**(capture or {}), "hitches": h["hitches"]})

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
            "health": health, "health_id": health_id,  # une coupure lue en retard s'y ajoute encore
        }
        if self._ov_enabled("postgame"):
            self.phase = "postgame"
            self.postgame_until = now + float(self.cfg.get("postgame_seconds", 25))
        else:
            self.phase = "idle"
        self._touch(derived=True)
