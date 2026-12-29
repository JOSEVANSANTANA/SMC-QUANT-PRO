"""SuperDOM: localizar o rodape e nunca clicar na conta errada."""
import unittest

import profit_boleta as pb
import profit_dom as dom

LARANJA, VERMELHO, FUNDO = (255, 170, 0), (210, 30, 30), (240, 240, 240)


def tela(dy=0):
    return pb.imagem_sintetica(1920, 1032, FUNDO, [
        (1655, 868 + dy, 1715, 886 + dy, LARANJA),
        (1720, 868 + dy, 1780, 886 + dy, LARANJA),
        (1786, 868 + dy, 1846, 886 + dy, VERMELHO)])


def boleta(**kw):
    base = dict(conta_rotulo="Sim 70237203 - Josevan", posicao_qtd=0, ordens=[])
    base.update(kw)
    return pb.LeituraBoleta(**base)


class TestLocalizar(unittest.TestCase):
    def test_pontos_acompanham_o_rodape(self):
        for dy in (0, -24):
            p = dom.localizar_dom(tela(dy))
            self.assertEqual(p["compra"][1], 877 + dy)
            self.assertEqual(p["preco"][1], 877 + dy + dom.DY_PRECO)
            self.assertGreater(p["zerar"][0], p["compra"][0])

    def test_botoes_cortados_pela_escada(self):
        cortada = pb.imagem_sintetica(1920, 1032, FUNDO, [
            (1654, 876, 1714, 888, LARANJA), (1720, 876, 1780, 888, LARANJA),
            (1786, 876, 1846, 888, VERMELHO)])
        p = dom.localizar_dom(cortada)
        self.assertEqual(p["compra"][1], 882)
        self.assertEqual(p["preco"][1], 879 + dom.DY_PRECO)

    def test_sem_rodape_bloqueia(self):
        with self.assertRaises(pb.BoletaBloqueada):
            dom.localizar_dom(pb.imagem_sintetica(1920, 1032, FUNDO, []))


class TestCampos(unittest.TestCase):
    def test_le_quantidade_e_preco(self):
        self.assertEqual(dom.ler_campos("Qtd [1\nPreço 169.445"),
                         ("1", "169445"))
        self.assertEqual(dom.ler_campos(""), ("", ""))


class TestTravas(unittest.TestCase):
    def motivos(self, conta_dom="Sim 70237203", **kw):
        return dom.motivos_para_nao_enviar(
            conta_dom, boleta(**kw), "70237203", "prova smc 100",
            "Estrat. prova smc 100")

    def test_tudo_certo(self):
        self.assertEqual(self.motivos(), [])

    def test_linha_oculta_envia_e_sem_estrategia_nao(self):
        args = ("Sim 70237203", boleta(), "70237203", "prova smc 100")
        self.assertEqual(dom.motivos_para_nao_enviar(*args, ""), [])
        self.assertTrue(dom.motivos_para_nao_enviar(
            *args, "Estrat. <Nenhuma Estrategia>"))

    def test_superdom_na_conta_real_nao_envia(self):
        self.assertTrue(self.motivos("2930144 JOSEVAN CERQUEI"))

    def test_posicao_ou_ordem_aberta_nao_envia(self):
        self.assertTrue(self.motivos(posicao_qtd=3))
        self.assertTrue(self.motivos(posicao_qtd=None))
        self.assertTrue(self.motivos(ordens=[{"status": "trabalhando"}]))

    def test_zerar_so_com_uma_ordem_e_zerado(self):
        uma = [{"status": "trabalhando"}]
        self.assertTrue(dom.pode_zerar(boleta(ordens=uma), "70237203",
                                       "Sim 70237203"))
        self.assertFalse(dom.pode_zerar(boleta(ordens=uma * 2), "70237203",
                                        "Sim 70237203"))
        self.assertFalse(dom.pode_zerar(boleta(ordens=uma, posicao_qtd=1),
                                        "70237203", "Sim 70237203"))
        self.assertFalse(dom.pode_zerar(boleta(ordens=uma), "70237203",
                                        "2930144"))



