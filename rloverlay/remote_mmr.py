"""Source MMR externe optionnelle : serveur compatible, utilisé avec l'accord de son propriétaire.

- Désactivée par défaut (config "remote_mmr.enabled").
- L'app s'identifie comme RLOverlay (User-Agent), pour que le propriétaire puisse distinguer
  et limiter nos requêtes.
- Une requête groupée seulement quand la liste des joueurs change, cache par joueur,
  intervalle minimum entre deux appels.

Le format exact d'une réponse réussie n'est pas encore connu : l'analyse est tolérante et
la première réponse est enregistrée dans %APPDATA%\\RLOverlay\\remote_sample.json pour ajuster.
"""

from __future__ import annotations

import json
import queue
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable
from concurrent.futures import ThreadPoolExecutor, as_completed

from .applog import swallowed
from . import __version__
from .ranks import mu_to_mmr

USER_AGENT = f"RLOverlay/{__version__} (outil perso)"

PLAYLIST_ALIASES = {
    "1v1": "1v1", "duel": "1v1", "ranked duel": "1v1", "ranked duel 1v1": "1v1", "10": "1v1",
    "2v2": "2v2", "doubles": "2v2", "ranked doubles": "2v2", "ranked doubles 2v2": "2v2", "11": "2v2",
    "3v3": "3v3", "standard": "3v3", "ranked standard": "3v3", "ranked standard 3v3": "3v3", "13": "3v3",
    "hoops": "Hoops", "27": "Hoops",
    "rumble": "Rumble", "28": "Rumble",
    "dropshot": "Dropshot", "29": "Dropshot",
    "snow day": "Snow Day", "snowday": "Snow Day", "30": "Snow Day",
}
# Pas de "skill" : dans le bloc "leaderboard" du serveur, c'est l'ID du mode (11), pas un MMR
VALUE_KEYS = ("mmr", "rating", "skill_rating", "skillrating")
MU_KEYS = ("mu",)
ID_KEYS = ("id", "player_id", "playerid", "platformuserid", "platform_user_id", "platform_id", "platformid",
           "primary_id", "primaryid", "key")


def _alias(v: Any) -> str | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        v = str(int(v))
    if isinstance(v, str):
        return PLAYLIST_ALIASES.get(v.strip().lower())
    return None


def _norm_id(v: Any) -> str | None:
    if not isinstance(v, str):
        return None
    v = v.strip()
    if "|" in v:  # 'Epic|abc|0'
        parts = v.split("|")
        v = f"{parts[0]}:{parts[1]}" if len(parts) >= 2 else v
    if ":" in v:
        plat, pid = v.split(":", 1)
        plat = {"ps4": "psn", "ps5": "psn", "xboxone": "xbox"}.get(plat.lower(), plat.lower())
        return f"{plat}:{pid.lower() if plat == 'epic' else pid}"
    return None


