"""Tests de l'API de stats : découpage du flux JSON, enveloppes, mesure des figeages et client TCP de bout en bout."""

import codecs
import json
import socket
import time
import unittest
from unittest import mock

from rloverlay.statsapi import (HITCH_SEC, PAUSE_SEC, GapMeter, JsonStreamFramer, StatsApiClient,
                                decode_envelope)


def envelope(event, data=None):
    """Un message tel que l'envoie le jeu : Data est un JSON encodé en chaîne."""
    return json.dumps({"Event": event, "Data": json.dumps(data if data is not None else {}, ensure_ascii=False)},
                      ensure_ascii=False)


class TestFramer(unittest.TestCase):
    def test_concatenated_objects_in_one_chunk(self):
        got = JsonStreamFramer().feed('{"a": 1}{"b": 2}\n{"c": 3}')
        self.assertEqual(got, [{"a": 1}, {"b": 2}, {"c": 3}])

    def test_split_at_every_position(self):
        """Quel que soit l'endroit de la coupure, on retrouve les mêmes objets, une seule fois chacun."""
        raw = envelope("UpdateState", {"Players": [{"Name": "x"}]}) + envelope("MatchEnded", {"WinnerTeamNum": 1})
        expected = JsonStreamFramer().feed(raw)
        self.assertEqual(len(expected), 2)
        for cut in range(1, len(raw)):
            f = JsonStreamFramer()
            self.assertEqual(f.feed(raw[:cut]) + f.feed(raw[cut:]), expected, f"coupure en {cut}")

    def test_one_char_at_a_time(self):
        raw = '{"a": "}{"}{"b": [1, 2]}'
        f = JsonStreamFramer()
        got = []
        for ch in raw:
            got += f.feed(ch)
        self.assertEqual(got, [{"a": "}{"}, {"b": [1, 2]}])

    def test_braces_inside_strings(self):
        value = '}{ "{" \\ }'
        raw = json.dumps({"Name": value, "Data": '{"x": {'}) + '{"ok": true}'
        self.assertEqual(JsonStreamFramer().feed(raw), [{"Name": value, "Data": '{"x": {'}, {"ok": True}])

    def test_garbage_between_objects_is_skipped(self):
        self.assertEqual(JsonStreamFramer().feed('xx\r\n{"a": 1} ??? {"b": 2}'), [{"a": 1}, {"b": 2}])

    def test_empty_and_no_brace(self):
        f = JsonStreamFramer()
        self.assertEqual(f.feed(""), [])
        self.assertEqual(f.feed("pas de json ici"), [])
        self.assertEqual(f._buf, "")  # rien ne s'accumule sans accolade

    def test_incomplete_object_waits_for_the_rest(self):
        f = JsonStreamFramer()
        self.assertEqual(f.feed('{"a": [1, 2'), [])
        self.assertEqual(f.feed(', 3]}'), [{"a": [1, 2, 3]}])
        self.assertEqual(f._buf, "")

    def test_utf8_multibyte_split_with_incremental_decoder(self):
        """Comme dans _read_loop : le décodeur incrémental garde les octets d'un caractère coupé."""
        raw = (envelope("UpdateState", {"Name": "Élodie ☃ 日本 😀"}) + envelope("MatchEnded")).encode("utf-8")
        for cut in range(1, len(raw)):
            dec, f = codecs.getincrementaldecoder("utf-8")(errors="replace"), JsonStreamFramer()
            got = f.feed(dec.decode(raw[:cut])) + f.feed(dec.decode(raw[cut:]))
            envs = [decode_envelope(o) for o in got]
            self.assertEqual([e[0] for e in envs], ["UpdateState", "MatchEnded"], f"coupure en {cut}")
            self.assertEqual(envs[0][1], {"Name": "Élodie ☃ 日本 😀"}, f"coupure en {cut}")

    def test_oversized_corrupt_object_resynchronises(self):
        """Un objet corrompu de plus de 4 Mo est abandonné, l'objet valide qui suit est rendu."""
        f = JsonStreamFramer()
        self.assertEqual(f.feed('{"a": ' + "x" * 4_000_100), [])
        self.assertEqual(f.feed('{"ok": 1}'), [{"ok": 1}])

    def test_any_cut_of_a_rich_object_waits_for_the_rest(self):
        """Littéraux, nombres décimaux et à exposant, échappements \\u, accolades dans les chaînes :
        une coupure n'importe où ne doit jamais faire passer l'objet pour invalide."""
        text = ('{"t": true, "f": false, "n": null, "x": -12.5e-3, "y": 1E+2, '
                '"s": "é\\u00e9 \\"{\\"", "l": [0, -0.0, {"z": "}"}]}')
        expected = json.loads(text)
        for cut in range(1, len(text)):
            f = JsonStreamFramer()
            self.assertEqual(f.feed(text[:cut]), [], cut)
            self.assertEqual(f.feed(text[cut:] + text), [expected, expected], cut)

    def test_stray_brace_does_not_swallow_following_object(self):
        """Accolade parasite : on saute au prochain "{" sans attendre 4 Mo."""
        self.assertEqual(JsonStreamFramer().feed('{oops {"a": 1}'), [{"a": 1}])


