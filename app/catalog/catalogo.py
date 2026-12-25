"""Catálogo: plataformas, jogos (agrupados) e versões, em cima das tabelas do indexador."""
import os
import re
import sqlite3
import threading
import time

from . import arcade, busca, xbox360
from .titles import analisar, chave_titulo, peso_versao

ESQUEMA = """
CREATE TABLE IF NOT EXISTS plataformas (
    id            INTEGER PRIMARY KEY,
    sistema       TEXT UNIQUE NOT NULL,     -- "Microsoft - Xbox 360" (nome de pasta e do libretro)
    nome          TEXT NOT NULL,            -- "Xbox 360"
    curto         TEXT NOT NULL,            -- selo no card: "X360"
    libretro_repo TEXT,                     -- "Microsoft_-_Xbox_360"
    igdb_id       INTEGER
);
CREATE TABLE IF NOT EXISTS jogos (
    id             INTEGER PRIMARY KEY,
    plataforma_id  INTEGER NOT NULL REFERENCES plataformas(id),
    chave          TEXT NOT NULL,
    titulo         TEXT NOT NULL,
    so_extras      INTEGER DEFAULT 0,       -- 1 = só tem demo/beta/bonus
    qtd_versoes    INTEGER DEFAULT 0,
    tamanho_princ  INTEGER DEFAULT 0,       -- tamanho da versão principal (todos os discos)
    capa_fonte     TEXT,                    -- libretro | igdb | launchbox
    capa_ref       TEXT,                    -- nome no libretro ou image_id do IGDB
    capa_incerta   INTEGER DEFAULT 0,
    capa_buscada_em REAL,
    UNIQUE (plataforma_id, chave)
);
CREATE TABLE IF NOT EXISTS metadados (
    jogo_id     INTEGER PRIMARY KEY REFERENCES jogos(id) ON DELETE CASCADE,
    fonte       TEXT,                       -- igdb | screenscraper
    externo_id  TEXT,
    nome_fonte  TEXT,                       -- nome como a fonte chama o jogo
    sinopse     TEXT,
    generos     TEXT,
    ano         INTEGER,
    nota        REAL,
    incerto     INTEGER DEFAULT 0,
    buscado_em  REAL
);
CREATE TABLE IF NOT EXISTS capas_candidatas (  -- uma capa proposta por fonte; meta/capas.escolher() decide
    jogo_id     INTEGER NOT NULL REFERENCES jogos(id) ON DELETE CASCADE,
    fonte       TEXT NOT NULL,              -- libretro | launchbox | igdb
    ref         TEXT NOT NULL,              -- nome no libretro, arquivo no LaunchBox ou image_id do IGDB
    incerta     INTEGER DEFAULT 0,
    PRIMARY KEY (jogo_id, fonte)
);
CREATE TABLE IF NOT EXISTS capas_extras (  -- caixa 3D: imagens do LaunchBox (meta/launchbox.py)
    jogo_id     INTEGER PRIMARY KEY REFERENCES jogos(id) ON DELETE CASCADE,
    lombada     TEXT,
    disco       TEXT,
    cartucho    TEXT,
    incerta     INTEGER DEFAULT 0
);
"""
COLUNAS_ARQUIVO = {"jogo_id": "INTEGER", "versao_chave": "TEXT", "versao_rotulo": "TEXT", "regiao": "TEXT",
                   "revisao": "TEXT", "disco": "TEXT", "tipo": "TEXT",
                   # arcade: nome de verdade (DAT), ordem da versão (0 = pai) e dependências ("kof98,neogeo")
                   "descricao": "TEXT", "ordem": "INTEGER", "requer": "TEXT"}

