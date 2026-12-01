"""Xbox clássico que roda no Xbox 360: marcação pela lista oficial de retrocompatibilidade."""
import unittest

from app.catalog import catalogo, xbox360
from app.indexer import store
from app.indexer.torrent import ler_torrent, nome_colecao
from tests.util import torrent_sintetico

X = ["Redump", "Microsoft - Xbox"]
ENTRADAS = [(X + [n], 100, None) for n in [
    "Halo - Combat Evolved (USA).zip", "Halo 2 (USA).zip", "Nickelodeon SpongeBob SquarePants - Battle for Bikini Bottom (USA).zip",
    "Mercenaries (USA).zip", "Fable (USA).zip", "Dead or Alive 1 Ultimate (USA).zip", "Dead or Alive 2 Ultimate (USA).zip"]]
URL = "https://cdn.example/Minerva_Myrient%20-%20Redump%20-%20Microsoft%20-%20Xbox.torrent"
BC = [
    {"titulos": ["Halo: Combat Evolved"], "regiao": "", "problemas": ""},
    {"titulos": ["SpongeBob SquarePants: Battle for Bikini Bottom"], "regiao": "NA", "problemas": ""},
    {"titulos": ["Mercenaries: Playground of Destruction"], "regiao": "", "problemas": "Áudio falha."},
    {"titulos": ["Halo 3"], "regiao": "", "problemas": ""},                   # trava de números: não casa com Halo 2
    {"titulos": ["Dead or Alive Ultimate"], "regiao": "", "problemas": ""},   # dois candidatos: não casa
]


class TestXbox360(unittest.TestCase):
    def setUp(self):
        self.con = store.conectar(":memory:")
        dados, _ = torrent_sintetico(ENTRADAS)
        store.gravar_colecao(self.con, URL, nome_colecao(URL), "/x", ler_torrent(dados))
        pid = self.con.execute("SELECT id FROM plataformas WHERE sistema='Microsoft - Xbox'").fetchone()[0]
        self.n = xbox360.marcar(self.con, pid, BC)

    def marcados(self):
        return {r[0]: r[1] for r in self.con.execute("SELECT titulo, x360_obs FROM jogos WHERE x360=1")}

    def test_igual_prefixo_e_sufixo(self):
        m = self.marcados()
        self.assertEqual(set(m), {"Halo - Combat Evolved", "Nickelodeon SpongeBob SquarePants - Battle for Bikini Bottom",
                                  "Mercenaries"})
        self.assertEqual(self.n, 3)
        self.assertEqual(m["Nickelodeon SpongeBob SquarePants - Battle for Bikini Bottom"], "só América do Norte")
        self.assertEqual(m["Mercenaries"], "Áudio falha.")

    def test_filtro(self):
        t = [j["titulo"] for j in catalogo.listar_jogos(self.con, so_x360=True)]
        self.assertEqual(len(t), 3)
        self.assertNotIn("Halo 2", t)

    def test_aba_360_so_retro_do_xbox(self):
        # na aba XBOX 360 o Xbox clássico entra filtrado: só os que rodam no 360
        pid = self.con.execute("SELECT id FROM plataformas WHERE sistema='Microsoft - Xbox'").fetchone()[0]
        t = [j["titulo"] for j in catalogo.listar_jogos(self.con, plataforma_ids=[pid], xbox_so_retro=pid)]
        self.assertEqual(len(t), 3)
        self.assertNotIn("Halo 2", t)
        self.assertEqual(len(catalogo.listar_jogos(self.con, plataforma_id=pid, xbox_so_retro=pid)), 3)
        self.assertEqual(len(catalogo.listar_jogos(self.con, plataforma_id=pid)), 7)  # sem o filtro: todos

    def test_lista_oficial_no_repo(self):
        lst = xbox360.lista()
        self.assertGreaterEqual(len(lst), 460)
        self.assertTrue(any("Halo: Combat Evolved" in b["titulos"] for b in lst))

    def test_indexar_marca_sozinho(self):
        # gravar_colecao já marca com a lista do repo: Halo CE está nela, Fable também
        m = self.marcados()
        self.assertIn("Halo - Combat Evolved", m)


if __name__ == "__main__":
    unittest.main()