def _entry(v: Any) -> dict | None:
    """Extrait {'mmr', 'tier', 'division'} d'une valeur (nombre ou objet)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return {"mmr": float(v)}
    if not isinstance(v, dict):
        return None
    low = {str(k).lower(): val for k, val in v.items()}
    if low.get("played") is False:
        return None  # mode jamais joué : le serveur renvoie « Unranked, 100 MMR », pas une vraie valeur
    mmr = None
    for k in VALUE_KEYS:
        if isinstance(low.get(k), (int, float)) and not isinstance(low.get(k), bool):
            mmr = float(low[k])
            break
    if mmr is None:
        for k in MU_KEYS:
            if isinstance(low.get(k), (int, float)):
                mmr = float(mu_to_mmr(low[k]))
                break
    if mmr is None:
        return None
    out = {"mmr": mmr}
    for k in ("tier", "division", "matches_played", "matchesplayed"):
        if isinstance(low.get(k), (int, float, str)):
            out[k] = low[k]
    return out


def _playlists_of(record: Any) -> dict[str, dict]:
    """Cherche, dans l'enregistrement d'un joueur, les MMR par mode (formats variés)."""
    found: dict[str, dict] = {}

    def walk(node: Any, depth: int) -> None:
        if depth > 6:
            return
        if isinstance(node, dict):
            low = {str(k).lower(): v for k, v in node.items()}
            # Forme {"playlist": 11, "mmr": 1100}
            for pk in ("playlist", "playlist_id", "playlistid", "mode", "name"):
                a = _alias(low.get(pk))
                if a:
                    e = _entry(node)
                    if e:
                        found.setdefault(a, e)
                    break
            # Forme {"2v2": 1100} ou {"doubles": {"mmr": 1100}}
            for k, v in node.items():
                a = _alias(k)
                if a:
                    e = _entry(v)
                    if e:
                        found.setdefault(a, e)
                        continue
                walk(v, depth + 1)
        elif isinstance(node, list):
            for item in node:
                walk(item, depth + 1)

    walk(record, 0)
    return found


def parse_players_response(payload: Any, requested: list[str]) -> dict[str, dict[str, dict]]:
    """Renvoie {id_joueur: {'2v2': {'mmr': …}, …}} pour les joueurs demandés trouvés dans la réponse."""
    wanted = set(requested)
    out: dict[str, dict[str, dict]] = {}

    def consider(pid: str | None, record: Any) -> None:
        if pid in wanted and pid not in out:
            pls = _playlists_of(record)
            if pls:
                out[pid] = pls

    def walk(node: Any, depth: int) -> None:
        if depth > 6:
            return
        if isinstance(node, dict):
            low = {str(k).lower(): v for k, v in node.items()}
            # Format réel du serveur : {"player": {"platform": "epic", "platformUserId": "…"}, "ranks": […]}
            ident = low.get("player")
            if isinstance(ident, dict):
                il = {str(k).lower(): v for k, v in ident.items()}
                uid = il.get("platformuserid") or il.get("id")
                if isinstance(il.get("platform"), str) and isinstance(uid, str):
                    consider(_norm_id(f"{il['platform']}:{uid}"), node)
            for ik in ID_KEYS:
                pid = _norm_id(low.get(ik))
                if pid is None and isinstance(low.get(ik), str) and isinstance(low.get("platform"), str):
                    pid = _norm_id(f"{low['platform']}:{low[ik]}")
                if pid in wanted:
                    consider(pid, node)
                    break
            for k, v in node.items():
                pid = _norm_id(k)
                if pid in wanted:
                    consider(pid, v)
                else:
                    walk(v, depth + 1)
        elif isinstance(node, list):
            for item in node:
                walk(item, depth + 1)

    walk(payload, 0)
    return out


PRIMARY_PAUSE_SEC = 120  # après un échec du serveur principal, Tracker seul pendant ce délai
REFUSED_PAUSE_SEC = 30 * 60  # « trop de requêtes » (429) ou clé refusée (401/403) : la source est laissée tranquille
NOT_FOUND_PAUSE_SEC = 6 * 3600  # joueur inconnu de Tracker : pas redemandé avant ce délai
HOURLY_BUDGET = {"primary": 120, "tracker": 40}  # appels réseau au plus par heure glissante, par source


class RemoteMmr(threading.Thread):
    """Serveur principal (celui de l'ami), puis Tracker Network en secours pour les joueurs manquants."""

    def __init__(self, cfg: dict, sample_path: Path, on_result: Callable[[dict[str, dict], str | None], None],
                 tracker: dict | None = None):
        super().__init__(daemon=True, name="RemoteMmr")
        self.cfg = cfg
        self.tracker = tracker or {}
        self._names: dict[str, str] = {}  # id joueur -> pseudo (Tracker cherche par pseudo)
        # Serveur principal en échec : on passe directement par Tracker jusqu'à cette heure
        self._primary_paused_until = 0.0
        self._tracker_paused_until = 0.0
        self._tracker_not_found: dict[str, float] = {}  # id -> heure jusqu'à laquelle on ne le redemande pas
        self._calls: dict[str, list[float]] = {"primary": [], "tracker": []}
        # Ton compte : demandé à Tracker seulement après une partie (force=True). En groupe, si un
        # coéquipier lance les recherches, le log ne donne plus ton MMR.
        self.self_id: str | None = None
        self.sample_path = sample_path
        self.on_result = on_result  # (résultats, erreur éventuelle)
        self._q: queue.Queue[list[tuple[str, bool]]] = queue.Queue()
        self._cache: dict[str, tuple[float, dict]] = {}
        self._cache_lock = threading.Lock()
        self._queued: set[str] = set()
        self._forced_queued: set[str] = set()
        self._inflight: set[str] = set()
        self._last_call = 0.0
        self._stop_event = threading.Event()
        self.last_error: str | None = None

    @property
    def primary_enabled(self) -> bool:
        return bool(self.cfg.get("enabled") and self.cfg.get("url"))

    @property
    def tracker_enabled(self) -> bool:
        return bool(self.tracker.get("enabled") and self.tracker.get("api_key"))

    @property
    def enabled(self) -> bool:
        return self.primary_enabled or self.tracker_enabled

    def stop(self) -> None:
        self._stop_event.set()
        self._q.put([])

    def request(self, ids: list[str], force: bool = False, names: dict[str, str] | None = None) -> None:
        """Demande les MMR de ces joueurs (ceux encore en cache sont servis tout de suite)."""
        if not self.enabled or self._stop_event.is_set():
            return
        if names:
            with self._cache_lock:
                self._names.update({k: v for k, v in names.items() if k and v})
        ttl = float(self.cfg.get("cache_minutes", 10)) * 60
        now = time.time()
        with self._cache_lock:
            if force:
                self._forced_queued.update(i for i in ids if i in self._queued)
            cached = {i: self._cache[i][1] for i in dict.fromkeys(ids)
                      if not force and i in self._cache and now - self._cache[i][0] < ttl}
            missing = [(i, force) for i in dict.fromkeys(ids)
                       if i not in cached and i not in self._queued and (force or i not in self._inflight)]
            self._queued.update(i for i, _ in missing)
            if missing:
                self._q.put(missing)
        if cached:
            self.on_result(cached, None)

    def _publish(self, results: dict[str, dict]) -> None:
        if self._stop_event.is_set() or not results:
            return
        with self._cache_lock:
            now = time.time()
            for pid, val in results.items():
                self._cache[pid] = (now, val)
        self.on_result(results, None)

    def run(self) -> None:
        while not self._stop_event.is_set():
            requests = self._q.get()
            if self._stop_event.is_set():
                return
            # Regroupe les demandes arrivées entre-temps
            while not self._q.empty():
                requests += self._q.get_nowait()
            if not requests:
                continue
            wait = float(self.cfg.get("min_interval_sec", 15)) - (time.time() - self._last_call)
            if wait > 0 and self._stop_event.wait(wait):
                return
            # Inclut aussi les joueurs apparus pendant l'attente réglementaire.
            while not self._q.empty():
                requests += self._q.get_nowait()
            force_by_id = {}
            for pid, force in requests:
                force_by_id[pid] = force_by_id.get(pid, False) or force
            ttl = float(self.cfg.get("cache_minutes", 10)) * 60
            with self._cache_lock:
                now = time.time()
                forced = {i for i, force in force_by_id.items() if force or i in self._forced_queued}
                ids = [i for i in force_by_id
                       if i in forced or i not in self._cache or now - self._cache[i][0] >= ttl]
                self._queued.difference_update(force_by_id)
                self._forced_queued.difference_update(force_by_id)
                self._inflight.update(ids)
            if not ids:
                continue
            self._last_call = time.time()
            try:
                self._fetch(ids, forced)
                self.last_error = None
            except Exception as e:  # réseau, HTTP, JSON… : l'overlay retombe sur l'historique
                self.last_error = str(e)[:200]
                swallowed("MMR distant", e)
                if not self._stop_event.is_set():
                    self.on_result({}, self.last_error)
            finally:
                with self._cache_lock:
                    self._inflight.difference_update(ids)

    def _budget_ok(self, source: str) -> bool:
        """Compte un appel réseau s'il reste du budget sur l'heure glissante."""
        now = time.time()
        calls = [t for t in self._calls[source] if now - t < 3600]
        self._calls[source] = calls
        if len(calls) >= HOURLY_BUDGET[source]:
            return False
        calls.append(now)
        return True

    @staticmethod
    def _pause_for(e: Exception, default: float) -> float:
        return REFUSED_PAUSE_SEC if getattr(e, "code", None) in (401, 403, 429) else default

    def _fetch(self, ids: list[str], forced: set[str] | None = None) -> dict[str, dict]:
        out: dict[str, dict] = {}
        primary_error: Exception | None = None
        # Le budget n'est compté que si le principal est vraiment appelé
        skip_primary = (not self.primary_enabled or time.time() < self._primary_paused_until
                        or not self._budget_ok("primary"))
        if not skip_primary:
            try:
                out = fetch_players(self.cfg, ids, self.sample_path, on_partial=self._publish,
                                    cancelled=self._stop_event.is_set)
                self._primary_paused_until = 0.0
            except Exception as e:  # serveur injoignable, clé refusée… : Tracker prend le relais
                primary_error = e
                # Évite d'attendre son délai d'expiration à chaque partie ; il est retenté ensuite.
                self._primary_paused_until = time.time() + self._pause_for(e, PRIMARY_PAUSE_SEC)
        elif self.primary_enabled and not self.tracker_enabled:
            raise RuntimeError("Serveur MMR en pause (trop de requêtes récentes ou refus)")
        now = time.time()
        missing = [i for i in ids if i not in out and (i != self.self_id or i in (forced or ()))
                   and self._tracker_not_found.get(i, 0) <= now]
        if missing and self.tracker_enabled and now < self._tracker_paused_until:
            missing = []
        if missing and self.tracker_enabled and not self._stop_event.is_set():
            from .tracker_mmr import fetch_tracker  # import local : tracker_mmr importe ce module

            with self._cache_lock:
                names = dict(self._names)

            def not_found(pid: str) -> None:
                self._tracker_not_found[pid] = time.time() + NOT_FOUND_PAUSE_SEC

            try:
                out.update(fetch_tracker(self.tracker, missing, names, on_partial=self._publish,
                                         cancelled=self._stop_event.is_set,
                                         allow_call=lambda: self._budget_ok("tracker"), on_not_found=not_found))
            except Exception as e:
                self._tracker_paused_until = time.time() + self._pause_for(e, PRIMARY_PAUSE_SEC)
                if primary_error is not None or not self.primary_enabled:
                    raise RuntimeError(f"Tracker : {e}") from None
                return out
            if primary_error is not None and not out:
                raise primary_error
            return out
        if primary_error is not None:
            raise primary_error
        return out


class HttpError(RuntimeError):
    def __init__(self, code: int, message: str):
        super().__init__(f"HTTP {code} · {message}" if message else f"HTTP {code}")
        self.code = code


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_MMR_OPENER = urllib.request.build_opener(_NoRedirect())


def _require_https(url: str) -> None:
    try:
        parts = urllib.parse.urlsplit(url)
        valid = parts.scheme == "https" and parts.hostname and parts.username is None and parts.password is None
    except ValueError:
        valid = False
    if not valid:
        raise RuntimeError("Indique une adresse HTTPS valide pour le serveur MMR.")


def _get_json(cfg: dict, url: str):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if cfg.get("api_key"):
        headers["X-API-Key"] = str(cfg["api_key"]).strip()
    req = urllib.request.Request(url, headers=headers)
    try:
        with _MMR_OPENER.open(req, timeout=float(cfg.get("timeout_sec", 6))) as r:
            body = r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            raise RuntimeError("Le serveur MMR redirige la requête. Utilise son adresse HTTPS finale.") from None
        detail = e.read().decode("utf-8", errors="replace")[:400]
        try:
            err = json.loads(detail).get("error") or {}
            detail = f"{err.get('code', '')} : {err.get('message', '')}".strip(" :")
        except (json.JSONDecodeError, AttributeError):
            pass
        raise HttpError(e.code, detail) from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"Serveur injoignable : {e.reason}") from None
    payload = json.loads(body)
    if isinstance(payload, dict) and payload.get("ok") is False:
        err = payload.get("error") or {}
        raise RuntimeError(f"{err.get('code', 'erreur')} : {err.get('message', '')}"[:300])
    return payload


