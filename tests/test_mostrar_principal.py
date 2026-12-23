import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from mostrar_principal import eh_auxiliar, eh_principal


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


if __name__ == "__main__":
    unittest.main()
