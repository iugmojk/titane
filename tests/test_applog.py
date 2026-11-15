import logging
import unittest

from rloverlay import applog


class TestSwallowed(unittest.TestCase):
    def setUp(self):
        applog.reset_seen()

    def test_first_of_each_kind_only(self):
        with self.assertLogs("rloverlay", logging.WARNING) as cm:
            for _ in range(5):
                try:
                    raise OSError("Luma fermé")
                except OSError:
                    applog.swallowed("Musique")
            try:
                raise ValueError("JSON")
            except ValueError:
                applog.swallowed("Musique")
            applog.swallowed("MMR distant", RuntimeError("502"))
        self.assertEqual(len(cm.records), 3)
        self.assertIn("Luma fermé", cm.records[0].getMessage())
        self.assertIsNotNone(cm.records[0].exc_info)  # la pile est gardée


if __name__ == "__main__":
    unittest.main()
