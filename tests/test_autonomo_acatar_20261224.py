import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main_app as m

class TestAutonomoAcatar20261224(unittest.TestCase):
    def test_sell_real_rr_combinado_3(self):
        p = m.plano_de_parciais('SELL', 7453.5, 7458.0, 7444.0, 7436.0, 4)
        self.assertAlmostEqual(p['rr_combinado'], 3.0)
        self.assertEqual((p['contratos_tp1'], p['contratos_runner']), (2, 2))

    def test_direcao_invertida_rr_zero(self):
        p = m.plano_de_parciais('BUY', 7453.5, 7458.0, 7444.0, 7436.0, 4)
        self.assertEqual(p['rr_combinado'], 0.0)
        self.assertIsNone(p['alvo_unico'])

    def test_buy_2358_rr(self):
        p = m.plano_de_parciais('BUY', 7444.5, 7440.5, 7452.5, 7464.5, 5)
        self.assertAlmostEqual(p['rr_combinado'], 3.8)

    def test_autonomo_executa_sem_virada(self):
        ok, _ = m.decidir_execucao_autonoma(True, False, 5)
        self.assertTrue(ok)

    def test_virada_segura(self):
        ok, motivo = m.decidir_execucao_autonoma(
            True, False, 5, virada_recente=True, probabilidade=61, rr=3.5)
        self.assertFalse(ok)
        self.assertIn('virar de lado', motivo)

    def test_codigo_sem_popup_acatar_no_autonomo(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), 'main_app.py'), encoding='utf-8').read()
        self.assertIn('_seguranca_autonomo', src)
        self.assertIn('sinal_id=None if (_autonomo_anuncio or _bloqueio_autonomo)', src)
        self.assertIn('Acatar corrigido para a direcao do sinal', src)
        self.assertIn('_marcar_nao_enviada', src)
        self.assertNotIn('Acatei (Comprei)', src)
        self.assertNotIn('Acatei (Vendi)', src)

if __name__ == '__main__':
    unittest.main()
