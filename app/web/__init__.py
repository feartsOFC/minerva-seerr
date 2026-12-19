"""Interface web (Jinja + HTMX + Alpine), no estilo "telemetria" do homepage.home."""
import html
import os
import time
import urllib.parse

from fastapi import APIRouter, Cookie, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from .. import config, conversao, pedidos, previsao, usuarios
from ..catalog import cartao as cartao_mod, catalogo, console360, r36s as r36s_mod
from ..indexer import store
from ..meta import retroachievements as ra
from ..meta import capas

AQUI = os.path.dirname(__file__)
tpl = Jinja2Templates(directory=os.path.join(AQUI, "templates"))
rota = APIRouter()

ROTULO_STATUS = {
    "aguardando_aprovacao": ("AGUARDANDO APROVAÇÃO", "amarelo"), "sem_espaco": ("SEM ESPAÇO NO SERVIDOR", "amarelo"),
    "aguardando_vez": ("ESPERANDO A VEZ", "apagado"),
    "na_fila": ("NA FILA", "apagado"), "baixando": ("BAIXANDO", "amarelo"), "pausado": ("PAUSADO", "amarelo"),
    "baixado": ("BAIXADO · ESPERANDO O PC", "amarelo"), "entregando": ("COPIANDO PARA O PC", "amarelo"),
    "entregue": ("DISPONÍVEL NO PC", "verde"), "erro": ("ERRO", "vermelho"), "cancelado": ("CANCELADO", "apagado"),
}


def votos(n) -> str:
    """1234 → "1,2\u00a0MIL"; 87 → "87"."""
    n = int(n or 0)
    return f"{n / 1000:.1f}\u00a0MIL".replace(".", ",") if n >= 1000 else str(n)


def tamanho(n) -> str:
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return (f"{n:.0f}\u00a0{u}" if u in ("B", "KB") else f"{n:.1f}\u00a0{u}").replace(".", ",")
        n /= 1024
    return str(n)


def quando(ts) -> str:
    if not ts:
        return "—"
    d = time.time() - ts
    if d < 60:
        return "AGORA"
    if d < 3600:
        return f"HÁ\u00a0{int(d // 60)}\u00a0MIN"  # sem espaço quebrável: "H" não fica sozinho na linha
    if d < 86400:
        return f"HÁ\u00a0{int(d // 3600)}\u00a0H"
    return time.strftime("%d/%m %H:%M", time.localtime(ts))


tpl.env.filters.update(tamanho=tamanho, quando=quando, votos=votos, q=lambda s: urllib.parse.quote(str(s)))
# Caixa 3D dos cards: formato (proporção até a capa carregar, profundidade em fração da largura) e mídia.
# "gira" = disco redondo que gira (sem arte do disco, a própria capa vira o disco); "sobe" = cartucho/UMD/disquete
# sai da caixa (só com a imagem do LaunchBox); flyer de arcade não tem mídia.
FORMAS = {"dvd": (.71, .10, "gira"), "cd": (1.0, .08, "gira"), "umd": (.58, .12, "sobe"), "ds": (.9, .11, "sobe"),
          "estojo": (.72, .13, "sobe"), "papelao": (.72, .20, "sobe"), "flyer": (.68, .02, None)}
FORMA_DA_PLATAFORMA = {**dict.fromkeys(("X360", "XBOX", "PS2", "PS3", "GC", "WII"), "dvd"),
                       **dict.fromkeys(("PS1", "SAT", "DC", "SCD", "PCECD"), "cd"),
                       **dict.fromkeys(("MD", "SMS", "GG", "32X"), "estojo"),
                       **dict.fromkeys(("ARC", "CPS1", "CPS2", "CPS3"), "flyer"), "PSP": "umd", "NDS": "ds"}


def forma(curto: str) -> dict:
    nome = FORMA_DA_PLATAFORMA.get(curto, "papelao")
    ar, prof, midia = FORMAS[nome]
    return {"nome": nome, "ar": ar, "prof": prof, "midia": midia}


tpl.env.globals.update(ROTULO_STATUS=ROTULO_STATUS, forma=forma)


def _con():
    return store.conectar(config.BANCO)


def _usuario(c, token):
    return usuarios.da_sessao(c, token)


