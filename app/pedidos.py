"""Pedidos: limites, envio ao qBittorrent (só o arquivo pedido), status e entrega.

Fluxo de status:
  aguardando_aprovacao → aguardando_vez → na_fila → baixando → baixado → entregando → entregue
                                       ↘ sem_espaco (volta sozinho quando liberar)  ↘ erro / cancelado
aguardando_vez: ainda não foi para o qBit porque já há `baixando_max` pedidos baixando (padrão 1; 0 = sem limite).
Dono travado: se a entrega de um pedido no PC falha (PC desligado, cópia caiu), a fila DESSE dono para — os pedidos
dele que estavam baixando voltam para aguardando_vez (arquivos desligados no qBit, o que já baixou fica) e nenhum
outro começa — até o pedido que falhou ser entregue ou cancelado. Assim o PC não volta com 5 jogos para copiar de
uma vez. O worker também entrega no máximo um pedido por dono a cada rodada.
A fila anda por ordem de pedido na sincronização (a cada 20 s), quando um pedido termina de baixar ou sai.
Quem faz a entrega no PC é o worker do host (WoL, cópia, conferência); o app só diz o que está pronto
e, quando o worker confirma, tira o arquivo do torrent (e o torrent inteiro, se ninguém mais usa).
"""
import contextlib
import json
import logging
import os
import re
import threading
import time
import unicodedata

from . import conversao
from .catalog import catalogo
from .indexer import store
from .indexer.magnet import montar_magnet
from .qbit import ErroQbit, Qbit, indice_por_caminho

log = logging.getLogger("minerva.pedidos")
GB = 1024 ** 3

ESQUEMA = """
CREATE TABLE IF NOT EXISTS pedidos (
    id            INTEGER PRIMARY KEY,
    usuario_id    INTEGER NOT NULL REFERENCES usuarios(id),
    jogo_id       INTEGER NOT NULL,
    titulo        TEXT NOT NULL,
    plataforma    TEXT NOT NULL,          -- nome curto ("Xbox 360")
    sistema       TEXT NOT NULL,          -- pasta: "Microsoft - Xbox 360"
    versao_chave  TEXT NOT NULL,
    versao_rotulo TEXT NOT NULL,
    tamanho       INTEGER NOT NULL,
    status        TEXT NOT NULL,
    progresso     REAL DEFAULT 0,
    velocidade    INTEGER DEFAULT 0,
    erro          TEXT,
    magnet        TEXT,                   -- magnet do 1º arquivo (registro do so= enviado)
    destino       TEXT,                   -- onde ficou no PC (preenchido pelo worker)
    criado_em     REAL,
    atualizado_em REAL,
    baixado_em    REAL,
    entregue_em   REAL,
    aprovado_por  INTEGER
);
CREATE TABLE IF NOT EXISTS pedido_arquivos (
    pedido_id  INTEGER NOT NULL REFERENCES pedidos(id) ON DELETE CASCADE,
    colecao_id INTEGER NOT NULL,
    infohash   TEXT NOT NULL,
    so         INTEGER NOT NULL,          -- índice em info.files (o do magnet)
    caminho    TEXT NOT NULL,             -- caminho dentro do torrent
    tamanho    INTEGER NOT NULL,
    qbit_index INTEGER,                   -- índice que o qBit usa no filePrio
    qbit_nome  TEXT,                      -- nome no qBit (com a pasta-raiz)
    progresso  REAL DEFAULT 0,
    PRIMARY KEY (pedido_id, infohash, so)
);
CREATE INDEX IF NOT EXISTS ix_ped_status ON pedidos(status);
CREATE INDEX IF NOT EXISTS ix_pa_hash ON pedido_arquivos(infohash);
"""
ATIVOS = ("aguardando_aprovacao", "aguardando_vez", "sem_espaco", "na_fila", "baixando", "pausado", "baixado", "entregando")
NO_QBIT = ("na_fila", "baixando", "pausado", "baixado", "entregando")
EM_DOWNLOAD = ("na_fila", "baixando", "pausado")   # ocupam vaga de download (baixado já libera a vaga)
ESPERANDO_VAGA = ("aguardando_vez", "sem_espaco")
MSG_VEZ = "esperando a vez — começa quando o download atual terminar"
MSG_DONO = "parado: a entrega do pedido #{pid} no PC falhou — continua quando ele for entregue (ou cancelado)"
CONFERIR_A_CADA = 300   # s entre conferências dos arquivos ligados no qBit (ver conferir)
_ultima_conferencia = 0.0
PADROES = {
    "qbit_url": os.environ.get("QBIT_URL", "http://localhost:8080"),
    "qbit_usuario": os.environ.get("QBIT_USUARIO", ""),
    "qbit_senha": os.environ.get("QBIT_SENHA", ""),
    "qbit_categoria": "minerva",
    "qbit_pasta": "",                      # vazio = pasta padrão do qBit (+ categoria)
    "limite_gb": 20,
    "pedidos_por_dia": 5,
    "baixando_max": 1,                    # pedidos baixando ao mesmo tempo; os outros esperam a vez (0 = sem limite)
    "espaco_minimo_gb": 30,               # abaixo disso, pedido novo espera (sem_espaco)
    "aprovacao": False,                   # True: pedidos de usuário comum esperam o admin
    "destino_pc": "Jogos/{plataforma}",   # relativo à pasta de torrents do PC do dono
    "cartao_max_gb": 64,                  # teto do "monte seu cartão" (R36S); conta como 1 pedido do dia
    "trackers": 10,
}


