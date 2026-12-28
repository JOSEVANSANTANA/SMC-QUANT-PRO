"""Performance + Ligar com pre-voo + aba Plataformas (28/12/2026).

Auditorias de 28/12 mediram: HUD redesenhando a 35 ms mesmo oculto
(~35% de um nucleo na UI), fila da UI a 16 ms, log linha a linha na
tela e abrindo/fechando arquivo por linha, positions_db de 316 KB
reescrito com indent+fsync, deepcopy de config na telemetria de 2 s
e CDP sincrono na thread da UI. E o pedido: botao Ligar simples que
testa e ativa, config de plataforma numa aba so.

Estes testes travam cada correcao sem abrir janela e sem ordem real.
"""
import ast
import json
import os
import tempfile
import threading
import time
import unittest

from harness import RAIZ, carregar, fonte_do_arquivo, funcao_inteira

import pre_voo_ligar as pre


class TestPreVooEstados(unittest.TestCase):
    def test_tudo_ok_liga(self):
        v = pre.avaliar_pre_voo([
            {"nome": "Node", "ok": True, "motivo": "ok", "base": True},
            {"nome": "Profit", "ok": True, "motivo": "portoes verdes",
             "plataforma": "profit"}])
        self.assertEqual(v["estado"], "LIGADO")
        self.assertEqual(v["desarmar"], [])

    def test_falha_profit_desarma_so_profit_e_sobe_parcial(self):
        v = pre.avaliar_pre_voo([
            {"nome": "Tradovate", "ok": True, "motivo": "CDP ok",
             "plataforma": "tradovate"},
            {"nome": "Profit", "ok": False, "motivo": "calibracao",
             "plataforma": "profit"}])
        self.assertEqual(v["estado"], "LIGADO PARCIAL")
        self.assertEqual(v["desarmar"], ["profit"])
        self.assertIn("calibracao", v["resumo"])

    def test_falha_de_base_nao_sobe(self):
        v = pre.avaliar_pre_voo([
            {"nome": "Node", "ok": False, "motivo": "sem node",
             "base": True},
            {"nome": "Profit", "ok": False, "motivo": "portao",
             "plataforma": "profit"}])
        self.assertEqual(v["estado"], "FALHOU")
        self.assertIn("Node: sem node", v["resumo"])

    def test_aviso_nao_parcializa(self):
        # Fora do horario / envio desligado de proposito nao e falha.
        v = pre.avaliar_pre_voo([
            {"nome": "Horario", "ok": True, "motivo": "fora da janela",
             "base": True, "nivel": "aviso"},
            {"nome": "Profit", "ok": True, "motivo": "sugestao",
             "plataforma": "profit", "nivel": "aviso"}])
        self.assertEqual(v["estado"], "LIGADO")

    def test_risco_zero_nao_arma(self):
        ok, faltas = pre.risco_do_plano_ok({"margem": 0, "risco_pct": 0})
        self.assertFalse(ok)
        self.assertTrue(faltas)
        ok, _ = pre.risco_do_plano_ok(
            {"margem": 1000, "risco_pct": 1, "drawdown_maximo": 500,
             "max_contratos": 3})
        self.assertTrue(ok)

    def test_textos_dos_estados(self):
        for estado in ("DESLIGADO", "TESTANDO", "LIGADO",
                       "LIGADO PARCIAL", "FALHOU"):
            self.assertIn(estado.split()[0],
                          pre.texto_botao(estado, "motivo x")
                          .replace("LIGAR MOTOR", "DESLIGADO"))


class TestPositionsDb(unittest.TestCase):
    def _ns(self, tmp):
        return carregar(
            ["salvar_posicoes"],
            stubs={"pasta_dados_usuario": lambda: tmp,
                   "threading": threading})

    def test_sem_indent_e_so_grava_se_mudou(self):
        with tempfile.TemporaryDirectory() as tmp:
            ns = self._ns(tmp)
            caminho = os.path.join(tmp, "positions_db.json")
            lista = [{"id": 1, "ativo": "MESH7", "status": "ABERTA"}]
            ns["salvar_posicoes"](lista)
            with open(caminho, encoding="utf-8") as f:
                conteudo = f.read()
            self.assertNotIn("\n  ", conteudo)
            self.assertEqual(json.loads(conteudo), lista)
            mtime = os.stat(caminho).st_mtime_ns
            time.sleep(0.02)
            ns["salvar_posicoes"](list(lista))
            self.assertEqual(os.stat(caminho).st_mtime_ns, mtime,
                             "conteudo igual nao reescreve o arquivo")
            ns["salvar_posicoes"](lista + [{"id": 2}])
            self.assertNotEqual(os.stat(caminho).st_mtime_ns, mtime)
            os.remove(caminho)
            ns["salvar_posicoes"](lista + [{"id": 2}])
            self.assertTrue(os.path.exists(caminho),
                            "arquivo sumido e regravado mesmo igual")


