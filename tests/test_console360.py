"""Aba XBOX 360: sem mod (jogos do próprio 360 e Xbox clássico retrocompatível) e com mod (emuladores)."""
import unittest

from app.catalog import catalogo, console360
from app.meta import launchbox


class TestConsole360(unittest.TestCase):
    def test_sem_mod(self):
        self.assertEqual(console360.info("Microsoft - Xbox 360")["modo"], "nativo")
        self.assertEqual(console360.info("Microsoft - Xbox", x360=1)["modo"], "nativo")
        self.assertIsNone(console360.info("Microsoft - Xbox", x360=None))   # fora da lista oficial: não roda
        self.assertIsNotNone(console360.na_aba("Microsoft - Xbox"))         # mas a plataforma aparece (filtrada)

    def test_com_mod(self):
        i = console360.info("Nintendo - Super Nintendo Entertainment System")
        self.assertEqual((i["modo"], i["nivel"]), ("emulador", "bom"))
        self.assertEqual(console360.info("Nintendo - Nintendo 64")["nivel"], "parcial")
        for pesado in ("Sony - PlayStation 2", "Nintendo - GameCube", "Sega - Dreamcast", "Sony - PlayStation Portable"):
            self.assertIsNone(console360.info(pesado), pesado)

    def test_toda_plataforma_tem_nome_e_capa(self):
        for s in list(console360.EMULADOR) + list(console360.NATIVO):
            self.assertIn(s, catalogo.CONHECIDAS, s)
            self.assertTrue(launchbox.plataformas(s), s)


if __name__ == "__main__":
    unittest.main()
