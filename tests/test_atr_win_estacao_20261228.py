"""28/12/2026 17h40: BUY WING27 74% nao dimensionou sem ATR fresco.

A semente preco-ciclo misturava escalas da mesma cotacao (168.905 e
169605) e o balde inteiro era descartado como fita misturada. A
semente tambem era filtrada so pela raiz WIN, sem plataforma, sem
contrato completo e sem timeframe.

Correcao: ATR do WIN so de leituras carimbadas da estacao Profit do
contrato atual (WING27), separadas por contrato+timeframe, escala
pt-BR normalizada, validade fresca e fallback deterministico de
amplitude recente das leituras da estacao quando falta ATR14.
Sem base suficiente, None: numero sem base nao se inventa.
"""

import time
import unittest

from harness import carregar, fonte_do_arquivo

import atr_persistencia as ap
from pacote_correcao import atr_do_gatilho, multiplo_atr_ok

PLANO_B3 = {"margem": 10000.0, "risco_pct": 4.0, "drawdown_maximo": 1000.0,
            "max_contratos": 3, "min_ticks_stop": 8}
AGORA = 1798495200.0  # alinhado a fronteira de 300s


def _leitura(ts, preco, contrato="WING27", plataforma="profit"):
    return {"ts": ts, "simbolo": "WING7", "preco_atual": preco,
            "plataforma": plataforma, "contrato": contrato,
            "estacao_id": "est_profit_win", "timeframe_segundos": 300}


def _leituras_recentes():
    # 1 leitura/min nos ultimos 14 min, escalas misturadas de proposito:
    # 169.52 e 169520 pontos, a mesma cotacao da tela pt-BR.
    precos = [169410, 169460, 169435, 169500, 169515, 169.52, 169540,
              169500, 169490, 169510, 169515, 169495, 169520, 169465]
    return [_leitura(AGORA - (len(precos) - i) * 60, p)
            for i, p in enumerate(precos)]


def _ns():
    return carregar(
        ["VALOR_POR_PONTO", "VALOR_POR_PONTO_PADRAO", "TICK_MINIMO",
         "MIN_TICKS_STOP_PADRAO", "valor_por_ponto_do_ativo", "tick_do_ativo",
         "calcular_contratos", "dimensionar_pelo_plano",
         "drawdown_restante_hoje", "risco_comprometido_nas_posicoes",
         "texto_do_risco_comprometido", "FAIXA_TICKS_STOP",
         "faixa_de_stop_do_ativo", "faixa_de_stop_efetiva",
         "avaliar_tamanho_do_stop", "ajustar_stop_ao_piso_da_faixa",
         "raiz_do_contrato", "chave_atr_do_ativo"],
        stubs={"plano_da_conta_ativa": lambda: dict(PLANO_B3),
               "operacoes_fechadas_hoje": lambda **_: [],
               "posicoes_do_ciclo": lambda: [],
               "carregar_posicoes": lambda: [],
               "_e_da_conta_ativa": lambda p: True,
               "contexto_ciclo_atual": lambda: None, "_estacoes": None})


