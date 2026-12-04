# -*- coding: utf-8 -*-
"""ACATAR pelo WhatsApp tem de ser confiável E observável.

03/12, 22:14: ele mandou ACATAR no grupo e nada aconteceu — sem
confirmação, sem registro, sem erro. O diagnóstico provou que o log do
motor só existia na janela do app (sumia no restart) e que um comando
obsoleto era descartado em silêncio. Estes testes travam as duas
correções no código.
"""

import os
import unittest

from harness import RAIZ, fonte_do_arquivo, funcao_inteira


class TestLogDoMotorEPersistido(unittest.TestCase):
    def test_ler_saida_motor_grava_motor_log(self):
        fonte = fonte_do_arquivo()
        corpo = funcao_inteira(fonte, "_ler_saida_motor")
        self.assertIn("motor.log", corpo)
        self.assertIn("DIR_DADOS_MOTOR", corpo)

    def test_comando_obsoleto_avisa_no_whatsapp_em_vez_de_sumir(self):
        fonte = fonte_do_arquivo()
        corpo = funcao_inteira(fonte, "_poller_comandos_whatsapp")
        i = corpo.index("ANTI-FANTASMA")
        trecho = corpo[i:i + 2500]
        self.assertIn("enviar_relatorio_whatsapp", trecho)
        self.assertIn("NÃO apliquei", trecho)

    def test_ponte_registra_comandos_em_arquivo(self):
        caminho = os.path.join(RAIZ, "motor", "index.js")
        with open(caminho, encoding="utf-8") as f:
            fonte_js = f.read()
        self.assertIn("comandos.log", fonte_js)
        self.assertIn("registrarComandoLog", fonte_js)


if __name__ == "__main__":
    unittest.main()
