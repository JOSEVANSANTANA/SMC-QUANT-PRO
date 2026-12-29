"""Tela branca / nao responde (28/12 21:49).

Lista monitorada tinha 'Configuracoes' + Profit minimizada; Josevan
removeu as duas e o motor caiu para captura de tela inteira, lendo o
proprio SMC e inventando ticker. Interface fantasmada pelo Windows
durante o ciclo. Estes testes travam: titulo de sistema nunca e
grafico, lista vazia nunca vira tela inteira, fila da UI tem orcamento
de tempo, despejo de log tem teto, Profit minimizada restaura sem foco
quando o checkbox permite.
"""
import unittest

from harness import RAIZ, fonte_do_arquivo, funcao_inteira
import os
MAIN = fonte_do_arquivo()
PLAT = fonte_do_arquivo(os.path.join(RAIZ, "plataforma.py"))


class TestTitulos(unittest.TestCase):
    def test_configuracoes_nao_e_grafico(self):
        ns = {}
        fonte = MAIN
        ini = fonte.index("TITULOS_NAO_GRAFICO = (")
        fim = fonte.index(")\n", ini) + 1
        exec(fonte[ini:fim], ns)
        exec(funcao_inteira(MAIN, "janela_eh_grafico"), ns)
        f = ns["janela_eh_grafico"]
        for titulo in ("Configurações", "Configuracoes", "Settings",
                       "SMC Quant Pro - Trader Institucional AI",
                       "Painel de Licenças", "Nova guia", ""):
            self.assertFalse(f(titulo), titulo)
        for titulo in ("Tradovate - MEU OPERADOR 5M - Google Chrome",
                       "ProfitPro - 5.0.4.51 - Registrado"):
            self.assertTrue(f(titulo), titulo)


class TestSemTelaInteira(unittest.TestCase):
    def test_lista_vazia_nao_vira_tela_inteira(self):
        fonte = MAIN
        self.assertNotIn("return validas or brutas", fonte)
        self.assertNotIn('capturando tela inteira', fonte)
        self.assertIn("sem capturar tela inteira", fonte)

    def test_gate_vazio_nomeia_motivo(self):
        fonte = MAIN
        self.assertIn("Nenhuma janela de gráfico válida", fonte)


class TestInterfaceResponde(unittest.TestCase):
    def test_fila_ui_com_orcamento(self):
        corpo = funcao_inteira(MAIN, "_drain_ui_tasks")
        self.assertIn("_prazo_ui", corpo)
        self.assertNotIn("range(200)", corpo)

    def test_despejo_log_com_teto(self):
        corpo = funcao_inteira(MAIN, "_despejar_lote_log")
        self.assertIn("len(lote) > 100", corpo)


class TestProfitMinimizada(unittest.TestCase):
    def test_restaura_sem_foco_quando_permitido(self):
        fonte = PLAT
        self.assertIn("SW_SHOWNOACTIVATE", fonte)
        corpo = funcao_inteira(PLAT, "preparar_janela")
        self.assertIn("restaurar_se_minimizada", corpo)

    def test_pre_voo_tenta_restaurar_antes_de_desarmar(self):
        fonte = MAIN
        self.assertIn("restaurada sem roubar", fonte)


if __name__ == "__main__":
    unittest.main()


class TestJanelaTravadaNaoCongela(unittest.TestCase):
    def test_titulo_com_timeout(self):
        fonte = PLAT
        self.assertIn("SendMessageTimeoutW", fonte)
        self.assertNotIn("win32gui.GetWindowText", fonte)

    def test_printwindow_com_prazo(self):
        corpo = funcao_inteira(PLAT, "capturar_janela")
        self.assertIn("join(timeout=8)", corpo)
