
import unittest
from preditivo import tentativas_do_dia, expiradas_recentes_conta

HOJE="23/12/2026"
def reg(conta,status="FECHADA"):
    r={"data_criacao":HOJE+" 10:00","status":status,"enviada_plataforma":True}
    if conta is not None: r["conta_id"]=conta
    return r

class FreioPorConta(unittest.TestCase):
    def setUp(self):
        self.pos=[reg("conta_1") for _ in range(17)]+[reg("instant")]
    def test_troca_de_conta_no_mesmo_dia(self):
        self.assertEqual(tentativas_do_dia(self.pos,HOJE,conta_id="instant"),1)
        self.assertLess(tentativas_do_dia(self.pos,HOJE,conta_id="instant"),6)
        self.assertEqual(tentativas_do_dia(self.pos,HOJE,conta_id="conta_1"),17)
        self.assertGreaterEqual(tentativas_do_dia(self.pos,HOJE,conta_id="conta_1"),40-23)
    def test_sem_conta_e_da_legada(self):
        pos=[reg(None),reg("instant")]
        self.assertEqual(tentativas_do_dia(pos,HOJE,conta_id="instant"),1)
        self.assertEqual(tentativas_do_dia(pos,HOJE,conta_id="conta_1"),1)
    def test_sem_filtro_preserva_total(self):
        self.assertEqual(tentativas_do_dia(self.pos,HOJE),18)
    def test_expiradas_so_da_conta(self):
        pos=[reg("conta_1","CANCELADA"),reg("conta_1","CANCELADA"),reg(None,"CANCELADA")]
        self.assertEqual(expiradas_recentes_conta(pos,HOJE,conta_id="instant"),0)
        self.assertEqual(expiradas_recentes_conta(pos,HOJE,conta_id="conta_1"),3)
    def test_replay_extrato_nao_contam(self):
        pos=[dict(reg("instant"),origem="EXTRATO"),dict(reg("instant"),ambiente="replay")]
        self.assertEqual(tentativas_do_dia(pos,HOJE,conta_id="instant"),0)

if __name__=="__main__":
    unittest.main()
