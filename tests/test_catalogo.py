"""Catálogo montado a partir de um torrent sintético: jogos, versões, discos e plataforma."""
import unittest

from app.catalog import catalogo
from app.indexer import store
from app.indexer.torrent import ler_torrent, nome_colecao
from tests.util import torrent_sintetico

X = ["Redump", "Microsoft - Xbox 360"]
ENTRADAS = [
    (X + ["Halo 3 (USA, Europe).zip"], 100, None),
    ([".pad", "1"], 1, b"p"),
    (X + ["Halo 3 (Brazil).zip"], 110, None),
    (X + ["Halo 3 (Japan).zip"], 120, None),
    (X + ["Guitar Hero III - Legends of Rock (USA) (Rev 1).zip"], 200, None),
    (X + ["Guitar Hero III - Legends of Rock (USA) (Demo).zip"], 20, None),
    (X + ["Forza Motorsport 3 (USA) (Disc 1) (Game Disc).zip"], 300, None),
    (X + ["Forza Motorsport 3 (USA) (Disc 2) (Install Disc).zip"], 50, None),
    (X + ["Kinect Demo Disc (USA) (Demo).zip"], 10, None),
]
URL = "https://cdn.example/Minerva_Myrient%20-%20Redump%20-%20Microsoft%20-%20Xbox%20360.torrent"


class TestCatalogo(unittest.TestCase):
    def setUp(self):
        self.con = store.conectar(":memory:")
        dados, _ = torrent_sintetico(ENTRADAS)
        self.cid = store.gravar_colecao(self.con, URL, nome_colecao(URL), "/x", ler_torrent(dados))
        self.con.commit()

    def tearDown(self):
        self.con.close()

    def jogo_por_titulo(self, titulo):
        (jid,) = self.con.execute("SELECT id FROM jogos WHERE titulo=?", (titulo,)).fetchone()
        return catalogo.jogo(self.con, jid)

    def test_plataforma(self):
        self.assertEqual(catalogo.sistema_de("No-Intro - Nintendo - Nintendo 64 (BigEndian)"), "Nintendo - Nintendo 64")
        self.assertEqual(catalogo.sistema_de("No-Intro - Non-Redump - Sony - PlayStation 2"), "Sony - PlayStation 2")
        p = catalogo.plataformas(self.con)
        self.assertEqual([(x["nome"], x["curto"], x["jogos"]) for x in p], [("Xbox 360", "X360", 4)])

    def test_halo_um_card_tres_versoes_brasil_primeiro(self):
        j = self.jogo_por_titulo("Halo 3")
        self.assertEqual([v["rotulo"] for v in j["versoes"]], ["Brazil", "USA, Europe", "Japan"])
        self.assertEqual(j["principal"], j["versoes"][0]["chave"])
        self.assertEqual(j["tamanho_princ"], 110)

    def test_demo_marcada_e_rev(self):
        j = self.jogo_por_titulo("Guitar Hero III - Legends of Rock")
        self.assertEqual([(v["rotulo"], v["tipo"]) for v in j["versoes"]], [("USA · Rev 1", "jogo"), ("USA · Demo", "demo")])
        v = j["versoes"][0]["arquivos"][0]
        self.assertEqual((v["colecao_id"], v["idx"]), (self.cid, 4))

    def test_discos_numa_versao(self):
        j = self.jogo_por_titulo("Forza Motorsport 3")
        self.assertEqual(len(j["versoes"]), 1)
        self.assertEqual(j["versoes"][0]["tamanho"], 350)
        self.assertEqual([a["disco"] for a in j["versoes"][0]["arquivos"]], ["1 · Game Disc", "2 · Install Disc"])
        arqs = catalogo.arquivos_da_versao(self.con, j["id"], j["versoes"][0]["chave"])
        self.assertEqual([a["idx"] for a in arqs], [6, 7])

    def test_lista_busca_e_extras(self):
        nomes = lambda **kw: [x["titulo"] for x in catalogo.listar_jogos(self.con, **kw)]
        self.assertEqual(nomes(), ["Forza Motorsport 3", "Guitar Hero III - Legends of Rock", "Halo 3"])
        self.assertIn("Kinect Demo Disc", nomes(incluir_extras=True))
        self.assertEqual(nomes(q="guitar"), ["Guitar Hero III - Legends of Rock"])
        # busca tolerante: número ↔ romano, sigla, acento
        self.assertEqual(nomes(q="guitar hero 3"), ["Guitar Hero III - Legends of Rock"])
        self.assertEqual(nomes(q="halo iii"), ["Halo 3"])
        self.assertEqual(nomes(q="gh3"), [])                                     # "gh" não é sigla conhecida
        self.assertEqual(nomes(q="fórza"), ["Forza Motorsport 3"])
        self.assertEqual(nomes(q="halo 4"), [])                                  # continua exigindo todos os termos
        self.assertEqual(nomes(q="3")[0], "Forza Motorsport 3")                 # sem prefixo: ordem alfabética
        self.assertEqual(nomes(q="halo 3"), ["Halo 3"])
        self.assertEqual(nomes(q="halo 3"), ["Halo 3"])

    def test_reindexar_mantem_id_do_jogo(self):
        antes = self.jogo_por_titulo("Halo 3")["id"]
        dados, _ = torrent_sintetico(ENTRADAS)
        store.gravar_colecao(self.con, URL, nome_colecao(URL), "/x", ler_torrent(dados))
        self.assertEqual(self.jogo_por_titulo("Halo 3")["id"], antes)


