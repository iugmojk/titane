"""Ce que montre chaque overlay : état calculé par Engine.view() à partir du match, du MMR et de l'historique."""

from __future__ import annotations

import time

from ..ranks import is_ranked, playlist_key, playlist_name
from .common import GOAL_SHOW_SEC


class EngineView:
    """Partie d'Engine qui produit l'affichage ; l'état partagé est créé par core.Engine."""

    def _ov_enabled(self, name: str) -> bool:
        ov = self.cfg.get("overlays", {}).get(name, True)
        return bool(ov.get("enabled", True) if isinstance(ov, dict) else ov)

    def _binding_label(self, action: str) -> str:
        from ..gamepad import binding_label  # import local : gamepad dépend de Windows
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
        t = self.cfg.get("tilt")
        if not isinstance(t, dict):
            t = {}
        if not t.get("enabled", True):
            return None
        try:
            losses, drop = int(t.get("losses", 3) or 0), int(t.get("mmr_drop", 40) or 0)
        except (TypeError, ValueError, OverflowError):  # config.json modifié à la main : valeurs par défaut
            losses, drop = 3, 40
        if losses and streak.get("type") == "L" and streak.get("count", 0) >= losses:
            return {"reason": "streak", "losses": streak["count"], "mmr_delta": session.get("mmr_delta")}
        d = session.get("mmr_delta")
        if drop and d is not None and d <= -drop:
            return {"reason": "drop", "losses": None, "mmr_delta": d}
        return None

    def _goal(self, session: dict) -> dict | None:
        """Objectif de la session (Paramètres → Avancé) : progression et atteinte."""
        g = self.cfg.get("session_goal")
        if not isinstance(g, dict):
            return None
        try:
            target = int(g.get("target") or 0)
        except (TypeError, ValueError, OverflowError):  # config.json modifié à la main : objectif ignoré
            return None
        if not g.get("enabled") or target <= 0:
            return None
        kind = "wins" if g.get("kind") == "wins" else "mmr"
        value = (session.get("wins") or 0) if kind == "wins" else session.get("mmr_delta")
        return {"kind": kind, "target": target, "value": value, "done": value is not None and value >= target}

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
                "goal": self._goal(session_block),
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
                    "overtime": lf["overtime"],
                    "playlist": {"id": lf["playlist"], "name": playlist_name(lf["playlist"]),
                                 "ranked": lf["ranked"]},
                    "mmr_before": lf["mmr_before"], "mmr_after": after, "exact": lf["exact"],
                    "delta": (round(after - lf["mmr_before"])
                              if after is not None and lf["mmr_before"] is not None else None),
                    "rank_before": self._rank(lf["playlist"], lf["mmr_before"]),
                    "rank_after": self._rank(lf["playlist"], after),
                    "me": lf.get("me"), "fastest_goal": lf.get("fastest_goal"),
                    "goal_record": lf.get("goal_record", False),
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