def marcar_meus(c, u, jogos):
    """Selo "já é seu" nos cards: meu = "pc" (já entregue no seu PC) ou "pedido" (pedido em andamento)."""
    ids = [j["id"] for j in jogos or []]
    if not u or not ids:
        return jogos
    ativos = ",".join("?" * len(pedidos.ATIVOS))
    meus = {r[0]: ("pc" if r[1] else "pedido") for r in c.execute(
        f"SELECT jogo_id, MAX(status='entregue'), MAX(status IN ({ativos})) FROM pedidos WHERE usuario_id=? AND "
        f"jogo_id IN ({','.join('?' * len(ids))}) GROUP BY jogo_id HAVING MAX(status='entregue') OR MAX(status IN ({ativos}))",
        (*pedidos.ATIVOS, u["id"], *ids, *pedidos.ATIVOS))}
    mc = usuarios.marcas_de(c, u["id"], ids)
    for j in jogos:
        j["meu"] = meus.get(j["id"])
        j["fav"] = "favorito" in mc.get(j["id"], ())
        j["tenho"] = "tenho" in mc.get(j["id"], ())
    return jogos


def _pagina(request, nome, c, u, **ctx):
    for k in ("jogos", "alta"):
        if ctx.get(k):
            marcar_meus(c, u, ctx[k])
    return tpl.TemplateResponse(request, nome, {"u": u, "plats": catalogo.plataformas(c), **ctx})


def plats_r36s(c):
    """Plataformas do catálogo que rodam no R36S, com nível, pasta do ArkOS e dica; 'bom' antes de 'parcial'."""
    r = []
    for p in catalogo.plataformas(c):
        i = r36s_mod.info(p["sistema"])
        if i:
            r.append({**p, **i})
    return sorted(r, key=lambda p: (p["nivel"] != "bom", p["nome"]))


def plats_360(c):
    """Plataformas da aba XBOX 360: 'sem mod' (360 e Xbox clássico retrocompatível) e 'com mod' (emuladores).
    O Xbox clássico conta só os jogos que rodam no 360."""
    r = []
    for p in catalogo.plataformas(c):
        i = console360.na_aba(p["sistema"])
        if not i:
            continue
        if p["sistema"] == console360.XBOX:
            (n,) = c.execute("SELECT COUNT(*) FROM jogos WHERE x360=1 AND qtd_versoes>0 AND plataforma_id=?",
                             (p["id"],)).fetchone()
            if not n:
                continue
            p = {**p, "jogos": n, "curto": "XBOX→360"}
        r.append({**p, **i})
    return sorted(r, key=lambda p: (p["modo"] != "nativo", p["nivel"] != "bom", p["nome"]))


def _xbox_id(ps):
    return next((p["id"] for p in ps if p["sistema"] == console360.XBOX), None)


def _login():
    return RedirectResponse("/login", 303)


# ---------------------------------------------------------------------------------------------- login

@rota.get("/login", response_class=HTMLResponse)
def tela_login(request: Request, erro: str = ""):
    return tpl.TemplateResponse(request, "login.html", {"erro": erro})


@rota.post("/login")
def fazer_login(request: Request, nome: str = Form(...), senha: str = Form(...)):
    c = _con()
    try:
        ip = request.client.host if request.client else None
        espera = usuarios.espera_login(nome, ip)
        if espera:
            return tpl.TemplateResponse(request, "login.html", {"erro": f"Muitas tentativas erradas. Tente de novo em "
                                                                f"{max(1, round(espera / 60))} min.", "nome": nome}, 429)
        u = usuarios.autenticar(c, nome.strip(), senha)
        usuarios.registrar_login(nome, ip, bool(u))
        if not u:
            return tpl.TemplateResponse(request, "login.html", {"erro": "Usuário ou senha errados.", "nome": nome}, 401)
        token = usuarios.abrir_sessao(c, u["id"])
    finally:
        c.close()
    r = RedirectResponse("/", 303)
    seguro = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    r.set_cookie("minerva_sessao", token, max_age=usuarios.SESSAO_DIAS * 86400, httponly=True, samesite="lax", secure=seguro)
    return r


@rota.post("/sair")
def sair(minerva_sessao: str | None = Cookie(None)):
    if minerva_sessao:
        c = _con()
        try:
            usuarios.fechar_sessao(c, minerva_sessao)
        finally:
            c.close()
    r = RedirectResponse("/login", 303)
    r.delete_cookie("minerva_sessao")
    return r


