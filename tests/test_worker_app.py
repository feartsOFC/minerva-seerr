"""Worker do host: app fora do ar vira AppForaDoAr (uma linha no log, rodada pulada); erro HTTP continua HTTPError."""
import ast
import io
import os
import unittest
import urllib.error
import urllib.request
from unittest import mock

WORKER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "worker", "minerva_entrega.py")


def _carregar():
    fonte = open(WORKER, encoding="utf-8").read()
    nos = [n for n in ast.parse(fonte).body
           if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in {"AppForaDoAr", "app"}]
    ns = {"urllib": urllib, "json": __import__("json"), "APP": "http://app.invalid", "CFG": {"token": "x"}}
    exec(compile(ast.Module(body=nos, type_ignores=[]), "worker", "exec"), ns)
    return ns


@unittest.skipUnless(os.path.exists(WORKER), "worker não está na imagem")
class TestAppForaDoAr(unittest.TestCase):
    def setUp(self):
        self.w = _carregar()

    def test_conexao_recusada(self):
        erro = urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
        with mock.patch.object(urllib.request, "urlopen", side_effect=erro):
            with self.assertRaises(self.w["AppForaDoAr"]) as cm:
                self.w["app"]("/api/worker/apagar")
        self.assertIsInstance(cm.exception, urllib.error.URLError)   # quem já pegava URLError continua pegando
        self.assertIn("refused", str(cm.exception.reason))

    def test_tempo_esgotado(self):
        with mock.patch.object(urllib.request, "urlopen", side_effect=TimeoutError("timed out")):
            with self.assertRaises(self.w["AppForaDoAr"]):
                self.w["app"]("/api/worker/entregas")

    def test_erro_http_nao_e_fora_do_ar(self):
        erro = urllib.error.HTTPError("http://app.invalid/x", 401, "token", {}, io.BytesIO(b""))
        with mock.patch.object(urllib.request, "urlopen", side_effect=erro):
            with self.assertRaises(urllib.error.HTTPError) as cm:
                self.w["app"]("/api/worker/apagar")
        self.assertNotIsInstance(cm.exception, self.w["AppForaDoAr"])

    def test_main_pula_a_rodada(self):
        fonte = open(WORKER, encoding="utf-8").read()
        self.assertIn("except AppForaDoAr as e:", fonte)
        self.assertIn("rodada pulada", fonte)


if __name__ == "__main__":
    unittest.main()
