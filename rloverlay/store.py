"""Historique local (SQLite) : comptes, parties, joueurs croisés, évolution du MMR."""

from __future__ import annotations

import json
import sqlite3
import statistics
import threading
import time
import zlib
from pathlib import Path

from .applog import log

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
    arena       TEXT,
    party_size  INTEGER                 -- 1 seul, n en groupe de n, 0 en groupe (taille inconnue), NULL inconnu
);
CREATE INDEX IF NOT EXISTS idx_matches_account ON matches(account_id, ended_at);
CREATE TABLE IF NOT EXISTS match_players (
    match_id    INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    player_id   TEXT,                   -- NULL pour les bots
    name        TEXT NOT NULL,
    team        INTEGER,
    is_me       INTEGER NOT NULL DEFAULT 0,
    score       INTEGER, goals INTEGER, assists INTEGER, saves INTEGER, shots INTEGER, demos INTEGER,
    mmr         REAL,
    touches     INTEGER,                -- touches de balle
    demoed      INTEGER,                -- démolitions subies
    hit_max     REAL                    -- frappe la plus forte : vitesse de la balle après la touche (km/h)
);
CREATE INDEX IF NOT EXISTS idx_mp_player ON match_players(player_id);
CREATE TABLE IF NOT EXISTS match_goals (
    match_id    INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    team        INTEGER,
    mine        INTEGER NOT NULL DEFAULT 0,  -- but marqué par toi
    speed_kmh   REAL,                   -- vitesse de la balle sur la ligne de but
    at          REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_goals_match ON match_goals(match_id);
CREATE TABLE IF NOT EXISTS mmr_snapshots (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id  TEXT NOT NULL,
    playlist    INTEGER NOT NULL,
    mmr         REAL NOT NULL,
    mu          REAL,
    tier        INTEGER,
    source      TEXT NOT NULL,          -- 'log' | 'remote' | 'manuel' (saisi à la main, approximatif)
    at          REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snap ON mmr_snapshots(account_id, playlist, at);
CREATE TABLE IF NOT EXISTS player_mmr_cache (
    player_id   TEXT NOT NULL,          -- 'epic:…' / 'steam:…'
    playlist    TEXT NOT NULL,          -- '2v2', '1v1'…
    mmr         REAL NOT NULL,
    tier        TEXT,                   -- nom renvoyé par la source (« Champion I »)
    division    TEXT,
    at          REAL NOT NULL,
    PRIMARY KEY (player_id, playlist)
);
CREATE TABLE IF NOT EXISTS region_pings (
    region      TEXT NOT NULL,          -- serveur de matchmaking le plus proche ('EU', 'USE'…)
    ms          REAL NOT NULL,
    at          REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS match_health (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id    INTEGER REFERENCES matches(id) ON DELETE SET NULL,  -- NULL : partie non gardée (coupure, hors ligne…)
    started_at  REAL NOT NULL,
    ended_at    REAL NOT NULL,
    playlist    INTEGER,
    result      TEXT,
    offline     INTEGER NOT NULL DEFAULT 0,
    data        TEXT NOT NULL           -- JSON : figeages, coupures, ping, charge du PC et du réseau (sysprobe)
);
CREATE INDEX IF NOT EXISTS idx_health_started ON match_health(started_at);
CREATE TABLE IF NOT EXISTS match_samples (
    health_id   INTEGER PRIMARY KEY REFERENCES match_health(id) ON DELETE CASCADE,
    data        BLOB NOT NULL           -- JSON compressé (zlib) : mesures de chaque seconde, figeages bruts, carte réseau
);
CREATE TABLE IF NOT EXISTS match_music (
    match_id    INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    artist      TEXT,                   -- artiste et titre vides : pas de musique (pause, rien de lancé)
    title       TEXT,
    source      TEXT,                   -- application : spotify, applemusic…
    seconds     INTEGER NOT NULL        -- temps d'écoute pendant la partie
);
CREATE INDEX IF NOT EXISTS idx_music_match ON match_music(match_id);
CREATE TABLE IF NOT EXISTS replays (
    name        TEXT PRIMARY KEY,       -- nom du fichier .replay
    mtime       REAL NOT NULL,
    size        INTEGER NOT NULL,
    start       REAL,                   -- début de la partie d'après le replay ; NULL : illisible ou trop ancien
    score0      INTEGER,
    score1      INTEGER,
    match_id    INTEGER REFERENCES matches(id) ON DELETE SET NULL,  -- NULL : pas (encore) rattaché à une partie
    data        TEXT                    -- JSON {id du joueur: stats de replays.compact} ; NULL : illisible
);
CREATE INDEX IF NOT EXISTS idx_replays_match ON replays(match_id);
CREATE TABLE IF NOT EXISTS machine_snapshots (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    at          REAL NOT NULL,
    data        TEXT NOT NULL           -- JSON : config du PC et du jeu (sysprobe.machine_info), une ligne par changement
);
"""
# Valeurs de machine_info qui bougent d'une mesure à l'autre sans que la config change
VOLATILE_MACHINE_KEYS = {"network": ("signal", "link_mbps")}


def _v1_added_columns(db: sqlite3.Connection) -> None:
    """Colonnes ajoutées avant la numérotation du schéma : une base plus ancienne les reçoit vides
    (NULL = non mesuré). Vérifiées une à une, car une base en version 0 peut déjà en avoir une partie."""
    added = {"match_players": [("touches", "INTEGER"), ("demoed", "INTEGER"), ("hit_max", "REAL")],
             "matches": [("party_size", "INTEGER")]}
    for table, cols in added.items():
        have = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
        for name, decl in cols:
            if name not in have:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


# Étapes de migration, numérotées (PRAGMA user_version). SCHEMA crée toujours la dernière forme des tables ;
# une étape amène une base existante de la version précédente à la suivante. Pour changer le schéma :
# modifier SCHEMA, ajouter l'étape suivante ici, et un test dans tests/test_schema.py.
MIGRATIONS = [_v1_added_columns]
SCHEMA_VERSION = len(MIGRATIONS)


class Store:
    def __init__(self, path: Path | str, readonly: bool = False):
        """readonly : lecture seule, pour lire la base pendant que l'app tourne (rapport en ligne de commande)."""
        if readonly:
            self.db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
        else:
            self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        if not readonly:
            self.db.execute("PRAGMA foreign_keys = ON")
            self.db.execute("PRAGMA journal_mode = WAL")
            self.db.executescript(SCHEMA)
            self._migrate()
        self.lock = threading.RLock()

    def _migrate(self) -> None:
        """Applique les étapes manquantes, chacune dans sa transaction. Une base d'une version plus récente
        de l'app (retour en arrière) est laissée telle quelle."""
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            log.warning("Historique en version %s, plus récente que cette app (%s) : non migré",
                        version, SCHEMA_VERSION)
            return
        for v in range(version + 1, SCHEMA_VERSION + 1):
            try:
                self.db.execute("BEGIN")
                MIGRATIONS[v - 1](self.db)
                self.db.execute(f"PRAGMA user_version = {v}")
                self.db.execute("COMMIT")
            except BaseException:
                if self.db.in_transaction:  # sinon ROLLBACK lèverait à son tour et masquerait l'erreur
                    self.db.execute("ROLLBACK")
                raise
            log.info("Historique migré en version %s", v)

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def backup(self, dest: Path | str) -> None:
        """Copie cohérente de toute la base (API de sauvegarde de SQLite), même pendant que l'app écrit.
        La copie est en un seul fichier (journal classique) : elle se déplace et se vérifie telle quelle."""
        target = sqlite3.connect(str(dest))
        try:
            with self.lock:
                self.db.backup(target)
            target.execute("PRAGMA journal_mode = DELETE")  # un seul fichier, sans -wal ni -shm à côté
        finally:
            target.close()

    # --- mémoire des MMR des autres joueurs (évite de redemander un joueur déjà vu) ---------

    def save_player_mmr(self, results: dict[str, dict], at: float | None = None) -> None:
        at = time.time() if at is None else at
        rows = [(pid, pl, float(e["mmr"]), e.get("tier"), e.get("division"), at)
                for pid, pls in results.items() if pid
                for pl, e in (pls or {}).items() if isinstance(e, dict) and e.get("mmr") is not None]
        if not rows:
            return
        with self.lock, self.db:
            self.db.executemany(
                "INSERT INTO player_mmr_cache(player_id, playlist, mmr, tier, division, at) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(player_id, playlist) DO UPDATE SET mmr = excluded.mmr, tier = excluded.tier, "
                "division = excluded.division, at = excluded.at", rows)

    def cached_player_mmr(self, player_ids: list[str], max_age_sec: float) -> dict[str, dict]:
        """{id: {'2v2': {'mmr', 'tier', 'division', 'at'}}} pour les joueurs vus il y a moins de max_age_sec."""
        ids = [p for p in dict.fromkeys(player_ids) if p]
        if not ids:
            return {}
        rows = []
        with self.lock:
            for i in range(0, len(ids), 500):  # SQLite limite le nombre de paramètres par requête
                chunk = ids[i:i + 500]
                rows += self.db.execute(
                    f"SELECT * FROM player_mmr_cache WHERE player_id IN ({','.join('?' * len(chunk))}) AND at >= ?",
                    (*chunk, time.time() - max_age_sec)).fetchall()
        out: dict[str, dict] = {}
        for r in rows:
            entry = {"mmr": r["mmr"], "at": r["at"]}
            if r["tier"]:
                entry["tier"] = r["tier"]
            if r["division"]:
                entry["division"] = r["division"]
            out.setdefault(r["player_id"], {})[r["playlist"]] = entry
        return out

    # --- comptes -----------------------------------------------------------------------------

    def upsert_account(self, acc_id: str, name: str) -> None:
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO accounts(id, name, last_seen) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET name = excluded.name, last_seen = excluded.last_seen",
                (acc_id, name, time.time()),
            )

    def last_account(self) -> dict | None:
        with self.lock:
            r = self.db.execute("SELECT id, name FROM accounts ORDER BY last_seen DESC LIMIT 1").fetchone()
        return {"id": r["id"], "name": r["name"]} if r else None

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

    def save_match(self, m: dict, players: list[dict], goals: list[dict] = (), music: list[dict] = ()) -> int:
        with self.lock, self.db:
            cur = self.db.execute(
                "INSERT INTO matches(guid, account_id, playlist, ranked, started_at, ended_at, my_team, score_my,"
                " score_opp, overtime, result, mmr_before, mmr_after, mmr_exact, arena, party_size)"
                " VALUES (:guid, :account_id, :playlist, :ranked, :started_at, :ended_at, :my_team, :score_my,"
                " :score_opp, :overtime, :result, :mmr_before, :mmr_after, :mmr_exact, :arena, :party_size)",
                {"party_size": None, **m},
            )
            mid = cur.lastrowid
            self.db.executemany(
                "INSERT INTO match_players(match_id, player_id, name, team, is_me, score, goals, assists, saves,"
                " shots, demos, mmr, touches, demoed, hit_max) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [
                    (mid, p.get("id"), p["name"], p.get("team"), int(p.get("is_me", False)), p.get("score"),
                     p.get("goals"), p.get("assists"), p.get("saves"), p.get("shots"), p.get("demos"), p.get("mmr"),
                     p.get("touches"), p.get("demoed"), p.get("hit_max"))
                    for p in players
                ],
            )
            self.db.executemany(
                "INSERT INTO match_goals(match_id, team, mine, speed_kmh, at) VALUES (?,?,?,?,?)",
                [(mid, g.get("team"), int(bool(g.get("mine"))), g.get("kmh"), g["at"]) for g in goals],
            )
            self.db.executemany(
                "INSERT INTO match_music(match_id, artist, title, source, seconds) VALUES (?,?,?,?,?)",
                [(mid, t.get("artist"), t.get("title"), t.get("source"), int(t["seconds"])) for t in music],
            )
            return int(mid)

    def fastest_goal(self, acc_id: str) -> float | None:
        """Ton but le plus rapide enregistré, tous modes (km/h)."""
        with self.lock:
            r = self.db.execute(
                "SELECT MAX(g.speed_kmh) AS v FROM match_goals g JOIN matches m ON m.id = g.match_id"
                " WHERE m.account_id = ? AND g.mine = 1", (acc_id,)).fetchone()
        return r["v"] if r else None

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

    # --- diagnostic réseau ----------------------------------------------------------------------

    def add_region_ping(self, region: str, ms: float, at: float) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT INTO region_pings(region, ms, at) VALUES (?,?,?)", (region, ms, at))

    def usual_ping(self, min_samples: int = 5, last: int = 20) -> float | None:
        """Ton ping habituel : médiane des dernières mesures, None tant qu'il y en a trop peu."""
        with self.lock:
            ms = [r["ms"] for r in self.db.execute("SELECT ms FROM region_pings ORDER BY at DESC LIMIT ?", (last,))]
        return statistics.median(ms) if len(ms) >= min_samples else None

    def add_match_health(self, m: dict) -> int:
        with self.lock, self.db:
            return int(self.db.execute(
                "INSERT INTO match_health(match_id, started_at, ended_at, playlist, result, offline, data)"
                " VALUES (:match_id, :started_at, :ended_at, :playlist, :result, :offline, :data)",
                {**m, "data": json.dumps(m["data"], ensure_ascii=False)}).lastrowid)

    def set_match_health(self, health_id: int, data: dict) -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE match_health SET data = ? WHERE id = ?",
                            (json.dumps(data, ensure_ascii=False), health_id))

    def add_match_samples(self, health_id: int, raw: dict) -> None:
        """Mesures brutes d'une partie, gardées sans limite de durée pour le diagnostic du lag."""
        blob = zlib.compress(json.dumps(raw, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO match_samples(health_id, data) VALUES (?, ?)", (health_id, blob))

    def match_samples(self, health_ids: list[int] | None = None) -> dict[int, dict]:
        """{id de la mesure: mesures brutes} ; toutes si health_ids est None."""
        q = "SELECT health_id, data FROM match_samples"
        args: list = []
        if health_ids is not None:
            if not health_ids:
                return {}
            q += f" WHERE health_id IN ({','.join('?' * len(health_ids))})"
            args = list(health_ids)
        with self.lock:
            try:
                rows = self.db.execute(q, args).fetchall()
            except sqlite3.OperationalError:  # base en lecture seule pas encore mise à jour par l'app
                return {}
        return {r["health_id"]: json.loads(zlib.decompress(r["data"])) for r in rows}

    def add_machine_snapshot(self, info: dict, at: float | None = None) -> bool:
        """Garde la config du PC si elle a changé depuis la dernière (pilote, Windows, réglages du jeu…)."""
        def stable(d: dict) -> dict:
            out = dict(d)
            for key, drop in VOLATILE_MACHINE_KEYS.items():
                if isinstance(out.get(key), dict):
                    out[key] = {k: v for k, v in out[key].items() if k not in drop}
            return out

        with self.lock, self.db:
            last = self.db.execute("SELECT data FROM machine_snapshots ORDER BY at DESC, id DESC LIMIT 1").fetchone()
            if last is not None and stable(json.loads(last["data"])) == stable(json.loads(json.dumps(info))):
                return False
            self.db.execute("INSERT INTO machine_snapshots(at, data) VALUES (?, ?)",
                            (time.time() if at is None else at, json.dumps(info, ensure_ascii=False)))
            return True

    def machine_snapshots(self) -> list[dict]:
        """Configs successives du PC, de la plus ancienne à la plus récente : [{"at", "data"}]."""
        with self.lock:
            try:
                rows = self.db.execute("SELECT at, data FROM machine_snapshots ORDER BY at, id").fetchall()
            except sqlite3.OperationalError:
                return []
        return [{"at": r["at"], "data": json.loads(r["data"])} for r in rows]

    def match_health(self, limit: int | None = 50) -> list[dict]:
        """Les dernières parties mesurées (toutes si limit est None), de la plus ancienne à la plus récente,
        avec le score quand la partie est dans l'historique. Vide si la base date d'avant le rapport de lag."""
        q = ("SELECT h.*, m.score_my, m.score_opp, m.overtime FROM match_health h"
             " LEFT JOIN matches m ON m.id = h.match_id ORDER BY h.started_at DESC LIMIT ?")
        limit = -1 if limit is None else limit  # SQLite : LIMIT -1 = sans limite
        with self.lock:
            try:
                rows = self.db.execute(q, (limit,)).fetchall()
            except sqlite3.OperationalError:  # base en lecture seule pas encore mise à jour par l'app
                return []
        return [{**dict(r), "data": json.loads(r["data"])} for r in reversed(rows)]

    def my_match_stats(self, match_ids: list[int]) -> list[dict]:
        """Tes stats dans ces parties, avec ton but le plus rapide de chacune (km/h)."""
        if not match_ids:
            return []
        marks = ",".join("?" * len(match_ids))
        with self.lock:
            rows = self.db.execute(
                "SELECT me.match_id, me.goals, me.assists, me.saves, me.shots, me.demos, me.touches, me.hit_max,"
                " (SELECT MAX(g.speed_kmh) FROM match_goals g WHERE g.match_id = me.match_id AND g.mine = 1) AS fastest"
                f" FROM match_players me WHERE me.is_me = 1 AND me.match_id IN ({marks})", match_ids).fetchall()
        return [dict(r) for r in rows]

    def music_by_match(self, acc_id: str) -> dict[int, list[dict]]:
        """Musique écoutée pendant chaque partie du compte, du morceau le plus écouté au moins écouté."""
        q = ("SELECT mm.* FROM match_music mm JOIN matches m ON m.id = mm.match_id"
             " WHERE m.account_id = ? ORDER BY mm.match_id, mm.seconds DESC")
        with self.lock:
            rows = self.db.execute(q, (acc_id,)).fetchall()
        out: dict[int, list[dict]] = {}
        for r in rows:
            out.setdefault(r["match_id"], []).append(dict(r))
        return out

    def health_by_match(self, acc_id: str) -> dict[int, dict]:
        """Mesures de lag de chaque partie enregistrée du compte : {id de la partie: données}."""
        q = ("SELECT h.match_id, h.data FROM match_health h JOIN matches m ON m.id = h.match_id"
             " WHERE m.account_id = ?")
        with self.lock:
            rows = self.db.execute(q, (acc_id,)).fetchall()
        return {r["match_id"]: json.loads(r["data"]) for r in rows}

    # --- replays sauvegardés (boost, vitesse, placement) -------------------------------------------

    def replay_files(self) -> dict[str, tuple[float, int]]:
        """Replays déjà lus : {nom: (date de modification, taille)}."""
        with self.lock:
            rows = self.db.execute("SELECT name, mtime, size FROM replays").fetchall()
        return {r["name"]: (r["mtime"], r["size"]) for r in rows}

    def save_replay(self, name: str, mtime: float, size: int, parsed: dict | None) -> None:
        """parsed : résultat de replays.summarize, ou None pour un fichier illisible (il ne sera pas relu)."""
        start = parsed["start"] if parsed else None
        s0, s1 = parsed["scores"] if parsed else (None, None)
        data = json.dumps(parsed["players"], separators=(",", ":")) if parsed else None
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO replays(name, mtime, size, start, score0, score1, match_id, data)"
                " VALUES (?,?,?,?,?,?,NULL,?) ON CONFLICT(name) DO UPDATE SET mtime = excluded.mtime,"
                " size = excluded.size, start = excluded.start, score0 = excluded.score0,"
                " score1 = excluded.score1, match_id = NULL, data = excluded.data",
                (name, mtime, size, start, s0, s1, data))

    def unlinked_replays(self) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT name, start, score0, score1 FROM replays"
                                   " WHERE match_id IS NULL AND start IS NOT NULL AND data IS NOT NULL").fetchall()
        return [dict(r) for r in rows]

    def replay_candidates(self) -> list[dict]:
        """Parties terminées qui n'ont pas encore de replay."""
        with self.lock:
            rows = self.db.execute(
                "SELECT id, started_at, my_team, score_my, score_opp FROM matches WHERE ended_at IS NOT NULL"
                " AND id NOT IN (SELECT match_id FROM replays WHERE match_id IS NOT NULL)").fetchall()
        return [dict(r) for r in rows]

    def link_replay(self, name: str, match_id: int) -> bool:
        """Rattache un replay à une partie ; False si un autre replay l'a déjà prise."""
        with self.lock, self.db:
            taken = self.db.execute("SELECT 1 FROM replays WHERE match_id = ?", (match_id,)).fetchone()
            if taken:
                return False
            self.db.execute("UPDATE replays SET match_id = ? WHERE name = ?", (match_id, name))
        return True

    def replay_stats_by_match(self, acc_id: str) -> dict[int, dict]:
        """Tes stats de replay par partie du compte : {id de la partie: stats}."""
        q = ("SELECT r.match_id, r.data FROM replays r JOIN matches m ON m.id = r.match_id"
             " WHERE m.account_id = ? AND r.data IS NOT NULL")
        with self.lock:
            try:
                rows = self.db.execute(q, (acc_id,)).fetchall()
            except sqlite3.OperationalError:  # base en lecture seule pas encore mise à jour par l'app
                return {}
        out = {}
        for r in rows:
            mine = json.loads(r["data"]).get(acc_id)
            if mine:
                out[r["match_id"]] = mine
        return out

    # --- panneau de statistiques ---------------------------------------------------------------

    def stats_rows(self, acc_id: str) -> tuple[list[dict], list[dict]]:
        """Toutes les parties terminées et tous les points de MMR du compte, du plus ancien au plus récent."""
        with self.lock:
            matches = self.db.execute(
                "SELECT m.id, m.playlist, m.ranked, m.started_at, m.ended_at, m.result, m.score_my, m.score_opp,"
                " m.overtime, m.mmr_before, m.mmr_after, m.mmr_exact, m.arena, m.party_size,"
                " me.score, me.goals, me.assists, me.saves, me.shots, me.demos, me.touches, me.demoed, me.hit_max,"
                " (SELECT MAX(g.speed_kmh) FROM match_goals g WHERE g.match_id = m.id AND g.mine = 1) AS fastest"
                " FROM matches m LEFT JOIN match_players me ON me.match_id = m.id AND me.is_me = 1"
                " WHERE m.account_id = ? AND m.ended_at IS NOT NULL"
                " GROUP BY m.id ORDER BY m.ended_at, m.id", (acc_id,)).fetchall()
            points = self.db.execute(
                "SELECT playlist, mmr, source, at FROM mmr_snapshots WHERE account_id = ? ORDER BY at, id",
                (acc_id,)).fetchall()
        return [dict(r) for r in matches], [dict(r) for r in points]

    def match_sheets(self, acc_id: str) -> tuple[dict[int, list[dict]], dict[int, list[dict]], dict[str, dict]]:
        """Feuilles de match du compte : autres joueurs et buts par partie, MMR connus de ces joueurs."""
        with self.lock:
            players = self.db.execute(
                "SELECT mp.match_id, mp.player_id, mp.name, (mp.team = m.my_team) AS mate, mp.score, mp.goals,"
                " mp.assists, mp.saves, mp.shots, mp.demos, mp.mmr, mp.touches, mp.demoed, mp.hit_max"
                " FROM match_players mp JOIN matches m ON m.id = mp.match_id"
                " WHERE m.account_id = ? AND m.ended_at IS NOT NULL AND mp.is_me = 0"
                " ORDER BY mp.match_id, mate DESC, mp.score DESC", (acc_id,)).fetchall()
            goals = self.db.execute(
                "SELECT g.match_id, g.team, g.mine, g.speed_kmh, g.at, m.my_team, m.started_at"
                " FROM match_goals g JOIN matches m ON m.id = g.match_id"
                " WHERE m.account_id = ? AND m.ended_at IS NOT NULL ORDER BY g.match_id, g.at", (acc_id,)).fetchall()
        by_p: dict[int, list[dict]] = {}
        for r in players:
            by_p.setdefault(r["match_id"], []).append(dict(r))
        by_g: dict[int, list[dict]] = {}
        for r in goals:
            by_g.setdefault(r["match_id"], []).append(dict(r))
        ids = [r["player_id"] for r in players if r["player_id"]]
        return by_p, by_g, self.cached_player_mmr(ids, max_age_sec=time.time())

    def export_rows(self) -> dict[str, list[dict]]:
        """Toutes les tables de l'historique, tous comptes, dans l'ordre chronologique (pour l'export)."""
        queries = {
            "accounts": "SELECT * FROM accounts ORDER BY last_seen",
            "matches": "SELECT * FROM matches ORDER BY started_at, id",
            "players": "SELECT * FROM match_players ORDER BY match_id, team, is_me DESC, score DESC",
            "goals": "SELECT * FROM match_goals ORDER BY match_id, at",
            "snapshots": "SELECT * FROM mmr_snapshots ORDER BY at, id",
            "pings": "SELECT * FROM region_pings ORDER BY at",
        }
        with self.lock:
            return {k: [dict(r) for r in self.db.execute(q)] for k, q in queries.items()}

    def frequent_players(self, acc_id: str, limit: int = 8, min_games: int = 2) -> dict[str, list[dict]]:
        """Coéquipiers et adversaires les plus croisés, avec ton bilan (les abandons comptent en défaite)."""
        q = ("SELECT mp.player_id AS pid, (mp.team = m.my_team) AS mate, COUNT(*) AS games,"
             " SUM(m.result = 'W') AS wins, MAX(m.ended_at) AS last_at"
             " FROM match_players mp JOIN matches m ON m.id = mp.match_id"
             " WHERE m.account_id = ? AND mp.is_me = 0 AND mp.player_id IS NOT NULL"
             " AND m.my_team IS NOT NULL AND m.result IS NOT NULL"
             " GROUP BY mp.player_id, mate HAVING COUNT(*) >= ? ORDER BY games DESC, last_at DESC")
        out: dict[str, list[dict]] = {"mates": [], "opponents": []}
        with self.lock:
            for r in self.db.execute(q, (acc_id, min_games)).fetchall():
                side = out["mates" if r["mate"] else "opponents"]
                if len(side) >= limit:
                    continue
                name = self.db.execute(
                    "SELECT mp.name FROM match_players mp JOIN matches m ON m.id = mp.match_id"
                    " WHERE mp.player_id = ? AND m.account_id = ? ORDER BY m.ended_at DESC LIMIT 1",
                    (r["pid"], acc_id)).fetchone()["name"]
                side.append({"name": name, "platform": r["pid"].split(":")[0], "games": r["games"],
                             "wins": r["wins"] or 0, "last_at": r["last_at"]})
        return out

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
