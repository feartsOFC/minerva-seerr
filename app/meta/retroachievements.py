"""RetroAchievements (retroachievements.org): quantas pessoas jogam cada jogo retrô — ranking do R36S e do cartão.

Web API com a chave do usuário (parâmetro `y`, ajuste `ra_chave`, colada em Ajustes; nunca aparece em log nem em
mensagem de erro). Por console: API_GetGameList (f=1: só jogos com conquistas) dá título, id e nº de conquistas;
casamos por título (mesma chave do LaunchBox; os títulos do RA trazem várias versões separadas por " | " e marcam
hacks/homebrew com "~"). Para os casados, API_GetGameExtended dá NumDistinctPlayers — uma chamada por jogo, então vai
devagar (a documentação pede para não martelar) e só refaz o que tem mais de 30 dias. A primeira rodada leva horas,
em segundo plano; as seguintes, minutos.
"""
import json
import logging
import threading
import time
import urllib.parse
import urllib.request

from .launchbox import chave

API = "https://retroachievements.org/API/{metodo}.php"
UA = "minerva-seerr (ranking)"
PAUSA = 1.0                  # segundos entre chamadas
VALIDADE = 30 * 86400        # jogadores de um jogo valem 30 dias

# Sistema do catálogo → (id do console no RA, pedaço que o nome do console no RA tem que ter). O nome é conferido
# com API_GetConsoleIDs a cada rodada: id que não bate é pulado e aparece no resultado.
CONSOLES = {
    "Nintendo - Nintendo Entertainment System": (7, "nes"),
    "Nintendo - Super Nintendo Entertainment System": (3, "snes"),
    "Nintendo - Game Boy": (4, "game boy"),
    "Nintendo - Game Boy Color": (6, "game boy color"),
    "Nintendo - Game Boy Advance": (5, "game boy advance"),
    "Nintendo - Nintendo 64": (2, "nintendo 64"),
    "Nintendo - Nintendo DS": (18, "nintendo ds"),
    "Nintendo - Virtual Boy": (28, "virtual boy"),
    "Nintendo - Pokemon Mini": (24, "mini"),
    "Sega - Mega Drive - Genesis": (1, "mega drive"),
    "Sega - Master System - Mark III": (11, "master system"),
    "Sega - Game Gear": (15, "game gear"),
    "Sega - Mega CD & Sega CD": (9, "sega cd"),
    "Sega - 32X": (10, "32x"),
    "Sega - SG-1000": (33, "sg-1000"),
    "Sega - Saturn": (39, "saturn"),
    "Sega - Dreamcast": (40, "dreamcast"),
    "Sony - PlayStation": (12, "playstation"),
    "Sony - PlayStation Portable": (41, "playstation portable"),
    "NEC - PC Engine - TurboGrafx-16": (8, "pc engine"),
    "NEC - PC Engine CD & TurboGrafx CD": (76, "pc engine cd"),
    "SNK - NeoGeo Pocket": (14, "neo geo pocket"),
    "SNK - NeoGeo Pocket Color": (14, "neo geo pocket"),
    "SNK - Neo Geo CD": (56, "neo geo cd"),
    "Bandai - WonderSwan": (53, "wonderswan"),
    "Bandai - WonderSwan Color": (53, "wonderswan"),
    "Atari - Atari 2600": (25, "2600"),
    "Atari - Atari 5200": (50, "5200"),
    "Atari - Atari 7800": (51, "7800"),
    "Atari - Atari Lynx": (13, "lynx"),
    "Coleco - ColecoVision": (44, "colecovision"),
    "Mattel - Intellivision": (45, "intellivision"),
    "GCE - Vectrex": (46, "vectrex"),
    "Magnavox - Odyssey 2": (23, "odyssey"),
    "Microsoft - MSX": (29, "msx"),
    "Microsoft - MSX2": (29, "msx"),
}


class ErroRA(Exception):
    pass


def _get(chave_api: str, metodo: str, **params):
    url = API.format(metodo=metodo) + "?" + urllib.parse.urlencode({**params, "y": chave_api})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:   # a mensagem não leva a URL (que tem a chave)
        if e.code in (401, 403):
            raise ErroRA("o RetroAchievements recusou a chave") from None
        raise ErroRA(f"RetroAchievements respondeu {e.code}") from None
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise ErroRA(f"falha ao falar com o RetroAchievements ({type(e).__name__})") from None


def titulos(titulo_ra: str) -> list[str]:
    """'Pokemon Red Version | Pokemon Blue Version' → as duas chaves; '~Hack~ ...' → nenhuma."""
    if titulo_ra.startswith("~"):
        return []
    return [k for k in (chave(t) for t in titulo_ra.split(" | ")) if k]


def validar(chave_api: str) -> int:
    """Nº de consoles que a chave enxerga (levanta ErroRA se a chave não serve)."""
    lista = _get(chave_api, "API_GetConsoleIDs")
    if not isinstance(lista, list) or not lista:
        raise ErroRA("resposta inesperada do RetroAchievements")
    return len(lista)


