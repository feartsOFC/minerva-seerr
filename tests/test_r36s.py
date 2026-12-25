"""Consoles do R36S: arcade do FinalBurn Neo (DAT, clones, BIOS), eXo (DOS/ScummVM) e a aba R36S."""
import os
import tempfile
import unittest
from unittest import mock

from app.catalog import arcade, catalogo, r36s
from app.catalog.titles import analisar
from app.indexer import store
from app.indexer.torrent import ler_torrent, nome_colecao
from tests.util import torrent_sintetico

DAT = b"""<?xml version="1.0"?>
<datafile>
  <game isbios="yes" name="neogeo" sourcefile="neogeo/d_neogeo.cpp"><description>Neo Geo</description></game>
  <game name="kof98" romof="neogeo" sourcefile="neogeo/d_neogeo.cpp">
    <description>The King of Fighters '98 - The Slugfest / King of Fighters '98 - Dream Match Never Ends (NGM-2420)</description>
    <year>1998</year><manufacturer>SNK</manufacturer></game>
  <game name="kof98a" cloneof="kof98" romof="kof98" sourcefile="neogeo/d_neogeo.cpp">
    <description>The King of Fighters '98 - The Slugfest / King of Fighters '98 - Dream Match Never Ends (NGM-2420, alt board)</description></game>
  <game name="ssf2" sourcefile="capcom/d_cps2.cpp"><description>Super Street Fighter II: The New Challengers (World 931005)</description></game>
  <game name="ssf2b" cloneof="ssf2" romof="ssf2" sourcefile="capcom/d_cps2.cpp"><description>Super Street Fighter II (bootleg)</description></game>
  <game name="pacman" sourcefile="pacman/d_pacman.cpp"><description>Pac-Man (Midway)</description></game>
</datafile>"""

A = ["FinalBurn Neo", "arcade"]
FB = [
    (A + ["kof98.zip"], 4000, None), (A + ["kof98a.zip"], 100, None), (A + ["neogeo.zip"], 50, None),
    (A + ["ssf2.zip"], 3000, None), (A + ["ssf2b.zip"], 90, None), (A + ["pacman.zip"], 20, None),
    (A + ["novojogo.zip"], 10, None),                       # não está no DAT: vira jogo pelo nome curto
    (["FinalBurn Neo", "megadrive", "sonic.zip"], 500, None),  # pasta de console: fica fora
    (["FinalBurn Neo", "samples", "pacman.zip"], 5, None),
]
URL_FB = "https://cdn.example/Minerva_Myrient%20-%20FinalBurn%20Neo.torrent"

E = "eXo"
EXO = [
    ([E, "eXoDOS", "Full Release", "eXo", "eXoDOS", "Doom (1993).zip"], 300, None),
    ([E, "eXoDOS", "Full Release", "Content", "GameData", "eXoDOS", "Doom (1993).zip"], 900, None),
    ([E, "eXoDOS", "Spanish Language Pack", "eXo", "eXoDOS", "!spanish", "Doom (1993).zip"], 300, None),
    ([E, "eXoScummVM", "eXo", "eXoScummVM", "Monkey Island 2 - LeChuck's Revenge (1991).zip"], 40, None),
    ([E, "eXoWin3x", "eXo", "eXoWin3x", "Myst (1993).zip"], 400, None),
]
URL_EXO = "https://cdn.example/Minerva_Myrient%20-%20eXo.torrent"


