"""Capas e metadados: cada fonte propõe uma candidata, `escolher()` decide, e nada é baixado duas vezes.

Ordem (a certeza do casamento vem antes da fonte; ver docs/ARQUITETURA.md §4):
  1. libretro, nome exato        — casa pelo nome do arquivo No-Intro/Redump: região e revisão certas
  2. LaunchBox, nome exato       — scan com a proporção real da caixa, em alta; traz lombada/disco/cartucho
  3. IGDB, nome exato            — capa padronizada em 3:4 (deforma caixa de SNES/PS1); boa para os modernos
  4–6. as mesmas três com casamento aproximado (marcadas "≈ CAPA")
Candidatas ficam em capas_candidatas; a escolhida é copiada para jogos.capa_fonte/capa_ref/capa_incerta.
Imagem que falha no download derruba a candidata e a próxima assume. Falha geral só é tentada de novo em 7 dias.
Desligar o libretro ou o LaunchBox nos ajustes tira as candidatas deles da escolha (o IGDB desligado só para
de consultar a API; as capas que ele já achou ficam).
"""
import glob
import html
import logging
import os
import threading
import time

from .. import config
from ..indexer import store
from . import igdb as igdb_mod
from . import launchbox, libretro

log = logging.getLogger("minerva.capas")
REPETIR_FALHA = 7 * 86400
REPETIR_META = 30 * 86400
FONTES = ("libretro", "launchbox", "igdb", "launchbox_alt")  # ordem entre casamentos de mesma certeza
# launchbox_alt = arte com cara de capa (caixa de fã/reconstruída/3D, panfleto, cartucho, disco) do LaunchBox: só
# entra em jogo sem nenhuma outra capa, nem incerta
EXTRAS = ("lombada", "disco", "cartucho")   # vêm só do LaunchBox
_travas: dict = {}
_travas_lock = threading.Lock()
_cliente_igdb = {"chave": None, "cli": None}


def _trava(jid: int) -> threading.Lock:
    with _travas_lock:
        return _travas.setdefault(jid, threading.Lock())


def ajustes(con) -> dict:
    """Ajustes de capas: tela de configurações (banco) com o .env como padrão."""
    return {
        "libretro": store.ajuste(con, "capas_libretro", True),
        "igdb": store.ajuste(con, "capas_igdb", bool(os.environ.get("IGDB_CLIENT_ID"))),
        "igdb_client_id": store.ajuste(con, "igdb_client_id", None) or os.environ.get("IGDB_CLIENT_ID", ""),
        "igdb_client_secret": store.ajuste(con, "igdb_client_secret", None) or os.environ.get("IGDB_CLIENT_SECRET", ""),
        "launchbox": store.ajuste(con, "capas_launchbox", True),
        "screenscraper": store.ajuste(con, "capas_screenscraper", False),
    }


def cliente_igdb(con):
    a = ajustes(con)
    if not (a["igdb"] and a["igdb_client_id"] and a["igdb_client_secret"]):
        return None
    chave = (a["igdb_client_id"], a["igdb_client_secret"])
    if _cliente_igdb["chave"] != chave:  # reaproveita o token entre requisições
        _cliente_igdb.update(chave=chave, cli=igdb_mod.IGDB(*chave))
    return _cliente_igdb["cli"]


# ---------------------------------------------------------------------------------------------- escolha

def posto(fonte: str, incerta) -> int:
    """1 = melhor. Certeza primeiro, depois a fonte."""
    if fonte == "launchbox_alt":
        return 50 + bool(incerta)
    return FONTES.index(fonte) + 1 + 3 * bool(incerta) if fonte in FONTES else 99


def propor(con, jid: int, fonte: str, ref: str | None, incerta=False):
    """Grava (ou apaga, com ref=None) a candidata de uma fonte. Não escolhe; chame escolher() depois."""
    if ref:
        con.execute("INSERT INTO capas_candidatas(jogo_id, fonte, ref, incerta) VALUES(?,?,?,?) "
                    "ON CONFLICT(jogo_id, fonte) DO UPDATE SET ref=excluded.ref, incerta=excluded.incerta",
                    (jid, fonte, ref, int(bool(incerta))))
    else:
        con.execute("DELETE FROM capas_candidatas WHERE jogo_id=? AND fonte=?", (jid, fonte))


