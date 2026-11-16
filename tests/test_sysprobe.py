"""Tests des fonctions pures de sysprobe.py : bilan des échantillons, pings, lecture de netsh / powercfg et des
fichiers .ini du jeu. Aucune commande, aucun ping, aucun appel à Windows : subprocess est remplacé par des faux."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rloverlay import machineinfo, sysprobe, winprobe
from rloverlay.sysprobe import _ping_stat, _stat, _top, summarize

NETSH_FR = """
Il y a 1 interface sur le système :

    Nom                    : Wi-Fi
    Description            : Intel(R) Wi-Fi 6 AX201 160MHz
    État                   : connecté
    SSID                   : MaBox
    Type de réseau         : Infrastructure
    Type de radio          : 802.11ax
    Authentification       : WPA2-Personnel
    Bande                  : 5 GHz
    Canal                  : 36
    Réception (Mbits/s)    : 866,7
    Signal                 : 87%
    Profil                 : MaBox
"""

NETSH_EN = """
There is 1 interface on the system:

    Name                   : Wi-Fi
    State                  : connected
    SSID                   : MyBox
    Radio type             : 802.11n
    Band                   : 2.4 GHz
    Channel                : 6
    Signal                 : 64%
"""


def completed(text, encoding="cp850"):
    return mock.Mock(stdout=text.encode(encoding))


def sample(at, cpu=20.0, gpu=50.0, ram=60, avail=8000, vram=4000, rl=15.0, procs=None, **extra):
    return {"at": at, "cpu": cpu, "gpu": gpu, "ram": ram, "avail_mb": avail, "vram_mb": vram, "rl": rl,
            "procs": procs if procs is not None else {}, **extra}


class TestStat(unittest.TestCase):
    def test_average_and_max(self):
        self.assertEqual(_stat([10, 20, 30]), {"avg": 20.0, "max": 30})

    def test_none_values_ignored(self):
        self.assertEqual(_stat([None, 4.0, None, 6.0]), {"avg": 5.0, "max": 6.0})

    def test_nothing_to_measure(self):
        self.assertIsNone(_stat([]))
        self.assertIsNone(_stat([None, None]))
        self.assertIsNone(_stat(x for x in ()))

    def test_accepts_generators_and_rounds(self):
        self.assertEqual(_stat(x for x in (1, 2, 2)), {"avg": 1.7, "max": 2})


class TestPingStat(unittest.TestCase):
    def test_no_pings(self):
        self.assertIsNone(_ping_stat([]))

    def test_all_lost(self):
        self.assertEqual(_ping_stat([None, None, None]), {"sent": 3, "lost": 3})

    def test_loss_counting(self):
        r = _ping_stat([10, None, 12, None, None, 14])
        self.assertEqual((r["sent"], r["lost"]), (6, 3))
        self.assertEqual(r["avg"], 12.0)
        self.assertEqual(r["max"], 14)

    def test_jitter_is_mean_absolute_difference_of_consecutive_replies(self):
        self.assertEqual(_ping_stat([10, 20, 10, 30])["jitter"], round((10 + 10 + 20) / 3, 1))

    def test_jitter_skips_lost_packets(self):
        # 10 -> (perdu) -> 40 : pas de paire consécutive, donc pas de saut mesuré
        self.assertEqual(_ping_stat([10, None, 40])["jitter"], 0.0)
        # seule la paire 40 -> 42 compte
        self.assertEqual(_ping_stat([10, None, 40, 42])["jitter"], 2.0)

    def test_single_reply_has_zero_jitter(self):
        r = _ping_stat([25])
        self.assertEqual((r["jitter"], r["avg"], r["p95"], r["max"], r["lost"]), (0.0, 25.0, 25, 25, 0))

    def test_p95(self):
        r = _ping_stat(list(range(1, 101)))  # 1..100 ms
        self.assertEqual(r["p95"], 96)  # indice int(100 * 0.95) = 95 dans la liste triée
        self.assertEqual(r["max"], 100)
        self.assertEqual(_ping_stat([5, 1, 3])["p95"], 5)  # petit lot : le maximum, jamais hors de la liste

    def test_unsorted_input(self):
        r = _ping_stat([90, 10, 50, 30])
        self.assertEqual(r["max"], 90)
        self.assertEqual(r["avg"], 45.0)


class TestTop(unittest.TestCase):
    def test_sorted_and_limited(self):
        procs = {"a": 1.0, "b": 9.0, "c": 5.0, "d": 7.0}
        self.assertEqual(_top(procs), [["b", 9.0], ["d", 7.0], ["c", 5.0]])
        self.assertEqual(_top(procs, 1), [["b", 9.0]])
        self.assertEqual(_top({}), [])


class TestSummarize(unittest.TestCase):
    def test_nothing_captured(self):
        self.assertEqual(summarize(None, [], 0.0), {"hitches": []})
        self.assertEqual(summarize({"samples": [], "net": {}}, [], 0.0), {"hitches": []})
        self.assertEqual(summarize({}, [], 0.0), {"hitches": []})

    def test_system_aggregation(self):
        samples = [
            sample(100, cpu=10, gpu=40, ram=50, avail=9000, vram=3000, rl=10,
                   procs={"chrome.exe": 30.0, "tiny.exe": 0.4}, lan=2, wan=15, down_kbps=1000, up_kbps=100,
                   net_errors=0),
            sample(101, cpu=30, gpu=None, ram=70, avail=7000, vram=None, rl=20,
                   procs={"chrome.exe": 10.0, "spotify.exe": 12.0}, lan=None, wan=17, down_kbps=3000, up_kbps=300,
                   net_errors=2),
        ]
        r = summarize({"samples": samples, "net": {"adapter": "Ethernet", "type": "ethernet"}}, [], 99.0)
        s = r["system"]
        self.assertEqual(s["samples"], 2)
        self.assertEqual(s["cpu"], {"avg": 20.0, "max": 30})
        self.assertEqual(s["gpu"], {"avg": 40.0, "max": 40})  # None ignoré
        self.assertEqual(s["ram"], {"avg": 60.0, "max": 70})
        self.assertEqual(s["avail_mb_min"], 7000)
        self.assertEqual(s["vram_mb"], {"avg": 3000.0, "max": 3000})
        self.assertEqual(s["rl_cpu"], {"avg": 15.0, "max": 20})
        # moyenne calculée sur TOUS les échantillons (un processus absent compte pour 0), seuil avg >= 1 ou max >= 10
        self.assertEqual(s["top"], [{"name": "chrome.exe", "avg": 20.0, "max": 30.0},
                                    {"name": "spotify.exe", "avg": 6.0, "max": 12.0}])
        self.assertEqual(s["net"]["adapter"], "Ethernet")
        self.assertEqual(s["net"]["down_kbps"], {"avg": 2000.0, "max": 3000})
        self.assertEqual(s["net"]["up_kbps"], {"avg": 200.0, "max": 300})
        self.assertEqual(s["net"]["errors"], 2)
        self.assertEqual(s["ping_lan"], {"sent": 2, "lost": 1, "avg": 2.0, "p95": 2, "max": 2, "jitter": 0.0})
        self.assertEqual((s["ping_wan"]["sent"], s["ping_wan"]["jitter"]), (2, 2.0))

    def test_pings_absent_when_not_measured(self):
        r = summarize({"samples": [sample(1), sample(2)]}, [], 0.0)
        self.assertIsNone(r["system"]["ping_lan"])
        self.assertIsNone(r["system"]["ping_wan"])
        self.assertEqual(r["system"]["net"]["errors"], 0)
        self.assertIsNone(r["system"]["net"]["down_kbps"])

    def test_top_limited_to_six_and_quiet_processes_dropped(self):
        procs = {f"p{i}.exe": float(20 - i) for i in range(8)}
        procs["calme.exe"] = 0.9
        r = summarize({"samples": [sample(1, procs=procs)]}, [], 0.0)
        names = [t["name"] for t in r["system"]["top"]]
        self.assertEqual(names, [f"p{i}.exe" for i in range(6)])

    def test_hitch_takes_the_sample_where_it_started(self):
        samples = [sample(100, cpu=11, procs={"a.exe": 5.0}), sample(101, cpu=22, procs={"b.exe": 40.0, "c.exe": 1.0}),
                   sample(102, cpu=33)]
        hitches = [{"at": 101.6, "sec": 0.5}]  # commencé à 101,1 : première mesure à partir de là = celle de 102
        r = summarize({"samples": samples}, hitches, 90.0)
        h = r["hitches"][0]
        self.assertEqual((h["t"], h["ms"], h["cpu"]), (11.1, 500, 33))
        r = summarize({"samples": samples}, [{"at": 101.4, "sec": 0.4}], 90.0)  # commencé à 101,0 pile
        self.assertEqual(r["hitches"][0]["cpu"], 22)
        self.assertEqual(r["hitches"][0]["top"], [["b.exe", 40.0], ["c.exe", 1.0]])

    def test_hitch_after_last_sample_uses_last_sample(self):
        samples = [sample(100, cpu=11), sample(101, cpu=22)]
        r = summarize({"samples": samples}, [{"at": 200.0, "sec": 0.3}], 100.0)
        self.assertEqual(r["hitches"][0]["cpu"], 22)

    def test_hitch_without_samples_has_only_time_and_duration(self):
        r = summarize(None, [{"at": 10.0, "sec": 0.25}], 5.0)
        self.assertEqual(r["hitches"], [{"t": 4.8, "ms": 250}])  # 4,75 arrondi à 0,1 s
        self.assertNotIn("system", r)

    def test_hitch_fields_copied(self):
        samples = [sample(100, cpu=1, gpu=2, ram=3, rl=4, lan=5, wan=6, down_kbps=7)]
        h = summarize({"samples": samples}, [{"at": 100.5, "sec": 0.2}], 0.0)["hitches"][0]
        for k, v in (("cpu", 1), ("gpu", 2), ("ram", 3), ("rl", 4), ("lan", 5), ("wan", 6), ("down_kbps", 7)):
            self.assertEqual(h[k], v)

    def test_hitches_order_preserved(self):
        r = summarize({"samples": [sample(1)]}, [{"at": 5.0, "sec": 0.2}, {"at": 3.0, "sec": 0.2}], 0.0)
        self.assertEqual([h["t"] for h in r["hitches"]], [4.8, 2.8])


class TestWifi(unittest.TestCase):
    def wifi(self, text, **kw):
        with mock.patch.object(winprobe.subprocess, "run", return_value=completed(text, **kw)) as run:
            out = sysprobe.wifi()
        return out, run

    def test_french_output(self):
        out, run = self.wifi(NETSH_FR)
        self.assertEqual(out, {"signal": 87, "channel": 36, "band": "5 GHz", "radio": "802.11ax"})
        self.assertEqual(run.call_args[0][0], ["netsh", "wlan", "show", "interfaces"])  # lecture seule

    def test_english_output(self):
        out, _ = self.wifi(NETSH_EN)
        self.assertEqual(out, {"signal": 64, "channel": 6, "band": "2.4 GHz", "radio": "802.11n"})

    def test_band_guessed_from_channel_when_missing(self):
        out, _ = self.wifi("    Canal                  : 11\n    Signal                 : 50%\n")
        self.assertEqual(out, {"signal": 50, "channel": 11, "band": "2,4 GHz"})
        out, _ = self.wifi("    Channel                : 100\n")
        self.assertEqual(out["band"], "5 GHz ou plus")
        out, _ = self.wifi("    Channel                : 14\n")
        self.assertEqual(out["band"], "2,4 GHz")  # le canal 14 reste en 2,4 GHz

    def test_not_connected_or_unrelated_output(self):
        for text in ("", "Le service Configuration automatique WLAN (wlansvc) n'est pas en cours d'exécution.\n",
                     "The Wireless AutoConfig Service (wlansvc) is not running.\n"):
            self.assertEqual(self.wifi(text)[0], {}, text)

    def test_undecodable_bytes_do_not_crash(self):
        with mock.patch.object(winprobe.subprocess, "run", return_value=mock.Mock(stdout=b"\xff\xfe\n Signal : 70%\n")):
            self.assertEqual(sysprobe.wifi(), {"signal": 70})

    def test_first_interface_wins(self):
        out, _ = self.wifi(NETSH_EN + "\n    Name : Wi-Fi 2\n    Signal                 : 10%\n")
        self.assertEqual(out["signal"], 64)

    def test_command_failure(self):
        for exc in (OSError("netsh introuvable"), subprocess.TimeoutExpired("netsh", 5), subprocess.SubprocessError()):
            with mock.patch.object(winprobe.subprocess, "run", side_effect=exc):
                self.assertEqual(sysprobe.wifi(), {}, repr(exc))


class TestPowerPlan(unittest.TestCase):
    def plan(self, text):
        with mock.patch.object(machineinfo.subprocess, "run", return_value=completed(text)) as run:
            out = sysprobe._power_plan()
        self.assertEqual(run.call_args[0][0], ["powercfg", "/getactivescheme"])
        return out

    def test_french_and_english(self):
        self.assertEqual(self.plan("GUID du modèle de gestion de l'alimentation : "
                                   "381b4222-f694-41f0-9685-ff5bb260df2e  (Utilisation normale)\n"),
                         "Utilisation normale")
        self.assertEqual(self.plan("Power Scheme GUID: 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c  (High performance)\n"),
                         "High performance")

    def test_unrecognised_output(self):
        self.assertIsNone(self.plan(""))

    def test_command_failure(self):
        with mock.patch.object(machineinfo.subprocess, "run", side_effect=OSError):
            self.assertIsNone(sysprobe._power_plan())


class TestRlSettings(unittest.TestCase):
    INI = ("[Engine.Foo]\nResX=1\n\n[SystemSettings]\nResX=1920\nResY = 1080\nUseVsync=False\nCustomFPS=240\n"
           "Inconnu=oui\nMotionBlur=False\n\n[Autre]\nResX=640\n")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_no_directory(self):
        self.assertEqual(sysprobe.rl_settings(None), {})

    def test_empty_directory(self):
        self.assertEqual(sysprobe.rl_settings(self.dir), {})

    def test_reads_only_known_keys_of_system_settings(self):
        (self.dir / "TASystemSettings.ini").write_text(self.INI, encoding="utf-8")
        self.assertEqual(sysprobe.rl_settings(self.dir), {"ResX": "1920", "ResY": "1080", "UseVsync": "False",
                                                          "CustomFPS": "240", "MotionBlur": "False"})

    def test_ini_without_system_settings_section(self):
        (self.dir / "TASystemSettings.ini").write_text("[Autre]\nResX=1\n", encoding="utf-8")
        self.assertEqual(sysprobe.rl_settings(self.dir), {})

    def test_crlf_line_endings(self):
        (self.dir / "TASystemSettings.ini").write_bytes(b"[SystemSettings]\r\nResX=800\r\nResY=600\r\n")
        self.assertEqual(sysprobe.rl_settings(self.dir), {"ResX": "800", "ResY": "600"})

    def test_packet_send_rate(self):
        (self.dir / "TAStatsAPI.ini").write_text("[TAGame.MatchStatsExporter_TA]\nPort=49123\nPacketSendRate = 30\n")
        self.assertEqual(sysprobe.rl_settings(self.dir), {"PacketSendRate": 30})

    def test_both_files(self):
        (self.dir / "TASystemSettings.ini").write_text(self.INI, encoding="utf-8")
        (self.dir / "TAStatsAPI.ini").write_text("PacketSendRate=60\n")
        r = sysprobe.rl_settings(self.dir)
        self.assertEqual((r["ResX"], r["PacketSendRate"]), ("1920", 60))

    def test_stats_ini_without_rate(self):
        (self.dir / "TAStatsAPI.ini").write_text("Port=49123\n")
        self.assertEqual(sysprobe.rl_settings(self.dir), {})


class TestIpv4(unittest.TestCase):
    def test_little_endian_as_expected_by_iphlpapi(self):
        self.assertEqual(sysprobe._ipv4("1.1.1.1"), 0x01010101)
        self.assertEqual(sysprobe._ipv4("192.168.1.1"), 0x0101A8C0)
        self.assertEqual(sysprobe._ipv4("0.0.0.0"), 0)

    def test_invalid_address(self):
        with self.assertRaises(OSError):
            sysprobe._ipv4("pas une ip")


if __name__ == "__main__":
    unittest.main()