class ErroPedido(ValueError):
    pass


def preparar(con):
    con.executescript(ESQUEMA)
    cols_pa = {r[1] for r in con.execute("PRAGMA table_info(pedido_arquivos)")}
    if "subpasta" not in cols_pa:
        con.execute("ALTER TABLE pedido_arquivos ADD COLUMN subpasta TEXT DEFAULT ''")
    if "converter" not in cols_pa:  # "chd"/"god": o worker converte este arquivo antes de copiar (conversao.py)
        con.execute("ALTER TABLE pedido_arquivos ADD COLUMN converter TEXT")
    # arquivos que o worker do host deve apagar do disco (pedido cancelado/apagado num torrent que outros ainda usam)
    con.execute("CREATE TABLE IF NOT EXISTS apagar_pendente (id INTEGER PRIMARY KEY, pedido_id INTEGER, "
                "infohash TEXT NOT NULL, qbit_nome TEXT NOT NULL, criado_em REAL)")
    if "falha_entrega" not in {r[1] for r in con.execute("PRAGMA table_info(pedidos)")}:
        con.execute("ALTER TABLE pedidos ADD COLUMN falha_entrega REAL")  # quando a entrega no PC falhou
    if "conferido" not in {r[1] for r in con.execute("PRAGMA table_info(pedidos)")}:
        con.execute("ALTER TABLE pedidos ADD COLUMN conferido TEXT")  # "sha256": cópia no PC conferida byte a byte
    if "formato" not in {r[1] for r in con.execute("PRAGMA table_info(pedidos)")}:
        con.execute("ALTER TABLE pedidos ADD COLUMN formato TEXT DEFAULT 'original'")  # conversao.py: original/chd/god


def pasta_windows(texto: str) -> str:
    """Nome de pasta seguro no Windows e nos comandos do worker (sem acento, aspas nem caracteres proibidos)."""
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    t = re.sub(r'[<>:"/\\|?*\'`$]', "", t)
    return re.sub(r"\s+", " ", t).strip(" .") or "Jogo"


SUBPASTA = {"dlc": "DLC", "update": "Updates"}


def ajustes(con) -> dict:
    return {k: store.ajuste(con, f"ped_{k}", v) for k, v in PADROES.items()}


def cliente(con) -> Qbit:
    a = ajustes(con)
    return Qbit(a["qbit_url"], a["qbit_usuario"], a["qbit_senha"])


def destino_pc(con, sistema: str) -> str:
    return ajustes(con)["destino_pc"].replace("{plataforma}", sistema)


# ------------------------------------------------------------------------------------------- criar

def criar(con, usuario: dict, jogo_id: int, versao_chave: str, qb: Qbit | None = None,
          extras: list | tuple = (), formato: str = "original") -> dict:
    """Pedido de uma versão do jogo e/ou complementos (DLC, title updates) dele. versao_chave vazio = só
    complementos (para quem já tem o jogo). O tamanho dos complementos conta no limite por pedido."""
    a = ajustes(con)
    j = catalogo.jogo(con, jogo_id)
    if not j:
        raise ErroPedido("jogo não existe")
    v = None
    if versao_chave:
        v = next((x for x in j["versoes"] if x["chave"] == versao_chave), None)
        if not v:
            raise ErroPedido("versão não existe")
    comps = catalogo.arquivos_por_id(con, jogo_id, extras)
    if len(comps) != len(set(int(e) for e in extras)):
        raise ErroPedido("DLC/atualização não pertence a este jogo")
    if not v and not comps:
        raise ErroPedido("escolha uma versão ou pelo menos uma DLC/atualização")
    if not v:
        formato = "original"  # só DLC/updates: não há jogo para converter
    if not conversao.valido(j["sistema"], formato):
        raise ErroPedido("formato de entrega não existe para esta plataforma")
    tamanho = (v["tamanho"] if v else 0) + sum(c["tamanho"] for c in comps)
    if tamanho > a["limite_gb"] * GB:
        raise ErroPedido(f"passa do limite por pedido ({tamanho / GB:.1f} GB > {a['limite_gb']} GB) — "
                         "desligue algumas DLCs ou peça em duas vezes")
    with _reserva(con):  # limite do dia + duplicado + INSERT de uma vez só (dois cliques não passam os dois)
        pid = _criar_reservado(con, a, usuario, j, v, comps, jogo_id, versao_chave, formato, tamanho)
    if pedido(con, pid)["status"] == "aguardando_vez":
        entrar(con, pid, qb or cliente(con))
    return pedido(con, pid)


@contextlib.contextmanager
def _reserva(con):
    """BEGIN IMMEDIATE: trava a escrita do banco do teste do limite até o INSERT; erro desfaz."""
    if con.in_transaction:
        con.commit()
    con.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        con.rollback()
        raise
    if con.in_transaction:
        con.commit()


def _limite_do_dia(con, a, usuario):
    if usuario["papel"] != "admin":
        (hoje,) = con.execute("SELECT COUNT(*) FROM pedidos WHERE usuario_id=? AND criado_em>? AND status!='cancelado'",
                              (usuario["id"], time.time() - 86400)).fetchone()
        if hoje >= a["pedidos_por_dia"]:
            raise ErroPedido(f"limite de {a['pedidos_por_dia']} pedidos em 24 h")


