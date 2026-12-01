"""O que roda no R36S original (Rockchip RK3326, 4× Cortex-A35 1,5 GHz, 1 GB, tela 640×480; ArkOS/dArkOS).

"bom" = a plataforma inteira roda bem. "parcial" = só parte dos jogos (os 2D e os mais leves); vale testar antes de
pedir muita coisa. PS2, Xbox 360 e o resto não rodam e ficam fora da aba.

`pasta` = nome da pasta de ROMs no cartão do ArkOS, e `dica` = o que fazer com o arquivo depois de entregue.
"""

PLATAFORMAS = {
    # sistema: (nível, pasta no ArkOS, dica)
    "Atari - Atari 2600": ("bom", "atari2600", ""),
    "Atari - Atari 5200": ("bom", "atari5200", "precisa da BIOS 5200.rom"),
    "Atari - Atari 7800": ("bom", "atari7800", ""),
    "Nintendo - Nintendo Entertainment System": ("bom", "nes", ""),
    "Nintendo - Super Nintendo Entertainment System": ("bom", "snes", ""),
    "Sega - Master System - Mark III": ("bom", "mastersystem", ""),
    "Sega - Mega Drive - Genesis": ("bom", "megadrive", ""),
    "Sega - Mega CD & Sega CD": ("bom", "segacd", "descompacte o .zip (bin/cue) e ponha a BIOS do Sega CD"),
    "Sega - 32X": ("bom", "sega32x", ""),
    "Nintendo - Game Boy": ("bom", "gb", ""),
    "Nintendo - Game Boy Color": ("bom", "gbc", ""),
    "Nintendo - Game Boy Advance": ("bom", "gba", ""),
    "Sega - Game Gear": ("bom", "gamegear", ""),
    "SNK - NeoGeo Pocket": ("bom", "ngp", ""),
    "SNK - NeoGeo Pocket Color": ("bom", "ngpc", ""),
    "Bandai - WonderSwan": ("bom", "wonderswan", ""),
    "Bandai - WonderSwan Color": ("bom", "wonderswancolor", ""),
    "NEC - PC Engine - TurboGrafx-16": ("bom", "pcengine", ""),
    "NEC - PC Engine CD & TurboGrafx CD": ("bom", "pcenginecd", "descompacte o .zip e ponha a BIOS syscard3.pce"),
    "Arcade - Neo Geo": ("bom", "neogeo", "deixe os .zip como vieram (BIOS neogeo.zip vai junto)"),
    "Arcade - Capcom CPS1": ("bom", "cps1", "deixe os .zip como vieram"),
    "Arcade - Capcom CPS2": ("bom", "cps2", "deixe os .zip como vieram"),
    "Arcade - Capcom CPS3": ("bom", "cps3", "deixe os .zip como vieram"),
    "Arcade - FinalBurn Neo": ("bom", "fbneo", "deixe os .zip como vieram (pai e BIOS vão junto)"),
    "Sony - PlayStation": ("bom", "psx", "descompacte o .zip (bin/cue) ou converta para .chd"),
    "Microsoft - MSX": ("bom", "msx", ""),
    "Microsoft - MSX2": ("bom", "msx2", ""),
    "eXo - DOS": ("bom", "pc", "o DOSBox Pure abre o .zip direto; jogos até ~1995 rodam melhor"),
    "eXo - ScummVM": ("bom", "scummvm", "descompacte numa pasta e adicione no ScummVM"),
    "Nintendo - Nintendo 64": ("parcial", "n64", "roda parte dos jogos (Mario 64, Mario Kart 64 sim; os pesados não)"),
    "Nintendo - Nintendo DS": ("parcial", "nds", "pelo DraStic; muitos 2D rodam, os 3D pesados não"),
    "Sony - PlayStation Portable": ("parcial", "psp", "descompacte o .iso; só os jogos leves/2D rodam bem"),
    "Sega - Dreamcast": ("parcial", "dreamcast", "descompacte; converta para .chd; poucos jogos rodam cheios"),
    "Sega - Saturn": ("parcial", "saturn", "descompacte (bin/cue); a maioria fica lenta"),
    # consoles leves acrescentados em 30/11/2026
    "Atari - Atari Lynx": ("bom", "atarilynx", "precisa da BIOS lynxboot.img"),
    "Coleco - ColecoVision": ("bom", "coleco", "precisa da BIOS colecovision.rom"),
    "Mattel - Intellivision": ("bom", "intellivision", "precisa das BIOS exec.bin e grom.bin"),
    "GCE - Vectrex": ("bom", "vectrex", ""),
    "Sega - SG-1000": ("bom", "sg-1000", ""),
    "Magnavox - Odyssey 2": ("bom", "videopac", "precisa da BIOS o2rom.bin"),
    "Nintendo - Virtual Boy": ("parcial", "virtualboy", "sem o efeito 3D; alguns jogos ficam lentos"),
    "Nintendo - Pokemon Mini": ("bom", "pokemini", ""),
    "SNK - Neo Geo CD": ("parcial", "neogeocd", "descompacte (bin/cue) e ponha a BIOS do Neo Geo CD; carregamentos longos"),
}


def nivel(sistema: str) -> str | None:
    p = PLATAFORMAS.get(sistema)
    return p[0] if p else None


def info(sistema: str) -> dict | None:
    p = PLATAFORMAS.get(sistema)
    return {"nivel": p[0], "pasta": p[1], "dica": p[2]} if p else None
