"""Defeitos de risco achados em 28/12: pergunta que virava saída a mercado, e aviso do plano com número que o dimensionamento não pratica."""

import contextlib
import sys
import textwrap
import unittest

from harness import RAIZ, carregar, fonte_do_arquivo, funcao_inteira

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


def _ensaio_de_envio(exigir_trail, trailing_ligado):
    """Roda o envio real do app em MODO TESTE com corretora de mentira."""
    codigo = fonte_do_arquivo()
    chamadas, falhas = [], []

    class Linha:
        def __init__(self, target, **_k):
            self.start = target

    ns = {
        "TRADOVATE_DISPONIVEL": True, "VERSAO_ATUAL": "teste",
        "threading": type("T", (), {"Thread": Linha}),
        "tradovate_auto": __import__("tradovate_auto"),
        "tick_do_ativo": lambda a: 0.25,
        "valor_por_ponto_do_ativo": lambda a: 5.0,
        "drawdown_restante_hoje": lambda: 500.0,
        "contexto_ciclo_atual": lambda: None,
        "definir_contexto_ciclo": lambda c: None,
        "registrar_evento": lambda nome, **k: None,
        "ambiente_da_decisao": lambda **k: "teste",
        "snapshot_parametros_plano": lambda p: {},
        "plano_da_conta_ativa": lambda: {},
        "agregar_resultados_pernas": lambda r: dict(r[-1]) if r else {"ok": False},
        "enviar_relatorio_whatsapp": lambda *a: None,
    }
    for nome in ("_tv_enviar_bracket", "_tv_enviar_bracket_tarefa"):
        exec(textwrap.dedent(funcao_inteira(codigo, nome)), ns)

    class Bot:
        def enviar_ordem_com_atm(self, direcao, entry, stop, alvo, tick, **k):
            chamadas.append(k)
            return {"ok": True}

    class App:
        _tv_enviar_bracket = ns["_tv_enviar_bracket"]
        _tv_enviar_bracket_tarefa = ns["_tv_enviar_bracket_tarefa"]
        advanced_mode = None
        _tv_bot = None

        def _analise_news_do_ativo(self, a):
            return {}

        def _tradovate_preferencia(self, chave):
            return {"dry_run": True, "trailing": trailing_ligado}.get(chave)

        def _tv_conectar(self):
            return Bot()

        def _tv_trava_operacao(self):
            return contextlib.nullcontext()

        def _ruido_ticks_do_ativo(self, a, t):
            return None

        def _marcar_execucao_incerta(self, *a):
            falhas.append(a)

        def log(self, texto):
            pass

        def _chat_feed(self, texto):
            pass

        def after(self, ms, f):
            f()

    App()._tv_enviar_bracket("BUY", 7470.0, 7464.0, 7488.0, 2, ativo="MESH7",
                             exigir_trail=exigir_trail)
    return chamadas, falhas


class TestEnvioChegaNaCorretora(unittest.TestCase):
    """28/12 22:42: a divisão da função de envio perdeu `exigir_trail` e
    nenhuma ordem passava."""

    def test_o_ensaio_chega_ao_ticket_sem_excecao(self):
        for exigir, ligado in ((False, False), (False, True), (True, True)):
            chamadas, falhas = _ensaio_de_envio(exigir, ligado)
            self.assertEqual(falhas, [], (exigir, ligado))
            self.assertEqual(len(chamadas), 1, (exigir, ligado))
            self.assertFalse(chamadas[0]["enviar"])


class TestNoticiaComDataDePublicacao(unittest.TestCase):
    """`_calendar_event_timestamp` tinha sido colada no meio de `_timestamp`."""

    def test_o_evento_com_pubdate_nao_e_descartado(self):
        import news_trading
        xml = ("<events><event><title>CPI y/y</title><country>USD</country>"
               "<pubDate>2026-09-30T12:30:00Z</pubDate><impact>High</impact>"
               "<actual>3.4</actual><forecast>3.2</forecast></event></events>")
        lidos = news_trading.parse_calendar_xml(xml, now=1)
        self.assertEqual(len(lidos), 1)
        self.assertEqual(lidos[0].published_at, 1790771400.0)


class TestAvisoDoPlano(unittest.TestCase):
    def test_diz_o_teto_que_o_dimensionamento_usa(self):
        f = carregar(["avisos_do_plano"])["avisos_do_plano"]
        texto = " ".join(f({"margem": 2000, "risco_pct": 30,
                            "drawdown_maximo": 1000}))
        self.assertIn("US$330.00", texto)
        self.assertNotIn("1.7 stop", texto)


if __name__ == "__main__":
    unittest.main()