# ---------------------------------------------------------------------------------------------- explorar

def em_alta(c, limite=12, plataforma_id=None, plataforma_ids=None, retro=None, ra_primeiro=False):
    """Ranking "Em alta lá fora": mais votados pela comunidade do LaunchBox (nota desempata), dentro da aba/plataforma.
    Um título por nome (o mesmo jogo em vários consoles aparece uma vez, no mais votado). Sem os dados do
    LaunchBox ainda (cache velho), cai no antigo: mais pedidos na casa + nota do IGDB."""
    filtro, params = "", []
    if plataforma_id:
        filtro, params = "AND j.plataforma_id=? ", [plataforma_id]
    elif plataforma_ids is not None:
        ids = list(plataforma_ids) or [-1]
        filtro, params = f"AND j.plataforma_id IN ({','.join('?' * len(ids))}) ", ids
    if retro:
        filtro += "AND (j.plataforma_id != ? OR j.x360=1) "
        params.append(retro)
    fonte, ids = "ra", []
    if ra_primeiro:  # retrô: mais jogados no RetroAchievements (um lugar por jogo do RA)
        ids = [r[0] for r in c.execute(
            "SELECT id FROM (SELECT j.id, j.ra_jogadores, ROW_NUMBER() OVER (PARTITION BY j.ra_id "
            "ORDER BY j.qtd_versoes DESC, length(j.titulo)) AS n FROM jogos j WHERE j.ra_jogadores > 0 AND j.so_extras=0 "
            f"AND j.qtd_versoes>0 AND j.capa_fonte IS NOT NULL {filtro}) WHERE n=1 ORDER BY ra_jogadores DESC LIMIT ?",
            (*params, limite))]
    # um lugar por jogo do LaunchBox: a versão japonesa ("Super Mario Bros. 4") casa com o mesmo id do "Super Mario
    # World" — fica a que tem mais versões no Minerva (em geral a ocidental)
    if not ids:
        fonte = "fora"
        ids = [r[0] for r in c.execute(
            "SELECT id FROM (SELECT j.id, j.lb_votos, j.lb_nota, ROW_NUMBER() OVER (PARTITION BY COALESCE(j.lb_id, "
            "lower(j.titulo)) ORDER BY j.qtd_versoes DESC, length(j.titulo)) AS n FROM jogos j WHERE j.lb_votos IS NOT NULL "
            f"AND j.so_extras=0 AND j.qtd_versoes>0 AND j.capa_fonte IS NOT NULL {filtro}) WHERE n=1 "
            "ORDER BY lb_votos DESC, lb_nota DESC LIMIT ?", (*params, limite))]
    if not ids and not plataforma_id and plataforma_ids is None:
        fonte = "casa"
        ids = [r[0] for r in c.execute(
            "SELECT jogo_id FROM pedidos WHERE criado_em > ? AND status != 'cancelado' GROUP BY jogo_id "
            "ORDER BY COUNT(*) DESC, MAX(criado_em) DESC LIMIT ?", (time.time() - 30 * 86400, limite))]
        if len(ids) < limite:
            ids += [r[0] for r in c.execute(
                "SELECT j.id FROM jogos j JOIN metadados m ON m.jogo_id=j.id WHERE m.nota IS NOT NULL AND j.so_extras=0 "
                "AND j.capa_fonte IS NOT NULL AND m.incerto=0 AND j.qtd_versoes>0 ORDER BY m.nota DESC, m.ano DESC LIMIT ?",
                (limite * 2,)) if r[0] not in ids][: limite - len(ids)]
    return cards_por_ids(c, ids, fonte)


def cards_por_ids(c, ids, fonte=None):
    """Cards dos jogos na ordem dos ids (ranking, favoritos, já tenho)."""
    if not ids:
        return []
    marcas = ",".join("?" * len(ids))
    por_id = {r["id"]: dict(r, fonte=fonte) for r in c.execute(
        f"SELECT j.id, j.titulo, j.qtd_versoes, j.tamanho_princ, j.capa_fonte, j.capa_incerta, j.x360, j.lb_votos, j.lb_nota, j.ra_jogadores, p.curto, m.ano, m.nota, "
        f"{catalogo.EXTRAS_SQL} FROM jogos j JOIN plataformas p ON p.id=j.plataforma_id LEFT JOIN metadados m ON m.jogo_id=j.id"
        f"{catalogo.EXTRAS_JOIN}WHERE j.id IN ({marcas})", ids)}
    return [por_id[i] for i in ids if i in por_id]


