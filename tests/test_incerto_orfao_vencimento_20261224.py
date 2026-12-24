"""24/12/2026: ordem enviada venceu, nao executou, toggle desmarcado
deixou orfa na plataforma e o incerto congelou 119 ciclos.

Regressao do caminho exato: enviada, nao executou, venceu, cancela na
plataforma como ciclo de vida mesmo com toggle desmarcado, reconcilia,
proximo ciclo livre. Toggle continua governando cenario que morreu.
"""
import os
import time
import unittest

from harness import fonte_do_arquivo, carregar
from preditivo import (incertos_que_congelam, incerto_orfao_expirado,
                       reconciliar_incerto_expirado,
                       reconciliar_cancelamento_confirmado)


def _decidir(**kw):
    base = dict(autonomo=True, modo_teste=False, permitido=False,
                pendentes_na_corretora=[{"ativo": "MESH7"}],
                leitura_de_posicao_ok=True, posicao_aberta=False)
    base.update(kw)
    ns = carregar(["decidir_cancelamento_na_corretora"])
    return ns["decidir_cancelamento_na_corretora"](**base)


class TestCicloDeVidaIgnoraToggle(unittest.TestCase):
    def test_vencida_cancela_mesmo_com_toggle_desmarcado(self):
        decisao, motivo = _decidir(ciclo_de_vida=True)
        self.assertEqual(decisao, "CANCELA")
        self.assertIn("ciclo de vida", motivo)

    def test_cenario_morreu_continua_respeitando_toggle(self):
        decisao, _ = _decidir(ciclo_de_vida=False)
        self.assertEqual(decisao, "AVISA")

    def test_autonomo_desligado_e_teste_continuam_avisando(self):
        self.assertEqual(_decidir(ciclo_de_vida=True, autonomo=False)[0], "AVISA")
        self.assertEqual(_decidir(ciclo_de_vida=True, modo_teste=True)[0], "AVISA")

    def test_posicao_aberta_ou_ilegivel_nao_cancela(self):
        self.assertEqual(_decidir(ciclo_de_vida=True, posicao_aberta=True)[0], "AVISA")
        self.assertEqual(
            _decidir(ciclo_de_vida=True, leitura_de_posicao_ok=False)[0], "AVISA")


class TestIncertoOrfaoExpira(unittest.TestCase):
    def _pos(self, **kw):
        p = {"id": 1, "conta_id": "conta_1", "ativo": "MESH7",
             "status": "CANCELADA", "origem": "ROBO", "ambiente": "live",
             "enviada_plataforma": True, "execucao_incerta": True,
             "desfecho_incerto": True, "pnl_final": None,
             "ts_incerto": time.time() - 3600,
             "tentativas_reconciliacao": 3}
        p.update(kw)
        return p

    def test_expira_com_tentativas_posicao_zero_e_barra_ausente(self):
        p = self._pos()
        self.assertTrue(incerto_orfao_expirado(
            p, time.time(), posicao_zero=True, barra_ausente=True))
        pos = [p]
        n = reconciliar_incerto_expirado(
            pos, [1], posicao_zero=True, barra_ausente=True)
        self.assertEqual(n, 1)
        self.assertEqual(incertos_que_congelam(pos, "conta_1", "MESH7"), [])
        self.assertEqual(pos[0]["desfecho_por"],
                         "incerto_expirado_posicao_zero_barra_ausente")

    def test_novo_com_tentativas_esgotadas_expira_sem_espera(self):
        # Caminho exato 24/12 11:16 a 11:51: venceu 11:27, cancelou,
        # 3 tentativas esgotadas, posicao zerada, barra ausente, e a
        # idade minima de 30 minutos congelou 15 ciclos. Sem espera.
        agora = time.time()
        p = self._pos(ts_incerto=agora - 60, tentativas_reconciliacao=3)
        self.assertTrue(incerto_orfao_expirado(
            p, agora, posicao_zero=True, barra_ausente=True))
        pos = [p]
        n = reconciliar_incerto_expirado(
            pos, [1], posicao_zero=True, barra_ausente=True, agora=agora)
        self.assertEqual(n, 1)
        self.assertEqual(incertos_que_congelam(pos, "conta_1", "MESH7"), [])
        self.assertIn("nao e prova de zero na corretora",
                      pos[0]["motivo_desfecho"])

    def test_sem_tentativas_posicao_viva_ou_barra_viva_nao_expira(self):
        agora = time.time()
        self.assertFalse(incerto_orfao_expirado(
            self._pos(tentativas_reconciliacao=2), agora,
            posicao_zero=True, barra_ausente=True))
        self.assertFalse(incerto_orfao_expirado(
            self._pos(), agora, posicao_zero=False, barra_ausente=True))
        self.assertFalse(incerto_orfao_expirado(
            self._pos(), agora, posicao_zero=True, barra_ausente=False))

    def test_caminho_exato_venceu_cancelou_reconciliou_livre(self):
        # Enviada, nao executou, venceu: diario cancela com incerto.
        pos = [self._pos(tentativas_reconciliacao=0)]
        self.assertEqual(len(incertos_que_congelam(pos, "conta_1", "MESH7")), 1)
        # Cancelamento na plataforma confirma zero: reconcilia o ID.
        n = reconciliar_cancelamento_confirmado(pos, [1], confirmado_zero=True)
        self.assertEqual(n, 1)
        self.assertEqual(incertos_que_congelam(pos, "conta_1", "MESH7"), [])


class TestFiacaoNoCiclo(unittest.TestCase):
    def test_varredura_de_orfao_roda_no_ciclo_e_prazo_e_ciclo_de_vida(self):
        fonte = fonte_do_arquivo()
        self.assertIn("self._reconciliar_incertos_orfaos()", fonte)
        self.assertIn("ciclo_de_vida=True", fonte)
        i = fonte.index("def _reconciliar_incertos_orfaos")
        corpo = fonte[i:i + 6000]
        self.assertIn("tentativas_reconciliacao", corpo)
        self.assertIn("_tv_cancelar_na_plataforma", corpo)
        # Espacamento de 5 minutos congelava cerca de 10 minutos mesmo
        # sem idade minima. Tentativa a cada ciclo de 1 minuto.
        self.assertIn("throttle.get(str(p.get(\"id\")), 0) >= 60", corpo)
        self.assertNotIn("throttle.get(str(p.get(\"id\")), 0) >= 300", corpo)


if __name__ == "__main__":
    unittest.main()
