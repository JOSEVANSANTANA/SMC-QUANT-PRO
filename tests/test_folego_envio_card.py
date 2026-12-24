
import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pacote_correcao import (
    anuncio_execucao_permitido,
    conferir_conta_plataforma,
    folego_real,
    mesclar_folego_no_plano,
    resumo_sizing,
)


class TestFolegoEnvioCard(unittest.TestCase):
    def test_js_folego_texto_real_dom(self):
        # Texto real capturado do DOM em 23/12/2026 22:50, conta final 0030.
        from tradovate_auto import TradovateAuto
        js = TradovateAuto._JS_FOLEGO
        harness = """
        const textos = [
          'CAPITAL 25,000.00 USD ABRIR P/L 0.00 USD',
          'Tr. rebaixamento máx. ⬤$1500',
          'Limite de perdas do dia $0'
        ];
        global.document = {
          querySelectorAll: (sel) => textos.map(t => ({innerText: t, textContent: t})),
          querySelector: (sel) => ({innerText: 'PAAPEX000030', textContent: 'PAAPEX000030'})
        };
        console.log(eval(process.argv[1]));
        """
        # PAAPEX000030 acima e rotulo de teste com o final real 000030,
        # nao o ID inteiro da conta.
        out = subprocess.run(
            ["node", "-e", harness, js], capture_output=True, text=True,
            timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        d = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(d["capital"], 25000.0)
        self.assertEqual(d["trailing"], 1500.0)
        self.assertEqual(d["conta_final"], "000030")

    def test_mesclar_preserva_original_e_folego(self):
        plano = {"margem": 25000, "perfil_apex": "25k-pa"}
        leitura = {"capital_plataforma": 25000.0,
                   "trailing_restante_plataforma": 1500.0,
                   "folego_ts": 9999999999,
                   "conta_plataforma_final": "000030"}
        novo = mesclar_folego_no_plano(plano, leitura)
        self.assertNotIn("capital_plataforma", plano)
        self.assertEqual(novo["capital_plataforma"], 25000.0)
        folego, motivo = folego_real(novo, agora=9999999999)
        self.assertEqual(folego, 1500.0)

    def test_anuncio_so_com_tamanho_e_gate(self):
        self.assertFalse(anuncio_execucao_permitido(True, 0, True))
        self.assertFalse(anuncio_execucao_permitido(True, 2, False))
        self.assertFalse(anuncio_execucao_permitido(False, 2, True))
        self.assertTrue(anuncio_execucao_permitido(True, 2, True))

    def test_conta_sincronizada(self):
        plano = {"conta_plataforma_final": "000030"}
        ok, motivo, esp, lid = conferir_conta_plataforma(
            plano, {"conta_plataforma_final": "000030"})
        self.assertTrue(ok)
        ok, motivo, esp, lid = conferir_conta_plataforma(
            plano, {"conta_plataforma_final": "000029"})
        self.assertFalse(ok)
        self.assertIn("divergente", motivo)
        # 24/12: sem vinculo nao e prova de conta errada, nao bloqueia.
        ok, motivo, esp, lid = conferir_conta_plataforma({}, {"conta_plataforma_final": "000030"})
        self.assertTrue(ok)

    def test_resumo_sizing_transparente(self):
        txt = resumo_sizing({"orcamento_usd": 100, "ticks_risco": 36,
                             "risco_por_contrato": 45, "contratos": 2,
                             "risco_real_usd": 90,
                             "teto_que_cortou": "orcamento do plano"})
        self.assertIn("US$100.00", txt)
        self.assertIn("36 ticks", txt)
        self.assertIn("US$45.00 por contrato", txt)
        self.assertIn("2 contrato(s)", txt)

    def test_fonte_gate_e_card(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        main = open(os.path.join(raiz, "main_app.py"), encoding="utf-8").read()
        tv = open(os.path.join(raiz, "tradovate_auto.py"), encoding="utf-8").read()
        self.assertIn("_validar_gate_automatico", main)
        self.assertIn("_plano_com_folego_lido", main)
        self.assertIn("PREPARANDO ENVIO", main)
        self.assertIn("ENSAIO SEM ENVIO", main)
        self.assertNotIn("EXECUTANDO — {acao}", main)
        self.assertIn("painel_ordens_visto", tv)
        self.assertIn("ids_por_ativo", tv)


if __name__ == "__main__":
    unittest.main()
