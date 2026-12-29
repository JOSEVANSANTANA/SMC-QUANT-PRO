"""N janelas, N ativos, N contas sem conflito (28/12/2026 22h32).

Montagem do Josevan: janela Tradovate MES na legacy teto 3 e segunda
janela Tradovate MNQ na conta copia teto 4, editor na copia, mesmo
final de plataforma 000030 nas duas. Antes: segunda janela sem
estacao, sizing pelo editor, diario/trava em contas diferentes, MNQ
com ATR/regua do MES, multicontas false.
"""
import datetime
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import atr_persistencia
import estacoes

NOITE = datetime.datetime(2026, 12, 28, 22, 40)


def cfg_base(final_copia="000030"):
    return {
        "hora_inicio": "19:55", "hora_fim": "19:00",
        "conta_editor_plano": "copia",
        "contas": [
            {"id": "legacy", "nome": "legacy 25k aprovada",
             "plataforma": "tradovate", "moeda": "USD",
             "plano_trading": {"margem": 25000, "risco_pct": 1,
                               "max_contratos": 3,
                               "conta_plataforma_final": "000030"}},
            {"id": "copia", "nome": "legacy 50 k aprovada (Cópia)",
             "plataforma": "tradovate", "moeda": "USD",
             "plano_trading": {"margem": 25000, "risco_pct": 1,
                               "max_contratos": 4,
                               "conta_plataforma_final": final_copia}},
            {"id": "conta_b3_profit", "nome": "B3 Profit",
             "plataforma": "profit", "moeda": "BRL",
             "plano_trading": {"margem": 10000, "risco_pct": 4,
                               "max_contratos": 3,
                               "drawdown_maximo": 1000}},
        ],
        "janelas_monitoradas": [
            "Tradovate - MEU OPERADOR 5M - Google Chrome",
            "Tradovate - tradovate - Google Chrome",
            "ProfitPro - Registrado",
        ],
        "estacoes": [
            {"id": "est_mes", "titulo_janela":
             "Tradovate - MEU OPERADOR 5M - Google Chrome",
             "plataforma": "tradovate", "conta_id": "legacy",
             "ativa": True, "ativo_esperado": "MESH7",
             "execucao": "automatica_cdp"},
            {"id": "est_profit_win", "titulo_janela": "ProfitPro - Registrado",
             "plataforma": "profit", "conta_id": "conta_b3_profit",
             "ativa": True, "ativo_esperado": "WING27",
             "execucao": "automatica_boleta"},
        ],
        "tradovate": {"multicontas_simultaneas": False},
    }


class TestNJanelas(unittest.TestCase):
    def test_segunda_janela_ganha_estacao_e_vinculo(self):
        cfg = estacoes.migrar_config(cfg_base())
        tv = [e for e in cfg["estacoes"] if e["plataforma"] == "tradovate"]
        self.assertEqual(len(tv), 2)
        nova = next(e for e in tv if e["id"] != "est_mes")
        self.assertEqual(nova["conta_id"], "copia")
        self.assertTrue(nova["ativa"])
        self.assertTrue(cfg["tradovate"]["multicontas_simultaneas"])
        self.assertEqual(estacoes.migrar_config(cfg), cfg)

    def test_sizing_pela_conta_da_estacao_nao_editor(self):
        cfg = estacoes.migrar_config(cfg_base(final_copia="000777"))
        for e in cfg["estacoes"]:
            if e["conta_id"] == "copia":
                e["ativo_esperado"] = "MNQH7"
        ctx_mes = estacoes.contexto_da_estacao(
            cfg, "Tradovate - MEU OPERADOR 5M - Google Chrome", agora=NOITE)
        ctx_mnq = estacoes.contexto_da_estacao(
            cfg, "Tradovate - tradovate - Google Chrome", agora=NOITE)
        # Editor e a copia (teto 4); MES dimensiona pelo teto 3 dele.
        self.assertEqual(ctx_mes.conta_id, "legacy")
        self.assertEqual(ctx_mes.plano["max_contratos"], 3)
        self.assertEqual(ctx_mnq.conta_id, "copia")
        self.assertEqual(ctx_mnq.plano["max_contratos"], 4)
        ok, motivo = estacoes.pode_dimensionar(
            ctx_mes, "MESH7", exigir_identidade=False)
        self.assertTrue(ok, motivo)
        ok, motivo = estacoes.pode_dimensionar(
            ctx_mnq, "MNQH7", exigir_identidade=False)
        self.assertTrue(ok, motivo)
        # Ativo do vizinho nao dimensiona nesta janela.
        ok, motivo = estacoes.pode_dimensionar(
            ctx_mnq, "MESH7", exigir_identidade=False)
        self.assertFalse(ok)
        self.assertIn("ativo divergente", motivo)

    def test_final_duplicado_bloqueia_executavel(self):
        cfg = estacoes.migrar_config(cfg_base())
        for e in cfg["estacoes"]:
            if e["conta_id"] == "copia":
                e["ativo_esperado"] = "MNQH7"
        for titulo, ativo in (
                ("Tradovate - MEU OPERADOR 5M - Google Chrome", "MESH7"),
                ("Tradovate - tradovate - Google Chrome", "MNQH7")):
            ctx = estacoes.contexto_da_estacao(cfg, titulo, agora=NOITE)
            self.assertTrue(ctx.conflito_identidade)
            self.assertTrue(ctx.somente_analise)
            ok, motivo = estacoes.pode_dimensionar(
                ctx, ativo, exigir_identidade=False)
            self.assertFalse(ok)
            self.assertIn("000030", motivo)

    def test_atr_mnq_nao_e_atr_mes(self):
        agora = time.time()
        pontos = []
        for i in range(8):
            pontos.append({
                "ts": agora - 1200 + i * 150, "preco_atual": 26000 + i * 4,
                "plataforma": "tradovate", "contrato": "MNQH7",
                "estacao_id": "est_mnq", "timeframe_segundos": 300})
            pontos.append({
                "ts": agora - 1200 + i * 150, "preco_atual": 7470 + i,
                "plataforma": "tradovate", "contrato": "MESH7",
                "estacao_id": "est_mes", "timeframe_segundos": 300})
        atr_mnq = atr_persistencia.atr_estacao(
            pontos, "MNQH7", 300, agora=agora, plataforma="tradovate")
        atr_mes = atr_persistencia.atr_estacao(
            pontos, "MESH7", 300, agora=agora, plataforma="tradovate")
        self.assertIsNotNone(atr_mnq)
        self.assertIsNotNone(atr_mes)
        self.assertGreater(atr_mnq["atr"], atr_mes["atr"] * 2)
        self.assertIn("MNQH7", atr_mnq["fonte"])

    def test_duas_janelas_profit_contas_distintas(self):
        cfg = cfg_base(final_copia="000777")
        cfg["contas"].append(
            {"id": "b3_2", "nome": "B3 segunda", "plataforma": "profit",
             "moeda": "BRL",
             "plano_trading": {"margem": 5000, "risco_pct": 2,
                               "max_contratos": 2,
                               "drawdown_maximo": 500}})
        cfg["janelas_monitoradas"].append("ProfitPro - WDO - Registrado")
        cfg = estacoes.migrar_config(cfg)
        pf = [e for e in cfg["estacoes"] if e["plataforma"] == "profit"]
        self.assertEqual(len(pf), 2)
        self.assertEqual({e["conta_id"] for e in pf},
                         {"conta_b3_profit", "b3_2"})


if __name__ == "__main__":
    unittest.main()