# Nome amigável, selo e id de plataforma no IGDB. Sistemas fora da lista usam o nome derivado.
CONHECIDAS = {
    "Microsoft - Xbox 360": ("Xbox 360", "X360", 12),
    "Microsoft - Xbox": ("Xbox", "XBOX", 11),
    "Sony - PlayStation 2": ("PlayStation 2", "PS2", 8),
    "Sony - PlayStation": ("PlayStation", "PS1", 7),
    "Sony - PlayStation 3": ("PlayStation 3", "PS3", 9),
    "Sony - PlayStation Portable": ("PSP", "PSP", 38),
    "Nintendo - Super Nintendo Entertainment System": ("Super Nintendo", "SNES", 19),
    "Nintendo - Nintendo 64": ("Nintendo 64", "N64", 4),
    "Nintendo - Nintendo Entertainment System": ("NES", "NES", 18),
    "Nintendo - Game Boy": ("Game Boy", "GB", 33),
    "Nintendo - Game Boy Color": ("Game Boy Color", "GBC", 22),
    "Nintendo - Game Boy Advance": ("Game Boy Advance", "GBA", 24),
    "Nintendo - GameCube": ("GameCube", "GC", 21),
    "Nintendo - Wii": ("Wii", "WII", 5),
    "Nintendo - Nintendo DS": ("Nintendo DS", "NDS", 20),
    "Sega - Mega Drive - Genesis": ("Mega Drive", "MD", 29),
    "Sega - Dreamcast": ("Dreamcast", "DC", 23),
    "Sega - Saturn": ("Saturn", "SAT", 32),
    "Sega - Master System - Mark III": ("Master System", "SMS", 64),
    "Sega - Mega CD & Sega CD": ("Sega CD", "SCD", 78),
    "Sega - 32X": ("32X", "32X", 30),
    "Sega - Game Gear": ("Game Gear", "GG", 35),
    "Atari - Atari 2600": ("Atari 2600", "2600", 59),
    "Atari - Atari 5200": ("Atari 5200", "5200", 66),
    "Atari - Atari 7800": ("Atari 7800", "7800", 60),
    "SNK - NeoGeo Pocket": ("Neo Geo Pocket", "NGP", 119),
    "SNK - NeoGeo Pocket Color": ("Neo Geo Pocket Color", "NGPC", 120),
    "Bandai - WonderSwan": ("WonderSwan", "WS", 57),
    "Bandai - WonderSwan Color": ("WonderSwan Color", "WSC", 123),
    "NEC - PC Engine - TurboGrafx-16": ("PC Engine", "PCE", 86),
    "NEC - PC Engine CD & TurboGrafx CD": ("PC Engine CD", "PCECD", 150),
    "Microsoft - MSX": ("MSX", "MSX", 27),
    "Microsoft - MSX2": ("MSX2", "MSX2", 53),
    "Arcade - Neo Geo": ("Neo Geo", "NEOGEO", 79),
    "Arcade - Capcom CPS1": ("CPS1", "CPS1", 52),
    "Arcade - Capcom CPS2": ("CPS2", "CPS2", 52),
    "Arcade - Capcom CPS3": ("CPS3", "CPS3", 52),
    "Arcade - FinalBurn Neo": ("Arcade", "ARC", 52),
    "eXo - DOS": ("DOS", "DOS", 13),
    "eXo - ScummVM": ("ScummVM", "SCUMM", None),
    "Atari - Atari Lynx": ("Atari Lynx", "LYNX", 61),
    "Coleco - ColecoVision": ("ColecoVision", "COLECO", 68),
    "Mattel - Intellivision": ("Intellivision", "INTV", 67),
    "GCE - Vectrex": ("Vectrex", "VECTX", 70),
    "Sega - SG-1000": ("SG-1000", "SG1K", 84),
    "Magnavox - Odyssey 2": ("Odyssey 2", "ODY2", 133),
    "Nintendo - Virtual Boy": ("Virtual Boy", "VB", 87),
    "Nintendo - Pokemon Mini": ("Pokémon Mini", "PMINI", 166),
    "SNK - Neo Geo CD": ("Neo Geo CD", "NGCD", 136),
}
# Repositório do libretro-thumbnails quando o nome não é o sistema com "_" no lugar de espaço.
LIBRETRO = {
    "Atari - Atari 2600": "Atari_-_2600",
    "Atari - Atari 5200": "Atari_-_5200",
    "Atari - Atari 7800": "Atari_-_7800",
    "Sega - Mega CD & Sega CD": "Sega_-_Mega-CD_-_Sega_CD",
    "SNK - NeoGeo Pocket": "SNK_-_Neo_Geo_Pocket",
    "SNK - NeoGeo Pocket Color": "SNK_-_Neo_Geo_Pocket_Color",
    "NEC - PC Engine - TurboGrafx-16": "NEC_-_PC_Engine_-_TurboGrafx_16",
    "NEC - PC Engine CD & TurboGrafx CD": "NEC_-_PC_Engine_CD_-_TurboGrafx-CD",
    **{s: "FBNeo_-_Arcade_Games" for s, _ in arcade.SISTEMAS},
    arcade.SISTEMA_PADRAO: "FBNeo_-_Arcade_Games",
    "Atari - Atari Lynx": "Atari_-_Lynx",
    "Magnavox - Odyssey 2": "Magnavox_-_Odyssey2",
    "eXo - DOS": "DOS",
    "eXo - ScummVM": "ScummVM",
}
# Coleções com mais de um sistema dentro: (nome da coleção) → [(sistema, regex do caminho)]. O resto fica fora.
EXO = [("eXo - DOS", "/eXoDOS/Full Release/eXo/eXoDOS/"), ("eXo - ScummVM", "/eXoScummVM/eXo/eXoScummVM/")]
FBNEO = "FinalBurn Neo"
# Coleções de complementos: os arquivos NÃO viram jogos, ficam presos ao jogo-base (DLC e title updates).
COMPLEMENTOS = re.compile(r"\((Digital|Title Updates)\)$")
TIPOS_COMPLEMENTO = ("dlc", "update")
NAO_VERSAO = "COALESCE(a.tipo,'') NOT IN ('dlc','update','avulso')"  # filtro SQL: só arquivos que são versão do jogo
QUALIFICADORES = re.compile(r"^(Non-Redump|Unofficial|Source Code|RA|Private)\s*-\s*", re.I)


