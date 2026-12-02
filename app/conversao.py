"""Formatos de entrega: o worker do host pode converter o jogo antes de copiar para o PC.

- "original": o .zip como está no Minerva (padrão);
- "chd": CDs viram .chd (chdman, do MAME) — menor e lido direto pelo ArkOS no R36S; jogo com vários discos ganha um
  .m3u para trocar de disco no emulador;
- "god": ISO do Xbox 360 vira Games on Demand (iso2god-rs) — pasta <TitleID> para pôr em Content\\0000000000000000
  no HD do Xbox e abrir pelo Aurora;
- "xex": ISO do Xbox 360 vira pasta extraída (default.xex + arquivos soltos), lida pelo próprio worker (XDVDFS) —
  para mods/traduções; a pasta entra nos caminhos de busca do Aurora. Arquivo > 4 GB não cabe em FAT32.
Só o jogo é convertido; DLCs e title updates vão como estão. Se a conversão falhar, o worker entrega o .zip original.
"""
CHD = {"Sony - PlayStation", "Sega - Mega CD & Sega CD", "NEC - PC Engine CD & TurboGrafx CD", "SNK - Neo Geo CD",
       "Sega - Saturn", "Sega - Dreamcast"}
GOD = {"Microsoft - Xbox 360"}

ROTULOS = {"original": ".ZIP", "chd": ".CHD", "god": "GOD", "xex": "PASTA"}


def opcoes(sistema: str) -> list:
    """[(valor, rótulo, dica)] para a página do jogo; uma só opção = nada para escolher."""
    saida = [("original", ".zip original", "como está no Minerva")]
    if sistema in CHD:
        saida.append(("chd", ".chd pronto para o R36S", "menor, sem descompactar; vários discos ganham um .m3u"))
    if sistema in GOD:
        saida.append(("god", "GOD pronto para o Aurora", "copie a pasta para Content\\0000000000000000 no HD do Xbox"))
        saida.append(("xex", "pasta extraída (default.xex)", "arquivos soltos, para mods; cadastre a pasta no Aurora"))
    return saida


def valido(sistema: str, formato: str) -> bool:
    return formato in {v for v, *_ in opcoes(sistema)}
