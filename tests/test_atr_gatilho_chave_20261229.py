"""29/12: ATR do gatilho na chave certa e sem leitura absurda."""
import datetime
import inspect
import unittest

import atr_persistencia
import main_app as app

AGORA = datetime.datetime(2026, 12, 29, 10, 3).timestamp()


def reg(atr, idade=60):
    return {"atr": atr, "ts": AGORA - idade, "timeframe_segundos": 300,
            "ultimo_candle_fim": AGORA - idade}


class TestChaveDoATR(unittest.TestCase):
    def chave(self, store, ativo, contrato):
        return app.chave_atr_vigente(store, ativo, contrato, 300, agora=AGORA)

    def test_fita_na_raiz_atende_o_contrato_da_estacao(self):
        store = {("MES", 300): reg(2.28)}
        chave = self.chave(store, "MESH7", "MESH7")
        self.assertEqual(chave, "MES")
        self.assertEqual(app.atr_do_gatilho(store, chave, 300, agora=AGORA),
                         2.28)

    def test_contrato_completo_fresco_tem_prioridade_e_velho_nao(self):
        store = {("MES", 300): reg(2.28), ("MESH7", 300): reg(3.0)}
        self.assertEqual(self.chave(store, "MESH7", "MESH7"), "MESH7")
        store[("MESH7", 300)] = reg(3.0, idade=5000)
        self.assertEqual(self.chave(store, "MESH7", "MESH7"), "MES")

    def test_win_nunca_herda_a_raiz(self):
        store = {("WIN", 300): reg(250.0)}
        self.assertEqual(self.chave(store, "WING7", "WING27"), "WING27")

    def test_faixa_dinamica_enxerga_o_atr_da_fita(self):
        store = {("MES", 300): reg(2.28)}
        faixa = app.faixa_de_stop_dinamica(
            "MESH7", atr_por_ativo_tf=store, timeframe_segundos=300,
            contrato_estacao="MESH7", agora=AGORA)
        self.assertNotEqual(faixa, app.faixa_de_stop_do_ativo("MESH7"))

    def test_gate_e_dimensionamento_usam_a_chave_vigente(self):
        fonte = inspect.getsource(app)
        self.assertIn("_chave_atr = chave_atr_vigente(", fonte)
        self.assertNotIn("_chave_atr = chave_atr_do_ativo(", fonte)


class TestWinSemRegraDeStopPorATR(unittest.TestCase):
    def test_faixa_do_win_fica_fixa_e_a_do_mes_segue_o_atr(self):
        store = {("WING27", 300): reg(61.0)}
        faixa = app.faixa_de_stop_dinamica(
            "WING27", atr_por_ativo_tf=store, timeframe_segundos=300,
            contrato_estacao="WING27", agora=AGORA)
        self.assertEqual(faixa, app.faixa_de_stop_do_ativo("WING27"))
        self.assertFalse(app.stop_por_atr_vale("WING7"))
        self.assertTrue(app.stop_por_atr_vale("MESH7"))

    def test_gate_do_multiplo_pergunta_antes_de_recusar(self):
        self.assertIn("_ok_mult is False and stop_por_atr_vale(ativo)",
                      inspect.getsource(app))


class TestLeituraAbsurda(unittest.TestCase):
    def pontos(self, precos):
        return [{"plataforma": "profit", "contrato": "WING27",
                 "preco_atual": p, "ts": AGORA - 3600 + 60 * i}
                for i, p in enumerate(precos)]

    def test_um_digito_errado_nao_entra_no_atr(self):
        lidos = atr_persistencia.filtrar_pontos_estacao(
            self.pontos([169600] * 6 + [186510] + [169650] * 6), "WING27",
            agora=AGORA)
        self.assertEqual(len(lidos), 12)
        self.assertLess(max(p["preco"] for p in lidos), 170000)

    def test_movimento_real_fica(self):
        lidos = atr_persistencia.filtrar_pontos_estacao(
            self.pontos([169600, 169300, 169000, 168700, 168400, 168100]),
            "WING27", agora=AGORA)
        self.assertEqual(len(lidos), 6)


if __name__ == "__main__":
    unittest.main()
