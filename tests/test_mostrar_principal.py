import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from mostrar_principal import (deve_continuar_esperando, eh_ativacao,
                               eh_auxiliar, eh_principal)


class TestMostrarPrincipal(unittest.TestCase):
    def test_principal_nunca_auxiliar(self):
        self.assertTrue(eh_principal("SMC Quant Pro - Trader Institucional AI"))
        self.assertFalse(eh_auxiliar("SMC Quant Pro - Trader Institucional AI"))

    def test_auxiliares_do_tk(self):
        for t in ("TtkMonitorWindow", "TclNotifier", "EmbeddedMenuWindow",
                  "MenuWindow"):
            self.assertTrue(eh_auxiliar(t), t)

    def test_outras_janelas_intocadas(self):
        self.assertFalse(eh_auxiliar("Tradovate - MEU OPERADOR 5M - Google Chrome"))
        self.assertFalse(eh_principal("Tradovate - MEU OPERADOR 5M - Google Chrome"))


    def test_pos_licenca_espera_principal_nascer(self):
        # Regressao 24/12 06:34: ativacao presente, principal ausente,
        # 61s decorridos. Antes desistia, agora continua esperando.
        titulos = ["SMC Quant Pro \u2014 Ativa\u00e7\u00e3o", "Tradovate"]
        self.assertTrue(eh_ativacao(titulos[0]))
        self.assertTrue(deve_continuar_esperando(titulos, 61))
        self.assertTrue(deve_continuar_esperando(titulos, 600))
        self.assertFalse(deve_continuar_esperando(titulos, 901))

    def test_principal_presente_nao_espera(self):
        titulos = ["SMC Quant Pro - Trader Institucional AI"]
        self.assertFalse(deve_continuar_esperando(titulos, 1))
        self.assertFalse(eh_ativacao(titulos[0]))


if __name__ == "__main__":
    unittest.main()
