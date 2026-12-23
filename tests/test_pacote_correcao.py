#!/usr/bin/env python3
"""Testes do pacote de correção 22/12/2026. Ensaio enviar=False por desenho:
funções puras, nenhuma ordem, nenhuma tela."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pacote_correcao import (
    tetos_do_perfil, folego_real, limite_diario_restante, consistencia_ok,
    faixa_stop_simetrica, multiplo_atr_ok, fator_volatilidade,
    atr_do_gatilho, distancia_trail_com_ruido, virada_pode_liquidar,
    selo_qualidade_contexto, reconciliar_por_ids, performance_sem_fantasma,
)

PLANO_53 = {"perfil_apex": "25k-pa", "margem": 25000, "risco_pct": 5.0,
            "max_contratos": 30, "drawdown_maximo": 1000}


def test_tetos_perfil_mandam_sobre_edicao():
    t = tetos_do_perfil(PLANO_53, "MESH7")
    assert t["max_contratos"] == 10
    assert t["risco_trade_usd"] == 100
    assert t["limite_diario"] == 500
    assert t["consistencia_pct"] == 0.50


def test_sem_folego_nao_dimensiona():
    f, motivo = folego_real(PLANO_53)
    assert f is None and "drawdown interno" in motivo


def test_folego_trailing_e_capital_piso():
    agora = time.time()
    f, _ = folego_real({**PLANO_53, "trailing_restante_plataforma": 173,
                        "folego_ts": agora}, agora=agora)
    assert f == 173
    f, _ = folego_real({**PLANO_53, "capital_plataforma": 23735.65,
                        "piso_plataforma": 23562.65, "folego_ts": agora},
                       agora=agora)
    assert abs(f - 173.0) < 0.01
    f, _ = folego_real({**PLANO_53, "trailing_restante_plataforma": 173,
                        "folego_ts": agora - 3600}, agora=agora)
    assert f is None  # vencida


def test_limite_diario_e_consistencia():
    t = tetos_do_perfil(PLANO_53, "MESH7")
    assert limite_diario_restante(t, -400) == 100
    ok, _ = consistencia_ok([757, 757], 0.55)
    assert ok
    ok, motivo = consistencia_ok([2000, 100], 0.55)
    assert not ok and motivo


def test_faixa_simetrica_desce_com_atr_baixo():
    # ATR 3,79 pts, tick 0,25: faixa 12-38, não 12-60
    assert faixa_stop_simetrica((12, 60), 3.79, 0.25) == (13, 37)
    # ATR calmo 2,70: teto desce, nunca abaixo de 30
    lo, hi = faixa_stop_simetrica((12, 60), 2.70, 0.25)
    assert hi == 30
    # Sem ATR: fixa
    assert faixa_stop_simetrica((12, 60), None, 0.25) == (12, 60)


def test_multiplo_atr_gate():
    ok, mult = multiplo_atr_ok(14, 3.79, 0.25)
    assert ok and abs(mult - 0.92) < 0.02
    ok, _ = multiplo_atr_ok(60, 3.79, 0.25)
    assert ok is False
    ok, _ = multiplo_atr_ok(14, None, 0.25)
    assert ok is None


def test_fator_volatilidade_reduz_risco():
    assert fator_volatilidade(3.79, 3.79) == 1.0
    assert fator_volatilidade(7.58, 3.79) == 0.5
    assert fator_volatilidade(None, 3.79) == 1.0


def test_atr_so_do_gatilho():
    agora = time.time()
    mapa = {("MES", 30): {"atr": 1.19, "ts": agora},
            ("MES", 300): {"atr": 3.79, "ts": agora}}
    assert atr_do_gatilho(mapa, "MES", 30, agora=agora) == 1.19
    assert atr_do_gatilho(mapa, "MES", 900, agora=agora) is None
    mapa[("MES", 30)]["ts"] = agora - 3600
    assert atr_do_gatilho(mapa, "MES", 30, agora=agora) is None


def test_trail_piso_ruido():
    assert distancia_trail_com_ruido(6, 16) == 13
    assert distancia_trail_com_ruido(20, 16) == 20


def test_virada_fraca_nao_liquida():
    ok, _ = virada_pode_liquidar(72, 70, 10, confirmacoes=5,
                                 fechamento_candle=True)
    assert not ok
    ok, _ = virada_pode_liquidar(95, 70, 10, confirmacoes=1,
                                 fechamento_candle=True)
    assert not ok
    ok, _ = virada_pode_liquidar(95, 70, 10, confirmacoes=2,
                                 fechamento_candle=True)
    assert ok
    ok, _ = virada_pode_liquidar(60, 70, 10, pnl_aberto_r=-0.9)
    assert ok


def test_selo_contexto():
    pode, prob, _ = selo_qualidade_contexto(obstrucao=True, probabilidade=98)
    assert not pode
    pode, prob, _ = selo_qualidade_contexto(modelo_local=True, probabilidade=98)
    assert pode and prob == 70
    pode, prob, _ = selo_qualidade_contexto(probabilidade=98)
    assert pode and prob == 85


def test_reconciliacao_sem_fantasma():
    pos = [{"status": "FECHADA", "enviada_plataforma": True,
            "ativo": "MESH7", "pnl_final": 4015, "ordem_id": "999"},
           {"status": "FECHADA", "enviada_plataforma": True,
            "ativo": "MESH7", "pnl_final": 100, "ordem_id": "123"}]
    ext = [{"id": "#123", "estado": "executada"},
           {"id": "#777", "estado": "executada"}]
    marcadas, divs = reconciliar_por_ids(pos, ext)
    assert marcadas[0]["pnl_final"] is None
    assert marcadas[1]["pnl_final"] == 100
    assert len(divs) == 2
    reais, hip = performance_sem_fantasma(
        [{"pnl_usd": 4015}, {"pnl_usd": 100, "ordem_id": "123"}])
    assert len(reais) == 1 and len(hip) == 1


if __name__ == "__main__":
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_"):
            fn()
            print("OK", nome)
    print("TODOS OK")
