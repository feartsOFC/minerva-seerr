"""O que roda no Xbox 360 desbloqueado por software (BadAvatar/BadUpdate) — a aba XBOX 360.

Dois grupos, como pedido por um usuário em 30/11/2026:
- "sem mod" (`nativo`): jogos do próprio 360 e os de Xbox clássico da lista oficial de retrocompatibilidade
  (`jogos.x360=1`, ver xbox360.py). O console roda com o software dele mesmo; o desbloqueio só serve para abrir a
  cópia do HD pelo Aurora (num 360 de fábrica, só com o disco).
- "com mod" (`emulador`): consoles leves que rodam por emuladores homebrew no 360 desbloqueado (RetroArch 360 e
  emuladores avulsos). "parcial" = só parte dos jogos roda bem.

Xbox clássico fora da lista oficial não roda no 360 (nem com mod) e fica fora da aba.
"""

XBOX = "Microsoft - Xbox"

NATIVO = {
    "Microsoft - Xbox 360": "jogo do próprio 360; no desbloqueado, converta o ISO para GOD (ou extraia) e abra pelo Aurora",
    XBOX: "só os da lista oficial de retrocompatibilidade; o HD precisa dos arquivos de retrocompatibilidade; "
          "no desbloqueado, extraia com extract-xiso e abra o default.xbe pelo Aurora",
}

# sistema: (nível, emulador, dica)
EMULADOR = {
    "Nintendo - Nintendo Entertainment System": ("bom", "RetroArch 360 (FCEUmm)", ""),
    "Nintendo - Super Nintendo Entertainment System": ("bom", "RetroArch 360 (Snes9x Next)", ""),
    "Nintendo - Game Boy": ("bom", "RetroArch 360 (Gambatte)", ""),
    "Nintendo - Game Boy Color": ("bom", "RetroArch 360 (Gambatte)", ""),
    "Nintendo - Game Boy Advance": ("bom", "RetroArch 360 (VBA Next)", "precisa da BIOS gba_bios.bin para alguns jogos"),
    "Sega - Mega Drive - Genesis": ("bom", "RetroArch 360 (Genesis Plus GX)", ""),
    "Sega - Master System - Mark III": ("bom", "RetroArch 360 (Genesis Plus GX)", ""),
    "Sega - Game Gear": ("bom", "RetroArch 360 (Genesis Plus GX)", ""),
    "Sega - SG-1000": ("bom", "RetroArch 360 (Genesis Plus GX)", ""),
    "Sega - Mega CD & Sega CD": ("bom", "RetroArch 360 (Genesis Plus GX)", "descompacte (bin/cue) e ponha as BIOS do Sega CD"),
    "NEC - PC Engine - TurboGrafx-16": ("bom", "RetroArch 360 (Mednafen PCE Fast)", ""),
    "Atari - Atari 2600": ("bom", "RetroArch 360 (Stella)", ""),
    "Sony - PlayStation": ("parcial", "PCSXR 360", "descompacte (bin/cue); muitos jogos rodam, alguns com falhas de som/vídeo"),
    "Nintendo - Nintendo 64": ("parcial", "Mupen64-360", "só parte dos jogos roda bem (os 2D e os leves)"),
    "Arcade - FinalBurn Neo": ("parcial", "FB Alpha 360", "o FB Alpha do 360 usa romsets antigos; parte dos .zip novos não abre"),
    "Arcade - Neo Geo": ("parcial", "FB Alpha 360", "romsets antigos; a BIOS neogeo.zip vai junto"),
    "Arcade - Capcom CPS1": ("parcial", "FB Alpha 360", "romsets antigos; parte dos .zip novos não abre"),
    "Arcade - Capcom CPS2": ("parcial", "FB Alpha 360", "romsets antigos; parte dos .zip novos não abre"),
}


def info(sistema: str, x360=None) -> dict | None:
    """{'modo': 'nativo'|'emulador', 'nivel', 'emulador', 'dica'} ou None se não roda no 360.
    Para o Xbox clássico, passe jogos.x360 (só os marcados rodam)."""
    if sistema in NATIVO:
        if sistema == XBOX and not x360:
            return None
        return {"modo": "nativo", "nivel": "bom", "emulador": "", "dica": NATIVO[sistema]}
    e = EMULADOR.get(sistema)
    return {"modo": "emulador", "nivel": e[0], "emulador": e[1], "dica": e[2]} if e else None


def na_aba(sistema: str) -> dict | None:
    """Plataforma aparece na aba? (o Xbox clássico aparece, filtrado pelos x360=1)."""
    if sistema in NATIVO:
        return {"modo": "nativo", "nivel": "bom", "emulador": "", "dica": NATIVO[sistema]}
    return info(sistema)
