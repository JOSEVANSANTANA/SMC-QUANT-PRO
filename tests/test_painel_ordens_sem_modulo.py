# -*- coding: utf-8 -*-
"""24/12: sem modulo de ordens nao bloqueia, barra da plataforma prova pendente."""
import ast, pathlib, unittest
RAIZ = pathlib.Path(__file__).resolve().parent.parent

def carregar(arquivo, nomes):
    arvore = ast.parse((RAIZ / arquivo).read_text(encoding="utf-8"))
    ns = {}
    for no in arvore.body:
        if isinstance(no, ast.FunctionDef) and no.name in nomes:
            exec(compile(ast.Module(body=[no], type_ignores=[]), arquivo, "exec"), ns)
    return ns

class TestSemModuloOrdens(unittest.TestCase):
    def gate(self):
        return carregar("main_app.py", ["decidir_envio_contra_a_plataforma"])["decidir_envio_contra_a_plataforma"]

    def test_2351_sell_4ctr_sem_modulo_libera_com_aviso(self):
        # 23:51 SELL 7453.5 stop 7458 alvo 7444, 4 contratos risco US$90,
        # posicao 0, diario limpo, ordens desconhecidas sem modulo.
        pode, motivo = self.gate()("MESH7", True, 0, 0, (0, 0), ordens_conhecidas=False)
        self.assertTrue(pode)
        self.assertIn("sem módulo de ordens", motivo)
        self.assertIn("posição lida zerada", motivo)

    def test_2359_buy_5ctr_sem_modulo_libera(self):
        pode, _ = self.gate()("MESH7", True, 0, 0, (0, 0), ordens_conhecidas=False)
        self.assertTrue(pode)

    def test_pendente_viva_provada_bloqueia_nomeando(self):
        pode, motivo = self.gate()("MESH7", True, 0, 1, (0, 0), ordens_conhecidas=True)
        self.assertFalse(pode)
        self.assertIn("1 ordem", motivo)

    def test_posicao_provada_bloqueia(self):
        pode, motivo = self.gate()("MESH7", True, 4, 0, (0, 0), ordens_conhecidas=False)
        self.assertFalse(pode)
        self.assertIn("4 contrato", motivo)

    def test_posicao_ilegivel_bloqueia_sem_exigir_modulo(self):
        pode, motivo = self.gate()("MESH7", False, 0, 0, (0, 0), ordens_conhecidas=False)
        self.assertFalse(pode)
        self.assertIn("posição", motivo)
        self.assertIn("módulo de ordens não é exigido", motivo)

class TestBarraPlataforma(unittest.TestCase):
    def parser(self):
        return carregar("tradovate_auto.py", ["interpretar_barra_ordem"])["interpretar_barra_ordem"]

    def test_exemplo_suspenso_e_pendente_viva(self):
        r = self.parser()("Comprar 4 MESH7 STP em 7464.25 - Suspenso")
        self.assertEqual(r["lado"], "BUY"); self.assertEqual(r["quantidade"], 4)
        self.assertEqual(r["ativo"], "MESH7"); self.assertEqual(r["tipo"], "STP")
        self.assertEqual(r["preco"], 7464.25); self.assertTrue(r["viva"])

    def test_exemplo_cancelado_nao_e_viva(self):
        r = self.parser()("Vender 4 MESH7 LMT em 7460.25 - Cancelado")
        self.assertEqual(r["lado"], "SELL"); self.assertFalse(r["viva"])

    def test_texto_sem_ordem_none(self):
        self.assertIsNone(self.parser()("MESH7 7450.50 POSICAO 0"))

class TestContaDivergenciaPositiva(unittest.TestCase):
    def conferir(self):
        return carregar("pacote_correcao.py", ["conferir_conta_plataforma"])["conferir_conta_plataforma"]

    def test_ilegivel_nao_bloqueia(self):
        ok, _, _, _ = self.conferir()({"conta_plataforma_final": "000030"}, {})
        self.assertTrue(ok)

    def test_divergencia_positiva_bloqueia(self):
        ok, motivo, _, _ = self.conferir()(
            {"conta_plataforma_final": "000030"}, {"conta_plataforma_final": "000029"})
        self.assertFalse(ok); self.assertIn("divergente", motivo)

if __name__ == "__main__":
    unittest.main()