class TestDecodeEnvelope(unittest.TestCase):
    def test_nominal(self):
        self.assertEqual(decode_envelope({"Event": "X", "Data": '{"a": 1}'}), ("X", {"a": 1}))

    def test_data_already_a_dict(self):
        self.assertEqual(decode_envelope({"Event": "X", "Data": {"a": 1}}), ("X", {"a": 1}))

    def test_missing_or_null_data(self):
        self.assertEqual(decode_envelope({"Event": "X"}), ("X", {}))
        self.assertEqual(decode_envelope({"Event": "X", "Data": None}), ("X", {}))

    def test_invalid_data_string_kept_raw(self):
        self.assertEqual(decode_envelope({"Event": "X", "Data": "pas du json"}), ("X", {"raw": "pas du json"}))

    def test_non_dict_data_wrapped(self):
        self.assertEqual(decode_envelope({"Event": "X", "Data": "[1, 2]"}), ("X", {"value": [1, 2]}))
        self.assertEqual(decode_envelope({"Event": "X", "Data": 5}), ("X", {"value": 5}))

    def test_invalid_envelopes(self):
        for bad in (None, [], "texte", 3, [{"Event": "X"}], {}, {"Data": "{}"}, {"Event": 1}, {"Event": None},
                    {"Event": ["X"], "Data": {}}):
            self.assertIsNone(decode_envelope(bad), repr(bad))


class TestGapMeter(unittest.TestCase):
    """Complète TestStream de test_core.py : bornes et réinitialisations."""

    def test_boundaries(self):
        g = GapMeter()
        g.feed(0.0, ["UpdateState"])
        self.assertAlmostEqual(g.feed(HITCH_SEC, ["UpdateState"]), HITCH_SEC)  # borne basse incluse
        self.assertIsNone(g.feed(HITCH_SEC + 0.149, ["UpdateState"]))  # juste en dessous du seuil
        g2 = GapMeter()
        g2.feed(0.0, ["UpdateState"])
        self.assertAlmostEqual(g2.feed(PAUSE_SEC, ["UpdateState"]), PAUSE_SEC)  # borne haute incluse
        self.assertIsNone(g2.feed(PAUSE_SEC * 2 + 0.01, ["UpdateState"]))  # au-delà : pause

    def test_empty_packet_keeps_last(self):
        g = GapMeter()
        g.feed(1.0, ["UpdateState"])
        self.assertIsNone(g.feed(1.5, []))
        self.assertAlmostEqual(g.feed(1.6, ["UpdateState"]), 0.6)  # mesuré depuis le dernier vrai paquet

    def test_out_of_play_event_resets(self):
        g = GapMeter()
        g.feed(0.0, ["UpdateState"])
        self.assertIsNone(g.feed(0.5, ["MatchEnded"]))
        self.assertIsNone(g.last)
        self.assertIsNone(g.feed(1.0, ["UpdateState"]))  # repart de zéro : pas de mesure

    def test_two_updates_in_a_packet_are_not_a_freeze(self):
        g = GapMeter()
        g.feed(0.0, ["UpdateState"])
        self.assertIsNone(g.feed(0.4, ["UpdateState", "UpdateState"]))
        self.assertEqual(g.last, 0.4)


class FakeGame:
    """Serveur TCP local qui joue le rôle du jeu. Tous les sockets sont fermés par close()."""

    def __init__(self):
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(4)
        self.srv.settimeout(3)
        self.port = self.srv.getsockname()[1]
        self.conns: list[socket.socket] = []

    def accept(self):
        conn, _ = self.srv.accept()
        self.conns.append(conn)
        return conn

    def close(self):
        for c in self.conns:
            c.close()
        self.srv.close()


