# -*- coding: utf-8 -*-
"""Camadas institucionais: gate automático, evidência e reconciliação."""

import datetime
import unittest

from harness import carregar, fonte_do_arquivo, funcao_inteira

CFG = {"hora_inicio": "19:00", "hora_fim": "17:59"}
AGORA = datetime.datetime(2026, 12, 8, 10, 0)


def _ns():
    return carregar(
        ["data_do_pregao", "_hora_do_registro", "_fechadas_no_pregao",
         "operacoes_comprometidas_hoje", "gate_automatico_envio",
         "mae_mfe_amostral", "scorecard_operacoes", "resumo_bloqueios",
         "comparar_champion_challenger", "reconciliar_execucoes_extrato",
         "_resumo_grupo_operacoes", "_ids_plataforma_consumidos",
         "snapshot_parametros_plano", "ambiente_da_decisao"],
        stubs={"carregar_config": lambda: dict(CFG),
               "PADRAO_CONFIG_APP": CFG})


class TestGateAutomatico(unittest.TestCase):
    def test_fechadas_do_pregao_mapeia_atravessando_meia_noite_e_ordena(self):
        ns = _ns()
        posicoes = [
            {"id": 2, "conta_id": "a", "status": "FECHADA", "pnl_final": -10,
             "data_fechamento": "08/12/2026 09:00"},
            {"id": 1, "conta_id": "a", "status": "FECHADA", "pnl_final": 20,
             "data_fechamento": "07/12/2026 20:00"},
            {"id": 3, "conta_id": "a", "status": "FECHADA", "pnl_final": -5,
             "data_fechamento": "07/12/2026 10:00"},
        ]
        fechadas = ns["_fechadas_no_pregao"](
            posicoes, conta_id="a", cfg=CFG, agora=AGORA)
        self.assertEqual([p["id"] for p in fechadas], [1, 2])

    def test_operacoes_comprometidas_conta_pendentes_e_abertas(self):
        ns = _ns()
        posicoes = [
            {"conta_id": "a", "status": "FECHADA", "pnl_final": 1,
             "data_fechamento": "08/12/2026 09:00"},
            {"conta_id": "a", "status": "PENDENTE"},
            {"conta_id": "a", "status": "ABERTA"},
            {"conta_id": "b", "status": "ABERTA"},
        ]
        self.assertEqual(ns["operacoes_comprometidas_hoje"](
            posicoes, conta_id="a", cfg=CFG, agora=AGORA), 3)

    def test_gate_bloqueia_teto_comprometido_fail_closed_e_risco(self):
        ns = _ns()
        plano = {"max_operacoes_dia": 2, "drawdown_maximo": 2000}
        posicoes = [{"conta_id": "a", "status": "PENDENTE"},
                    {"conta_id": "a", "status": "ABERTA"}]
        pode, motivo = ns["gate_automatico_envio"](
            plano, posicoes, 1, conta_id="a", cfg=CFG, agora=AGORA)
        self.assertFalse(pode)
        self.assertIn("comprometido", motivo)
        pode, _ = ns["gate_automatico_envio"](
            plano, [], 1, posicoes_legiveis=False)
        self.assertFalse(pode)
        pode, _ = ns["gate_automatico_envio"](
            plano, [], 1, risco_proposto_usd=300,
            drawdown_restante=200)
        self.assertFalse(pode)
        pode, _ = ns["gate_automatico_envio"](plano, [], 0)
        self.assertFalse(pode)
        pode, _ = ns["gate_automatico_envio"](
            plano, [], 1, risco_proposto_usd=100,
            drawdown_restante=200)
        self.assertTrue(pode)

    def test_kill_switch_e_tetos_brutos_so_se_configurados(self):
        ns = _ns()
        plano = {"max_operacoes_dia": 60, "drawdown_maximo": 2000,
                 "kill_switch_automatico": True}
        pode, _ = ns["gate_automatico_envio"](plano, [], 2, drawdown_restante=1000)
        self.assertFalse(pode)
        plano = {"max_operacoes_dia": 60, "drawdown_maximo": 2000,
                 "max_contratos_expostos": 3}
        vivas = [{"status": "ABERTA", "contratos": 2}]
        pode, _ = ns["gate_automatico_envio"](plano, vivas, 2, drawdown_restante=1000)
        self.assertFalse(pode)
        plano.pop("max_contratos_expostos")
        pode, _ = ns["gate_automatico_envio"](plano, vivas, 2, drawdown_restante=1000)
        self.assertTrue(pode)

    def test_acatar_sozinha_revalida_e_registra_bloqueio(self):
        fonte = fonte_do_arquivo()
        corpo = funcao_inteira(fonte, "_acatar_sozinha")
        self.assertIn("_validar_gate_automatico(", corpo)
        self.assertIn("gate_automatico_bloqueio", corpo)
        self.assertIn('origem_decisao="automatico"', corpo)
        gate = funcao_inteira(fonte, "_validar_gate_automatico_estacao")
        for regra in ("freio_de_sugestoes(plano_gate)", "gate_automatico_envio(", "fail_closed=True"):
            self.assertIn(regra, gate)


