import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from rloverlay.remote_mmr import HttpError, RemoteMmr, fetch_players


class TestRemoteTransport(unittest.TestCase):
    def test_refuses_cleartext_before_any_request(self):
        with patch("rloverlay.remote_mmr._get_json") as get:
            with self.assertRaisesRegex(RuntimeError, "HTTPS"):
                fetch_players({"url": "http://mmr.example.org", "api_key": "cle-test"}, ["epic:abc"])
        get.assert_not_called()

    def test_refuses_credentials_in_url(self):
        with patch("rloverlay.remote_mmr._get_json") as get:
            with self.assertRaisesRegex(RuntimeError, "HTTPS"):
                fetch_players({"url": "https://user:pass@mmr.example.org"}, ["epic:abc"])
        get.assert_not_called()

    def test_does_not_follow_redirect(self):
        from rloverlay.remote_mmr import _NoRedirect

        self.assertIsNone(_NoRedirect().redirect_request(
            None, None, 301, "Moved", {}, "http://mmr.example.org"))


def profile(mmr=1139):
    return {"data": {"ranks": [{"playlistId": 11, "mmr": mmr}]}}


class TestProgressiveFetch(unittest.TestCase):
    def run_fetch(self, getter, ids, on_partial):
        result, errors = {}, []

        def run():
            try:
                result.update(fetch_players({"url": "https://test"}, ids, on_partial=on_partial))
            except Exception as error:
                errors.append(error)

        patcher = patch("rloverlay.remote_mmr._get_json", side_effect=getter)
        patcher.start()
        self.addCleanup(patcher.stop)
        worker = threading.Thread(target=run)
        worker.start()
        return worker, result, errors

    def test_batch_partial_is_published_before_slow_fallback(self):
        release, published = threading.Event(), threading.Event()

        def get(cfg, url):
            if "/players?" in url:
                return {"epic:fast": {"2v2": 1139}}
            self.assertTrue(release.wait(3))
            return profile(1200)

        worker, result, errors = self.run_fetch(
            get, ["epic:fast", "epic:slow"], lambda r: published.set() if "epic:fast" in r else None)
        try:
            self.assertTrue(published.wait(1))
            self.assertTrue(worker.is_alive())
        finally:
            release.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertFalse(errors)
        self.assertEqual(set(result), {"epic:fast", "epic:slow"})

    def test_slow_first_player_does_not_block_fast_second_player(self):
        release, published = threading.Event(), threading.Event()

        def get(cfg, url):
            if "/players?" in url:
                raise HttpError(502, "InvalidPlayer")
            if "/slow?" in url:
                self.assertTrue(release.wait(3))
            return profile()

        worker, result, errors = self.run_fetch(
            get, ["epic:slow", "epic:fast"], lambda r: published.set() if "epic:fast" in r else None)
        try:
            self.assertTrue(published.wait(1))
            self.assertTrue(worker.is_alive())
        finally:
            release.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertFalse(errors)
        self.assertEqual(len(result), 2)

    def test_concurrency_is_bounded_at_two(self):
        release, started = threading.Event(), threading.Event()
        lock = threading.Lock()
        active = peak = 0

        def get(cfg, url):
            nonlocal active, peak
            if "/players?" in url:
                raise HttpError(502, "InvalidPlayer")
            with lock:
                active += 1
                peak = max(peak, active)
                if active == 2:
                    started.set()
            try:
                self.assertTrue(release.wait(3))
                return profile()
            finally:
                with lock:
                    active -= 1

        worker, result, errors = self.run_fetch(get, [f"epic:{i}" for i in range(6)], lambda r: None)
        try:
            self.assertTrue(started.wait(1))
            self.assertEqual(peak, 2)
        finally:
            release.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertFalse(errors)
        self.assertEqual(peak, 2)
        self.assertEqual(len(result), 6)

    def test_rate_limit_does_not_trigger_individual_requests(self):
        with patch("rloverlay.remote_mmr._get_json", side_effect=HttpError(429, "Limit")) as get:
            with self.assertRaises(HttpError):
                fetch_players({"url": "https://test"}, ["epic:a", "epic:b"])
            self.assertEqual(get.call_count, 1)

    def test_invalid_single_json_keeps_other_players(self):
        def get(cfg, url):
            if "/players?" in url:
                raise HttpError(502, "InvalidPlayer")
            if "/bad?" in url:
                raise ValueError("invalid JSON")
            return profile()

        with patch("rloverlay.remote_mmr._get_json", side_effect=get):
            result = fetch_players({"url": "https://test"}, ["epic:bad", "epic:good"])
        self.assertEqual(set(result), {"epic:good"})


class TestRemoteScheduling(unittest.TestCase):
    def setUp(self):
        self.results = []
        self.remote = RemoteMmr({"enabled": True, "url": "https://test", "min_interval_sec": 0},
                                Path("unused.json"), lambda r, e: self.results.append((r, e)))

    def test_duplicate_requests_are_merged_and_order_is_preserved(self):
        self.remote.request(["epic:enemy", "epic:me", "epic:enemy"])
        self.remote.request(["epic:enemy", "epic:me"])
        self.assertEqual(self.remote._q.qsize(), 1)
        self.assertEqual(self.remote._q.get_nowait(), [("epic:enemy", False), ("epic:me", False)])

    def test_force_does_not_publish_old_cache_and_can_follow_inflight_fetch(self):
        self.remote._publish({"epic:me": {"2v2": {"mmr": 1100}}})
        self.results.clear()
        self.remote._inflight.add("epic:me")
        self.remote.request(["epic:me"], force=True)
        self.remote.request(["epic:me"], force=True)
        self.assertFalse(self.results)
        self.assertEqual(self.remote._q.qsize(), 1)
        self.assertEqual(self.remote._q.get_nowait(), [("epic:me", True)])

    def test_normal_request_does_not_duplicate_inflight_fetch(self):
        self.remote._inflight.add("epic:enemy")
        self.remote.request(["epic:enemy"])
        self.assertTrue(self.remote._q.empty())

    def test_force_upgrades_already_queued_request_despite_new_cache(self):
        self.remote.request(["epic:me"])
        self.remote._publish({"epic:me": {"2v2": {"mmr": 1100}}})
        self.remote.request(["epic:me"], force=True)
        self.assertEqual(self.remote._q.qsize(), 1)
        published = threading.Event()
        self.remote.on_result = lambda r, e: published.set()
        self.remote.sample_path = None
        with patch("rloverlay.remote_mmr._get_json", return_value={"epic:me": {"2v2": 1109}}) as get:
            self.remote.start()
            try:
                self.assertTrue(published.wait(1))
            finally:
                self.remote.stop()
                self.remote.join(3)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(self.remote._cache["epic:me"][1]["2v2"]["mmr"], 1109)

    def test_worker_publishes_and_stops_cleanly(self):
        published = threading.Event()
        self.remote.on_result = lambda r, e: published.set()
        self.remote.sample_path = None
        with patch("rloverlay.remote_mmr._get_json", return_value={"epic:enemy": {"2v2": 1139}}):
            self.remote.start()
            try:
                self.remote.request(["epic:enemy"])
                self.assertTrue(published.wait(1))
            finally:
                self.remote.stop()
                self.remote.join(3)
        self.assertFalse(self.remote.is_alive())
        self.assertEqual(self.remote._cache["epic:enemy"][1]["2v2"]["mmr"], 1139)


if __name__ == "__main__":
    unittest.main()
