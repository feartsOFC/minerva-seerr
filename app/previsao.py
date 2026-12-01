"""Previsão de chegada no PC: simula a fila de download e a entrega do worker.

Download: `baixando_max` vagas (0 = todos juntos), por ordem de pedido. Quem está baixando usa a velocidade
atual; quem espera usa a média recente (ajuste `vel_media`, atualizada na sincronização com o qBit).
Entrega: o worker do host roda a cada 5 min, copia um pedido por dono de cada vez e não começa uma cópia que
cruze uma faixa bloqueada (horário de ponta, backup). As faixas dos próximos dias e a velocidade da cópia vêm do
próprio worker (POST /api/worker/agenda, ajuste `agenda_worker`); sem isso, não há faixas e a cópia é 40 MB/s.
É uma estimativa: some quando o pedido está pausado, travado (entrega do dono falhou), com erro ou sem velocidade.
"""
import heapq
import math
import time

from . import pedidos
from .indexer import store

TICK = 300                 # o cron do worker roda a cada 5 min
FOLGA_COPIA = 600          # o worker só começa se a cópia + 10 min couber antes da próxima faixa
VEL_PADRAO = 3e6           # B/s de download quando ainda não há média (3 MB/s)
VEL_CONVERSAO = 30e6       # B/s da conversão no host (.chd / GOD), estimativa
COPIA_PADRAO = 40e6        # B/s da cópia para o PC (igual ao padrão do worker)


def _proximo_tick(t: float) -> float:
    return math.ceil(t / TICK) * TICK


def _encaixar(t: float, dur: float, faixas) -> float:
    """Primeiro instante >= t em que [t, t + dur + folga] não cruza nenhuma faixa bloqueada."""
    for _ in range(50):
        t = _proximo_tick(t)
        cruza = [b for a, b, *_ in faixas if t < b and t + dur + FOLGA_COPIA > a]
        if not cruza:
            return t
        t = max(cruza)
    return t


def calcular(con, agora: float | None = None) -> dict:
    """{pedido_id: instante previsto de chegada no PC} para os pedidos que ainda vão chegar."""
    agora = agora or time.time()
    agenda = store.ajuste(con, "agenda_worker", {}) or {}
    faixas = [f for f in agenda.get("faixas", []) if f[1] > agora]
    vel_copia = (agenda.get("velocidade_mb_s") or COPIA_PADRAO / 1e6) * 1e6
    vel_dl = store.ajuste(con, "vel_media", None) or VEL_PADRAO
    maximo = int(pedidos.ajustes(con)["baixando_max"])
    linhas = con.execute(
        "SELECT id, usuario_id, status, tamanho, progresso, velocidade, falha_entrega, formato FROM pedidos WHERE status IN "
        "('aguardando_vez','sem_espaco','na_fila','baixando','baixado','entregando') ORDER BY id").fetchall()
    travados = {r["usuario_id"] for r in linhas if r["falha_entrega"] and r["status"] in ("baixado", "entregando")}

    pronto: dict = {}
    vagas: list = []                                   # instantes em que cada vaga de download fica livre
    for r in linhas:
        if r["status"] in ("na_fila", "baixando"):
            falta = r["tamanho"] * (1 - (r["progresso"] or 0))
            fim = agora + falta / (r["velocidade"] if r["velocidade"] else vel_dl)
            pronto[r["id"]] = fim
            heapq.heappush(vagas, fim)
    for r in linhas:
        if r["status"] in ("aguardando_vez", "sem_espaco") and r["usuario_id"] not in travados:
            if maximo > 0 and len(vagas) >= maximo:
                inicio = heapq.heappop(vagas)
            else:
                inicio = agora
            fim = max(inicio, agora) + r["tamanho"] / vel_dl
            pronto[r["id"]] = fim
            heapq.heappush(vagas, fim)
        elif r["status"] == "baixado" and r["usuario_id"] not in travados:
            pronto[r["id"]] = agora
        elif r["status"] == "entregando":
            pronto[r["id"]] = agora

    livre_dono: dict = {}
    chegada: dict = {}
    tam = {r["id"]: r for r in linhas}
    for pid in sorted(pronto, key=lambda p: (pronto[p], p)):
        r = tam[pid]
        dur = r["tamanho"] / vel_copia + (r["tamanho"] / VEL_CONVERSAO if (r["formato"] or "original") != "original" else 0)
        if r["status"] == "entregando":                # já copiando (sem saber quanto): metade da cópia
            fim = agora + dur / 2
        else:
            inicio = _encaixar(max(pronto[pid], livre_dono.get(r["usuario_id"], 0)), dur, faixas)
            fim = inicio + dur
        livre_dono[r["usuario_id"]] = fim
        chegada[pid] = fim
    return chegada


def texto(ts: float | None, agora: float | None = None) -> str | None:
    """"hoje ~23:10", "amanhã ~04:40", "05/12 ~10:00" (arredondado para 10 min)."""
    if not ts:
        return None
    agora = agora or time.time()
    ts = math.ceil(ts / 600) * 600
    d, h = time.localtime(ts), time.localtime(agora)
    hora = time.strftime("%H:%M", d)
    dias = (time.mktime((d.tm_year, d.tm_mon, d.tm_mday, 0, 0, 0, 0, 0, -1))
            - time.mktime((h.tm_year, h.tm_mon, h.tm_mday, 0, 0, 0, 0, 0, -1))) / 86400
    if round(dias) == 0:
        return f"hoje ~{hora}"
    if round(dias) == 1:
        return f"amanhã ~{hora}"
    return time.strftime("%d/%m", d) + f" ~{hora}"
