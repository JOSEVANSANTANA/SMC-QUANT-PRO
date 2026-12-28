import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import estacoes
import profit_envio


CFG = {
    "hora_inicio": "19:55", "hora_fim": "17:00",
    "conta_ativa": "apex1",
    "contas": [{"id": "apex1", "nome": "legacy 25k",
                "plano_trading": {"margem": 25000, "risco_pct": 1}}],
    "janelas_monitoradas": ["Configurações",
                            "Tradovate - MEU OPERADOR 5M - Google Chrome"],
}
MANHA = datetime.datetime(2026, 12, 28, 10, 0)
NOITE = datetime.datetime(2026, 12, 28, 20, 0)


class TestEstacoes(unittest.TestCase):
    def test_migracao_preserva_e_cria_b3_inativa(self):
        cfg = estacoes.migrar_config(CFG)
        apex = next(c for c in cfg["contas"] if c["id"] == "apex1")
        self.assertEqual(apex["plataforma"], "tradovate")
        self.assertEqual(apex["moeda"], "USD")
        self.assertEqual(apex["plano_trading"]["margem"], 25000)
        b3 = next(c for c in cfg["contas"] if c["id"] == "conta_b3_profit")
        self.assertEqual(b3["moeda"], "BRL")
        self.assertEqual(b3["plano_trading"]["margem"], 0)
        profit = next(e for e in cfg["estacoes"]
                      if e["plataforma"] == "profit")
        self.assertFalse(profit["ativa"])
        self.assertEqual(profit["execucao"], "automatica_profitdll")
        self.assertFalse(cfg["profit_envio"]["habilitado"])
        self.assertFalse(cfg["envio_plataformas"]["profit"]["envio_automatico"])
        # idempotente
        self.assertEqual(estacoes.migrar_config(cfg), cfg)

    def test_rota_boleta_muda_execucao_da_estacao_profit(self):
        # 28/12/2026: rota boleta configurada e calibrada, mas a estacao
        # seguia automatica_profitdll no ciclo. O rotulo segue a rota.
        cfg = dict(CFG)
        cfg["profit_envio"] = {"rota": "boleta", "ambiente": "real"}
        cfg = estacoes.migrar_config(cfg)
        profit = next(e for e in cfg["estacoes"]
                      if e["plataforma"] == "profit")
        self.assertEqual(profit["execucao"], "automatica_boleta")
        for e in cfg["estacoes"]:
            if e["plataforma"] == "profit":
                e["ativa"] = True
        ctx = estacoes.contexto_da_estacao(
            cfg, "ProfitPro - 5.0.4.51 - Registrado", agora=MANHA)
        self.assertEqual(ctx.execucao, "automatica_boleta")
        self.assertFalse(ctx.somente_analise)
        self.assertEqual(estacoes.migrar_config(cfg), cfg)

    def test_vinculo_outra_plataforma_recusado(self):
        cfg = estacoes.migrar_config(CFG)
        novo, ok, motivo = estacoes.trocar_conta_estacao(
            cfg, "est_profit_win", "apex1")
        self.assertFalse(ok)
        self.assertIn("recusado", motivo)

    def test_troca_com_pendencia_bloqueada(self):
        cfg = estacoes.migrar_config(CFG)
        _, ok, _ = estacoes.trocar_conta_estacao(
            cfg, "est_profit_win", "conta_b3_profit", pendencias=1)
        self.assertFalse(ok)

    def test_contexto_profit_sessao_e_carimbo(self):
        cfg = estacoes.migrar_config(CFG)
        for e in cfg["estacoes"]:
            if e["plataforma"] == "profit":
                e["ativa"] = True
        ctx = estacoes.contexto_da_estacao(
            cfg, "ProfitPro - 5.0.4.51 - Registrado", agora=MANHA)
        self.assertEqual(ctx.conta_id, "conta_b3_profit")
        self.assertEqual(ctx.moeda, "BRL")
        self.assertTrue(ctx.em_sessao)
        self.assertFalse(ctx.somente_analise)  # capacidade ProfitDLL; botao desligado bloqueia o envio
        reg = estacoes.carimbar({"ativo": "WING27"}, ctx)
        self.assertEqual(reg["conta_id"], "conta_b3_profit")
        self.assertIn("conta_b3_profit", reg["chave_aprendizado"])
        ctx_noite = estacoes.contexto_da_estacao(
            cfg, "ProfitPro - Registrado", agora=NOITE)
        self.assertFalse(ctx_noite.em_sessao)

    def test_moeda_divergente_recusa(self):
        cfg = estacoes.migrar_config(CFG)
        ctx = estacoes.contexto_da_estacao(
            cfg, "Tradovate - MEU OPERADOR 5M - Google Chrome", agora=NOITE)
        ok, motivo = estacoes.pode_dimensionar(
            ctx, "WING27", texto_tela="conta 0030")
        self.assertFalse(ok)
        self.assertIn("moeda divergente", motivo)

    def test_b3_sem_configurar_nao_dimensiona(self):
        cfg = estacoes.migrar_config(CFG)
        for e in cfg["estacoes"]:
            if e["plataforma"] == "profit":
                e["ativa"] = True
        ctx = estacoes.contexto_da_estacao(
            cfg, "ProfitPro - Registrado", agora=MANHA)
        ok, motivo = estacoes.pode_dimensionar(
            ctx, "WING27", texto_tela="Simulador")
        self.assertFalse(ok)
        self.assertIn("sem configurar", motivo)

    def test_identidade_divergente_vira_estudo(self):
        cfg = estacoes.migrar_config(CFG)
        for c in cfg["contas"]:
            if c["id"] == "conta_b3_profit":
                c["plano_trading"].update({
                    "margem": 5000, "risco_pct": 1,
                    "drawdown_maximo": 500, "max_contratos_b3": 2})
        for e in cfg["estacoes"]:
            if e["plataforma"] == "profit":
                e["ativa"] = True
        ctx = estacoes.contexto_da_estacao(
            cfg, "ProfitPro - Registrado", agora=MANHA)
        ok, motivo = estacoes.pode_dimensionar(
            ctx, "WING27", texto_tela="XP conta real")
        self.assertFalse(ok)
        self.assertIn("identidade divergente", motivo)
        ok2, _ = estacoes.pode_dimensionar(
            ctx, "WING27", texto_tela="Simulador selecionado")
        self.assertTrue(ok2)

    def test_envio_profit_desligado_por_padrao(self):
        cfg = estacoes.migrar_config(CFG)
        ok, fechados = profit_envio.pode_enviar_profit(cfg, {})
        self.assertFalse(ok)
        self.assertTrue(fechados)
        intencao = profit_envio.IntencaoOrdemProfit(
            conta_id="conta_b3_profit", ativo="WING27", lado="compra",
            quantidade=1, entry=168650, stop=168550, alvo=168850)
        with self.assertRaises(profit_envio.EnvioProfitDesligado):
            profit_envio.enviar_ordem_profit(cfg, {}, intencao)
        self.assertIsNone(profit_envio.bracket_apos_execucao(intencao))
        profit_envio.aplicar_callback(intencao, "executada", executado=1)
        bracket = profit_envio.bracket_apos_execucao(intencao)
        self.assertEqual(bracket["alvo"]["quantidade"], 1)
        self.assertEqual(bracket["stop"]["tipo"], "stop_limit")

    def test_print_1526_editor_b3_nao_carimba_tradovate(self):
        # Regressao print 28/12 15:26: B3 selecionada no Plano, sugestao
        # SELL MESH7 da janela Tradovate saiu carimbada B3 e foi recusada
        # por moeda divergente. Editor nao manda no ciclo.
        cfg = dict(CFG)
        cfg["conta_ativa"] = "conta_b3_profit"
        cfg["conta_editor_plano"] = "conta_b3_profit"
        cfg["janelas_monitoradas"] = [
            "Tradovate - MEU OPERADOR 5M - Google Chrome",
            "ProfitPro - 5.0.4.51 - Registrado"]
        cfg = estacoes.migrar_config(cfg)
        for e in cfg["estacoes"]:
            e["ativa"] = True
        self.assertEqual(cfg["conta_editor_plano"], "conta_b3_profit")
        ctx_tv = estacoes.contexto_da_estacao(
            cfg, "Tradovate - MEU OPERADOR 5M - Google Chrome", agora=NOITE)
        self.assertEqual(ctx_tv.conta_id, "apex1")
        self.assertEqual(ctx_tv.moeda, "USD")
        reg = estacoes.carimbar({"ativo": "MESH7", "direcao": "SELL"}, ctx_tv)
        self.assertEqual(reg["conta_id"], "apex1")
        ok, motivo = estacoes.pode_dimensionar(
            ctx_tv, "MESH7", exigir_identidade=False)
        self.assertTrue(ok, motivo)
        ctx_pf = estacoes.contexto_da_estacao(
            cfg, "ProfitPro - 5.0.4.51 - Registrado", agora=MANHA)
        self.assertEqual(ctx_pf.conta_id, "conta_b3_profit")
        self.assertEqual(ctx_pf.moeda, "BRL")
        # acatar fora do ciclo: contexto vem do carimbo da sugestao
        ctx_acatar = estacoes.contexto_por_ids(
            cfg, estacao_id=reg["estacao_id"], conta_id=reg["conta_id"],
            agora=NOITE)
        self.assertEqual(ctx_acatar.conta_id, "apex1")
        ok2, motivo2 = estacoes.pode_dimensionar(
            ctx_acatar, "MESH7", exigir_identidade=False)
        self.assertTrue(ok2, motivo2)
        vinculos = {(v["plataforma"], v["conta_id"], v["moeda"])
                    for v in estacoes.vinculos_ativos(cfg)}
        self.assertEqual(vinculos, {("tradovate", "apex1", "USD"),
                                    ("profit", "conta_b3_profit", "BRL")})
        self.assertEqual(estacoes.migrar_config(cfg), cfg)

    def test_1705_profit_roda_tradovate_pula(self):
        # Regressao 28/12/2026 17h05: gate global 19:55-17:00 do MES
        # pulava o ciclo inteiro com a B3 aberta ate as 18h.
        cfg = dict(CFG)
        cfg["janelas_monitoradas"] = [
            "Tradovate - MEU OPERADOR 5M - Google Chrome",
            "ProfitPro - 5.0.4.51 - Registrado"]
        cfg = estacoes.migrar_config(cfg)
        for e in cfg["estacoes"]:
            e["ativa"] = True
        segunda_1705 = datetime.datetime(2026, 12, 28, 17, 5)
        self.assertEqual(segunda_1705.weekday(), 0)
        ctx_pf = estacoes.contexto_da_estacao(
            cfg, "ProfitPro - 5.0.4.51 - Registrado", agora=segunda_1705)
        self.assertTrue(ctx_pf.em_sessao, ctx_pf.rotulo_sessao())
        self.assertIn("09:00-18:00", ctx_pf.rotulo_sessao())
        ctx_tv = estacoes.contexto_da_estacao(
            cfg, "Tradovate - MEU OPERADOR 5M - Google Chrome",
            agora=segunda_1705)
        self.assertFalse(ctx_tv.em_sessao, ctx_tv.rotulo_sessao())
        rodam, puladas = estacoes.janelas_em_sessao(
            cfg, cfg["janelas_monitoradas"], agora=segunda_1705)
        self.assertEqual(rodam, ["ProfitPro - 5.0.4.51 - Registrado"])
        self.assertEqual([t for t, _ in puladas],
                         ["Tradovate - MEU OPERADOR 5M - Google Chrome"])
        self.assertIn("fora de sessao", puladas[0][1])
        # B3 nao roda fim de semana nem depois das 18h; Tradovate
        # segue a janela dela de madrugada.
        sabado = datetime.datetime(2027, 1, 2, 10, 0)
        self.assertEqual(sabado.weekday(), 5)
        self.assertFalse(estacoes.contexto_da_estacao(
            cfg, "ProfitPro - Registrado", agora=sabado).em_sessao)
        self.assertFalse(estacoes.contexto_da_estacao(
            cfg, "ProfitPro - Registrado",
            agora=datetime.datetime(2026, 12, 28, 18, 5)).em_sessao)
        self.assertTrue(estacoes.contexto_da_estacao(
            cfg, "Tradovate - MEU OPERADOR 5M - Google Chrome",
            agora=datetime.datetime(2026, 12, 29, 2, 0)).em_sessao)
        # envio/dimensionamento da Profit as 17h05 nao morre por sessao
        for c in cfg["contas"]:
            if c["id"] == "conta_b3_profit":
                c["plano_trading"].update({
                    "margem": 10000, "risco_pct": 4,
                    "drawdown_maximo": 1000, "max_contratos": 3})
        ctx_pf2 = estacoes.contexto_da_estacao(
            cfg, "ProfitPro - Registrado", agora=segunda_1705)
        ok, motivo = estacoes.pode_dimensionar(
            ctx_pf2, "WING27", exigir_identidade=False)
        self.assertTrue(ok, motivo)
        self.assertEqual(estacoes.migrar_config(cfg), cfg)


if __name__ == "__main__":
    unittest.main()