# Caixa 3D: o card só pede lombada/disco/cartucho que existem (e que são do mesmo jogo da capa).
_EXTRA = "CASE WHEN x.incerta=0 OR j.capa_fonte IN ('launchbox','launchbox_alt') THEN x.{t} IS NOT NULL ELSE 0 END AS tem_{t}"
EXTRAS_SQL = ", ".join(_EXTRA.format(t=t) for t in ("lombada", "disco", "cartucho"))
EXTRAS_JOIN = " LEFT JOIN capas_extras x ON x.jogo_id=j.id "


def preparar(con: sqlite3.Connection):
    con.executescript(ESQUEMA)
    if not con.execute("SELECT 1 FROM capas_candidatas LIMIT 1").fetchone():  # 29/11: capas viraram candidatas
        con.execute("INSERT OR IGNORE INTO capas_candidatas(jogo_id, fonte, ref, incerta) SELECT id, capa_fonte, "
                    "capa_ref, COALESCE(capa_incerta, 0) FROM jogos WHERE capa_fonte IS NOT NULL AND capa_ref IS NOT NULL")
        con.commit()
    cols = {r[1] for r in con.execute("PRAGMA table_info(arquivos)")}
    for c, t in COLUNAS_ARQUIVO.items():
        if c not in cols:
            con.execute(f"ALTER TABLE arquivos ADD COLUMN {c} {t}")
    cols_j = {r[1] for r in con.execute("PRAGMA table_info(jogos)")}
    for c, t in (("x360", "INTEGER"), ("x360_obs", "TEXT"),  # Xbox clássico que roda no 360 (xbox360.py)
                 ("lb_nota", "REAL"), ("lb_votos", "INTEGER"), ("lb_id", "TEXT"),  # LaunchBox (ranking "Em alta")
                 ("ra_id", "INTEGER"), ("ra_conquistas", "INTEGER"), ("ra_jogadores", "INTEGER")):  # RetroAchievements
        if c not in cols_j:
            con.execute(f"ALTER TABLE jogos ADD COLUMN {c} {t}")
    if "plataforma_id" not in {r[1] for r in con.execute("PRAGMA table_info(colecoes)")}:
        con.execute("ALTER TABLE colecoes ADD COLUMN plataforma_id INTEGER")
    con.execute("CREATE INDEX IF NOT EXISTS ix_arq_jogo ON arquivos(jogo_id)")
    con.execute("CREATE TABLE IF NOT EXISTS ra_jogadores (ra_id INTEGER PRIMARY KEY, jogadores INTEGER, em REAL)")
    from ..meta.igdb import FALSAS  # capa genérica do IGDB já gravada: vira "sem capa" (caixa com o título na lombada)
    marcas = ",".join("?" * len(FALSAS))
    # só lê; grava uma vez, quando ainda há capa falsa (gravar a cada conexão travava o banco: "database is locked")
    if con.execute(f"SELECT 1 FROM jogos WHERE capa_fonte='igdb' AND capa_ref IN ({marcas}) LIMIT 1",
                   tuple(FALSAS)).fetchone():
        con.execute(f"UPDATE jogos SET capa_fonte=NULL, capa_ref=NULL, capa_incerta=0 WHERE capa_fonte='igdb' "
                    f"AND capa_ref IN ({marcas})", tuple(FALSAS))
        con.commit()
    if con.execute(f"SELECT 1 FROM sqlite_master m WHERE m.name='capas_candidatas'").fetchone() and con.execute(
            f"SELECT 1 FROM capas_candidatas WHERE fonte='igdb' AND ref IN ({marcas}) LIMIT 1", tuple(FALSAS)).fetchone():
        con.execute(f"DELETE FROM capas_candidatas WHERE fonte='igdb' AND ref IN ({marcas})", tuple(FALSAS))
        con.commit()


def sistema_de(colecao: str) -> str:
    """'No-Intro - Nintendo - Nintendo 64 (BigEndian)' → 'Nintendo - Nintendo 64'."""
    partes = colecao.split(" - ", 1)
    resto = partes[1] if len(partes) > 1 else partes[0]
    while QUALIFICADORES.match(resto):
        resto = QUALIFICADORES.sub("", resto, count=1)
    return re.sub(r"(\s*\([^)]*\))+$", "", resto).strip()