@rota.get("/", response_class=HTMLResponse)
def explorar(request: Request, q: str = "", plataforma: int | None = None, extras: bool = False,
             x360: bool = False, marca: str = "", minerva_sessao: str | None = Cookie(None)):
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return _login()
        if marca not in usuarios.MARCAS:
            marca = ""
        if x360 or marca:
            plataforma = None
        if marca:  # coração: só os jogos que o usuário marcou (o mais recente primeiro)
            jogos = cards_por_ids(c, usuarios.jogos_marcados(c, u["id"], marca))
        else:
            jogos = catalogo.listar_jogos(c, q, plataforma, extras, 48, 0, so_x360=x360)
        (n360,) = c.execute("SELECT COUNT(*) FROM jogos WHERE x360=1 AND qtd_versoes>0").fetchone()
        return _pagina(request, "explorar.html", c, u, q="" if marca else q, plataforma=plataforma, extras=extras, jogos=jogos,
                       alta=em_alta(c, plataforma_id=plataforma, ra_primeiro=bool(plataforma)) if not q and not x360 and not marca else [], offset=48, inicio=True,
                       aba="explorar", base="/", r36s=False, x360=x360, n360=n360, marca=marca)
    finally:
        c.close()


@rota.get("/r36s", response_class=HTMLResponse)
def explorar_r36s(request: Request, q: str = "", plataforma: int | None = None, extras: bool = False,
                  minerva_sessao: str | None = Cookie(None)):
    """Aba R36S: só as plataformas que rodam no console (as 'parciais' marcadas)."""
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return _login()
        ps = plats_r36s(c)
        if plataforma not in {p["id"] for p in ps}:
            plataforma = None
        jogos = marcar_meus(c, u, catalogo.listar_jogos(c, q, plataforma, extras, 48, 0, plataforma_ids=[p["id"] for p in ps]))
        alta = marcar_meus(c, u, em_alta(c, plataforma_id=plataforma, plataforma_ids=[p["id"] for p in ps], ra_primeiro=True)) if not q else []
        atual = next((p for p in ps if p["id"] == plataforma), None)
        return tpl.TemplateResponse(request, "explorar.html", {
            "u": u, "plats": ps, "q": q, "plataforma": plataforma, "extras": extras, "jogos": jogos, "alta": alta,
            "offset": 48, "inicio": True, "aba": "r36s", "base": "/r36s", "r36s": True, "atual": atual})
    finally:
        c.close()


# ---------------------------------------------------------------------------------------------- cartão R36S

TAMANHOS_CARTAO = (8, 16, 32, 64, 128, 256)


def _plats_cartao(c):
    return [p for p in plats_r36s(c) if cartao_mod.aceita(p["sistema"])]


@rota.get("/r36s/cartao", response_class=HTMLResponse)
def pagina_cartao(request: Request, minerva_sessao: str | None = Cookie(None)):
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return _login()
        teto = int(pedidos.ajustes(c)["cartao_max_gb"])
        tams = [g for g in TAMANHOS_CARTAO if g <= teto] or [teto]
        return tpl.TemplateResponse(request, "cartao.html", {"u": u, "plats": _plats_cartao(c), "tams": tams,
                                                             "padrao": 32 if 32 in tams else tams[-1], "aba": "r36s"})
    finally:
        c.close()


@rota.get("/parcial/cartao", response_class=HTMLResponse)
def parcial_cartao(request: Request, gb: int = 32, p: list[int] = Query(default=[]),
                   minerva_sessao: str | None = Cookie(None)):
    """Prévia: os jogos escolhidos para o espaço e os consoles marcados (cada um com caixinha para tirar)."""
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return HTMLResponse("", 401)
        teto = int(pedidos.ajustes(c)["cartao_max_gb"])
        gb = max(1, min(gb, teto))
        validos = {x["id"]: x for x in _plats_cartao(c)}
        ids = [i for i in p if i in validos]
        jogos = cartao_mod.escolher(c, ids, cartao_mod.orcamento(gb))
        grupos = {}
        for j in jogos:
            grupos.setdefault(j["sistema"], []).append(j)
        consoles = [(validos[i], grupos.get(validos[i]["sistema"], [])) for i in ids]
        bios = [(x["nome"], x["dica"]) for x, js in consoles if js and "BIOS" in (x["dica"] or "")]
        return tpl.TemplateResponse(request, "_cartao.html", {"consoles": consoles, "bios": bios, "gb": gb,
                                                              "espaco": cartao_mod.orcamento(gb), "n": len(jogos)})
    finally:
        c.close()


