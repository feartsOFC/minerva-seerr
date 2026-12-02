"""RetroAchievements: casamento por título, jogadores por jogo, validade de 30 dias e a chave fora das mensagens."""
import unittest
import urllib.error
from unittest import mock

from app.catalog import cartao
from app.indexer import store
from app.indexer.torrent import ler_torrent, nome_colecao
from app.meta import retroachievements as ra
from tests.test_cartao import COLECOES
from tests.util import torrent_sintetico

CONSOLES = [{"ID": 12, "Name": "PlayStation"}, {"ID": 3, "Name": "SNES/Super Famicom"}]
LISTAS = {12: [{"ID": 11, "Title": "Final Fantasy VII", "NumAchievements": 70},
               {"ID": 12, "Title": "Crash Bandicoot", "NumAchievements": 30},
               {"ID": 99, "Title": "~Hack~ Final Fantasy VII", "NumAchievements": 5}],
          3: [{"ID": 31, "Title": "Super Mario World | Super Mario Bros. 4 - Super Mario World", "NumAchievements": 96},
              {"ID": 32, "Title": "Raro", "NumAchievements": 10}]}
JOGADORES = {11: 50000, 12: 90000, 31: 120000, 32: 7}


class FalsaAPI:
    def __init__(self):
        self.chamadas = []

    def __call__(self, chave_api, metodo, **p):
        self.chamadas.append((metodo, p.get("i")))
        if metodo == "API_GetConsoleIDs":
            return CONSOLES
        if metodo == "API_GetGameList":
            return LISTAS.get(p["i"], [])
        return {"ID": p["i"], "NumDistinctPlayers": JOGADORES[p["i"]]}


class TestRetroAchievements(unittest.TestCase):
    def setUp(self):
        self.con = store.conectar(":memory:")
        for url, entradas in COLECOES.items():
            dados, _ = torrent_sintetico(entradas)
            store.gravar_colecao(self.con, url, nome_colecao(url), "/x", ler_torrent(dados))
        self.con.commit()

    def tearDown(self):
        self.con.close()

    def jog(self, titulo):
        return self.con.execute("SELECT ra_id, ra_conquistas, ra_jogadores FROM jogos WHERE titulo=?", (titulo,)).fetchone()

    def test_casa_e_grava_jogadores(self):
        api = FalsaAPI()
        res = ra.atualizar(self.con, "k", get=api, pausa=0, agora=1000)
        self.assertEqual(tuple(self.jog("Final Fantasy VII")), (11, 70, 50000))
        self.assertEqual(tuple(self.jog("Super Mario Bros. 4 - Super Mario World")), (31, 96, 120000))  # alt. com " | "
        self.assertEqual(self.jog("Obscuro")[0], None)
        self.assertEqual(res["consoles"], 2)
        self.assertEqual(sum(1 for m, _ in api.chamadas if m == "API_GetGameExtended"), 4)  # 1 por jogo do RA
        # 2ª rodada dentro de 30 dias: nenhuma chamada por jogo
        api2 = FalsaAPI()
        ra.atualizar(self.con, "k", get=api2, pausa=0, agora=1000 + 86400)
        self.assertFalse([m for m, _ in api2.chamadas if m == "API_GetGameExtended"])
        self.assertEqual(self.jog("Crash Bandicoot")[2], 90000)

    def test_console_com_id_errado_e_pulado(self):
        api = FalsaAPI()
        with mock.patch(__name__ + ".CONSOLES", [{"ID": 12, "Name": "Game Boy"}, {"ID": 3, "Name": "SNES"}]):
            res = ra.atualizar(self.con, "k", get=api, pausa=0)
        self.assertEqual(self.jog("Final Fantasy VII")[0], None)
        self.assertTrue(any("PlayStation" in p for p in res["pulados"]))

    def test_nao_segura_o_banco_entre_chamadas(self):
        api = FalsaAPI()
        visto = []
        def get(k, metodo, **p):
            if metodo == "API_GetGameExtended":
                visto.append(self.con.in_transaction)   # nenhuma escrita pendente enquanto espera a rede
            return api(k, metodo, **p)
        ra.atualizar(self.con, "k", get=get, pausa=0)
        self.assertEqual(visto, [False] * 4)

    def test_queda_de_rede_espera_e_continua(self):
        api, falhas = FalsaAPI(), {"n": 3}
        def get(k, metodo, **p):
            if metodo == "API_GetGameExtended" and falhas["n"]:
                falhas["n"] -= 1
                raise ra.ErroRA("falha ao falar com o RetroAchievements (URLError)")
            return api(k, metodo, **p)
        res = ra.atualizar(self.con, "k", get=get, pausa=0, espera=0)
        self.assertEqual((res["jogadores"], res["erros"]), (4, 0))
        def fora(k, metodo, **p):
            if metodo == "API_GetGameExtended":
                raise ra.ErroRA("falha ao falar com o RetroAchievements (URLError)")
            return api(k, metodo, **p)
        self.con.execute("DELETE FROM ra_jogadores")
        res = ra.atualizar(self.con, "k", get=fora, pausa=0, espera=0)  # 4 jogos sem resposta (< 10): termina
        self.assertEqual(res["erros"], 4)

    def test_agendar(self):
        chamadas = []
        with mock.patch.object(ra, "iniciar", side_effect=lambda f: chamadas.append(1) or True), \
                mock.patch.dict(ra.estado, {"rodando": False, "em": None, "resultado": None}, clear=False):
            ra.estado.pop("subiu", None)
            self.assertFalse(ra.agendar(None, agora=1000))           # acabou de subir
            self.assertTrue(ra.agendar(None, agora=1200))
            ra.estado.update(em=2000, resultado={"erro": "x"})
            self.assertFalse(ra.agendar(None, agora=2000 + 1800))
            self.assertTrue(ra.agendar(None, agora=2000 + 3700))     # erro: tenta de novo em 1 h
            ra.estado.update(resultado={"consoles": 30})
            self.assertFalse(ra.agendar(None, agora=2000 + 3700))
            self.assertTrue(ra.agendar(None, agora=2000 + 86500))    # ok: 1×/dia
        self.assertEqual(len(chamadas), 3)

    def test_hack_nao_casa(self):
        self.assertEqual(ra.titulos("~Hack~ Final Fantasy VII"), [])
        self.assertEqual(ra.titulos("Legend of Zelda, The: A Link | Zelda no Densetsu"), ["legend of zelda the a link",
                                                                                         "zelda no densetsu"])

    def test_cartao_prefere_jogadores_do_ra(self):
        ra.atualizar(self.con, "k", get=FalsaAPI(), pausa=0)
        plats = {p["sistema"]: p["id"] for p in self.con.execute("SELECT id, sistema FROM plataformas")}
        ps1 = cartao.candidatos(self.con, plats["Sony - PlayStation"])
        self.assertEqual([j["titulo"] for j in ps1[:2]], ["Crash Bandicoot", "Final Fantasy VII"])
        snes = [j["titulo"] for j in cartao.candidatos(self.con, plats["Nintendo - Super Nintendo Entertainment System"])]
        self.assertEqual(sum("Super Mario World" in t for t in snes), 1)          # um por jogo do RA

    def test_erro_nao_mostra_a_chave(self):
        erro = urllib.error.HTTPError("https://x/?y=SEGREDO", 401, "Unauthorized", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=erro):
            with self.assertRaises(ra.ErroRA) as cm:
                ra._get("SEGREDO", "API_GetConsoleIDs")
        self.assertNotIn("SEGREDO", str(cm.exception))
        self.assertIn("recusou", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
