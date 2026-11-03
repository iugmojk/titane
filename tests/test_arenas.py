import unittest

from rloverlay.arenas import arena_base, arena_name


class TestArenas(unittest.TestCase):
    def test_names_and_variants(self):
        for asset, name, base in (("NeoTokyo_Arcade_P", "Neo Tokyo (arcade)", "Neo Tokyo"),
                                  ("NeoTokyo_Standard_P", "Neo Tokyo", "Neo Tokyo"),
                                  ("CHN_Stadium_Day_P", "Forbidden Temple (jour)", "Forbidden Temple"),
                                  ("Haunted_TrainStation_P", "Urban Central (hanté)", "Urban Central"),
                                  ("Wasteland_Night_S_P", "Wasteland (nuit)", "Wasteland"),
                                  ("UF_Night_P", "UF (nuit)", "UF"),            # carte inconnue
                                  ("Paname_Dusk_P", "Paname (crépuscule)", "Paname"),
                                  ("DFH Stadium", "DFH Stadium", "DFH Stadium")):  # déjà lisible
            self.assertEqual((arena_name(asset), arena_base(asset)), (name, base), asset)
        self.assertIsNone(arena_name(None))
        self.assertFalse(arena_base(""))


if __name__ == "__main__":
    unittest.main()
