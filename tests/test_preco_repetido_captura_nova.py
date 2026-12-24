"""23/12: preco lido repetido nao e tela parada.

Tres episodios provados no log e nas memorias preco-ciclo, sempre com
captura nova a cada minuto e o preco andando no ciclo seguinte:
15:24-15:26 MESH7 7419.0, 20:20-20:22 MESH2027 7461.75,
20:50-20:52 MESH7 7455.25. A guarda antiga comparava so o preco que a
IA leu e declarava a tela parada. Nao era verdade.
"""
import unittest

from harness import carregar, fonte_do_arquivo


def _ns():
    return carregar(["normalizar_simbolo_contrato", "avaliar_preco_repetido",
                     "CICLOS_PARA_PRECO_CONGELADO"])


def _hist(ativo, precos, hashes, vivos=None):
    vivos = vivos or [None] * len(precos)
    return [{"ativo": ativo, "preco": p, "hash_captura": h,
             "preco_vivo": v, "captura_fresca": True}
            for p, h, v in zip(precos, hashes, vivos)]


class TestNormalizaContrato(unittest.TestCase):
    def test_mesh2027_e_mesh7(self):
        f = _ns()["normalizar_simbolo_contrato"]
        self.assertEqual(f("MESH2027"), "MESH7")
        self.assertEqual(f("MESH27"), "MESH7")
        self.assertEqual(f("MESH7"), "MESH7")
        self.assertEqual(f("MES H2027"), "MESH7")
        self.assertEqual(f("MNQZ2026"), "MNQZ6")


class TestOsTresEpisodiosNaoCongelam(unittest.TestCase):
    def test_1526_captura_cdp_nova(self):
        h = _hist("MESH7", [7419.25, 7419.0, 7419.0, 7419.0],
                  ["a", "b", "c", "d"])
        r = _ns()["avaliar_preco_repetido"](h)
        self.assertFalse(r["congelado"])
        self.assertEqual(r["estado"], "repetido_captura_nova")
        self.assertEqual(r["quantas"], 3)

    def test_2022_mesh2027_mesmo_contrato(self):
        h = _hist("MESH2027", [7462.75, 7461.75, 7461.75, 7461.75],
                  ["a", "b", "c", "d"])
        r = _ns()["avaliar_preco_repetido"](h)
        self.assertFalse(r["congelado"])
        self.assertEqual(r["quantas"], 3)

    def test_2052_printwindow_novo(self):
        h = _hist("MESH7", [7456.25, 7455.25, 7455.25, 7455.25],
                  ["a", "b", "c", "d"])
        r = _ns()["avaliar_preco_repetido"](h)
        self.assertFalse(r["congelado"])

    def test_nome_alternando_nao_quebra_a_contagem(self):
        h = [{"ativo": a, "preco": 7461.75, "hash_captura": x,
              "preco_vivo": None, "captura_fresca": True}
             for a, x in [("MESH2027", "a"), ("MESH7", "b"),
                          ("MESH2027", "c")]]
        r = _ns()["avaliar_preco_repetido"](h)
        self.assertEqual(r["quantas"], 3)
        self.assertFalse(r["congelado"])


class TestProtecaoContinua(unittest.TestCase):
    def test_captura_velha_congela(self):
        h = _hist("MESH7", [7419.0] * 3, ["x", "x", "x"])
        r = _ns()["avaliar_preco_repetido"](h)
        self.assertTrue(r["congelado"])
        self.assertEqual(r["estado"], "captura_velha")

    def test_preco_vivo_parado_com_captura_nova_congela(self):
        h = _hist("MESH7", [7419.0] * 3, ["a", "b", "c"],
                  vivos=[7419.0, 7419.0, 7419.0])
        r = _ns()["avaliar_preco_repetido"](h)
        self.assertTrue(r["congelado"])
        self.assertEqual(r["estado"], "preco_parado_confirmado")

    def test_preco_vivo_andando_nao_congela(self):
        h = _hist("MESH7", [7461.75] * 3, ["a", "b", "c"],
                  vivos=[7463.0, 7462.5, 7461.75])
        r = _ns()["avaliar_preco_repetido"](h)
        self.assertFalse(r["congelado"])

    def test_sem_prova_nao_declara(self):
        h = [{"ativo": "MESH7", "preco": 7419.0, "hash_captura": None,
              "preco_vivo": None, "captura_fresca": False}] * 3
        r = _ns()["avaliar_preco_repetido"](h)
        self.assertFalse(r["congelado"])
        self.assertEqual(r["estado"], "repetido_sem_prova")

    def test_preco_que_varia_volta_sozinho(self):
        h = _hist("MESH7", [7419.0, 7419.0, 7419.0, 7418.75],
                  ["a", "b", "c", "d"], vivos=[7419.0] * 3 + [7418.75])
        r = _ns()["avaliar_preco_repetido"](h)
        self.assertFalse(r["congelado"])
        self.assertEqual(r["estado"], "variou")


class TestLigacaoNoCiclo(unittest.TestCase):
    def test_guarda_usa_hash_e_preco_vivo(self):
        fonte = fonte_do_arquivo()
        self.assertIn("avaliar_preco_repetido(", fonte)
        self.assertIn("_hash_captura_ciclo", fonte)
        self.assertIn("_preco_vivo_ciclo", fonte)
        self.assertIn("titulo_da_janela", fonte)
        self.assertIn("normalizar_simbolo_contrato(", fonte)

    def test_mensagem_nao_acusa_tela_sem_prova(self):
        fonte = fonte_do_arquivo()
        self.assertIn("não prova de tela", fonte)
        self.assertIn("captura velha", fonte)


if __name__ == "__main__":
    unittest.main(verbosity=2)