def _criar_reservado(con, a, usuario, j, v, comps, jogo_id, versao_chave, formato, tamanho) -> int:
    _limite_do_dia(con, a, usuario)
    ativos = f"p.status IN ({','.join('?' * len(ATIVOS))})"
    if v:
        dup = con.execute(f"SELECT p.id FROM pedidos p WHERE p.usuario_id=? AND p.jogo_id=? AND p.versao_chave=? AND {ativos}",
                          (usuario["id"], jogo_id, versao_chave, *ATIVOS)).fetchone()
        if dup:
            raise ErroPedido(f"você já pediu essa versão (pedido #{dup[0]})")
    for c in comps:
        dup = con.execute(f"SELECT p.id FROM pedido_arquivos pa JOIN pedidos p ON p.id=pa.pedido_id WHERE p.usuario_id=? "
                          f"AND pa.infohash=? AND pa.so=? AND {ativos}",
                          (usuario["id"], c["infohash"], c["idx"], *ATIVOS)).fetchone()
        if dup:
            raise ErroPedido(f"“{c['rotulo']}” já está no pedido #{dup[0]}")

    conv = formato if formato != "original" else None
    arqs = [{**x, "subpasta": "", "converter": conv} for x in (catalogo.arquivos_da_versao(con, jogo_id, versao_chave) if v else [])]
    pasta_jogo = pasta_windows(j["titulo"])
    arqs += [{**c, "subpasta": f"{SUBPASTA[c['tipo']]}/{pasta_jogo}", "converter": None} for c in comps]
    ndlc = sum(c["tipo"] == "dlc" for c in comps)
    nup = len(comps) - ndlc
    partes = ([f"{ndlc} DLC"] if ndlc else []) + ([f"{nup} atualização" if nup == 1 else f"{nup} atualizações"] if nup else [])
    mais = " + ".join(partes)
    rotulo = (v["rotulo"] + (f" + {mais}" if mais else "")) if v else f"Só {mais}"
    linha = store.arquivo(con, arqs[0]["colecao_id"], arqs[0]["idx"])
    magnet = store.magnet_de(linha, a["trackers"])
    status = "aguardando_aprovacao" if a["aprovacao"] and usuario["papel"] != "admin" else "aguardando_vez"
    agora = time.time()
    cur = con.execute(
        "INSERT INTO pedidos(usuario_id, jogo_id, titulo, plataforma, sistema, versao_chave, versao_rotulo, tamanho, "
        "status, magnet, criado_em, atualizado_em, aprovado_por, formato) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (usuario["id"], jogo_id, j["titulo"], j["plataforma"], j["sistema"], versao_chave or "", rotulo, tamanho,
         status, magnet, agora, agora, usuario["id"] if status == "aguardando_vez" else None, formato))
    pid = cur.lastrowid
    _gravar_arquivos(con, pid, arqs)
    return pid


def _gravar_arquivos(con, pid: int, arqs: list):
    con.executemany("INSERT OR IGNORE INTO pedido_arquivos(pedido_id, colecao_id, infohash, so, caminho, tamanho, subpasta, "
                    "converter) VALUES(?,?,?,?,?,?,?,?)",
                    [(pid, x["colecao_id"], x["infohash"], x["idx"], x["caminho"], x["tamanho"], x["subpasta"],
                      x.get("converter")) for x in arqs])
    con.commit()


def criar_cartao(con, usuario: dict, jogo_ids: list, qb: Qbit | None = None) -> dict:
    """Monte seu cartão (R36S): um pedido com a versão principal de vários jogos, cada um na pasta do ArkOS
    (Cartao R36S <data>/roms/<pasta>/). CDs viram .chd no worker. Conta como 1 pedido do dia; o teto é
    `cartao_max_gb` (não o limite por pedido)."""
    from .catalog import cartao, r36s
    a = ajustes(con)
    ids = list(dict.fromkeys(int(i) for i in jogo_ids))
    if not ids:
        raise ErroPedido("escolha pelo menos um jogo")
    _limite_do_dia(con, a, usuario)  # aviso cedo; confere de novo dentro da reserva, antes do INSERT
    raiz = time.strftime("Cartao R36S %d-%m-%Y")
    arqs, consoles = [], set()
    for jid in ids:
        j = catalogo.jogo(con, jid)
        info = r36s.info(j["sistema"]) if j else None
        if not j or not info or not cartao.aceita(j["sistema"]) or not j.get("principal"):
            raise ErroPedido(f"jogo #{jid} não pode ir no cartão do R36S")
        conv = "chd" if conversao.valido(j["sistema"], "chd") else None
        consoles.add(j["sistema"])
        arqs += [{**x, "subpasta": f"{raiz}/roms/{info['pasta']}", "converter": conv}
                 for x in catalogo.arquivos_da_versao(con, jid, j["principal"])]
    tamanho = sum(x["tamanho"] for x in {(x["infohash"], x["idx"]): x for x in arqs}.values())
    if tamanho > a["cartao_max_gb"] * GB:
        raise ErroPedido(f"passa do teto do cartão ({tamanho / GB:.1f} GB > {a['cartao_max_gb']} GB)")
    magnet = store.magnet_de(store.arquivo(con, arqs[0]["colecao_id"], arqs[0]["idx"]), a["trackers"])
    status = "aguardando_aprovacao" if a["aprovacao"] and usuario["papel"] != "admin" else "aguardando_vez"
    with _reserva(con):
        _limite_do_dia(con, a, usuario)
        agora = time.time()
        cur = con.execute(
            "INSERT INTO pedidos(usuario_id, jogo_id, titulo, plataforma, sistema, versao_chave, versao_rotulo, tamanho, "
            "status, magnet, criado_em, atualizado_em, aprovado_por, formato) VALUES(?,0,?,?,?,?,?,?,?,?,?,?,?,'cartao')",
            (usuario["id"], f"Cartão R36S · {len(ids)} jogos", "R36S", "R36S", f"cartao-{int(agora)}",
             f"{len(ids)} jogos · {len(consoles)} consoles", tamanho, status, magnet, agora, agora,
             usuario["id"] if status == "aguardando_vez" else None))
        pid = cur.lastrowid
        _gravar_arquivos(con, pid, arqs)
    if status == "aguardando_vez":
        entrar(con, pid, qb or cliente(con))
    return pedido(con, pid)


