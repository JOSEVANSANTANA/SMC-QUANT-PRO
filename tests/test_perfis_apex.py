#!/usr/bin/env python3
"""Testes dos perfis Apex do Plano de Trading (módulo perfis_apex.py).

Valores conferidos com a planilha
`perfis-apex-gestao-risco.xlsx` (abas Perfis_Apex, Gestao_Risco e PA_Escala)
e com o print do 25K Intraday Trail. Nenhum teste toca no motor de
execução nem abre interface: o módulo é dado + função pura.
"""

import copy
import unittest

from perfis_apex import (
    ORDEM_PERFIS,
    PERFIS_APEX,
    aplicar_perfil_apex,
    alvo_diario_usd,
    listar_perfis_apex,
    obter_perfil_apex,
    modo_execucao_e_sugestao,
    risco_trade_usd,
    rotulo_perfil_apex,
    stop_dia_usd,
)


class TestPerfisApex(unittest.TestCase):
    def test_treze_perfis_na_ordem_do_menu(self):
        self.assertEqual(len(PERFIS_APEX), 13)
        self.assertEqual(len(ORDEM_PERFIS), 13)
        self.assertEqual(sorted(ORDEM_PERFIS), sorted(PERFIS_APEX))
        nomes = [n for _, n in listar_perfis_apex()]
        self.assertEqual(nomes[0], "25K Intraday Trail")
        self.assertEqual(nomes[8], "50K Instant Funding")
        self.assertEqual(nomes[-1], "150K PA")

    def test_valores_da_avaliacao_intraday(self):
        esperado = {
            "25k-intraday": (25000, 1500, 1000, None, 4, 40, 115),
            "50k-intraday": (50000, 3000, 2000, None, 6, 60, 119),
            "100k-intraday": (100000, 6000, 3000, None, 8, 80, 139),
            "150k-intraday": (150000, 9000, 4000, None, 12, 120, 155),
        }
        for pid, (cap, meta, dd, dll, mini, micro, taxa) in esperado.items():
            p = PERFIS_APEX[pid]
            self.assertEqual((p["capital"], p["meta"], p["drawdown"],
                              p["limite_diario"], p["max_mini"],
                              p["max_micro"], p["taxa_ativacao"]),
                             (cap, meta, dd, dll, mini, micro, taxa),
                             pid)
            self.assertEqual(p["trailing"], "intraday")
            self.assertEqual(p["dias_minimos"], 1)

    def test_valores_da_avaliacao_eod(self):
        esperado = {
            "25k-eod": (25000, 1500, 1000, 500, 4, 40),
            "50k-eod": (50000, 3000, 2000, 1000, 6, 60),
            "100k-eod": (100000, 6000, 3000, 1500, 8, 80),
            "150k-eod": (150000, 9000, 4000, 2000, 12, 120),
        }
        for pid, (cap, meta, dd, dll, mini, micro) in esperado.items():
            p = PERFIS_APEX[pid]
            self.assertEqual((p["capital"], p["meta"], p["drawdown"],
                              p["limite_diario"], p["max_mini"],
                              p["max_micro"]),
                             (cap, meta, dd, dll, mini, micro), pid)
            self.assertEqual(p["trailing"], "eod")
            self.assertEqual(p["taxa_ativacao"], 149)

    def test_instant_funding(self):
        p = PERFIS_APEX["50k-instant"]
        self.assertEqual((p["capital"], p["meta"], p["drawdown"],
                          p["limite_diario"], p["max_mini"], p["max_micro"]),
                         (50000, 4500, 1500, 1000, 3, 30))
        self.assertIsNone(p["taxa_ativacao"])

    def test_pa_carrega_nivel_1_e_escala_completa(self):
        # A planilha traz o teto MÁXIMO na aba Perfis_Apex; o código carrega
        # o nível 1 (onde a conta começa) e guarda a escala inteira.
        esperado = {
            "25k-pa": (25000, 1000, 500, 1, 10, 3),
            "50k-pa": (50000, 2000, 1000, 2, 20, 4),
            "100k-pa": (100000, 3000, 1750, 3, 30, 5),
            "150k-pa": (150000, 4000, 2500, 4, 40, 5),
        }
        for pid, (cap, dd, dll, mini, micro, n_niveis) in esperado.items():
            p = PERFIS_APEX[pid]
            self.assertIsNone(p["meta"], pid)
            self.assertEqual((p["capital"], p["drawdown"], p["limite_diario"],
                              p["max_mini"], p["max_micro"],
                              len(p["niveis_pa"])),
                             (cap, dd, dll, mini, micro, n_niveis), pid)
            self.assertEqual(p["niveis_pa"][0]["lucro_min"], 0)
            self.assertEqual(p["niveis_pa"][0]["mini"], mini)

    def test_gestao_sugerida_por_perfil(self):
        # Risco/trade 10% do drawdown, stop do dia 30%, alvo diário 25% da meta.
        self.assertEqual(risco_trade_usd(PERFIS_APEX["25k-intraday"]), 100)
        self.assertEqual(risco_trade_usd(PERFIS_APEX["50k-eod"]), 200)
        self.assertEqual(risco_trade_usd(PERFIS_APEX["100k-intraday"]), 300)
        self.assertEqual(risco_trade_usd(PERFIS_APEX["150k-eod"]), 400)
        self.assertEqual(stop_dia_usd(PERFIS_APEX["25k-intraday"]), 300)
        self.assertEqual(stop_dia_usd(PERFIS_APEX["50k-eod"]), 600)
        self.assertEqual(alvo_diario_usd(PERFIS_APEX["50k-eod"]), 750)
        self.assertIsNone(alvo_diario_usd(PERFIS_APEX["50k-pa"]))

    def test_aplicar_perfil_preenche_o_plano(self):
        plano = {"margem": 0, "meta_alvo": 0, "drawdown_maximo": 0,
                  "risco_pct": 1.0, "max_contratos": 0,
                  "max_stops_seguidos": 2, "cooldown_stop_min": 30,
                  "max_operacoes_dia": 6, "rr_minimo": 2.0,
                  "timeframe_min": 5, "perseguir_meta": False}
        novo = aplicar_perfil_apex(plano, "50k-eod")
        self.assertEqual(novo["perfil_apex"], "50k-eod")
        self.assertEqual(novo["margem"], 50000)
        self.assertEqual(novo["meta_alvo"], 3000)
        self.assertEqual(novo["drawdown_maximo"], 2000)
        self.assertAlmostEqual(novo["risco_pct"], 0.4)
        self.assertEqual(novo["max_contratos"], 60)  # teto micro
        self.assertEqual(novo["max_stops_seguidos"], 2)
        self.assertEqual(novo["cooldown_stop_min"], 30)
        self.assertEqual(novo["max_operacoes_dia"], 6)
        # Campos que o perfil não toca ficam como estavam.
        self.assertEqual(novo["rr_minimo"], 2.0)
        self.assertEqual(novo["timeframe_min"], 5)
        self.assertFalse(novo["perseguir_meta"])
        # O plano original não foi alterado.
        self.assertEqual(plano["margem"], 0)
        self.assertNotIn("perfil_apex", plano)

    def test_aplicar_pa_zera_meta_e_nao_muda_modo(self):
        # O perfil preenche padrões; o modo de execução é escolha do
        # trader e nunca é imposto pelo perfil.
        novo = aplicar_perfil_apex({}, "25k-pa")
        self.assertEqual(novo["meta_alvo"], 0)
        self.assertEqual(novo["max_contratos"], 10)
        self.assertNotIn("modo_execucao", novo)
        plano_sugestao = {"modo_execucao": "sugestao"}
        self.assertEqual(
            aplicar_perfil_apex(plano_sugestao, "25k-pa")["modo_execucao"],
            "sugestao")

    def test_modo_execucao_e_sugestao(self):
        self.assertFalse(modo_execucao_e_sugestao({}))
        self.assertFalse(modo_execucao_e_sugestao({"modo_execucao": "automatico"}))
        self.assertFalse(modo_execucao_e_sugestao({"modo_execucao": None}))
        self.assertTrue(modo_execucao_e_sugestao({"modo_execucao": "sugestao"}))
        self.assertTrue(modo_execucao_e_sugestao({"modo_execucao": "Sugestão"}))

    def test_aplicar_perfil_desconhecido_nao_muda_nada(self):
        plano = {"margem": 2000, "meta_alvo": 3000}
        novo = aplicar_perfil_apex(plano, "nao-existe")
        self.assertEqual(novo, plano)
        self.assertIsNone(obter_perfil_apex("nao-existe"))
        self.assertIsNone(obter_perfil_apex(None))

    def test_obter_perfil_devolve_copia(self):
        p1 = obter_perfil_apex("50k-pa")
        p1["niveis_pa"][0]["mini"] = 99
        p2 = obter_perfil_apex("50k-pa")
        self.assertEqual(p2["niveis_pa"][0]["mini"], 2)

    def test_rotulo_mostra_limites_sem_impor_modo(self):
        # O rótulo mostra os limites do perfil; não impõe modo de execução.
        rotulo = rotulo_perfil_apex("25k-intraday")
        self.assertIn("25K Intraday Trail", rotulo)
        self.assertNotIn("MANUAL", rotulo)
        self.assertIn("4 mini / 40 micro", rotulo)
        self.assertIn("Sem perfil Apex",
                      rotulo_perfil_apex("nao-existe"))


