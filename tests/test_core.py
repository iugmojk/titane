import json
import tempfile
import time
import unittest
from pathlib import Path

from rloverlay.engine import Engine
from rloverlay.launchlog import LogEvent, LogParser, normalize_primary_id
from rloverlay.ranks import RankTable, mu_to_mmr
from rloverlay.remote_mmr import parse_players_response
from rloverlay.statsapi import GapMeter, JsonStreamFramer, decode_envelope
from rloverlay.store import Store

ME = "Epic|aaaabbbbccccdddd0000111122223333|0"
ME_ID = "epic:aaaabbbbccccdddd0000111122223333"

LOG_SAMPLE = """Log: Log file open, 09/10/2026 20:43:58
Log: Command line: -AUTH_LOGIN=unused -AUTH_PASSWORD=secretsecret -AUTH_TYPE=exchangecode -epicusername=DemoPlayer -epicuserid=AAAABBBBCCCCDDDD0000111122223333 -epiclocale=fr
[0019.06] Party: HandleLocalPlayerLoginStatusChanged PlayerName=DemoPlayer PlayerID=Epic|aaaabbbbccccdddd0000111122223333|0 LoginStatus=LS_LoggedIn IsPrimary=True IsInParty=False
[2864.66] Matchmaking: OnlineGameMatchmaking_X::RecordStart
[2864.66] Matchmaking: Pre-divide PartyLeaderMMR: 50.1456
[2864.66] Matchmaking: Post-divide PartyLeaderMMR: 50.1456
[2864.66] Matchmaking: PartyLeaderTier=(16)
[2864.66] Matchmaking: StartMatchmaking at 2026-10-09 19:31:42 in EU9,EU5,EU7,EU3,EU1 for playlists 11 on game server
[2864.66] Matchmaking: Creating RPC_StartMatchmaking_X
[2864.66] Matchmaking: PreferredRegions.Length=(5) PreferredPlaylists.Length=(1) Party.GetOrderedPartyMemberIDs().Length=(1)
[3322.98] Party: Ranked Game Finished, Clear party member server
"""


def parse_all(text):
    p = LogParser()
    out = []
    for ln in text.splitlines():
        out += p.feed(ln)
    return out + p.finish()


class TestLog(unittest.TestCase):
    def test_parse(self):
        evs = parse_all(LOG_SAMPLE)
        kinds = [e.kind for e in evs]
        self.assertEqual(kinds, ["account", "account", "mmr", "ranked_finished"])
        self.assertEqual(evs[0].data, {"id": ME_ID, "name": "DemoPlayer"})
        self.assertEqual(evs[1].data["id"], ME_ID)
        mmr = evs[2].data
        self.assertEqual(mmr["playlist"], 11)
        self.assertEqual(mmr["tier"], 16)
        self.assertEqual(mmr["party_size"], 1)
        self.assertAlmostEqual(mmr["mu"], 50.1456)
        # Heure UTC de la recherche
        self.assertEqual(time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(mmr["at"])), "2026-10-09 19:31:42")

    def test_never_keeps_password(self):
        for e in parse_all(LOG_SAMPLE):
            self.assertNotIn("secret", json.dumps(e.data))

    def test_party_without_size_line(self):
        txt = "\n".join(LOG_SAMPLE.splitlines()[:8])  # coupé avant la ligne du groupe
        evs = [e for e in parse_all(txt) if e.kind == "mmr"]
        self.assertEqual(len(evs), 1)
        self.assertIsNone(evs[0].data["party_size"])

    def test_search_by_teammate_and_joined_playlist(self):
        # Lignes réelles (identifiants retirés) : un coéquipier mène le groupe, rien n'est écrit sur le MMR
        txt = """[3697.42] Party: Ranked Game Finished, Clear party member server
[3699.93] Party: HandleSearchStatus StatusMessage.SearchState=(Searching) StatusMessage.bIsSearching=(True)
[3703.98] Party: HandleSearchStatus StatusMessage.SearchState=(Joining) StatusMessage.bIsSearching=(True)
[3703.57] Online: TryToPlayOnlineWithAntiCheat ControllerID=(-1) PlaylistId=(11)
[3712.84] Party: HandleSearchStatus StatusMessage.SearchState=(OnlineGameMatchmaking_X) StatusMessage.bIsSearching=(False)
"""
        evs = parse_all(txt)
        self.assertEqual([e.kind for e in evs], ["ranked_finished", "party_search", "join"])
        self.assertEqual(evs[2].data, {"playlist": 11})

    def test_region_ping_and_disconnects(self):
        # Formes des lignes réelles (adresses de documentation) ; la coupure par délai dépassé est celle d'Unreal
        txt = """[0022.12] Matchmaking: All Regions Pinged: USE (1.0000),EU (1.0000),EU9 (0.0221),EU5 (0.0309),ME4 (0.0880),USE1 (0.0723)
[0022.12] Matchmaking: Failed to ping 'ME3'. Using cached ping '1.0000'
[2618.02] NetComeGo: TcpipConnection_12 RECV first packet IP=203.0.113.7:7801 Length=36 CRC=-81 HandshakeStatus=1 bUseSessionUID=1 InSessionUID=(1 2 3) SessionUID=(1 2 3)
[2991.05] NetComeGo: TcpipConnection_12 Control channel closed, reason=Disconnect command
[2991.05] NetComeGo: TcpipConnection_12 Control channel null, Sending unstable close to 203.0.113.7:7801 on temporary Control channel.
[2991.06] NetComeGo: Close TcpipConnection_12 203.0.113.7:7801 10/29/26 21:03:12 'UNetConnection::CleanUp'
[3035.14] NetComeGo: TcpipConnection_13 RECV first packet IP=203.0.113.9:7802 Length=36 CRC=12 HandshakeStatus=1 bUseSessionUID=1 InSessionUID=(1 2 3) SessionUID=(1 2 3)
[3100.00] DevNet: Connection timed out after 15.00 seconds (15.01)
[3100.01] NetComeGo: Close TcpipConnection_13 203.0.113.9:7802 10/29/26 21:05:00 'UNetConnection::Tick: Connection TIMED OUT.'
[3110.00] PsyNetBeacon_X: PsyNetBeacon_X_0 TimeoutConnections connection timed-out.
[3200.00] NetComeGo: TcpipConnection_14 RECV first packet IP=203.0.113.9:7802 Length=36 CRC=12 HandshakeStatus=1
[3300.00] NetComeGo: Close TcpipConnection_14 203.0.113.9:7802 10/29/26 21:08:00 'Server shutdown'
"""
        evs = parse_all(txt)
        self.assertEqual([e.kind for e in evs], ["ping", "disconnect", "disconnect"])
        self.assertEqual(evs[0].data, {"region": "EU", "ms": 22.1})

    def test_primary_id(self):
        self.assertEqual(normalize_primary_id(ME), ME_ID)
        self.assertEqual(normalize_primary_id("Steam|7656119|0"), "steam:7656119")
        self.assertEqual(normalize_primary_id("PS4|123|0"), "psn:123")
        self.assertIsNone(normalize_primary_id("Unknown|0|0"))
        self.assertIsNone(normalize_primary_id(None))