def aprovar(con, pid: int, admin: dict, qb: Qbit | None = None):
    if con.execute("UPDATE pedidos SET status='aguardando_vez', aprovado_por=?, atualizado_em=? "
                   "WHERE id=? AND status='aguardando_aprovacao'", (admin["id"], time.time(), pid)).rowcount:
        con.commit()
        entrar(con, pid, qb or cliente(con))


def cancelar(con, pid: int, qb: Qbit | None = None, por: str | None = None) -> dict:
    """Cancela (na fila) ou apaga (já no qBit: baixando ou baixado, ainda não enviado ao PC). O que já baixou sai
    do servidor: torrent inteiro apagado com os arquivos se ninguém mais usa; senão os arquivos deste pedido são
    desligados e o worker do host apaga do disco (tabela apagar_pendente). Copiando para o PC não dá."""
    p = pedido(con, pid)
    if not p or p["status"] not in (*ATIVOS, "erro") or p["status"] == "entregando":
        raise ErroPedido("esse pedido não pode ser cancelado agora (já está sendo copiado para o PC?)")
    # pedido com erro também sai: se chegou ao qBit, o que baixou é apagado do servidor como nos outros
    no_qbit = p["status"] in NO_QBIT or (p["status"] == "erro" and any(f["qbit_nome"] for f in p["arquivos"]))
    quem = f" por {por}" if por else ""
    _marcar(con, pid, "cancelado", (f"apagado do servidor{quem} antes de ir para o PC" if no_qbit
                                    else (f"cancelado{quem}" if por else None)))
    if not no_qbit:
        return {}
    r = liberar(con, pid, qb or cliente(con))
    agora = time.time()
    nomes = {f["qbit_nome"]: f["infohash"] for f in p["arquivos"] if f["qbit_nome"]}
    con.executemany("INSERT INTO apagar_pendente(pedido_id, infohash, qbit_nome, criado_em) VALUES(?,?,?,?)",
                    [(pid, nomes[n], n, agora) for n in r["apagar_arquivos"] if n in nomes])
    con.commit()
    return r


# ------------------------------------------------------------------------------------------- qBit

def vagas(con) -> int | None:
    """Quantos pedidos ainda podem ir para o qBit agora (None = sem limite)."""
    maximo = int(ajustes(con)["baixando_max"])
    if maximo <= 0:
        return None
    (n,) = con.execute(f"SELECT COUNT(*) FROM pedidos WHERE status IN ({','.join('?' * len(EM_DOWNLOAD))})",
                       EM_DOWNLOAD).fetchone()
    return max(0, maximo - n)


def travado(con, usuario_id: int) -> int | None:
    """Pedido do dono cuja entrega falhou e ainda não foi entregue (None = fila do dono andando)."""
    r = con.execute("SELECT id FROM pedidos WHERE usuario_id=? AND falha_entrega IS NOT NULL "
                    "AND status IN ('baixado','entregando') ORDER BY id LIMIT 1", (usuario_id,)).fetchone()
    return r[0] if r else None


def travar_dono(con, pid_falhou: int, qb: Qbit) -> list:
    """A entrega do pedido falhou: os pedidos do mesmo dono que estão no download voltam para a fila (arquivos
    desligados no qBit; o que já baixou fica no disco e continua de onde parou). Devolve os ids parados."""
    (uid,) = con.execute("SELECT usuario_id FROM pedidos WHERE id=?", (pid_falhou,)).fetchone()
    parados = []
    for (pid,) in con.execute(f"SELECT id FROM pedidos WHERE usuario_id=? AND id!=? AND status IN "
                              f"({','.join('?' * len(EM_DOWNLOAD))}) ORDER BY id", (uid, pid_falhou, *EM_DOWNLOAD)).fetchall():
        p = pedido(con, pid)
        _marcar(con, pid, "aguardando_vez", MSG_DONO.format(pid=pid_falhou))  # antes de desligar: não conta mais como uso
        for infohash in {f["infohash"] for f in p["arquivos"]}:
            ids = [f["qbit_index"] for f in p["arquivos"] if f["infohash"] == infohash and f["qbit_index"] is not None
                   and not _usados_por_outros(con, pid, infohash, f["qbit_index"])]
            try:
                if ids and qb.torrent(infohash):
                    qb.prioridade(infohash, ids, 0)
            except ErroQbit as e:
                log.warning("pedido %s: falha ao parar no qBit: %s", pid, e)
        parados.append(pid)
    if parados:
        log.warning("entrega do #%s falhou: pedidos do mesmo dono parados: %s", pid_falhou, parados)
    return parados


