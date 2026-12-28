"""28/12/2026: BUY WING27 72% descartado, stop 38-40 ticks, piso WIN 50.

Mesmo com a faixa dita no prompt, a IA propos stop abaixo do piso e o
validador descartou o gatilho. Correcao: prompt com exemplo explicito
(stop minimo 250 pontos = 50 ticks) e ajuste deterministico do stop
para o piso da faixa ANTES do validador, com dimensionamento recalculado
pelo risco novo, nunca acima do risco configurado. ATR do WIN medido
das leituras da estacao (preco-ciclo), nunca o ATR do MES.
"""

import unittest

from harness import carregar, fonte_do_arquivo

PLANO_B3 = {"margem": 10000.0, "risco_pct": 4.0, "drawdown_maximo": 1000.0,
            "max_contratos": 3, "min_ticks_stop": 8}


def _ns():
    return carregar(
        ["VALOR_POR_PONTO", "VALOR_POR_PONTO_PADRAO", "TICK_MINIMO",
         "MIN_TICKS_STOP_PADRAO", "valor_por_ponto_do_ativo", "tick_do_ativo",
         "calcular_contratos", "dimensionar_pelo_plano",
         "drawdown_restante_hoje", "risco_comprometido_nas_posicoes",
         "texto_do_risco_comprometido", "FAIXA_TICKS_STOP",
         "faixa_de_stop_do_ativo", "faixa_de_stop_efetiva",
         "avaliar_tamanho_do_stop", "ajustar_stop_ao_piso_da_faixa",
         "_instrucao_de_escala_do_stop"],
        stubs={"plano_da_conta_ativa": lambda: dict(PLANO_B3),
               "operacoes_fechadas_hoje": lambda **_: [],
               "posicoes_do_ciclo": lambda: [],
               "carregar_posicoes": lambda: [],
               "_e_da_conta_ativa": lambda p: True,
               "contexto_ciclo_atual": lambda: None, "_estacoes": None})


class TestStopPisoWin(unittest.TestCase):

    def test_prompt_exemplo_stop_minimo_250_pontos(self):
        texto = _ns()["_instrucao_de_escala_do_stop"](
            "WING27", plano=dict(PLANO_B3))
        self.assertIn("stop mínimo = 50 ticks = 250 pontos", texto)
        self.assertIn("38 ticks (190 pontos) é INVÁLIDO", texto)

    def test_buy_stop_38_vira_50_e_dimensiona_no_risco(self):
        ns = _ns()
        entry, stop_ia = 169500.0, 169310.0      # 190 pontos = 38 ticks
        res = ns["ajustar_stop_ao_piso_da_faixa"](
            "BUY", entry, stop_ia, "WING27", plano=dict(PLANO_B3))
        self.assertTrue(res["ajustado"])
        self.assertEqual(res["ticks_antes"], 38)
        self.assertEqual(res["ticks_depois"], 50)
        self.assertEqual(res["stop"], 169250.0)  # 250 pontos abaixo
        ok, ticks, _ = ns["avaliar_tamanho_do_stop"](
            entry, res["stop"], "WING27", plano=dict(PLANO_B3))
        self.assertTrue(ok)
        self.assertEqual(ticks, 50)
        dim = ns["dimensionar_pelo_plano"](
            entry, res["stop"], "WING27", dict(PLANO_B3))
        self.assertGreaterEqual(dim["contratos"], 1)
        self.assertLessEqual(dim["contratos"], 3)
        # Risco real nunca acima do orcamento dele: 4% de R$10.000.
        self.assertLessEqual(dim["risco_real_usd"], 400.0)

    def test_sell_stop_curto_afasta_para_cima(self):
        res = _ns()["ajustar_stop_ao_piso_da_faixa"](
            "SELL", 169500.0, 169700.0, "WING27", plano=dict(PLANO_B3))
        self.assertTrue(res["ajustado"])
        self.assertEqual(res["stop"], 169750.0)

    def test_stop_dentro_da_faixa_nao_mexe(self):
        res = _ns()["ajustar_stop_ao_piso_da_faixa"](
            "BUY", 169500.0, 169200.0, "WING27", plano=dict(PLANO_B3))
        self.assertFalse(res["ajustado"])

    def test_stop_acima_do_teto_nao_encurta(self):
        ns = _ns()
        res = ns["ajustar_stop_ao_piso_da_faixa"](
            "BUY", 169500.0, 167000.0, "WING27", plano=dict(PLANO_B3))
        self.assertFalse(res["ajustado"])
        ok, _t, _m = ns["avaliar_tamanho_do_stop"](
            169500.0, 167000.0, "WING27", plano=dict(PLANO_B3))
        self.assertFalse(ok)

    def test_atr_win_das_leituras_da_estacao(self):
        fonte = fonte_do_arquivo()
        self.assertIn("_pontos_preco_ciclo_para_atr(chave)", fonte)
        self.assertIn("_ativo_est", fonte)
        self.assertIn("ATR do MES nao serve para o WIN", fonte)


if __name__ == "__main__":
    unittest.main()
