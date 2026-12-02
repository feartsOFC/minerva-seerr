"""Capas do LaunchBox Games Database (gamesdb.launchbox-app.com) — terceira fonte, depois do libretro e do IGDB.

O LaunchBox publica o banco inteiro num arquivo só (Metadata.zip, ~110 MB, atualizado todo dia): nome, plataforma,
nomes alternativos e as imagens de cada jogo. Em vez de raspar a página de busca, baixamos esse arquivo no máximo
uma vez por semana, lemos só as plataformas que temos e guardamos um índice pequeno (chave do título → imagem
"Box - Front", mais lombada, disco e cartucho para a caixa 3D). O casamento é local; as imagens vêm de
images.launchbox-app.com só quando alguém abre a capa.

Ordem de tentativa: chave igual (também os nomes alternativos) → mesma chave sem espaços ("Alter Ego" × "AlterEgo")
→ difflib ≥ 0,9 com a mesma trava de números do libretro (incerto).
"""
import difflib
import json
import os
import re
import time
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

from .libretro import numeros

ZIP_URL = "https://gamesdb.launchbox-app.com/Metadata.zip"
IMG = "https://images.launchbox-app.com/{arquivo}"
UA = "minerva-seerr/0.1 (capas)"
VALIDADE = 7 * 86400

# Sistema do catálogo → plataformas do LaunchBox, na ordem de tentativa.
PLATAFORMAS = {
    "Microsoft - Xbox 360": ["Microsoft Xbox 360"],
    "Microsoft - Xbox": ["Microsoft Xbox"],
    "Sony - PlayStation 2": ["Sony Playstation 2"],
    "Sony - PlayStation": ["Sony Playstation"],
    "Sony - PlayStation 3": ["Sony Playstation 3"],
    "Sony - PlayStation Portable": ["Sony PSP", "Sony PSP Minis"],
    "Nintendo - Super Nintendo Entertainment System": ["Super Nintendo Entertainment System"],
    "Nintendo - Nintendo 64": ["Nintendo 64"],
    "Nintendo - Nintendo Entertainment System": ["Nintendo Entertainment System"],
    "Nintendo - Game Boy": ["Nintendo Game Boy"],
    "Nintendo - Game Boy Color": ["Nintendo Game Boy Color"],
    "Nintendo - Game Boy Advance": ["Nintendo Game Boy Advance"],
    "Nintendo - GameCube": ["Nintendo GameCube"],
    "Nintendo - Wii": ["Nintendo Wii"],
    "Nintendo - Nintendo DS": ["Nintendo DS"],
    "Sega - Mega Drive - Genesis": ["Sega Genesis"],
    "Sega - Dreamcast": ["Sega Dreamcast"],
    "Sega - Saturn": ["Sega Saturn"],
    "Sega - Master System - Mark III": ["Sega Master System"],
    "Sega - Mega CD & Sega CD": ["Sega CD"],
    "Sega - 32X": ["Sega 32X"],
    "Sega - Game Gear": ["Sega Game Gear"],
    "Atari - Atari 2600": ["Atari 2600"],
    "Atari - Atari 5200": ["Atari 5200"],
    "Atari - Atari 7800": ["Atari 7800"],
    "SNK - NeoGeo Pocket": ["SNK Neo Geo Pocket"],
    "SNK - NeoGeo Pocket Color": ["SNK Neo Geo Pocket Color"],
    "Bandai - WonderSwan": ["WonderSwan"],
    "Bandai - WonderSwan Color": ["WonderSwan Color"],
    "NEC - PC Engine - TurboGrafx-16": ["NEC TurboGrafx-16"],
    "NEC - PC Engine CD & TurboGrafx CD": ["NEC TurboGrafx-CD"],
    "Microsoft - MSX": ["Microsoft MSX"],
    "Microsoft - MSX2": ["Microsoft MSX2"],
    "Arcade - Neo Geo": ["SNK Neo Geo AES", "SNK Neo Geo MVS", "Arcade"],
    "eXo - DOS": ["MS-DOS"],
    "eXo - ScummVM": ["ScummVM", "MS-DOS"],
    "Atari - Atari Lynx": ["Atari Lynx"],
    "Coleco - ColecoVision": ["ColecoVision"],
    "Mattel - Intellivision": ["Mattel Intellivision"],
    "GCE - Vectrex": ["GCE Vectrex"],
    "Sega - SG-1000": ["Sega SG-1000"],
    "Magnavox - Odyssey 2": ["Magnavox Odyssey 2"],
    "Nintendo - Virtual Boy": ["Nintendo Virtual Boy"],
    "Nintendo - Pokemon Mini": ["Nintendo Pokemon Mini"],
    "SNK - Neo Geo CD": ["SNK Neo Geo CD"],
}
REGIOES = ["North America", "United States", "World", None, "Europe", "United Kingdom", "Brazil", "Japan"]


