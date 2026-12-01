"""Configuração por variáveis de ambiente (.env no Compose). Ajustes editáveis na tela ficam no banco."""
import os

DADOS = os.environ.get("MINERVA_DADOS", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data"))
BANCO = os.environ.get("MINERVA_BANCO", os.path.join(DADOS, "minerva.db"))
PASTA_TORRENTS = os.environ.get("MINERVA_TORRENTS", os.path.join(DADOS, "torrents"))
PASTA_CAPAS = os.environ.get("MINERVA_CAPAS", os.path.join(DADOS, "capas"))
INDICE_URL = os.environ.get("MINERVA_INDICE_URL", "https://cdn.minerva-archive.org/")

# MVP: só estas coleções. "*" libera o catálogo inteiro.
MVP = [
    "Redump - Microsoft - Xbox 360",
    "Redump - Sony - PlayStation 2",
    "Redump - Microsoft - Xbox",  # Xbox clássico; os que rodam no 360 ficam marcados (catalog/xbox360.py)
    "No-Intro - Nintendo - Super Nintendo Entertainment System",
    "No-Intro - Nintendo - Nintendo 64 (BigEndian)",
    # complementos do Xbox 360: DLC/Addon e title updates (não viram jogos; ficam presos ao jogo-base)
    "No-Intro - Microsoft - Xbox 360 (Digital)",
    "No-Intro - Unofficial - Microsoft - Xbox 360 (Title Updates)",
]
# Consoles que rodam no R36S (aba R36S). O Arcade vem do FinalBurn Neo (DAT do FBNeo para os nomes) e DOS/ScummVM
# do eXo (só eXoDOS e eXoScummVM entram no catálogo). PICO-8 não existe no Minerva.
R36S = [
    "No-Intro - Atari - Atari 2600",
    "No-Intro - Atari - Atari 5200",
    "No-Intro - Atari - Atari 7800 (BIN)",
    "No-Intro - Nintendo - Nintendo Entertainment System (Headered)",
    "No-Intro - Sega - Master System - Mark III",
    "No-Intro - Sega - Mega Drive - Genesis",
    "Redump - Sega - Mega CD & Sega CD",
    "No-Intro - Sega - 32X",
    "No-Intro - Nintendo - Game Boy",
    "No-Intro - Nintendo - Game Boy Color",
    "No-Intro - Nintendo - Game Boy Advance",
    "No-Intro - Sega - Game Gear",
    "No-Intro - SNK - NeoGeo Pocket",
    "No-Intro - SNK - NeoGeo Pocket Color",
    "No-Intro - Bandai - WonderSwan",
    "No-Intro - Bandai - WonderSwan Color",
    "No-Intro - NEC - PC Engine - TurboGrafx-16",
    "Redump - NEC - PC Engine CD & TurboGrafx CD",
    "FinalBurn Neo",
    "Redump - Sony - PlayStation",
    "No-Intro - Microsoft - MSX",
    "No-Intro - Microsoft - MSX2",
    "eXo",
    "No-Intro - Nintendo - Nintendo DS (Decrypted)",
    "Redump - Sony - PlayStation Portable",
    "Redump - Sega - Dreamcast",
    "Redump - Sega - Saturn",
    # consoles leves acrescentados em 30/11/2026 (pedido de um usuário: mais plataformas para o R36S)
    "No-Intro - Atari - Atari Lynx (LNX)",
    "No-Intro - Coleco - ColecoVision",
    "No-Intro - Mattel - Intellivision",
    "No-Intro - GCE - Vectrex",
    "No-Intro - Sega - SG-1000",
    "No-Intro - Magnavox - Odyssey 2",
    "No-Intro - Nintendo - Virtual Boy",
    "No-Intro - Nintendo - Pokemon Mini",
    "Redump - SNK - Neo Geo CD",
]
_col = os.environ.get("MINERVA_COLECOES", "").strip()
COLECOES = None if _col == "*" else ([c.strip() for c in _col.split(";") if c.strip()] or MVP + R36S)

TRACKERS_NO_MAGNET = int(os.environ.get("MINERVA_TRACKERS", "10"))  # 0 = todos
