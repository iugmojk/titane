"""Historique local (SQLite) : comptes, parties, joueurs croisés, évolution du MMR."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id          TEXT PRIMARY KEY,       -- 'epic:…' / 'steam:…'
    name        TEXT NOT NULL,
    last_seen   REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS matches (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guid        TEXT,
    account_id  TEXT NOT NULL,
    playlist    INTEGER,
    ranked      INTEGER NOT NULL DEFAULT 0,
    started_at  REAL NOT NULL,
    ended_at    REAL,
    my_team     INTEGER,
    score_my    INTEGER,
    score_opp   INTEGER,
    overtime    INTEGER NOT NULL DEFAULT 0,
    result      TEXT,                   -- 'W' | 'L' | 'A' (abandon / partie quittée)
    mmr_before  REAL,
    mmr_after   REAL,
    mmr_exact   INTEGER NOT NULL DEFAULT 0,
    arena       TEXT
);
CREATE INDEX IF NOT EXISTS idx_matches_account ON matches(account_id, ended_at);
CREATE TABLE IF NOT EXISTS match_players (
    match_id    INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    player_id   TEXT,                   -- NULL pour les bots
    name        TEXT NOT NULL,
    team        INTEGER,
    is_me       INTEGER NOT NULL DEFAULT 0,
    score       INTEGER, goals INTEGER, assists INTEGER, saves INTEGER, shots INTEGER, demos INTEGER,
    mmr         REAL
);
CREATE INDEX IF NOT EXISTS idx_mp_player ON match_players(player_id);
CREATE TABLE IF NOT EXISTS mmr_snapshots (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id  TEXT NOT NULL,
    playlist    INTEGER NOT NULL,
    mmr         REAL NOT NULL,
    mu          REAL,
    tier        INTEGER,
    source      TEXT NOT NULL,          -- 'log' | 'remote'
    at          REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snap ON mmr_snapshots(account_id, playlist, at);
"""


