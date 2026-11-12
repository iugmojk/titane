import shutil
import subprocess
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# statscore.test.js, plus un fichier par fonction ajoutée au panneau (web/extras/)
TESTS = sorted(HERE.glob("*.test.js"))


@unittest.skipUnless(shutil.which("node"), "Node.js absent : calculs du panneau de stats non testés")
class TestStatsCore(unittest.TestCase):
    def test_javascript_calculations(self):
        """Les calculs de web/statscore.js et de web/extras/, testés par Node (tests/*.test.js)."""
        r = subprocess.run(["node", "--test", *map(str, TESTS)], capture_output=True, text=True, encoding="utf-8",
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