if __name__ == "__main__":
    unittest.main()


class TestDesempenho(unittest.TestCase):
    """02/12/2026: esquema/migrações uma vez por processo e lista de plataformas em cache."""

    def setUp(self):
        import os
        import tempfile
        self.dir = tempfile.TemporaryDirectory()
        self.banco = os.path.join(self.dir.name, "m.db")
        self.con = store.conectar(self.banco)
        dados, _ = torrent_sintetico(ENTRADAS)
        self.cid = store.gravar_colecao(self.con, URL, nome_colecao(URL), "/x", ler_torrent(dados))
        self.con.commit()

    def tearDown(self):
        self.con.close()
        catalogo.invalidar_plataformas()
        self.dir.cleanup()

    def test_conectar_prepara_uma_vez_por_arquivo(self):
        from unittest import mock
        with mock.patch.object(catalogo, "preparar", wraps=catalogo.preparar) as prep:
            store.conectar(self.banco).close()
            store.conectar(self.banco).close()
            self.assertEqual(prep.call_count, 0)  # já preparado no setUp
            store.conectar(self.banco, preparar=True).close()
            self.assertEqual(prep.call_count, 1)
            store.conectar(":memory:").close()  # memória: sempre prepara
            self.assertEqual(prep.call_count, 2)

    def test_conexao_sem_preparo_tem_palavra_e_chaves(self):
        c = store.conectar(self.banco)
        self.assertEqual(c.execute("SELECT palavra('3', 'Halo 3')").fetchone()[0], 1)
        self.assertEqual(c.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertEqual(c.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        c.close()

    def test_plataformas_em_cache_ate_o_indice_mudar(self):
        antes = catalogo.plataformas(self.con)
        n = antes[0]["jogos"]
        self.assertEqual(n, 4)  # Halo 3, Guitar Hero III, Forza 3, Kinect Demo Disc
        antes[0]["jogos"] = 999  # quem chama pode mexer na lista sem estragar o cache
        (pid,) = self.con.execute("SELECT plataforma_id FROM jogos LIMIT 1").fetchone()
        self.con.execute("INSERT INTO jogos(plataforma_id, chave, titulo) VALUES(?, 'novo', 'Novo')", (pid,))
        (jid,) = self.con.execute("SELECT id FROM jogos WHERE chave='novo'").fetchone()
        self.con.execute("UPDATE arquivos SET jogo_id=? WHERE id=(SELECT MIN(id) FROM arquivos WHERE jogo_id IS NOT NULL)",
                         (jid,))
        self.con.commit()
        self.assertEqual(catalogo.plataformas(self.con)[0]["jogos"], n)  # cache (o jogo novo ainda não conta)
        self.assertEqual(catalogo.plataformas(self.con)[0]["jogos"], n)  # e a alteração de quem chamou não vazou
        catalogo.reconstruir(self.con, self.cid)  # reindexar invalida (e refaz os jogos: o arquivo volta ao dono)
        self.assertEqual(catalogo.plataformas(self.con)[0]["jogos"], n)
        catalogo.invalidar_plataformas()
        self.con.execute("DELETE FROM arquivos WHERE nome LIKE 'Kinect%'")
        self.con.commit()
        self.assertEqual(catalogo.plataformas(self.con)[0]["jogos"], n - 1)

    def test_busca_termo_curto(self):
        titulos = {j["titulo"] for j in catalogo.listar_jogos(self.con, q="forza 3")}
        self.assertEqual(titulos, {"Forza Motorsport 3"})
        self.assertEqual({j["titulo"] for j in catalogo.listar_jogos(self.con, q="halo 3")}, {"Halo 3"})
        self.assertEqual(catalogo.listar_jogos(self.con, q="halo 4"), [])