class TestStream(unittest.TestCase):
    def test_framer_split_and_concat(self):
        a = json.dumps({"Event": "UpdateState", "Data": json.dumps({"MatchGuid": "X", "Players": []})})
        b = json.dumps({"Event": "MatchEnded", "Data": json.dumps({"WinnerTeamNum": 1})})
        raw = a + b
        f = JsonStreamFramer()
        got = f.feed(raw[:10]) + f.feed(raw[10:len(a) + 5]) + f.feed(raw[len(a) + 5:])
        envs = [decode_envelope(o) for o in got]
        self.assertEqual([e[0] for e in envs], ["UpdateState", "MatchEnded"])
        self.assertEqual(envs[1][1], {"WinnerTeamNum": 1})

    def test_gap_meter_counts_only_game_freezes(self):
        g = GapMeter()
        self.assertIsNone(g.feed(0.0, ["UpdateState"]))
        self.assertIsNone(g.feed(0.033, ["UpdateState"]))
        self.assertAlmostEqual(g.feed(0.433, ["UpdateState"]), 0.4)
        self.assertIsNone(g.feed(0.9, ["UpdateState"] * 4))  # arrivés groupés : c'est l'app qui a tardé
        self.assertAlmostEqual(g.feed(1.2, ["BallHit"]), 0.3)
        self.assertIsNone(g.feed(1.3, ["GoalScored", "UpdateState"]))  # but, ralenti : la mesure repart
        self.assertIsNone(g.feed(8.0, ["UpdateState"]))
        self.assertIsNone(g.feed(20.0, ["UpdateState"]))  # trop long pour un figeage : pause ou chargement
        self.assertIsNone(g.feed(20.1, []))


class TestRanks(unittest.TestCase):
    def test_mu(self):
        self.assertEqual(mu_to_mmr(50.1456), 1103)

    def test_info(self):
        r = RankTable().info("2v2", 1103)
        self.assertEqual(r["name"], "Champion I")
        self.assertEqual(r["division"], "II")
        self.assertEqual(r["next_rank"], "Champion II")
        self.assertEqual(r["next_rank_in"], 92)
        self.assertEqual(r["next_division_in"], 24)
        self.assertEqual(RankTable().info("2v2", 2000)["name"], "Supersonic Legend")
        self.assertIsNone(RankTable().info("2v2", 2000)["next_rank"])
        self.assertIsNone(RankTable().info("Heatseeker", 900))


class TestRemoteParse(unittest.TestCase):
    ids = ["epic:abc", "steam:42"]

    def test_dict_by_id(self):
        payload = {"ok": True, "data": {"epic:abc": {"playlists": {"2v2": {"mmr": 1012, "tier": 15}, "1v1": 768}},
                                        "steam:42": {"Ranked Doubles 2v2": 1200}}}
        r = parse_players_response(payload, self.ids)
        self.assertEqual(r["epic:abc"]["2v2"]["mmr"], 1012)
        self.assertEqual(r["epic:abc"]["1v1"]["mmr"], 768)
        self.assertEqual(r["steam:42"]["2v2"]["mmr"], 1200)

    def test_list_of_players(self):
        payload = {"ok": True, "data": {"players": [
            {"platform": "Epic", "id": "ABC", "skills": [{"playlist": 11, "mmr": 1100.5}, {"playlist": 10, "mu": 33.4}]},
            {"id": "steam:42", "error": "not found"},
        ]}}
        r = parse_players_response(payload, self.ids)
        self.assertEqual(r["epic:abc"]["2v2"]["mmr"], 1100.5)
        self.assertEqual(r["epic:abc"]["1v1"]["mmr"], 768)
        self.assertNotIn("steam:42", r)


