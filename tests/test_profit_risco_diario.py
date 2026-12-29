"""Ordem do Profit entra no diario e passa pela revalidacao de risco."""
import unittest
from unittest import mock

import main_app as app

CONTA = "conta_b3_profit"
PLANO = {"drawdown_maximo": 1000.0, "max_stops_seguidos": 2,
         "max_operacoes_dia": 20, "cooldown_stop_min": 30}


class Base(unittest.TestCase):
    def setUp(self):
        self.diario = []
        for nome, valor in (
                ("carregar_posicoes",
                 lambda: [dict(p) for p in self.diario]),
                ("salvar_posicoes", self._salvar),
                ("conta_ativa_id", lambda: CONTA)):
            ajuste = mock.patch.object(app, nome, valor)
            ajuste.start()
            self.addCleanup(ajuste.stop)

    def _salvar(self, lista):
        self.diario = [dict(p) for p in lista]

    def registrar(self, status, chave="profit-1-unico"):
        return app.registrar_ordem_profit_no_diario(
            {"status": status, "id_interno": chave}, "BUY", "WING27", 3,
            169500.0, 169000.0, 170500.0, CONTA, 1)


class TestDiarioDoProfit(Base):
    def test_clique_entra_no_diario_na_conta_b3(self):
        pos = self.registrar("desconhecido")
        self.assertEqual((pos["conta_id"], pos["status"], pos["contratos"]),
                         (CONTA, "ABERTA", 3))
        self.assertTrue(pos["enviada_plataforma"])

    def test_sem_clique_nao_entra_e_nao_duplica(self):
        self.assertIsNone(self.registrar("bloqueada"))
        self.assertEqual(self.diario, [])
        self.registrar("executada")
        self.assertIsNone(self.registrar("executada"))
        self.assertEqual(len(self.diario), 1)

    def test_alvo_fica_incerto_e_stop_conta_como_perda(self):
        pos = self.registrar("executada")
        self.assertEqual(
            app.decidir_desfecho_da_posicao(pos, 170600.0)[0], "INCERTO")
        self.assertEqual(
            app.decidir_desfecho_da_posicao(pos, 168900.0)[0], "STOP")


class TestGateDoProfit(Base):
    def test_risco_maior_que_o_resto_do_dia_bloqueia(self):
        ok, motivo = app.gate_envio_profit(
            PLANO, CONTA, {"contratos": 3, "risco_real_usd": 1200.0})
        self.assertFalse(ok)
        self.assertIn("drawdown", motivo)

    def test_dentro_do_limite_passa_e_posicao_aberta_consome(self):
        sizing = {"contratos": 3, "risco_real_usd": 300.0}
        self.assertTrue(app.gate_envio_profit(PLANO, CONTA, sizing)[0])
        for i in range(3):
            self.registrar("executada", "profit-%d-unico" % i)
        self.assertFalse(app.gate_envio_profit(PLANO, CONTA, sizing)[0])


if __name__ == "__main__":
    unittest.main()
