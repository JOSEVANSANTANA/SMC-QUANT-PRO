"""Final de conta editavel/limpavel + desselecionar vinculo (28/12 22h56).

Print do Josevan: aviso de final 000030 duplicado nas duas estacoes
Tradovate era so texto, sem campo para corrigir nem opcao de
desselecionar. Agora: definir_final_conta grava onde o gate le e o
conflito some ao corrigir ou limpar; limpar_vinculo_estacao
desseleciona sem a migracao reamarrar sozinha.
"""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import estacoes
from tests.test_n_janelas_n_contas_20261228 import cfg_base

NOITE = datetime.datetime(2026, 12, 28, 22, 56)
MES = "Tradovate - MEU OPERADOR 5M - Google Chrome"
MNQ = "Tradovate - tradovate - Google Chrome"


def _conflitos(cfg):
    return [e for e in cfg["estacoes"] if e.get("conflito_identidade")]


class TestFinalContaEditavel(unittest.TestCase):
    def test_corrigir_final_some_conflito_e_gate_le(self):
        cfg = estacoes.migrar_config(cfg_base())
        self.assertEqual(len(_conflitos(cfg)), 2)
        novo, ok, motivo = estacoes.definir_final_conta(
            cfg, "copia", "000777")
        self.assertTrue(ok, motivo)
        self.assertEqual(_conflitos(novo), [])
        conta = next(c for c in novo["contas"] if c["id"] == "copia")
        # Gravado nos dois lugares que o gate le.
        self.assertEqual(conta["identidade_tela"]["final_conta"], "000777")
        self.assertEqual(
            conta["plano_trading"]["conta_plataforma_final"], "000777")
        self.assertEqual(estacoes.final_conta(conta), "000777")
        ctx = estacoes.contexto_da_estacao(novo, MNQ, agora=NOITE)
        self.assertEqual(ctx.conflito_identidade, "")
        self.assertFalse(ctx.somente_analise)
        ok_dim, motivo_dim = estacoes.pode_dimensionar(
            ctx, "MNQH7", exigir_identidade=False)
        self.assertTrue(ok_dim, motivo_dim)
        # Idempotente: migrar de novo nao ressuscita o conflito.
        self.assertEqual(_conflitos(estacoes.migrar_config(novo)), [])

    def test_limpar_final_some_conflito(self):
        cfg = estacoes.migrar_config(cfg_base())
        novo, ok, motivo = estacoes.definir_final_conta(cfg, "copia", "")
        self.assertTrue(ok, motivo)
        self.assertEqual(_conflitos(novo), [])
        conta = next(c for c in novo["contas"] if c["id"] == "copia")
        self.assertIsNone(conta["identidade_tela"]["final_conta"])
        self.assertIsNone(conta["plano_trading"]["conta_plataforma_final"])
        self.assertIsNone(estacoes.final_conta(conta))
        self.assertEqual(_conflitos(estacoes.migrar_config(novo)), [])

    def test_final_invalido_recusado_sem_gravar(self):
        cfg = estacoes.migrar_config(cfg_base())
        for texto in ("abc", "12", "000030x"):
            novo, ok, motivo = estacoes.definir_final_conta(
                cfg, "copia", texto)
            self.assertFalse(ok, texto)
            self.assertIn("recusado", motivo)
        novo, ok, _ = estacoes.definir_final_conta(cfg, "nada", "000777")
        self.assertFalse(ok)

    def test_desselecionar_vinculo_nao_remaarra(self):
        cfg = estacoes.migrar_config(cfg_base())
        est_mnq = next(e for e in cfg["estacoes"]
                       if e["titulo_janela"] == MNQ)
        novo, ok, motivo = estacoes.limpar_vinculo_estacao(
            cfg, est_mnq["id"])
        self.assertTrue(ok, motivo)
        est = next(e for e in novo["estacoes"]
                   if e["id"] == est_mnq["id"])
        self.assertIsNone(est["conta_id"])
        self.assertTrue(est["vinculo_limpo"])
        self.assertFalse(est["ativa"])
        self.assertIn("vinculo limpo", est["motivo_inativa"])
        # Conflito some (so uma estacao ativa com 000030) e a
        # migracao repetida NAO reamarra na primeira conta.
        self.assertEqual(_conflitos(novo), [])
        de_novo = estacoes.migrar_config(novo)
        est2 = next(e for e in de_novo["estacoes"]
                    if e["id"] == est_mnq["id"])
        self.assertIsNone(est2["conta_id"])
        self.assertFalse(est2["ativa"])
        ctx = estacoes.contexto_da_estacao(de_novo, MNQ, agora=NOITE)
        self.assertFalse(ctx.ativa)
        self.assertTrue(ctx.somente_analise)
        # Escolher conta de novo religa o vinculo e limpa a marca.
        religado, ok, motivo = estacoes.trocar_conta_estacao(
            de_novo, est_mnq["id"], "copia")
        self.assertTrue(ok, motivo)
        est3 = next(e for e in religado["estacoes"]
                    if e["id"] == est_mnq["id"])
        self.assertEqual(est3["conta_id"], "copia")
        self.assertNotIn("vinculo_limpo", est3)

    def test_limpar_vinculo_com_pendencia_bloqueia(self):
        cfg = estacoes.migrar_config(cfg_base())
        est_mes = next(e for e in cfg["estacoes"] if e["id"] == "est_mes")
        novo, ok, motivo = estacoes.limpar_vinculo_estacao(
            cfg, est_mes["id"], pendencias=1)
        self.assertFalse(ok)
        self.assertIn("bloqueado", motivo)


if __name__ == "__main__":
    unittest.main()