def garantir_plataforma(con, sistema: str) -> int:
    r = con.execute("SELECT id FROM plataformas WHERE sistema=?", (sistema,)).fetchone()
    if r:
        return r[0]
    nome, curto, igdb = CONHECIDAS.get(sistema, (sistema.split(" - ")[-1], sistema.split(" - ")[-1][:5].upper(), None))
    cur = con.execute("INSERT INTO plataformas(sistema, nome, curto, libretro_repo, igdb_id) VALUES(?,?,?,?,?)",
                      (sistema, nome, curto, LIBRETRO.get(sistema, sistema.replace(" ", "_")), igdb))
    return cur.lastrowid


def reconstruir(con, colecao_id: int):
    """Analisa todos os arquivos da coleção, cria/atualiza os jogos e grava a versão em cada arquivo."""
    preparar(con)
    invalidar_plataformas()
    (nome,) = con.execute("SELECT nome FROM colecoes WHERE id=?", (colecao_id,)).fetchone()
    if nome == FBNEO:
        return _reconstruir_fbneo(con, colecao_id)
    if nome == "eXo":
        return _reconstruir_exo(con, colecao_id)
    pid = garantir_plataforma(con, sistema_de(nome))
    con.execute("UPDATE colecoes SET plataforma_id=? WHERE id=?", (pid, colecao_id))
    if not COMPLEMENTOS.search(nome):
        _reconstruir_jogos(con, colecao_id, pid)
        if sistema_de(nome) == xbox360.SISTEMA:
            xbox360.marcar(con, pid)
    ligar_complementos(con, pid)  # jogo novo pode ganhar DLC; coleção de DLC nova liga aos jogos existentes


ROMANOS = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}


def _norm(chave: str) -> str:
    """'assassins creed ii' → 'assassins creed 2' (DLC e title updates às vezes usam o número arábico)."""
    return " ".join(ROMANOS.get(t, t) for t in chave.split())


class _Jogos:
    """Procura o jogo-base: igual (com romanos normalizados) ou, se não houver, o ÚNICO jogo cujo título começa
    com o nome procurado ('Minecraft' → 'Minecraft - Xbox 360 Edition'; dois candidatos = não liga)."""

    def __init__(self, pares):
        self.exato = {}
        for jid, chave in pares:
            self.exato.setdefault(_norm(chave), jid)
        self.chaves = sorted(self.exato)

    def achar(self, chave: str):
        n = _norm(chave)
        if n in self.exato:
            return self.exato[n]
        import bisect
        i = bisect.bisect_left(self.chaves, n + " ")
        achados = []
        while i < len(self.chaves) and self.chaves[i].startswith(n + " "):
            achados.append(self.chaves[i])
            i += 1
        return self.exato[achados[0]] if len(achados) == 1 else None


def _base_do_complemento(titulo: str, jogos: "_Jogos"):
    """'Guitar Hero III - Legends of Rock - Muse Track Pack' → (id do Guitar Hero III, 'Muse Track Pack').
    Testa do prefixo mais longo ao mais curto, cortando em ' - '; primeiro igual, depois por começo único."""
    partes = titulo.split(" - ")
    for i in range(len(partes), 0, -1):
        jid = jogos.exato.get(_norm(chave_titulo(" - ".join(partes[:i]))))
        if jid:
            return jid, " - ".join(partes[i:])
    for i in range(len(partes), 0, -1):
        jid = jogos.achar(chave_titulo(" - ".join(partes[:i])))
        if jid:
            return jid, " - ".join(partes[i:])
    return None, None


def ligar_complementos(con, plataforma_id: int):
    """Prende DLC/Addon (coleção Digital) e title updates ao jogo-base da mesma plataforma.
    Arquivos sem jogo-base (ex.: jogos XBLA) ficam fora do catálogo (tipo 'avulso')."""
    cols = con.execute("SELECT id, nome FROM colecoes WHERE plataforma_id=?", (plataforma_id,)).fetchall()
    comp = [(cid, n) for cid, n in cols if COMPLEMENTOS.search(n)]
    if not comp:
        return
    jogos = _Jogos(con.execute("SELECT id, chave FROM jogos WHERE plataforma_id=? AND qtd_versoes>0 AND so_extras=0",
                               (plataforma_id,)).fetchall())
    for cid, nome_col in comp:
        updates = "Title Updates" in nome_col
        linhas = []
        for aid, nome_arq in con.execute("SELECT id, nome FROM arquivos WHERE colecao_id=?", (cid,)).fetchall():
            a = analisar(nome_arq)
            extras = {e.lower() for e in a.extras}
            jid, resto = None, None
            if updates and a.tipo == "jogo" and a.revisao:
                jid, tipo = jogos.achar(a.chave), "update"
                rotulo = " · ".join(x for x in (a.revisao, a.regiao, a.idiomas) if x)
            elif not updates and extras & {"dlc", "addon"}:
                jid, resto = _base_do_complemento(a.titulo, jogos)
                tipo = "dlc"
                ids = [e for e in a.extras if re.fullmatch(r"[0-9A-F]{8}", e)]
                rotulo = resto or ("Conteúdo extra" + (f" ({ids[0]})" if ids else ""))
            if jid:
                linhas.append((jid, f"{tipo}:{aid}", rotulo, a.regiao, a.revisao, None, tipo, aid))
            else:
                linhas.append((None, None, None, a.regiao, a.revisao, None, "avulso", aid))
        con.executemany("UPDATE arquivos SET jogo_id=?, versao_chave=?, versao_rotulo=?, regiao=?, revisao=?, disco=?, "
                        "tipo=? WHERE id=?", linhas)