def escolher(con, ids=None) -> int:
    """Copia a melhor candidata de cada jogo (todos, ou só `ids`) para jogos.capa_*. Devolve quantos mudaram."""
    a = ajustes(con)
    # libretro/LaunchBox desligados saem da escolha; o botão do IGDB é sobre usar a API (fichas), então as capas
    # que ele já achou continuam valendo
    ligadas = [f for f in FONTES if f == "igdb" or a[f.removesuffix("_alt")]]
    cand: dict = {}
    sql = "SELECT jogo_id, fonte, ref, incerta FROM capas_candidatas"
    atuais = "SELECT id, capa_fonte, capa_ref, capa_incerta FROM jogos"
    lotes = [None] if ids is None else [list(ids)[i:i + 500] for i in range(0, len(ids), 500)]
    mudou = 0
    for lote in lotes:
        filtro = "" if lote is None else f" WHERE {{c}} IN ({','.join('?' * len(lote))})"
        args = () if lote is None else lote
        cand.clear()
        for jid, f, ref, inc in con.execute(sql + filtro.format(c="jogo_id"), args):
            if f in ligadas and (jid not in cand or posto(f, inc) < posto(*cand[jid][::2])):
                cand[jid] = (f, ref, inc)
        for jid, f0, r0, i0 in con.execute(atuais + filtro.format(c="id"), args).fetchall():
            novo = cand.get(jid, (None, None, 0))
            if (f0, r0, i0 or 0) == (novo[0], novo[1], novo[2] or 0):
                continue
            con.execute("UPDATE jogos SET capa_fonte=?, capa_ref=?, capa_incerta=?, capa_buscada_em=NULL WHERE id=?",
                        (*novo, jid))
            if f0 and os.path.exists(caminho_capa(jid, f0)):
                os.remove(caminho_capa(jid, f0))  # capa velha; a nova baixa na próxima visita
            mudou += 1
    con.commit()
    return mudou


# ---------------------------------------------------------------------------------------------- libretro

def casar_libretro(con, plataforma_id: int | None = None, baixar_lista=None, escolher_depois=True) -> dict:
    """Casa em lote (local) todos os jogos com a lista do libretro. Não baixa imagem."""
    if not ajustes(con)["libretro"]:
        return {"casados": 0, "incertos": 0}
    pasta = os.path.join(config.PASTA_CAPAS, "_listas")
    total = {"casados": 0, "incertos": 0, "sem": 0}
    plats = con.execute("SELECT id, libretro_repo FROM plataformas" + (" WHERE id=?" if plataforma_id else ""),
                        (plataforma_id,) if plataforma_id else ()).fetchall()
    for pid, repo in plats:
        nomes = libretro.lista(repo, pasta, **({"baixar": baixar_lista} if baixar_lista else {}))
        if not nomes:
            continue
        ind = libretro.Indice(nomes)
        # arcade: o libretro usa o nome do DAT (descricao), não o nome curto do .zip
        jogos = con.execute("SELECT j.id, group_concat(COALESCE(a.descricao, a.nome), char(10)) FROM jogos j "
                            "JOIN arquivos a ON a.jogo_id=j.id WHERE j.plataforma_id=? GROUP BY j.id", (pid,)).fetchall()
        for jid, nomes_arq in jogos:
            r = ind.casar(nomes_arq.split("\n"))
            propor(con, jid, "libretro", r[0] if r else None, r[1] if r else False)
            if r:
                total["casados"] += 1
                total["incertos"] += r[1]
            else:
                total["sem"] += 1
        con.commit()
    if escolher_depois:
        total["trocadas"] = escolher(con)
    log.info("libretro: %s", total)
    return total


# ---------------------------------------------------------------------------------------------- LaunchBox

