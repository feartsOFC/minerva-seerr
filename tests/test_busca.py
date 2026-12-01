"""Busca tolerante: grupos de alternativas por termo."""
import unittest

from app.catalog import busca


class TestBusca(unittest.TestCase):
    def test_romanos_e_numeros(self):
        self.assertEqual(busca.grupos("guitar hero 3"), [["guitar"], ["hero"], ["3", "iii"]])
        self.assertEqual(busca.grupos("Final Fantasy VII")[-1], ["vii", "7"])

    def test_siglas_coladas(self):
        self.assertEqual(busca.grupos("ff7"), [["ff", "final fantasy"], ["7", "vii"]])
        self.assertEqual(busca.grupos("gta 4"), [["gta", "grand theft auto"], ["4", "iv"]])
        self.assertEqual(busca.grupos("abc7"), [["abc7"]])                      # letras sem sigla: não separa

    def test_acento(self):
        self.assertEqual(busca.grupos("Pokémon"), [["pokémon", "pokemon"]])

    def test_vazio(self):
        self.assertEqual(busca.grupos("   "), [])
