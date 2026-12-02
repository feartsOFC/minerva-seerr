"""Capas: LaunchBox (Metadata.zip sintético), candidatas por fonte, escolha e extras da caixa 3D. Sem rede."""
import os
import tempfile
import unittest
import zipfile
from unittest import mock

from app import config
from app.catalog import catalogo
from app.indexer import store
from app.meta import capas, launchbox

XML = """<?xml version="1.0" standalone="yes"?>
<LaunchBox>
  <Game><Name>Forza Horizon</Name><DatabaseID>1</DatabaseID><CommunityRating>4.25</CommunityRating><Platform>Microsoft Xbox 360</Platform><CommunityRatingCount>321</CommunityRatingCount></Game>
  <Game><Name>The Legend of Zelda: A Link to the Past</Name><DatabaseID>2</DatabaseID>
    <Platform>Super Nintendo Entertainment System</Platform></Game>
  <Game><Name>Alter Ego</Name><DatabaseID>3</DatabaseID><Platform>Sega Genesis</Platform></Game>
  <Game><Name>Tales of Destiny 2</Name><DatabaseID>4</DatabaseID><Platform>Sony Playstation 2</Platform></Game>
  <Game><Name>Halo 3</Name><DatabaseID>5</DatabaseID><Platform>Windows</Platform></Game>
  <Game><Name>Sem Imagem</Name><DatabaseID>6</DatabaseID><Platform>Microsoft Xbox 360</Platform></Game>
  <Game><Name>Dead or Alive Xtreme 2</Name><DatabaseID>7</DatabaseID><Platform>Microsoft Xbox 360</Platform></Game>
  <Game><Name>So Fanart</Name><DatabaseID>8</DatabaseID><Platform>Microsoft Xbox 360</Platform></Game>
  <Game><Name>So Print</Name><DatabaseID>9</DatabaseID><Platform>Microsoft Xbox 360</Platform></Game>
  <GameAlternateName><AlternateName>DOAX2</AlternateName><DatabaseID>7</DatabaseID></GameAlternateName>
  <GameImage><DatabaseID>1</DatabaseID><FileName>fh-jp.jpg</FileName><Type>Box - Front</Type><Region>Japan</Region></GameImage>
  <GameImage><DatabaseID>1</DatabaseID><FileName>fh-na.jpg</FileName><Type>Box - Front</Type><Region>North America</Region></GameImage>
  <GameImage><DatabaseID>1</DatabaseID><FileName>fh-shot.jpg</FileName><Type>Screenshot - Gameplay</Type></GameImage>
  <GameImage><DatabaseID>1</DatabaseID><FileName>fh-disco.png</FileName><Type>Disc</Type><Region>Europe</Region></GameImage>
  <GameImage><DatabaseID>1</DatabaseID><FileName>fh-lombada.jpg</FileName><Type>Box - Spine</Type></GameImage>
  <GameImage><DatabaseID>2</DatabaseID><FileName>zelda.png</FileName><Type>Box - Front</Type></GameImage>
  <GameImage><DatabaseID>2</DatabaseID><FileName>zelda-cart.png</FileName><Type>Cart - Front</Type></GameImage>
  <GameImage><DatabaseID>3</DatabaseID><FileName>alterego.png</FileName><Type>Box - Front</Type></GameImage>
  <GameImage><DatabaseID>4</DatabaseID><FileName>tod2.png</FileName><Type>Box - Front</Type></GameImage>
  <GameImage><DatabaseID>5</DatabaseID><FileName>halo3-pc.png</FileName><Type>Box - Front</Type></GameImage>
  <GameImage><DatabaseID>6</DatabaseID><FileName>so-disco.png</FileName><Type>Disc</Type></GameImage>
  <GameImage><DatabaseID>7</DatabaseID><FileName>doax2.jpg</FileName><Type>Box - Front</Type></GameImage>
  <GameImage><DatabaseID>8</DatabaseID><FileName>flyer.jpg</FileName><Type>Advertisement Flyer - Front</Type></GameImage>
  <GameImage><DatabaseID>8</DatabaseID><FileName>fan.jpg</FileName><Type>Fanart - Box - Front</Type></GameImage>
  <GameImage><DatabaseID>9</DatabaseID><FileName>titulo.png</FileName><Type>Screenshot - Game Title</Type></GameImage>
</LaunchBox>"""


def zip_sintetico(destino):
    with zipfile.ZipFile(destino, "w") as z:
        z.writestr("Metadata.xml", XML)