def upd(guid, players, score=(0, 0), ot=False):
    return {"MatchGuid": guid, "Players": players,
            "Game": {"Teams": [{"TeamNum": 0, "Score": score[0]}, {"TeamNum": 1, "Score": score[1]}],
                     "TimeSeconds": 120, "bOvertime": ot, "Arena": "Stadium_P"}}


def pl(name, pid, team, shortcut, score=0):
    return {"Name": name, "PrimaryId": pid, "TeamNum": team, "Shortcut": shortcut, "Score": score}


ROSTER = [pl("DemoPlayer", ME, 0, 1, 300), pl("Mate", "Steam|111|0", 0, 2, 200),
          pl("Opp1", "Epic|e1|0", 1, 3, 250), pl("Opp2", "PS4|999|0", 1, 4, 100)]


class FakeProbe:
    """Sonde sans Windows : deux mesures, la seconde (CPU à 97 %) couvre le moment présent."""

    def __init__(self):
        self.calls = []

    def begin(self):
        self.calls.append("begin")

    def end(self):
        self.calls.append("end")
        now = time.time()
        base = {"ram": 60, "avail_mb": 8000, "gpu": 80.0, "vram_mb": 3000, "rl": 9.0, "lan": 1, "wan": 20}
        return {"net": {"adapter": "Ethernet", "type": "ethernet"},
                "samples": [{**base, "at": now - 30, "cpu": 23.0, "procs": {"Discord.exe": 2.0}},
                            {**base, "at": now + 1, "cpu": 97.0, "procs": {"OneDrive.exe": 40.0}}]}


class TestEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "t.db")
        self.cfg = {"count_casual": True, "postgame_seconds": 25,
                    "overlays": {"ingame": True, "postgame": True, "session": True, "players": True}}
        self.e = Engine(self.store, RankTable(), self.cfg)
        self.e.on_log_event(LogEvent("account", {"id": ME_ID, "name": "DemoPlayer"}), False)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def queue(self, mu, playlist=11, party=1):
        self.e.on_log_event(LogEvent("mmr", {"mu": mu, "tier": 16, "playlist": playlist, "at": time.time(),
                                             "party_size": party}), False)

    def play(self, guid, winner, score):
        self.e.on_stats_event("MatchCreated", {"MatchGuid": guid})
        self.e.on_stats_event("UpdateState", upd(guid, ROSTER))
        self.e.on_stats_event("UpdateState", upd(guid, ROSTER, score))
        self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": winner})

    def test_layout_carries_the_common_style(self):
        self.cfg["overlay_style"] = "neon"
        self.cfg["overlays"] = {k: {"enabled": True, "anchor": "top-left", "x": 1, "y": 2, "scale": 1.0, "opacity": 0.8}
                                for k in ("ingame", "postgame", "players", "session")}
        layout = self.e.view()["layout"]
        self.assertEqual({L["style"] for L in layout.values()}, {"neon"})
        self.assertEqual(layout["players"]["opacity"], 0.8)

    def test_full_match_flow(self):
        self.queue(50.1456)  # 1103
        self.e.on_stats_event("UpdateState", upd("G1", ROSTER))
        v = self.e.view()
        self.assertTrue(v["visible"]["ingame"])
        self.assertEqual(v["playlist"]["name"], "2v2 classé")
        self.assertEqual(v["mmr"], 1103)
        self.assertEqual(v["rank"]["name"], "Champion I")

        self.e.on_stats_event("UpdateState", upd("G1", ROSTER, (3, 1)))
        self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": 0})
        v = self.e.view()
        self.assertTrue(v["visible"]["postgame"])
        self.assertFalse(v["visible"]["ingame"])
        pg = v["postgame"]
        self.assertEqual((pg["result"], pg["score_my"], pg["score_opp"]), ("W", 3, 1))
        self.assertEqual(pg["delta"], 9)  # estimation par défaut
        self.assertFalse(pg["exact"])

        # Recherche suivante : le log donne le vrai MMR -> l'estimation est corrigée
        self.queue(50.6)  # 1112
        pg = self.e.view()["postgame"]
        self.assertTrue(pg["exact"])
        self.assertEqual(pg["delta"], 9)
        self.assertEqual(pg["mmr_after"], 1112)
        self.assertEqual(self.e.view()["streak"], {"type": "W", "count": 1})
        self.assertEqual(self.e.view()["session"]["wins"], 1)

    def test_overtime_goal_score_fix(self):
        self.queue(50)
        self.e.on_stats_event("UpdateState", upd("G9", ROSTER, (2, 2), ot=True))
        self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": 1})
        pg = self.e.view()["postgame"]
        self.assertEqual((pg["result"], pg["score_my"], pg["score_opp"]), ("L", 2, 3))

    def test_streak_and_encounters(self):
        for i, (w, s) in enumerate([(0, (2, 0)), (1, (0, 1)), (1, (1, 4))]):
            self.queue(50 - i * 0.4)
            self.play(f"G{i}", w, s)
        v = self.e.view()
        self.assertEqual(v["streak"], {"type": "L", "count": 2})
        self.assertEqual((v["session"]["wins"], v["session"]["losses"]), (1, 2))

        self.queue(49)
        self.e.on_stats_event("MatchCreated", {"MatchGuid": "G-new"})
        self.e.on_stats_event("UpdateState", upd("G-new", ROSTER))
        self.e.set_players_key(True)
        v = self.e.view()
        self.assertTrue(v["visible"]["players"])
        rows = {r["name"]: r for r in v["players"]["rows"]}
        self.assertEqual(rows["Opp1"]["encounters"]["against"], 3)
        self.assertEqual(rows["Opp1"]["encounters"]["against_wins"], 1)
        self.assertEqual(rows["Mate"]["encounters"]["with"], 3)
        self.assertIsNone(rows["Opp1"]["mmr"])  # pas de serveur externe
        self.assertEqual(rows["DemoPlayer"]["mmr"], 1080)

    def test_party_mmr_ignored(self):
        self.queue(50.0)
        self.queue(70.0, party=2)
        self.assertEqual(self.e.view()["mmr"], 1100)

    def test_freeplay_without_confirmed_result_is_not_a_forfeit(self):
        self.queue(50)
        self.e.on_stats_event("UpdateState", upd("G1", ROSTER, (0, 2)))
        # Une sortie sans événement de résultat ne prouve pas un forfait.
        self.e.on_stats_event("UpdateState", upd("", [pl("DemoPlayer", ME, 0, 1)]))
        self.e.match["left_at"] -= 3
        self.e.tick()
        v = self.e.view()
        self.assertIsNone(v["postgame"]["result"])
        self.assertIsNone(v["postgame"]["delta"])
        self.assertEqual(v["session"]["losses"], 0)
        self.assertEqual(v["streak"], {"type": None, "count": 0})
        self.e.postgame_until = 0
        self.e.tick()
        self.e.on_stats_event("UpdateState", upd("", [pl("DemoPlayer", ME, 0, 1)]))
        v = self.e.view()
        self.assertEqual(v["phase"], "freeplay")
        self.assertTrue(v["visible"]["session"])

    def test_remote_mmr(self):
        self.queue(50)
        self.e.on_stats_event("UpdateState", upd("G1", ROSTER))
        self.e.on_remote_result({"epic:e1": {"2v2": {"mmr": 1180}, "1v1": {"mmr": 900}}}, None)
        self.e.set_players_key(True)
        rows = {r["name"]: r for r in self.e.view()["players"]["rows"]}
        self.assertEqual(rows["Opp1"]["mmr"], 1180)
        self.assertEqual(rows["Opp1"]["rank"]["name"], "Champion I")
        self.assertEqual(rows["Opp1"]["other_modes"], {"1v1": 900})

    def test_freeplay_session_then_match_and_postgame(self):
        self.e.on_stats_event("UpdateState", upd("", [pl("DemoPlayer", ME, 0, 1)]))
        self.assertTrue(self.e.view()["visible"]["session"])  # freeplay : session affichée d'office
        self.e.set_flag("session", True)
        self.queue(50)
        self.e.on_stats_event("UpdateState", upd("G1", ROSTER))
        self.assertTrue(self.e.view()["visible"]["ingame"])
        self.assertTrue(self.e.view()["visible"]["session"])
        self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": 0})
        self.assertTrue(self.e.view()["visible"]["postgame"])

    def test_empty_menu_state_and_leaving_freeplay_are_not_freeplay(self):
        self.e.on_stats_event("UpdateState", upd("", [pl("DemoPlayer", ME, 0, 1)]))
        self.assertEqual(self.e.phase, "freeplay")
        self.e.on_stats_event("UpdateState", upd("", []))
        self.assertEqual(self.e.phase, "idle")
        self.e.on_stats_event("UpdateState", upd("", [pl("DemoPlayer", ME, 0, 1)]))
        self.e.on_stats_event("MatchDestroyed", {})
        self.assertEqual(self.e.phase, "idle")

    def test_reset_session_clears_display_but_preserves_history_and_mmr(self):
        self.queue(50)
        self.play("before-reset", 0, (3, 2))
        self.queue(50.45)
        self.assertEqual(self.e.session_summary()["wins"], 1)
        matches = self.store.recent_matches(ME_ID)
        snapshots = self.store.mmr_history(ME_ID, 11)
        self.e.reset_session()
        v = self.e.view()
        self.assertEqual(v["session"], {"wins": 0, "losses": 0, "count": 0, "mmr_delta": 0})
        self.assertEqual(v["streak"], {"type": None, "count": 0})
        self.assertFalse(v["visible"]["postgame"])
        self.assertIsNone(v["postgame"])
        self.assertEqual(v["session_view"]["matches"], [])
        self.assertEqual(v["session_view"]["history"], [])
        self.assertEqual(v["mmr"], 1109)
        self.assertEqual(self.store.recent_matches(ME_ID), matches)
        self.assertEqual(self.store.mmr_history(ME_ID, 11), snapshots)
        self.queue(50.45)
        self.play("after-reset", 1, (1, 3))
        self.assertEqual(self.e.view()["session"]["losses"], 1)
        self.assertEqual(self.e.view()["session"]["wins"], 0)
        self.assertEqual(self.e.view()["streak"], {"type": "L", "count": 1})
        self.assertEqual(len(self.store.recent_matches(ME_ID)), 2)

    def test_reset_during_match_preserves_match_and_pending_corrections(self):
        self.queue(50)
        self.play("old", 0, (2, 1))
        pending = list(self.e._pending_exact)
        self.e.reset_session()
        self.assertEqual(self.e._pending_exact, pending)
        self.queue(50.45)
        self.assertTrue(self.store.recent_matches(ME_ID)[0]["mmr_exact"])
        self.assertEqual(self.e.view()["session"]["count"], 0)
        self.assertIsNone(self.e.view()["postgame"])
        self.e.on_stats_event("UpdateState", upd("active", ROSTER, (1, 0)))
        match = self.e.match
        self.e.reset_session()
        self.assertIs(self.e.match, match)
        self.assertEqual(self.e.phase, "match")
        self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": 0})
        self.assertEqual(self.e.view()["session"]["wins"], 1)

    def test_remote_requests_prioritize_opponents_and_retry_only_missing_players(self):
        class Remote:
            enabled = True

            def __init__(self):
                self.calls = []

            def request(self, ids, force=False, names=None):
                self.calls.append((ids, force))

        remote = self.e.remote = Remote()
        self.queue(50)
        self.e.on_stats_event("UpdateState", upd("G1", ROSTER))
        self.assertEqual(remote.calls[0][0], ["epic:e1", "psn:999", "steam:111", ME_ID])
        self.e.on_remote_result({"epic:e1": {"2v2": {"mmr": 1180}}}, None)
        self.e.match["players"]["psn:999"]["present"] = False
        for _ in range(3):
            self.e.match["remote_retry_at"] = 0
            self.e.tick()
        self.assertEqual(len(remote.calls), 3)  # appel initial et deux nouvelles tentatives
        self.assertEqual(set(remote.calls[1][0]), {ME_ID, "steam:111"})
        self.assertEqual(set(remote.calls[2][0]), {ME_ID, "steam:111"})
        self.assertFalse(remote.calls[1][1])

    def test_remote_retries_stop_on_rate_limit_and_after_match_end(self):
        class Remote:
            enabled = True

            def __init__(self):
                self.calls = []

            def request(self, ids, force=False, names=None):
                self.calls.append(ids)

        remote = self.e.remote = Remote()
        self.queue(50)
        self.e.on_stats_event("UpdateState", upd("G1", ROSTER))
        self.e.on_remote_result({}, "HTTP 429 · Limit")
        self.e.match["remote_retry_at"] = 0
        self.e.tick()
        self.assertEqual(len(remote.calls), 1)
        self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": 0})
        self.e.match["remote_retry_at"] = 0
        self.e.tick()
        self.assertEqual(len(remote.calls), 1)

    def test_casual_mmr_is_never_replaced_by_ranked_server_mmr(self):
        self.queue(64.1, playlist=2)  # 1382 casual
        self.play("casual", 0, (3, 2))
        self.e.mmr[2]["at"] = 0  # même si la valeur du log est ancienne
        self.e.on_remote_result({ME_ID: {"2v2": {"mmr": 1139}}}, None)
        v = self.e.view()
        self.assertEqual(v["mmr"], 1382)
        self.assertEqual(v["postgame"]["delta"], 9)
        self.assertFalse(v["postgame"]["exact"])
        self.assertEqual(self.store.last_snapshot(ME_ID, 2)["source"], "log")

    def test_server_result_must_be_plausible_for_the_finished_match(self):
        self.queue(50)
        self.play("ranked", 0, (3, 2))
        self.e.mmr[11]["at"] = 0
        for mmr in (850, 1091, 1100, float("nan")):
            self.e.on_remote_result({ME_ID: {"2v2": {"mmr": mmr}}}, None)
            self.assertFalse(self.e.last_finished["exact"])
            self.assertEqual(self.e.view()["mmr"], 1100)
        self.e.on_remote_result({ME_ID: {"2v2": {"mmr": 1109}}}, None)
        self.assertTrue(self.e.last_finished["exact"])
        self.assertEqual(self.e.view()["postgame"]["delta"], 9)

    def test_party_member_gets_own_mmr_from_remote_with_one_retry(self):
        # Un coéquipier lance les recherches : le log ne donne ni le mode ni ton MMR.
        calls = []

        class Remote:
            enabled = True

            def request(self, ids, force=False, names=None):
                calls.append((ids, force))

        self.queue(50)  # 1100, relevé lors d'une recherche précédente
        self.e.queued = None
        self.e.mmr[11]["at"] = 0
        self.e.remote = Remote()
        g = upd("G2", ROSTER, (3, 2))
        g["Game"]["PlaylistId"] = 11
        self.e.on_stats_event("MatchCreated", {"MatchGuid": "G2"})
        self.e.on_stats_event("UpdateState", g)
        self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": 0})
        self.assertEqual(self.e.last_finished["mmr_before"], 1100)
        calls.clear()
        self.e._remote_self_at = 1
        self.e.tick()
        self.assertEqual(calls, [([ME_ID], True)])
        self.e.on_remote_result({ME_ID: {"2v2": {"mmr": 1100}}}, None)  # source pas encore à jour
        self.assertFalse(self.e.last_finished["exact"])
        self.assertGreater(self.e._remote_self_at, time.time())
        self.e._remote_self_at = 1
        self.e.tick()
        self.assertEqual(len(calls), 2)
        self.e.on_remote_result({ME_ID: {"2v2": {"mmr": 1100}}}, None)
        self.assertEqual(self.e._remote_self_at, 0.0)  # un seul nouvel essai
        self.e.on_remote_result({ME_ID: {"2v2": {"mmr": 1110}}}, None)
        self.assertTrue(self.e.last_finished["exact"])
        self.assertEqual(self.e.mmr[11]["mmr"], 1110)

    def test_teammate_search_asks_own_mmr_once_and_join_gives_the_playlist(self):
        calls = []

        class Remote:
            enabled = True

            def request(self, ids, force=False, names=None):
                calls.append((ids, force))

        self.e.remote = Remote()
        self.e.on_log_event(LogEvent("party_search"), True)  # relecture du log au lancement : rien
        self.assertEqual(calls, [])
        for _ in range(3):  # le jeu écrit la ligne plusieurs fois par recherche
            self.e.on_log_event(LogEvent("party_search"), False)
        self.assertEqual(calls, [([ME_ID], True)])
        self.e.on_log_event(LogEvent("join", {"playlist": 11}), False)
        self.e.on_stats_event("UpdateState", upd("G1", ROSTER))  # sans PlaylistId dans l'état
        self.assertEqual(self.e.match["playlist"], 11)
        self.assertTrue(self.e.match["ranked"])

    def test_join_keeps_the_leaders_own_search(self):
        self.queue(50)
        at = self.e.queued["at"]
        self.e.on_log_event(LogEvent("join", {"playlist": 11}), False)
        self.assertEqual(self.e.queued["at"], at)

    def test_party_leader_search_also_asks_own_mmr(self):
        calls = []

        class Remote:
            enabled = True

            def request(self, ids, force=False, names=None):
                calls.append((ids, force))

        self.e.remote = Remote()
        self.queue(55, party=2)
        self.assertEqual(calls, [([ME_ID], True)])

    def test_new_match_server_value_does_not_correct_previous_match(self):
        self.queue(50)
        self.play("first", 0, (3, 2))
        self.queue(50, party=2)
        self.e.on_stats_event("UpdateState", upd("next", ROSTER))
        self.e.on_remote_result({ME_ID: {"2v2": {"mmr": 1127}}}, None)
        self.assertFalse(self.e.last_finished["exact"])
        self.assertEqual(self.e.last_finished["mmr_after"], 1109)
        self.assertEqual(self.e.match["mmr_before"], 1100)

    def test_winner_in_update_finishes_match_without_matchended(self):
        self.queue(50)
        d = upd("won", ROSTER, (5, 3))
        d["Game"].update(bHasWinner=True, Winner="Blue")
        d["Game"]["Teams"][0]["Name"] = "Blue"
        d["Game"]["Teams"][1]["Name"] = "Orange"
        self.e.on_stats_event("UpdateState", d)
        self.e.on_stats_event("MatchDestroyed", {"MatchGuid": "won"})
        self.assertEqual(self.e.last_finished["result"], "W")
        self.assertEqual(self.e.view()["session"]["losses"], 0)

    def test_late_matchended_after_leaving_is_kept(self):
        self.queue(50)
        self.e.on_stats_event("UpdateState", upd("late", ROSTER, (5, 3)))
        self.e.on_stats_event("MatchDestroyed", {"MatchGuid": "late"})
        self.assertIsNone(self.e.last_finished)
        self.e.on_stats_event("UpdateState", upd("", [pl("DemoPlayer", ME, 0, 1)]))
        self.e.on_stats_event("MatchEnded", {"MatchGuid": "late", "WinnerTeamNum": 0})
        self.assertEqual(self.e.last_finished["result"], "W")
        self.assertEqual(self.e.view()["session"]["wins"], 1)

    def test_podium_and_duplicate_updates_do_not_create_another_match(self):
        self.queue(50)
        self.e.on_stats_event("UpdateState", upd("podium", ROSTER, (5, 3)))
        self.e.on_stats_event("PodiumStart", {"MatchGuid": "podium"})
        self.e.postgame_until = 0
        self.e.tick()
        self.e.on_stats_event("MatchCreated", {"MatchGuid": "podium"})
        self.e.on_stats_event("UpdateState", upd("podium", ROSTER, (5, 3)))
        self.e.on_stats_event("MatchDestroyed", {"MatchGuid": "podium"})
        self.assertIsNone(self.e.match)
        self.assertEqual(self.e.last_finished["result"], "W")
        self.assertEqual(len(self.store.recent_matches(ME_ID)), 1)

    def test_stale_events_do_not_finish_the_new_match(self):
        self.queue(50)
        self.e.on_stats_event("UpdateState", upd("current", ROSTER))
        self.e.on_stats_event("MatchEnded", {"MatchGuid": "old", "WinnerTeamNum": 1})
        self.e.on_stats_event("MatchDestroyed", {"MatchGuid": "old"})
        self.assertFalse(self.e.match["ended"])
        self.assertNotIn("left_at", self.e.match)

    def test_api_playlist_overrides_stale_queue(self):
        self.queue(50, playlist=11)
        self.queue(64.1, playlist=2)
        d = upd("actual-ranked", ROSTER)
        d["Game"]["PlaylistId"] = 11
        self.e.on_stats_event("UpdateState", d)
        self.assertEqual(self.e.match["playlist"], 11)
        self.assertEqual(self.e.match["mmr_before"], 1100)

    def test_old_log_mmr_cannot_correct_a_finished_match(self):
        self.queue(50)
        self.play("ranked", 0, (3, 2))
        self.e.on_log_event(LogEvent("mmr", {"mu": 39, "playlist": 11,
                                             "at": self.e.last_finished["ended_at"] - 10}), False)
        self.assertFalse(self.e.last_finished["exact"])

    def test_opponent_rank_always_uses_ranked_doubles(self):
        for playlist in (10, 11, 13, 2, None):
            with self.subTest(playlist=playlist):
                self.e.match = None
                self.e.queued = None
                if playlist is not None:
                    self.queue(50, playlist=playlist)
                self.e.on_stats_event("UpdateState", upd(f"G-{playlist}", ROSTER))
                self.e.on_remote_result({"epic:e1": {
                    "2v2": {"mmr": 1139, "tier": "Champion I", "division": "Division III"},
                    "1v1": {"mmr": 740, "tier": "Platinum III", "division": "Division I"},
                    "3v3": {"mmr": 795, "tier": "Platinum III", "division": "Division II"},
                }}, None)
                view = self.e.view()
                rows = {r["name"]: r for r in view["players"]["rows"]}
                opp = rows["Opp1"]
                self.assertEqual(opp["mmr"], 1139)
                self.assertEqual((opp["rank"]["name"], opp["rank"]["division"]), ("Champion I", "III"))
                self.assertTrue(opp["rank"]["exact"])
                self.assertEqual(opp["rank_mode"], "2v2")
                self.assertEqual(opp["other_modes"], {"1v1": 740, "3v3": 795})
                self.assertEqual(view["ingame"]["playlist"]["id"], playlist)
                self.assertEqual(rows["DemoPlayer"]["rank_mode"], "2v2")
                # La même sélection reste active après la fin de partie.
                self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": 0})
                opp = next(r for r in self.e.view()["players"]["rows"] if r["name"] == "Opp1")
                self.assertEqual(opp["mmr"], 1139)
                self.assertEqual(opp["rank"]["division"], "III")

    def test_missing_opponent_doubles_rank_does_not_use_another_mode(self):
        self.queue(50, playlist=10)
        self.e.on_stats_event("UpdateState", upd("G1", ROSTER))
        self.e.on_remote_result({"epic:e1": {"1v1": {"mmr": 900}}}, None)
        opp = next(r for r in self.e.view()["players"]["rows"] if r["name"] == "Opp1")
        self.assertIsNone(opp["mmr"])
        self.assertIsNone(opp["rank"])
        self.assertEqual(opp["rank_mode"], "2v2")
        self.assertEqual(opp["other_modes"], {"1v1": 900})

    def test_all_four_players_show_doubles_ranks_in_casual(self):
        self.queue(64.1, playlist=2)  # notre vrai MMR casual est 1382
        self.e.on_stats_event("UpdateState", upd("casual", ROSTER))
        ratings = {ME_ID: 1139, "steam:111": 1200, "epic:e1": 1180, "psn:999": 1140}
        self.e.on_remote_result({pid: {
            "2v2": {"mmr": mmr, "tier": "Champion I", "division": "Division III"},
            "1v1": {"mmr": 700}, "3v3": {"mmr": 800},
        } for pid, mmr in ratings.items()}, None)
        v = self.e.view()
        rows = {r["name"]: r for r in v["players"]["rows"]}
        for name, mmr in (("DemoPlayer", 1139), ("Mate", 1200), ("Opp1", 1180), ("Opp2", 1140)):
            with self.subTest(player=name):
                self.assertEqual(rows[name]["mmr"], mmr)
                self.assertEqual(rows[name]["rank_mode"], "2v2")
                self.assertEqual(rows[name]["rank"]["name"], "Champion I")
                self.assertEqual(rows[name]["rank"]["division"], "III")
                self.assertTrue(rows[name]["rank"]["exact"])
        self.assertEqual(v["mmr"], 1382)
        self.assertEqual(self.e.match["mmr_before"], 1382)
        self.assertEqual(self.e.mmr[11]["mmr"], 1139)
        self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": 0})
        self.assertEqual(self.e.view()["postgame"]["delta"], 9)

    def test_own_player_row_uses_doubles_log_in_another_mode(self):
        self.queue(50.1456, playlist=11)
        self.queue(64.1, playlist=2)
        self.e.on_stats_event("UpdateState", upd("casual", ROSTER))
        me = next(r for r in self.e.view()["players"]["rows"] if r["is_me"])
        self.assertEqual(me["mmr"], 1103)
        self.assertEqual(me["rank"]["name"], "Champion I")
        self.assertEqual(self.e.view()["mmr"], 1382)

    def test_each_match_remembers_solo_or_party(self):
        self.queue(50.1456, party=1)
        self.play("solo", 0, (1, 0))
        self.queue(50.1456, party=2)
        self.play("duo", 0, (1, 0))
        self.e.on_log_event(LogEvent("party_search"), False)  # recherche lancée par un coéquipier
        self.e.on_log_event(LogEvent("join", {"playlist": 11}), False)
        self.play("pote", 0, (1, 0))
        self.play("privee", 0, (1, 0))  # aucune recherche avant : inconnu
        rows = self.store.db.execute("SELECT guid, party_size FROM matches ORDER BY id").fetchall()
        self.assertEqual([tuple(r) for r in rows], [("solo", 1), ("duo", 2), ("pote", 0), ("privee", None)])

    def test_each_match_keeps_its_lag_measures_without_showing_them(self):
        probe = FakeProbe()
        self.e.probe = probe
        for i in range(6):
            self.store.add_region_ping("EU", 24.0, time.time() - 3600 + i)
        self.e.on_log_event(LogEvent("ping", {"region": "EU", "ms": 48.0}), False)
        self.queue(50.1456)
        self.e.on_hitch(0.3)  # hors partie : ignoré
        self.e.on_stats_event("UpdateState", upd("lag", ROSTER))
        self.assertEqual(probe.calls, ["begin"])
        for sec in (0.2, 0.62):
            self.e.on_hitch(sec)
        self.e.on_stats_event("MatchEnded", {"WinnerTeamNum": 1})
        self.assertEqual(probe.calls, ["begin", "end"])
        self.assertNotIn("lag", self.e.view()["postgame"])  # rien à l'écran : tout va dans le rapport
        self.e.on_log_event(LogEvent("disconnect"), False)  # lue juste après la fin
        (row,) = self.store.match_health()
        self.assertEqual((row["result"], row["score_my"], row["offline"]), ("L", 0, 0))
        d = row["data"]
        self.assertEqual([h["ms"] for h in d["hitches"]], [200, 620])
        self.assertEqual(d["hitches"][1]["cpu"], 97.0)  # la mesure de la seconde du figeage
        self.assertEqual(d["mm_ping"], {"region": "EU", "ms": 48.0, "usual": 24.0})
        self.assertEqual(d["disconnects"], 1)
        self.assertEqual(d["system"]["cpu"], {"avg": 60.0, "max": 97.0})
        # Les mesures brutes de chaque seconde sont gardées à côté du bilan
        raw = self.store.match_samples([row["id"]])[row["id"]]
        self.assertEqual([s["cpu"] for s in raw["samples"]], [23.0, 97.0])
        self.assertEqual([h["sec"] for h in raw["hitches"]], [0.2, 0.62])
        self.assertEqual(raw["net"]["type"], "ethernet")
        # Partie coupée avant la fin, sans nouvelle recherche : gardée quand même pour le rapport
        self.e.on_stats_event("UpdateState", upd("coupee", ROSTER))
        self.e.on_log_event(LogEvent("disconnect"), False)
        self.e.on_stats_event("MatchDestroyed", {"MatchGuid": "coupee"})
        self.e.match["left_at"] -= 5
        self.e.tick()
        row = self.store.match_health()[-1]
        self.assertEqual((row["result"], row["match_id"], row["data"]["disconnects"]), (None, None, 1))
        self.assertIsNone(row["data"]["mm_ping"])

    def test_old_log_pings_are_not_recorded(self):
        self.e.on_log_event(LogEvent("ping", {"region": "EU", "ms": 90.0}), True)
        self.e.on_log_event(LogEvent("ping", {"region": "EU", "ms": 90.0}), False)
        self.assertIsNone(self.e.last_ping["usual"])
        self.assertIsNone(self.store.usual_ping(2))

    def test_mate_without_doubles_rank_does_not_borrow_casual_or_other_rank(self):
        self.queue(64.1, playlist=2)
        self.e.on_stats_event("UpdateState", upd("casual", ROSTER))
        self.e.on_remote_result({"steam:111": {"1v1": {"mmr": 700}}}, None)
        mate = next(r for r in self.e.view()["players"]["rows"] if r["name"] == "Mate")
        self.assertIsNone(mate["mmr"])
        self.assertIsNone(mate["rank"])


if __name__ == "__main__":
    unittest.main()