def entrar(con, pid: int, qb: Qbit) -> bool:
    """Manda o pedido para o qBit se houver vaga; senão ele espera a vez. True se foi enviado (ou tentou)."""
    (uid,) = con.execute("SELECT usuario_id FROM pedidos WHERE id=?", (pid,)).fetchone()
    t = travado(con, uid)
    if t:
        _marcar(con, pid, "aguardando_vez", MSG_DONO.format(pid=t))
        return False
    if vagas(con) == 0:
        _marcar(con, pid, "aguardando_vez", MSG_VEZ)
        return False
    enviar(con, pid, qb)
    return True


def _espaco_ok(con, qb: Qbit, tamanho: int) -> bool:
    livre = qb.espaco_livre()
    if livre is None:
        return True
    (reservado,) = con.execute(
        "SELECT COALESCE(SUM(p.tamanho * (1 - p.progresso)), 0) FROM pedidos p WHERE p.status IN ('na_fila','baixando','pausado') "
    ).fetchone()
    return livre - reservado - tamanho >= ajustes(con)["espaco_minimo_gb"] * GB


_trava_envio = threading.Lock()


def enviar(con, pid: int, qb: Qbit):
    """Um envio por vez: a página (pedido novo) e o laço de sincronização podiam mandar o MESMO pedido juntos — o
    segundo tentava adicionar um torrent que o primeiro acabara de pôr e o qBit respondia "Fails." (pedido em erro).
    Dentro da trava, confere de novo se o pedido ainda espera envio."""
    with _trava_envio:
        r = con.execute("SELECT status FROM pedidos WHERE id=?", (pid,)).fetchone()
        if not r or r[0] not in ESPERANDO_VAGA:
            return
        _enviar(con, pid, qb)


def _enviar(con, pid: int, qb: Qbit):
    """Põe os arquivos do pedido no qBit: torrent da coleção entra PARADO, todos os arquivos com prioridade 0,
    liga só os pedidos e inicia. Se o torrent já existe (outro pedido da mesma coleção), só liga os arquivos."""
    p = pedido(con, pid)
    a = ajustes(con)
    try:
        if not _espaco_ok(con, qb, p["tamanho"]):
            _marcar(con, pid, "sem_espaco", "pouco espaço no servidor — o pedido começa sozinho quando liberar")
            return
        por_hash: dict = {}
        for f in p["arquivos"]:
            por_hash.setdefault(f["infohash"], []).append(f)
        for infohash, fs in por_hash.items():
            novo = qb.torrent(infohash) is None
            if novo:
                (local, nome) = con.execute("SELECT arquivo_local, nome FROM colecoes WHERE id=?",
                                            (fs[0]["colecao_id"],)).fetchone()
                with open(local, "rb") as fh:
                    conteudo = fh.read()
                qb.criar_categoria(a["qbit_categoria"])
                try:
                    qb.adicionar_torrent(conteudo, os.path.basename(local), a["qbit_categoria"], "minerva",
                                         a["qbit_pasta"] or None)
                except ErroQbit:
                    # "Fails." mas o torrent está lá: entrou mesmo assim (qBit lento). Continua como novo — zera
                    # todos os arquivos antes de ligar os do pedido (senão a coleção inteira baixaria)
                    if qb.torrent(infohash) is None:
                        raise
                qb.esperar_torrent(infohash)
            lista = qb.arquivos(infohash)
            if novo:
                qb.prioridade(infohash, [x["index"] for x in lista], 0)
            ids = []
            for f in fs:
                i = indice_por_caminho(lista, f["caminho"])
                if i is None:
                    raise ErroPedido(f"arquivo não encontrado no torrent: {f['caminho']}")
                nome_q = next(x["name"] for x in lista if x["index"] == i)
                con.execute("UPDATE pedido_arquivos SET qbit_index=?, qbit_nome=? WHERE pedido_id=? AND infohash=? AND so=?",
                            (i, nome_q, pid, infohash, f["so"]))
                ids.append(i)
            qb.prioridade(infohash, ids, 1)
            qb.iniciar(infohash)
        _marcar(con, pid, "na_fila")
    except (ErroQbit, ErroPedido, OSError) as e:
        log.warning("pedido %s: falha ao enviar: %s", pid, e)
        _marcar(con, pid, "erro", str(e))
        _desligar_ligados(con, pid, qb)


def _desligar_ligados(con, pid: int, qb: Qbit):
    """Envio que falhou no meio (pedido com vários torrents, ex.: cartão R36S): os arquivos dos torrents que já
    tinham sido ligados continuariam baixando sem dono — `erro` não conta como download nem entra na conferência.
    Desliga (prioridade 0) os que nenhum outro pedido usa."""
    for infohash, idx in con.execute("SELECT infohash, qbit_index FROM pedido_arquivos WHERE pedido_id=? "
                                     "AND qbit_index IS NOT NULL", (pid,)).fetchall():
        if _usados_por_outros(con, pid, infohash, idx):
            continue
        try:
            if qb.torrent(infohash):
                qb.prioridade(infohash, [idx], 0)
        except ErroQbit as e:
            log.warning("pedido %s: falha ao desligar %s/%s depois do erro: %s", pid, infohash, idx, e)