def _reconstruir_jogos(con, colecao_id: int, pid: int, arquivos=None):
    if arquivos is None:
        arquivos = con.execute("SELECT id, nome FROM arquivos WHERE colecao_id=?", (colecao_id,)).fetchall()
    por_jogo: dict = {}
    for aid, nome_arq in arquivos:
        a = analisar(nome_arq)
        por_jogo.setdefault(a.chave, []).append((aid, a))

    for chave, itens in por_jogo.items():
        titulo = min(itens, key=lambda x: peso_versao(x[1]))[1].titulo
        con.execute("INSERT INTO jogos(plataforma_id, chave, titulo) VALUES(?,?,?) "
                    "ON CONFLICT(plataforma_id, chave) DO UPDATE SET titulo=excluded.titulo", (pid, chave, titulo))
        (jid,) = con.execute("SELECT id FROM jogos WHERE plataforma_id=? AND chave=?", (pid, chave)).fetchone()
        con.executemany(
            "UPDATE arquivos SET jogo_id=?, versao_chave=?, versao_rotulo=?, regiao=?, revisao=?, disco=?, tipo=? "
            "WHERE id=?",
            [(jid, a.versao_chave, a.versao_rotulo, a.regiao, a.revisao, a.disco, a.tipo, aid) for aid, a in itens])
    atualizar_resumos(con, pid)


def _reconstruir_exo(con, colecao_id: int):
    """eXo: só os jogos do eXoDOS (versão completa) e do eXoScummVM; pacotes de idioma, mídia e utilitários ficam fora."""
    arqs = con.execute("SELECT id, nome, caminho FROM arquivos WHERE colecao_id=?", (colecao_id,)).fetchall()
    con.execute("UPDATE arquivos SET jogo_id=NULL, tipo=NULL WHERE colecao_id=?", (colecao_id,))
    for sistema, trecho in EXO:
        pid = garantir_plataforma(con, sistema)
        _reconstruir_jogos(con, colecao_id, pid, [(i, n) for i, n, c in arqs if trecho in "/" + c and n.endswith(".zip")])
    con.execute("UPDATE colecoes SET plataforma_id=? WHERE id=?", (garantir_plataforma(con, EXO[0][0]), colecao_id))


def _reconstruir_fbneo(con, colecao_id: int, dat: dict | None = None):
    """FinalBurn Neo: só a pasta arcade/. Jogo = pai + clones (versões); sistema (Neo Geo, CPS1/2/3, Arcade) pelo
    driver do DAT; clone e jogo de Neo Geo levam o pai e a BIOS junto (coluna requer). BIOS não vira jogo."""
    from .. import config
    if dat is None:
        dat = arcade.carregar_dat(os.path.join(config.DADOS, "dats"))
    arqs = [(i, n) for i, n, c in con.execute("SELECT id, nome, caminho FROM arquivos WHERE colecao_id=?",
                                              (colecao_id,)).fetchall()
            if c.split("/")[-2:-1] == ["arcade"] and n.endswith(".zip")]
    con.execute("UPDATE arquivos SET jogo_id=NULL, tipo=NULL WHERE colecao_id=?", (colecao_id,))
    presentes = {n[:-4] for _, n in arqs}
    plats, jogos, linhas = {}, {}, []
    for aid, n in arqs:
        curto = n[:-4]
        j = dat.get(curto)
        if j and j.bios:
            linhas.append((None, None, j.descricao, None, None, None, "bios", j.descricao, None, None, aid))
            continue
        pai = j.cloneof if j and j.cloneof in presentes else curto
        jp = dat.get(pai)
        sistema = arcade.sistema(jp)
        if sistema not in plats:
            plats[sistema] = garantir_plataforma(con, sistema)
        pid = plats[sistema]
        chave = "fbneo " + pai
        if chave not in jogos:
            tit = arcade.titulo(jp.descricao) if jp else pai
            con.execute("INSERT INTO jogos(plataforma_id, chave, titulo) VALUES(?,?,?) "
                        "ON CONFLICT(plataforma_id, chave) DO UPDATE SET titulo=excluded.titulo", (pid, chave, tit))
            jogos[chave] = con.execute("SELECT id FROM jogos WHERE plataforma_id=? AND chave=?", (pid, chave)).fetchone()[0]
        desc = j.descricao if j else curto
        rot = arcade.rotulo(desc, curto)
        dep = ",".join(arcade.requer(curto, dat, presentes))
        tipo = "beta" if re.search(r"prototype", desc, re.I) else "jogo"
        linhas.append((jogos[chave], curto, rot, None, None, None, tipo, desc, arcade.ordem(j), dep or None, aid))
    con.executemany("UPDATE arquivos SET jogo_id=?, versao_chave=?, versao_rotulo=?, regiao=?, revisao=?, disco=?, "
                    "tipo=?, descricao=?, ordem=?, requer=? WHERE id=?", linhas)
    # jogo que sumiu do DAT/torrent e ficou sem arquivo some da lista (qtd_versoes 0) em atualizar_resumos
    con.execute("UPDATE colecoes SET plataforma_id=? WHERE id=?",
                (garantir_plataforma(con, arcade.SISTEMA_PADRAO), colecao_id))
    for pid in set(plats.values()):
        atualizar_resumos(con, pid)


