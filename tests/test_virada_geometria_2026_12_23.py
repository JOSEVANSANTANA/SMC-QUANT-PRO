"""23/12 13:19-13:21: enviou, em poucos minutos cancelou.

Tres nos provados no log e no diario:
1. BUY 7385 executou e fechou +US$368.60 as 13:03, foi recusado como mesmo
   setup ate 13:17 e REENVIADO as 13:19: anti-repeticao de 20 min venceu,
   TP1 mudou 1 tick e furou a igualdade exata da geometria, preco a 2.75 pts
   da entrada liberava pela zona. Executada e fechada exige zona E gatilho.
2. Uma unica leitura SELL de 72% as 13:21 cancelou a pendente viva, enquanto
   liquidar posicao ja exigia 2 confirmacoes. Pendente viva so cai na 2a.
3. O contador de ordens vivas leu 0 sem nenhuma linha de ordem no DOM
   (painel fora do workspace) e o diario gravou nada a cancelar. Zero sem
   painel visto nao e prova; o clique cancelou e o writeback por IDs
   explicitos reconciliou, flags limpas, sem incerto congelando depois.
"""
import time
from harness import fonte_do_arquivo, funcao_inteira
import unittest

from chat_estado import pode_rearmar_geometria
from pacote_correcao import virada_cancela_pendente


class TestGeometriaExecutadaNaoRearma(unittest.TestCase):
    def setUp(self):
        self.agora = time.time()
        self.ant = [{"direcao": "BUY", "ativo": "MESH7", "entry": 7385.0,
                     "stop": 7378.25, "tp1": 7398.25, "status": "FECHADA",
                     "execucao": "CONFIRMADA",
                     "data_abertura": "23/12/2026 13:01",
                     "ts_criacao": self.agora - 22 * 60,
                     "data_criacao": "23/12/2026 12:57"}]
        # TP1 1 tick diferente, como as 13:19
        self.nova = {"direcao": "BUY", "ativo": "MESH7", "entry": 7385.0,
                     "stop": 7378.25, "tp1": 7398.5}

    def test_caso_real_1319_nao_rearma(self):
        pode, motivo = pode_rearmar_geometria(
            self.nova, self.ant, preco_atual=7387.75, agora=self.agora)
        self.assertFalse(pode)
        self.assertIn("ja executou e fechou", motivo)

    def test_zona_sem_gatilho_nao_basta(self):
        pode, _ = pode_rearmar_geometria(
            self.nova, self.ant, preco_atual=7385.5, agora=self.agora)
        self.assertFalse(pode)

    def test_gatilho_fora_da_zona_nao_basta(self):
        pode, _ = pode_rearmar_geometria(
            self.nova, self.ant, preco_atual=7400.0, gatilho_novo=True,
            agora=self.agora)
        self.assertFalse(pode)

    def test_zona_com_gatilho_rearma(self):
        pode, _ = pode_rearmar_geometria(
            self.nova, self.ant, preco_atual=7385.5, gatilho_novo=True,
            agora=self.agora)
        self.assertTrue(pode)

    def test_geometria_diferente_passa(self):
        nova = dict(self.nova, entry=7370.0, stop=7363.0, tp1=7384.0)
        pode, _ = pode_rearmar_geometria(
            nova, self.ant, preco_atual=7387.75, agora=self.agora)
        self.assertTrue(pode)


class TestViradaNaoCancelaPendenteComUmaLeitura(unittest.TestCase):
    def test_uma_confirmacao_mantem(self):
        self.assertFalse(virada_cancela_pendente(1))
        self.assertFalse(virada_cancela_pendente(0))
        self.assertFalse(virada_cancela_pendente(None))

    def test_duas_confirmacoes_cancela(self):
        self.assertTrue(virada_cancela_pendente(2))
        self.assertTrue(virada_cancela_pendente(3))

    def test_ligada_no_ciclo(self):
        fonte = open("main_app.py", encoding="utf-8").read()
        i = fonte.index("_contraria_qualidade = (")
        trecho = fonte[i:i + 2200]
        self.assertIn("virada_cancela_pendente(_conf_virada)", trecho)
        self.assertIn("pendente mantida", trecho)


class TestPainelNaoVistoNaoEZeroProvado(unittest.TestCase):
    def test_js_declara_painel_visto(self):
        fonte = open("tradovate_auto.py", encoding="utf-8").read()
        self.assertIn("painel_ordens_visto:viuPainel", fonte)

    def test_sair_nao_afirma_nada_sem_painel(self):
        fonte = open("tradovate_auto.py", encoding="utf-8").read()
        i = fonte.index('if not havia and not r.get("painel_ordens_visto"):')
        trecho = fonte[i:i + 700]
        self.assertIn("contagem", trecho)
        self.assertIn("nao foi provada", trecho)

    def test_virada_passa_ids_explicitos(self):
        from harness import fonte_do_arquivo, funcao_inteira
        trecho = funcao_inteira(fonte_do_arquivo(), "_resolver_ordens_orfas_na_corretora")
        self.assertIn('posicoes_ids=[p.get("id") for p in lista]', trecho)


class TestKellyLigadoNoEnvio(unittest.TestCase):
    def test_import_no_main(self):
        fonte = open("main_app.py", encoding="utf-8").read()
        self.assertIn("contratos_finais_envio)", fonte[:4000])


if __name__ == "__main__":
    unittest.main(verbosity=2)
