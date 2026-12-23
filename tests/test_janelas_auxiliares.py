import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from janela_auxiliar import TITULO_PRINCIPAL, eh_auxiliar, eh_principal


class TestJanelasAuxiliares(unittest.TestCase):
    def test_principal_nunca_auxiliar(self):
        self.assertTrue(eh_principal(TITULO_PRINCIPAL))
        self.assertFalse(eh_auxiliar(TITULO_PRINCIPAL))

    def test_auxiliares_do_tk(self):
        for titulo in ("TtkMonitorWindow", "TclNotifier",
                       "EmbeddedMenuWindow", "MenuWindow"):
            self.assertTrue(eh_auxiliar(titulo), titulo)
            self.assertFalse(eh_principal(titulo), titulo)

    def test_outras_janelas_intocadas(self):
        for titulo in ("Tradovate - MEU OPERADOR 5M - Google Chrome",
                       "Muse", "", None):
            self.assertFalse(eh_auxiliar(titulo), titulo)


if __name__ == "__main__":
    unittest.main()
