"""Parcial no TP1 + runner no TP2 — o caso real de 16/12/2026.

Às 11:50 saiu SELL MESH7, 5 contratos, entrada 6972, stop 6985, TP1 6958,
TP2 6945. A sugestão anunciava parcial de 2 contratos no TP1 e runner de 3
no TP2, mas a ordem foi UMA só, 5 contratos direto para 6945, porque o TP1
pagava só 1:1,08 e quem aprovou no piso foi o TP2.

Decisão do trader no mesmo dia: parcial e runner de verdade, duas pernas,
e o gate pelo R:R COMBINADO mínimo de 2. Com os números das 11:50 o
combinado é 1:1,68, ou seja, aquela operação hoje não entraria.
"""

import unittest

from harness import carregar, fonte_do_arquivo


def _ns():
    return carregar(["plano_de_parciais", "agregar_resultados_pernas",
                     "avaliar_piso_de_qualidade"])


class TestPlanoDeParciais(unittest.TestCase):
    def setUp(self):
        self.plano = _ns()["plano_de_parciais"]

    def test_o_caso_real_das_1150(self):
        p = self.plano("SELL", 6972.0, 6985.0, 6958.0, 6945.0, 5)
        self.assertTrue(p["tem_parcial"])
        self.assertEqual(p["contratos_tp1"], 2)
        self.assertEqual(p["contratos_runner"], 3)
        self.assertAlmostEqual(p["rr_combinado"], 1.677, places=3)

    def test_divisao_metade_para_baixo(self):
        for n, parcial, runner in [(2, 1, 1), (3, 1, 2), (4, 2, 2),
                                   (9, 4, 5), (10, 5, 5)]:
            p = self.plano("BUY", 7000, 6990, 7020, 7040, n)
            self.assertEqual((p["contratos_tp1"], p["contratos_runner"]),
                             (parcial, runner), n)

    def test_um_contrato_nao_fraciona(self):
        p = self.plano("BUY", 7000, 6990, 7020, 7040, 1)
        self.assertFalse(p["tem_parcial"])
        self.assertEqual(p["alvo_unico"], 7040)
        self.assertAlmostEqual(p["rr_combinado"], 4.0)

    def test_sem_tp2_tudo_no_tp1(self):
        p = self.plano("BUY", 7000, 6990, 7020, 0, 6)
        self.assertFalse(p["tem_parcial"])
        self.assertEqual(p["alvo_unico"], 7020)

    def test_tp2_do_lado_errado_e_ignorado(self):
        p = self.plano("BUY", 7000, 6990, 7020, 6980, 6)
        self.assertFalse(p["tem_parcial"])
        self.assertEqual(p["alvo_unico"], 7020)

    def test_tp2_mais_perto_que_tp1_nao_e_runner(self):
        p = self.plano("BUY", 7000, 6990, 7040, 7020, 6)
        self.assertFalse(p["tem_parcial"])


class TestGateCombinado(unittest.TestCase):
    def test_operacao_das_1150_hoje_nao_entra(self):
        f = _ns()["avaliar_piso_de_qualidade"]
        r = f("SELL", 6972.0, 6985.0, 6958.0, 6945.0, 2.0, 82, 65,
              contratos=5)
        self.assertFalse(r["ok"])
        self.assertLess(r["rr"], 2.0)
        self.assertGreater(r["rr_tp2"], 2.0)  # o TP2 sozinho pagava


class TestAgregacaoDasPernas(unittest.TestCase):
    def setUp(self):
        self.agregar = _ns()["agregar_resultados_pernas"]

    def test_duas_pernas_aceitas(self):
        r = self.agregar([{"ok": True}, {"ok": True}])
        self.assertTrue(r["ok"])
        self.assertFalse(r["envio_parcial"])

    def test_primeira_aceita_segunda_recusada_e_envio_parcial(self):
        r = self.agregar([{"ok": True},
                          {"ok": False, "erro": "Account Id"}])
        self.assertFalse(r["ok"])
        self.assertTrue(r["envio_parcial"])
        self.assertEqual(r["pernas_ok"], 1)

    def test_nenhuma_aceita_nao_e_envio_parcial(self):
        r = self.agregar([{"ok": False, "erro": "x"}])
        self.assertFalse(r["ok"])
        self.assertFalse(r["envio_parcial"])


class TestEnvioEmDuasPernasNoCodigo(unittest.TestCase):
    """Trava de fonte: o caminho de envio não pode voltar a alvo único."""

    def test_acatar_manda_qtd_parcial_e_alvo_runner(self):
        fonte = fonte_do_arquivo()
        self.assertIn("qtd_parcial=_qtd_parcial", fonte)
        self.assertIn("alvo_runner=_alvo_runner", fonte)
        self.assertIn("cenario_sem_rr_combinado", fonte)

    def test_bracket_envia_pernas_sequenciais_e_para_na_recusa(self):
        fonte = fonte_do_arquivo()
        i = fonte.index("def _tv_enviar_bracket")
        bloco = fonte[i:i + 16000]
        self.assertIn('"PARCIAL_TP1"', bloco)
        self.assertIn('"RUNNER_TP2"', bloco)
        self.assertIn("agregar_resultados_pernas(resultados)", bloco)
        self.assertIn("ENVIO PARCIAL", bloco)


if __name__ == "__main__":
    unittest.main(verbosity=2)
