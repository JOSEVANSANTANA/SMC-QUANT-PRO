"""29/12: seletor de conta solto, leve, e alertas do fim do dia."""
import inspect
import time
import types
import unittest
from unittest import mock

import main_app as app
import profit_dom as dom


class TestContextoNaoVaza(unittest.TestCase):
    def test_volta_ao_que_era_mesmo_com_erro(self):
        app.definir_contexto_ciclo(None)

        @app.preserva_contexto
        def acatar():
            app.definir_contexto_ciclo("conta do sinal")
            raise ValueError("x")

        with self.assertRaises(ValueError):
            acatar()
        self.assertIsNone(app.contexto_ciclo_atual())

    def test_o_acatar_esta_protegido(self):
        classe = next(c for c in vars(app).values() if isinstance(c, type)
                      and "_registrar_decisao" in vars(c))
        self.assertTrue(hasattr(classe._registrar_decisao, "__wrapped__"))


class TestContaSelecionadaLeve(unittest.TestCase):
    CFG = {"contas": [{"id": "a"}, {"id": "b"}], "conta_editor_plano": "b"}

    def test_nao_copia_nem_migra_o_config(self):
        with mock.patch.object(app, "carregar_config_leitura",
                               lambda: self.CFG), \
                mock.patch.object(app, "carregar_contas",
                                  side_effect=AssertionError("pesado")), \
                mock.patch.object(app, "carregar_config",
                                  side_effect=AssertionError("pesado")):
            inicio = time.time()
            for _ in range(2000):
                self.assertEqual(app.conta_editor_id(), "b")
        self.assertLess(time.time() - inicio, 2.0)


class TestStopQueNaoExecutou(unittest.TestCase):
    def test_reconhece_a_posicao_que_dei_como_encerrada(self):
        lista = [{"origem": "ROBO", "status": "FECHADA", "pnl_final": -100,
                  "data_fechamento": time.strftime('%d/%m/%Y %H:%M'),
                  "ativo": "MESH7", "direcao": "SELL", "entry": 7453.5}]
        self.assertTrue(app.stop_dado_como_executado(
            lista, "MESH7", "SELL", 7453.5))
        self.assertFalse(app.stop_dado_como_executado(
            lista, "MESH7", "BUY", 7453.5))


class TestVigiaDoProfit(unittest.TestCase):
    def test_restaura_a_janela_antes_de_ler(self):
        capturador = mock.Mock()
        falso = types.SimpleNamespace(
            capturador=capturador, conta="1",
            _boleta=lambda: (None, None, types.SimpleNamespace(
                conta_rotulo="1", posicao_qtd=0, ordens=[])))
        dom.ExecutorDom.situacao(falso)
        capturador.restaurar_sem_foco.assert_called_once()

    def test_falha_do_vigia_vira_aviso(self):
        classe = next(c for c in vars(app).values() if isinstance(c, type)
                      and "_vigiar_ordens_dom" in vars(c))
        falso = mock.Mock()
        falso._aviso_vigia_dom = 0.0
        falso._vigiar_uma_ordem_dom.side_effect = RuntimeError("minimizado")
        with mock.patch.object(app, "carregar_posicoes", lambda: [
                {"ordem_dom": True, "status": "PENDENTE"}]):
            self.assertEqual(classe._vigiar_ordens_dom(falso), 0)
        falso._chat_feed.assert_called_once()


if __name__ == "__main__":
    unittest.main()