def plataformas(sistema: str) -> list[str]:
    if sistema in PLATAFORMAS:
        return PLATAFORMAS[sistema]
    return ["Arcade"] if sistema.startswith("Arcade - ") else []


def chave(titulo: str) -> str:
    """Como catalog.titles.chave_titulo, sem o "The" da frente (o LaunchBox usa "The Legend of...")."""
    t = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode().casefold().replace("&", " and ")
    t = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", t)).strip()
    return t[4:] if t.startswith("the ") else t


TIPOS = ("Box - Front", "Box - Spine", "Disc", "Cart - Front")  # → frente, lombada, disco, cartucho
# Sem "Box - Front": a melhor arte com cara de capa, nesta ordem (fonte "launchbox_alt", última opção da escolha).
# Telas de título/prints ficam de fora (decisão do usuário, 01/12/2026).
ALTERNATIVAS = ("Box - Front - Reconstructed", "Fanart - Box - Front", "Box - 3D", "Advertisement Flyer - Front",
                "Cart - Front", "Fanart - Cart - Front", "Disc", "Fanart - Disc")


def montar_indice(arquivo_zip: str, plats: set[str]) -> dict:
    """Lê o Metadata.xml de dentro do zip (sem extrair).
    → {"chaves": {plataforma: {chave: id}}, "imagens": {id: [frente, lombada, disco, cartucho]},
       "alt": {id: arte alternativa}, "pop": {id: [nota da comunidade 0–5, votos]}}; jogo sem frente só entra com
       arte alternativa (frente = None)."""
    jogo, nomes, imgs, pop = {}, {}, {}, {}
    with zipfile.ZipFile(arquivo_zip) as z, z.open("Metadata.xml") as f:
        for _, el in ET.iterparse(f):
            tag = el.tag
            if tag == "Game":
                p = el.findtext("Platform")
                if p in plats:
                    i = el.findtext("DatabaseID")
                    jogo[i] = p
                    nomes.setdefault(i, []).append(el.findtext("Name") or "")
                    try:  # popularidade lá fora (ranking "Em alta"): votos da comunidade do LaunchBox
                        votos = int(el.findtext("CommunityRatingCount") or 0)
                        if votos:
                            pop[i] = [round(float(el.findtext("CommunityRating") or 0), 2), votos]
                    except ValueError:
                        pass
                el.clear()
            elif tag == "GameAlternateName":
                i = el.findtext("DatabaseID")
                if i in jogo:
                    nomes[i].append(el.findtext("AlternateName") or "")
                el.clear()
            elif tag == "GameImage":
                i, t = el.findtext("DatabaseID"), el.findtext("Type")
                if i in jogo and (t in TIPOS or t in ALTERNATIVAS):
                    r = el.findtext("Region")
                    peso = REGIOES.index(r) if r in REGIOES else len(REGIOES)
                    atual = imgs.setdefault(i, {}).get(t)
                    if atual is None or peso < atual[0]:
                        imgs[i][t] = (peso, el.findtext("FileName"))
                el.clear()
            elif tag in ("Emulator", "EmulatorPlatform", "Platform") and len(el):  # blocos do fim; Platform
                el.clear()                                                     # dentro de Game não tem filhos
    imagens = {i: [v.get(t, (0, None))[1] for t in TIPOS] for i, v in imgs.items() if "Box - Front" in v}
    alt = {}
    for i, v in imgs.items():
        if i not in imagens:
            t = next((t for t in ALTERNATIVAS if t in v), None)
            if t:
                alt[i] = v[t][1]
                imagens[i] = [None] + [v.get(x, (0, None))[1] for x in TIPOS[1:]]
    chaves: dict = {}
    # com capa de verdade primeiro, depois melhor região da frente: se dois jogos dão a mesma chave, fica esse
    for i in sorted(imagens, key=lambda i: (i in alt, imgs[i].get("Box - Front", (9,))[0])):
        por_chave = chaves.setdefault(jogo[i], {})
        for n in nomes[i]:
            k = chave(n)
            if k:
                por_chave.setdefault(k, i)
    return {"chaves": chaves, "imagens": imagens, "alt": alt, "pop": {i: v for i, v in pop.items() if i in imagens}}


