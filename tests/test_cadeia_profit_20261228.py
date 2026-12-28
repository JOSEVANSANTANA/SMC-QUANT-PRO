"""Cadeia sugestao -> boleta Profit, travas de 28/12/2026.

Cada teste e uma trava que segurou ordem naquele dia: zona e
probabilidade na regua do MES aplicadas ao WIN, cenario armado sem
ordem congelando o ativo, bracket OCO fora da geometria dimensionada
e ensaio ponta a ponta chegando a boleta preparada sem clicar.
Fakes: nenhum clique real, nenhuma ordem.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import preditivo
import profit_envio as pe
from test_profit_boleta import Cenario, calibrar_cena, leitura_simulador

TICK_WIN = 5.0


class TestZonaEscalaTick(unittest.TestCase):
    def test_win_35_pontos_e_perto(self):
        # 17h40: BUY a 35 pts da entrada virou armado sem ordem no
        # teto de 8 pts do MES. 35 pts no WIN sao 7 ticks: perto.
        d = preditivo.avaliar_distancia(
            "BUY", 169535, 169500, atr=120.0, tick=TICK_WIN)
        self.assertTrue(d["pode_pendente"], d)

    def test_win_170_pontos_cabe_no_teto(self):
        d = preditivo.avaliar_distancia(
            "BUY", 169670, 169500, atr=400.0, tick=TICK_WIN)
        self.assertTrue(d["pode_pendente"], d)
        self.assertGreaterEqual(d["teto"], 170)

    def test_mes_inalterado(self):
        d = preditivo.avaliar_distancia("BUY", 7480, 7445, atr=4.0)
        self.assertFalse(d["pode_pendente"], d)
        self.assertLessEqual(d["teto"], 12)

    def test_win_longe_de_verdade_arma_sem_ordem(self):
        d = preditivo.avaliar_distancia(
            "BUY", 170000, 169500, atr=120.0, tick=TICK_WIN)
        self.assertFalse(d["pode_pendente"], d)


class TestProbabilidadeEscalaTick(unittest.TestCase):
    def test_win_35_pontos_nao_desconta(self):
        valor, _ = preditivo.calibrar_probabilidade(
            77, distancia=35, tick=TICK_WIN)
        self.assertEqual(valor, 77)

    def test_win_150_pontos_desconta(self):
        valor, detalhe = preditivo.calibrar_probabilidade(
            77, distancia=150, tick=TICK_WIN)
        self.assertEqual(valor, 65)
        self.assertIn("100", detalhe)

    def test_mes_inalterado(self):
        valor, _ = preditivo.calibrar_probabilidade(77, distancia=35)
        self.assertEqual(valor, 65)


class TestCenarioArmadoNaoCongela(unittest.TestCase):
    def _armar_buy(self, maquina, agora=1000.0):
        r = maquina.registrar_leitura(
            "conta_b3_profit", "WING27", "BUY", 169500, 169250,
            170000, 170000, 169535, janela="Profit", probabilidade=74,
            agora=agora, timeframe_segundos=300, papel="gatilho",
            tick=TICK_WIN, atr=120.0, limiar_virada=65)
        self.assertTrue(r["pode_ordem"], r)
        return r

    def test_sell_forte_substitui_armado_sem_ordem(self):
        # 17h41: SELL 72% recusado por contradizer o BUY armado.
        m = preditivo.MaquinaCenario()
        self._armar_buy(m)
        r = m.registrar_leitura(
            "conta_b3_profit", "WING27", "SELL", 169520, 169770,
            169020, 169020, 169505, janela="Profit", probabilidade=72,
            agora=1060.0, timeframe_segundos=300, papel="gatilho",
            tick=TICK_WIN, atr=120.0, limiar_virada=65)
        self.assertTrue(r["pode_ordem"], r)
        self.assertEqual(
            m.cenarios[("conta_b3_profit", "WING27")]["acao"], "SELL")

    def test_sell_fraco_continua_contradicao(self):
        m = preditivo.MaquinaCenario()
        self._armar_buy(m)
        r = m.registrar_leitura(
            "conta_b3_profit", "WING27", "SELL", 169520, 169770,
            169020, 169020, 169505, janela="Profit", probabilidade=60,
            agora=1060.0, timeframe_segundos=300, papel="gatilho",
            tick=TICK_WIN, atr=120.0, limiar_virada=65)
        self.assertFalse(r["pode_ordem"], r)
        self.assertTrue(r.get("contradicao"), r)

    def test_armado_invalidado_nao_bloqueia(self):
        m = preditivo.MaquinaCenario()
        self._armar_buy(m)
        # Preco cruzou a invalidacao do BUY: armado morreu, SELL decide.
        r = m.registrar_leitura(
            "conta_b3_profit", "WING27", "SELL", 169200, 169450,
            168700, 168700, 169240, janela="Profit", probabilidade=60,
            agora=1060.0, timeframe_segundos=300, papel="gatilho",
            tick=TICK_WIN, atr=120.0, limiar_virada=65)
        self.assertTrue(r["pode_ordem"], r)


def cfg_boleta(gain=200, loss=100, calib_path=""):
    return {
        "contas": [{"id": "conta_b3_profit", "plataforma": "profit",
                    "plano_trading": {}}],
        "estacoes": [{"id": "est_profit_win", "plataforma": "profit",
                      "ativa": True, "conta_id": "conta_b3_profit"}],
        "profit_envio": {
            "habilitado": True, "rota": "boleta", "ambiente": "real",
            "conta_id_smc": "conta_b3_profit",
            "boleta_estrategia": "prova smc 100",
            "boleta_gain_ticks": gain, "boleta_loss_ticks": loss,
            "boleta_calibracao_real_path": calib_path,
        },
    }


PLANO_B3 = {"margem": 10000, "risco_pct": 4.0, "drawdown_maximo": 1000,
            "max_contratos": 3, "max_contratos_b3": 3}


class TestGeometriaOco(unittest.TestCase):
    def test_gain100_loss100_e_rr1_nomeado(self):
        geo = pe.geometria_efetiva_boleta(
            cfg_boleta(gain=100, loss=100), "BUY",
            169500, 169250, 170000, "WING27")
        self.assertTrue(geo["ajustado"], geo)
        self.assertEqual(geo["stop"], 169000)
        self.assertEqual(geo["alvo"], 170000)
        self.assertEqual(geo["rr_efetivo"], 1.0)

    def test_intencao_rr1_recusada_no_piso(self):
        intencao = pe.IntencaoOrdemProfit(
            conta_id="conta_b3_profit", ativo="WING27", lado="compra",
            quantidade=3, entry=169500, stop=169000, alvo=170000,
            ambiente="real")
        erros = pe.validar_intencao(
            cfg_boleta(gain=100, loss=100), intencao, rr_minimo=2.0)
        self.assertTrue(any("R:R efetivo da OCO" in e for e in erros),
                        erros)

    def test_loss_maior_que_stop_dimensionado_recusa(self):
        intencao = pe.IntencaoOrdemProfit(
            conta_id="conta_b3_profit", ativo="WING27", lado="compra",
            quantidade=3, entry=169500, stop=169250, alvo=170000,
            ambiente="real")
        erros = pe.validar_intencao(
            cfg_boleta(gain=200, loss=100), intencao, rr_minimo=2.0)
        self.assertTrue(any("maior que o stop" in e for e in erros),
                        erros)

    def test_gain200_loss100_passa(self):
        intencao = pe.IntencaoOrdemProfit(
            conta_id="conta_b3_profit", ativo="WING27", lado="compra",
            quantidade=3, entry=169500, stop=169000, alvo=170500,
            ambiente="real")
        erros = pe.validar_intencao(
            cfg_boleta(gain=200, loss=100), intencao, rr_minimo=2.0)
        self.assertEqual(erros, [])


class TestEnsaioBoletaPreparada(unittest.TestCase):
    def _cenario_real(self, **leitura_kw):
        rotulo = "Conta Real Calibrada"
        calib = calibrar_cena(rotulo, "real", "prova smc 100")
        leitura = leitura_simulador(
            conta_rotulo=rotulo, estrategia="prova smc 100",
            quantidade=3, texto_bruto=rotulo, **leitura_kw)
        cenario = Cenario(leitura=leitura, foreground=False)
        return cenario, cenario.executor(calib=calib)

    def _intencao(self):
        return pe.IntencaoOrdemProfit(
            conta_id="conta_b3_profit", ativo="WING27", lado="compra",
            quantidade=3, entry=169500, stop=169000, alvo=170500,
            ambiente="real")

    def test_ensaio_chega_a_boleta_sem_clicar(self):
        cenario, executor = self._cenario_real()
        with tempfile.TemporaryDirectory() as d:
            calib_path = os.path.join(d, "calib.json")
            executor.calib.salvar(calib_path)
            resultado = pe.ensaio_boleta_preparada(
                cfg_boleta(calib_path=calib_path), PLANO_B3,
                self._intencao(), executor_boleta=executor,
                rr_minimo=2.0)
        self.assertTrue(resultado["pronta"], resultado["motivos"])
        self.assertFalse(resultado["enviou"])
        self.assertEqual(cenario.cliques, [])
        self.assertEqual(cenario.digitados, [])
        preparo = resultado["preparo"]
        self.assertTrue(preparo["pronta"], preparo)
        self.assertIsNotNone(preparo["ponto_clique"])
        self.assertEqual(preparo["quantidade"], 3)
        self.assertEqual(preparo["posicao_qtd"], 0)

    def test_ensaio_conta_divergente_bloqueia_sem_clicar(self):
        cenario, executor = self._cenario_real()
        cenario.leitura.conta_rotulo = "Outra Conta"
        cenario.leitura.texto_bruto = "Outra Conta"
        resultado = pe.ensaio_boleta_preparada(
            cfg_boleta(), PLANO_B3, self._intencao(),
            executor_boleta=executor, rr_minimo=2.0)
        self.assertFalse(resultado["pronta"])
        self.assertTrue(resultado["motivos"])
        self.assertEqual(cenario.cliques, [])

    def test_ensaio_oco_rr1_bloqueia_nomeando(self):
        cenario, executor = self._cenario_real()
        resultado = pe.ensaio_boleta_preparada(
            cfg_boleta(gain=100, loss=100), PLANO_B3, self._intencao(),
            executor_boleta=executor, rr_minimo=2.0)
        self.assertFalse(resultado["pronta"])
        self.assertTrue(any("R:R efetivo da OCO" in m
                            for m in resultado["motivos"]),
                        resultado["motivos"])
        self.assertEqual(cenario.cliques, [])


class TestEspelhoOcoJosevan(unittest.TestCase):
    """28/12 18h09: Josevan ajustou a prova smc 100 para gain 200 /
    loss 100 / offset 30 e o espelho na config tem de acompanhar."""

    def test_espelho_josevan_gain200_loss100(self):
        padrao = pe.config_padrao_profit()
        self.assertEqual(padrao["boleta_estrategia"], "prova smc 100")
        self.assertEqual(padrao["boleta_gain_ticks"], 200)
        self.assertEqual(padrao["boleta_loss_ticks"], 100)
        self.assertEqual(padrao["boleta_stop_offset_ticks"], 30)
        cfg = cfg_boleta(gain=200, loss=100)
        cfg["profit_envio"]["boleta_stop_offset_ticks"] = 30
        geo = pe.geometria_efetiva_boleta(
            cfg, "BUY", 169500, 169250, 170000, "WING27")
        self.assertEqual(geo["rr_efetivo"], 2.0)
        self.assertEqual(geo["stop"], 169000)   # loss 100 ticks
        self.assertEqual(geo["alvo"], 170500)   # gain 200 ticks
        intencao = pe.IntencaoOrdemProfit(
            conta_id="conta_b3_profit", ativo="WING27", lado="compra",
            quantidade=3, entry=169500, stop=geo["stop"],
            alvo=geo["alvo"], ambiente="real")
        erros = pe.validar_intencao(cfg, intencao, rr_minimo=2.0)
        self.assertEqual(erros, [])

    def test_dimensiona_3_contratos_risco_300_dentro_de_400(self):
        # Plano B3 dele: margem R$10.000, risco 4% = R$400, teto 3.
        # Loss 100 ticks = 500 pontos x R$0,20 = R$100 por contrato.
        from harness import carregar
        ns = carregar(
            ["VALOR_POR_PONTO", "VALOR_POR_PONTO_PADRAO", "TICK_MINIMO",
             "MIN_TICKS_STOP_PADRAO", "valor_por_ponto_do_ativo",
             "tick_do_ativo", "calcular_contratos"])
        r = ns["calcular_contratos"](
            169500, 169000, "WING27", PLANO_B3["margem"],
            PLANO_B3["risco_pct"], PLANO_B3["drawdown_maximo"],
            max_contratos=PLANO_B3["max_contratos"], min_ticks_stop=50)
        self.assertEqual(r["contratos"], 3, r)
        self.assertEqual(r["risco_por_contrato"], 100.0, r)
        self.assertEqual(r["risco_real_usd"], 300.0, r)
        self.assertLessEqual(r["risco_real_usd"], 400.0, r)


if __name__ == "__main__":
    unittest.main()
