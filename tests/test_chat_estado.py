import time
import unittest

from chat_estado import (DedupeAvisos, chave_sem_contagem, intencao_estado,
                         interpretar_ordem_natural, mensagem_cancelamento_simples,
                         pode_rearmar_geometria, razao_curta_sugestao,
                         responder_estado, texto_confirmacao_ordem,
                         texto_probabilidade_componentes)
import main_app


class TestPerguntasSimples(unittest.TestCase):
    def test_motor_ligado_sem_api(self):
        self.assertEqual(intencao_estado("O MOTOR ESTA LIGADO ?"), "ESTADO_MOTOR")
        self.assertEqual(main_app.interpretar_intencao("O MOTOR ESTA LIGADO ?"),
                         "ESTADO_MOTOR")
        txt = responder_estado("ESTADO_MOTOR", {"motor": True})
        self.assertIn("LIGADO", txt)
        self.assertIn("zerada", txt)

    def test_motor_comando_continua_comando(self):
        self.assertEqual(main_app.interpretar_intencao("liga o motor"), "LIGAR_MOTOR")

    def test_mantem_ou_encerra_zerado(self):
        self.assertEqual(intencao_estado("olha o cenario, mantem posicao ou encerra?"),
                         "MANTEM_OU_ENCERRA")
        txt = responder_estado("MANTEM_OU_ENCERRA", {"motor": True})
        self.assertIn("zerado", txt)
        self.assertIn("nao ha posicao para manter", txt)

    def test_mantem_ou_encerra_posicionado(self):
        estado = {"motor": True,
                  "posicoes_abertas": [{"direcao": "BUY", "ativo": "MESH7",
                                        "contratos": 9, "entry": 7385,
                                        "stop": 7378, "tp1": 7399}],
                  "ultima_leitura": {"acao": "BUY", "ativo": "MESH7",
                                     "preco": 7390, "hora": "08:45"}}
        txt = responder_estado("MANTEM_OU_ENCERRA", estado)
        self.assertIn("mantem", txt)
        self.assertIn("7378", txt)
        estado["ultima_leitura"]["preco"] = 7377
        self.assertIn("invalidou", responder_estado("MANTEM_OU_ENCERRA", estado))

    def test_porque_nao_sugerindo_continua(self):
        self.assertEqual(main_app.interpretar_intencao("PORQUE NAO TA SUGERINDO ?"),
                         "POR_QUE_SEM_SUGESTAO")


class TestDedupe(unittest.TestCase):
    def test_pausa_contagem_nao_reavisa(self):
        d = DedupeAvisos()
        self.assertTrue(d.deve_avisar("freio", "pausa apos stops, faltam 12 min", agora=0))
        self.assertFalse(d.deve_avisar("freio", "pausa apos stops, faltam 11 min", agora=60))
        self.assertTrue(d.deve_avisar("freio", "teto do dia atingido", agora=120))

    def test_mic_e_preco_parado(self):
        d = DedupeAvisos()
        self.assertTrue(d.deve_avisar("mic", "microfone sem som", agora=0, cooldown_s=86400))
        self.assertFalse(d.deve_avisar("mic", "microfone sem som", agora=1800, cooldown_s=86400))
        self.assertTrue(d.deve_avisar("preco", "preco parado ha 3 leituras", agora=0))
        self.assertFalse(d.deve_avisar("preco", "preco parado ha 4 leituras", agora=60))

    def test_chave_sem_contagem(self):
        self.assertEqual(chave_sem_contagem("faltam 12 min"),
                         chave_sem_contagem("faltam 3 min"))

    def test_nada_a_cancelar_simples(self):
        txt = mensagem_cancelamento_simples("BUY MESH7", "expirou", "", True)
        self.assertIn("nao havia ordem viva", txt)
        self.assertNotIn("NADA A CANCELAR", txt)


class TestGeometriaEProbabilidade(unittest.TestCase):
    def test_geometria_identica_sem_gatilho(self):
        agora = time.time()
        ant = [{"direcao": "BUY", "ativo": "MESH7", "entry": 7385, "stop": 7378,
                "tp1": 7399, "ts_criacao": agora - 3600,
                "data_criacao": "23/12/2026 05:35"}]
        nova = {"direcao": "BUY", "ativo": "MESH7", "entry": 7385,
                "stop": 7378, "tp1": 7399}
        pode, motivo = pode_rearmar_geometria(nova, ant, preco_atual=7400, agora=agora)
        self.assertFalse(pode)
        self.assertIn("reciclado", motivo)
        pode, _ = pode_rearmar_geometria(nova, ant, preco_atual=7386, agora=agora)
        self.assertTrue(pode)
        pode, _ = pode_rearmar_geometria(nova, ant, preco_atual=7400,
                                         gatilho_novo=True, agora=agora)
        self.assertTrue(pode)

    def test_probabilidade_componentes(self):
        txt = texto_probabilidade_componentes(85, 3.0, 88, ["order block 75%"],
                                              modelo="local")
        self.assertIn("leitura 85%", txt)
        self.assertIn("+3.0 pts aplicado", txt)
        self.assertNotIn("8.1", txt)

    def test_razao_curta(self):
        txt = razao_curta_sugestao("5m", ["order block", "FVG"], cvd=567,
                                   preco_atual=7384.75, entrada=7385, stop=7378,
                                   validade_min=10)
        self.assertIn("5m", txt)
        self.assertIn("CVD +567", txt)
        self.assertIn("invalidacao", txt)


class TestOrdemNatural(unittest.TestCase):
    def test_ambigua_pede_confirmacao_sem_enviar(self):
        ordem = interpretar_ordem_natural("venda 10 contrato no 73622",
                                          preco_referencia=7357)
        self.assertEqual(ordem["direcao"], "SELL")
        self.assertEqual(ordem["contratos"], 10)
        self.assertTrue(ordem["ambiguo"])
        self.assertEqual(ordem["preco"], 7362.25)
        txt = texto_confirmacao_ordem(ordem, "MESH7")
        self.assertIn("Confirme esse preco exato", txt)
        self.assertIn("Falta stop e alvo", txt)

    def test_completa_mostra_tudo(self):
        ordem = interpretar_ordem_natural(
            "compra 5 contratos no 7385 stop 7378 alvo 7399", preco_referencia=7384)
        self.assertFalse(ordem["ambiguo"])
        txt = texto_confirmacao_ordem(ordem, "MESH7")
        self.assertIn("CONFIRMA ORDEM", txt)
        self.assertIn("Nada foi enviado", txt)


if __name__ == "__main__":
    unittest.main()