def _peso(nome: str, ordem, descricao=None) -> tuple:
    """Ordem das versões: arcade pela coluna ordem (pai primeiro); o resto pelo nome No-Intro/Redump."""
    if ordem is not None:
        return (ordem, descricao or nome)
    return (9,) + peso_versao(analisar(nome))


def dependencias(con, colecao_id: int, requer: str | None):
    """Arquivos de que uma versão de arcade precisa (pai, BIOS), na mesma pasta do torrent."""
    nomes = [f"{n}.zip" for n in (requer or "").split(",") if n]
    if not nomes:
        return []
    return [dict(r) for r in con.execute(
        "SELECT a.colecao_id, a.idx, a.nome, a.caminho, a.tamanho, a.disco, c.infohash, c.nome AS colecao "
        f"FROM arquivos a JOIN colecoes c ON c.id=a.colecao_id WHERE a.colecao_id=? AND a.nome IN "
        f"({','.join('?' * len(nomes))}) AND a.caminho LIKE '%/arcade/%' ORDER BY a.nome", (colecao_id, *nomes))]


def atualizar_resumos(con, plataforma_id: int):
    """Recalcula qtd de versões, tamanho da principal e se o jogo só tem extras (demo/beta/bonus)."""
    invalidar_plataformas()
    linhas = con.execute(
        "SELECT a.jogo_id, a.versao_chave, a.nome, a.tamanho, a.tipo, a.ordem, a.descricao, a.requer, a.colecao_id "
        f"FROM arquivos a JOIN jogos j ON j.id=a.jogo_id WHERE j.plataforma_id=? AND {NAO_VERSAO}",
        (plataforma_id,)).fetchall()
    tam_dep = {}
    if any(r[7] for r in linhas):  # arcade: tamanho da versão inclui pai e BIOS
        cid = next(r[8] for r in linhas if r[7])
        tam_dep = {n[:-4]: t for n, t in con.execute(
            "SELECT nome, tamanho FROM arquivos WHERE colecao_id=? AND caminho LIKE '%/arcade/%'", (cid,))}
    jogos: dict = {}
    for jid, vchave, nome, tam, tipo, ordem, desc, req, _ in linhas:
        v = jogos.setdefault(jid, {}).setdefault(vchave, {"tam": 0, "nome": nome, "ordem": ordem, "desc": desc,
                                                          "tipo": tipo})
        v["tam"] += tam + sum(tam_dep.get(n, 0) for n in (req or "").split(",") if n)
    for jid, versoes in jogos.items():
        principal = min(versoes.values(), key=lambda v: _peso(v["nome"], v["ordem"], v["desc"]))
        so_extras = all((v["tipo"] if v["ordem"] is not None else analisar(v["nome"]).tipo) != "jogo"
                        for v in versoes.values())
        con.execute("UPDATE jogos SET qtd_versoes=?, tamanho_princ=?, so_extras=? WHERE id=?",
                    (len(versoes), principal["tam"], int(so_extras), jid))


# A lista de plataformas (com a contagem de jogos) aparece em toda página e a consulta percorre todos os arquivos:
# fica em memória por PLATS_VALIDADE segundos (por arquivo de banco) e é refeita na hora quando o índice muda neste
# processo (reconstruir/atualizar_resumos). Outro processo (CLI do indexador) aparece em até PLATS_VALIDADE.
PLATS_VALIDADE = 300
_plats_cache: dict = {}
_plats_trava = threading.Lock()


def _banco(con) -> str:
    return con.execute("PRAGMA database_list").fetchone()[2]  # "" = banco em memória


def invalidar_plataformas():
    with _plats_trava:
        _plats_cache.clear()


