"""29/12: WIN nunca pela Tradovate; Profit na frente e clique certo."""
import sys
import time
import types
import unittest
from unittest import mock

import main_app as app
import profit_boleta as pb


def classe_do_app():
    return next(c for c in vars(app).values() if isinstance(c, type)
                and "_tv_enviar_bracket" in vars(c))


class TestWinNuncaPelaTradovate(unittest.TestCase):
    def test_recusa_antes_de_qualquer_passo(self):
        falso = mock.Mock()
        with mock.patch.object(app, "TRADOVATE_DISPONIVEL", True):
            classe_do_app()._tv_enviar_bracket(
                falso, "BUY", 169750.0, 169250.0, 170750.0, 3, ativo="WING7")
        falso._analise_news_do_ativo.assert_not_called()
        falso._marcar_ordem_na_corretora.assert_not_called()
        self.assertIn("B3", falso.log.call_args.args[0])


class TestAcatarNoProfit(unittest.TestCase):
    SINAL = {"id": 7, "ativo": "WING7", "entry": 169750.0, "stop": 169250.0,
             "tp1": 170750.0, "tp2": 170750.0}

    def chamar(self, preco, habilitado=True):
        falso = mock.Mock()
        falso._profit_cfg_migrada.return_value = {
            "profit_envio": {"habilitado": habilitado}}
        falso._preco_por_estacao = {"est": (preco, time.time())}
        ctx = types.SimpleNamespace(estacao_id="est", conta_id="c", plano={})
        with mock.patch.object(app, "gate_envio_profit",
                               return_value=(True, None)):
            tratou = classe_do_app()._acatar_no_profit(
                falso, self.SINAL, "BUY", {"contratos": 3}, ctx)
        return tratou, falso._enviar_profit_automatico

    def test_perto_da_entrada_envia_pela_boleta(self):
        tratou, envio = self.chamar(169760.0)
        self.assertTrue(tratou)
        envio.assert_called_once()

    def test_limitada_que_executaria_na_hora_nao_envia(self):
        tratou, envio = self.chamar(169600.0)
        self.assertTrue(tratou)
        envio.assert_not_called()

    def test_envio_desligado_diz_o_motivo_e_nao_vai_a_tradovate(self):
        tratou, envio = self.chamar(169760.0, habilitado=False)
        self.assertTrue(tratou)
        envio.assert_not_called()


class TestCliqueNaTela(unittest.TestCase):
    def clicar(self, rect, maximizada):
        gui = mock.Mock()
        gui.GetForegroundWindow.return_value = 1
        gui.GetWindowText.return_value = "ProfitPro"
        gui.GetWindowRect.return_value = rect
        gui.GetWindowPlacement.return_value = (0, 3 if maximizada else 1)
        with mock.patch.dict(sys.modules, {"win32gui": gui}), \
                mock.patch("ctypes.windll", create=True) as windll:
            windll.user32.GetSystemMetrics.return_value = 4
            pb.ClicadorWin32().clicar(1174, 728)
        return windll.user32.SetCursorPos.call_args.args

    def test_maximizada_e_normal_no_canto(self):
        self.assertEqual(self.clicar((-8, -8, 1928, 1040), True), (1174, 728))
        self.assertEqual(self.clicar((0, 0, 1920, 1032), False), (1174, 728))

    def test_janela_fora_do_canto(self):
        self.assertEqual(self.clicar((100, 50, 2020, 1082), False),
                         (1274, 778))


class TestEnvioTrazOProfit(unittest.TestCase):
    def test_devolve_a_janela_mesmo_quando_bloqueia(self):
        capturador = mock.Mock()
        capturador.trazer_para_frente.return_value = 99
        executor = types.SimpleNamespace(
            capturador=capturador,
            _enviar_intencao=mock.Mock(side_effect=pb.BoletaBloqueada(["x"])))
        with self.assertRaises(pb.BoletaBloqueada):
            pb.ExecutorBoleta.enviar_intencao(executor, object())
        capturador.devolver.assert_called_once_with(99)


if __name__ == "__main__":
    unittest.main()
