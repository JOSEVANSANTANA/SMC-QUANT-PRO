"""Liga e desliga das parciais, pedido do Josevan em 24/12/2026.

Exemplo real dele: BUY entrada 7454.25, stop 7451, Objetivo 1 em
7460.75, Objetivo 2 em 7464.5, 10 contratos. Ligado realiza 5 no TP1
e deixa 5 correndo ao TP2. Desligado faz sem parciais, ordem única
com os 10 contratos no TP2, stop único e Auto Trail normalmente,
como o runner tem hoje, nunca stop puro silencioso.
"""

import os
import sys
import unittest

from harness import RAIZ, carregar, fonte_do_arquivo

sys.path.insert(0, RAIZ)
import tradovate_auto as tv  # noqa: E402


def _ns():
    return carregar(["plano_de_parciais", "avaliar_piso_de_qualidade"])


class TestExemploDoJosevan(unittest.TestCase):
    def setUp(self):
        self.plano = _ns()["plano_de_parciais"]

    def test_ligado_divide_5_e_5(self):
        p = self.plano("BUY", 7454.25, 7451.0, 7460.75, 7464.5, 10,
                       parciais=True)
        self.assertTrue(p["tem_parcial"])
        self.assertEqual((p["contratos_tp1"], p["contratos_runner"]), (5, 5))
        self.assertEqual(p["alvo_tp1"], 7460.75)
        self.assertEqual(p["alvo_runner"], 7464.5)
        self.assertAlmostEqual(p["rr_combinado"], 2.577, places=3)

    def test_padrao_continua_ligado(self):
        p = self.plano("BUY", 7454.25, 7451.0, 7460.75, 7464.5, 10)
        self.assertTrue(p["tem_parcial"])
        self.assertEqual((p["contratos_tp1"], p["contratos_runner"]), (5, 5))

    def test_desligado_ordem_unica_tudo_no_tp2(self):
        p = self.plano("BUY", 7454.25, 7451.0, 7460.75, 7464.5, 10,
                       parciais=False)
        self.assertFalse(p["tem_parcial"])
        self.assertFalse(p["parciais_ligadas"])
        self.assertEqual(p["contratos"], 10)
        self.assertEqual(p["contratos_tp1"], 0)
        self.assertEqual(p["alvo_unico"], 7464.5)
        self.assertEqual(p["alvo_unico_rotulo"], "TP2")
        self.assertAlmostEqual(p["rr_combinado"], p["rr_tp2"])
        self.assertAlmostEqual(p["rr_combinado"], 3.154, places=3)

    def test_desligado_sem_tp2_valido_vai_ao_tp1(self):
        p = self.plano("BUY", 7454.25, 7451.0, 7460.75, 0, 10,
                       parciais=False)
        self.assertFalse(p["tem_parcial"])
        self.assertEqual(p["alvo_unico"], 7460.75)
        self.assertEqual(p["alvo_unico_rotulo"], "TP1")

    def test_desligado_sell_tudo_no_tp2(self):
        p = self.plano("SELL", 7454.25, 7457.5, 7447.75, 7444.0, 10,
                       parciais=False)
        self.assertFalse(p["tem_parcial"])
        self.assertEqual(p["alvo_unico"], 7444.0)
        self.assertEqual(p["alvo_unico_rotulo"], "TP2")


class TestPisoNosDoisEstados(unittest.TestCase):
    def test_caso_16_12_ligado_reprova_desligado_aprova_no_tp2(self):
        f = _ns()["avaliar_piso_de_qualidade"]
        ligado = f("SELL", 6972.0, 6985.0, 6958.0, 6945.0, 2.0, 82, 65,
                   contratos=5, parciais=True)
        desligado = f("SELL", 6972.0, 6985.0, 6958.0, 6945.0, 2.0, 82, 65,
                      contratos=5, parciais=False)
        self.assertFalse(ligado["ok"])
        self.assertEqual(ligado["alvo_do_piso"], 3)
        self.assertTrue(desligado["ok"])
        self.assertEqual(desligado["alvo_do_piso"], 2)
        self.assertAlmostEqual(desligado["rr"], desligado["rr_tp2"])


class TestTrailDaOrdemUnica(unittest.TestCase):
    def test_plano_de_trail_monta_para_a_ordem_unica(self):
        # Stop do exemplo: 3.25 pontos = 13 ticks de 0.25.
        p = tv.plano_trailing_inteligente(
            13, rr=3.154, probabilidade=70, contratos=10,
            valor_do_tick=1.25, drawdown_restante=1500, ligado=True)
        self.assertIsNotNone(p)
        self.assertGreater(p["acionar"], 0)
        self.assertGreater(p["stop"], 0)

    def test_trail_desligado_nao_monta_plano(self):
        self.assertIsNone(tv.plano_trailing_inteligente(
            13, rr=3.154, contratos=10, ligado=False))


class TestBotaoPersistenciaEEnvioNoCodigo(unittest.TestCase):
    def test_botao_e_config_padrao_ligado(self):
        fonte = fonte_do_arquivo()
        self.assertIn(
            "Enviar em duas ordens (parcial no TP1 + runner no TP2)", fonte)
        self.assertIn(
            'tv_cfg.get("enviar_duas_ordens_parciais", True)', fonte)
        self.assertIn('"enviar_duas_ordens_parciais": bool(', fonte)
        self.assertIn("variable=self.tv_parciais_var", fonte)

    def test_gate_envio_e_texto_usam_a_opcao(self):
        fonte = fonte_do_arquivo()
        self.assertIn("parciais=self._enviar_duas_ordens()", fonte)
        self.assertIn("parciais=_parciais_ligadas", fonte)
        self.assertIn("Sem parciais: ordem única com", fonte)
        self.assertIn("Gestão (sem parciais)", fonte)
        self.assertIn("sem realização", fonte)

    def test_sem_parciais_exige_trail_e_recusa_nomeada(self):
        fonte = fonte_do_arquivo()
        self.assertIn("exigir_trail=bool(", fonte)
        self.assertIn("not _parciais_ligadas", fonte)
        self.assertIn(
            "AUTO TRAIL obrigatório na ordem", fonte)
        self.assertIn("ordem não enviada com stop puro", fonte)
        i = fonte.index("def _tv_enviar_bracket")
        bloco = fonte[i:i + 20000]
        # Parcial continua com stop puro, runner e ordem única com trail.
        self.assertIn('if perna != "PARCIAL_TP1":', bloco)
        self.assertIn('exigir_trail and perna == "UNICA"', bloco)


if __name__ == "__main__":
    unittest.main(verbosity=2)
