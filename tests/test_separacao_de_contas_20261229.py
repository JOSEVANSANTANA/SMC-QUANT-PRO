"""29/12: uma conta/ativo nao trava nem se confunde com o outro."""
import unittest

import main_app as app
from pacote_correcao import resumo_sizing


class TestSeparacaoDeContas(unittest.TestCase):
    POS = [{"ativo": "WING27", "status": "PENDENTE"},
           {"ativo": "MESH7", "status": "FECHADA"}]

    def test_ordem_de_win_nao_segura_o_mes(self):
        self.assertEqual(app.vivas_do_mesmo_ativo(self.POS, "MESH7"), [])
        self.assertEqual(len(app.vivas_do_mesmo_ativo(self.POS, "WING7")), 1)
        self.assertEqual(len(app.vivas_do_mesmo_ativo(self.POS, None)), 1)

    def test_sizing_da_b3_em_reais(self):
        z = {"orcamento_usd": 330, "contratos": 3, "moeda": "BRL"}
        self.assertIn("R$330.00", resumo_sizing(z))
        self.assertNotIn("US$", resumo_sizing(z))
        self.assertIn("US$", resumo_sizing(dict(z, moeda="USD")))


if __name__ == "__main__":
    unittest.main()