class TestConfigLeitura(unittest.TestCase):
    def test_leitura_sem_copia_e_config_com_copia(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "config_smc.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"tradovate": {"auto_ativo": True}}, f)
            ns = carregar(
                ["_ler_json_cache", "carregar_config",
                 "carregar_config_leitura"],
                stubs={"pasta_dados_usuario": lambda: tmp,
                       "copy": __import__("copy")})
            leitura = ns["carregar_config_leitura"]()
            self.assertTrue(leitura["tradovate"]["auto_ativo"])
            copia = ns["carregar_config"]()
            copia["tradovate"]["auto_ativo"] = False
            self.assertTrue(
                ns["carregar_config_leitura"]()["tradovate"]
                ["auto_ativo"],
                "quem escreve na copia nao suja o cache")


class TestLogArquivoAberto(unittest.TestCase):
    def test_handle_unico_e_rotacao(self):
        with tempfile.TemporaryDirectory() as tmp:
            ns = carregar(
                ["_fechar_log_app", "_rotacionar_log_app",
                 "gravar_log_app"],
                stubs={"pasta_dados_usuario": lambda: tmp,
                       "threading": threading})
            ns["gravar_log_app"]("linha um")
            fh = ns["_log_app_fh"]
            self.assertIsNotNone(fh)
            ns["gravar_log_app"]("linha dois")
            self.assertIs(ns["_log_app_fh"], fh,
                          "nao abre/fecha por linha")
            caminho = os.path.join(tmp, "logs", "app.log")
            with open(caminho, encoding="utf-8") as f:
                texto = f.read()
            self.assertIn("linha um", texto)
            self.assertIn("linha dois", texto)
            # Rotacao conferida a cada 50 linhas pelo tamanho acumulado.
            ns["LOG_APP_MAX_BYTES"] = 10
            ns["_log_app_linhas"] = 49
            ns["gravar_log_app"]("linha tres rotaciona")
            self.assertTrue(os.path.exists(caminho + ".1"))
            ns["_fechar_log_app"]()


class TestHudPausaOculto(unittest.TestCase):
    def test_visibilidade(self):
        ns = carregar(["_hud_visivel"],
                      caminho=os.path.join(RAIZ, "tiger_hud.py"))

        class Topo:
            def __init__(self, estado):
                self._estado = estado

            def state(self):
                return self._estado

        class Widget:
            def __init__(self, viewable, estado="normal"):
                self._v, self._t = viewable, Topo(estado)

            def winfo_viewable(self):
                return self._v

            def winfo_toplevel(self):
                return self._t

        self.assertTrue(ns["_hud_visivel"](Widget(True)))
        self.assertFalse(ns["_hud_visivel"](Widget(False)))
        self.assertFalse(ns["_hud_visivel"](Widget(True, "iconic")))

    def test_cadencia_100ms_sem_35(self):
        with open(os.path.join(RAIZ, "tiger_hud.py"),
                  encoding="utf-8") as f:
            fonte = f.read()
        self.assertNotIn("after(35", fonte)
        self.assertEqual(fonte.count("100 if visivel else 500"), 2)


class TestEstruturaPerfELigar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fonte = fonte_do_arquivo()

    def test_fila_ui_50ms_e_log_em_lote(self):
        self.assertNotIn("after(16, self._drain_ui_tasks)", self.fonte)
        self.assertIn("after(50, self._drain_ui_tasks)", self.fonte)
        log = funcao_inteira(self.fonte, "log")
        self.assertIn("_lote_log", log)
        self.assertIn("after(250, self._despejar_lote_log)", log)

    def test_cdp_fora_da_ui_com_coalescencia(self):
        for nome in ("_loop_drenar_fluxo", "_loop_reconciliar_extrato"):
            corpo = funcao_inteira(self.fonte, nome)
            self.assertIn("threading.Thread", corpo, nome)
            self.assertIn("_em_andamento", corpo, nome)

    def test_telemetria_sem_deepcopy(self):
        for nome in ("_alimentar_grafico_do_orbe",
                     "_atualizar_telemetria_hud_embutido",
                     "_tradovate_preferencia"):
            corpo = funcao_inteira(self.fonte, nome)
            self.assertIn("carregar_config_leitura()", corpo, nome)
            self.assertNotIn("carregar_config()", corpo, nome)

    def test_pre_voo_reaproveita_testes_sem_ordem_real(self):
        corpo = funcao_inteira(self.fonte, "_thread_pre_voo_e_iniciar")
        self.assertIn("botao_profit_ligado", corpo)
        self.assertIn("_profit_boleta_estado", corpo)
        self.assertIn("_tv_conectar", corpo)
        self.assertIn("ler_campo_por_rotulo", corpo)
        self.assertIn("_desarmar_envio_plataforma", corpo)
        for proibido in ("enviar_ordem", "_tv_ensaio_de_ordem",
                         "sair_em_mercado_e_cancelar"):
            self.assertNotIn(proibido, corpo,
                             "pre-voo nao pode mandar ordem: " + proibido)

    def test_estados_nomeados_no_botao(self):
        corpo = funcao_inteira(self.fonte, "_definir_estado_ligar")
        for estado in ("DESLIGADO", "TESTANDO", "LIGADO",
                       "LIGADO PARCIAL", "FALHOU"):
            self.assertIn(estado, corpo)

    def test_um_checkbox_tradovate_so(self):
        # Antes: Estacoes + Configuracoes, dois checkboxes, mesma var.
        self.assertEqual(self.fonte.count("variable=self.tv_auto_var"), 1)

    def test_aba_plataformas_reune_sem_mudar_chaves(self):
        self.assertIn('self.tabview.add("🧭 Plataformas")', self.fonte)
        corpo = funcao_inteira(self.fonte, "_montar_tab_plataformas")
        self.assertIn("_montar_envio_plataformas", corpo)
        self.assertIn("_recarregar_estacoes_ui", corpo)
        self.assertIn("_montar_tab_contas_multi", corpo)
        # Mesmas chaves de sempre: horario e envio nao ganharam nome novo.
        self.assertIn('"hora_inicio"', self.fonte)
        self.assertIn('"envio_plataformas"', self.fonte)


if __name__ == "__main__":
    unittest.main(verbosity=2)