class TestAtrWinEstacao(unittest.TestCase):

    def test_escala_ptbr_normalizada(self):
        self.assertEqual(ap.normalizar_preco_leitura("WING27", 168.905),
                         168905.0)
        self.assertEqual(ap.normalizar_preco_leitura("WING27", 169.52),
                         169520.0)
        self.assertEqual(ap.normalizar_preco_leitura("WING27", 169605),
                         169605.0)
        self.assertIsNone(ap.normalizar_preco_leitura("WING27", 1695))
        self.assertEqual(ap.normalizar_preco_leitura("MESH7", 7479.75),
                         7479.75)

    def test_so_leituras_da_estacao_do_contrato_atual(self):
        pontos = _leituras_recentes() + [
            _leitura(AGORA - 60, 170000, contrato="WING28"),
            _leitura(AGORA - 60, 7479.75, contrato="MESH7",
                     plataforma="tradovate"),
            # Legado sem carimbo: nao prova estacao nem contrato.
            {"ts": AGORA - 60, "simbolo": "WING7", "preco_atual": 169500},
            _leitura(AGORA - 60, 169500, plataforma="tradovate"),
        ]
        filtrados = ap.filtrar_pontos_estacao(pontos, "WING27", agora=AGORA)
        self.assertEqual(len(filtrados), 14)
        self.assertTrue(all(p["contrato"] == "WING27" for p in filtrados))
        self.assertTrue(all(p["preco"] > 100000 for p in filtrados))

    def test_fallback_amplitude_recente_com_fonte(self):
        reg = ap.atr_estacao(_leituras_recentes(), "WING27", 300,
                             agora=AGORA)
        self.assertIsNotNone(reg)
        self.assertTrue(reg["fallback"])
        # max-min das leituras em 900s: 169540-169410.
        self.assertEqual(reg["atr"], 130.0)
        self.assertIn("amplitude recente das leituras da estacao profit "
                      "WING27", reg["fonte"])
        self.assertEqual(reg["contrato"], "WING27")
        self.assertEqual(reg["timeframe_segundos"], 300)

    def test_sem_base_fresca_nao_inventa(self):
        velhas = [_leitura(AGORA - 3600 + i * 60, 169500 + i)
                  for i in range(10)]
        self.assertIsNone(ap.atr_estacao(velhas, "WING27", 300, agora=AGORA))
        poucas = [_leitura(AGORA - 120, 169500),
                  _leitura(AGORA - 60, 169520)]
        self.assertIsNone(ap.atr_estacao(poucas, "WING27", 300, agora=AGORA))
        outro = [_leitura(AGORA - (10 - i) * 60, 169500 + i * 10,
                          contrato="WING28") for i in range(10)]
        self.assertIsNone(ap.atr_estacao(outro, "WING27", 300, agora=AGORA))

    def test_atr14_quando_ha_candles_fechados_consecutivos(self):
        pontos = []
        base = AGORA - 16 * 300
        for candle in range(16):
            preco = 169000 + candle * 20
            for minuto in range(5):
                pontos.append(_leitura(
                    base + candle * 300 + minuto * 60,
                    preco + (50 if minuto == 2 else 0)))
        reg = ap.atr_estacao(pontos, "WING27", 300, agora=AGORA)
        self.assertIsNotNone(reg)
        self.assertFalse(reg["fallback"])
        self.assertIn("ATR14", reg["fonte"])
        self.assertGreater(reg["atr"], 0)

    def test_buy_wing27_dimensiona_com_atr_das_leituras(self):
        ns = _ns()
        reg = ap.atr_estacao(_leituras_recentes(), "WING27", 300,
                             agora=AGORA)
        chave = ns["chave_atr_do_ativo"]("WING7", "WING27")
        self.assertEqual(chave, "WING27")
        balde = {(chave, 300): dict(reg, ts=AGORA)}
        atr = atr_do_gatilho(balde, chave, 300, agora=AGORA)
        self.assertEqual(atr, 130.0)
        # Outro timeframe ou outro contrato nao servem.
        self.assertIsNone(atr_do_gatilho(balde, chave, 900, agora=AGORA))
        self.assertIsNone(atr_do_gatilho(balde, "WING28", 300, agora=AGORA))
        # BUY 17h40: entrada 169500, stop curto afastado ao piso 50.
        res = ns["ajustar_stop_ao_piso_da_faixa"](
            "BUY", 169500.0, 169310.0, "WING27", plano=dict(PLANO_B3))
        self.assertEqual(res["stop"], 169250.0)
        ok_mult, mult = multiplo_atr_ok(50, atr, 5.0)
        self.assertTrue(ok_mult, mult)
        dim = ns["dimensionar_pelo_plano"](
            169500.0, res["stop"], "WING27", dict(PLANO_B3), atr_pts=atr)
        self.assertGreaterEqual(dim["contratos"], 1)
        self.assertLessEqual(dim["contratos"], 3)
        self.assertLessEqual(dim["risco_real_usd"], 400.0)

    def test_integracao_carimbo_e_fonte_no_log(self):
        fonte = fonte_do_arquivo()
        self.assertIn("_medir_atr_da_estacao", fonte)
        self.assertIn("contrato_estacao=", fonte)
        self.assertIn("plataforma=(_ctx_leitura.plataforma", fonte)
        self.assertIn("fonte: {reg['fonte']}", fonte)
        self.assertIn("mas no piso da faixa", fonte)


if __name__ == "__main__":
    unittest.main()
