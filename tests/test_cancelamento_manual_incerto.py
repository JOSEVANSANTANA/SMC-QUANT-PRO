import sys, unittest
sys.path.insert(0, r"C:\SMC_QUANT_PRO")
from preditivo import (MaquinaCenario, incertos_que_congelam,
                       reconciliar_cancelamento_confirmado, sincronizar_incerto)

def rec(**kw):
    base={"id":1,"conta_id":"conta_1","ativo":"MESH7","status":"CANCELADA",
          "origem":"ROBO","ambiente":"live","enviada_plataforma":True,
          "execucao_incerta":True,"desfecho_incerto":True,"pnl_final":None,
          "motivo_cancelamento":"cancelada por voce"}
    base.update(kw); return base

class CancelamentoManual(unittest.TestCase):
    def test_confirmado_zero_destrava_mesma_sessao(self):
        pos=[rec()]
        m=MaquinaCenario(); sincronizar_incerto(m,"conta_1","MESH7",pos)
        self.assertFalse(m.registrar_leitura("conta_1","MESH7","BUY",7400,7390,7420,7430,7400)["pode_ordem"])
        n=reconciliar_cancelamento_confirmado(pos,[1],confirmado_zero=True)
        self.assertEqual(n,1); self.assertFalse(pos[0]["execucao_incerta"])
        self.assertEqual(incertos_que_congelam(pos,"conta_1","MESH7"),[])
        sincronizar_incerto(m,"conta_1","MESH7",pos)
        r=m.registrar_leitura("conta_1","MESH7","BUY",7400,7390,7420,7430,7400)
        self.assertTrue(r["pode_ordem"], r)
    def test_sem_confirmacao_continua_travado(self):
        pos=[rec()]
        self.assertEqual(reconciliar_cancelamento_confirmado(pos,[1],confirmado_zero=False),0)
        self.assertTrue(pos[0]["execucao_incerta"])
        self.assertEqual(len(incertos_que_congelam(pos,"conta_1","MESH7")),1)
    def test_posicao_viva_nao_limpa(self):
        pos=[rec()]
        self.assertEqual(reconciliar_cancelamento_confirmado(pos,[1],True,posicao_viva=True),0)
        self.assertTrue(pos[0]["desfecho_incerto"])
    def test_so_o_id_dele_e_replay_nao_congela(self):
        pos=[rec(), rec(id=2), rec(id=3, ambiente="replay")]
        reconciliar_cancelamento_confirmado(pos,[1],True)
        self.assertTrue(pos[1]["execucao_incerta"])
        self.assertEqual([p["id"] for p in incertos_que_congelam(pos,"conta_1","MESH7")],[2])
    def test_clique_manual_passa_id_explicito(self):
        src=open(r"C:\SMC_QUANT_PRO\main_app.py",encoding="utf-8").read()
        trecho=src[src.index("def _cancelar_posicao_click"):src.index("def _fechar_posicao_click")]
        self.assertIn("posicoes_ids=[pos_id]", trecho)

if __name__=="__main__":
    unittest.main(verbosity=2)