@rota.post("/r36s/cartao/pedir", response_class=HTMLResponse)
def pedir_cartao(jogo: list[int] = Form(default=[]), minerva_sessao: str | None = Cookie(None)):
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return HTMLResponse("faça login", 401)
        try:
            pedidos.criar_cartao(c, u, jogo)
        except pedidos.ErroPedido as e:
            return HTMLResponse(f'<p class="erro-msg">✗ {html.escape(str(e))}</p>')
        return HTMLResponse("", headers={"HX-Redirect": "/solicitacoes?todos=false"})
    finally:
        c.close()


@rota.get("/x360", response_class=HTMLResponse)
def explorar_360(request: Request, q: str = "", plataforma: int | None = None, extras: bool = False,
                 minerva_sessao: str | None = Cookie(None)):
    """Aba XBOX 360: o que roda no 360 desbloqueado — sem mod (jogos do próprio console) e com mod (emuladores)."""
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return _login()
        ps = plats_360(c)
        if plataforma not in {p["id"] for p in ps}:
            plataforma = None
        jogos = marcar_meus(c, u, catalogo.listar_jogos(c, q, plataforma, extras, 48, 0, plataforma_ids=[p["id"] for p in ps],
                                                        xbox_so_retro=_xbox_id(ps)))
        nativos = [p["id"] for p in ps if p.get("modo") == "nativo"]  # sem console escolhido: só os jogos do 360
        alta = marcar_meus(c, u, em_alta(c, plataforma_id=plataforma, plataforma_ids=nativos,
                                         retro=_xbox_id(ps))) if not q else []
        atual = next((p for p in ps if p["id"] == plataforma), None)
        return tpl.TemplateResponse(request, "explorar.html", {
            "u": u, "plats": ps, "q": q, "plataforma": plataforma, "extras": extras, "jogos": jogos, "alta": alta,
            "offset": 48, "inicio": True, "aba": "x360", "base": "/x360", "a360": True, "atual": atual})
    finally:
        c.close()


@rota.get("/parcial/catalogo", response_class=HTMLResponse)
def parcial_catalogo(request: Request, q: str = "", plataforma: str = "", extras: bool = False,
                     offset: int = Query(0, ge=0), r36s: bool = False, x360: bool = False, a360: bool = False,
                     minerva_sessao: str | None = Cookie(None)):
    # a busca ao vivo e o "carregando mais" mandam plataforma= vazio quando é "Todas" (antes dava 422)
    plataforma = int(plataforma) if plataforma.strip().isdigit() else None
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return HTMLResponse("", 401)
        ids, retro = None, None
        if r36s:
            ids = [p["id"] for p in plats_r36s(c)]
        elif a360:
            ps = plats_360(c)
            ids, retro = [p["id"] for p in ps], _xbox_id(ps)
        jogos = catalogo.listar_jogos(c, q, None if x360 else plataforma, extras, 48, offset, plataforma_ids=ids,
                                      so_x360=x360, xbox_so_retro=retro)
        marcar_meus(c, u, jogos)
        return tpl.TemplateResponse(request, "_cards.html", {"jogos": jogos, "q": q, "plataforma": plataforma,
                                                             "extras": extras, "offset": offset + 48,
                                                             "inicio": offset == 0, "r36s": r36s, "x360": x360,
                                                             "a360": a360})
    finally:
        c.close()


@rota.get("/surpresa")
def surpresa(q: str = "", plataforma: str = "", aba: str = "explorar", x360: bool = False,
             minerva_sessao: str | None = Cookie(None)):
    """Surpreenda-me: um jogo ao acaso dentro do que a tela mostra (aba, plataforma, busca)."""
    plat = int(plataforma) if plataforma.strip().isdigit() else None
    c = _con()
    try:
        if not _usuario(c, minerva_sessao):
            return _login()
        ids, retro = None, None
        if aba == "r36s":
            ids = [p["id"] for p in plats_r36s(c)]
        elif aba == "x360":
            ps = plats_360(c)
            ids, retro = [p["id"] for p in ps], _xbox_id(ps)
        j = catalogo.listar_jogos(c, q, None if x360 else plat, False, 1, 0, "aleatorio", plataforma_ids=ids,
                                  so_x360=x360, xbox_so_retro=retro)
        volta = {"r36s": "/r36s", "x360": "/x360"}.get(aba, "/")
        return RedirectResponse(f"/jogo/{j[0]['id']}" if j else volta, 303)
    finally:
        c.close()


