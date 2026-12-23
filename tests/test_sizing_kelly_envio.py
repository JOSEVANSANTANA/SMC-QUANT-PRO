import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pacote_correcao import contratos_finais_envio
class TestKellyEnvio(unittest.TestCase):
    def test_reducao_kelly_chega_ao_envio(self):
        self.assertEqual(contratos_finais_envio(19, 12), 12)
    def test_sem_dimensionado_usa_base(self):
        self.assertEqual(contratos_finais_envio(19, None), 19)
    def test_dimensionado_maior_nao_aumenta(self):
        self.assertEqual(contratos_finais_envio(12, 19), 12)
    def test_zero_dimensionado_nao_envia(self):
        self.assertEqual(contratos_finais_envio(19, 0), 0)
if __name__ == "__main__":
    unittest.main()