def casar_launchbox(con, plataforma_id: int | None = None, baixar=None, escolher_depois=True) -> dict:
    """Casa em lote (local) todos os jogos com o índice do LaunchBox: candidata de frente + lombada/disco/cartucho.
    O aproximado só roda para quem ainda não tem casamento certo de outra fonte (é o que custa tempo)."""
    if not ajustes(con)["launchbox"]:
        return {"casados": 0, "incertos": 0}
    ind = launchbox.indice(os.path.join(config.PASTA_CAPAS, "_listas"), **({"baixar": baixar} if baixar else {}))
    total = {"casados": 0, "incertos": 0, "sem": 0}
    if not ind:
        return total
    plats = con.execute("SELECT id, sistema FROM plataformas" + (" WHERE id=?" if plataforma_id else ""),
                        (plataforma_id,) if plataforma_id else ()).fetchall()
    for pid, sistema in plats:
        cas = launchbox.Casador(ind, sistema)
        if not any(cas.tabelas):
            continue
        jogos = con.execute(
            "SELECT j.id, j.titulo, EXISTS(SELECT 1 FROM capas_candidatas c WHERE c.jogo_id=j.id AND c.incerta=0 "
            "AND c.fonte!='launchbox') FROM jogos j WHERE j.plataforma_id=? AND j.qtd_versoes>0", (pid,)).fetchall()
        for jid, titulo, tem_certa in jogos:
            r = cas.casar(titulo, aproximado=not tem_certa)
            # ranking "Em alta lá fora": só com casamento certo (o aproximado pode ser outro jogo)
            pop = ind.get("pop", {}).get(r[0]) if r and not r[1] else None
            con.execute("UPDATE jogos SET lb_nota=?, lb_votos=?, lb_id=? WHERE id=?",
                        (pop[0] if pop else None, pop[1] if pop else None, r[0] if r and not r[1] else None, jid))
            if not r:
                propor(con, jid, "launchbox", None)
                propor(con, jid, "launchbox_alt", None)
                con.execute("DELETE FROM capas_extras WHERE jogo_id=?", (jid,))
                total["sem"] += 1
                continue
            frente, lombada, disco, cartucho = ind["imagens"][r[0]]
            propor(con, jid, "launchbox", frente, r[1])
            propor(con, jid, "launchbox_alt", None if frente else ind.get("alt", {}).get(r[0]), r[1])
            con.execute("INSERT INTO capas_extras(jogo_id, lombada, disco, cartucho, incerta) VALUES(?,?,?,?,?) "
                        "ON CONFLICT(jogo_id) DO UPDATE SET lombada=excluded.lombada, disco=excluded.disco, "
                        "cartucho=excluded.cartucho, incerta=excluded.incerta",
                        (jid, lombada, disco, cartucho, int(r[1])))
            total["casados"] += 1
            total["incertos"] += r[1]
        con.commit()
    if escolher_depois:
        total["trocadas"] = escolher(con)
    log.info("launchbox: %s", total)
    return total


# ---------------------------------------------------------------------------------------------- IGDB

def enriquecer(con, jogo_id: int, forcar: bool = False) -> dict | None:
    """Busca metadados no IGDB (uma vez; repete só depois de 30 dias ou com forcar). A capa vira candidata."""
    cli = cliente_igdb(con)
    if not cli:
        return None
    m = con.execute("SELECT buscado_em FROM metadados WHERE jogo_id=?", (jogo_id,)).fetchone()
    if m and not forcar and time.time() - (m[0] or 0) < REPETIR_META:
        return None
    j = con.execute("SELECT j.titulo, p.igdb_id FROM jogos j JOIN plataformas p ON p.id=j.plataforma_id "
                    "WHERE j.id=?", (jogo_id,)).fetchone()
    if not j:
        return None
    titulo, plat = j
    try:
        achado = cli.procurar(titulo, plat)
    except Exception as e:  # noqa: BLE001
        log.warning("IGDB falhou para %s: %s", titulo, e)
        return None
    agora = time.time()
    if not achado:
        con.execute("INSERT INTO metadados(jogo_id, fonte, buscado_em) VALUES(?, 'igdb', ?) "
                    "ON CONFLICT(jogo_id) DO UPDATE SET buscado_em=excluded.buscado_em", (jogo_id, agora))
        con.commit()
        return None
    g, incerto = achado
    d = igdb_mod.IGDB.resumir(g)
    con.execute(
        "INSERT INTO metadados(jogo_id, fonte, externo_id, nome_fonte, sinopse, generos, ano, nota, incerto, buscado_em) "
        "VALUES(?, 'igdb', ?,?,?,?,?,?,?,?) ON CONFLICT(jogo_id) DO UPDATE SET fonte='igdb', "
        "externo_id=excluded.externo_id, nome_fonte=excluded.nome_fonte, sinopse=excluded.sinopse, "
        "generos=excluded.generos, ano=excluded.ano, nota=excluded.nota, incerto=excluded.incerto, "
        "buscado_em=excluded.buscado_em",
        (jogo_id, d["externo_id"], d["nome_fonte"], d["sinopse"], d["generos"], d["ano"], d["nota"], int(incerto), agora))
    if d["capa"]:
        propor(con, jogo_id, "igdb", d["capa"], incerto)
    con.commit()
    if d["capa"]:
        escolher(con, [jogo_id])
    return d


