"""30/12: sugestao aceita sem ordem nao segura as proximas."""
import sys
import types
import unittest
from unittest import mock

import main_app as app
import profit_boleta as pb
import profit_dom as dom


class TestAceitaSemOrdem(unittest.TestCase):
    def _vencidas(self, sinais, posicoes, agora=10_000.0):
        return app.sinais_aceitos_sem_ordem(
            sinais, posicoes, agora, lambda _c: 600)

    def test_so_solta_a_aceita_sem_ordem_fora_do_prazo(self):
        def s(sid, decisao="ACATOU_COMPRA"):
            return {"id": sid, "decisao": decisao}
        sinais = [s(9_000_000), s(9_100_000), s(9_900_000),
                  s(9_000_001, "EXPIRADO")]
        self.assertEqual(
            self._vencidas(sinais, [{"sinal_id": 9_100_000}]), [9_000_000])

    def test_nao_mexe_no_historico_antigo(self):
        self.assertEqual(self._vencidas(
            [{"id": 1000, "decisao": "ACATOU_VENDA"}], [], 200_000.0), [])

    def test_liberar_marca_e_solta(self):
        classe = next(c for c in vars(app).values() if isinstance(c, type)
                      and "_liberar_sinal_sem_ordem" in vars(c))
        falso = types.SimpleNamespace(sinais_acatados={7}, log=lambda *a: None)
        with mock.patch.object(app, "carregar_posicoes", lambda: []), \
                mock.patch.object(app, "atualizar_decisao_sinal") as marca:
            self.assertTrue(classe._liberar_sinal_sem_ordem(
                falso, 7, "CANCELADO", "x"))
        marca.assert_called_once_with(7, "CANCELADO")
        self.assertEqual(falso.sinais_acatados, set())
        self.assertEqual(falso.sinais_sem_ordem, {7})


class TestAvisoCobrindoABoleta(unittest.TestCase):
    def test_esconde_o_aviso_do_proprio_smc_e_segue(self):
        import os
        visivel = [True]
        gui = types.SimpleNamespace(
            WindowFromPoint=lambda p: 2 if visivel[0] else 1,
            GetAncestor=lambda h, f: h,
            GetWindowLong=lambda h, i: 0,
            GetWindowText=lambda h: "",
            ShowWindow=lambda h, c: visivel.__setitem__(0, False))
        proc = types.SimpleNamespace(GetWindowThreadProcessId=lambda h: (
            0, os.getpid() if h == 2 else -5))
        con = types.SimpleNamespace(
            GA_ROOT=2, GWL_STYLE=-16, WS_CAPTION=0xC00000, SW_HIDE=0)
        with mock.patch.dict(sys.modules, {
                "win32gui": gui, "win32process": proc, "win32con": con}):
            classe = next(c for c in vars(pb).values() if isinstance(c, type)
                          and "_liberar_ponto" in vars(c))
            self.assertEqual(classe._liberar_ponto(None, 1, 10, 10), 1)
        self.assertFalse(visivel[0])


class TestDepoisDoCliqueNaoViraNaoSaiu(unittest.TestCase):
    def test_leitura_que_falha_vira_desconhecido(self):
        falso = types.SimpleNamespace(
            capturador=mock.Mock(), clicador=mock.Mock(), espera=lambda s: 0,
            _tudo=lambda: ({"qtd": (1, 1), "preco": (1, 1), "compra": (1, 1),
                            "venda": (1, 1)}, None, ("1", "100"), []),
            situacao=mock.Mock(side_effect=pb.BoletaBloqueada(["x"])))
        r = dom.ExecutorDom.enviar(falso, "BUY", 100, 1)
        self.assertEqual(r["status"], "desconhecido")


if __name__ == "__main__":
    unittest.main()
