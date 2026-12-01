"""Previsão de chegada no PC (fila de download + faixas em que o worker não copia)."""
import os
import tempfile
import time
import unittest

from app import config, previsao, usuarios
from app.indexer import store

GB = 1024 ** 3
H = 3600


class TestPrevisao(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        config.BANCO = os.path.join(self.tmp.name, "t.db")
        self.con = store.conectar(config.BANCO)
        self.ana = usuarios.criar(self.con, "ana", "senha-boa-1")
        self.bia = usuarios.criar(self.con, "bia", "senha-boa-2")
        self.agora = 1_800_000_000.0                       # instante fixo (múltiplo de 5 min)
        store.definir_ajuste(self.con, "vel_media", 10e6)  # 10 MB/s de download
        store.definir_ajuste(self.con, "agenda_worker", {"faixas": [], "velocidade_mb_s": 100})

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def pedido(self, uid, status, tamanho, progresso=0.0, vel=0):
        cur = self.con.execute(
            "INSERT INTO pedidos(usuario_id, jogo_id, titulo, plataforma, sistema, versao_chave, versao_rotulo, tamanho, "
            "status, progresso, velocidade, criado_em, atualizado_em) VALUES(?,1,'J','X','X','v','v',?,?,?,?,1,1)",
            (uid, tamanho, status, progresso, vel))
        self.con.commit()
        return cur.lastrowid

    def test_fila_de_um_por_vez(self):
        a = self.pedido(self.ana, "baixando", 10e9, 0.5, 20e6)      # faltam 5 GB a 20 MB/s = 250 s
        b = self.pedido(self.bia, "aguardando_vez", 1e9)              # depois: 1 GB a 10 MB/s = 100 s
        p = previsao.calcular(self.con, self.agora)
        self.assertAlmostEqual(p[a], self.agora + 300 + 100, delta=1)  # próxima rodada (5 min) + cópia 10 GB/100 MB/s
        self.assertAlmostEqual(p[b], self.agora + 600 + 10, delta=1)   # baixa até 350 s → rodada de 600 s + cópia 10 s

    def test_faixa_bloqueada_empurra_a_entrega(self):
        store.definir_ajuste(self.con, "agenda_worker", {"faixas": [[self.agora, self.agora + 2 * H, "ponta"]],
                                                         "velocidade_mb_s": 100})
        a = self.pedido(self.ana, "baixado", 1e9)
        self.assertAlmostEqual(previsao.calcular(self.con, self.agora)[a], self.agora + 2 * H + 10, delta=1)

    def test_um_por_dono_e_travado_sem_previsao(self):
        a = self.pedido(self.ana, "baixado", 10e9)
        b = self.pedido(self.ana, "baixado", 10e9)                    # mesmo dono: só depois do primeiro
        p = previsao.calcular(self.con, self.agora)
        self.assertGreaterEqual(p[b], p[a] + 100)
        self.con.execute("UPDATE pedidos SET falha_entrega=1 WHERE id=?", (a,))
        self.con.commit()
        self.assertNotIn(b, previsao.calcular(self.con, self.agora))  # dono travado: sem previsão

    def test_texto(self):
        agora = time.mktime((2026, 12, 1, 15, 0, 0, 0, 0, -1))
        self.assertEqual(previsao.texto(agora + 2 * H + 60, agora), "hoje ~17:10")
        self.assertEqual(previsao.texto(agora + 14 * H, agora), "amanhã ~05:00")
        self.assertIsNone(previsao.texto(None))
