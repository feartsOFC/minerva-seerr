"""Teste da API (precisa de fastapi + httpx; roda no container)."""
import os
import tempfile
import unittest

try:
    from fastapi.testclient import TestClient
except ImportError:  # host sem FastAPI
    TestClient = None


@unittest.skipIf(TestClient is None, "fastapi não instalado — rode dentro do container")
class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import config
        from app.indexer import store
        from app.indexer.torrent import ler_torrent, nome_colecao
        from tests.util import ENTRADAS_COM_PADS, torrent_sintetico

        cls.tmp = tempfile.TemporaryDirectory()
        config.BANCO = os.path.join(cls.tmp.name, "t.db")
        c = store.conectar(config.BANCO)
        dados, cls.hash = torrent_sintetico(ENTRADAS_COM_PADS)
        url = "https://cdn.example/Minerva_Myrient%20-%20Redump%20-%20Microsoft%20-%20Xbox%20360.torrent"
        cls.cid = store.gravar_colecao(c, url, nome_colecao(url), "/x", ler_torrent(dados))
        from app import usuarios
        usuarios.criar(c, "ana", "senha-boa-3")
        c.commit()
        c.close()
        from app.main import app
        cls.cli = TestClient(app)
        cls.cli.post("/api/login", json={"nome": "ana", "senha": "senha-boa-3"})  # o catálogo exige login

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_busca_e_magnet(self):
        r = self.cli.get("/api/busca", params={"q": "guitar hero rev"}).json()
        self.assertEqual([i["nome"] for i in r["itens"]], ["Guitar Hero III - Legends of Rock (USA) (Rev 1).zip"])
        d = self.cli.get(f"/api/arquivos/{self.cid}/4").json()
        self.assertIn(f"btih:{self.hash}", d["magnet"])
        self.assertIn("&so=4", d["magnet"])
        self.assertEqual(self.cli.get(f"/api/arquivos/{self.cid}/1").status_code, 404)

    def test_saude(self):
        self.assertEqual(self.cli.get("/api/saude").json()["arquivos"], 4)

    def test_saude_bate_com_a_tabela(self):
        """O /api/saude soma pelos totais das coleções (14/12/2026); tem que dar o mesmo que somar `arquivos`."""
        from app import config
        from app.indexer import store
        c = store.conectar(config.BANCO)
        try:
            na, tam = c.execute("SELECT COUNT(*), COALESCE(SUM(tamanho),0) FROM arquivos").fetchone()
        finally:
            c.close()
        s = self.cli.get("/api/saude").json()
        self.assertEqual((s["arquivos"], s["tamanho_total"], s["colecoes"]), (na, tam, 1))

    def test_agenda_so_grava_quando_muda(self):
        from unittest import mock
        from app import config, main
        from app.indexer import store
        h = {"X-Minerva-Token": "tok-teste"}
        corpo = {"faixas": [[100.0, 200.0, "ponta"]], "velocidade_mb_s": 40}
        with mock.patch.object(main, "WORKER_TOKEN", "tok-teste"):
            self.assertEqual(self.cli.post("/api/worker/agenda", json=corpo, headers=h).json(), {"faixas": 1})
            c = store.conectar(config.BANCO)
            try:
                em1 = store.ajuste(c, "agenda_worker")["em"]
                self.cli.post("/api/worker/agenda", json=corpo, headers=h)               # igual: não regrava
                self.assertEqual(store.ajuste(c, "agenda_worker")["em"], em1)
                corpo["velocidade_mb_s"] = 50
                self.cli.post("/api/worker/agenda", json=corpo, headers=h)               # mudou: grava
                a = store.ajuste(c, "agenda_worker")
                self.assertEqual(a["velocidade_mb_s"], 50.0)
                self.assertGreaterEqual(a["em"], em1)
                self.assertEqual(a["faixas"], [[100.0, 200.0, "ponta"]])
            finally:
                c.close()
