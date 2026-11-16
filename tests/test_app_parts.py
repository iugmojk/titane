"""Morceaux de l'app testables sans la lancer : menu de l'icône (tray.py) et logos de rang (ranks.find_rank_icons)."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from rloverlay.ranks import find_rank_icons


class TestRankIcons(unittest.TestCase):
    def test_first_folder_wins_and_formats_are_tried_in_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            mine, project = Path(tmp) / "a" / "ranks", Path(tmp) / "projet"
            project.mkdir()
            for name in ("0.png", "16.webp", "22.svg"):
                (project / name).write_bytes(b"x")
            icons = find_rank_icons(mine, project)  # le premier dossier est créé s'il manque
            self.assertTrue(mine.is_dir())
            self.assertEqual({t: f.name for t, f in icons.items()}, {"0": "0.png", "16": "16.webp", "22": "22.svg"})
            (mine / "16.png").write_bytes(b"y")
            (mine / "16.jpg").write_bytes(b"y")
            self.assertEqual(find_rank_icons(mine, project)["16"], mine / "16.png")


class TestTray(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtWidgets import QApplication
        except ImportError:
            raise unittest.SkipTest("PySide6 absent") from None
        cls.qapp = QApplication.instance() or QApplication([])

    def make(self, preview=False):
        from rloverlay.tray import Tray

        calls = []
        app = SimpleNamespace(
            preview=preview, log_file=Path("journal.log"),
            open_settings=lambda: calls.append("settings"), open_stats=lambda: calls.append("stats"),
            open_stats_web=lambda: calls.append("web"), session_card_from_tray=lambda: calls.append("card"),
            engine=SimpleNamespace(reset_session=lambda: calls.append("reset")),
            set_hidden=lambda v: calls.append(("hidden", v)))
        return Tray(app), app, calls

    def test_menu_entries_and_actions(self):
        tray, app, calls = self.make(preview=True)
        texts = [a.text() for a in tray.menu.actions() if not a.isSeparator()]
        self.assertEqual(texts, ["Dashboard", "Statistiques…", "Statistiques dans le navigateur",
                                 "Carte de session (image)", "Réinitialiser les stats de session",
                                 "Masquer les overlays", "Toujours afficher (même hors du jeu)",
                                 "Ouvrir le dossier des données", "Ouvrir la configuration", "Ouvrir le journal", "",
                                 "Quitter"])
        by_text = {a.text(): a for a in tray.menu.actions()}
        for text in ("Dashboard", "Statistiques…", "Statistiques dans le navigateur", "Carte de session (image)",
                     "Réinitialiser les stats de session"):
            by_text[text].trigger()
        self.assertEqual(calls, ["settings", "stats", "web", "card", "reset"])
        self.assertTrue(tray.act_preview.isChecked())
        tray.act_preview.trigger()
        self.assertFalse(app.preview)
        tray.act_hide.trigger()
        self.assertEqual(calls[-1], ("hidden", True))
        tray.icon.hide()

    def test_backup_problem_shows_on_icon_without_message(self):
        tray, _, _ = self.make()
        self.assertFalse(tray.act_backup_problem.isVisible())
        tray.show_backup_problem("Sauvegarde du jour impossible : disque plein")
        self.assertTrue(tray.act_backup_problem.isVisible())
        self.assertIn("disque plein", tray.icon.toolTip())
        self.assertIn("voir le journal", tray.act_backup_problem.text())
        tray.show_backup_problem(None)
        self.assertFalse(tray.act_backup_problem.isVisible())
        self.assertNotIn("disque plein", tray.icon.toolTip())
        tray.icon.hide()


if __name__ == "__main__":
    unittest.main()