# ---------------------------------------------------------------------------------------------- arquivo

LARGURA = 480  # suficiente para o card (2x em tela retina) e para a página do jogo


def caminho_capa(jogo_id: int, fonte: str) -> str:
    return os.path.join(config.PASTA_CAPAS, f"{jogo_id // 1000:03d}", f"{jogo_id}-{fonte}.jpg")


def reduzir(dados: bytes) -> bytes:
    """PNG do libretro (~500 KB) → JPEG 480 px (~50 KB). Sem Pillow, guarda como veio."""
    try:
        import io
        from PIL import Image
    except ImportError:
        return dados
    im = Image.open(io.BytesIO(dados))
    im = im.convert("RGB")
    if im.width > LARGURA:
        im = im.resize((LARGURA, round(im.height * LARGURA / im.width)), Image.LANCZOS)
    saida = io.BytesIO()
    im.save(saida, "JPEG", quality=84, optimize=True, progressive=True)
    return saida.getvalue()


def reduzir_extra(dados: bytes, lado: int) -> tuple[bytes, str]:
    """Disco/cartucho/lombada: WebP com transparência, lado maior ≤ `lado`. Sem Pillow, guarda como veio."""
    try:
        import io
        from PIL import Image
    except ImportError:
        return dados, "png" if dados[:4] == b"\x89PNG" else "jpg"
    im = Image.open(io.BytesIO(dados))
    im = im.convert("RGBA")
    im.thumbnail((lado, lado), Image.LANCZOS)
    saida = io.BytesIO()
    im.save(saida, "WEBP", quality=82, method=4)
    return saida.getvalue(), "webp"


def _salvar(arq: str, dados: bytes):
    os.makedirs(os.path.dirname(arq), exist_ok=True)
    with open(arq + ".tmp", "wb") as f:
        f.write(dados)
    os.replace(arq + ".tmp", arq)


def _url(fonte: str, ref: str, repo: str) -> str:
    if fonte == "libretro":
        return libretro.url_capa(repo, ref)
    if fonte in ("launchbox", "launchbox_alt"):
        return launchbox.url_capa(ref)
    return igdb_mod.url_capa(ref)


def obter(con, jogo_id: int, baixar=libretro._get) -> str | None:
    """Caminho local da capa; baixa na primeira vez. None = sem capa (use o placeholder)."""
    with _trava(jogo_id):
        def ler():
            return con.execute("SELECT j.capa_fonte, j.capa_ref, j.capa_incerta, j.capa_buscada_em, p.libretro_repo "
                               "FROM jogos j JOIN plataformas p ON p.id=j.plataforma_id WHERE j.id=?",
                               (jogo_id,)).fetchone()
        r = ler()
        if not r:
            return None
        fonte, ref, incerta, buscada, repo = r
        if fonte and ref and os.path.exists(caminho_capa(jogo_id, fonte)):
            return caminho_capa(jogo_id, fonte)
        if buscada and time.time() - buscada < REPETIR_FALHA and not (fonte and ref):
            return None
        if not fonte or incerta:  # sem casamento certo: o IGDB pode ter um (e traz a sinopse)
            enriquecer(con, jogo_id)
            fonte, ref, incerta, buscada, repo = ler()
        for _ in range(len(FONTES)):  # se a escolhida falhar, a próxima candidata assume
            if not (fonte and ref):
                break
            url = _url(fonte, ref, repo)
            arq = caminho_capa(jogo_id, fonte)
            try:
                _salvar(arq, reduzir(baixar(url)))
                con.execute("UPDATE jogos SET capa_buscada_em=? WHERE id=?", (time.time(), jogo_id))
                con.commit()
                return arq
            except Exception as e:  # noqa: BLE001
                log.warning("capa %s (%s) falhou: %s", jogo_id, url, e)
                propor(con, jogo_id, fonte, None)
                escolher(con, [jogo_id])
                fonte, ref, incerta, buscada, repo = ler()
        con.execute("UPDATE jogos SET capa_buscada_em=? WHERE id=?", (time.time(), jogo_id))
        con.commit()
        return None


LADO_EXTRA = {"lombada": 480, "disco": 360, "cartucho": 360}