class TestIndice(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        arq = os.path.join(self.tmp.name, "m.zip")
        zip_sintetico(arq)
        self.ind = launchbox.montar_indice(arq, {p for v in launchbox.PLATAFORMAS.values() for p in v})

    def tearDown(self):
        self.tmp.cleanup()

    def test_imagens_das_plataformas_e_melhor_regiao(self):
        x360 = self.ind["chaves"]["Microsoft Xbox 360"]
        self.assertEqual(self.ind["imagens"][x360["forza horizon"]], ["fh-na.jpg", "fh-lombada.jpg", "fh-disco.png", None])
        self.assertNotIn("Windows", self.ind["chaves"])
        self.assertEqual(self.ind["alt"], {"6": "so-disco.png", "8": "fan.jpg"})  # sem frente: arte alternativa
        self.assertIsNone(self.ind["imagens"]["6"][0])
        self.assertNotIn("9", self.ind["imagens"])                 # só print: não entra
        self.assertEqual(x360["doax2"], "7")  # nome alternativo
        self.assertEqual(self.ind["pop"], {"1": [4.25, 321]})  # votos da comunidade (ranking "Em alta lá fora")

    def test_casamentos(self):
        snes = launchbox.Casador(self.ind, "Nintendo - Super Nintendo Entertainment System")
        self.assertEqual(snes.casar("The Legend of Zelda - A Link to the Past"), ("2", False))
        self.assertEqual(launchbox.Casador(self.ind, "Sega - Mega Drive - Genesis").casar("AlterEgo"), ("3", False))
        ps2 = launchbox.Casador(self.ind, "Sony - PlayStation 2")
        self.assertIsNone(ps2.casar("Tales of Destiny"))  # trava de números
        self.assertEqual(ps2.casar("Tales of Destini 2"), ("4", True))
        self.assertIsNone(ps2.casar("Tales of Destini 2", aproximado=False))
        self.assertEqual(launchbox.plataformas("Arcade - Capcom CPS2"), ["Arcade"])
        self.assertEqual(launchbox.plataformas("Sistema Novo"), [])


class TestEscolha(unittest.TestCase):
    """Candidatas de cada fonte → escolher(); download com fallback; extras da caixa 3D."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(config, "PASTA_CAPAS", self.tmp.name)
        self.p.start()
        self.con = store.conectar(":memory:")
        pid = catalogo.garantir_plataforma(self.con, "Microsoft - Xbox 360")
        for jid, titulo in ((1, "Forza Horizon"), (2, "Dead or Alive Xtreme 2"), (3, "Jogo Inexistente")):
            self.con.execute("INSERT INTO jogos(id, plataforma_id, chave, titulo, qtd_versoes, capa_buscada_em) "
                             "VALUES(?,?,?,?,1,?)", (jid, pid, titulo.lower(), titulo, 1e12))
        self.con.commit()
        self.baixados = []

    def tearDown(self):
        self.p.stop()
        self.con.close()
        self.tmp.cleanup()

    def baixar_zip(self, url, destino):
        self.baixados.append(url)
        zip_sintetico(destino)

    def capa(self, jid):
        return tuple(self.con.execute("SELECT capa_fonte, capa_ref, capa_incerta FROM jogos WHERE id=?", (jid,)).fetchone())

    def test_ordem_certeza_antes_da_fonte(self):
        self.assertLess(capas.posto("libretro", 0), capas.posto("launchbox", 0))
        self.assertLess(capas.posto("launchbox", 0), capas.posto("igdb", 0))
        self.assertLess(capas.posto("igdb", 0), capas.posto("libretro", 1))  # certo de qualquer fonte > incerto
        capas.propor(self.con, 1, "igdb", "co1", False)
        capas.propor(self.con, 1, "libretro", "Forza Horizon (USA)", True)
        capas.escolher(self.con)
        self.assertEqual(self.capa(1), ("igdb", "co1", 0))
        capas.propor(self.con, 1, "launchbox", "fh.jpg", False)
        capas.escolher(self.con, [1])
        self.assertEqual(self.capa(1), ("launchbox", "fh.jpg", 0))
        store.definir_ajuste(self.con, "capas_launchbox", False)  # fonte desligada sai da escolha
        capas.escolher(self.con)
        self.assertEqual(self.capa(1), ("igdb", "co1", 0))

    def test_arte_alternativa_so_sem_nenhuma_outra(self):
        self.assertGreater(capas.posto("launchbox_alt", 0), capas.posto("igdb", 1))   # perde até de capa incerta
        capas.propor(self.con, 1, "launchbox_alt", "fan.jpg", False)
        capas.escolher(self.con)
        self.assertEqual(self.capa(1), ("launchbox_alt", "fan.jpg", 0))                 # sem nada: entra
        capas.propor(self.con, 1, "igdb", "co1", True)
        capas.escolher(self.con)
        self.assertEqual(self.capa(1), ("igdb", "co1", 1))
        store.definir_ajuste(self.con, "capas_launchbox", False)                      # segue o botão do LaunchBox
        capas.propor(self.con, 1, "igdb", None)
        capas.escolher(self.con)
        self.assertEqual(self.capa(1), (None, None, 0))

    def test_casamento_usa_arte_alternativa(self):
        self.con.execute("UPDATE jogos SET titulo='So Fanart', chave='so fanart' WHERE id=3")
        capas.casar_launchbox(self.con, baixar=self.baixar_zip)
        self.assertEqual(self.capa(3), ("launchbox_alt", "fan.jpg", 0))
        self.assertEqual(self.capa(1), ("launchbox", "fh-na.jpg", 0))                   # capa de verdade não muda
        self.assertEqual(capas._url("launchbox_alt", "fan.jpg", ""), launchbox.url_capa("fan.jpg"))

    def test_migracao_das_capas_antigas(self):
        con = store.conectar(":memory:")
        pid = catalogo.garantir_plataforma(con, "Microsoft - Xbox 360")
        con.execute("INSERT INTO jogos(id, plataforma_id, chave, titulo, capa_fonte, capa_ref, capa_incerta) "
                    "VALUES(9, ?, 'a', 'A', 'igdb', 'co9', 1)", (pid,))
        con.execute("DELETE FROM capas_candidatas")
        catalogo.preparar(con)
        self.assertEqual(tuple(con.execute("SELECT fonte, ref, incerta FROM capas_candidatas").fetchone()), ("igdb", "co9", 1))
        con.close()

    def test_lote_obter_e_extras(self):
        capas.propor(self.con, 2, "libretro", "Dead or Alive Xtreme 2 (USA)", False)  # certo: o LaunchBox não troca
        r = capas.casar_launchbox(self.con, baixar=self.baixar_zip)
        self.assertEqual((r["casados"], r["sem"]), (2, 1))
        self.assertEqual(self.baixados, [launchbox.ZIP_URL])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "_listas", "launchbox-Metadata.zip")))
        self.assertEqual(self.capa(1), ("launchbox", "fh-na.jpg", 0))
        self.assertEqual(self.capa(2), ("libretro", "Dead or Alive Xtreme 2 (USA)", 0))
        self.assertEqual(self.con.execute("SELECT lb_nota, lb_votos FROM jogos WHERE id=1").fetchone()[:], (4.25, 321))
        self.assertEqual(self.con.execute("SELECT lb_votos FROM jogos WHERE id=3").fetchone()[0], None)
        self.assertIsNone(self.capa(3)[0])
        # quem ganhou capa esquece a falha antiga (capa_buscada_em) e baixa na próxima visita
        self.assertIsNone(self.con.execute("SELECT capa_buscada_em FROM jogos WHERE id=1").fetchone()[0])
        capas.casar_launchbox(self.con, baixar=self.baixar_zip)
        self.assertEqual(len(self.baixados), 1)  # índice em cache no disco

        pedidas = []
        with mock.patch.object(capas, "enriquecer", return_value=None), \
                mock.patch.object(capas, "reduzir", side_effect=lambda d: d), \
                mock.patch.object(capas, "reduzir_extra", side_effect=lambda d, lado: (d, "png")):
            arq = capas.obter(self.con, 1, baixar=lambda u: pedidas.append(u) or b"img")
            disco = capas.obter_extra(self.con, 1, "disco", baixar=lambda u: pedidas.append(u) or b"img")
            self.assertIsNone(capas.obter_extra(self.con, 1, "cartucho", baixar=lambda u: b"img"))  # não tem
            self.assertIsNone(capas.obter_extra(self.con, 1, "../x", baixar=lambda u: b"img"))
            self.assertEqual(capas.obter_extra(self.con, 1, "disco", baixar=None), disco)  # cache
        self.assertEqual(pedidas, ["https://images.launchbox-app.com/fh-na.jpg", "https://images.launchbox-app.com/fh-disco.png"])
        self.assertTrue(arq.endswith("1-launchbox.jpg") and os.path.exists(arq))
        self.assertTrue(disco.endswith("1-lb-disco.png"))
        flags = {j["id"]: (j["tem_lombada"], j["tem_disco"], j["tem_cartucho"]) for j in catalogo.listar_jogos(self.con)}
        self.assertEqual(flags[1], (1, 1, 0))
        self.assertFalse(any(flags[3]))

    def test_falha_no_download_passa_para_a_proxima(self):
        capas.propor(self.con, 1, "libretro", "Forza Horizon (USA)", False)
        capas.propor(self.con, 1, "igdb", "co1", False)
        capas.escolher(self.con)

        def baixar(u):
            if "libretro" in u:
                raise OSError("404")
            return b"img"
        with mock.patch.object(capas, "enriquecer", return_value=None), \
                mock.patch.object(capas, "reduzir", side_effect=lambda d: d):
            arq = capas.obter(self.con, 1, baixar=baixar)
        self.assertTrue(arq.endswith("1-igdb.jpg"))
        self.assertEqual(self.capa(1)[0], "igdb")
        self.assertIsNone(self.con.execute("SELECT 1 FROM capas_candidatas WHERE jogo_id=1 AND fonte='libretro'").fetchone())

    def test_extras_de_casamento_incerto_so_com_a_frente_dele(self):
        capas.propor(self.con, 1, "libretro", "Forza Horizon (USA)", False)
        self.con.execute("INSERT INTO capas_extras(jogo_id, disco, incerta) VALUES(1, 'x.png', 1)")
        capas.escolher(self.con)
        self.assertIsNone(capas.obter_extra(self.con, 1, "disco", baixar=lambda u: b"img"))
        self.assertEqual(catalogo.listar_jogos(self.con)[0]["tem_disco"], 0)


if __name__ == "__main__":
    unittest.main()
