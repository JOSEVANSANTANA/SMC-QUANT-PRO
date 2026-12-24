"""24/12: entrada velha 7464 com preco 7495 e geometria 12:31 cancelada
nao podem congelar sugestao nova. Rearmar exige leitura fresca ou gatilho,
entrada fresca perto do preco, sem perseguir, stop e R:R preservados."""
import time
import unittest

from chat_estado import pode_rearmar_geometria
from preditivo import (MaquinaCenario, avaliar_distancia,
                       distancia_maxima_pullback, instrucao_geometria_fresca)


class TestRearmarCancelada(unittest.TestCase):
    def setUp(self):
        self.agora = time.time()
        self.ant = [{"direcao": "BUY", "ativo": "MESH7", "entry": 7481.5,
                     "stop": 7468.0, "tp1": 7530.0, "status": "CANCELADA",
                     "desfecho": "CANCELADA_NAO_EXECUTOU",
                     "ts_criacao": self.agora - 20 * 60,
                     "data_criacao": "24/12/2026 12:31"}]
        self.nova = {"direcao": "BUY", "ativo": "MESH7", "entry": 7481.5,
                     "stop": 7468.0, "tp1": 7530.0}

    def test_cancelada_sem_executar_rearma_leitura_fresca(self):
        pode, motivo = pode_rearmar_geometria(
            self.nova, self.ant, preco_atual=7495.0, agora=self.agora,
            leitura_fresca=True)
        self.assertTrue(pode)
        self.assertIn("cancelada sem executar", motivo)

    def test_cancelada_rearma_gatilho_cvd(self):
        pode, _ = pode_rearmar_geometria(
            self.nova, self.ant, preco_atual=7495.0, agora=self.agora,
            gatilho_novo=True)
        self.assertTrue(pode)

    def test_cancelada_sem_frescor_nao_rearma(self):
        pode, _ = pode_rearmar_geometria(
            self.nova, self.ant, preco_atual=7495.0, agora=self.agora)
        self.assertFalse(pode)

    def test_incerta_nao_rearma_por_frescor(self):
        ant = [dict(self.ant[0], execucao_incerta=True)]
        pode, _ = pode_rearmar_geometria(
            self.nova, ant, preco_atual=7495.0, agora=self.agora,
            leitura_fresca=True)
        self.assertFalse(pode)

    def test_executada_fechada_continua_exigindo_zona_e_gatilho(self):
        ant = [dict(self.ant[0], status="FECHADA", execucao="CONFIRMADA",
                    data_abertura="24/12/2026 12:31")]
        pode, _ = pode_rearmar_geometria(
            self.nova, ant, preco_atual=7495.0, agora=self.agora,
            leitura_fresca=True, gatilho_novo=True)
        self.assertFalse(pode)


class TestEntradaFresca(unittest.TestCase):
    def test_caso_exato_7464_preco_7495_morre(self):
        d = avaliar_distancia("BUY", 7495.0, 7464.0, atr=5.04,
                              timeframe_segundos=300)
        self.assertFalse(d["pode_pendente"])
        self.assertEqual(d["modo"], "pullback_longe")
        self.assertGreater(d["distancia"], 12)

    def test_entrada_fresca_perto_do_preco_passa(self):
        d = avaliar_distancia("BUY", 7495.0, 7490.0, atr=5.04,
                              timeframe_segundos=300)
        self.assertTrue(d["pode_pendente"])

    def test_perseguicao_barrada(self):
        # preco ja passou 20 pts da entrada: limite atras nao persegue
        d = avaliar_distancia("BUY", 7495.0, 7515.0, atr=5.04,
                              timeframe_segundos=300)
        self.assertFalse(d["pode_pendente"])
        self.assertEqual(d["modo"], "preco_passou")
        self.assertLessEqual(distancia_maxima_pullback(5.04, 300), 12)

    def test_instrucao_manda_estrutura_atual_sem_inventar(self):
        txt = instrucao_geometria_fresca("BUY", 7495.0, 7464.0, atr=5.04)
        self.assertIn("estrutura ATUAL", txt)
        self.assertIn("VWAP", txt)
        self.assertIn("Order Block", txt)
        self.assertIn("FVG", txt)
        self.assertIn("12 pontos", txt)
        self.assertIn("R:R minimo 2", txt)
        self.assertIn("HOLD", txt)
        self.assertIn("Nunca invente entrada a mercado", txt)

    def test_cenario_armado_velho_morre_por_distancia(self):
        m = MaquinaCenario()
        m.registrar_leitura("conta", "MESH7", "BUY", 7464.0, 7456.0,
                            7480.0, 7490.0, preco=7470.0,
                            timeframe_segundos=300)
        v = m.verificar_validade("conta", "MESH7", preco=7495.0)
        self.assertFalse(v["valido"])
        self.assertIn("zona velha morreu", v["motivo"])

    def test_stop_e_rr_preservados_na_instrucao(self):
        txt = instrucao_geometria_fresca("SELL", 7495.0, 7526.0, atr=5.04)
        self.assertIn("faixa por ATR", txt)
        self.assertIn("probabilidade minima preservados", txt)


class TestLigadoNoMain(unittest.TestCase):
    def test_fios_no_main(self):
        fonte = open("main_app.py", encoding="utf-8").read()
        self.assertIn("leitura_fresca=bool(", fonte)
        self.assertIn("instrucao_geometria_fresca(", fonte)
        self.assertIn("FRESCOR DA ENTRADA (24/12)", fonte)
        self.assertIn("sinal cancelado/vencido sem executar", fonte)


if __name__ == "__main__":
    unittest.main(verbosity=2)
