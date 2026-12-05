"""Arte "mix" para o R36S (ArkOS/EmulationStation): uma imagem 640×480 por jogo, com a tela do jogo e a capa.

Padrão de uma coleção já organizada do usuário (04/12/2026):
- canvas 640×480 transparente (a tela do R36S);
- tela do jogo (Named_Snaps do libretro-thumbnails) ajustada em 560×420 no canto superior direito;
- capa com até 250×300 no canto inferior esquerdo, com sombra suave;
- só uma das duas: centralizada; pixel art pequena ampliada antes em fator inteiro (NEAREST);
- PNG com paleta (256 cores, FASTOCTREE, sem pontilhado): ~50–80 KB.
O worker grava em `<pasta do console>/downloaded_images/<nome da ROM>.png` e põe o jogo no gamelist.xml.

Capa = a capa que o Minerva já escolheu (qualquer fonte). Tela = Named_Snaps com o nome do libretro do jogo (a capa
escolhida, se veio do libretro, ou a candidata certa do libretro); sem isso, o nome do arquivo da versão principal
(No-Intro/Redump usam os mesmos nomes do libretro) e, no arcade, o título (o FBNeo nomeia pela descrição). Nenhuma
tela achada: vai só a capa.
"""
import glob
import hashlib
import io
import logging
import os
import posixpath
import urllib.parse

from .. import config
from . import capas, libretro

log = logging.getLogger("minerva.arte")

LARGURA, ALTURA = 640, 480
TELA = (560, 420)            # caixa da tela do jogo (canto superior direito)
CAPA = (250, 300)            # caixa da capa (canto inferior esquerdo)
SO_TELA = (600, 450)         # sozinha, centralizada
SO_CAPA = (330, 440)
MARGEM = 10
SNAP = "https://raw.githubusercontent.com/libretro-thumbnails/{repo}/master/Named_Snaps/{nome}.png"
PNG = b"\x89PNG"
VERSAO = 2                   # entra no nome do cache: subir quando a montagem mudar (refaz as artes já guardadas)


def _abrir(dados: bytes):
    from PIL import Image
    im = Image.open(io.BytesIO(dados))
    im.load()
    return im.convert("RGBA")


def baixar_snap(repo: str, nome: str, baixar=libretro._get) -> bytes | None:
    """PNG da tela do jogo no libretro-thumbnails, ou None. Segue os symlinks do git (o "arquivo" é um caminho)."""
    url = SNAP.format(repo=repo, nome=urllib.parse.quote(libretro.sanitizar(nome)))
    for _ in range(3):
        try:
            dados = baixar(url)
        except Exception:  # noqa: BLE001 — 404 ou rede: sem tela
            return None
        if dados[:4] == PNG:
            return dados
        alvo = dados.decode("utf-8", "replace").strip()
        if not alvo or len(alvo) > 300 or "\n" in alvo or not alvo.lower().endswith(".png"):
            return None
        # o alvo vem cru ("Final Fantasy VII (USA).png"): codifica, senão o urllib recusa o espaço
        url = "https://" + posixpath.normpath(posixpath.join(posixpath.dirname(url.split("://", 1)[1]),
                                                             urllib.parse.quote(alvo)))
    return None


