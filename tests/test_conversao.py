"""Formatos de entrega por plataforma."""
import unittest

from app import conversao


class TestConversao(unittest.TestCase):
    def test_opcoes(self):
        self.assertEqual([v for v, *_ in conversao.opcoes("Sony - PlayStation")], ["original", "chd"])
        self.assertEqual([v for v, *_ in conversao.opcoes("Microsoft - Xbox 360")], ["original", "god", "xex"])
        self.assertEqual([v for v, *_ in conversao.opcoes("Nintendo - Super Nintendo Entertainment System")], ["original"])
        self.assertFalse(conversao.valido("Nintendo - Super Nintendo Entertainment System", "chd"))