if __name__ == "__main__":
    unittest.main()


class TestPerfilNoDimensionamentoReal(unittest.TestCase):
    """O teto do perfil tem de valer dentro de `calcular_contratos`.

    Extrai a função real do main_app.py pelo harness (sem abrir janela).
    """

    @classmethod
    def setUpClass(cls):
        from harness import carregar
        cls.ns = carregar(
            ["calcular_contratos", "valor_por_ponto_do_ativo",
             "tick_do_ativo", "PLANO_PADRAO"],
            stubs={"plano_da_conta_ativa": lambda: {}})

    def _dimensionar(self, perfil_id, entry, stop, min_ticks_stop=8):
        # min_ticks_stop=0 só nos testes do teto: um stop de 0,5 ponto tem
        # 2 ticks e o piso de 8 ticks recusaria o cenário com 0 contratos
        # antes de o teto ser alcançado (comportamento correto do app).
        plano = aplicar_perfil_apex(
            dict(self.ns["PLANO_PADRAO"]), perfil_id)
        return self.ns["calcular_contratos"](
            entry, stop, "MESZ6", plano["margem"], plano["risco_pct"],
            plano["drawdown_maximo"], max_contratos=plano["max_contratos"],
            min_ticks_stop=min_ticks_stop)

    def test_50k_eod_stop_10_pontos_dimensiona_pelo_risco(self):
        # Risco US$200 / (10 pts x US$5) = 4 contratos, abaixo do teto 60.
        res = self._dimensionar("50k-eod", 7247.5, 7237.5)
        self.assertEqual(res["contratos"], 4)

    def test_stop_curto_respeita_o_teto_micro_do_perfil(self):
        # Stop de 0,5 ponto: US$200 / US$2,50 = 80 -> teto micro de 60 manda.
        res = self._dimensionar("50k-eod", 7247.5, 7247.0,
                                min_ticks_stop=0)
        self.assertEqual(res["contratos"], 60)
        self.assertIn("contrato", (res.get("motivo_limite") or "").lower())

    def test_25k_intraday_nunca_passa_de_40_micro(self):
        res = self._dimensionar("25k-intraday", 7247.5, 7247.0,
                                min_ticks_stop=0)
        self.assertEqual(res["contratos"], 40)
