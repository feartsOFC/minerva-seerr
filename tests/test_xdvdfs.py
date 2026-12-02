"""Pasta extraída do Xbox 360: o extrator de XDVDFS do worker, com ISOs sintéticas (XGD2/XGD3, árvore, erros)."""
import ast
import os
import struct
import tempfile
import unittest

AQUI = os.path.dirname(__file__)
WORKER = os.path.join(AQUI, "..", "worker", "minerva_entrega.py")   # o worker roda no host; a imagem não o leva
NOMES = {"XDVDFS", "XDVDFS_INICIOS", "SETOR", "extrair_xiso", "_lotes", "_lista_ps"}


def _carregar():
    """Só o extrator, sem importar o worker (que lê a configuração de produção)."""
    fonte = open(WORKER, encoding="utf-8").read()
    arv = ast.parse(fonte)
    nos = [n for n in arv.body if (isinstance(n, ast.FunctionDef) and n.name in NOMES)
           or (isinstance(n, ast.Assign) and any(getattr(t, "id", None) in NOMES for t in n.targets))]
    ns = {"os": os, "struct": struct}
    exec(compile(ast.Module(body=nos, type_ignores=[]), "worker", "exec"), ns)
    return ns


_NS = _carregar() if os.path.exists(WORKER) else {}
extrair_xiso = _NS.get("extrair_xiso")
S = 2048


def entrada(esq, dire, setor, tam, attr, nome):
    b = struct.pack("<HHIIBB", esq, dire, setor, tam, attr, len(nome)) + nome.encode()
    return b + b"\0" * (-len(b) % 4)


def iso(caminho, inicio, quebrar=False):
    """raiz: default.xex (esq → media/, dir → leia.txt); media/: a.bin. Arquivo esparso."""
    xex, txt, abin = b"XEX2" + b"x" * 5000, b"ola", bytes(range(256)) * 20
    media = entrada(0, 0, 40, len(abin), 0x20, "a.bin")
    e_media = entrada(0, 0, 36, len(media), 0x10, "media")
    e_txt = entrada(0, 0, 38, len(txt) if not quebrar else 10 ** 9, 0x20, "leia.txt")
    pos_media = len(entrada(1, 1, 0, 0, 0, "default.xex"))
    raiz = entrada(pos_media // 4, (pos_media + len(e_media)) // 4, 34, len(xex), 0x20, "default.xex") + e_media + e_txt
    with open(caminho, "wb") as f:
        def put(setor, dados):
            f.seek(inicio + setor * S)
            f.write(dados)
        put(32, b"MICROSOFT*XBOX*MEDIA" + struct.pack("<II", 33, len(raiz)))
        put(33, raiz + b"\xff" * (S - len(raiz)))
        put(34, xex)
        put(36, media)
        put(38, txt)
        put(40, abin)


@unittest.skipUnless(extrair_xiso, "worker fora da imagem")
class TestXdvdfs(unittest.TestCase):
    def test_extrai_xgd2_e_xgd3(self):
        for inicio in (0xFD90000, 0x2080000):
            with tempfile.TemporaryDirectory() as d:
                iso(os.path.join(d, "j.iso"), inicio)
                n, maior = extrair_xiso(os.path.join(d, "j.iso"), os.path.join(d, "out"))
                self.assertEqual(n, 3)
                self.assertEqual(maior, 5120)
                arqs = sorted(os.path.relpath(os.path.join(a, x), os.path.join(d, "out"))
                              for a, _, xs in os.walk(os.path.join(d, "out")) for x in xs)
                self.assertEqual(arqs, ["default.xex", "leia.txt", os.path.join("media", "a.bin")])
                self.assertEqual(open(os.path.join(d, "out", "media", "a.bin"), "rb").read(), bytes(range(256)) * 20)
                self.assertTrue(open(os.path.join(d, "out", "default.xex"), "rb").read().startswith(b"XEX2"))

    def test_iso_errada_ou_incompleta(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "nada.iso"), "wb") as f:
                f.write(b"\0" * 200000)
            with self.assertRaisesRegex(RuntimeError, "não é uma ISO de Xbox"):
                extrair_xiso(os.path.join(d, "nada.iso"), os.path.join(d, "o1"))
            iso(os.path.join(d, "q.iso"), 0, quebrar=True)
            with self.assertRaisesRegex(RuntimeError, "incompleta"):
                extrair_xiso(os.path.join(d, "q.iso"), os.path.join(d, "o2"))


@unittest.skipUnless(extrair_xiso, "worker fora da imagem")
class TestLotes(unittest.TestCase):
    def test_comando_do_powershell_cabe_no_windows(self):
        import base64
        rels = [f"Red Dead Redemption/5454082B/00007000/0123456789ABCDEF.data/Data{i:04d}" for i in range(120)]
        lotes = list(_NS["_lotes"](rels))
        self.assertEqual([x for l in lotes for x in l], rels)          # nada perdido, mesma ordem
        for l in lotes:
            cmd = f"{_NS['_lista_ps'](l)} | % {{ (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path 'D:/x' $_)).Hash }}"
            self.assertLess(len(base64.b64encode(cmd.encode("utf-16-le"))), 7000)


if __name__ == "__main__":
    unittest.main()