def wait_for(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


class TestStatsApiClient(unittest.TestCase):
    def setUp(self):
        self.game = FakeGame()
        self.events: list[tuple[str, dict]] = []
        self.status: list[bool] = []
        self.client = None

    def tearDown(self):
        if self.client is not None:
            self.client.stop()
            self.client.join(3)
            self.assertFalse(self.client.is_alive())
        self.game.close()

    def start(self, on_event=None, on_hitch=None):
        self.client = StatsApiClient("127.0.0.1", self.game.port,
                                     on_event or (lambda n, d: self.events.append((n, d))),
                                     self.status.append, on_hitch)
        self.client.start()
        return self.game.accept()

    def test_receives_events_split_and_concatenated(self):
        conn = self.start()
        self.assertTrue(wait_for(lambda: self.status == [True]))
        raw = (envelope("UpdateState", {"Name": "Élodie ☃"}) + envelope("MatchEnded", {"WinnerTeamNum": 1})).encode()
        cut = raw.index("☃".encode()) + 1  # au milieu du caractère à trois octets
        conn.sendall(raw[:cut])
        time.sleep(0.05)
        conn.sendall(raw[cut:])
        self.assertTrue(wait_for(lambda: len(self.events) == 2))
        self.assertEqual(self.events, [("UpdateState", {"Name": "Élodie ☃"}), ("MatchEnded", {"WinnerTeamNum": 1})])

    def test_invalid_envelope_is_ignored(self):
        conn = self.start()
        conn.sendall(b'{"pas": "une enveloppe"}[1]' + envelope("BallHit").encode())
        self.assertTrue(wait_for(lambda: len(self.events) == 1))
        self.assertEqual(self.events, [("BallHit", {})])

    @mock.patch("rloverlay.statsapi.RECONNECT_MIN_SEC", 0.05)
    def test_reconnects_after_server_closes(self):
        conn = self.start()
        self.assertTrue(wait_for(lambda: self.status == [True]))
        conn.close()
        self.assertTrue(wait_for(lambda: self.status == [True, False]))
        conn2 = self.game.accept()  # reconnexion automatique, délai raccourci pour le test
        self.assertTrue(wait_for(lambda: self.status == [True, False, True], timeout=2))
        conn2.sendall(envelope("UpdateState", {"n": 2}).encode())
        self.assertTrue(wait_for(lambda: self.events == [("UpdateState", {"n": 2})]))

    def test_callback_exception_keeps_connection(self):
        def boom(name, data):
            self.events.append((name, data))
            if name == "BallHit":
                raise RuntimeError("bug d'affichage")

        with mock.patch("rloverlay.statsapi.swallowed") as swallowed:
            conn = self.start(boom)
            conn.sendall(envelope("BallHit").encode())
            self.assertTrue(wait_for(lambda: swallowed.called))
            conn.sendall(envelope("UpdateState", {"after": 1}).encode())
            self.assertTrue(wait_for(lambda: len(self.events) == 2))
        self.assertEqual(self.events[-1], ("UpdateState", {"after": 1}))
        self.assertEqual(self.status, [True])  # jamais déconnecté
        self.assertIn("boom", swallowed.call_args[0][0])  # le message nomme la fonction fautive

    def test_hitch_callback_failure_does_not_block_events(self):
        def bad_hitch(sec):
            raise RuntimeError("x")

        with mock.patch("rloverlay.statsapi.swallowed") as swallowed, \
                mock.patch.object(GapMeter, "feed", return_value=0.3):
            conn = self.start(on_hitch=bad_hitch)
            conn.sendall(envelope("UpdateState").encode())
            self.assertTrue(wait_for(lambda: len(self.events) == 1))
        self.assertTrue(swallowed.called)

    def test_hitch_reported_before_event(self):
        order = []
        with mock.patch.object(GapMeter, "feed", return_value=0.3):
            conn = self.start(on_event=lambda n, d: order.append(n), on_hitch=lambda sec: order.append(("hitch", sec)))
            conn.sendall(envelope("UpdateState").encode())
            self.assertTrue(wait_for(lambda: len(order) == 2))
        self.assertEqual(order, [("hitch", 0.3), "UpdateState"])

    def test_stop_is_clean_and_fast(self):
        self.start()
        self.assertTrue(wait_for(lambda: self.status == [True]))
        t0 = time.monotonic()
        self.client.stop()
        self.client.join(3)
        self.assertFalse(self.client.is_alive())
        self.assertLess(time.monotonic() - t0, 2.5)
        self.assertEqual(self.status, [True, False])

    def test_stop_while_waiting_for_a_game(self):
        """Aucun serveur : le client réessaie, et stop() l'arrête sans attendre le prochain essai."""
        port = self.game.port
        self.game.close()
        self.game = FakeGame()  # pour que tearDown ait quelque chose à fermer
        self.client = StatsApiClient("127.0.0.1", port, lambda n, d: None, self.status.append)
        self.client.start()
        time.sleep(0.2)
        self.client.stop()
        self.client.join(3)
        self.assertFalse(self.client.is_alive())
        self.assertEqual(self.status, [])  # jamais connecté : pas de faux « déconnecté »


if __name__ == "__main__":
    unittest.main()
