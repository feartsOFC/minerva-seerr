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
            if "Named_Snaps/Zelda%20_%20Link.png" in url:
                return b"Outro Nome (USA).png"                                    # symlink: o conteúdo é o caminho
            if url.endswith("Named_Snaps/Outro%20Nome%20%28USA%29.png") or url.endswith("Named_Snaps/Outro Nome (USA).png"):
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