# ---------------------------------------------------------------------------------------------- jogo

@rota.get("/jogo/{jogo_id}", response_class=HTMLResponse)
def pagina_jogo(request: Request, jogo_id: int, minerva_sessao: str | None = Cookie(None)):
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return _login()
        capas.enriquecer(c, jogo_id)
        j = catalogo.jogo(c, jogo_id)
        if not j:
            return HTMLResponse("jogo não existe", 404)
        meus = com_previsao(c, pedidos.do_jogo(c, jogo_id, u["id"]))
        a = pedidos.ajustes(c)
        mc = usuarios.marcas_de(c, u["id"], [jogo_id]).get(jogo_id, set())
        return _pagina(request, "jogo.html", c, u, j=j, meus=meus, mc=mc, limite=a["limite_gb"] * pedidos.GB, aba="explorar",
                       r36s=r36s_mod.info(j["sistema"]), c360=console360.info(j["sistema"], j.get("x360")),
                       formatos=conversao.opcoes(j["sistema"]))
    finally:
        c.close()


@rota.post("/jogo/{jogo_id}/marca")
def marcar_jogo(jogo_id: int, tipo: str = Form(...), ligado: bool = Form(...), minerva_sessao: str | None = Cookie(None)):
    """Coração da página do jogo: favorito (vermelho) ou já tenho (verde), por usuário."""
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return HTMLResponse("", 401)
        if tipo not in usuarios.MARCAS:
            return HTMLResponse("tipo inválido", 422)
        if not c.execute("SELECT 1 FROM jogos WHERE id=?", (jogo_id,)).fetchone():
            return HTMLResponse("jogo não existe", 404)
        usuarios.marcar(c, u["id"], jogo_id, tipo, ligado)
        return Response(status_code=204)
    finally:
        c.close()


@rota.post("/jogo/{jogo_id}/pedir", response_class=HTMLResponse)
def pedir(request: Request, jogo_id: int, versao: str = Form(""), extra: list[int] = Form(default=[]),
          formato: str = Form("original"), minerva_sessao: str | None = Cookie(None)):
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return HTMLResponse("faça login", 401)
        erro = None
        try:
            pedidos.criar(c, u, jogo_id, versao, extras=extra, formato=formato)
        except pedidos.ErroPedido as e:
            erro = str(e)
        return tpl.TemplateResponse(request, "_status_jogo.html",
                                    {"meus": com_previsao(c, pedidos.do_jogo(c, jogo_id, u["id"])), "erro": erro, "jogo_id": jogo_id})
    finally:
        c.close()


@rota.get("/parcial/jogo/{jogo_id}/status", response_class=HTMLResponse)
def status_jogo(request: Request, jogo_id: int, minerva_sessao: str | None = Cookie(None)):
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return HTMLResponse("", 401)
        return tpl.TemplateResponse(request, "_status_jogo.html", {"meus": com_previsao(c, pedidos.do_jogo(c, jogo_id, u["id"])),
                                                                   "jogo_id": jogo_id})
    finally:
        c.close()


# ---------------------------------------------------------------------------------------------- solicitações

def _lista_pedidos(c, u, todos):
    ver_todos = u["papel"] == "admin" and todos
    lista = pedidos.listar(c, None if ver_todos else u["id"], 200)
    return com_previsao(c, lista), ver_todos


def com_previsao(c, lista):
    """p["previsao"] = "hoje ~23:10" para os pedidos que ainda vão chegar no PC (estimativa, ver previsao.py)."""
    if any(p["status"] in pedidos.ATIVOS for p in lista):
        prev = previsao.calcular(c)
        for p in lista:
            p["previsao"] = previsao.texto(prev.get(p["id"]))
    return lista