class TestArcade(unittest.TestCase):
    def setUp(self):
        self.con = store.conectar(":memory:")
        dat = arcade.ler_dat(DAT)
        with mock.patch.object(arcade, "carregar_dat", return_value=dat):
            dados, _ = torrent_sintetico(FB)
            self.cid = store.gravar_colecao(self.con, URL_FB, nome_colecao(URL_FB), "/x", ler_torrent(dados))
        self.con.commit()

    def tearDown(self):
        self.con.close()

    def jogo(self, titulo):
        r = self.con.execute("SELECT id FROM jogos WHERE titulo=?", (titulo,)).fetchone()
        self.assertIsNotNone(r, titulo)
        return catalogo.jogo(self.con, r[0])

    def test_plataformas_pelo_driver(self):
        p = {x["nome"]: x["jogos"] for x in catalogo.plataformas(self.con)}
        self.assertEqual(p, {"Neo Geo": 1, "CPS2": 1, "Arcade": 2})

    def test_pai_e_clone_numa_ficha_com_titulo_limpo(self):
        j = self.jogo("The King of Fighters '98 - The Slugfest")
        self.assertEqual(j["curto"], "NEOGEO")
        self.assertEqual([v["rotulo"] for v in j["versoes"]], ["NGM-2420 · kof98", "NGM-2420, alt board · kof98a"])
        self.assertEqual(j["principal"], "kof98")

    def test_busca_pelo_titulo_quando_o_arquivo_tem_nome_curto(self):
        achar = lambda q: [x["titulo"] for x in catalogo.listar_jogos(self.con, q=q)]
        ssf2 = ["Super Street Fighter II: The New Challengers"]
        self.assertEqual(achar("street fighter"), ssf2)       # o arquivo é ssf2.zip
        self.assertEqual(achar("Super Street Fighter 2"), ssf2)
        self.assertEqual(achar("ssf2"), ssf2)                 # o nome curto continua valendo
        self.assertEqual(achar("street kof98"), [])           # continua exigindo todos os termos

    def test_versao_leva_pai_e_bios(self):
        j = self.jogo("The King of Fighters '98 - The Slugfest")
        pai, clone = j["versoes"]
        self.assertEqual([d["nome"] for d in pai["dependencias"]], ["neogeo.zip"])
        self.assertEqual(pai["tamanho"], 4050)
        self.assertEqual(sorted(d["nome"] for d in clone["dependencias"]), ["kof98.zip", "neogeo.zip"])
        self.assertEqual(clone["tamanho"], 4150)
        arqs = catalogo.arquivos_da_versao(self.con, j["id"], "kof98a")
        self.assertEqual(sorted(a["nome"] for a in arqs), ["kof98.zip", "kof98a.zip", "neogeo.zip"])
        self.assertEqual(self.con.execute("SELECT tamanho_princ FROM jogos WHERE id=?", (j["id"],)).fetchone()[0], 4050)

    def test_bootleg_depois_e_bios_fora_do_catalogo(self):
        j = self.jogo("Super Street Fighter II: The New Challengers")
        self.assertEqual([v["chave"] for v in j["versoes"]], ["ssf2", "ssf2b"])
        self.assertIsNone(self.con.execute("SELECT jogo_id FROM arquivos WHERE nome='neogeo.zip'").fetchone()[0])
        self.assertFalse(self.con.execute("SELECT 1 FROM jogos WHERE titulo='Neo Geo'").fetchone())

    def test_fora_do_dat_e_outras_pastas(self):
        self.assertEqual(self.jogo("novojogo")["plataforma"], "Arcade")
        fora = self.con.execute("SELECT COUNT(*) FROM arquivos WHERE jogo_id IS NULL").fetchone()[0]
        self.assertEqual(fora, 3)  # neogeo (BIOS), megadrive/sonic, samples/pacman

    def test_titulo_e_rotulo(self):
        self.assertEqual(arcade.titulo("Street Fighter II: The World Warrior (World 910522)"),
                         "Street Fighter II: The World Warrior")
        self.assertEqual(arcade.rotulo("Pac-Man (Midway)", "pacman"), "Midway · pacman")

    def test_dat_em_cache_sem_rede(self):
        with tempfile.TemporaryDirectory() as d:
            def falha(url):
                raise OSError("sem rede")
            self.assertEqual(arcade.carregar_dat(d, baixar=falha), {})
            self.assertIn("kof98", arcade.carregar_dat(d, baixar=lambda url: DAT))
            self.assertIn("kof98", arcade.carregar_dat(d, baixar=falha))  # cache novo: nem tenta baixar


class TestExo(unittest.TestCase):
    def setUp(self):
        self.con = store.conectar(":memory:")
        dados, _ = torrent_sintetico(EXO)
        store.gravar_colecao(self.con, URL_EXO, nome_colecao(URL_EXO), "/x", ler_torrent(dados))
        self.con.commit()

    def test_so_jogos_do_dos_e_scummvm(self):
        p = {x["nome"]: x["jogos"] for x in catalogo.plataformas(self.con)}
        self.assertEqual(p, {"DOS": 1, "ScummVM": 1})
        (jid,) = self.con.execute("SELECT id FROM jogos WHERE titulo='Doom'").fetchone()
        j = catalogo.jogo(self.con, jid)
        self.assertEqual([(v["rotulo"], v["tamanho"]) for v in j["versoes"]], [("Sem região", 300)])

    def test_ano_solto_nao_e_versao(self):
        a = analisar("Doom (1993).zip")
        self.assertEqual((a.titulo, a.extras), ("Doom", []))
        self.assertEqual(analisar("Millipede (USA) (Proto) (1984-01-04).zip").extras, ["1984-01-04"])


class TestAbaR36S(unittest.TestCase):
    def test_niveis(self):
        self.assertEqual(r36s.nivel("Sony - PlayStation"), "bom")
        self.assertEqual(r36s.nivel("Sony - PlayStation Portable"), "parcial")
        self.assertIsNone(r36s.nivel("Sony - PlayStation 2"))
        self.assertIsNone(r36s.nivel("Microsoft - Xbox 360"))
        for s in r36s.PLATAFORMAS:  # toda plataforma da aba tem nome amigável e capa no libretro
            self.assertIn(s, catalogo.CONHECIDAS, s)
        self.assertEqual(r36s.nivel("Atari - Atari Lynx"), "bom")
        self.assertEqual(r36s.nivel("Nintendo - Virtual Boy"), "parcial")
        self.assertEqual(catalogo.LIBRETRO["Magnavox - Odyssey 2"], "Magnavox_-_Odyssey2")

    def test_colecoes_do_r36s_viram_plataformas_da_aba(self):
        from app import config
        sistemas = {catalogo.sistema_de(c) for c in config.R36S} - {"FinalBurn Neo", "eXo"}
        sistemas |= {s for s, _ in catalogo.EXO} | {s for s, _ in arcade.SISTEMAS} | {arcade.SISTEMA_PADRAO}
        sistemas.add("Nintendo - Super Nintendo Entertainment System")
        sistemas.add("Nintendo - Nintendo 64")
        self.assertEqual(sistemas, set(r36s.PLATAFORMAS))

    def test_filtro_por_lista_de_plataformas(self):
        con = store.conectar(":memory:")
        dados, _ = torrent_sintetico(EXO)
        store.gravar_colecao(con, URL_EXO, nome_colecao(URL_EXO), "/x", ler_torrent(dados))
        dos = con.execute("SELECT id FROM plataformas WHERE nome='DOS'").fetchone()[0]
        self.assertEqual([j["titulo"] for j in catalogo.listar_jogos(con, plataforma_ids=[dos])], ["Doom"])
        self.assertEqual(catalogo.listar_jogos(con, plataforma_ids=[]), [])
        con.close()


if __name__ == "__main__":
    unittest.main()
