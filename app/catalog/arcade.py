"""Arcade (FinalBurn Neo): nomes, clones, BIOS e sistema de cada jogo, a partir do DAT oficial do FBNeo.

No torrent os arquivos têm só o nome curto ("kof98.zip"). O DAT diz o nome de verdade ("The King of Fighters '98 -
The Slugfest …"), quem é clone de quem (`cloneof`), do que o jogo depende (`romof`: jogo-pai e/ou BIOS) e o
driver (`sourcefile`), que separa Neo Geo, CPS1, CPS2 e CPS3 do resto.

O set do Minerva é dividido ("split"): o clone só traz o que muda, então pedir um clone leva junto o pai e a BIOS.
"""
import logging
import os
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass

log = logging.getLogger("minerva.arcade")

DAT_URL = ("https://raw.githubusercontent.com/libretro/FBNeo/master/dats/"
           "FinalBurn%20Neo%20(ClrMame%20Pro%20XML%2C%20Arcade%20only).dat")
REBAIXAR = 7 * 86400

# (sistema da plataforma, regra pelo sourcefile do DAT)
SISTEMAS = [
    ("Arcade - Neo Geo", re.compile(r"^neogeo/")),
    ("Arcade - Capcom CPS1", re.compile(r"/d_cps1\.cpp$")),
    ("Arcade - Capcom CPS2", re.compile(r"/d_cps2[^/]*\.cpp$")),
    ("Arcade - Capcom CPS3", re.compile(r"/d_cps3\.cpp$")),
]
SISTEMA_PADRAO = "Arcade - FinalBurn Neo"
PIRATA = re.compile(r"\b(bootleg|hack)\b", re.I)


@dataclass
class Jogo:
    nome: str                 # nome curto ("kof98")
    descricao: str            # "The King of Fighters '98 - The Slugfest / … (NGM-2420)"
    cloneof: str | None = None
    romof: str | None = None
    bios: bool = False
    sourcefile: str = ""
    ano: str = ""
    fabricante: str = ""


def ler_dat(caminho_ou_bytes) -> dict:
    """nome curto → Jogo. Aceita caminho ou bytes (testes)."""
    import io
    fonte = io.BytesIO(caminho_ou_bytes) if isinstance(caminho_ou_bytes, bytes) else caminho_ou_bytes
    r = {}
    for _, e in ET.iterparse(fonte):
        if e.tag in ("game", "machine"):
            n = e.get("name")
            r[n] = Jogo(n, (e.findtext("description") or n).strip(), e.get("cloneof"), e.get("romof"),
                        e.get("isbios") == "yes", e.get("sourcefile") or "", e.findtext("year") or "",
                        e.findtext("manufacturer") or "")
            e.clear()
    return r


def carregar_dat(pasta: str, baixar=None) -> dict:
    """DAT em cache (`pasta/fbneo-arcade.dat`), baixado de novo a cada 7 dias. Sem DAT: {} (nomes curtos)."""
    os.makedirs(pasta, exist_ok=True)
    arq = os.path.join(pasta, "fbneo-arcade.dat")
    velho = not os.path.exists(arq) or time.time() - os.path.getmtime(arq) > REBAIXAR
    if velho:
        try:
            dados = (baixar or _baixar)(DAT_URL)
            with open(arq + ".tmp", "wb") as f:
                f.write(dados)
            os.replace(arq + ".tmp", arq)
        except Exception as e:  # noqa: BLE001
            log.warning("DAT do FBNeo não baixou (%s); usando o cache, se houver", e)
    if not os.path.exists(arq):
        return {}
    try:
        return ler_dat(arq)
    except ET.ParseError as e:
        log.warning("DAT do FBNeo inválido: %s", e)
        return {}


def _baixar(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "minerva-seerr (indexador self-hosted)"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def sistema(j: Jogo | None) -> str:
    if j:
        for nome, rx in SISTEMAS:
            if rx.search(j.sourcefile):
                return nome
    return SISTEMA_PADRAO


def titulo(descricao: str) -> str:
    """'Street Fighter II: The World Warrior (World 910522)' → 'Street Fighter II: The World Warrior';
    nomes alternativos ('A / B') ficam só com o primeiro."""
    t = descricao.split(" / ")[0]
    t = re.sub(r"(\s*\([^()]*\))+\s*$", "", t).strip()
    return t or descricao


def rotulo(descricao: str, nome: str) -> str:
    """Parênteses da descrição + nome curto: 'World 910522 · sf2'."""
    m = re.findall(r"\(([^()]*)\)", descricao)
    return " · ".join([x for x in m if x] + [nome])


def requer(nome: str, dat: dict, presentes: set) -> list:
    """Cadeia de dependências (romof) que existe no torrent: clone → pai → BIOS."""
    r, atual, vistos = [], dat.get(nome), {nome}
    while atual and atual.romof and atual.romof not in vistos:
        vistos.add(atual.romof)
        if atual.romof in presentes:
            r.append(atual.romof)
        atual = dat.get(atual.romof)
    return r


def ordem(j: Jogo | None) -> int:
    """Versão principal primeiro: 0 = jogo-pai, 1 = clone, 2 = bootleg/hack."""
    if j and PIRATA.search(j.descricao):
        return 2
    return 1 if j and j.cloneof else 0