class TestEvidenciaGovernanca(unittest.TestCase):
    def test_snapshot_e_ambiente(self):
        ns = _ns()
        snap = ns["snapshot_parametros_plano"](
            {"drawdown_maximo": 2000, "segredo": "nao-entra"})
        self.assertEqual(snap, {"drawdown_maximo": 2000})
        self.assertEqual(ns["ambiente_da_decisao"](replay=True), "replay")
        self.assertEqual(ns["ambiente_da_decisao"](dry_run=True), "dry_run")
        self.assertEqual(ns["ambiente_da_decisao"](), "live")

    def test_mae_mfe_amostral_sem_sobreposicao_nao_inventa(self):
        ns = _ns()
        pos = {"direcao": "BUY", "entry": 100, "stop": 90}
        self.assertIsNone(ns["mae_mfe_amostral"](pos, []))
        r = ns["mae_mfe_amostral"](pos, [95, 112, 101])
        self.assertEqual(r["mae_r"], 0.5)
        self.assertEqual(r["mfe_r"], 1.2)
        self.assertTrue(r["amostral"])

    def test_scorecard_calibracao_e_amostra_insuficiente(self):
        ns = _ns()
        posicoes = [
            {"status": "FECHADA", "pnl_final": 100, "probabilidade": 72,
             "setup": "OB", "origem_decisao": "automatico",
             "data_fechamento": "08/12/2026 10:00"},
            {"status": "FECHADA", "pnl_final": -50, "probabilidade": 74,
             "setup": "OB", "origem_decisao": "manual_acatado",
             "data_fechamento": "08/12/2026 11:00"},
        ]
        card = ns["scorecard_operacoes"](posicoes, minimo=20)
        self.assertFalse(card["amostra_suficiente"])
        self.assertEqual(card["por_setup"]["OB"]["n"], 2)
        self.assertEqual(
            card["calibracao_probabilidade"]["70-79"]["probabilidade_media"],
            73.0)

    def test_resumo_bloqueios_e_champion_challenger(self):
        ns = _ns()
        self.assertEqual(ns["resumo_bloqueios"]([
            {"tipo": "gate_automatico_bloqueio"},
            {"tipo": "ordem_recusada_pela_plataforma"},
            {"tipo": "preco_ciclo"}]),
            {"gate_automatico_bloqueio": 1,
             "ordem_recusada_pela_plataforma": 1})
        comp = ns["comparar_champion_challenger"]([
            {"variante": "champion", "pnl_final": 10},
            {"variante": "challenger", "pnl_final": -5}])
        self.assertEqual(comp["champion"]["pnl"], 10)
        self.assertFalse(comp["challenger"]["amostra_suficiente"])

    def test_sinal_persiste_probabilidade_e_confluencias(self):
        fonte = fonte_do_arquivo()
        corpo = funcao_inteira(fonte, "registrar_novo_sinal_log")
        self.assertIn('"probabilidade": probabilidade', corpo)
        self.assertIn('"confluencias": list(confluencias or [])', corpo)
        self.assertIn('"snapshot_parametros": snapshot_parametros', corpo)


class TestReconciliacaoExtrato(unittest.TestCase):
    def _pos(self, **kw):
        base = {"id": 1, "origem": "ROBO", "status": "CANCELADA",
                "direcao": "BUY", "ativo": "MESZ6", "contratos": 2,
                "entry": 100.0, "stop": 90.0, "vpp": 5.0,
                "enviada_plataforma": True, "execucao_incerta": True,
                "pnl_final": 0.0}
        base.update(kw)
        return base

    def _ordem(self, oid, lado, preco, estado="executada", exec_=2, total=2):
        return {"id": oid, "lado": lado, "preco": preco, "estado": estado,
                "ativo": "MESZ6", "executados": exec_, "total": total}

    def test_fecha_e_consume_ids_uma_vez(self):
        ns = _ns()
        lista, resumo = ns["reconciliar_execucoes_extrato"](
            [self._pos(id=1), self._pos(id=2)],
            [self._ordem("#1", "BUY", 101.0),
             self._ordem("#2", "SELL", 111.0)])
        self.assertEqual(resumo["fechadas"], 1)
        self.assertEqual(lista[0]["status"], "FECHADA")
        self.assertEqual(lista[0]["pnl_final"], 100.0)
        self.assertFalse(lista[0]["execucao_incerta"])
        self.assertIsNone(lista[1]["pnl_final"])

    def test_parcial_nao_vira_posicao_cheia(self):
        ns = _ns()
        lista, resumo = ns["reconciliar_execucoes_extrato"](
            [self._pos()], [self._ordem("#1", "BUY", 100.0, exec_=1)])
        self.assertEqual(resumo["parciais"], 1)
        self.assertTrue(lista[0]["execucao_parcial"])
        self.assertIsNone(lista[0]["pnl_final"])

    def test_cancelada_no_extrato_resolve_incerteza(self):
        ns = _ns()
        lista, resumo = ns["reconciliar_execucoes_extrato"](
            [self._pos()],
            [self._ordem("#1", "BUY", 100.0, estado="cancelada", exec_=0)])
        self.assertEqual(resumo["nao_executadas"], 1)
        self.assertEqual(lista[0]["status"], "CANCELADA_NAO_EXECUTOU")
        self.assertFalse(lista[0]["execucao_incerta"])

    def test_sem_evidencia_incerta_fica_sem_pnl_zero(self):
        ns = _ns()
        lista, resumo = ns["reconciliar_execucoes_extrato"]([self._pos()], [])
        self.assertEqual(resumo["incertas_sem_pnl"], 1)
        self.assertIsNone(lista[0]["pnl_final"])
        self.assertTrue(lista[0]["desfecho_incerto"])

    def test_eventos_honestos_tentativa_antes_resultado(self):
        fonte = fonte_do_arquivo()
        corpo = funcao_inteira(fonte, "_tv_enviar_bracket")
        self.assertIn("ordem_tentativa_envio", corpo)
        self.assertIn("ordem_resultado_envio", corpo)
        self.assertLess(corpo.index("ordem_tentativa_envio"),
                        corpo.index('"ordem_enviada"'))
        # confirmação por perna: parcial e runner registram o próprio ok
        self.assertIn('if res_perna.get("ok") and not dry:', corpo)


if __name__ == "__main__":
    unittest.main()
