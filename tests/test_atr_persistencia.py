import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from atr_persistencia import (atualizar_registro, atr_persistido_valido,
    candles_de_precos, carregar_estado, mesclar_candles, registro_fresco,
    salvar_estado, validade_para_tf)
from pacote_correcao import atr_do_gatilho
from order_flow import atr_de_candles

AGORA = 1_800_000_000.0

def candles(n=20, tf=300, fim=None):
    fim = AGORA if fim is None else fim
    out=[]
    for i in range(n):
        inicio = fim - (n-i)*tf
        base = 7400 + i
        out.append({"inicio":inicio,"abertura":base,"maxima":base+3,
                    "minima":base-2,"fechamento":base+1,"volume":10,"negocios":5})
    return out

class TestAtrPersistencia(unittest.TestCase):
    def test_reabertura_com_atr_persistido_valido_libera(self):
        estado={"registros":{}}
        cs=candles()
        atr=atr_de_candles(cs+[dict(cs[-1],inicio=AGORA)],periodo=14)
        self.assertIsNotNone(atr)
        atualizar_registro(estado,"MES",300,cs,atr,agora=AGORA,fonte="fita")
        with tempfile.TemporaryDirectory() as d:
            caminho=os.path.join(d,"atr_estado.json")
            self.assertTrue(salvar_estado(caminho,estado))
            # crash e reabertura 14 min depois: estado salvo nao apaga
            relido=carregar_estado(caminho)
        self.assertEqual(atr_persistido_valido(relido,"MES",300,agora=AGORA+840),atr)
        reg=relido["registros"]["MES|300"]
        self.assertEqual(atr_do_gatilho({("MES",300):reg},"MES",300,agora=AGORA+840),atr)

    def test_atr_velho_nao_libera(self):
        estado={"registros":{}}
        atualizar_registro(estado,"MES",300,candles(),4.8,agora=AGORA)
        velho=AGORA+validade_para_tf(300)+1
        self.assertIsNone(atr_persistido_valido(estado,"MES",300,agora=velho))
        reg=estado["registros"]["MES|300"]
        self.assertIsNone(atr_do_gatilho({("MES",300):reg},"MES",300,agora=velho))

    def test_outro_timeframe_e_outro_ativo_nao_liberam(self):
        estado={"registros":{}}
        atualizar_registro(estado,"MES",300,candles(),4.8,agora=AGORA)
        self.assertIsNone(atr_persistido_valido(estado,"MES",900,agora=AGORA))
        self.assertIsNone(atr_persistido_valido(estado,"MNQ",300,agora=AGORA))
        reg=estado["registros"]["MES|300"]
        self.assertIsNone(atr_do_gatilho({("MES",900):reg},"MES",900,agora=AGORA))

    def test_preco_longe_do_fechamento_nao_libera(self):
        estado={"registros":{}}
        reg=atualizar_registro(estado,"MES",300,candles(),4.8,agora=AGORA)
        ok,motivo=registro_fresco(reg,"MES",300,agora=AGORA,
                                  preco_atual=reg["ultimo_fechamento"]+20)
        self.assertFalse(ok)

    def test_semente_preco_ciclo_e_mescla_com_fita_ao_vivo(self):
        pontos=[{"ts":AGORA-3600+i*60,"preco_atual":7400+i*0.5} for i in range(60)]
        semente=candles_de_precos(pontos,300)
        self.assertGreaterEqual(len(semente),12)
        vivo=[dict(semente[-1],maxima=semente[-1]["maxima"]+2,fechamento=7430.0)]
        mesclados=mesclar_candles(semente,vivo)
        self.assertEqual(mesclados[-1]["fechamento"],7430.0)
        self.assertEqual(mesclados[-1]["maxima"],vivo[0]["maxima"])

    def test_crash_nao_apaga_estado_salvo(self):
        estado={"registros":{}}
        atualizar_registro(estado,"MES",300,candles(),4.8,agora=AGORA)
        with tempfile.TemporaryDirectory() as d:
            caminho=os.path.join(d,"atr_estado.json")
            salvar_estado(caminho,estado)
            # escrita interrompida deixa tmp, nao corrompe o estado
            open(caminho+".tmp-999","w").write("{quebrado")
            relido=carregar_estado(caminho)
        self.assertIn("MES|300",relido["registros"])

if __name__=="__main__":
    unittest.main()
