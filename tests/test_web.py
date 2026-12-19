"""Interface web: login, páginas e ajustes (precisa do FastAPI — roda no container)."""
import os
import tempfile
import unittest

try:
    from fastapi.testclient import TestClient
except ImportError:  # host sem fastapi
    TestClient = None


@unittest.skipIf(TestClient is None, "fastapi não instalado")
class TestWeb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        os.environ["MINERVA_SEM_LACO"] = "1"
        from app import config
        config.BANCO = os.path.join(cls.dir.name, "t.db")
        from app import main, usuarios
        from app.indexer import store
        c = store.conectar(config.BANCO)
        usuarios.criar(c, "bruno", "senha-boa-1", admin=True, pc="bruno")
        usuarios.criar(c, "lucas", "senha-boa-2", pc="lucas")
        c.close()
        cls.app = main.app

    def cliente(self, nome=None, senha=None):
        cl = TestClient(self.app)
        if nome:
            r = cl.post("/login", data={"nome": nome, "senha": senha}, follow_redirects=False)
            self.assertEqual(r.status_code, 303)
        return cl

    def test_sem_login_vai_para_login(self):
        r = self.cliente().get("/", follow_redirects=False)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/login"))
        self.assertIn("MINERVA", self.cliente().get("/login").text)

    def test_login_tem_icone_da_aba(self):
        # sem <link rel="icon"> o navegador pede /favicon.ico, que não existe (404)
        html = self.cliente().get("/login").text
        self.assertIn('<link rel="icon" href="data:image/svg+xml', html)

    def test_aba_r36s(self):
        cl = self.cliente("lucas", "senha-boa-2")
        r = cl.get("/r36s")
        self.assertEqual(r.status_code, 200)
        self.assertIn("RODA NO CONSOLE", r.text)
        self.assertIn('href="/r36s"', r.text)
        self.assertEqual(cl.get("/parcial/catalogo?r36s=true").status_code, 200)

    def test_aba_xbox360(self):
        cl = self.cliente("lucas", "senha-boa-2")
        r = cl.get("/x360")
        self.assertEqual(r.status_code, 200)
        self.assertIn("SEM MOD E COM MOD", r.text)
        self.assertIn('href="/x360"', r.text)
        self.assertEqual(cl.get("/parcial/catalogo?a360=true&plataforma=").status_code, 200)

    def test_apagar_so_dono_ou_admin(self):
        from app import config, pedidos
        from app.indexer import store
        c = store.conectar(config.BANCO)
        uid = c.execute("SELECT id FROM usuarios WHERE nome='bruno'").fetchone()[0]
        c.execute("INSERT INTO pedidos(usuario_id, jogo_id, titulo, plataforma, sistema, versao_chave, versao_rotulo, "
                  "tamanho, status, magnet, criado_em, atualizado_em) VALUES(?,1,'Jogo X','X','X','v','v',1,"
                  "'aguardando_vez','m',1,1)", (uid,))
        pid = c.execute("SELECT MAX(id) FROM pedidos").fetchone()[0]
        c.commit()
        self.cliente("lucas", "senha-boa-2").post(f"/solicitacoes/{pid}/apagar")    # não é dono nem admin
        self.assertEqual(pedidos.pedido(c, pid)["status"], "aguardando_vez")
        self.cliente("bruno", "senha-boa-1").post(f"/solicitacoes/{pid}/cancelar")  # dono
        self.assertEqual(pedidos.pedido(c, pid)["status"], "cancelado")
        c.close()

    def test_surpresa(self):
        cl = self.cliente("lucas", "senha-boa-2")
        r = cl.get("/surpresa?aba=explorar&q=zzzzzz", follow_redirects=False)   # nada casa: volta para a aba
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/"))
        self.assertEqual(cl.get("/surpresa?aba=x360&plataforma=", follow_redirects=False).headers["location"], "/x360")
        self.assertEqual(self.cliente().get("/surpresa", follow_redirects=False).status_code, 303)  # sem login → login

    def test_selo_ja_e_seu(self):
        from app import config, web
        from app.indexer import store
        c = store.conectar(config.BANCO)
        uid = c.execute("SELECT id FROM usuarios WHERE nome='lucas'").fetchone()[0]
        for jid, st in ((501, "entregue"), (502, "baixando"), (503, "cancelado"), (501, "cancelado")):
            c.execute("INSERT INTO pedidos(usuario_id, jogo_id, titulo, plataforma, sistema, versao_chave, versao_rotulo, "
                      "tamanho, status, criado_em, atualizado_em) VALUES(?,?,'J','X','X','v','v',1,?,1,1)", (uid, jid, st))
        c.commit()
        jogos = web.marcar_meus(c, {"id": uid}, [{"id": i} for i in (501, 502, 503, 504)])
        self.assertEqual([j["meu"] for j in jogos], ["pc", "pedido", None, None])
        c.close()

    def test_coracao_favorito_e_ja_tenho(self):
        from app import config, usuarios
        from app.indexer import store
        c = store.conectar(config.BANCO)
        c.execute("INSERT OR IGNORE INTO plataformas(id, sistema, nome, curto) VALUES(901, 'Teste - Sis', 'Teste', 'TST')")
        c.execute("INSERT OR IGNORE INTO jogos(id, plataforma_id, chave, titulo, qtd_versoes) VALUES(9001, 901, 'k9001', 'Jogo Coração', 1)")
        c.commit()
        cl = self.cliente("lucas", "senha-boa-2")
        self.assertEqual(cl.post("/jogo/9001/marca", data={"tipo": "favorito", "ligado": "true"}).status_code, 204)
        self.assertEqual(cl.post("/jogo/9001/marca", data={"tipo": "tenho", "ligado": "true"}).status_code, 204)
        self.assertEqual(cl.post("/jogo/9001/marca", data={"tipo": "outro", "ligado": "true"}).status_code, 422)
        self.assertEqual(cl.post("/jogo/999999/marca", data={"tipo": "favorito", "ligado": "true"}).status_code, 404)
        self.assertEqual(self.cliente().post("/jogo/9001/marca", data={"tipo": "favorito", "ligado": "true"}).status_code, 401)
        uid = c.execute("SELECT id FROM usuarios WHERE nome='lucas'").fetchone()[0]
        bid = c.execute("SELECT id FROM usuarios WHERE nome='bruno'").fetchone()[0]
        self.assertEqual(usuarios.marcas_de(c, uid, [9001]), {9001: {"favorito", "tenho"}})
        self.assertEqual(usuarios.marcas_de(c, bid, [9001]), {})  # é por usuário
        r = cl.get("/?marca=favorito")
        self.assertEqual(r.status_code, 200)
        self.assertIn("SEUS FAVORITOS", r.text)
        self.assertIn("Jogo Coração", r.text)
        self.assertIn('class="mc fav"', r.text)
        self.assertNotIn("Jogo Coração", self.cliente("bruno", "senha-boa-1").get("/?marca=tenho").text)
        self.assertIn('aria-pressed="true" aria-label="Já tenho"', cl.get("/jogo/9001").text)
        cl.post("/jogo/9001/marca", data={"tipo": "favorito", "ligado": "false"})
        self.assertEqual(usuarios.jogos_marcados(c, uid, "favorito"), [])
        self.assertIn("Nenhum jogo marcado", cl.get("/?marca=favorito").text)
        self.assertEqual(cl.get("/?marca=lixo").status_code, 200)  # marca inválida = catálogo normal
        c.close()

    def test_cartao(self):
        cl = self.cliente("lucas", "senha-boa-2")
        r = cl.get("/r36s/cartao")
        self.assertEqual(r.status_code, 200)
        self.assertIn("MONTE SEU CARTÃO", r.text)
        self.assertEqual(cl.get("/parcial/cartao?gb=32").status_code, 200)
        self.assertIn("✗", cl.post("/r36s/cartao/pedir", data={}).text)               # nenhum jogo marcado
        self.assertEqual(self.cliente().get("/parcial/cartao").status_code, 401)

    def test_retroachievements_em_ajustes(self):
        from unittest import mock
        from app.meta import retroachievements as ra
        cl = self.cliente("bruno", "senha-boa-1")
        self.assertIn("RETROACHIEVEMENTS", cl.get("/ajustes").text)
        with mock.patch.object(ra, "validar", side_effect=ra.ErroRA("o RetroAchievements recusou a chave")):
            r = cl.post("/ajustes/retroachievements", data={"ra_chave": "CHAVE-RUIM"})
        self.assertIn("recusou", r.text)
        self.assertNotIn("CHAVE-RUIM", r.text)
        with mock.patch.object(ra, "validar", return_value=80), mock.patch.object(ra, "iniciar") as ini:
            r = cl.post("/ajustes/retroachievements", data={"ra_chave": "CHAVE-BOA"})
        self.assertIn("80 consoles", r.text)
        ini.assert_called_once()
        pagina = cl.get("/ajustes").text
        self.assertIn("· salva", pagina)
        self.assertNotIn("CHAVE-BOA", pagina)                                    # a chave nunca volta para a tela
        self.assertIn("apagada", cl.post("/ajustes/retroachievements", data={"apagar": "1"}).text)
        self.assertEqual(self.cliente("lucas", "senha-boa-2").post("/ajustes/retroachievements",
                                                                   data={"ra_chave": "x"}).text.count("só o admin"), 1)

    def test_senha_errada(self):
        r = self.cliente().post("/login", data={"nome": "bruno", "senha": "x"})
        self.assertEqual(r.status_code, 401)

    def test_paginas(self):
        cl = self.cliente("bruno", "senha-boa-1")
        for url in ("/", "/solicitacoes", "/ajustes", "/parcial/catalogo?q=zzz", "/parcial/catalogo?q=zzz&plataforma=",
                    "/parcial/catalogo?q=zzz&plataforma=&extras=false&offset=48", "/parcial/solicitacoes"):
            self.assertEqual(cl.get(url).status_code, 200, url)
        self.assertIn("PEDIDOS E LIMITES", cl.get("/ajustes").text)
        self.assertEqual(cl.get("/static/minerva.css").status_code, 200)

    def test_api_do_catalogo_exige_login(self):
        anonimo = self.cliente()
        for url in ("/api/jogos?q=a", "/api/busca?q=a", "/api/plataformas", "/api/colecoes", "/api/indexador",
                    "/api/jogos/1", "/api/arquivos/1/0", "/capas/1", "/capas/1/lombada"):
            self.assertEqual(anonimo.get(url).status_code, 401, url)
        self.assertEqual(anonimo.get("/api/saude").status_code, 200)            # healthcheck continua aberto
        self.assertEqual(self.cliente("lucas", "senha-boa-2").get("/api/plataformas").status_code, 200)

    def test_usuario_comum_nao_ve_nem_muda_ajustes(self):
        cl = self.cliente("lucas", "senha-boa-2")
        self.assertNotIn("PEDIDOS E LIMITES", cl.get("/ajustes").text)
        self.assertIn("só o admin", cl.post("/ajustes/pedidos", data={"limite_gb": "999"}).text)
        self.assertEqual(cl.post("/api/indexador/atualizar").status_code, 403)
        self.assertEqual(self.cliente().post("/api/capas/casar").status_code, 401)

    def test_admin_salva_limites(self):
        cl = self.cliente("bruno", "senha-boa-1")
        r = cl.post("/ajustes/pedidos", data={"limite_gb": "25", "pedidos_por_dia": "4", "espaco_minimo_gb": "40", "baixando_max": "2",
                                              "destino_pc": "Jogos\\{plataforma}", "qbit_url": "http://qbit.exemplo:8080"})
        self.assertIn("✓", r.text)
        from app import config, pedidos
        from app.indexer import store
        c = store.conectar(config.BANCO)
        a = pedidos.ajustes(c)
        c.close()
        self.assertEqual((a["limite_gb"], a["destino_pc"], a["aprovacao"], a["baixando_max"]),
                         (25, "Jogos/{plataforma}", False, 2))
        self.assertIn("✗", cl.post("/ajustes/pedidos", data={"limite_gb": "0", "pedidos_por_dia": "4",
                                                               "espaco_minimo_gb": "40", "destino_pc": "x"}).text)

    def test_trocar_senha(self):
        from app import config, usuarios
        from app.indexer import store
        c = store.conectar(config.BANCO)
        usuarios.criar(c, "teste", "senha-velha-1")
        c.close()
        cl = self.cliente("teste", "senha-velha-1")
        self.assertIn("não batem", cl.post("/ajustes/senha", data={"atual": "senha-velha-1", "nova": "a" * 9, "nova2": "b" * 9}).text)
        self.assertIn("errada", cl.post("/ajustes/senha", data={"atual": "x", "nova": "a" * 9, "nova2": "a" * 9}).text)
        self.assertIn("✓", cl.post("/ajustes/senha", data={"atual": "senha-velha-1", "nova": "senha-nova-9", "nova2": "senha-nova-9"}).text)
        self.assertEqual(cl.get("/ajustes", follow_redirects=False).status_code, 200)  # continua logado
        self.cliente("teste", "senha-nova-9")
