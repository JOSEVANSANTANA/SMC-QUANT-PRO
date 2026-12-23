import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from preditivo import (MaquinaCenario, avaliar_distancia,
                       calibrar_probabilidade, gatilho_tatico,
                       tentativas_do_dia, criar_evento_candidato,
                       validar_evento, FilaEventoUnico,
                       OrcamentoGeminiEvento,
                       interpretar_resposta_local_evento)


class TestDistancia(unittest.TestCase):
    def test_pullback_longe_nao_vira_pendente(self):
        # Caso real 21/12 02:15: preco 7379,5 entrada 7370,25.
        r = avaliar_distancia("BUY", 7379.5, 7370.25, atr=4.0)
        self.assertEqual(r["modo"], "pullback_longe")
        self.assertFalse(r["pode_pendente"])

    def test_pullback_perto_pode(self):
        r = avaliar_distancia("BUY", 7400.0, 7399.0, atr=4.0)
        self.assertTrue(r["pode_pendente"])

    def test_preco_passou_nao_persegue(self):
        r = avaliar_distancia("SELL", 7400.0, 7390.0, atr=4.0)
        self.assertEqual(r["modo"], "preco_passou")
        self.assertFalse(r["pode_pendente"])


class TestCalibracao(unittest.TestCase):
    def test_bonus_teto_e_penalidades(self):
        valor, _ = calibrar_probabilidade(82, bonus_aprendizado=10.4,
                                          distancia=9.25, contradicao=True,
                                          expiradas_recentes=3)
        self.assertLessEqual(valor, 82 + 3 - 12 - 10 - 6 + 0.1)
        self.assertLess(valor, 70)

    def test_teto_92(self):
        valor, _ = calibrar_probabilidade(97, bonus_aprendizado=10)
        self.assertEqual(valor, 92.0)


class TestMaquina(unittest.TestCase):
    def test_uma_decisao_por_ativo(self):
        m = MaquinaCenario()
        r1 = m.registrar_leitura("c1", "MESH7", "BUY", 7370, 7362, 7386, 7400,
                                 7379.5, janela="Tradovate - MEU OPERADOR 5M")
        self.assertTrue(r1["pode_ordem"])
        r2 = m.registrar_leitura("c1", "MESH7", "SELL", 7375, 7383, 7360, 7350,
                                 7375.25, janela="Tradovate - MEU OPERADOR CONTEXTO")
        self.assertFalse(r2["pode_ordem"])
        self.assertTrue(r2["contradicao"])

    def test_contexto_arma_sem_ordem(self):
        m = MaquinaCenario()
        r = m.registrar_leitura("c1", "MESH7", "BUY", 7370, 7362, 7386, 7400,
                                7379.5, janela="Tradovate - MEU OPERADOR CONTEXTO")
        self.assertFalse(r["pode_ordem"])
        self.assertEqual(r["estado"], "ARMADO")

    def test_incerto_congela(self):
        m = MaquinaCenario()
        m.marcar_incerto("c1", "MESH7", "ordem 11:30 sem confirmacao")
        r = m.registrar_leitura("c1", "MESH7", "BUY", 7370, 7362, 7386, 7400,
                                7371, janela="5M")
        self.assertFalse(r["pode_ordem"])
        self.assertEqual(r["estado"], "INCERTO")

    def test_validade_por_invalidacao(self):
        m = MaquinaCenario()
        m.registrar_leitura("c1", "MESH7", "BUY", 7370, 7362, 7386, 7400,
                            7371, janela="5M", agora=1000)
        self.assertTrue(m.verificar_validade("c1", "MESH7", 7365, agora=2000)["valido"])
        self.assertFalse(m.verificar_validade("c1", "MESH7", 7361, agora=2000)["valido"])


class TestGatilho(unittest.TestCase):
    def test_reclaim_com_cvd(self):
        negocios = [{"preco": 7369.0}, {"preco": 7370.5}]
        r = gatilho_tatico("BUY", 7370.5, 7370.0, 7362.0,
                           cvd_delta=120, negocios=negocios)
        self.assertTrue(r["confirmado"])

    def test_fora_da_zona_nao_confirma(self):
        r = gatilho_tatico("BUY", 7380.0, 7370.0, 7362.0, cvd_delta=500)
        self.assertFalse(r["confirmado"])

    def test_invalidado(self):
        r = gatilho_tatico("BUY", 7360.0, 7370.0, 7362.0, cvd_delta=500)
        self.assertTrue(r.get("invalidado"))