def atualizar(con, chave_api: str, get=_get, pausa: float = PAUSA, agora: float | None = None, progresso=None,
              espera: float = 30) -> dict:
    """Casa os jogos dos consoles de CONSOLES com o RA e grava jogos.ra_id/ra_conquistas/ra_jogadores."""
    agora = agora or time.time()
    nomes = {c["ID"]: str(c.get("Name", "")).casefold() for c in get(chave_api, "API_GetConsoleIDs")}
    res = {"consoles": 0, "casados": 0, "jogadores": 0, "pulados": [], "erros": 0}
    sistemas = {r["sistema"]: r["id"] for r in con.execute("SELECT id, sistema FROM plataformas")}
    alvo = []                                                    # (jogo_id, ra_id)
    listas: dict = {}                                            # id do console → {chave do título: (ra_id, conquistas)}
    for sistema, (cid, pedaco) in CONSOLES.items():
        pid = sistemas.get(sistema)
        if pid is None:
            continue
        if pedaco not in nomes.get(cid, ""):
            res["pulados"].append(f"{sistema} (RA {cid} = {nomes.get(cid, '?')})")
            continue
        if cid not in listas:                                    # MSX2, NGPC e WSC reaproveitam a lista
            listas[cid] = {}
            for g in get(chave_api, "API_GetGameList", i=cid, f=1) or []:
                for k in titulos(str(g.get("Title", ""))):
                    listas[cid].setdefault(k, (int(g["ID"]), int(g.get("NumAchievements") or 0)))
            res["consoles"] += 1
            time.sleep(pausa)
        con.execute("UPDATE jogos SET ra_id=NULL, ra_conquistas=NULL WHERE plataforma_id=?", (pid,))
        for jid, titulo in con.execute("SELECT id, titulo FROM jogos WHERE plataforma_id=? AND qtd_versoes>0",
                                       (pid,)).fetchall():
            m = listas[cid].get(chave(titulo))
            if m:
                con.execute("UPDATE jogos SET ra_id=?, ra_conquistas=? WHERE id=?", (m[0], m[1], jid))
                alvo.append(m[0])
                res["casados"] += 1
        con.commit()

    feitos = {r[0] for r in con.execute("SELECT ra_id FROM ra_jogadores WHERE em > ?", (agora - VALIDADE,))}
    falta = sorted(set(alvo) - feitos)
    seguidas = 0
    for n, rid in enumerate(falta, 1):
        if progresso:
            progresso(n, len(falta))
        for tentativa in range(6):                   # queda de internet/DNS: espera e tenta de novo (até ~15 min)
            try:
                g = get(chave_api, "API_GetGameExtended", i=rid)
                seguidas = 0
                break
            except ErroRA as e:
                if "recusou" in str(e):
                    raise
                if tentativa == 5:
                    seguidas += 1
                    if seguidas >= 10:              # 10 jogos seguidos sem resposta: desiste (retoma em 1 h)
                        raise
                    g = None
                    break
                time.sleep(espera * (tentativa + 1))
        try:
            if g is None:
                raise ErroRA("sem resposta")
            jog = int(g.get("NumDistinctPlayers") or 0) or (int(g.get("NumDistinctPlayersCasual") or 0)
                                                            + int(g.get("NumDistinctPlayersHardcore") or 0))
            con.execute("INSERT INTO ra_jogadores VALUES(?,?,?) ON CONFLICT(ra_id) DO UPDATE SET jogadores=excluded.jogadores, "
                        "em=excluded.em", (rid, jog, agora))
            con.commit()  # na hora: uma transação aberta por ~1 min travava o login e os pedidos (escrita no SQLite)
            res["jogadores"] += 1
        except ErroRA:
            res["erros"] += 1
        if n % 50 == 0:
            _aplicar(con)
        time.sleep(pausa)
    _aplicar(con)
    return res


def _aplicar(con):
    con.execute("UPDATE jogos SET ra_jogadores=(SELECT jogadores FROM ra_jogadores r WHERE r.ra_id=jogos.ra_id)")
    con.commit()


# ------------------------------------------------------------------ em segundo plano (Ajustes e depois do índice)
estado = {"rodando": False, "n": 0, "total": 0, "resultado": None, "em": None}


def iniciar(abrir_con) -> bool:
    """Roda atualizar() numa thread, se há chave e não está rodando. abrir_con() → conexão nova."""
    if estado["rodando"]:
        return False
    c = abrir_con()
    try:
        from ..indexer import store
        chave_api = store.ajuste(c, "ra_chave", "") or ""
    finally:
        c.close()
    if not chave_api:
        return False

    def prog(n, total):
        estado.update(n=n, total=total)

    def rodar():
        c = abrir_con()
        try:
            estado["resultado"] = atualizar(c, chave_api, progresso=prog)
        except Exception as e:  # noqa: BLE001
            msg = str(e).replace(chave_api, "•••") if isinstance(e, ErroRA) else type(e).__name__
            estado["resultado"] = {"erro": msg}
            logging.getLogger("minerva.ra").warning("RetroAchievements: %s", msg)
        finally:
            c.close()
            estado.update(rodando=False, em=time.time())
    estado.update(rodando=True, n=0, total=0)
    threading.Thread(target=rodar, daemon=True, name="retroachievements").start()
    return True


def agendar(abrir_con, agora: float | None = None) -> bool:
    """Chamado pelo laço de status do app: retoma sozinho — 2 min depois de subir, 1 h depois de um erro, 1×/dia."""
    agora = agora or time.time()
    if estado["rodando"]:
        return False
    ultimo = estado["em"]
    if ultimo is None:
        estado.setdefault("subiu", agora)
        if agora - estado["subiu"] < 120:
            return False
    else:
        erro = bool((estado["resultado"] or {}).get("erro"))
        if agora - ultimo < (3600 if erro else 86400):
            return False
    return iniciar(abrir_con)
