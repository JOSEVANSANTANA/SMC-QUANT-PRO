"""Duplicidade do diário entre contas (28/12/2026).

SELL 20 MESH7 @ 7480,51 nasceu na conta B3 durante o ciclo Profit e de
novo na conta USD. Ao zerar, uma cópia excluiu com -US$298,75 e a outra
fechou com zero: prejuízo real fora do relatório e posição fantasma.
Regra: instrumento manda na moeda, cópia entre contas é uma operação,
zerar encerra todas e o resultado real conta uma única vez.
"""

import datetime
import unittest

from harness import carregar

CONTAS = [
    {"id": "conta_legacy", "nome": "legacy 25k", "plataforma": "tradovate",
     "moeda": "USD"},
    {"id": "conta_b3_profit", "nome": "B3 Profit", "plataforma": "profit",
     "moeda": "BRL"},
]


class Diario:
    def __init__(self, lista=None, ativa="conta_b3_profit"):
        self.lista = lista or []
        self.ativa = ativa
        self.logs = []
        self._id = 1000

        def novo_id(lista=None):
            self._id += 1
            return self._id

        self.ns = carregar(
            ["sincronizar_posicoes_plataforma", "resultados_por_dia",
             "_moeda_ativo_diario", "_moeda_conta_diario",
             "_conta_destino_sincronizacao", "_entrada_chave_diario",
             "_chave_copia_diario", "_pnl_real_registro",
             "_corrigir_conta_registros_incompativeis",
             "_deduplicar_copias_entre_contas"],
            stubs={
                "carregar_posicoes": lambda: [dict(p) for p in self.lista],
                "salvar_posicoes": self._salvar,
                "carregar_contas": lambda: [dict(c) for c in CONTAS],
                "conta_ativa_id": lambda: self.ativa,
                "conta_editor_id": lambda: "conta_legacy",
                "carregar_config": lambda: {"estacoes": [
                    {"plataforma": "tradovate", "conta_id": "conta_legacy"},
                    {"plataforma": "profit", "conta_id": "conta_b3_profit"},
                ]},
                "valor_por_ponto_do_ativo": lambda ativo: 5.0,
                "_novo_id_posicao": novo_id,
                "_e_da_conta_ativa": lambda p: (
                    (p.get("conta_id") or "conta_1") == self.ativa),
                "_dentro_do_ciclo": lambda p, campo: True,
                "_hora_do_registro": lambda txt: (
                    datetime.datetime.strptime(txt, "%d/%m/%Y %H:%M")
                    if txt else None),
                "data_do_pregao": lambda quando=None, cfg=None: (
                    quando.strftime("%d/%m/%Y") if quando
                    else datetime.date.today().strftime("%d/%m/%Y")),
            })

    def _salvar(self, lista):
        self.lista = [dict(p) for p in lista]

    def sync(self, linhas):
        return self.ns["sincronizar_posicoes_plataforma"](
            linhas, log=self.logs.append)


def registro(conta, status="ABERTA", pnl=-298.75, pnl_final=None):
    return {
        "id": hash((conta, status)) % 100000, "conta_id": conta,
        "origem": "PLATAFORMA", "direcao": "SELL", "ativo": "MESH7",
        "entry": 7480.51, "stop": None, "tp1": None, "tp2": None,
        "contratos": 20, "vpp": 5.0, "status": status,
        "execucao": "CONFIRMADA", "preco_atual": 7480.51,
        "pnl_atual": pnl, "pnl_final": pnl_final,
        "data_criacao": "28/12/2026 15:38",
        "data_abertura": "28/12/2026 15:38",
        "data_fechamento": "28/12/2026 18:12" if status != "ABERTA" else None,
    }


class TestSell20ImportadoDuasVezes(unittest.TestCase):
    def test_um_registro_e_zera_tudo_com_prejuizo_no_relatorio(self):
        d = Diario(ativa="conta_b3_profit")
        linha = {"ativo": "MESH7", "qtd_liquida": -20,
                 "preco_medio": 7480.51, "pnl": -298.75}
        # Primeira importação durante o ciclo Profit/B3: nunca na B3.
        d.sync([linha])
        abertas = [p for p in d.lista if p["status"] == "ABERTA"]
        self.assertEqual(len(abertas), 1)
        self.assertEqual(abertas[0]["conta_id"], "conta_legacy")

        # Segunda importação, agora no ciclo Tradovate: não duplica.
        d.ativa = "conta_legacy"
        d.sync([linha])
        abertas = [p for p in d.lista if p["status"] == "ABERTA"]
        self.assertEqual(len(abertas), 1, d.lista)

        # Zerou na plataforma, leitura durante o ciclo B3: encerra tudo.
        d.ativa = "conta_b3_profit"
        d.sync([{"ativo": "MESH7", "qtd_liquida": 0,
                 "preco_medio": None, "pnl": None}])
        self.assertFalse([p for p in d.lista if p["status"] == "ABERTA"],
                         d.lista)
        fechadas = [p for p in d.lista if p["status"] == "FECHADA"]
        self.assertEqual(len(fechadas), 1, d.lista)
        self.assertEqual(fechadas[0]["conta_id"], "conta_legacy")
        self.assertEqual(fechadas[0]["pnl_final"], -298.75)

        d.ativa = "conta_legacy"
        resultados = dict(d.ns["resultados_por_dia"]())
        self.assertIn(-298.75, resultados.values(), resultados)
        self.assertEqual(sum(resultados.values()), -298.75)

    def test_win_nunca_importa_em_conta_usd(self):
        d = Diario(ativa="conta_legacy")
        d.sync([{"ativo": "WING27", "qtd_liquida": 2,
                 "preco_medio": 169520, "pnl": 40.0}])
        abertas = [p for p in d.lista if p["status"] == "ABERTA"]
        self.assertEqual(len(abertas), 1)
        self.assertEqual(abertas[0]["conta_id"], "conta_b3_profit")

    def test_copias_abertas_entre_contas_zeram_todas(self):
        d = Diario(lista=[registro("conta_b3_profit"),
                          registro("conta_legacy")],
                   ativa="conta_b3_profit")
        d.sync([{"ativo": "MESH7", "qtd_liquida": 0,
                 "preco_medio": None, "pnl": None}])
        self.assertFalse([p for p in d.lista if p["status"] == "ABERTA"],
                         d.lista)
        fechadas = [p for p in d.lista if p["status"] == "FECHADA"]
        self.assertEqual(len(fechadas), 1, d.lista)
        self.assertEqual(fechadas[0]["conta_id"], "conta_legacy")
        self.assertEqual(fechadas[0]["pnl_final"], -298.75)
        fundidas = [p for p in d.lista if p["status"] == "FUNDIDA"]
        self.assertEqual(len(fundidas), 1, d.lista)
        self.assertEqual(fundidas[0]["pnl_final"], 0.0)

    def test_prejuizo_de_copia_excluida_volta_ao_sobrevivente(self):
        # O estado real de 28/12: B3 EXCLUIDA com -298,75, legacy
        # FECHADA com zero. O relatório tem de contar -298,75 uma vez.
        excluida = registro("conta_b3_profit", status="EXCLUIDA",
                            pnl_final=-298.75)
        sobrevivente = registro("conta_legacy", status="FECHADA",
                                pnl=0.0, pnl_final=0.0)
        d = Diario(lista=[excluida, sobrevivente], ativa="conta_legacy")
        resultados = dict(d.ns["resultados_por_dia"]())
        self.assertEqual(sum(resultados.values()), -298.75, resultados)


if __name__ == "__main__":
    unittest.main(verbosity=2)
