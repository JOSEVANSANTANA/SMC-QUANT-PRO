"""Defeitos de risco achados em 28/12: pergunta que virava saída a mercado, e aviso do plano com número que o dimensionamento não pratica."""

import sys
import unittest

from harness import RAIZ, carregar

sys.path.insert(0, RAIZ)
from chat_estado import intencao_estado, interpretar_ordem_natural


def _intencao():
    ns = carregar(["interpretar_intencao"], stubs={
        "pedido_de_esquecer": lambda t: (False, None),
        "extrair_licao": lambda t: None,
        "interpretar_configuracao": lambda t: None,
        "pergunta_sobre_configuracao": lambda t: False,
        "fala_de_replay": lambda t: False,
        "_intencao_estado": intencao_estado,
        "_ordem_natural": interpretar_ordem_natural,
        "plataforma": type("P", (), {"E_MACOS": False})()})
    return ns["interpretar_intencao"]


DESTRUTIVAS = ("CANCELAR", "SAIR_EM_MERCADO")


class TestPerguntaNaoEOrdem(unittest.TestCase):
    def test_as_frases_de_07_09_nao_mexem_na_plataforma(self):
        f = _intencao()
        for frase in (
                "por que Você cancelou minha ordem que estava na plataforma",
                "eu não quero que envie ordem para cancelar na plataforma eu te "
                "perguntei porque você Cancelou",
                "você está mentindo porque mesmo assim eu tinha uma outra ordem "
                "em Mc lv6 que está pendente você disse que enviou para cancelar "
                "tá tudo errado",
                "por que você fechou minha operação?",
                "não era para fechar a posição",
                "devo sair da operação?",
                "não cancele as ordens"):
            self.assertEqual(f(frase), "NAO_E_ORDEM", frase)

    def test_ordem_continua_sendo_ordem(self):
        f = _intencao()
        for frase in ("cancele todas as ordens", "cancela tudo", "cancelar",
                      "sair em mkt & cxl", "sair de todas as posições",
                      "zera tudo agora", "fecha a operação",
                      "pode cancelar a ordem pendente",
                      "cancele as ordens pendentes, eu já fechei na mão"):
            self.assertIn(f(frase), DESTRUTIVAS, frase)


class TestAvisoDoPlano(unittest.TestCase):
    def test_diz_o_teto_que_o_dimensionamento_usa(self):
        f = carregar(["avisos_do_plano"])["avisos_do_plano"]
        texto = " ".join(f({"margem": 2000, "risco_pct": 30,
                            "drawdown_maximo": 1000}))
        self.assertIn("US$330.00", texto)
        self.assertNotIn("1.7 stop", texto)


if __name__ == "__main__":
    unittest.main()