def _usados_por_outros(con, pid: int, infohash: str, qbit_index: int | None = None) -> bool:
    sql = (f"SELECT 1 FROM pedido_arquivos pa JOIN pedidos p ON p.id=pa.pedido_id WHERE pa.infohash=? AND p.id!=? "
           f"AND p.status IN ({','.join('?' * len(NO_QBIT))})")
    params = [infohash, pid, *NO_QBIT]
    if qbit_index is not None:
        sql += " AND pa.qbit_index=?"
        params.append(qbit_index)
    return con.execute(sql + " LIMIT 1", params).fetchone() is not None


def liberar(con, pid: int, qb: Qbit) -> dict:
    """Depois de entregue (ou cancelado): desliga os arquivos do pedido no torrent e apaga o torrent se ninguém
    mais usa. Devolve quais arquivos o worker pode apagar do disco (os que nenhum outro pedido usa)."""
    p = pedido(con, pid)
    apagar_arquivos, torrents_apagados = [], []
    for infohash in {f["infohash"] for f in p["arquivos"]}:
        fs = [f for f in p["arquivos"] if f["infohash"] == infohash]
        try:
            if not _usados_por_outros(con, pid, infohash):
                if qb.torrent(infohash):
                    qb.apagar(infohash, com_arquivos=True)
                torrents_apagados.append(infohash)
                continue
            livres = [f for f in fs if f["qbit_index"] is not None
                      and not _usados_por_outros(con, pid, infohash, f["qbit_index"])]
            if livres:
                qb.prioridade(infohash, [f["qbit_index"] for f in livres], 0)
                apagar_arquivos += [f["qbit_nome"] for f in livres if f["qbit_nome"]]
        except ErroQbit as e:
            log.warning("pedido %s: falha ao liberar %s: %s", pid, infohash, e)
    return {"apagar_arquivos": apagar_arquivos, "torrents_apagados": torrents_apagados}


# ------------------------------------------------------------------------------------------- status

def _marcar(con, pid: int, status: str, erro: str | None = None, **extra):
    campos = {"status": status, "erro": erro, "atualizado_em": time.time(), **extra}
    con.execute(f"UPDATE pedidos SET {', '.join(f'{k}=?' for k in campos)} WHERE id=?", (*campos.values(), pid))
    con.commit()


def sincronizar(con, qb: Qbit) -> dict:
    """Atualiza progresso/status dos pedidos no qBit e, se abriu vaga, manda os que esperavam (vez ou espaço)
    por ordem de pedido."""
    resumo = {"atualizados": 0, "reenviados": 0}
    _atualizar(con, qb, resumo)
    enviados = 0
    for pid, uid in con.execute(f"SELECT id, usuario_id FROM pedidos WHERE status IN "
                                f"({','.join('?' * len(ESPERANDO_VAGA))}) ORDER BY id", ESPERANDO_VAGA).fetchall():
        t = travado(con, uid)
        if t:  # dono com entrega falhando: não começa nada dele (e não ocupa a vez dos outros)
            msg = MSG_DONO.format(pid=t)
            if pedido(con, pid)["erro"] != msg:
                _marcar(con, pid, "aguardando_vez", msg)
            continue
        if vagas(con) == 0:
            q = pedido(con, pid)
            if q["status"] == "sem_espaco" or (q["erro"] or "").startswith("parado:"):
                _marcar(con, pid, "aguardando_vez", MSG_VEZ)
            continue
        enviar(con, pid, qb)
        enviados += 1
    resumo["reenviados"] = enviados
    if enviados:
        _atualizar(con, qb, resumo)  # já lê o estado no qBit dos que acabaram de entrar
    global _ultima_conferencia
    if time.time() - _ultima_conferencia >= CONFERIR_A_CADA:
        _ultima_conferencia = time.time()
        resumo.update(conferir(con, qb))
    return resumo