def _caber(im, caixa, pixel=True):
    """Ajusta `im` dentro de `caixa` (mantém a proporção). Pixel art pequena: amplia em fator inteiro com NEAREST."""
    from PIL import Image
    w, h = im.size
    k = min(caixa[0] // w, caixa[1] // h)
    if pixel and k >= 2:
        im = im.resize((w * k, h * k), Image.NEAREST)
        w, h = im.size
    f = min(caixa[0] / w, caixa[1] / h)
    if abs(f - 1) > 0.01:
        im = im.resize((max(1, round(w * f)), max(1, round(h * f))), Image.LANCZOS)
    return im


def _sombra(base, im, x, y, raio=8, desloc=5):
    from PIL import Image, ImageFilter
    s = Image.new("RGBA", base.size, (0, 0, 0, 0))
    bloco = Image.new("RGBA", im.size, (0, 0, 0, 150))
    s.paste(bloco, (x + desloc, y + desloc), im.getchannel("A"))
    base.alpha_composite(s.filter(ImageFilter.GaussianBlur(raio)))


def compor(tela: bytes | None, capa: bytes | None) -> bytes | None:
    """PNG 640×480 com paleta, ou None sem nenhuma das duas imagens."""
    from PIL import Image
    if not tela and not capa:
        return None
    base = Image.new("RGBA", (LARGURA, ALTURA), (0, 0, 0, 0))
    t = _abrir(tela) if tela else None
    c = _abrir(capa) if capa else None
    if t and c:
        t = _caber(t, TELA)
        base.alpha_composite(t, (LARGURA - t.width, 0))
        c = _caber(c, CAPA, pixel=False)
        x, y = MARGEM, ALTURA - c.height - MARGEM
        _sombra(base, c, x, y)
        base.alpha_composite(c, (x, y))
    else:
        im = _caber(t, SO_TELA) if t else _caber(c, SO_CAPA, pixel=False)
        x, y = (LARGURA - im.width) // 2, (ALTURA - im.height) // 2
        if c:
            _sombra(base, im, x, y)
        base.alpha_composite(im, (x, y))
    pal = base.quantize(256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    # o octree junta o fundo com a ponta da sombra (alpha 1–2): a cor do fundo volta a ser transparente de verdade
    cantos = [xy for xy in ((0, 0), (LARGURA - 1, 0), (0, ALTURA - 1), (LARGURA - 1, ALTURA - 1)) if base.getpixel(xy)[3] == 0]
    if cantos:
        cores = pal.getpalette("RGBA")
        i = pal.getpixel(cantos[0])
        cores[i * 4 + 3] = 0
        pal.putpalette(cores, "RGBA")
    saida = io.BytesIO()
    pal.save(saida, "PNG", optimize=True)
    return saida.getvalue()


def nomes_libretro(con, jogo_id: int) -> list[str]:
    """Nomes a tentar no Named_Snaps, do mais certo ao menos: casamento certo do libretro (capa escolhida ou
    candidata), nome do 1º arquivo da versão principal sem extensão e, no arcade, o título."""
    from ..catalog import catalogo
    d = catalogo.jogo(con, jogo_id)
    if not d:
        return []
    j = (d.get("capa_fonte"), d.get("capa_ref"), d.get("capa_incerta"), d.get("principal"), d.get("titulo"), d.get("sistema"))
    nomes = []
    if j[0] == "libretro" and j[1] and not j[2]:
        nomes.append(j[1])
    r = con.execute("SELECT ref FROM capas_candidatas WHERE jogo_id=? AND fonte='libretro' AND incerta=0",
                    (jogo_id,)).fetchone()
    if r:
        nomes.append(r[0])
    a = con.execute("SELECT nome FROM arquivos WHERE jogo_id=? AND versao_chave=? ORDER BY nome LIMIT 1",
                    (jogo_id, j[3])).fetchone() if j[3] else None
    if a:
        nomes.append(os.path.splitext(a[0].rsplit("/", 1)[-1])[0])
    if (j[5] or "").startswith("Arcade - "):
        nomes.append(j[4])
    return list(dict.fromkeys(n for n in nomes if n))


def obter(con, jogo_id: int, baixar=libretro._get) -> str | None:
    """Caminho do PNG pronto (em cache ao lado das capas), ou None se o jogo não tem nem capa nem tela."""
    r = con.execute("SELECT j.capa_fonte, j.capa_ref, p.libretro_repo FROM jogos j "
                    "JOIN plataformas p ON p.id=j.plataforma_id WHERE j.id=?", (jogo_id,)).fetchone()
    if not r:
        return None
    nomes = nomes_libretro(con, jogo_id)
    chave = hashlib.sha1(f"{VERSAO}|{r[0]}|{r[1]}|{'|'.join(nomes)}".encode()).hexdigest()[:10]
    pasta = os.path.join(config.PASTA_CAPAS, f"{jogo_id // 1000:03d}")
    arq = os.path.join(pasta, f"{jogo_id}-r36s-{chave}.png")
    if os.path.exists(arq):
        return arq
    caminho_capa = capas.obter(con, jogo_id, baixar=baixar) if r[0] else None
    capa = open(caminho_capa, "rb").read() if caminho_capa else None
    tela = None
    for nome in nomes if r[2] else []:
        tela = baixar_snap(r[2], nome, baixar)
        if tela:
            break
    try:
        png = compor(tela, capa)
    except Exception as e:  # noqa: BLE001 — imagem quebrada: sem arte (a entrega segue)
        log.warning("arte R36S do jogo %s: %s", jogo_id, e)
        return None
    if not png:
        return None
    os.makedirs(pasta, exist_ok=True)
    for velho in glob.glob(os.path.join(pasta, f"{jogo_id}-r36s-*.png")):
        os.remove(velho)
    with open(arq + ".tmp", "wb") as f:
        f.write(png)
    os.replace(arq + ".tmp", arq)
    return arq
