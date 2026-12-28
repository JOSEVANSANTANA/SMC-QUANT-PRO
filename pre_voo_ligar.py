"""Pre-voo do botao Ligar unico (28/12/2026).

Modulo puro, sem interface e sem envio de ordem: recebe os itens ja
testados pelas rotas existentes (Node, horario global, estacoes,
portoes do Profit, leitura CDP da Tradovate, risco do plano) e decide
o estado nomeado do botao.

Regra que mantem o motor independente: falha de plataforma NAO impede
analise nem sugestao; ela desarma somente o envio automatico daquela
plataforma e o estado vira LIGADO PARCIAL com o motivo nomeado. So
falha de base (sem chave, sem Node, horario invalido, nenhuma
estacao/janela) vira FALHOU, porque ai nem a analise sobe.

Item: dict com nome, ok (bool), motivo, plataforma
(None/"tradovate"/"profit"), base (bool) e nivel opcional
("ok"/"aviso"/"falha"). Aviso nao desarma nem parcializa: e leitura
honesta de algo que nao bloqueia (ex.: fora do horario global, envio
desligado de proposito em modo sugestao).
"""
from __future__ import annotations

DESLIGADO = "DESLIGADO"
TESTANDO = "TESTANDO"
LIGADO = "LIGADO"
LIGADO_PARCIAL = "LIGADO PARCIAL"
FALHOU = "FALHOU"


def _nivel(item):
    nivel = str((item or {}).get("nivel") or "").lower()
    if nivel in ("ok", "aviso", "falha"):
        return nivel
    return "ok" if (item or {}).get("ok") else "falha"


def avaliar_pre_voo(itens):
    """Decide estado, plataformas a desarmar e resumo de uma linha."""
    itens = [dict(i or {}) for i in (itens or [])]
    falhas_base = [i for i in itens
                   if _nivel(i) == "falha" and i.get("base")]
    falhas_plat = [i for i in itens
                   if _nivel(i) == "falha" and not i.get("base")
                   and i.get("plataforma")]
    desarmar = []
    for i in falhas_plat:
        plat = str(i.get("plataforma"))
        if plat not in desarmar:
            desarmar.append(plat)
    if falhas_base:
        estado = FALHOU
        resumo = "FALHOU: " + "; ".join(
            f"{i.get('nome')}: {i.get('motivo')}" for i in falhas_base)
    elif falhas_plat:
        estado = LIGADO_PARCIAL
        resumo = ("analise ativa; envio desarmado em "
                  + ", ".join(desarmar) + ": " + "; ".join(
                      f"{i.get('nome')}: {i.get('motivo')}"
                      for i in falhas_plat))
    else:
        estado = LIGADO
        resumo = "analise ativa"
    return {"estado": estado, "desarmar": desarmar,
            "falhas_base": falhas_base, "falhas_plataforma": falhas_plat,
            "resumo": resumo, "itens": itens}


def linha_checklist(item):
    nivel = _nivel(item)
    marca = {"ok": "OK", "aviso": "AVISO", "falha": "FALHOU"}[nivel]
    return f"[{marca}] {item.get('nome')}: {item.get('motivo')}"


def texto_botao(estado, detalhe=""):
    detalhe = str(detalhe or "").strip()
    if estado == TESTANDO:
        return f"TESTANDO: {detalhe}" if detalhe else "TESTANDO..."
    if estado == LIGADO:
        return "LIGADO: analise ativa (clique para desligar)"
    if estado == LIGADO_PARCIAL:
        return ("LIGADO PARCIAL: " + detalhe +
                " (clique para desligar)") if detalhe else \
            "LIGADO PARCIAL (clique para desligar)"
    if estado == FALHOU:
        return f"FALHOU: {detalhe}" if detalhe else "FALHOU"
    return "LIGAR MOTOR"


def risco_do_plano_ok(plano):
    """Risco coerente para armar envio. Zero nao dimensiona, nao arma.

    Devolve (ok, faltas). Nao afrouxa nada: margem/capital, risco,
    drawdown e maximo de contratos precisam estar configurados pelo
    trader, como os portoes do Profit ja exigem na conta B3.
    """
    plano = plano or {}
    faltas = []
    if not (plano.get("margem") or plano.get("capital_referencia")):
        faltas.append("margem/capital zerado")
    if not (plano.get("risco_pct") or plano.get("risco_max_reais")):
        faltas.append("risco por operacao zerado")
    if not plano.get("drawdown_maximo"):
        faltas.append("drawdown maximo do dia zerado")
    if not (plano.get("max_contratos_b3") or plano.get("max_contratos")):
        faltas.append("maximo de contratos zerado")
    return (not faltas), faltas
