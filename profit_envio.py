"""Fundação de envio automático no Profit, DESLIGADA por padrão.

Rota oficial externa: ProfitDLL da Nelogica (licença própria, conta de
roteamento habilitada na corretora, senha de roteamento). Dentro do
ProfitPRO, automação oficial é estratégia NTSL no Módulo de Automação.
Não há rota oficial para programa externo mandar ordem "pela janela"
do ProfitPRO, e clique cego em Comprar/Vender não é rota: sem ID, sem
callback e sem reconciliação, não prova nada.

Esta fundação nasce em observação: não carrega DLL, não guarda senha,
não envia. Ligar exige, nesta ordem: licença ProfitDLL confirmada,
roteamento XP confirmado, margens/risco configurados por Josevan,
prova completa em simulador e aval expresso dele por sessão.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

FONTES_OFICIAIS = [
    "https://ajuda.nelogica.com.br/hc/pt-br/articles/11166353435035-Introdu%C3%A7%C3%A3o-ao-Produto-DLL-Real-Time",
    "https://ajuda.nelogica.com.br/hc/pt-br/articles/22396517026203-Ecossistema-ProfitDLL-e-primeiros-passos",
    "https://ajuda.nelogica.com.br/hc/pt-br/articles/13312468554651-Como-rotear-ordens-com-a-ProfitDLL",
    "https://ajuda.nelogica.com.br/hc/pt-br/articles/8865257831195-Como-utilizar-a-Automa%C3%A7%C3%A3o-de-Estrat%C3%A9gias",
    "https://ajuda.nelogica.com.br/hc/pt-br/articles/360041299231-Ordens-OCO-Editor-de-Estrat%C3%A9gias-de-Negocia%C3%A7%C3%A3o",
]

ESTADOS_TERMINAIS = {"executada", "cancelada", "rejeitada", "expirada"}


@dataclass
class IntencaoOrdemProfit:
    conta_id: str
    ativo: str               # contrato vigente exato, ex. WING27
    lado: str                # compra | venda
    quantidade: int
    entry: float
    stop: float
    alvo: float
    id_interno: str = field(default_factory=lambda: uuid.uuid4().hex)
    message_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    local_order_id: int | None = None
    cl_order_id: str | None = None
    status: str = "intencao"  # intencao|enviada|parcial|executada|...
    executado: int = 0
    preco_medio: float | None = None
    criada_em: float = field(default_factory=time.time)
    historico: list = field(default_factory=list)

    def registrar(self, evento, detalhe=""):
        self.historico.append({"ts": time.time(), "evento": evento,
                               "detalhe": detalhe, "status": self.status})


def portoes_de_envio(cfg, plano_b3):
    """Lista (nome, ok, motivo). Envio só com TODOS verdes."""
    envio = (cfg or {}).get("profit_envio") or {}
    plano = plano_b3 or {}
    return [
        ("chave geral", bool(envio.get("habilitado")),
         "profit_envio.habilitado desligado por padrão"),
        ("licença ProfitDLL", bool(envio.get("licenca_confirmada")),
         "licença de roteamento não confirmada com a Nelogica"),
        ("roteamento XP", bool(envio.get("roteamento_xp_confirmado")),
         "habilitação de roteamento na XP não confirmada"),
        ("prova em simulador", bool(envio.get("prova_simulador_ok")),
         "ciclo completo em simulador ainda não provado"),
        ("margens e risco", bool(
            (plano.get("margem") or plano.get("capital_referencia"))
            and (plano.get("risco_pct") or plano.get("risco_max_reais"))
            and plano.get("drawdown_maximo")
            and (plano.get("max_contratos_b3")
                 or plano.get("max_contratos"))),
         "capital/margem, risco, drawdown e máximo WIN por configurar"),
        ("aval da sessão", bool(envio.get("aval_sessao")),
         "aval expresso de Josevan nesta sessão ainda não dado"),
    ]


def pode_enviar_profit(cfg, plano_b3):
    portoes = portoes_de_envio(cfg, plano_b3)
    fechados = [f"{nome}: {motivo}" for nome, ok, motivo in portoes if not ok]
    return (not fechados), fechados


class EnvioProfitDesligado(RuntimeError):
    pass


def enviar_ordem_profit(cfg, plano_b3, intencao):
    """Nunca envia com portão fechado. Com todos verdes, ainda exige a
    implementação ProfitDLL validada em simulador, que é etapa própria:
    esta fundação não carrega DLL nem guarda senha de roteamento."""
    ok, fechados = pode_enviar_profit(cfg, plano_b3)
    if not ok:
        raise EnvioProfitDesligado(
            "Envio Profit bloqueado: " + "; ".join(fechados))
    raise EnvioProfitDesligado(
        "Portões verdes, mas o adaptador ProfitDLL ainda não foi validado "
        "em simulador; nenhum envio a partir desta fundação.")


def aplicar_callback(intencao, status, executado=None, preco_medio=None,
                     cl_order_id=None):
    """Transição só por callback + GetOrderDetails, nunca por retorno
    síncrono. Callback nunca dispara ordem nova aqui dentro."""
    intencao.status = status
    if executado is not None:
        intencao.executado = int(executado)
    if preco_medio is not None:
        intencao.preco_medio = float(preco_medio)
    if cl_order_id:
        intencao.cl_order_id = str(cl_order_id)
    intencao.registrar("callback", status)
    return intencao


def bracket_apos_execucao(intencao):
    """DLL não tem OCO nativo: alvo e stop nascem só da quantidade
    executada, como ordens separadas, e a execução de uma cancela a
    outra aguardando status terminal. Devolve o plano, não envia."""
    if intencao.executado <= 0:
        return None
    lado_saida = "venda" if intencao.lado == "compra" else "compra"
    return {
        "alvo": {"lado": lado_saida, "tipo": "limit",
                 "preco": intencao.alvo, "quantidade": intencao.executado},
        "stop": {"lado": lado_saida, "tipo": "stop_limit",
                 "disparo": intencao.stop,
                 "quantidade": intencao.executado},
        "regra": ("executada uma saída, cancelar a oposta e aguardar "
                  "status terminal; divergência pausa entradas e "
                  "reconcilia posição antes de qualquer ordem nova"),
    }
