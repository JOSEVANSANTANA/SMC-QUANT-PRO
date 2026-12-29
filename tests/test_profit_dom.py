"""SuperDOM: localizar o rodape e nunca clicar na conta errada."""
import unittest

import profit_boleta as pb
import profit_dom as dom

LARANJA, VERMELHO, FUNDO = (255, 170, 0), (210, 30, 30), (240, 240, 240)


def tela(dy=0):
    return pb.imagem_sintetica(1920, 1032, FUNDO, [
        (1655, 868 + dy, 1715, 886 + dy, LARANJA),
        (1720, 868 + dy, 1780, 886 + dy, LARANJA),
        (1786, 868 + dy, 1846, 886 + dy, VERMELHO)])


def boleta(**kw):
    base = dict(conta_rotulo="Sim 70237203 - Josevan", posicao_qtd=0, ordens=[])
    base.update(kw)
    return pb.LeituraBoleta(**base)


class TestLocalizar(unittest.TestCase):
    def test_pontos_acompanham_o_rodape(self):
        for dy in (0, -24):
            p = dom.localizar_dom(tela(dy))
            self.assertEqual(p["compra"][1], 877 + dy)
            self.assertEqual(p["preco"][1], 877 + dy + dom.DY_PRECO)
            self.assertGreater(p["zerar"][0], p["compra"][0])

    def test_sem_rodape_bloqueia(self):
        with self.assertRaises(pb.BoletaBloqueada):
            dom.localizar_dom(pb.imagem_sintetica(1920, 1032, FUNDO, []))


class TestCampos(unittest.TestCase):
    def test_le_quantidade_e_preco(self):
        self.assertEqual(dom.ler_campos("Qtd [1\nPreço 169.445"),
                         ("1", "169445"))
        self.assertEqual(dom.ler_campos(""), ("", ""))


class TestTravas(unittest.TestCase):
    def motivos(self, conta_dom="Sim 70237203", **kw):
        return dom.motivos_para_nao_enviar(
            conta_dom, boleta(**kw), "70237203", "prova smc 100",
            "Estrat. prova smc 100")

    def test_tudo_certo(self):
        self.assertEqual(self.motivos(), [])

    def test_superdom_na_conta_real_nao_envia(self):
        self.assertTrue(self.motivos("2930144 JOSEVAN CERQUEI"))

    def test_posicao_ou_ordem_aberta_nao_envia(self):
        self.assertTrue(self.motivos(posicao_qtd=3))
        self.assertTrue(self.motivos(posicao_qtd=None))
        self.assertTrue(self.motivos(ordens=[{"status": "trabalhando"}]))

    def test_zerar_so_com_uma_ordem_e_zerado(self):
        uma = [{"status": "trabalhando"}]
        self.assertTrue(dom.pode_zerar(boleta(ordens=uma), "70237203",
                                       "Sim 70237203"))
        self.assertFalse(dom.pode_zerar(boleta(ordens=uma * 2), "70237203",
                                        "Sim 70237203"))
        self.assertFalse(dom.pode_zerar(boleta(ordens=uma, posicao_qtd=1),
                                        "70237203", "Sim 70237203"))
        self.assertFalse(dom.pode_zerar(boleta(ordens=uma), "70237203",
                                        "2930144"))


if __name__ == "__main__":
    unittest.main()