@rota.get("/solicitacoes", response_class=HTMLResponse)
def solicitacoes(request: Request, todos: bool = True, minerva_sessao: str | None = Cookie(None)):
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return _login()
        lista, ver_todos = _lista_pedidos(c, u, todos)
        return _pagina(request, "solicitacoes.html", c, u, lista=lista, todos=ver_todos, aba="solicitacoes")
    finally:
        c.close()


@rota.get("/parcial/solicitacoes", response_class=HTMLResponse)
def parcial_solicitacoes(request: Request, todos: bool = True, minerva_sessao: str | None = Cookie(None)):
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return HTMLResponse("", 401)
        lista, ver_todos = _lista_pedidos(c, u, todos)
        return tpl.TemplateResponse(request, "_lista_pedidos.html", {"lista": lista, "u": u, "todos": ver_todos})
    finally:
        c.close()


@rota.post("/solicitacoes/{pid}/{acao}", response_class=HTMLResponse)
def acao_pedido(request: Request, pid: int, acao: str, todos: bool = True, minerva_sessao: str | None = Cookie(None)):
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return HTMLResponse("", 401)
        p = pedidos.pedido(c, pid)
        if p and (p["usuario_id"] == u["id"] or u["papel"] == "admin"):
            try:
                if acao in ("cancelar", "apagar"):
                    pedidos.cancelar(c, pid, por=u["nome"] if p["usuario_id"] != u["id"] else None)
                elif acao == "aprovar" and u["papel"] == "admin":
                    pedidos.aprovar(c, pid, u)
                elif acao == "repetir" and p["status"] == "erro":
                    c.execute("UPDATE pedidos SET status='aguardando_vez', erro=NULL WHERE id=?", (pid,))
                    c.commit()
                    pedidos.entrar(c, pid, pedidos.cliente(c))
            except pedidos.ErroPedido:
                pass
        lista, ver_todos = _lista_pedidos(c, u, todos)
        return tpl.TemplateResponse(request, "_lista_pedidos.html", {"lista": lista, "u": u, "todos": ver_todos})
    finally:
        c.close()


# ---------------------------------------------------------------------------------------------- ajustes

def _res(ok: bool, msg: str) -> HTMLResponse:
    import html
    return HTMLResponse(f'<span class="{"ok" if ok else "ruim"}">{"✓" if ok else "✗"} {html.escape(msg)}</span>')


@rota.get("/ajustes", response_class=HTMLResponse)
def ajustes(request: Request, minerva_sessao: str | None = Cookie(None)):
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return _login()
        ctx = {"aba": "ajustes"}
        if u["papel"] == "admin":
            a = capas.ajustes(c)
            ctx.update(ped=pedidos.ajustes(c), stats=store.stats(c),
                       igdb_id=bool(a.get("igdb_client_id")), igdb_ligado=bool(a.get("igdb")),
                       libretro_ligado=bool(a.get("libretro")), launchbox_ligado=bool(a.get("launchbox")), usuarios=usuarios.listar(c),
                       ra_salva=bool(store.ajuste(c, "ra_chave", "")), ra=ra.estado,
                       com_ra=c.execute("SELECT COUNT(*) FROM jogos WHERE ra_jogadores IS NOT NULL").fetchone()[0],
                       com_meta=c.execute("SELECT COUNT(*) FROM metadados").fetchone()[0],
                       com_capa=c.execute("SELECT COUNT(*) FROM jogos WHERE capa_fonte IS NOT NULL").fetchone()[0],
                       total_jogos=c.execute("SELECT COUNT(*) FROM jogos WHERE qtd_versoes>0").fetchone()[0])
        return _pagina(request, "ajustes.html", c, u, **ctx)
    finally:
        c.close()


@rota.post("/ajustes/senha", response_class=HTMLResponse)
def trocar_minha_senha(atual: str = Form(...), nova: str = Form(...), nova2: str = Form(...),
                       minerva_sessao: str | None = Cookie(None)):
    c = _con()
    try:
        u = _usuario(c, minerva_sessao)
        if not u:
            return _res(False, "faça login de novo")
        if nova != nova2:
            return _res(False, "as duas senhas novas não batem")
        if not usuarios.autenticar(c, u["nome"], atual):
            return _res(False, "senha atual errada")
        try:
            usuarios.trocar_senha(c, u["nome"], nova)
        except ValueError as e:
            return _res(False, str(e))
        token = usuarios.abrir_sessao(c, u["id"])  # trocar_senha derruba as sessões; esta continua logada
    finally:
        c.close()
    r = _res(True, "senha trocada; outras sessões foram desconectadas")
    r.set_cookie("minerva_sessao", token, max_age=usuarios.SESSAO_DIAS * 86400, httponly=True, samesite="lax")
    return r


