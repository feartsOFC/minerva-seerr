"""Usuários (admin ou usuário comum), cada um ligado ao PC que recebe os jogos (opcional).

CLI:  python -m app.usuarios criar ana --admin --pc ana --gerar   (mostra a senha gerada uma vez)
      python -m app.usuarios senha ana
      python -m app.usuarios listar
"""
import argparse
import getpass
import hashlib
import hmac
import os
import secrets
import sys
import threading
import time

ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id         INTEGER PRIMARY KEY,
    nome       TEXT UNIQUE NOT NULL COLLATE NOCASE,
    senha_hash TEXT NOT NULL,
    papel      TEXT NOT NULL DEFAULT 'usuario' CHECK (papel IN ('admin','usuario')),
    pc         TEXT,                        -- chave do PC no config do worker de entrega (PCS)
    ativo      INTEGER NOT NULL DEFAULT 1,
    criado_em  REAL
);
CREATE TABLE IF NOT EXISTS sessoes (
    token      TEXT PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    criada_em  REAL,
    expira_em  REAL
);
-- coração do jogo (v0.13.0): favorito (vermelho) e "já tenho" (verde), por usuário
CREATE TABLE IF NOT EXISTS marcas (
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    jogo_id    INTEGER NOT NULL,
    tipo       TEXT NOT NULL CHECK (tipo IN ('favorito','tenho')),
    em         REAL,
    PRIMARY KEY (usuario_id, jogo_id, tipo)
);
"""
ITERACOES = 240_000
SESSAO_DIAS = 30


def preparar(con):
    con.executescript(ESQUEMA)


MARCAS = ("favorito", "tenho")


def marcar(con, usuario_id: int, jogo_id: int, tipo: str, ligado: bool):
    """Liga/desliga o coração (favorito ou já tenho) de um jogo para o usuário."""
    if tipo not in MARCAS:
        raise ValueError("tipo de marca inválido")
    if ligado:
        con.execute("INSERT OR IGNORE INTO marcas(usuario_id, jogo_id, tipo, em) VALUES(?,?,?,?)",
                    (usuario_id, jogo_id, tipo, time.time()))
    else:
        con.execute("DELETE FROM marcas WHERE usuario_id=? AND jogo_id=? AND tipo=?", (usuario_id, jogo_id, tipo))
    con.commit()


def marcas_de(con, usuario_id: int, jogo_ids) -> dict:
    """{jogo_id: {"favorito", "tenho"}} só dos jogos marcados."""
    ids = list(jogo_ids)
    if not ids:
        return {}
    r = {}
    for jid, tipo in con.execute(f"SELECT jogo_id, tipo FROM marcas WHERE usuario_id=? AND jogo_id IN "
                                 f"({','.join('?' * len(ids))})", (usuario_id, *ids)):
        r.setdefault(jid, set()).add(tipo)
    return r


def jogos_marcados(con, usuario_id: int, tipo: str, limite: int = 500) -> list[int]:
    """Ids dos jogos com a marca, o mais recente primeiro."""
    return [x[0] for x in con.execute("SELECT jogo_id FROM marcas WHERE usuario_id=? AND tipo=? ORDER BY em DESC LIMIT ?",
                                      (usuario_id, tipo, limite))]


def hash_senha(senha: str, sal: bytes | None = None) -> str:
    sal = sal or os.urandom(16)
    h = hashlib.pbkdf2_hmac("sha256", senha.encode(), sal, ITERACOES)
    return f"pbkdf2_sha256${ITERACOES}${sal.hex()}${h.hex()}"


def conferir_senha(senha: str, guardado: str) -> bool:
    try:
        _, it, sal, h = guardado.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", senha.encode(), bytes.fromhex(sal), int(it))
        return hmac.compare_digest(calc.hex(), h)
    except Exception:  # noqa: BLE001
        return False


def criar(con, nome: str, senha: str, admin: bool = False, pc: str | None = None) -> int:
    if len(senha) < 8:
        raise ValueError("senha precisa de 8+ caracteres")
    cur = con.execute("INSERT INTO usuarios(nome, senha_hash, papel, pc, criado_em) VALUES(?,?,?,?,?)",
                      (nome, hash_senha(senha), "admin" if admin else "usuario", pc, time.time()))
    con.commit()
    return cur.lastrowid


def trocar_senha(con, nome: str, senha: str):
    if len(senha) < 8:
        raise ValueError("senha precisa de 8+ caracteres")
    if not con.execute("UPDATE usuarios SET senha_hash=? WHERE nome=?", (hash_senha(senha), nome)).rowcount:
        raise ValueError("usuário não existe")
    con.execute("DELETE FROM sessoes WHERE usuario_id=(SELECT id FROM usuarios WHERE nome=?)", (nome,))
    con.commit()


# --- limite de tentativas (02/12/2026): cada tentativa custa um PBKDF2 de 240 mil iterações (~0,2 s de CPU do
# iMac); sem limite dava para forçar senha e ainda ocupar a CPU. Em memória: reiniciar o app zera (aceitável).
JANELA_S = 15 * 60
MAX_POR_NOME = 5      # erros seguidos do mesmo usuário na janela
MAX_POR_IP = 20       # erros de um mesmo endereço (qualquer usuário) na janela
_falhas: dict = {}
_trava_falhas = threading.Lock()


def _recentes(chave, agora):
    lista = [t for t in _falhas.get(chave, ()) if agora - t < JANELA_S]
    if lista:
        _falhas[chave] = lista
    else:
        _falhas.pop(chave, None)
    return lista


def espera_login(nome: str, ip: str | None) -> int:
    """Segundos até poder tentar de novo (0 = pode tentar agora)."""
    agora = time.time()
    with _trava_falhas:
        espera = 0
        for chave, maximo in ((("nome", nome.strip().lower()), MAX_POR_NOME), (("ip", ip or "?"), MAX_POR_IP)):
            lista = _recentes(chave, agora)
            if len(lista) >= maximo:
                espera = max(espera, int(lista[-maximo] + JANELA_S - agora) + 1)
        return espera


def registrar_login(nome: str, ip: str | None, ok: bool):
    agora = time.time()
    with _trava_falhas:
        chave_nome = ("nome", nome.strip().lower())
        if ok:
            _falhas.pop(chave_nome, None)
            return
        for chave in (chave_nome, ("ip", ip or "?")):
            _falhas.setdefault(chave, []).append(agora)


def autenticar(con, nome: str, senha: str) -> dict | None:
    r = con.execute("SELECT * FROM usuarios WHERE nome=? AND ativo=1", (nome,)).fetchone()
    if r and conferir_senha(senha, r["senha_hash"]):
        return dict(r)
    hash_senha(senha)  # mesmo custo quando o usuário não existe
    return None


def abrir_sessao(con, usuario_id: int) -> str:
    token = secrets.token_urlsafe(32)
    agora = time.time()
    con.execute("DELETE FROM sessoes WHERE expira_em < ?", (agora,))
    con.execute("INSERT INTO sessoes VALUES(?,?,?,?)", (token, usuario_id, agora, agora + SESSAO_DIAS * 86400))
    con.commit()
    return token


def da_sessao(con, token: str | None) -> dict | None:
    if not token:
        return None
    r = con.execute("SELECT u.* FROM sessoes s JOIN usuarios u ON u.id=s.usuario_id "
                    "WHERE s.token=? AND s.expira_em>? AND u.ativo=1", (token, time.time())).fetchone()
    return dict(r) if r else None


def fechar_sessao(con, token: str):
    con.execute("DELETE FROM sessoes WHERE token=?", (token,))
    con.commit()


def listar(con):
    return [dict(r) for r in con.execute("SELECT id, nome, papel, pc, ativo FROM usuarios ORDER BY nome")]


def main(argv=None):
    from . import config
    from .indexer import store
    p = argparse.ArgumentParser(prog="python -m app.usuarios")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("criar")
    c.add_argument("nome")
    c.add_argument("--admin", action="store_true")
    c.add_argument("--pc")
    c.add_argument("--gerar", action="store_true", help="gera uma senha aleatória e mostra uma vez")
    s = sub.add_parser("senha")
    s.add_argument("nome")
    s.add_argument("--gerar", action="store_true")
    sub.add_parser("listar")
    a = p.parse_args(argv)
    con = store.conectar(config.BANCO)
    if a.cmd == "listar":
        for u in listar(con):
            print(f"{u['nome']:10} {u['papel']:8} pc={u['pc'] or '-'} {'ativo' if u['ativo'] else 'inativo'}")
        return 0
    senha = secrets.token_urlsafe(9) if a.gerar else getpass.getpass("Senha: ")
    if a.cmd == "criar":
        criar(con, a.nome, senha, a.admin, a.pc)
    else:
        trocar_senha(con, a.nome, senha)
    print(f"ok{f' — senha: {senha}' if a.gerar else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