class TestPrecoDaLimitada(unittest.TestCase):
    def test_zona_abaixo_na_compra_e_acima_na_venda(self):
        self.assertTrue(dom.preco_permite_limitada(
            "BUY", 170000, 169750, 169250)[0])
        self.assertTrue(dom.preco_permite_limitada(
            "SELL", 169500, 169750, 170250)[0])

    def test_nunca_vira_mercado_nem_entra_invalidado(self):
        self.assertFalse(dom.preco_permite_limitada(
            "BUY", 169500, 169750, 169250)[0])
        self.assertFalse(dom.preco_permite_limitada(
            "BUY", 169200, 169100, 169250)[0])
        self.assertFalse(dom.preco_permite_limitada(
            "BUY", None, 169750, 169250)[0])


class TestVigiaDaOrdem(unittest.TestCase):
    ORDEM = {"id": 1, "ordem_dom": True, "status": "PENDENTE",
             "direcao": "BUY", "ativo": "WING27", "entry": 169750.0,
             "stop": 169250.0, "conta_id": "c"}

    def vigiar(self, situacao, cancelou=True, **ordem):
        import time
        from unittest import mock
        import main_app as app
        classe = next(c for c in vars(app).values() if isinstance(c, type)
                      and "_vigiar_uma_ordem_dom" in vars(c))
        diario = [dict(self.ORDEM, ts_criacao=time.time(), **ordem)]
        executor = mock.Mock()
        executor.situacao.return_value = situacao
        executor.cancelar.return_value = cancelou
        falso = mock.Mock()
        falso._executor_profit_dom.return_value = executor
        falso._preco_por_estacao = {}
        with mock.patch.object(app, "carregar_posicoes",
                               lambda: [dict(p) for p in diario]), \
                mock.patch.object(app, "salvar_posicoes",
                                  lambda l: diario.__setitem__(slice(None), l)), \
                mock.patch.object(app, "carregar_contas", lambda: [
                    {"id": "c", "plano_trading": {"timeout_acatar_min": 10}}]):
            classe._vigiar_uma_ordem_dom(falso, dict(diario[0]))
        return diario[0], executor

    def aberta(self, **kw):
        base = {"conta_ok": True, "posicao": 0, "abertas": 1}
        base.update(kw)
        return base

    def test_dentro_do_prazo_nao_cancela(self):
        ordem, executor = self.vigiar(self.aberta())
        self.assertEqual(ordem["status"], "PENDENTE")
        executor.cancelar.assert_not_called()

    def test_prazo_vencido_cancela(self):
        ordem, _ = self.vigiar(self.aberta(), cancelar_dom=None)
        ordem["ts_criacao"] = 0
        import time
        ordem2, executor = self.vigiar(self.aberta(), cancelar_dom="prazo")
        executor.cancelar.assert_called_once()
        self.assertEqual(ordem2["status"], "CANCELADA")

    def test_executada_vira_aberta(self):
        ordem, executor = self.vigiar(self.aberta(posicao=1, abertas=0))
        self.assertEqual((ordem["status"], ordem["execucao"]),
                         ("ABERTA", "CONFIRMADA"))
        executor.cancelar.assert_not_called()

    def test_sem_certeza_mantem_pendente(self):
        ordem, _ = self.vigiar(self.aberta(), cancelou=False,
                               cancelar_dom="invalidado")
        self.assertEqual(ordem["status"], "PENDENTE")
        ordem, executor = self.vigiar(self.aberta(posicao=None),
                                      cancelar_dom="invalidado")
        executor.cancelar.assert_not_called()


class TestEscreverNoCampo(unittest.TestCase):
    def escrever(self, classe):
        import sys
        from unittest import mock
        gui = mock.Mock()
        gui.GetForegroundWindow.return_value = 1
        gui.GetWindowText.return_value = "ProfitPro"
        gui.GetWindowRect.return_value = (0, 0, 1920, 1032)
        gui.GetWindowPlacement.return_value = (0, 1)
        gui.GetClassName.return_value = classe
        with mock.patch.dict(sys.modules, {"win32gui": gui}), \
                mock.patch("ctypes.windll", create=True) as windll:
            pb.ClicadorWin32().escrever(1750, 952, "170650")
        return windll.user32.SendMessageW.call_args_list

    def test_apaga_e_escreve_no_campo(self):
        chamadas = self.escrever("TNelogicaSpin")
        escrito = "".join(chr(c.args[2]) for c in chamadas
                          if c.args[1] == 0x0102 and c.args[2] != 8)
        self.assertEqual(escrito, "170650")

    def test_nao_escreve_em_outra_coisa(self):
        with self.assertRaises(pb.BoletaBloqueada):
            self.escrever("TGradientPanel")

if __name__ == "__main__":
    unittest.main()
