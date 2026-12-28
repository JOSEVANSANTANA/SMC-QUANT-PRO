"""Horario programado sobrevive a abrir/fechar (28/12/2026).

Josevan programou 19:55-19:00 e a abertura voltou para 17:00.
Causa: copia velha da tela/config regravada por cima ao sair do
campo, clicar Ligar ou salvar outra coisa. Regra travada aqui:
salvamento comum nunca muda hora_inicio/hora_fim; so edicao
explicita (permitir_horario=True) muda. Sessao das contas e
espelho do global, nunca fonte propria.
"""
import ast
import copy
import json
import os
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
import estacoes  # noqa: E402


def _carregar_funcoes_config(caminho_config):
    with open(os.path.join(RAIZ, "main_app.py"),
              encoding="utf-8") as f:
        fonte = f.read()
    arvore = ast.parse(fonte)
    nomes = {"_ler_json_cache", "carregar_config",
             "_aplicar_fonte_unica_horario_global",
             "_horario_tela_foi_editado", "salvar_config"}
    nos = [n for n in arvore.body
           if isinstance(n, ast.FunctionDef) and n.name in nomes]
    assert {n.name for n in nos} == nomes, {n.name for n in nos}
    ns = {"os": os, "json": json, "copy": copy,
          "CONFIG_FILE": caminho_config, "_cache_json": {}}
    exec(compile(ast.Module(body=nos, type_ignores=[]),
                 "main_app.py", "exec"), ns)
    return ns, fonte


class TestHorarioPreservado(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="smc_horario_")
        self.caminho = os.path.join(self.tmp, "config_smc.json")
        self.ns, self.fonte = _carregar_funcoes_config(self.caminho)
        self.salvar = self.ns["salvar_config"]
        self.carregar = self.ns["carregar_config"]
        # Josevan programou 19:55-19:00; espelho ainda velho 17:00.
        self.salvar({
            "hora_inicio": "19:55", "hora_fim": "19:00",
            "contas": [{"id": "conta_1", "plataforma": "tradovate",
                        "sessao": {"inicio": "19:55", "fim": "17:00"}},
                       {"id": "conta_b3_profit", "plataforma": "profit",
                        "sessao": {"inicio": "19:55", "fim": "17:00"}}],
            "estacoes": [],
        }, permitir_horario=True)

    def _assert_global(self, ini="19:55", fim="19:00"):
        cfg = self.carregar()
        self.assertEqual((cfg["hora_inicio"], cfg["hora_fim"]),
                         (ini, fim))
        for conta in cfg["contas"]:
            self.assertEqual(
                (conta["sessao"]["inicio"], conta["sessao"]["fim"]),
                (ini, fim), conta["id"])
        return cfg

    def test_abrir_fechar_preserva_1900(self):
        self._assert_global()
        for _ in range(3):  # abrir, migrar, salvar parcial, fechar
            cfg = self.carregar()
            migrada = estacoes.migrar_config(cfg)
            self.salvar({"contas": migrada["contas"],
                         "estacoes": migrada["estacoes"],
                         "profit_envio": migrada.get("profit_envio"),
                         "envio_plataformas":
                             migrada.get("envio_plataformas")})
            self._assert_global()

    def test_copia_velha_nunca_sobrescreve(self):
        velha = self.carregar()
        velha["hora_fim"] = "17:00"
        for conta in velha["contas"]:
            conta["sessao"]["fim"] = "17:00"
        # Salvar parcial com horario velho, sem permissao explicita.
        self.salvar({"hora_inicio": "19:55", "hora_fim": "17:00",
                     "contas": velha["contas"]})
        self._assert_global()
        # Dicionario inteiro velho com substituir=True idem.
        self.salvar(velha, substituir=True)
        self._assert_global()
        # Salvar outra coisa qualquer idem.
        self.salvar({"intervalo_minutos": 1})
        self._assert_global()

    def test_edicao_explicita_muda_e_depois_preserva(self):
        self.salvar({"hora_inicio": "19:55", "hora_fim": "18:30"},
                    permitir_horario=True)
        self._assert_global("19:55", "18:30")
        cfg = estacoes.migrar_config(self.carregar())
        self.salvar({"contas": cfg["contas"]})
        self._assert_global("19:55", "18:30")

    def test_campo_nao_editado_nao_e_edicao(self):
        editado = self.ns["_horario_tela_foi_editado"]
        self.assertFalse(editado(("19:55", "17:00"),
                                 ("19:55", "17:00")))
        self.assertTrue(editado(("19:55", "17:00"),
                                ("19:55", "19:00")))

    def test_sem_topo_espelho_vence_padrao(self):
        cfg = {"contas": [{"id": "conta_1",
                           "sessao": {"inicio": "19:55",
                                      "fim": "19:00"}}]}
        global_ = estacoes.horario_global(cfg)
        self.assertEqual((global_["inicio"], global_["fim"]),
                         ("19:55", "19:00"))

    def test_tela_e_ligar_nao_regravam_copia_velha(self):
        self.assertIn("self._horario_global_exibido", self.fonte)
        i = self.fonte.index("def _gravar_horario_global")
        corpo = self.fonte[i:i + 3200]
        self.assertIn("_horario_tela_foi_editado", corpo)
        self.assertIn("permitir_horario=True", corpo)
        # Chat explicito tambem passa pela permissao nomeada.
        self.assertIn("permitir_horario=any(", self.fonte)


if __name__ == "__main__":
    unittest.main(verbosity=2)