def plataformas(con):
    banco = _banco(con)
    if banco:
        with _plats_trava:
            em, lista = _plats_cache.get(banco, (0, None))
        if lista is not None and time.monotonic() - em < PLATS_VALIDADE:
            return [dict(p) for p in lista]
    lista = [dict(r) for r in con.execute(
        "SELECT p.id, p.sistema, p.nome, p.curto, COUNT(DISTINCT j.id) AS jogos FROM plataformas p "
        "JOIN jogos j ON j.plataforma_id=p.id JOIN arquivos a ON a.jogo_id=j.id GROUP BY p.id ORDER BY p.nome")]
    if banco:
        with _plats_trava:
            _plats_cache[banco] = (time.monotonic(), lista)
    return [dict(p) for p in lista]


def listar_jogos(con, q: str = "", plataforma_id: int | None = None, incluir_extras: bool = False,
                 limite: int = 60, offset: int = 0, ordem: str = "titulo", plataforma_ids=None,
                 so_x360: bool = False, xbox_so_retro: int | None = None):
    """xbox_so_retro = id da plataforma Xbox clássico: dela, só os que rodam no 360 (aba XBOX 360)."""
    sql = ("SELECT j.id, j.titulo, j.qtd_versoes, j.tamanho_princ, j.so_extras, j.capa_fonte, j.capa_incerta, j.x360, "
           "p.id AS plataforma_id, p.nome AS plataforma, p.curto, m.ano, m.nota, m.generos, " + EXTRAS_SQL +
           " FROM jogos j JOIN plataformas p ON p.id=j.plataforma_id LEFT JOIN metadados m ON m.jogo_id=j.id"
           + EXTRAS_JOIN + "WHERE j.qtd_versoes > 0 ")
    params: list = []
    grupos_q = busca.grupos(q)
    # busca tolerante: cada termo é um grupo de alternativas (romanos, siglas, sem acento) — ver busca.py.
    # Alternativa longa casa em qualquer parte do nome do arquivo (FTS5 trigram) ou do título (no arcade o arquivo tem
    # nome curto: "Dragon Breed" é dbreed.zip); curta, como palavra do título.
    for alts in grupos_q:
        longas = [x for x in alts if len(x) >= 3]
        curtas = [x for x in alts if len(x) < 3]
        conds = []
        if longas:
            conds.append("j.id IN (SELECT a.jogo_id FROM arquivos a WHERE a.id IN "
                         "(SELECT rowid FROM busca WHERE busca MATCH ?))")
            params.append(" OR ".join('"' + x.replace('"', '""') + '"' for x in longas))
            for x in longas:
                conds.append("instr(lower(j.titulo), ?) > 0")
                params.append(x)
        for x in curtas:
            if x.isascii():
                # instr (em C) descarta quase todos os títulos antes de chamar palavra() (Python, regex); só com
                # termo ASCII, porque o lower() do SQLite não mexe em letra acentuada e o regex mexe
                conds.append("(instr(lower(j.titulo), ?) > 0 AND palavra(?, j.titulo))")
                params += [x.lower(), x]
            else:
                conds.append("palavra(?, j.titulo)")
                params.append(x)
        sql += "AND (" + " OR ".join(conds) + ") "
    if plataforma_id:
        sql += "AND j.plataforma_id=? "
        params.append(plataforma_id)
    elif plataforma_ids is not None:
        ids = list(plataforma_ids) or [-1]
        sql += f"AND j.plataforma_id IN ({','.join('?' * len(ids))}) "
        params += ids
    if so_x360:
        sql += "AND j.x360=1 "
    if xbox_so_retro:
        sql += "AND (j.plataforma_id != ? OR j.x360=1) "
        params.append(xbox_so_retro)
    if not incluir_extras:
        sql += "AND j.so_extras=0 "
    relev = ""
    if grupos_q and ordem == "titulo":  # relevância: título que começa com o 1º termo (ou alternativa) primeiro
        relev = "CASE WHEN " + " OR ".join("instr(lower(j.titulo), ?) = 1" for _ in grupos_q[0]) + " THEN 0 ELSE 1 END, "
        params += grupos_q[0]
    sql += {"titulo": f"ORDER BY {relev}j.titulo COLLATE NOCASE ",
            "nota": "ORDER BY m.nota IS NULL, m.nota DESC, j.titulo ",
            "ano": "ORDER BY m.ano IS NULL, m.ano DESC, j.titulo ",
            "aleatorio": "ORDER BY j.capa_fonte IS NULL, random() "}.get(ordem, "ORDER BY j.titulo ")
    sql += "LIMIT ? OFFSET ?"
    params += [limite, offset]
    return [dict(r) for r in con.execute(sql, params)]