class Store:
    def __init__(self, path: Path | str):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.executescript(SCHEMA)
        self.lock = threading.RLock()

    def close(self) -> None:
        with self.lock:
            self.db.close()

    # --- comptes -----------------------------------------------------------------------------

    def upsert_account(self, acc_id: str, name: str) -> None:
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO accounts(id, name, last_seen) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET name = excluded.name, last_seen = excluded.last_seen",
                (acc_id, name, time.time()),
            )

    # --- MMR ---------------------------------------------------------------------------------

    def last_snapshot(self, acc_id: str, playlist: int) -> sqlite3.Row | None:
        with self.lock:
            return self.db.execute(
                "SELECT * FROM mmr_snapshots WHERE account_id = ? AND playlist = ? ORDER BY at DESC, id DESC LIMIT 1",
                (acc_id, playlist),
            ).fetchone()

    def add_snapshot(self, acc_id: str, playlist: int, mmr: float, mu: float | None, tier: int | None,
                     source: str, at: float) -> bool:
        """Ajoute un point de MMR s'il diffère du précédent. Renvoie True si ajouté."""
        with self.lock:
            last = self.last_snapshot(acc_id, playlist)
            if last is not None and abs(last["mmr"] - mmr) < 0.5:
                return False
            if last is not None and at < last["at"]:
                return False  # relecture d'un vieux log : déjà connu
            with self.db:
                self.db.execute(
                    "INSERT INTO mmr_snapshots(account_id, playlist, mmr, mu, tier, source, at) VALUES (?,?,?,?,?,?,?)",
                    (acc_id, playlist, mmr, mu, tier, source, at),
                )
            return True

    def mmr_history(self, acc_id: str, playlist: int, since: float = 0, limit: int = 200) -> list[dict]:
        with self.lock:
            rows = self.db.execute(
                "SELECT mmr, at FROM mmr_snapshots WHERE account_id = ? AND playlist = ? AND at >= ? "
                "ORDER BY at DESC, id DESC LIMIT ?",
                (acc_id, playlist, since, limit),
            ).fetchall()
        return [{"mmr": r["mmr"], "at": r["at"]} for r in reversed(rows)]

    def latest_mmr_by_playlist(self, acc_id: str) -> dict[int, float]:
        with self.lock:
            rows = self.db.execute(
                "SELECT playlist, mmr FROM mmr_snapshots s WHERE account_id = ? AND id = ("
                " SELECT id FROM mmr_snapshots WHERE account_id = s.account_id AND playlist = s.playlist"
                " ORDER BY at DESC, id DESC LIMIT 1)",
                (acc_id,),
            ).fetchall()
        return {r["playlist"]: r["mmr"] for r in rows}

    def typical_delta(self, acc_id: str, playlist: int, default: float = 9.0) -> float:
        """Variation moyenne de MMR par partie sur ce mode (pour estimer avant la vraie valeur)."""
        with self.lock:
            rows = self.db.execute(
                "SELECT ABS(mmr_after - mmr_before) AS d FROM matches WHERE account_id = ? AND playlist = ? "
                "AND mmr_exact = 1 AND mmr_before IS NOT NULL AND result IN ('W','L') "
                "ORDER BY ended_at DESC LIMIT 15",
                (acc_id, playlist),
            ).fetchall()
        ds = [r["d"] for r in rows if r["d"] is not None and 0 < r["d"] < 40]
        return sum(ds) / len(ds) if ds else default

    # --- parties -----------------------------------------------------------------------------

    def save_match(self, m: dict, players: list[dict]) -> int:
        with self.lock, self.db:
            cur = self.db.execute(
                "INSERT INTO matches(guid, account_id, playlist, ranked, started_at, ended_at, my_team, score_my,"
                " score_opp, overtime, result, mmr_before, mmr_after, mmr_exact, arena)"
                " VALUES (:guid, :account_id, :playlist, :ranked, :started_at, :ended_at, :my_team, :score_my,"
                " :score_opp, :overtime, :result, :mmr_before, :mmr_after, :mmr_exact, :arena)",
                m,
            )
            mid = cur.lastrowid
            self.db.executemany(
                "INSERT INTO match_players(match_id, player_id, name, team, is_me, score, goals, assists, saves,"
                " shots, demos, mmr) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                [
                    (mid, p.get("id"), p["name"], p.get("team"), int(p.get("is_me", False)), p.get("score"),
                     p.get("goals"), p.get("assists"), p.get("saves"), p.get("shots"), p.get("demos"), p.get("mmr"))
                    for p in players
                ],
            )
            return int(mid)

    def set_match_mmr_after(self, match_id: int, mmr_after: float, exact: bool) -> None:
        with self.lock, self.db:
            self.db.execute(
                "UPDATE matches SET mmr_after = ?, mmr_exact = ? WHERE id = ?", (mmr_after, int(exact), match_id)
            )

    def recent_matches(self, acc_id: str, since: float = 0, limit: int = 30,
                       include_casual: bool = True) -> list[dict]:
        q = "SELECT * FROM matches WHERE account_id = ? AND ended_at >= ?"
        if not include_casual:
            q += " AND ranked = 1"
        q += " ORDER BY ended_at DESC LIMIT ?"
        with self.lock:
            rows = self.db.execute(q, (acc_id, since, limit)).fetchall()
        return [dict(r) for r in rows]

    def streak(self, acc_id: str, playlist: int | None = None, include_casual: bool = True,
               since: float = 0) -> tuple[str | None, int]:
        """Série en cours : ('W', 4) = 4 victoires d'affilée. Les abandons comptent comme défaites."""
        q = "SELECT result FROM matches WHERE account_id = ? AND result IS NOT NULL AND ended_at >= ?"
        args: list = [acc_id, since]
        if playlist is not None:
            q += " AND playlist = ?"
            args.append(playlist)
        if not include_casual:
            q += " AND ranked = 1"
        q += " ORDER BY ended_at DESC LIMIT 100"
        with self.lock:
            results = ["L" if r["result"] == "A" else r["result"] for r in self.db.execute(q, args)]
        if not results:
            return None, 0
        first = results[0]
        n = 0
        for r in results:
            if r != first:
                break
            n += 1
        return first, n

    def encounters(self, my_id: str, player_ids: list[str], exclude_match_guid: str | None = None) -> dict[str, dict]:
        """Pour chaque joueur : combien de fois croisé, avec / contre toi, et ton bilan."""
        ids = [p for p in player_ids if p]
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        q = (
            "SELECT mp.player_id AS pid, mp.name AS name, (mp.team = m.my_team) AS mate, m.result AS result,"
            " m.ended_at AS at FROM match_players mp JOIN matches m ON m.id = mp.match_id"
            f" WHERE m.account_id = ? AND mp.is_me = 0 AND mp.player_id IN ({marks})"
        )
        args: list = [my_id, *ids]
        if exclude_match_guid:
            q += " AND (m.guid IS NULL OR m.guid != ?)"
            args.append(exclude_match_guid)
        out: dict[str, dict] = {}
        with self.lock:
            for r in self.db.execute(q, args):
                e = out.setdefault(r["pid"], {"count": 0, "with": 0, "with_wins": 0, "against": 0,
                                              "against_wins": 0, "last_seen": 0, "names": []})
                e["count"] += 1
                won = r["result"] == "W"
                if r["mate"]:
                    e["with"] += 1
                    e["with_wins"] += won
                else:
                    e["against"] += 1
                    e["against_wins"] += won
                e["last_seen"] = max(e["last_seen"], r["at"] or 0)
                if r["name"] not in e["names"]:
                    e["names"].append(r["name"])
        return out
