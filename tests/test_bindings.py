"""Tests des raccourcis (touche clavier / bouton de manette) : modes maintien et bascule."""

import unittest

from rloverlay.bindings import ACTIONS, BindingTracker
from rloverlay.config import DEFAULTS

TAB, F8 = 0x09, 0x77


class Keys:
    """Faux clavier : l'ensemble des touches actuellement enfoncées."""

    def __init__(self, *down):
        self.down = set(down)

    def __call__(self, vk):
        return vk in self.down


def bindings(**over):
    return {"players": {"key": TAB, "pad": None, "mode": "hold"},
            "session": {"key": 0, "pad": None, "mode": "toggle"},
            "hide_all": {"key": F8, "pad": None, "mode": "toggle"}, **over}


class TestBindingTracker(unittest.TestCase):
    def test_initial_state(self):
        self.assertEqual(BindingTracker().state, {"players": False, "session": False, "hide_all": False})

    def test_hold_follows_the_key(self):
        t, keys, b = BindingTracker(), Keys(), bindings()
        self.assertFalse(t.update(b, keys, set())["players"])
        keys.down = {TAB}
        self.assertTrue(t.update(b, keys, set())["players"])
        self.assertTrue(t.update(b, keys, set())["players"])  # maintenu
        keys.down = set()
        self.assertFalse(t.update(b, keys, set())["players"])

    def test_default_mode_is_hold(self):
        t = BindingTracker()
        b = {"players": {"key": TAB}}
        self.assertTrue(t.update(b, Keys(TAB), set())["players"])
        self.assertFalse(t.update(b, Keys(), set())["players"])

    def test_toggle_on_rising_edge_only(self):
        t, keys, b = BindingTracker(), Keys(), bindings()
        self.assertFalse(t.update(b, keys, set())["hide_all"])
        keys.down = {F8}
        self.assertTrue(t.update(b, keys, set())["hide_all"])
        for _ in range(5):  # touche maintenue : pas de re-bascule
            self.assertTrue(t.update(b, keys, set())["hide_all"])
        keys.down = set()
        self.assertTrue(t.update(b, keys, set())["hide_all"])  # le relâchement ne change rien
        keys.down = {F8}
        self.assertFalse(t.update(b, keys, set())["hide_all"])  # second appui : on bascule

    def test_gamepad_button_and_pov(self):
        t = BindingTracker()
        b = bindings(players={"key": 0, "pad": {"button": 14}, "mode": "hold"},
                     session={"key": 0, "pad": {"pov": 0}, "mode": "toggle"})
        self.assertFalse(t.update(b, Keys(), set())["players"])
        s = t.update(b, Keys(), {("button", 14), ("pov", 0)})
        self.assertTrue(s["players"])
        self.assertTrue(s["session"])
        s = t.update(b, Keys(), {("button", 14), ("pov", 0)})
        self.assertTrue(s["session"])  # toujours enfoncé : pas de nouvelle bascule
        s = t.update(b, Keys(), {("button", 3)})  # autre bouton
        self.assertFalse(s["players"])
        self.assertTrue(s["session"])

    def test_key_or_pad_either_triggers(self):
        t = BindingTracker()
        b = bindings(players={"key": TAB, "pad": {"button": 14}, "mode": "hold"})
        self.assertTrue(t.update(b, Keys(TAB), set())["players"])
        self.assertTrue(t.update(b, Keys(), {("button", 14)})["players"])
        self.assertFalse(t.update(b, Keys(), set())["players"])

    def test_no_key_means_never_queried(self):
        """key = 0 ou absent : key_down n'est pas appelé (pas de VK 0)."""
        asked = []
        t = BindingTracker()
        t.update({"players": {"key": 0}, "session": {}, "hide_all": None}, lambda vk: asked.append(vk) or True, set())
        self.assertEqual(asked, [])
        self.assertEqual(t.state, {"players": False, "session": False, "hide_all": False})

    def test_missing_actions_are_inactive(self):
        self.assertEqual(BindingTracker().update({}, Keys(TAB, F8), set()), {a: False for a in ACTIONS})

    def test_disabled_releases_hold_and_ignores_toggle(self):
        t, keys, b = BindingTracker(), Keys(TAB, F8), bindings()
        s = t.update(b, keys, set())
        self.assertTrue(s["players"] and s["hide_all"])
        s = t.update(b, keys, set(), enabled=False)  # jeu au second plan
        self.assertFalse(s["players"])  # maintien : relâché
        self.assertTrue(s["hide_all"])  # bascule : l'état est conservé

    def test_toggle_edge_after_disable(self):
        """Une touche déjà enfoncée à la réactivation compte comme un front montant."""
        t, keys, b = BindingTracker(), Keys(F8), bindings()
        t.update(b, keys, set(), enabled=False)
        self.assertTrue(t.update(b, keys, set())["hide_all"])

    def test_set_forces_state_and_toggle_continues_from_it(self):
        t, keys, b = BindingTracker(), Keys(), bindings()
        t.set("hide_all", True)
        self.assertTrue(t.update(b, keys, set())["hide_all"])  # rien d'enfoncé : l'état forcé reste
        keys.down = {F8}
        self.assertFalse(t.update(b, keys, set())["hide_all"])  # la bascule part de l'état forcé

    def test_set_is_overridden_by_hold(self):
        t = BindingTracker()
        t.set("players", True)
        self.assertFalse(t.update(bindings(), Keys(), set())["players"])

    def test_hide_all_menu_checkbox_then_hotkey_unhides(self):
        t = BindingTracker()
        t.set("hide_all", True)  # case « Masquer les overlays » cochée dans le menu
        self.assertTrue(t.state["hide_all"])
        self.assertFalse(t.update(bindings(), Keys(F8), set())["hide_all"])

    def test_update_returns_a_copy(self):
        t = BindingTracker()
        s = t.update(bindings(), Keys(), set())
        s["players"] = True
        self.assertFalse(t.state["players"])

    def test_key_given_as_string_number(self):
        self.assertTrue(BindingTracker().update({"players": {"key": "9"}}, Keys(9), set())["players"])


class TestDefaultBindings(unittest.TestCase):
    def test_defaults_cover_every_action(self):
        self.assertEqual(set(DEFAULTS["bindings"]), set(ACTIONS))
        for name, b in DEFAULTS["bindings"].items():
            self.assertIn(b["mode"], ("hold", "toggle"), name)

    def test_defaults_behave_as_documented(self):
        b = DEFAULTS["bindings"]
        t = BindingTracker()
        self.assertTrue(t.update(b, Keys(TAB), set())["players"])  # Tab maintenu
        self.assertFalse(t.update(b, Keys(), set())["players"])
        self.assertTrue(t.update(b, Keys(), {("button", 14)})["players"])  # pavé tactile
        self.assertTrue(t.update(b, Keys(F8), set())["hide_all"])  # F8 bascule
        self.assertFalse(t.update(b, Keys(), set())["session"])  # session : aucune touche par défaut


if __name__ == "__main__":
    unittest.main()
