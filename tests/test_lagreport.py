import ctypes
import sys
import time
import unittest

from rloverlay import sysprobe
from rloverlay.lagreport import build_report
from rloverlay.sysprobe import summarize

T0 = 1_800_000_000.0


def sample(t, cpu, procs, lan=1, wan=20, **kw):
    return {"at": T0 + t, "cpu": cpu, "ram": 55, "avail_mb": 9000, "gpu": 70.0, "vram_mb": 2500, "rl": 8.0,
            "procs": procs, "down_kbps": 300, "up_kbps": 90, "net_errors": 0, "lan": lan, "wan": wan, **kw}


class TestSummary(unittest.TestCase):
    def test_pings_processes_and_hitch_context(self):
        cap = {"net": {"adapter": "Wi-Fi", "type": "wifi", "signal": 61},
               "samples": [sample(1, 20.0, {"Discord.exe": 1.5}), sample(2, 25.0, {"Discord.exe": 1.5}, lan=None),
                           sample(3, 99.0, {"OneDrive.exe": 45.0, "Discord.exe": 1.0}, wan=180),
                           sample(4, 30.0, {}, lan=3, wan=24)]}
        s = summarize(cap, [{"at": T0 + 3.4, "sec": 0.9}], T0)
        (h,) = s["hitches"]
        self.assertEqual((h["t"], h["ms"], h["cpu"], h["wan"]), (2.5, 900, 99.0, 180))
        self.assertEqual(h["top"][0], ["OneDrive.exe", 45.0])
        sy = s["system"]
        self.assertEqual(sy["ping_lan"], {"sent": 4, "lost": 1, "avg": 1.7, "p95": 3, "max": 3, "jitter": 2.0})
        self.assertEqual(sy["ping_wan"]["max"], 180)
        self.assertEqual(sy["net"]["signal"], 61)
        self.assertEqual(sy["net"]["down_kbps"], {"avg": 300.0, "max": 300})
        self.assertEqual([p["name"] for p in sy["top"]], ["OneDrive.exe", "Discord.exe"])

    def test_no_capture_keeps_the_hitches(self):
        s = summarize(None, [{"at": T0 + 10, "sec": 0.2}], T0)
        self.assertEqual(s, {"hitches": [{"t": 9.8, "ms": 200}]})


MACHINE = {"windows": "Windows 11 Pro 25H2", "cpu": "Un processeur", "threads": 16, "ram_mb": 32768,
           "gpus": [{"name": "Une carte", "driver": "1.2", "driver_date": "1-2-2026", "vram_mb": 8192}],
           "power_plan": "Utilisation normale", "game_mode": None, "gpu_scheduling": True,
           "background_recording": 1, "game_dvr": 1,
           "network": {"adapter": "Wi-Fi", "description": "Carte Wi-Fi", "type": "wifi", "link_mbps": 866,
                       "signal": 61, "channel": 6, "band": "2,4 GHz"},
           "rocket_league": {"ResX": "1920", "UseVsync": "False", "PacketSendRate": 30}}


class TestReport(unittest.TestCase):
    def test_report_reads_for_an_ai(self):
        cap = {"net": MACHINE["network"], "samples": [sample(1, 40.0, {"OneDrive.exe": 30.0}),
                                                      sample(2, 99.0, {"OneDrive.exe": 50.0}, lan=None)]}
        data = {**summarize(cap, [{"at": T0 + 1.5, "sec": 0.7}], T0), "disconnects": 1,
                "mm_ping": {"region": "EU", "ms": 48.0, "usual": 24.0}}
        rows = [{"started_at": T0, "ended_at": T0 + 330, "playlist": 11, "result": "L", "offline": 0,
                 "score_my": 1, "score_opp": 3, "data": data},
                {"started_at": T0 + 600, "ended_at": T0 + 900, "playlist": 11, "result": None, "offline": 0,
                 "score_my": None, "score_opp": None, "data": {"hitches": [], "disconnects": 0, "mm_ping": None}}]
        md = build_report(rows, MACHINE, now=T0 + 1000)
        for part in ("## Consigne pour l'IA", "## Machine", "## En bref", "## Parties", "## Figeages",
                     "enregistrement en arrière-plan activé", "signal 61 %", "canal 6", "2,4 GHz",
                     "| OneDrive.exe |", "défaite 1-3", "5:30", "fin non vue", "700 ms", "EU 48 ms (habituel 24)",
                     "pertes 50,0 %", "PacketSendRate=30"):
            self.assertIn(part, md)
        self.assertNotIn("None", md)

    def test_empty_report(self):
        md = build_report([], MACHINE, now=T0)
        self.assertIn("aucune partie mesurée", md)
        self.assertNotIn("## Figeages", md)


@unittest.skipUnless(sys.platform == "win32", "lectures Windows")
class TestWindowsReads(unittest.TestCase):
    def test_structures_and_reads(self):
        self.assertEqual(ctypes.sizeof(sysprobe.MIB_IF_ROW2), 1352)  # taille de netioapi.h
        times = sysprobe.ProcessTimes().read()
        self.assertTrue(any(n.lower().startswith("python") for n in times))
        idle, total = sysprobe.system_times()
        self.assertGreater(total, idle)
        s = sysprobe.Sampler(ping=False)  # pas de réseau dans les tests
        s.sample()
        time.sleep(0.2)
        x = s.sample()
        s.close()
        self.assertTrue(0 <= x["cpu"] <= 100)
        self.assertNotIn("lan", x)


if __name__ == "__main__":
    unittest.main()
