"""Contrat Python ↔ JS : les clés de Engine.view() et celles des données de démo de web/overlay-demo.js.

La démo sert à `?demo` et au bouton « Aperçu » des paramètres : si la forme de view() change sans elle, l'aperçu
montre un overlay qui n'existe plus. Le test rejoue une soirée complète (défaites, buts, joueurs, MMR distant,
freeplay), collecte tous les chemins de clés produits, et les compare à ceux de la démo (lue par Node).
"""

import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from rloverlay.engine import Engine
from rloverlay.launchlog import LogEvent
from rloverlay.ranks import RankTable
from rloverlay.store import Store
from tests.test_core import ME_ID, ROSTER, upd

ROOT = Path(__file__).resolve().parent.parent
DUMP_DEMO = """
const fs = require("fs"), vm = require("vm");
const ctx = { location: { search: "" }, URLSearchParams, Date, Math, JSON, Object, Array, String, Number };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8") + "\\n;globalThis.__DEMO = DEMO;", ctx);
process.stdout.write(JSON.stringify(ctx.__DEMO));
"""

# Envoyés par Python mais jamais affichés (ou fournis autrement) : la démo n'a pas à les avoir.
PY_ONLY_OK = {
    "layout": "envoyé avec chaque état ; la démo le construit depuis DEFAULT_LAYOUT",
    "ingame.offline": "sert au moteur (partie hors ligne non gardée), pas à l'affichage",
    "ingame.time": "temps de jeu, pas affiché",
    "players.rows[].goals": "pas affiché dans la liste des joueurs",
    "players.rows[].score": "pas affiché dans la liste des joueurs",
    "players.rows[].encounters.names": "anciens pseudos, pour les stats, pas affichés en partie",
    "players.rows[].encounters.last_seen": "date de la dernière rencontre, pas affichée en partie",
    "ingame.overtime": "la prolongation n'est affichée qu'en fin de partie (postgame.overtime)",
    "ingame.goal.at": "sert au moteur à faire disparaître le but, pas à l'affichage",
    "hotkeys.session": "raccourci du récap de session, pas rappelé à l'écran",
}
PY_ONLY_SUFFIX_OK = {
    ".prev_rank_margin": "marge au-dessus du rang précédent, pas affichée",
}


def paths(o, p: str = "") -> set[str]:
    """Chemins de clés : a.b pour un dict, a[] pour les éléments d'une liste."""
    out: set[str] = set()
    if isinstance(o, dict):
        for k, v in o.items():
            q = f"{p}.{k}" if p else k
            out.add(q)
            out |= paths(v, q)
    elif isinstance(o, list):
        for v in o:
            out |= paths(v, p + "[]")
    return out


def roster(goals=0, saves=0, shots=0):
    me = {**ROSTER[0], "Goals": goals, "Assists": 1, "Saves": saves, "Shots": shots, "Demos": 1}
    return [me, *ROSTER[1:]]


@unittest.skipUnless(shutil.which("node"), "Node.js absent : démo de l'overlay non lue")
class TestViewContract(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "t.db")
        self.cfg = {"count_casual": True, "postgame_seconds": 25,
                    "overlays": {"ingame": True, "postgame": True, "session": True, "players": True},
                    "session_goal": {"enabled": True, "kind": "mmr", "target": 50}}
        self.e = Engine(self.store, RankTable(), self.cfg)
        self.e.on_log_event(LogEvent("account", {"id": ME_ID, "name": "Moi"}), False)
        self.views: list[dict] = []

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def snap(self):
        self.views.append(self.e.view())

    def queue(self, mu):
        self.e.on_log_event(LogEvent("mmr", {"mu": mu, "tier": 16, "playlist": 11, "at": time.time(),
                                             "party_size": 1}), False)

    def evening(self):
        """Une soirée : trois défaites (tilt), avec buts et stats perso, puis une partie en cours avec un but,
        la liste des joueurs et leur MMR distant, et enfin du freeplay."""
        self.snap()
        for i in range(3):
            guid = f"G{i}"
            self.queue(50 - i * 0.5)
            self.e.on_stats_event("MatchCreated", {"MatchGuid": guid})
            self.e.on_stats_event("UpdateState", upd(guid, roster()))
            self.e.on_stats_event("GoalScored", {"MatchGuid": guid, "GoalSpeed": 2800,
                                                 "Scorer": {"Name": "Moi", "TeamNum": 0}})
            self.snap()
            self.e.on_stats_event("UpdateState", upd(guid, roster(1, 2, 3), (1, 3)))
            self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": 1})
            self.snap()
        self.queue(48)
        self.snap()
        self.e.on_stats_event("MatchCreated", {"MatchGuid": "G-live"})
        self.e.on_stats_event("UpdateState", upd("G-live", roster()))
        self.e.on_stats_event("GoalScored", {"MatchGuid": "G-live", "GoalSpeed": 3100,
                                             "Scorer": {"Name": "Moi", "TeamNum": 0}})
        self.e.set_players_key(True)
        self.e.on_remote_result({"epic:e1": {"2v2": {"mmr": 1180}, "1v1": {"mmr": 900}, "3v3": {"mmr": 1010}}},
                                None)
        self.snap()
        self.e.set_players_key(False)
        self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": 0})
        self.e.on_stats_event("MatchDestroyed", {})
        solo = [{**ROSTER[0], "Goals": 0}]
        self.e.on_stats_event("UpdateState", {"MatchGuid": "", "Players": solo,
                                              "Game": {"Teams": [], "TimeSeconds": 0, "bOvertime": False,
                                                       "Arena": "Park_P"}})
        self.snap()

    def demo(self) -> dict:
        r = subprocess.run(["node", "-e", DUMP_DEMO, str(ROOT / "web" / "overlay-demo.js")], capture_output=True,
                           text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return json.loads(r.stdout)

    def test_view_and_demo_have_the_same_shape(self):
        self.evening()
        py = set().union(*map(paths, self.views))
        js = set().union(*map(paths, self.demo().values()))
        missing_in_demo = sorted(p for p in py - js if p not in PY_ONLY_OK
                                 and not any(p.endswith(s) for s in PY_ONLY_SUFFIX_OK))
        unknown_in_view = sorted(js - py)
        self.assertEqual(missing_in_demo, [], "clés envoyées par Engine.view() absentes de web/overlay-demo.js")
        self.assertEqual(unknown_in_view, [], "clés de la démo que Engine.view() ne produit plus (renommées ?)")
        self.assertEqual([p for p in PY_ONLY_OK if p not in py], [], "exception devenue inutile : la retirer")


if __name__ == "__main__":
    unittest.main()
