"""Cenario morto so cancela com certeza de nao executada, 24/12.

Josevan: nao ligar cancelar na plataforma quando o cenario morre porque
pode ja estar posicionado, a menos que so cancele com certeza de que a
ordem nao executou. Posicionado, ilegivel ou incerto: nao clica, avisa.
"""
import os
import unittest

from harness import RAIZ, carregar, fonte_do_arquivo, funcao_inteira

ORFA = {"ativo": "MESH7", "status": "CANCELADA", "enviada_plataforma": True,
        "entrada_vista_no_preco": False,
        "execucao_incerta_antes_cancelamento": False}


class TestCertezaNaoExecutada(unittest.TestCase):
    def _certeza(self, **kw):
        base = dict(orfas=[dict(ORFA)], leitura_plataforma_ok=True,
                    posicao_plataforma=0, conta_confere=True,
                    barra_bracket_viva=False, posicao_diario_aberta=False)
        base.update(kw)
        ns = carregar(["certeza_ordem_nao_executada"])
        return ns["certeza_ordem_nao_executada"](**base)

    def _decidir(self, **kw):
        base = dict(autonomo=True, modo_teste=False, permitido=True,
                    pendentes_na_corretora=[dict(ORFA)],
                    leitura_de_posicao_ok=True, posicao_aberta=False,
                    certeza_nao_executada=True, duvida_execucao="")
        base.update(kw)
        ns = carregar(["decidir_cancelamento_na_corretora"])
        return ns["decidir_cancelamento_na_corretora"](**base)

    def test_pendente_nao_executada_posicao_zero_cancela(self):
        certeza, motivo = self._certeza()
        self.assertTrue(certeza, motivo)
        decisao, _ = self._decidir(certeza_nao_executada=certeza)
        self.assertEqual(decisao, "CANCELA")

    def test_posicionado_nao_cancela(self):
        certeza, motivo = self._certeza(posicao_plataforma=4)
        self.assertFalse(certeza)
        self.assertIn("executou", motivo)
        decisao, motivo2 = self._decidir(
            posicao_aberta=True, certeza_nao_executada=False,
            duvida_execucao=motivo, permitir_liquidar_posicao=True)
        self.assertEqual(decisao, "AVISA")
        self.assertIn("não clico", motivo2)

    def test_ilegivel_nao_cancela(self):
        certeza, motivo = self._certeza(leitura_plataforma_ok=False,
                                        posicao_plataforma=None)
        self.assertFalse(certeza)
        self.assertIn("ilegivel", motivo)
        decisao, _ = self._decidir(leitura_de_posicao_ok=False,
                                   certeza_nao_executada=False,
                                   duvida_execucao=motivo)
        self.assertEqual(decisao, "AVISA")

    def test_incerto_nao_cancela(self):
        orfa = dict(ORFA, execucao_incerta_antes_cancelamento=True)
        certeza, motivo = self._certeza(orfas=[orfa])
        self.assertFalse(certeza)
        self.assertIn("incerta", motivo)
        decisao, motivo2 = self._decidir(certeza_nao_executada=False,
                                         duvida_execucao=motivo)
        self.assertEqual(decisao, "AVISA")
        self.assertIn("sem certeza", motivo2)

    def test_entrada_tocada_conta_divergente_e_bracket_nao_cancelam(self):
        self.assertFalse(self._certeza(
            orfas=[dict(ORFA, entrada_vista_no_preco=True)])[0])
        self.assertFalse(self._certeza(conta_confere=False)[0])
        self.assertFalse(self._certeza(conta_confere=None)[0])
        self.assertFalse(self._certeza(barra_bracket_viva=True)[0])
        self.assertFalse(self._certeza(posicao_diario_aberta=True)[0])

    def test_vencimento_ciclo_de_vida_preservado(self):
        decisao, motivo = self._decidir(permitido=False, ciclo_de_vida=True,
                                        certeza_nao_executada=False)
        self.assertEqual(decisao, "CANCELA")
        self.assertIn("ciclo de vida", motivo)

    def test_resolver_le_plataforma_e_clique_exige_zerado(self):
        corpo = funcao_inteira(fonte_do_arquivo(),
                               "_resolver_ordens_orfas_na_corretora")
        self.assertIn("bot.ler_estado()", corpo)
        self.assertIn("ler_conta_selecionada", corpo)
        self.assertIn("interpretar_barra_ordem", corpo)
        self.assertIn("certeza_ordem_nao_executada", corpo)
        self.assertIn("exigir_zerado=True", corpo)
        self.assertNotIn("exigir_zerado=(not permitir_liquidar_posicao)",
                         corpo)


if __name__ == "__main__":
    unittest.main()
