"""Arte "mix" do R36S (app/meta/arte_r36s.py) e o gamelist.xml do worker (mescla com o que já está na pasta)."""
import ast
import io
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

from PIL import Image

from app import config
from app.catalog import catalogo
from app.indexer import store
from app.meta import arte_r36s, capas

AQUI = os.path.dirname(__file__)
WORKER = os.path.join(AQUI, "..", "worker", "minerva_entrega.py")   # o worker roda no host; a imagem não o leva


def png(w, h, cor=(200, 30, 30, 255)):
    b = io.BytesIO()
    Image.new("RGBA", (w, h), cor).save(b, "PNG")
    return b.getvalue()


def abrir(dados):
    im = Image.open(io.BytesIO(dados))
    return im, im.convert("RGBA")


class TestCompor(unittest.TestCase):
    def assertPerto(self, px, cor):                                                # a paleta arredonda 1–2 tons
        self.assertTrue(all(abs(a - b) <= 4 for a, b in zip(px, cor)) and px[3] == 255, px)

    def test_tela_e_capa(self):
        dados = arte_r36s.compor(png(256, 224), png(480, 640, (20, 20, 200, 255)))
        im, rgba = abrir(dados)
        self.assertEqual((im.size, im.mode), ((640, 480), "P"))                    # paleta, tela do R36S
        self.assertLess(len(dados), 120_000)
        self.assertEqual(rgba.getpixel((5, 5))[3], 0)                              # fundo transparente
        self.assertPerto(rgba.getpixel((635, 5)), (200, 30, 30))                    # tela no canto superior direito
        self.assertPerto(rgba.getpixel((60, 400)), (20, 20, 200))                   # capa no canto inferior esquerdo
        self.assertEqual(rgba.getpixel((300, 470))[3], 0)                          # tela não desce até o fim

    def test_so_uma_centralizada_e_pixel_art_ampliada(self):
        _, rgba = abrir(arte_r36s.compor(png(160, 144), None))                      # Game Boy: 160×144
        caixa = rgba.getchannel("A").getbbox()
        self.assertEqual((caixa[2] - caixa[0], caixa[3] - caixa[1]), (500, 450))   # ×3 (NEAREST) e depois ajuste
        self.assertEqual((caixa[0] + caixa[2]) // 2, 320)
        _, rgba = abrir(arte_r36s.compor(None, png(300, 300)))
        caixa = rgba.getchannel("A").getbbox()
        self.assertLessEqual(caixa[2] - caixa[0], 330 + 20)                        # capa sozinha (com sombra)
        self.assertIsNone(arte_r36s.compor(None, None))

    def test_snap_segue_symlink_do_git(self):
        urls = []

        def baixar(url):
            urls.append(url)
            if any(c in url for c in " <>\""):                                     # o urllib de verdade recusa
                raise ValueError("URL can't contain control characters")
            if url.endswith("Named_Snaps/Zelda%20_%20Link.png"):
                return b"Outro Nome (USA).png"                                    # symlink: o conteúdo é o caminho
            if url.endswith("Named_Snaps/Outro%20Nome%20%28USA%29.png"):
                return png(10, 10)
            raise OSError("404")
        self.assertEqual(arte_r36s.baixar_snap("Nintendo_-_Game_Boy", "Zelda & Link", baixar)[:4], arte_r36s.PNG)
        self.assertEqual(len(urls), 2)
        self.assertIsNone(arte_r36s.baixar_snap("Nintendo_-_Game_Boy", "Nada", baixar))


class TestObter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(config, "PASTA_CAPAS", self.tmp.name)
        self.p.start()
        self.con = store.conectar(":memory:")
        pid = catalogo.garantir_plataforma(self.con, "Nintendo - Game Boy")
        self.con.execute("INSERT INTO jogos(id, plataforma_id, chave, titulo, qtd_versoes, capa_fonte, capa_ref, capa_incerta) "
                         "VALUES(7, ?, 'tetris', 'Tetris', 1, 'libretro', 'Tetris (World)', 0)", (pid,))
        self.con.execute("INSERT INTO jogos(id, plataforma_id, chave, titulo, qtd_versoes) VALUES(8, ?, 'x', 'X', 1)", (pid,))
        self.con.commit()

    def tearDown(self):
        self.p.stop()
        self.con.close()
        self.tmp.cleanup()

    def test_compoe_uma_vez_e_guarda(self):
        pedidas = []

        def baixar(url):
            pedidas.append(url)
            return png(160, 144) if "Named_Snaps/Tetris%20%28World%29.png" in url else png(300, 300)
        a = arte_r36s.obter(self.con, 7, baixar=baixar)
        self.assertTrue(a and a.endswith(".png") and "7-r36s-" in a)
        self.assertEqual(len(pedidas), 2)                                           # capa + tela
        self.assertEqual(arte_r36s.obter(self.con, 7, baixar=baixar), a)
        self.assertEqual(len(pedidas), 2)                                           # em cache
        self.assertIsNone(arte_r36s.obter(self.con, 8, baixar=baixar))              # sem capa e sem nome do libretro
        self.assertIsNone(arte_r36s.obter(self.con, 999, baixar=baixar))
        capas.propor(self.con, 7, "libretro", None)                                 # capa trocada: monta de novo
        self.con.execute("UPDATE jogos SET capa_ref='Tetris (Japan)' WHERE id=7")
        b = arte_r36s.obter(self.con, 7, baixar=baixar)
        self.assertNotEqual(a, b)
        self.assertFalse(os.path.exists(a))


def _worker():
    fonte = open(WORKER, encoding="utf-8").read()
    nomes = {"mesclar_gamelist", "entradas_r36s"}
    nos = [n for n in ast.parse(fonte).body if isinstance(n, ast.FunctionDef) and n.name in nomes]
    ns = {"os": os, "ET": ET}
    exec(compile(ast.Module(body=nos, type_ignores=[]), "worker", "exec"), ns)
    return ns


@unittest.skipUnless(os.path.exists(WORKER), "worker não está na imagem")
class TestGamelist(unittest.TestCase):
    def setUp(self):
        self.w = _worker()

    def test_mescla_atualiza_e_tira_o_que_nao_existe(self):
        antigo = (b'<?xml version="1.0"?><gameList>'
                  b'<game><path>./Tetris (World).zip</path><name>tetris</name><playcount>4</playcount></game>'
                  b'<game><path>./Fantasma.zip</path><name>Fantasma</name></game>'
                  b'<game><path>./sub/Outro.zip</path><name>Outro</name></game></gameList>')
        novas = [{"path": "./Tetris (World).zip", "name": "Tetris", "image": "./downloaded_images/Tetris (World).png"},
                 {"path": "./Mario & Luigi.zip", "name": "Mario & Luigi <2>", "image": "./downloaded_images/Mario & Luigi.png"}]
        xml = self.w["mesclar_gamelist"](antigo, novas, {"Tetris (World).zip", "Mario & Luigi.zip"})
        self.assertTrue(xml.startswith(b'<?xml version="1.0"?>'))
        self.assertIn(b"Mario &amp; Luigi &lt;2&gt;", xml)                         # escapado
        raiz = ET.fromstring(xml)
        jogos = {g.findtext("path"): g for g in raiz.findall("game")}
        self.assertEqual(set(jogos), {"./Tetris (World).zip", "./Mario & Luigi.zip", "./sub/Outro.zip"})  # Fantasma saiu
        self.assertEqual((jogos["./Tetris (World).zip"].findtext("name"), jogos["./Tetris (World).zip"].findtext("playcount")),
                         ("Tetris", "4"))                                          # atualizou sem perder o resto
        self.assertEqual(len(ET.fromstring(self.w["mesclar_gamelist"](b"lixo<", novas, set())).findall("game")), 2)

    def test_entradas_com_m3u_e_discos_escondidos(self):
        locais = [("/m/FF7 (Disc 1).zip", 1, "roms/psx", "chd"), ("/m/FF7 (Disc 2).zip", 1, "roms/psx", "chd"),
                  ("/m/SMW.zip", 1, "roms/snes", None), ("/m/BIOS.zip", 1, "roms/snes", None)]
        info = {"/m/FF7 (Disc 1).zip": (1, "Final Fantasy VII"), "/m/FF7 (Disc 2).zip": (1, "Final Fantasy VII"),
                "/m/SMW.zip": (2, "Super Mario World"),
                ("saidas", "/m/FF7 (Disc 1).zip"): ["FF7.m3u", "!FF7 (Disc 1).chd"],
                ("saidas", "/m/FF7 (Disc 2).zip"): ["FF7.m3u", "!FF7 (Disc 2).chd"]}
        p = self.w["entradas_r36s"](locais, info)
        self.assertEqual(p["roms/snes"], [("SMW.zip", "Super Mario World", 2, False)])   # BIOS sem arte
        self.assertIn(("FF7.m3u", "Final Fantasy VII", 1, False), p["roms/psx"])
        self.assertIn(("FF7 (Disc 2).chd", "Final Fantasy VII", 1, True), p["roms/psx"])


class TestFormatos(unittest.TestCase):
    """Telas de cada console cabem na caixa delas (alto à direita) e não passam por cima da capa."""

    def test_tamanhos_de_tela_dos_consoles(self):
        for w, h in ((256, 240), (240, 160), (160, 144), (320, 240), (640, 480), (224, 288), (512, 448), (1280, 720)):
            with self.subTest(tela=(w, h)):
                dados = arte_r36s.compor(png(w, h, (250, 0, 0, 255)), png(480, 640, (0, 0, 250, 255)))
                _, rgba = abrir(dados)
                self.assertEqual(rgba.size, (640, 480))
                self.assertLess(len(dados), 120_000)
                vermelho = [(x, y) for x in range(0, 640, 8) for y in range(0, 480, 8) if rgba.getpixel((x, y))[0] > 200
                            and rgba.getpixel((x, y))[2] < 50]
                self.assertTrue(vermelho)
                self.assertGreaterEqual(min(x for x, _ in vermelho), 640 - 560)           # dentro da caixa da tela
                self.assertLessEqual(max(y for _, y in vermelho), 420)
                self.assertPerto(rgba.getpixel((40, 440)), (0, 0, 250))                   # capa por cima, inteira

    def assertPerto(self, px, cor):
        self.assertTrue(all(abs(a - b) <= 4 for a, b in zip(px, cor)) and px[3] == 255, px)

    def test_imagem_quebrada_nao_derruba(self):
        with self.assertRaises(Exception):
            arte_r36s.compor(b"nao e imagem", None)                                 # obter() pega e devolve None


class TestNomesLibretro(unittest.TestCase):
    """Sem casamento certo do libretro, a tela é buscada pelo nome do arquivo (Redump/No-Intro) e, no arcade, pelo título."""

    def setUp(self):
        from app.indexer.torrent import ler_torrent, nome_colecao
        from tests.util import torrent_sintetico
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(config, "PASTA_CAPAS", self.tmp.name)
        self.p.start()
        self.con = store.conectar(":memory:")
        ps1 = ["Minerva_Myrient", "Redump", "Sony - PlayStation"]
        url = "https://cdn.example/Minerva_Myrient%20-%20Redump%20-%20Sony%20-%20PlayStation.torrent"
        dados, _ = torrent_sintetico([(ps1 + ["Final Fantasy VII (USA) (Disc 1).zip"], 600, None),
                                      (ps1 + ["Final Fantasy VII (USA) (Disc 2).zip"], 600, None)])
        store.gravar_colecao(self.con, url, nome_colecao(url), "/x", ler_torrent(dados))
        self.ff7 = self.con.execute("SELECT id FROM jogos WHERE titulo='Final Fantasy VII'").fetchone()[0]
        self.con.execute("UPDATE jogos SET capa_fonte='launchbox', capa_ref='ff7.jpg' WHERE id=?", (self.ff7,))
        pid = catalogo.garantir_plataforma(self.con, "Arcade - FinalBurn Neo")
        self.con.execute("INSERT INTO jogos(id, plataforma_id, chave, titulo, qtd_versoes) VALUES(90, ?, 'c', 'Choky! Choky!', 1)", (pid,))
        self.con.commit()

    def tearDown(self):
        self.p.stop()
        self.con.close()
        self.tmp.cleanup()

    def test_nomes(self):
        self.assertEqual(arte_r36s.nomes_libretro(self.con, self.ff7), ["Final Fantasy VII (USA) (Disc 1)"])
        self.assertEqual(arte_r36s.nomes_libretro(self.con, 90), ["Choky! Choky!"])
        self.assertEqual(arte_r36s.nomes_libretro(self.con, 999), [])
        capas.propor(self.con, self.ff7, "libretro", "Final Fantasy VII (USA) (Disc 1)")
        self.assertEqual(arte_r36s.nomes_libretro(self.con, self.ff7), ["Final Fantasy VII (USA) (Disc 1)"])  # sem repetir

    def test_tela_pelo_nome_do_arquivo(self):
        def baixar(url):
            if "Named_Snaps/Final%20Fantasy%20VII%20%28USA%29%20%28Disc%201%29.png" in url:
                return png(320, 240, (250, 0, 0, 255))
            if "launchbox" in url or "gamesdb" in url:
                return png(300, 300, (0, 0, 250, 255))
            raise OSError("404")
        arq = arte_r36s.obter(self.con, self.ff7, baixar=baixar)
        _, rgba = abrir(open(arq, "rb").read())
        self.assertGreater(rgba.getpixel((630, 10))[0], 200)                       # tela achada e montada


def _worker_entrega(pc, artes):
    fonte = open(WORKER, encoding="utf-8").read()
    nomes = {"mesclar_gamelist", "entradas_r36s", "entregar_arte", "PASTA_ARTE"}
    nos = [n for n in ast.parse(fonte).body if (isinstance(n, ast.FunctionDef) and n.name in nomes)
           or (isinstance(n, ast.Assign) and any(getattr(t, "id", None) in nomes for t in n.targets))]
    pedidas = []

    def app_bytes(caminho):
        pedidas.append(caminho)
        return artes.get(int(caminho.rsplit("/", 1)[-1]))
    from types import SimpleNamespace
    ns = {"os": os, "ET": ET, "tempfile": tempfile, "base": SimpleNamespace(ps=pc.ps), "copiar": pc.copiar,
          "app_bytes": app_bytes}
    exec(compile(ast.Module(body=nos, type_ignores=[]), "worker", "exec"), ns)
    return ns, pedidas


@unittest.skipUnless(os.path.exists(WORKER), "worker não está na imagem")
class TestEntregaNoPC(unittest.TestCase):
    """entregar_arte de ponta a ponta contra um PC falso (pasta local que entende os comandos do worker)."""
    RAIZ = "E:/torrents/Jogos/Minerva"
    CARTAO = "Cartao R36S 04-12-2026/roms"

    def setUp(self):
        from tests.pc_falso import PCFalso
        self.tmp = tempfile.TemporaryDirectory()
        self.pc = PCFalso(self.tmp.name)
        self.arte = arte_r36s.compor(png(256, 224), png(300, 400))
        self.w, self.pedidas = _worker_entrega(self.pc, {1: self.arte, 2: self.arte, 3: self.arte, 4: None})
        self.locais, self.info = [], {}
        for jid, titulo, sub, arqs, saidas in (
                (1, "Final Fantasy VII", "psx", ["FF7 (Disc 1).zip", "FF7 (Disc 2).zip"],
                 lambda a: ["Final Fantasy VII (USA).m3u", "!" + a[:-4] + ".chd"]),
                (2, "Bomberman '93", "pcengine", ["Bomberman '93 (USA).zip"], None),
                (3, "Mario & Luigi", "gba", ["Mario & Luigi - Superstar Saga (USA).zip"], None),
                (4, "Sem Arte Nenhuma", "gba", ["Sem Arte (Brazil).zip"], None)):
            for a in arqs:
                c = f"/host/{a}"
                self.locais.append((c, 1, f"{self.CARTAO}/{sub}", "chd" if saidas else None))
                self.info[c] = (jid, titulo)
                if saidas:
                    self.info[("saidas", c)] = saidas(a)
        self.locais.append(("/host/BIOS (World).zip", 1, f"{self.CARTAO}/gba", None))      # sem arte (BIOS/pai)
        for c, _, sub, _ in self.locais:                                                 # o que a cópia já gravou
            pasta = self.pc.local(f"{self.RAIZ}/{sub}")
            os.makedirs(pasta, exist_ok=True)
            for n in self.info.get(("saidas", c)) or [os.path.basename(c)]:
                open(os.path.join(pasta, n.lstrip("!")), "w").close()

    def tearDown(self):
        self.tmp.cleanup()

    def entregar(self):
        return self.w["entregar_arte"]("pc", self.RAIZ, self.w["entradas_r36s"](self.locais, self.info))

    def gamelist(self, sub):
        raiz = ET.parse(self.pc.local(f"{self.RAIZ}/{self.CARTAO}/{sub}/gamelist.xml")).getroot()
        return {g.findtext("path"): g for g in raiz.findall("game")}

    def test_cartao_completo(self):
        com, sem = self.entregar()
        self.assertEqual((com, sem), (3, ["Sem Arte Nenhuma"]))
        self.assertEqual(sorted(self.pedidas), ["/api/worker/arte/1", "/api/worker/arte/2", "/api/worker/arte/3",
                                                "/api/worker/arte/4"])                 # uma vez por jogo (FF7: 2 discos)
        psx = self.gamelist("psx")
        self.assertEqual(psx["./Final Fantasy VII (USA).m3u"].findtext("image"),
                         "./downloaded_images/Final Fantasy VII (USA).png")
        self.assertEqual([psx[f"./FF7 (Disc {i}).chd"].findtext("hidden") for i in (1, 2)], ["true", "true"])
        self.assertEqual(len(psx), 3)
        pce = self.gamelist("pcengine")["./Bomberman '93 (USA).zip"]                     # apóstrofo no caminho
        self.assertEqual(pce.findtext("name"), "Bomberman '93")
        gba = self.gamelist("gba")
        self.assertEqual(gba["./Mario & Luigi - Superstar Saga (USA).zip"].findtext("name"), "Mario & Luigi")
        self.assertIsNone(gba["./Sem Arte (Brazil).zip"].find("image"))                  # entra, sem imagem
        self.assertNotIn("./BIOS (World).zip", gba)
        for sub, img in (("psx", "Final Fantasy VII (USA).png"), ("pcengine", "Bomberman '93 (USA).png"),
                         ("gba", "Mario & Luigi - Superstar Saga (USA).png")):
            arq = self.pc.local(f"{self.RAIZ}/{self.CARTAO}/{sub}/downloaded_images/{img}")
            self.assertEqual(open(arq, "rb").read(), self.arte)
        self.assertFalse(any("não conhece" in c for c in self.pc.comandos))
        self.assertFalse(os.path.exists(self.pc.local(f"{self.RAIZ}/{self.CARTAO}/gba/gamelist.xml.minerva")))

    def test_de_novo_nao_duplica_e_preserva_o_que_ja_existia(self):
        pasta = self.pc.local(f"{self.RAIZ}/{self.CARTAO}/gba")
        open(os.path.join(pasta, "Zelda (USA).gba"), "w").close()
        with open(os.path.join(pasta, "gamelist.xml"), "w", encoding="utf-8") as f:
            f.write('<?xml version="1.0"?><gameList><game><path>./Zelda (USA).gba</path><name>Zelda</name>'
                    '<favorite>true</favorite></game><game><path>./Apagado.zip</path><name>X</name></game></gameList>')
        self.entregar()
        antes = open(os.path.join(pasta, "gamelist.xml"), "rb").read()
        self.entregar()
        self.assertEqual(open(os.path.join(pasta, "gamelist.xml"), "rb").read(), antes)   # idempotente
        gba = self.gamelist("gba")
        self.assertEqual(gba["./Zelda (USA).gba"].findtext("favorite"), "true")
        self.assertNotIn("./Apagado.zip", gba)
        self.assertEqual(len(gba), 3)

    def test_pc_que_falha_levanta(self):
        def falha(pc, script, timeout=300):
            from types import SimpleNamespace
            return SimpleNamespace(returncode=1, stdout="", stderr="Acesso negado")
        self.w["base"].ps = falha
        with self.assertRaises(RuntimeError):                                             # main() pega e só avisa
            self.entregar()


@unittest.skipUnless(os.path.exists(WORKER), "worker não está na imagem")
class TestContratoAppWorker(unittest.TestCase):
    """O app manda arte_jogo/arte_nome por arquivo e a rota /api/worker/arte/{id}; o worker tem que usar os mesmos."""

    def test_campos_e_rota(self):
        fonte = open(WORKER, encoding="utf-8").read()
        for trecho in ('a.get("arte_jogo")', 'a.get("arte_nome")', '"/api/worker/arte/', "entregar_arte(pc, pasta",
                       'p["_saidas"]'):
            self.assertIn(trecho, fonte)
        app_fonte = open(os.path.join(AQUI, "..", "app", "pedidos.py"), encoding="utf-8").read()
        self.assertIn('{"arte_jogo": r[0], "arte_nome": r[1]}', app_fonte)
        main = open(os.path.join(AQUI, "..", "app", "main.py"), encoding="utf-8").read()
        self.assertIn('@app.get("/api/worker/arte/{jogo_id}"', main)