def conferir(con, qb: Qbit) -> dict:
    """Arquivos ligados no qBit × pedidos. Nos torrents dos pedidos em andamento:
    - arquivo ligado que nenhum pedido em andamento usa → desliga (prioridade 0) e registra no log. Visto em
      28/11/2026: vizinhos que dividem um pedaço com o arquivo pedido apareciam ligados ("caronas");
    - arquivo de pedido ainda baixando que está desligado e incompleto → religa.
    Não apaga nada do disco (quem apaga é a entrega)."""
    linhas = con.execute(
        f"SELECT pa.infohash, pa.qbit_index, p.status FROM pedido_arquivos pa JOIN pedidos p ON p.id=pa.pedido_id "
        f"WHERE p.status IN ({','.join('?' * len(NO_QBIT))}) AND pa.qbit_index IS NOT NULL", NO_QBIT).fetchall()
    usados: dict = {}
    baixando: dict = {}
    for infohash, idx, status in linhas:
        usados.setdefault(infohash, set()).add(idx)
        if status in EM_DOWNLOAD:
            baixando.setdefault(infohash, set()).add(idx)
    resumo = {"desligados": 0, "religados": 0}
    if not usados:
        return resumo
    existem = {t["hash"] for t in qb.info(list(usados))}
    for infohash in usados.keys() & existem:
        lista = qb.arquivos(infohash)
        sobra = [f for f in lista if f.get("priority", 0) > 0 and f["index"] not in usados[infohash]]
        faltam = [f for f in lista if f["index"] in baixando.get(infohash, set())
                  and f.get("priority", 0) == 0 and f.get("progress", 0) < 1]
        try:
            if sobra:
                qb.prioridade(infohash, [f["index"] for f in sobra], 0)
                log.warning("conferência %s: %d arquivo(s) ligados sem pedido desligados: %s", infohash[:8], len(sobra),
                            "; ".join(f["name"].rsplit("/", 1)[-1][:60] for f in sobra[:10]))
                resumo["desligados"] += len(sobra)
            if faltam:
                qb.prioridade(infohash, [f["index"] for f in faltam], 1)
                log.warning("conferência %s: %d arquivo(s) de pedido estavam desligados, religados: %s", infohash[:8],
                            len(faltam), "; ".join(f["name"].rsplit("/", 1)[-1][:60] for f in faltam[:10]))
                resumo["religados"] += len(faltam)
        except ErroQbit as e:
            log.warning("conferência %s falhou: %s", infohash[:8], e)
    return resumo


def _atualizar(con, qb: Qbit, resumo: dict):
    ativos = con.execute("SELECT id FROM pedidos WHERE status IN ('na_fila','baixando','pausado')").fetchall()
    if not ativos:
        return
    ped = {pid: pedido(con, pid) for (pid,) in ativos}
    hashes = {f["infohash"] for p in ped.values() for f in p["arquivos"]}
    torrents = {t["hash"]: t for t in qb.info(list(hashes))}
    arquivos_cache: dict = {}
    for pid, p in ped.items():
        total, feito, vel, estados, sumiu, hs = 0, 0.0, 0, set(), False, set()
        for f in p["arquivos"]:
            t = torrents.get(f["infohash"])
            if not t:
                sumiu = True
                break
            if f["infohash"] not in arquivos_cache:
                arquivos_cache[f["infohash"]] = {x["index"]: x for x in qb.arquivos(f["infohash"])}
            qf = arquivos_cache[f["infohash"]].get(f["qbit_index"])
            prog = qf["progress"] if qf else 0.0
            con.execute("UPDATE pedido_arquivos SET progresso=? WHERE pedido_id=? AND infohash=? AND so=?",
                        (prog, pid, f["infohash"], f["so"]))
            total += f["tamanho"]
            feito += f["tamanho"] * prog
            if f["infohash"] not in hs:
                vel += t.get("dlspeed", 0)
                hs.add(f["infohash"])
            estados.add(t.get("state", ""))
        if sumiu:
            _marcar(con, pid, "erro", "o torrent foi removido do qBittorrent")
            resumo["atualizados"] += 1
            continue
        prog = feito / total if total else 0
        if prog >= 0.9999:
            novo = "baixado"
        elif estados & {"error", "missingFiles"}:
            novo = "erro"
        elif estados <= {"stoppedDL", "pausedDL"}:
            novo = "pausado"
        elif prog > 0 or estados & {"downloading", "forcedDL"}:
            novo = "baixando"
        else:
            novo = "na_fila"
        extra = {"progresso": round(prog, 4), "velocidade": vel}
        if novo == "baixando" and vel > 0:  # média móvel para a previsão de chegada (previsao.py)
            velho = store.ajuste(con, "vel_media", None)
            store.definir_ajuste(con, "vel_media", vel if not velho else 0.8 * velho + 0.2 * vel)
        if novo == "baixado":
            extra["baixado_em"] = time.time()
        _marcar(con, pid, novo, "erro no qBittorrent (arquivos sumiram?)" if novo == "erro" else None, **extra)
        resumo["atualizados"] += 1


# ------------------------------------------------------------------------------------------- leitura