def jogo(con, jogo_id: int):
    r = con.execute(
        "SELECT j.*, p.nome AS plataforma, p.curto, p.sistema, p.igdb_id, p.libretro_repo, "
        "m.fonte AS meta_fonte, m.sinopse, m.generos, m.ano, m.nota, m.incerto AS meta_incerta, m.nome_fonte, "
        + EXTRAS_SQL + " FROM jogos j JOIN plataformas p ON p.id=j.plataforma_id LEFT JOIN metadados m ON m.jogo_id=j.id"
        + EXTRAS_JOIN + "WHERE j.id=?", (jogo_id,)).fetchone()
    if not r:
        return None
    d = dict(r)
    arqs = con.execute(
        "SELECT a.colecao_id, a.idx, a.nome, a.tamanho, a.versao_chave, a.versao_rotulo, a.tipo, a.disco, "
        "a.ordem, a.descricao, a.requer, c.nome AS colecao FROM arquivos a JOIN colecoes c ON c.id=a.colecao_id "
        f"WHERE a.jogo_id=? AND {NAO_VERSAO} ORDER BY a.nome", (jogo_id,)).fetchall()
    versoes: dict = {}
    for a in arqs:
        v = versoes.setdefault(a["versao_chave"], {"chave": a["versao_chave"], "rotulo": a["versao_rotulo"],
                                                   "tipo": a["tipo"], "tamanho": 0, "arquivos": [],
                                                   "colecao": a["colecao"], "ordem": a["ordem"],
                                                   "descricao": a["descricao"], "dependencias": []})
        v["tamanho"] += a["tamanho"]
        v["arquivos"].append({"colecao_id": a["colecao_id"], "idx": a["idx"], "nome": a["nome"],
                              "tamanho": a["tamanho"], "disco": a["disco"]})
        for dep in dependencias(con, a["colecao_id"], a["requer"]):
            v["dependencias"].append({k: dep[k] for k in ("colecao_id", "idx", "nome", "tamanho", "disco")})
            v["tamanho"] += dep["tamanho"]
    lista = sorted(versoes.values(), key=lambda v: _peso(v["arquivos"][0]["nome"], v["ordem"], v["descricao"]))
    d["versoes"] = lista
    d["principal"] = lista[0]["chave"] if lista else None
    d["dlcs"], d["atualizacoes"] = complementos(con, jogo_id)
    return d


def _num_rev(rev: str | None) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", rev or "")) or (0,)


def complementos(con, jogo_id: int):
    """(dlcs, atualizacoes) do jogo. Atualizações: a mais nova de cada região/idioma vem marcada como 'recente'."""
    linhas = [dict(r) for r in con.execute(
        "SELECT a.id, a.nome, a.tamanho, a.versao_rotulo AS rotulo, a.tipo, a.regiao, a.revisao, c.nome AS colecao "
        "FROM arquivos a JOIN colecoes c ON c.id=a.colecao_id WHERE a.jogo_id=? AND a.tipo IN ('dlc','update')",
        (jogo_id,))]
    dlcs = sorted((x for x in linhas if x["tipo"] == "dlc"), key=lambda x: x["rotulo"].lower())
    ups = sorted((x for x in linhas if x["tipo"] == "update"),
                 key=lambda x: (x["regiao"] or "", x["rotulo"].split(" · ", 1)[-1], tuple(-n for n in _num_rev(x["revisao"]))))
    vistos = set()
    for u in ups:
        grupo = u["rotulo"].split(" · ", 1)[-1]
        u["recente"] = grupo not in vistos and "(Alt)" not in u["nome"]
        vistos.add(grupo)
    return dlcs, ups


def arquivos_por_id(con, jogo_id: int, ids):
    """Arquivos de complemento (DLC/update) do jogo, pelo id na tabela arquivos; ignora ids de outro jogo."""
    ids = [int(i) for i in ids]
    if not ids:
        return []
    return [dict(r) for r in con.execute(
        "SELECT a.id, a.colecao_id, a.idx, a.nome, a.caminho, a.tamanho, a.disco, a.tipo, a.versao_rotulo AS rotulo, "
        "c.infohash, c.nome AS colecao FROM arquivos a JOIN colecoes c ON c.id=a.colecao_id "
        f"WHERE a.jogo_id=? AND a.tipo IN ('dlc','update') AND a.id IN ({','.join('?' * len(ids))}) ORDER BY a.nome",
        (jogo_id, *ids))]


def arquivos_da_versao(con, jogo_id: int, versao_chave: str):
    """Arquivos da versão; no arcade, mais o jogo-pai e a BIOS de que ela depende."""
    linhas = [dict(r) for r in con.execute(
        "SELECT a.colecao_id, a.idx, a.nome, a.caminho, a.tamanho, a.disco, a.requer, c.infohash, c.nome AS colecao "
        f"FROM arquivos a JOIN colecoes c ON c.id=a.colecao_id WHERE a.jogo_id=? AND a.versao_chave=? AND {NAO_VERSAO} "
        "ORDER BY a.nome", (jogo_id, versao_chave))]
    vistos = {(x["colecao_id"], x["idx"]) for x in linhas}
    for x in list(linhas):
        for d in dependencias(con, x["colecao_id"], x.pop("requer")):
            if (d["colecao_id"], d["idx"]) not in vistos:
                vistos.add((d["colecao_id"], d["idx"]))
                linhas.append(d)
    return linhas