def obter_extra(con, jogo_id: int, tipo: str, baixar=libretro._get) -> str | None:
    """Lombada, disco ou cartucho do LaunchBox (para a caixa 3D). Só quando o casamento com o LaunchBox é certo,
    ou quando a própria frente veio dele — senão o disco poderia ser de outro jogo."""
    if tipo not in EXTRAS:
        return None
    with _trava(jogo_id):
        base = os.path.join(config.PASTA_CAPAS, f"{jogo_id // 1000:03d}", f"{jogo_id}-lb-{tipo}")
        ja = glob.glob(base + ".*")
        if ja:
            return ja[0]
        r = con.execute(f"SELECT x.{tipo}, x.incerta, j.capa_fonte FROM capas_extras x JOIN jogos j ON j.id=x.jogo_id "
                        "WHERE x.jogo_id=?", (jogo_id,)).fetchone()
        if not r or not r[0] or (r[1] and r[2] not in ("launchbox", "launchbox_alt")):
            return None
        try:
            dados, ext = reduzir_extra(baixar(launchbox.url_capa(r[0])), LADO_EXTRA[tipo])
            _salvar(f"{base}.{ext}", dados)
            return f"{base}.{ext}"
        except Exception as e:  # noqa: BLE001
            log.warning("%s %s falhou: %s", tipo, jogo_id, e)
            con.execute(f"UPDATE capas_extras SET {tipo}=NULL WHERE jogo_id=?", (jogo_id,))
            con.commit()
            return None


def placeholder(titulo: str, plataforma: str) -> str:
    """Capa 3:4 sem imagem, no estilo do painel: fundo grafite, título em Archivo.
    O selo amarelo da plataforma fica no HTML (.selo), por cima desta imagem; não repetir aqui."""
    palavras, linhas, atual = titulo.upper().split(), [], ""
    for p in palavras:
        if len(atual) + len(p) + 1 > 14 and atual:
            linhas.append(atual)
            atual = p
        else:
            atual = f"{atual} {p}".strip()
    linhas.append(atual)
    linhas = linhas[:5]
    texto = "".join(f'<tspan x="20" dy="{0 if i == 0 else 34}">{html.escape(l)}</tspan>' for i, l in enumerate(linhas))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 400" width="300" height="400">
<rect width="300" height="400" fill="#141414"/>
<path d="M0 0H300V400H0Z" fill="none" stroke="#262626" stroke-width="2"/>
<g stroke="#1c1c1c">{"".join(f'<path d="M0 {y}H300"/>' for y in range(20, 400, 20))}</g>
<text y="{230 - 17 * len(linhas)}" font-family="Archivo, Helvetica Neue, Arial, sans-serif" font-weight="800"
 font-stretch="75%" font-size="30" fill="#e8e6e1">{texto}</text>
<text x="280" y="370" text-anchor="end" font-family="JetBrains Mono, monospace" font-size="11" fill="#75726c">SEM CAPA</text>
</svg>'''


def enriquecer_lote(con, plataforma: str | None = None, limite: int | None = None, progresso=None) -> dict:
    """Metadados do IGDB para os jogos que ainda não têm (respeita o limite de 4 req/s do cliente)."""
    sql = ("SELECT j.id FROM jogos j JOIN plataformas p ON p.id=j.plataforma_id LEFT JOIN metadados m ON m.jogo_id=j.id "
           "WHERE j.qtd_versoes>0 AND m.jogo_id IS NULL")
    params: list = []
    if plataforma:
        sql += " AND p.curto=?"
        params.append(plataforma)
    sql += " ORDER BY j.so_extras, j.titulo" + (f" LIMIT {int(limite)}" if limite else "")
    ids = [r[0] for r in con.execute(sql, params)]
    t0, com = time.time(), 0
    for n, jid in enumerate(ids, 1):
        com += enriquecer(con, jid) is not None
        if progresso:
            progresso(n, len(ids))
    r = {"jogos": len(ids), "com_dados": com, "segundos": round(time.time() - t0)}
    log.info("IGDB lote %s: %s", plataforma or "todas", r)
    return r


if __name__ == "__main__":  # python -m app.meta.capas X360  |  python -m app.meta.capas launchbox
    import sys
    from ..indexer import store as _store
    logging.basicConfig(level=logging.INFO)
    _con = _store.conectar(config.BANCO)
    if sys.argv[1:] == ["launchbox"]:
        print(casar_launchbox(_con))
    else:
        print(enriquecer_lote(_con, sys.argv[1] if len(sys.argv) > 1 else None))
