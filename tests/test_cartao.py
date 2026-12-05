"""Monte seu cartão (R36S): seleção por popularidade revezando consoles e o pedido com as pastas do ArkOS."""
import unittest

from app import pedidos, usuarios
from app.catalog import cartao
from app.indexer import store
from app.indexer.torrent import ler_torrent, nome_colecao
from tests.util import torrent_sintetico

PS1 = ["Minerva_Myrient", "Redump", "Sony - PlayStation"]
SNES = ["Minerva_Myrient", "No-Intro", "Nintendo - Super Nintendo Entertainment System"]
COLECOES = {
    "https://cdn.example/Minerva_Myrient%20-%20Redump%20-%20Sony%20-%20PlayStation.torrent": [
        (PS1 + ["Final Fantasy VII (USA) (Disc 1).zip"], 600, None), (PS1 + ["Final Fantasy VII (USA) (Disc 2).zip"], 600, None),
        (PS1 + ["Crash Bandicoot (USA).zip"], 400, None), (PS1 + ["Obscuro (USA).zip"], 300, None)],
    "https://cdn.example/Minerva_Myrient%20-%20No-Intro%20-%20Nintendo%20-%20Super%20Nintendo%20Entertainment%20System.torrent": [
        (SNES + ["Super Mario World (USA).zip"], 1, None), (SNES + ["Chrono Trigger (USA).zip"], 3, None),
        (SNES + ["Super Mario Bros. 4 - Super Mario World (Japan).zip"], 1, None),  # mesmo jogo no LaunchBox
        (SNES + ["Raro (USA).zip"], 2, None)],
}
VOTOS = {"Final Fantasy VII": 900, "Crash Bandicoot": 500, "Super Mario World": 800, "Chrono Trigger": 700}


class TestCartao(unittest.TestCase):
    def setUp(self):
        self.con = store.conectar(":memory:")
        for url, entradas in COLECOES.items():
            dados, _ = torrent_sintetico(entradas)
            store.gravar_colecao(self.con, url, nome_colecao(url), "/x", ler_torrent(dados))
        for t, v in VOTOS.items():
            self.con.execute("UPDATE jogos SET lb_votos=?, lb_id=? WHERE titulo=?", (v, t, t))
        self.con.execute("UPDATE jogos SET lb_votos=800, lb_id='Super Mario World' WHERE titulo LIKE 'Super Mario Bros. 4%'")
        self.con.commit()
        self.plats = {p["sistema"]: p["id"] for p in self.con.execute("SELECT id, sistema FROM plataformas")}
        self.ana = usuarios.criar(self.con, "ana", "senha-boa-1")

    def tearDown(self):
        self.con.close()

    def ids(self, *sistemas):
        return [self.plats[s] for s in sistemas]

    def test_reveza_consoles_e_respeita_o_espaco(self):
        ids = self.ids("Sony - PlayStation", "Nintendo - Super Nintendo Entertainment System")
        tudo = [j["titulo"] for j in cartao.escolher(self.con, ids, 10 ** 6)]
        self.assertEqual(tudo, ["Final Fantasy VII", "Super Mario World", "Crash Bandicoot", "Chrono Trigger",
                                "Obscuro", "Raro"])                          # mais votados primeiro, um de cada console
        pouco = [j["titulo"] for j in cartao.escolher(self.con, ids, 1210)]
        self.assertEqual(pouco, ["Final Fantasy VII", "Super Mario World", "Chrono Trigger", "Raro"])  # Crash não cabe

    def test_fora_do_cartao(self):
        self.assertFalse(cartao.aceita("Arcade - FinalBurn Neo"))
        self.assertFalse(cartao.aceita("eXo - DOS"))
        self.assertTrue(cartao.aceita("Sony - PlayStation"))

    def test_pedido_do_cartao(self):
        self.con.execute("INSERT INTO ajustes VALUES('ped_aprovacao', 'true')")  # espera o admin: não vai ao qBit
        ids = [j["id"] for j in cartao.escolher(self.con, self.ids("Sony - PlayStation",
                                                                    "Nintendo - Super Nintendo Entertainment System"), 10 ** 6)]
        u = {"id": self.ana, "papel": "usuario"}
        p = pedidos.criar_cartao(self.con, u, ids)
        self.assertEqual((p["jogo_id"], p["formato"], p["status"], p["tamanho"]), (0, "cartao", "aguardando_aprovacao", 1906))
        pastas = {(f["caminho"].rsplit("/", 1)[-1], f["subpasta"].split("/", 1)[1], f["converter"]) for f in p["arquivos"]}
        self.assertIn(("Final Fantasy VII (USA) (Disc 2).zip", "roms/psx", "chd"), pastas)   # os 2 discos, CD → .chd
        self.assertIn(("Super Mario World (USA).zip", "roms/snes", None), pastas)
        artes = pedidos.arte_dos_arquivos(self.con, p)                              # arte 640×480 + gamelist.xml
        self.assertEqual(len(artes), len(p["arquivos"]))
        self.assertEqual(sorted({a["arte_nome"] for a in artes.values()}),
                         ["Chrono Trigger", "Crash Bandicoot", "Final Fantasy VII", "Obscuro", "Raro", "Super Mario World"])
        smw = self.con.execute("SELECT id FROM jogos WHERE titulo='Super Mario World'").fetchone()[0]
        avulso = {**p, "jogo_id": smw}                                               # pedido avulso: só o próprio jogo
        self.assertEqual([a["arte_nome"] for a in pedidos.arte_dos_arquivos(self.con, avulso).values()], ["Super Mario World"])
        dlc = {**p, "arquivos": [{**f, "subpasta": "DLC/x"} for f in p["arquivos"]]}
        self.assertEqual(pedidos.arte_dos_arquivos(self.con, dlc), {})               # DLC/atualização: sem arte
        self.con.execute("INSERT INTO ajustes VALUES('ped_cartao_max_gb', '0')")
        with self.assertRaises(pedidos.ErroPedido):
            pedidos.criar_cartao(self.con, u, ids)                                     # passa do teto
        with self.assertRaises(pedidos.ErroPedido):
            pedidos.criar_cartao(self.con, u, [])