def _save_sample(sample_path: Path | None, payload) -> None:
    if sample_path is not None and not sample_path.exists():
        try:
            sample_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass


# Modes demandés à l'adresse « un joueur » (1v1, 2v2, 3v3 classés)
SINGLE_SKILLS = "10,11,13"
MAX_SINGLE_CALLS = 6
MAX_SINGLE_WORKERS = 2


def fetch_players(cfg: dict, ids: list[str], sample_path: Path | None = None,
                  on_partial: Callable[[dict[str, dict]], None] | None = None,
                  cancelled: Callable[[], bool] | None = None) -> dict[str, dict]:
    """{id_joueur: {'2v2': {'mmr': …}, …}}. Lève RuntimeError si le serveur refuse.

    1. Requête groupée GET /players?ids=a,b,c (une seule requête pour toute la partie).
    2. Si elle n'existe pas (404) ou si la réponse n'est pas comprise pour certains joueurs :
       GET /player/{plateforme}/{id}?skills=10,11,13 pour chacun d'eux, format connu
       {"data": {"ranks": [{"playlistId": 11, "mmr": 1103}, …]}}.
    """
    base = str(cfg.get("url") or "").strip().rstrip("/")
    if not base:
        raise RuntimeError("Adresse du serveur vide")
    _require_https(base)
    for suffix in ("/players", "/player"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
    ids = list(dict.fromkeys(ids))
    cancelled = cancelled or (lambda: False)
    out: dict[str, dict] = {}
    if cancelled():
        return out
    try:
        payload = _get_json(cfg, f"{base}/players?{urllib.parse.urlencode({'ids': ','.join(ids)}, safe=':,')}")
        _save_sample(sample_path, payload)
        out = parse_players_response(payload, ids)
    except HttpError as e:
        if e.code in (401, 403, 429):
            raise  # clé refusée ou limite atteinte : inutile d'insister joueur par joueur
    except (RuntimeError, ValueError):
        pass  # réponse groupée en erreur ou illisible (ex. un joueur invalide) : on passe au cas par cas
    if out and on_partial and not cancelled():
        on_partial(dict(out))
    missing = [i for i in ids if i not in out and ":" in i][:MAX_SINGLE_CALLS]
    last_error: Exception | None = None
    abort = threading.Event()

    def fetch_one(pid):
        if cancelled() or abort.is_set():
            return None
        plat, raw_id = pid.split(":", 1)
        url = (f"{base}/player/{urllib.parse.quote(plat, safe='')}/{urllib.parse.quote(raw_id, safe='')}"
               f"?skills={SINGLE_SKILLS}")
        try:
            return _get_json(cfg, url)
        except HttpError as e:
            if e.code in (401, 403, 429):
                abort.set()
            raise

    if missing and not cancelled():
        with ThreadPoolExecutor(max_workers=MAX_SINGLE_WORKERS, thread_name_prefix="MmrPlayer") as pool:
            futures = {pool.submit(fetch_one, pid): pid for pid in missing}
            for future in as_completed(futures):
                if cancelled():
                    for pending in futures:
                        pending.cancel()
                    break
                pid = futures[future]
                try:
                    payload = future.result()
                except (RuntimeError, ValueError) as e:
                    if isinstance(e, HttpError) and e.code in (401, 403, 429):
                        for pending in futures:
                            pending.cancel()
                        raise
                    last_error = e
                    continue
                if payload is None:
                    continue
                if sample_path is not None:
                    _save_sample(sample_path.with_name("remote_sample_player.json"), payload)
                pls = _playlists_of(payload)
                if pls:
                    out[pid] = pls
                    if on_partial:
                        on_partial({pid: pls})
    if not out and last_error is not None:
        raise last_error
    return out
