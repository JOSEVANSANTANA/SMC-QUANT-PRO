import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from timeframe_grafico import (parse_timeframe_texto, parse_timeframe_manual,
                               rotulo_timeframe, papel_por_tempo,
                               validade_cenario_segundos,
                               texto_timeframe_detectado,
                               chave_bucket_timeframe)
from preditivo import MaquinaCenario, distancia_maxima_pullback, avaliar_distancia


class TestParsing(unittest.TestCase):
    def test_tempos_reais(self):
        self.assertEqual(parse_timeframe_texto("MESH7 30s"), 30)
        self.assertEqual(parse_timeframe_texto("MESH7 2,5m"), 150)
        self.assertEqual(parse_timeframe_texto("MESH7 2.5m"), 150)
        self.assertEqual(parse_timeframe_texto("MESH7 5m"), 300)
        self.assertEqual(parse_timeframe_texto("MESH7 15m"), 900)
        self.assertEqual(parse_timeframe_texto("1h"), 3600)

    def test_fora_da_faixa_e_lixo(self):
        self.assertIsNone(parse_timeframe_texto("5s"))
        self.assertIsNone(parse_timeframe_texto("2h"))
        self.assertIsNone(parse_timeframe_texto("sem tempo"))
        self.assertIsNone(parse_timeframe_texto(""))

    def test_manual(self):
        self.assertEqual(parse_timeframe_manual("30s"), 30)
        self.assertEqual(parse_timeframe_manual("2,5"), 150)
        self.assertEqual(parse_timeframe_manual("2.5m"), 150)
        self.assertEqual(parse_timeframe_manual("5"), 300)
        self.assertIsNone(parse_timeframe_manual("abc"))

    def test_rotulo(self):
        self.assertEqual(rotulo_timeframe(30), "30s")
        self.assertEqual(rotulo_timeframe(150), "2,5m")
        self.assertEqual(rotulo_timeframe(300), "5m")
        self.assertEqual(rotulo_timeframe(900), "15m")


class TestPapelEValidade(unittest.TestCase):
    def test_papel_por_tempo_nao_por_nome(self):
        self.assertEqual(papel_por_tempo(30, [30, 900]), "gatilho")
        self.assertEqual(papel_por_tempo(900, [30, 900]), "contexto")
        self.assertEqual(papel_por_tempo(300, [300]), "gatilho")
        self.assertEqual(papel_por_tempo(None, [300]), "nao_confirmado")

    def test_validade_em_velas_com_teto(self):
        self.assertEqual(validade_cenario_segundos(30), 270)
        self.assertEqual(validade_cenario_segundos(150), 1350)
        self.assertEqual(validade_cenario_segundos(300), 2700)
        self.assertEqual(validade_cenario_segundos(900), 2700)

    def test_texto_detectado_e_nao_confirmado(self):
        t = texto_timeframe_detectado([30, 300])
        self.assertIn("30s", t)
        self.assertIn("gatilho", t)
        t2 = texto_timeframe_detectado([])
        self.assertIn("NAO CONFIRMADO", t2)
        self.assertNotIn("velas de 5", t2)


class TestMaquinaTimeframe(unittest.TestCase):
    def test_contexto_pelo_tempo_arma_sem_ordem(self):
        m = MaquinaCenario()
        r = m.registrar_leitura("c1", "MESH7", "BUY", 7400, 7392, 7416, 7430,
                                7401, janela="Tradovate - MEU OPERADOR 5M",
                                timeframe_segundos=900, papel="contexto",
                                timeframe_confirmado=True, agora=1000.0)
        self.assertFalse(r["pode_ordem"])
        self.assertEqual(m.cenarios[("c1", "MESH7")]["validade_ate"], 1000 + 2700)

    def test_gatilho_30s_validade_curta(self):
        m = MaquinaCenario()
        r = m.registrar_leitura("c1", "MESH7", "BUY", 7400, 7396, 7408, 7416,
                                7400.5, janela="qualquer nome",
                                timeframe_segundos=30, papel="gatilho",
                                timeframe_confirmado=True, agora=1000.0)
        self.assertTrue(r["pode_ordem"])
        self.assertEqual(m.cenarios[("c1", "MESH7")]["validade_ate"], 1270.0)

    def test_nao_confirmado_nao_arma(self):
        m = MaquinaCenario()
        r = m.registrar_leitura("c1", "MESH7", "BUY", 7400, 7392, 7416, 7430,
                                7401, janela="Tradovate - MEU OPERADOR 5M",
                                timeframe_confirmado=False, agora=1000.0)
        self.assertFalse(r["pode_ordem"])
        self.assertNotIn(("c1", "MESH7"), m.cenarios)


class TestDistanciaNormalizada(unittest.TestCase):
    def test_regua_encolhe_em_30s_e_cresce_em_15m(self):
        self.assertLess(distancia_maxima_pullback(None, 30),
                        distancia_maxima_pullback(None, 300))
        self.assertGreater(distancia_maxima_pullback(None, 900),
                           distancia_maxima_pullback(None, 300))
        self.assertEqual(distancia_maxima_pullback(None, 300), 2.0)

    def test_distancia_usa_atr_do_tempo(self):
        perto_5m = avaliar_distancia("BUY", 7402.0, 7400.0, atr=8.0,
                                     timeframe_segundos=300)
        longe_30s = avaliar_distancia("BUY", 7402.0, 7400.0, atr=1.0,
                                      timeframe_segundos=30)
        self.assertTrue(perto_5m["pode_pendente"])
        self.assertFalse(longe_30s["pode_pendente"])


class TestBucket(unittest.TestCase):
    def test_chave(self):
        self.assertEqual(chave_bucket_timeframe(30), "tf30s")
        self.assertEqual(chave_bucket_timeframe(150), "tf150s")
        self.assertIsNone(chave_bucket_timeframe(None))


if __name__ == "__main__":
    unittest.main()