def pedido(con, pid: int) -> dict | None:
    r = con.execute("SELECT p.*, u.nome AS usuario, u.pc FROM pedidos p JOIN usuarios u ON u.id=p.usuario_id "
                    "WHERE p.id=?", (pid,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["arquivos"] = [dict(x) for x in con.execute(
        "SELECT * FROM pedido_arquivos WHERE pedido_id=? ORDER BY caminho", (pid,))]
    d["so"] = [f["so"] for f in d["arquivos"]]
    return d


def listar(con, usuario_id: int | None = None, limite: int = 100):
    sql = ("SELECT p.id, p.jogo_id, p.titulo, p.plataforma, p.versao_rotulo, p.tamanho, p.status, p.progresso, "
           "p.velocidade, p.erro, p.destino, p.criado_em, p.entregue_em, p.conferido, p.formato, u.nome AS usuario "
           "FROM pedidos p JOIN usuarios u ON u.id=p.usuario_id ")
    params: list = []
    if usuario_id:
        sql += "WHERE p.usuario_id=? "
        params.append(usuario_id)
    sql += "ORDER BY p.id DESC LIMIT ?"
    return [dict(r) for r in con.execute(sql, [*params, limite])]


def do_jogo(con, jogo_id: int, usuario_id: int):
    return [dict(r) for r in con.execute(
        "SELECT id, versao_chave, versao_rotulo, status, progresso, erro, magnet, destino, conferido FROM pedidos "
        "WHERE jogo_id=? AND usuario_id=? ORDER BY id DESC", (jogo_id, usuario_id))]


# ------------------------------------------------------------------------------------------- worker

def entregas_pendentes(con) -> list:
    """O que o worker do host deve copiar: pedidos baixados (e 'entregando' parados há mais de 2 h) — no máximo UM
    por dono a cada rodada (o mais antigo), para o PC que volta não receber tudo de uma vez."""
    ids = con.execute("SELECT id, usuario_id FROM pedidos WHERE status='baixado' OR (status='entregando' AND atualizado_em<?) "
                      "ORDER BY id", (time.time() - 7200,)).fetchall()
    saida, donos = [], set()
    for pid, uid in ids:
        if uid in donos:
            continue
        donos.add(uid)
        p = pedido(con, pid)
        artes = arte_dos_arquivos(con, p)
        saida.append({"id": pid, "usuario": p["usuario"], "pc": p["pc"], "titulo": p["titulo"],
                      "plataforma": p["plataforma"], "versao": p["versao_rotulo"], "tamanho": p["tamanho"],
                      "destino_relativo": destino_pc(con, p["sistema"]), "formato": p.get("formato") or "original",
                      "arquivos": [{"infohash": f["infohash"], "qbit_nome": f["qbit_nome"], "tamanho": f["tamanho"],
                                    "nome": f["caminho"].rsplit("/", 1)[-1], "subpasta": f.get("subpasta") or "",
                                    "converter": f.get("converter"),
                                    **artes.get((f["colecao_id"], f["so"]), {})}
                                   for f in p["arquivos"]]})
    return saida


def arte_dos_arquivos(con, p: dict) -> dict:
    """{(colecao_id, so): {"arte_jogo": id, "arte_nome": título}} dos arquivos que são o jogo em si num console do
    R36S (pedido avulso ou cartão). O worker baixa a arte (GET /api/worker/arte/<id>) e monta o gamelist.xml.
    Fica de fora: DLC/atualização (subpasta própria), jogo-pai e BIOS do arcade (outro jogo), console que não roda."""
    from .catalog import r36s
    saida = {}
    for f in p["arquivos"]:
        sub = f.get("subpasta") or ""
        if sub and "/roms/" not in sub:
            continue
        r = con.execute("SELECT j.id, j.titulo, pl.sistema FROM arquivos a JOIN jogos j ON j.id=a.jogo_id "
                        "JOIN plataformas pl ON pl.id=j.plataforma_id WHERE a.colecao_id=? AND a.idx=?",
                        (f["colecao_id"], f["so"])).fetchone()
        if not r or not r36s.info(r[2]) or (p["jogo_id"] and r[0] != p["jogo_id"]):
            continue
        saida[(f["colecao_id"], f["so"])] = {"arte_jogo": r[0], "arte_nome": r[1]}
    return saida


def relatar_entrega(con, pid: int, status: str, mensagem: str | None, destino: str | None, qb: Qbit,
                    falhou: bool = False, conferido: str | None = None) -> dict:
    """falhou=True: a cópia para o PC não deu certo (o pedido volta para 'baixado') → trava a fila do dono."""
    if status not in ("entregando", "entregue", "erro", "baixado"):
        raise ErroPedido("status inválido")
    p = pedido(con, pid)
    if not p:
        raise ErroPedido("pedido não existe")
    if p["status"] == "cancelado":  # apagado pela interface enquanto o worker olhava: não copia nem trava ninguém
        return {"cancelado": True}
    extra = {"destino": destino} if destino else {}
    if status == "entregue":
        extra["entregue_em"] = time.time()
        extra["progresso"] = 1
        extra["falha_entrega"] = None
        if conferido in ("sha256",):
            extra["conferido"] = conferido
    elif falhou:
        extra["falha_entrega"] = time.time()
    _marcar(con, pid, status, mensagem if status in ("erro", "baixado") else None, **extra)  # baixado+msg = aguardando
    if status == "entregue":
        return liberar(con, pid, qb)
    if falhou:
        return {"parados": travar_dono(con, pid, qb)}
    return {}


def apagar_pendentes(con) -> list:
    """Arquivos para o worker apagar do disco. Pula (e esquece) os que voltaram a ser usados por outro pedido."""
    saida = []
    for i, infohash, nome in con.execute("SELECT id, infohash, qbit_nome FROM apagar_pendente ORDER BY id").fetchall():
        uso = con.execute(f"SELECT 1 FROM pedido_arquivos pa JOIN pedidos p ON p.id=pa.pedido_id WHERE pa.infohash=? "
                          f"AND pa.qbit_nome=? AND p.status IN ({','.join('?' * len(NO_QBIT))}) LIMIT 1",
                          (infohash, nome, *NO_QBIT)).fetchone()
        if uso:
            con.execute("DELETE FROM apagar_pendente WHERE id=?", (i,))
            continue
        saida.append({"id": i, "infohash": infohash, "qbit_nome": nome})
    con.commit()
    return saida


def apagado(con, item_id: int):
    con.execute("DELETE FROM apagar_pendente WHERE id=?", (item_id,))
    con.commit()
