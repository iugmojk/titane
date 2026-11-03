import shutil
import subprocess
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent / "statscore.test.js"


@unittest.skipUnless(shutil.which("node"), "Node.js absent : calculs du panneau de stats non testés")
class TestStatsCore(unittest.TestCase):
    def test_javascript_calculations(self):
        """Les calculs de web/statscore.js, testés par Node (tests/statscore.test.js)."""
        r = subprocess.run(["node", "--test", str(TESTS)], capture_output=True, text=True, encoding="utf-8",
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