def _admin(c, token):
    u = _usuario(c, token)
    return u if u and u["papel"] == "admin" else None


@rota.post("/ajustes/pedidos", response_class=HTMLResponse)
async def salvar_pedidos(request: Request, minerva_sessao: str | None = Cookie(None)):
    form = await request.form()
    c = _con()
    try:
        if not _admin(c, minerva_sessao):
            return _res(False, "só o admin")
        try:
            num = {"limite_gb": (1, 500), "pedidos_por_dia": (1, 100), "espaco_minimo_gb": (0, 2000), "baixando_max": (0, 20),
                   "cartao_max_gb": (1, 1024)}
            for k, (lo, hi) in num.items():
                if k in ("baixando_max", "cartao_max_gb") and k not in form:  # página aberta antes do campo existir
                    continue
                v = int(form.get(k, ""))
                if not lo <= v <= hi:
                    return _res(False, f"{k} fora de {lo}–{hi}")
                store.definir_ajuste(c, f"ped_{k}", v)
            dest = str(form.get("destino_pc", "")).strip().strip("/\\")
            if not dest or ".." in dest:
                return _res(False, "pasta de destino inválida")
            store.definir_ajuste(c, "ped_destino_pc", dest.replace("\\", "/"))
            store.definir_ajuste(c, "ped_aprovacao", form.get("aprovacao") == "on")
            url = str(form.get("qbit_url", "")).strip()
            if url and not url.startswith(("http://", "https://")):
                return _res(False, "URL do qBit precisa começar com http://")
            if url:
                store.definir_ajuste(c, "ped_qbit_url", url.rstrip("/"))
        except ValueError:
            return _res(False, "número inválido")
        return _res(True, "ajustes salvos")
    finally:
        c.close()


@rota.post("/ajustes/retroachievements", response_class=HTMLResponse)
def salvar_ra(ra_chave: str = Form(""), apagar: str = Form(""), minerva_sessao: str | None = Cookie(None)):
    c = _con()
    try:
        if not _admin(c, minerva_sessao):
            return _res(False, "só o admin")
        if apagar == "1":
            store.definir_ajuste(c, "ra_chave", "")
            return _res(True, "chave apagada (o ranking guardado continua)")
        chave_api = ra_chave.strip() or (store.ajuste(c, "ra_chave", "") or "")
        if not chave_api:
            return _res(False, "cole a Web API Key")
        try:
            n = ra.validar(chave_api)
        except ra.ErroRA as e:
            return _res(False, str(e))
        store.definir_ajuste(c, "ra_chave", chave_api)
    finally:
        c.close()
    ra.iniciar(_con)
    return _res(True, f"chave válida ({n} consoles) · buscando jogadores em segundo plano")


@rota.post("/ajustes/capas", response_class=HTMLResponse)
def salvar_capas(igdb_id: str = Form(""), igdb_secret: str = Form(""), libretro: str = Form(""), igdb: str = Form(""),
                 launchbox: str = Form(""), minerva_sessao: str | None = Cookie(None)):
    c = _con()
    try:
        if not _admin(c, minerva_sessao):
            return _res(False, "só o admin")
        store.definir_ajuste(c, "capas_libretro", libretro == "on")
        store.definir_ajuste(c, "capas_launchbox", launchbox == "on")
        if igdb_id.strip():
            store.definir_ajuste(c, "igdb_client_id", igdb_id.strip())
        if igdb_secret.strip():
            store.definir_ajuste(c, "igdb_client_secret", igdb_secret.strip())
        store.definir_ajuste(c, "capas_igdb", igdb == "on")
        if igdb == "on":
            cli = capas.cliente_igdb(c)
            if not cli:
                return _res(False, "IGDB ligado mas sem Client ID/Secret")
            try:
                cli.validar()
            except Exception as e:  # noqa: BLE001
                return _res(False, f"salvo, mas a Twitch recusou: {e}")
            return _res(True, "salvo · chaves do IGDB válidas")
        return _res(True, "salvo")
    finally:
        c.close()