def _baixar(url: str, destino: str):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=600) as r, open(destino, "wb") as f:
        while bloco := r.read(1 << 20):
            f.write(bloco)


def indice(pasta_cache: str, baixar=_baixar) -> dict:
    """Índice em cache (7 dias). Sem rede, usa o velho; sem nada, devolve vazio."""
    os.makedirs(pasta_cache, exist_ok=True)
    arq = os.path.join(pasta_cache, "launchbox.json")
    ind = None
    if os.path.exists(arq) and time.time() - os.path.getmtime(arq) < VALIDADE:
        with open(arq, encoding="utf-8") as f:
            ind = json.load(f)
        if "pop" not in ind or "alt" not in ind:  # cache de antes do ranking / da arte alternativa: refaz já
            ind = None
    if ind is None:
        zipado = os.path.join(pasta_cache, "launchbox-Metadata.zip")
        try:
            baixar(ZIP_URL, zipado)
            todas = {p for v in PLATAFORMAS.values() for p in v} | {"Arcade"}
            ind = montar_indice(zipado, todas)
            with open(arq + ".tmp", "w", encoding="utf-8") as f:
                json.dump(ind, f)
            os.replace(arq + ".tmp", arq)
        except Exception:  # noqa: BLE001 — sem rede ou zip quebrado: fica com o que tiver
            ind = json.load(open(arq, encoding="utf-8")) if os.path.exists(arq) else {}
        finally:
            if os.path.exists(zipado):
                os.remove(zipado)
    return ind if "chaves" in ind else {}  # índice do formato antigo (sem extras) = refaz na próxima


class Casador:
    """Casamento de títulos de um sistema contra o índice."""

    def __init__(self, ind: dict, sistema: str):
        self.tabelas = [ind.get("chaves", {}).get(p, {}) for p in plataformas(sistema)]
        self.compactas = [{k.replace(" ", ""): a for k, a in t.items()} for t in self.tabelas]
        self.chaves = [list(t) for t in self.tabelas]

    def casar(self, titulo: str, aproximado: bool = True) -> tuple[str, bool] | None:
        """Devolve (id do jogo no LaunchBox, incerto)."""
        k = chave(titulo)
        if not k:
            return None
        for t in self.tabelas:
            if k in t:
                return t[k], False
        for t in self.compactas:
            if k.replace(" ", "") in t:
                return t[k.replace(" ", "")], False
        if aproximado:
            nums = numeros(k)
            for t, chaves in zip(self.tabelas, self.chaves):
                for perto in difflib.get_close_matches(k, chaves, n=3, cutoff=0.9):
                    if numeros(perto) == nums:  # "Tales of Destiny" nunca casa com "Tales of Destiny 2"
                        return t[perto], True
        return None


def url_capa(arquivo: str) -> str:
    return IMG.format(arquivo=arquivo)
