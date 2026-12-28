"""28/12/2026: Profit armado desde 15h58, nenhum envio.

Ciclos Profit: HOLD 50% e 45%, tres SELL 71/68/60% descartados por stop
de 11, 20 e 35 ticks, abaixo do piso WIN de 50 ticks. Causa: a instrucao
de escala do prompt usava est["ultimo_ativo"], chave que nunca era gravada,
e caia no ativo global da janela principal, MESH7. A leitura do WING27
recebia a regua do MES (12-60 ticks) e o validador cobrava a do WIN
(50-400 ticks). Regua dita e regua cobrada tem de ser a mesma.
"""

import unittest

from harness import carregar, fonte_do_arquivo


def _ns():
    return carregar(
        ["_instrucao_de_escala_do_stop", "faixa_de_stop_efetiva",
         "faixa_de_stop_do_ativo", "FAIXA_TICKS_STOP",
         "avaliar_tamanho_do_stop"],
        stubs={"tick_do_ativo": lambda a: (
            5.0 if str(a).upper().startswith(("WIN", "IND")) else 0.25),
               "plano_da_conta_ativa": lambda: {"min_ticks_stop": 8}})


class TestEscalaStopProfit(unittest.TestCase):

    def test_instrucao_wing27_diz_faixa_do_win(self):
        ns = _ns()
        texto = ns["_instrucao_de_escala_do_stop"](
            "WING27", plano={"min_ticks_stop": 8})
        self.assertIn("WING27", texto)
        self.assertIn("50 e 400 ticks", texto)
        self.assertIn("250 a 2000 pontos", texto)

    def test_stop_de_35_ticks_continua_recusado(self):
        ns = _ns()
        ok, ticks, _motivo = ns["avaliar_tamanho_do_stop"](
            169325, 169500, "WING27",
            faixa=ns["faixa_de_stop_efetiva"](
                "WING27", plano={"min_ticks_stop": 8}))
        self.assertFalse(ok)
        self.assertEqual(ticks, 35)

    def test_prompt_usa_ativo_da_estacao(self):
        fonte = fonte_do_arquivo()
        self.assertIn("_ctx_escala.ativo_esperado", fonte)
        self.assertIn('est["ultimo_ativo"] = ativo', fonte)
        self.assertIn('"ultimo_ativo": None', fonte)


if __name__ == "__main__":
    unittest.main()