class TestTentativas(unittest.TestCase):
    def test_expirada_conta(self):
        pos = [
            {"data_criacao": "21/12/2026 02:15", "status": "CANCELADA",
             "enviada_plataforma": True, "origem": "ROBO"},
            {"data_criacao": "21/12/2026 10:04", "status": "FECHADA",
             "enviada_plataforma": True, "origem": "ROBO"},
            {"data_criacao": "21/12/2026 10:04", "status": "FECHADA",
             "enviada_plataforma": True, "origem": "EXTRATO"},
            {"data_criacao": "20/12/2026 10:04", "status": "FECHADA",
             "enviada_plataforma": True, "origem": "ROBO"},
        ]
        self.assertEqual(tentativas_do_dia(pos, "21/12/2026"), 2)


class TestEventoHibrido(unittest.TestCase):
    def _evento(self, agora=1000.0):
        return criar_evento_candidato(
            "conta_1", "MESH7", "BUY", 7400.0, 7394.0, 7412.0, 7424.0,
            7400.25, motivo="reclaim", modo="sweep_reclaim",
            cvd_delta=120, agora=agora)

    def test_evento_valido_e_expira_por_tempo(self):
        e = self._evento()
        self.assertTrue(validar_evento(e, 7400.5, agora=1020)["valido"])
        self.assertFalse(validar_evento(e, 7400.5, agora=1031)["valido"])

    def test_evento_morre_se_preco_andou_ou_saiu_da_zona(self):
        e = self._evento()
        self.assertFalse(validar_evento(e, 7401.5, agora=1010)["valido"])
        self.assertFalse(validar_evento(e, 7398.75, agora=1010)["valido"])

    def test_geometria_invalida_nao_nasce(self):
        self.assertIsNone(criar_evento_candidato(
            "c", "MESH7", "BUY", 7400, 7401, 7412, 7424, 7400))

    def test_fila_unica_substitui_e_cooldown_zona(self):
        f = FilaEventoUnico(cooldown_seg=180)
        e1 = self._evento(1000)
        e2 = self._evento(1005)
        self.assertTrue(f.oferecer(e1, agora=1000)["aceito"])
        r = f.oferecer(e2, agora=1005)
        self.assertTrue(r["aceito"])
        self.assertTrue(r["substituido"])
        self.assertIs(f.retirar(agora=1006), e2)
        self.assertFalse(f.oferecer(self._evento(1100), agora=1100)["aceito"])
        self.assertTrue(f.oferecer(self._evento(1190), agora=1190)["aceito"])

    def test_orcamento_gemini_hora_e_dia(self):
        o = OrcamentoGeminiEvento(max_hora=2, max_dia=3)
        self.assertTrue(o.reservar(agora=1000)["pode"])
        self.assertTrue(o.reservar(agora=1010)["pode"])
        self.assertFalse(o.reservar(agora=1020)["pode"])
        self.assertTrue(o.reservar(agora=1000 + 3601)["pode"])
        self.assertFalse(o.reservar(agora=1000 + 7202)["pode"])

    def test_local_aprova_so_mesma_direcao_com_confianca(self):
        e = self._evento()
        ok = interpretar_resposta_local_evento(
            '{"candidato": true, "direcao": "BUY", "confianca": 78, '
            '"motivo": "reclaim no suporte"}', e)
        self.assertTrue(ok["aprovado"])
        contra = interpretar_resposta_local_evento(
            '{"candidato": true, "direcao": "SELL", "confianca": 90, '
            '"motivo": "x"}', e)
        self.assertFalse(contra["aprovado"])
        fraca = interpretar_resposta_local_evento(
            '{"candidato": true, "direcao": "BUY", "confianca": 40, '
            '"motivo": "x"}', e)
        self.assertFalse(fraca["aprovado"])
        self.assertFalse(interpretar_resposta_local_evento("lixo", e)["aprovado"])


if __name__ == "__main__":
    unittest.main()


class TestIncertosQueCongelam(unittest.TestCase):
    def test_replay_e_extrato_nao_congelam_live(self):
        import preditivo as P
        pos = [
            {"execucao_incerta": True, "ambiente": "replay",
             "ativo": "MESH7", "conta_id": "conta_1"},
            {"execucao_incerta": True, "origem": "EXTRATO",
             "ativo": "MESH7", "conta_id": "conta_1"},
            {"execucao_incerta": True, "ambiente": "live",
             "ativo": "MESH7", "conta_id": "conta_1"},
        ]
        self.assertEqual(
            len(P.incertos_que_congelam(pos, "conta_1", "MESH7")), 1)

    def test_tentativas_ignora_replay(self):
        import preditivo as P
        pos = [
            {"data_criacao": "21/12/2026", "status": "CANCELADA",
             "ambiente": "replay"},
            {"data_criacao": "21/12/2026", "status": "CANCELADA",
             "ambiente": "live"},
        ]
        self.assertEqual(P.tentativas_do_dia(pos, "21/12/2026"), 1)
