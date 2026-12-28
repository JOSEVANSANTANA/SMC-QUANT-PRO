"""Envio automático no Profit via ProfitDLL: botoes, portoes e bracket.

Desenho (28/12/2026, pedido de Josevan):
- botao ligar/desligar POR PLATAFORMA: Tradovate e Profit separados,
  estado persistido na config; Profit nasce DESLIGADO;
- ligar o Profit exige TODOS os portoes provados (DLL presente e
  licença válida, roteamento habilitado na corretora, conta B3 com
  margens/risco não zerados, prova em simulador registrada, estação
  Profit ativa vinculada a conta B3). Portao faltando: o botao não
  liga e a interface diz exatamente qual falta;
- a DLL não tem OCO nativo: o bracket stop/alvo e máquina de estados
  NOSSA, por tranche executada, com cancelamento da saida oposta e
  espera de status terminal;
- timeout sem callback e resultado DESCONHECIDO: pausa entradas,
  reconcilia por LocalOrderID/ClOrderID/MessageID e NUNCA reenvia as
  cegas. Idempotencia por id_interno persistido em registro JSONL;
- desligar o botao para entradas novas, mas a proteção de posicao ja
  aberta (bracket/cancelamento OCO) continua até zerar;
- nenhum segredo aqui: senha de roteamento vive no cofre do sistema e
  so atravessa a memoria na hora da chamada (profit_dll.py).

Este modulo não importa interface nem Tradovate. Transporte e
injetavel: ProfitDLLNativa em producao, DLL falsa nos testes.
"""
from __future__ import annotations

import copy
import json
import os
import queue
import re
import threading
import time
import uuid
from dataclasses import dataclass, field

try:
    import profit_dll as _dll
except Exception:  # pragma: no cover
    _dll = None

FONTES_OFICIAIS = [
    "https://ajuda.nelogica.com.br/hc/pt-br/articles/11166353435035-Introdu%C3%A7%C3%A3o-ao-Produto-DLL-Real-Time",
    "https://ajuda.nelogica.com.br/hc/pt-br/articles/22396517026203-Ecossistema-ProfitDLL-e-primeiros-passos",
    "https://ajuda.nelogica.com.br/hc/pt-br/articles/13312468554651-Como-rotear-ordens-com-a-ProfitDLL",
    "https://ajuda.nelogica.com.br/hc/pt-br/articles/8865257831195-Como-utilizar-a-Automa%C3%A7%C3%A3o-de-Estrat%C3%A9gias",
    "https://ajuda.nelogica.com.br/hc/pt-br/articles/360041299231-Ordens-OCO-Editor-de-Estrat%C3%A9gias-de-Negocia%C3%A7%C3%A3o",
]

ESTADOS_TERMINAIS = {"executada", "cancelada", "rejeitada", "expirada",
                     "parcial_cancelada", "parcial_expirada",
                     "parcial_rejeitada", "encerrada_dia",
                     "cancelada_admin", "nao_criada"}
_TIPO_CODIGO = {"market": 1, "limit": 2, "stop_limit": 4}
_LADO_CODIGO = {"compra": 1, "venda": 2}
_CONTADOR_MESSAGE = [int(time.time()) % 1_000_000_000]
_LOCK_MESSAGE = threading.Lock()


def _novo_message_id():
    with _LOCK_MESSAGE:
        _CONTADOR_MESSAGE[0] += 1
        return int(time.time()) * 1000 + (_CONTADOR_MESSAGE[0] % 1000)


def config_padrao_profit():
    """Config editavel do Profit. Segredo so cifrado (*_enc), vazio."""
    return {
        "habilitado": False,
        # "profitdll" ou "boleta" (coordenada+imagem, conta selecionada
        # e calibrada, Simulador ou XP real, ver profit_boleta.py).
        "rota": "profitdll",
        "boleta_calibracao_simulador_path": "",
        "boleta_calibracao_real_path": "",
        "boleta_calibracao_path": "",  # legado, só do ambiente gravado
        "boleta_estrategia": "prova smc 100",
        "boleta_gain_ticks": 200,
        "boleta_loss_ticks": 100,
        "boleta_stop_offset_ticks": 30,
        "boleta_registro_path": "",
        "ambiente": "simulador",
        "dll_path": "",
        "broker_id": 0,
        "account_id": "",
        "sub_account_id": "",
        "conta_id_smc": "conta_b3_profit",
        "corretora": "XP",
        "exchange": "F",
        "tipo_entrada": "limit",
        "stop_limit_offset_pontos": 25,
        "timeout_callback_seg": 15,
        "timeout_cancelamento_seg": 15,
        "licenca_confirmada": False,
        "licenca_confirmada_em": "",
        "roteamento_confirmado": False,
        "roteamento_confirmado_em": "",
        "prova_simulador_ok": False,
        "prova_simulador_registro": "",
        "prova_simulador_em": "",
        "segredos_enc": {
            "chave_ativacao_enc": "",
            "usuario_enc": "",
            "senha_login_enc": "",
            "senha_roteamento_enc": "",
        },
    }


def normalizar_config_profit(cfg):
    envio = dict((cfg or {}).get("profit_envio") or {})
    padrao = config_padrao_profit()
    for chave, valor in padrao.items():
        if chave == "segredos_enc":
            seg = dict(envio.get("segredos_enc") or {})
            for k, v in valor.items():
                seg.setdefault(k, v)
            envio["segredos_enc"] = seg
        else:
            envio.setdefault(chave, copy.deepcopy(valor))
    if envio.get("roteamento_xp_confirmado") \
            and not envio.get("roteamento_confirmado"):
        envio["roteamento_confirmado"] = True
    envio["ambiente"] = ("real" if str(envio.get("ambiente")).lower()
                         == "real" else "simulador")
    rota = str(envio.get("rota") or "").strip().lower()
    if rota == "boleta_simulador":  # nome antigo, de quando era só simulador
        rota = "boleta"
    envio["rota"] = rota if rota in ("profitdll", "boleta") else "profitdll"
    return envio


def caminho_calibracao_boleta(cfg, ambiente=None):
    """Calibração separada por conta; simulador nunca vira real."""
    envio = normalizar_config_profit(cfg)
    ambiente = str(ambiente or envio.get("ambiente") or "").strip().lower()
    caminho = str(envio.get(f"boleta_calibracao_{ambiente}_path")
                  or "").strip()
    if caminho:
        return caminho
    if ambiente == str(envio.get("ambiente") or "").strip().lower():
        return str(envio.get("boleta_calibracao_path") or "").strip()
    return ""


def _conta_b3_da_config(cfg):
    envio = normalizar_config_profit(cfg)
    contas = (cfg or {}).get("contas") or []
    conta = next((c for c in contas
                  if c.get("id") == envio.get("conta_id_smc")), None)
    if conta is None:
        conta = next((c for c in contas
                      if c.get("plataforma") == "profit"), None)
    return conta


def _plano_b3_da_config(cfg, plano_b3=None):
    if plano_b3:
        return dict(plano_b3)
    conta = _conta_b3_da_config(cfg)
    return dict((conta or {}).get("plano_trading") or {})


def portoes_ligar_profit(cfg, plano_b3=None, dll_existe=None,
                         boleta_estado=None):
    """Portoes para LIGAR o botao Profit. Lista de dicts nome/ok/motivo.

    Rota boleta, decisão de Josevan em 28/12/2026 sem trava de conta:
    estação ativa, margens/risco B3 configurados por ele e conta calibrada
    conferida por imagem, Simulador ou XP real. Rota DLL: portões intactos.
    """
    envio = normalizar_config_profit(cfg)
    plano = _plano_b3_da_config(cfg, plano_b3)
    caminho = str(envio.get("dll_path") or "").strip()
    if dll_existe is None:
        dll_existe = bool(caminho) and os.path.isfile(caminho)
    faltas_dll = []
    if not caminho:
        faltas_dll.append("caminho da ProfitDLL não configurado")
    elif not dll_existe:
        faltas_dll.append(f"ProfitDLL não encontrada em {caminho}")
    if not envio.get("licenca_confirmada"):
        faltas_dll.append(
            "licença ProfitDLL não confirmada (chave de ativação da "
            "Nelogica e do Josevan)")

    faltas_rot = []
    if not envio.get("roteamento_confirmado"):
        faltas_rot.append(
            f"roteamento não confirmado na corretora "
            f"({envio.get('corretora') or 'XP'})")
    if not int(envio.get("broker_id") or 0):
        faltas_rot.append("broker_id da conta de roteamento não "
                          "configurado (vem de GetAccounts)")
    if not str(envio.get("account_id") or "").strip():
        faltas_rot.append("account_id da conta de roteamento não "
                          "configurado")

    faltas_risco = []
    if not (plano.get("margem") or plano.get("capital_referencia")):
        faltas_risco.append("capital/margem em reais zerado")
    if not (plano.get("risco_pct") or plano.get("risco_max_reais")):
        faltas_risco.append("risco por operação zerado")
    if not plano.get("drawdown_maximo"):
        faltas_risco.append("drawdown máximo do dia zerado")
    if not (plano.get("max_contratos_b3") or plano.get("max_contratos")):
        faltas_risco.append("máximo de contratos WIN zerado")

    faltas_prova = []
    if not envio.get("prova_simulador_ok"):
        faltas_prova.append("prova em simulador não registrada")
    elif not str(envio.get("prova_simulador_registro") or "").strip():
        faltas_prova.append(
            "prova em simulador sem registro (data, ordem, bracket, "
            "cancelamento e reconciliação)")

    conta_b3 = _conta_b3_da_config(cfg)
    estações = (cfg or {}).get("estacoes") or []
    est_ok = any(
        e.get("plataforma") == "profit" and e.get("ativa")
        and conta_b3 is not None
        and e.get("conta_id") == conta_b3.get("id")
        and conta_b3.get("plataforma") == "profit"
        for e in estações)
    faltas_est = [] if est_ok else [
        "nenhuma estação Profit ativa vinculada a conta B3 "
        "(aba Plataformas)"]

    def _portao(nome, faltas, ok_texto):
        return {"nome": nome, "ok": not faltas,
                "motivo": ok_texto if not faltas else "; ".join(faltas)}

    if envio.get("rota") == "boleta":
        faltas_conta = []
        caminho = caminho_calibracao_boleta(cfg)
        if not caminho:
            faltas_conta.append(
                f"calibração da conta {envio.get('ambiente')} não "
                "configurada: calibrar a boleta na conta selecionada")
        elif not os.path.isfile(caminho):
            faltas_conta.append(
                f"arquivo de calibração da conta {envio.get('ambiente')} "
                f"não encontrado: {caminho}")
        estado = boleta_estado or {}
        if isinstance(estado, bool):
            estado = {"ok": estado, "motivos": []}
        if not estado.get("ok"):
            faltas_conta += list(estado.get("motivos") or [
                "conta calibrada não conferida por imagem agora (captura "
                "fresca da boleta ancorada com rótulo exato)"])
        elif str(estado.get("ambiente") or "").lower() != \
                str(envio.get("ambiente") or "").lower():
            faltas_conta.append(
                f"imagem conferiu conta {estado.get('ambiente')}, mas o "
                f"ambiente selecionado é {envio.get('ambiente')}")
        return [
            _portao("conta calibrada conferida por imagem", faltas_conta,
                    f"boleta ancorada em {envio.get('ambiente')} conferida "
                    "por imagem"),
            _portao("conta B3 com margens e risco", faltas_risco,
                    "margem, risco, drawdown e máximo WIN configurados"),
            _portao("estação Profit ativa na conta B3", faltas_est,
                    "estação Profit ativa vinculada a conta B3"),
        ]

    return [
        _portao("DLL presente e licença válida", faltas_dll,
                "DLL presente e licença confirmada"),
        _portao("roteamento habilitado na corretora", faltas_rot,
                "roteamento confirmado com broker/conta configurados"),
        _portao("conta B3 com margens e risco", faltas_risco,
                "margem, risco, drawdown e máximo WIN configurados"),
        _portao("prova em simulador registrada", faltas_prova,
                "ciclo completo em simulador registrado"),
        _portao("estação Profit ativa na conta B3", faltas_est,
                "estação Profit ativa vinculada a conta B3"),
    ]


def faltando_para_ligar(cfg, plano_b3=None, dll_existe=None,
                        boleta_estado=None):
    return [f"{p['nome']}: {p['motivo']}"
            for p in portoes_ligar_profit(cfg, plano_b3, dll_existe,
                                          boleta_estado)
            if not p["ok"]]


def tentar_ligar_profit(cfg, plano_b3=None, dll_existe=None,
                        boleta_estado=None):
    """Botao Profit: liga so com todos os portoes. (ok, faltas, cfg)."""
    novo = copy.deepcopy(cfg or {})
    faltas = faltando_para_ligar(novo, plano_b3, dll_existe, boleta_estado)
    envio = normalizar_config_profit(novo)
    envio["habilitado"] = not faltas
    novo["profit_envio"] = envio
    botoes = dict(novo.get("envio_plataformas") or {})
    botoes["profit"] = {"envio_automatico": not faltas}
    novo["envio_plataformas"] = botoes
    return (not faltas), faltas, novo


def desligar_profit(cfg):
    novo = copy.deepcopy(cfg or {})
    envio = normalizar_config_profit(novo)
    envio["habilitado"] = False
    novo["profit_envio"] = envio
    botoes = dict(novo.get("envio_plataformas") or {})
    botoes["profit"] = {"envio_automatico": False}
    novo["envio_plataformas"] = botoes
    return novo


def botao_profit_ligado(cfg, plano_b3=None, dll_existe=None,
                        boleta_estado=None):
    """Estado EFETIVO: config ligada com portao faltando = desligado."""
    envio = normalizar_config_profit(cfg)
    faltas = faltando_para_ligar(cfg, plano_b3, dll_existe, boleta_estado)
    if not envio.get("habilitado"):
        return False, faltas
    return (not faltas), faltas


def botao_tradovate_ligado(cfg):
    botoes = (cfg or {}).get("envio_plataformas") or {}
    tv = botoes.get("tradovate") or {}
    if "envio_automatico" in tv:
        return bool(tv.get("envio_automatico"))
    return bool(((cfg or {}).get("tradovate") or {}).get("auto_ativo"))


def portoes_de_envio(cfg, plano_b3=None, boleta_estado=None):
    """Compatibilidade: lista (nome, ok, motivo), chave geral + portoes."""
    envio = normalizar_config_profit(cfg)
    portoes = [("chave geral", bool(envio.get("habilitado")),
                "botao de envio automático do Profit desligado")]
    portoes += [(p["nome"], p["ok"], p["motivo"])
                for p in portoes_ligar_profit(cfg, plano_b3,
                                              boleta_estado=boleta_estado)]
    return portoes


def pode_enviar_profit(cfg, plano_b3=None, dll_existe=None,
                       boleta_estado=None):
    ligado, faltas = botao_profit_ligado(cfg, plano_b3, dll_existe,
                                         boleta_estado)
    if not normalizar_config_profit(cfg).get("habilitado"):
        faltas = ["botao de envio automático do Profit desligado"] + faltas
    return ligado, faltas


class EnvioProfitDesligado(RuntimeError):
    pass


class EnvioProfitBloqueado(RuntimeError):
    pass


@dataclass
class PedidoProfit:
    papel: str
    lado: str
    tipo: str
    quantidade: int
    preco: float | None = None
    preco_disparo: float | None = None
    message_id: int = field(default_factory=_novo_message_id)
    local_order_id: int | None = None
    cl_order_id: str | None = None
    status: str = "intencao"
    executado: int = 0
    restante: int | None = None
    preco_medio: float | None = None
    enviado_em: float | None = None
    ultimo_callback_em: float | None = None
    cancelamento_pedido_em: float | None = None
    resultado_desconhecido: bool = False
    historico: list = field(default_factory=list)

    @property
    def terminal(self):
        return self.status in ESTADOS_TERMINAIS

    def registrar(self, evento, detalhe=""):
        self.historico.append({"ts": time.time(), "evento": evento,
                               "detalhe": str(detalhe)[:300],
                               "status": self.status})

    def para_dict(self):
        return {k: getattr(self, k) for k in (
            "papel", "lado", "tipo", "quantidade", "preco",
            "preco_disparo", "message_id", "local_order_id",
            "cl_order_id", "status", "executado", "restante",
            "preco_medio", "enviado_em", "cancelamento_pedido_em",
            "resultado_desconhecido")}


@dataclass
class TrancheBracket:
    quantidade: int
    alvo: PedidoProfit | None = None
    stop: PedidoProfit | None = None
    estado: str = "aberta"
    reposicao_feita: bool = False

    @property
    def fechado(self):
        return max(self.alvo.executado if self.alvo else 0,
                   self.stop.executado if self.stop else 0)

    def para_dict(self):
        return {"quantidade": self.quantidade, "estado": self.estado,
                "alvo": self.alvo.para_dict() if self.alvo else None,
                "stop": self.stop.para_dict() if self.stop else None}


@dataclass
class IntencaoOrdemProfit:
    conta_id: str
    ativo: str
    lado: str
    quantidade: int
    entry: float
    stop: float
    alvo: float
    moeda: str = "BRL"
    ambiente: str = "simulador"
    id_interno: str = field(default_factory=lambda: uuid.uuid4().hex)
    message_id: int = field(default_factory=_novo_message_id)
    local_order_id: int | None = None
    cl_order_id: str | None = None
    status: str = "intencao"
    executado: int = 0
    preco_medio: float | None = None
    criada_em: float = field(default_factory=time.time)
    historico: list = field(default_factory=list)
    entrada: PedidoProfit | None = None
    tranches: list = field(default_factory=list)
    pausada_motivo: str = ""
    posicao_esperada: int = 0
    posicao_conhecida: int | None = None

    def registrar(self, evento, detalhe=""):
        self.historico.append({"ts": time.time(), "evento": evento,
                               "detalhe": str(detalhe)[:300],
                               "status": self.status})

    def pedidos(self):
        lista = [self.entrada] if self.entrada else []
        for t in self.tranches:
            lista += [p for p in (t.alvo, t.stop) if p]
        return lista

    def sincronizar_da_entrada(self):
        if self.entrada:
            self.local_order_id = self.entrada.local_order_id
            self.cl_order_id = self.entrada.cl_order_id
            self.executado = self.entrada.executado
            self.preco_medio = self.entrada.preco_medio
            self.message_id = self.entrada.message_id
        sinal = 1 if self.lado == "compra" else -1
        fechado = sum(t.fechado for t in self.tranches)
        self.posicao_esperada = sinal * max(0, self.executado - fechado)

    def para_dict(self):
        self.sincronizar_da_entrada()
        return {
            "id_interno": self.id_interno, "conta_id": self.conta_id,
            "ativo": self.ativo, "lado": self.lado,
            "quantidade": self.quantidade, "entry": self.entry,
            "stop": self.stop, "alvo": self.alvo, "moeda": self.moeda,
            "ambiente": self.ambiente, "status": self.status,
            "executado": self.executado,
            "posicao_esperada": self.posicao_esperada,
            "pausada_motivo": self.pausada_motivo,
            "entrada": self.entrada.para_dict() if self.entrada else None,
            "tranches": [t.para_dict() for t in self.tranches],
            "ts": time.time(),
        }


def aplicar_callback(intencao, status, executado=None, preco_medio=None,
                     cl_order_id=None):
    intencao.status = status
    if executado is not None:
        intencao.executado = int(executado)
    if preco_medio is not None:
        intencao.preco_medio = float(preco_medio)
    if cl_order_id:
        intencao.cl_order_id = str(cl_order_id)
    intencao.registrar("callback", status)
    return intencao


def bracket_apos_execucao(intencao, offset_pontos=25):
    """Plano do bracket (não envia). DLL não tem OCO nativo."""
    if intencao.executado <= 0:
        return None
    lado_saida = "venda" if intencao.lado == "compra" else "compra"
    limite_stop = (intencao.stop - offset_pontos
                   if lado_saida == "venda"
                   else intencao.stop + offset_pontos)
    return {
        "alvo": {"lado": lado_saida, "tipo": "limit",
                 "preco": intencao.alvo, "quantidade": intencao.executado},
        "stop": {"lado": lado_saida, "tipo": "stop_limit",
                 "disparo": intencao.stop, "preco": limite_stop,
                 "quantidade": intencao.executado},
        "regra": ("executada uma saida, cancelar a oposta e aguardar "
                  "status terminal; divergência pausa entradas e "
                  "reconcilia posicao antes de qualquer ordem nova"),
    }


_ATIVO_GENERICO = re.compile(r"^(WIN|WDO|IND|DOL)(FUT)?$")

_TICK_B3 = {"WIN": 5.0, "IND": 5.0, "WDO": 0.5, "DOL": 0.5}


def tick_b3(ativo):
    simbolo = str(ativo or "").upper().strip()
    for raiz in sorted(_TICK_B3, key=len, reverse=True):
        if simbolo.startswith(raiz):
            return _TICK_B3[raiz]
    return None


def geometria_efetiva_boleta(cfg, acao, entry, stop, alvo, ativo):
    """Stop/alvo que a boleta REALMENTE coloca, pela estrategia OCO.

    A estrategia selecionada na boleta (ex. prova smc 100) nasce com
    gain/loss em ticks proprios: o bracket nao e o stop/alvo do
    cenario, e gain_ticks/loss_ticks da config espelhada. Ate
    28/12/2026 esses campos existiam na tela e nao eram usados em
    lugar nenhum: o dimensionamento media o stop do cenario (50
    ticks) e a boleta colocava loss de 100 ticks, risco real o
    dobro do dimensionado, com R:R efetivo 1:1 contra o minimo 1:2
    do plano. Aqui a geometria efetiva substitui a do cenario ANTES
    do piso de qualidade e do dimensionamento. Sem estrategia OCO
    configurada (gain/loss zerados), devolve a geometria intacta.
    """
    envio = normalizar_config_profit(cfg)
    tick = tick_b3(ativo)
    try:
        gain = int(float(envio.get("boleta_gain_ticks") or 0))
        loss = int(float(envio.get("boleta_loss_ticks") or 0))
        entry = float(entry); stop = float(stop); alvo = float(alvo)
    except (TypeError, ValueError):
        return {"ajustado": False}
    if not tick or gain <= 0 or loss <= 0 or entry <= 0:
        return {"ajustado": False}
    if acao == "BUY":
        novo_stop, novo_alvo = entry - loss * tick, entry + gain * tick
    elif acao == "SELL":
        novo_stop, novo_alvo = entry + loss * tick, entry - gain * tick
    else:
        return {"ajustado": False}
    if abs(novo_stop - stop) < 1e-9 and abs(novo_alvo - alvo) < 1e-9:
        return {"ajustado": False, "gain_ticks": gain, "loss_ticks": loss,
                "rr_efetivo": gain / loss if loss else 0}
    return {
        "ajustado": True, "stop": novo_stop, "alvo": novo_alvo,
        "gain_ticks": gain, "loss_ticks": loss,
        "rr_efetivo": gain / loss if loss else 0,
        "motivo": (
            f"OCO da boleta manda na geometria: gain {gain} ticks / "
            f"loss {loss} ticks (R:R efetivo 1:{gain / loss:.2f}); "
            f"stop {stop:g} -> {novo_stop:g}, alvo {alvo:g} -> "
            f"{novo_alvo:g}. Piso e dimensionamento medem o bracket "
            "que a boleta coloca, nao o do cenario."),
    }


def validar_geometria_oco(cfg, intencao, rr_minimo=None):
    """Intencao boleta tem de caber no bracket OCO configurado.

    Loss da OCO maior que o stop da intencao = risco real maior que
    o dimensionado: recusa nomeando os ticks e o ajuste na
    estrategia. Gain menor que o alvo = alvo que nunca paga.
    R:R efetivo da OCO abaixo do minimo do plano tambem recusa:
    gain 100/loss 100 e 1:1, nao passa no piso 1:2 dele.
    """
    envio = normalizar_config_profit(cfg)
    if envio.get("rota") != "boleta":
        return []
    tick = tick_b3(intencao.ativo)
    try:
        gain = int(float(envio.get("boleta_gain_ticks") or 0))
        loss = int(float(envio.get("boleta_loss_ticks") or 0))
    except (TypeError, ValueError):
        gain = loss = 0
    if not tick or gain <= 0 or loss <= 0:
        return []
    erros = []
    stop_tk = abs(float(intencao.entry) - float(intencao.stop)) / tick
    alvo_tk = abs(float(intencao.alvo) - float(intencao.entry)) / tick
    if loss > stop_tk + 0.5:
        erros.append(
            f"bracket OCO loss {loss} ticks maior que o stop "
            f"dimensionado ({stop_tk:g} ticks): risco real seria "
            f"{loss / stop_tk:.1f}x o dimensionado; ajustar a "
            f"estrategia da boleta para loss <= {stop_tk:g} ticks "
            "ou dimensionar pelo loss da OCO")
    if gain < alvo_tk - 0.5:
        erros.append(
            f"bracket OCO gain {gain} ticks menor que o alvo "
            f"({alvo_tk:g} ticks): a boleta fecha antes do alvo do "
            "cenario; ajustar a estrategia ou o alvo")
    if rr_minimo:
        rr_oco = gain / loss if loss else 0
        if rr_oco < float(rr_minimo):
            erros.append(
                f"R:R efetivo da OCO 1:{rr_oco:.2f} (gain {gain} / "
                f"loss {loss} ticks) abaixo do minimo 1:"
                f"{float(rr_minimo):g} do plano; ajustar a estrategia "
                f"da boleta (ex. gain {int(float(rr_minimo)) * loss} "
                f"com loss {loss}, ou loss {gain // int(float(rr_minimo))} "
                f"com gain {gain}) e espelhar gain/loss na config")
    return erros


def validar_intencao(cfg, intencao, rr_minimo=None):
    """Mismatch conta/moeda/ativo/ambiente: recusa, nunca corrige."""
    envio = normalizar_config_profit(cfg)
    erros = []
    if intencao.conta_id != envio.get("conta_id_smc"):
        erros.append(
            f"conta divergente: intencao e {intencao.conta_id}, "
            f"config Profit e {envio.get('conta_id_smc')}")
    if intencao.moeda != "BRL":
        erros.append(f"moeda divergente: intencao {intencao.moeda}, "
                     "conta B3 e BRL; sem conversao")
    ativo = str(intencao.ativo or "").upper().strip()
    if not ativo or _ATIVO_GENERICO.match(ativo) or ativo.endswith("FUT"):
        erros.append(
            f"ativo {ativo or '-'} não e contrato vigente exato "
            "(ex. WING27); agregador não roteia")
    elif not ativo.startswith(("WIN", "WDO", "IND", "DOL")):
        erros.append(f"ativo {ativo} fora do escopo B3 configurado")
    if intencao.ambiente != envio.get("ambiente"):
        erros.append(
            f"ambiente divergente: intencao {intencao.ambiente}, "
            f"config {envio.get('ambiente')}")
    if intencao.lado not in _LADO_CODIGO:
        erros.append(f"lado invalido: {intencao.lado}")
    if int(intencao.quantidade or 0) <= 0:
        erros.append("quantidade deve ser positiva")
    if intencao.lado == "compra" and not (
            intencao.stop < intencao.entry < intencao.alvo):
        erros.append("geometria compra invalida: stop < entrada < alvo")
    if intencao.lado == "venda" and not (
            intencao.alvo < intencao.entry < intencao.stop):
        erros.append("geometria venda invalida: alvo < entrada < stop")
    erros += validar_geometria_oco(cfg, intencao, rr_minimo=rr_minimo)
    return erros


class GerenciadorEnvioProfit:
    """Máquina de estados: entrada -> bracket OCO nosso -> reconciliação."""

    def __init__(self, cfg, plano_b3=None, transporte=None, log=None,
                 registro_path=None, relogio=time.time, dll_existe=None):
        self.cfg = copy.deepcopy(cfg or {})
        self.plano_b3 = plano_b3
        self.transporte = transporte
        self.log = log or (lambda *_a: None)
        self.registro_path = registro_path
        self.relogio = relogio
        self.dll_existe = dll_existe
        self.intencoes = {}
        self._fila = queue.Queue()
        self._pendentes = []
        self._lock = threading.RLock()
        self._consumidor = None
        self._parar = threading.Event()
        self.pausado_motivo = ""
        if transporte is not None and hasattr(transporte,
                                              "definir_callbacks"):
            transporte.definir_callbacks({
                "estado": lambda t, r: self._fila.put(("estado", t, r)),
                "conta": lambda c: self._fila.put(("conta", c)),
                "posicao": lambda p: self._fila.put(("posicao", p)),
                "ordem": lambda local, cl: self._fila.put(
                    ("ordem", local, cl)),
                "mensagem": lambda m: self._fila.put(("mensagem", m)),
            })
        self._carregar_registro()

    def _registrar(self, intencao):
        if not self.registro_path:
            return
        try:
            os.makedirs(os.path.dirname(
                os.path.abspath(self.registro_path)), exist_ok=True)
            with open(self.registro_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(intencao.para_dict(),
                                   ensure_ascii=False) + "\n")
        except Exception as e:
            self.log(f"Profit: não gravou registro de ordem: {e}")

    @staticmethod
    def _pedido_de_dict(d):
        if not d:
            return None
        p = PedidoProfit(papel=d["papel"], lado=d["lado"], tipo=d["tipo"],
                         quantidade=int(d["quantidade"]),
                         preco=d.get("preco"),
                         preco_disparo=d.get("preco_disparo"),
                         message_id=int(d.get("message_id") or 0))
        for k in ("local_order_id", "cl_order_id", "status", "executado",
                  "restante", "preco_medio", "enviado_em",
                  "cancelamento_pedido_em", "resultado_desconhecido"):
            if k in d:
                setattr(p, k, d[k])
        return p

    def _carregar_registro(self):
        if not self.registro_path or not os.path.isfile(
                self.registro_path):
            return
        try:
            with open(self.registro_path, encoding="utf-8") as f:
                linhas = f.readlines()
        except Exception:
            return
        for linha in linhas:
            try:
                d = json.loads(linha)
                intencao = IntencaoOrdemProfit(
                    conta_id=d["conta_id"], ativo=d["ativo"],
                    lado=d["lado"], quantidade=int(d["quantidade"]),
                    entry=float(d["entry"]), stop=float(d["stop"]),
                    alvo=float(d["alvo"]), moeda=d.get("moeda") or "BRL",
                    ambiente=d.get("ambiente") or "simulador",
                    id_interno=d["id_interno"])
            except Exception:
                continue
            intencao.status = d.get("status") or "intencao"
            intencao.pausada_motivo = d.get("pausada_motivo") or ""
            intencao.entrada = self._pedido_de_dict(d.get("entrada"))
            for td in d.get("tranches") or []:
                intencao.tranches.append(TrancheBracket(
                    quantidade=int(td["quantidade"]),
                    estado=td.get("estado") or "aberta",
                    alvo=self._pedido_de_dict(td.get("alvo")),
                    stop=self._pedido_de_dict(td.get("stop"))))
            intencao.sincronizar_da_entrada()
            self.intencoes[intencao.id_interno] = intencao

    def conectar(self, timeout_seg=30.0):
        if self.transporte is None:
            raise EnvioProfitBloqueado(
                "transporte ProfitDLL não configurado")
        resultado = self.transporte.conectar(timeout_seg=timeout_seg)
        self.iniciar_consumidor()
        return resultado

    def iniciar_consumidor(self):
        if self._consumidor and self._consumidor.is_alive():
            return
        self._parar.clear()

        def _loop():
            while not self._parar.is_set():
                try:
                    evento = self._fila.get(timeout=0.5)
                except queue.Empty:
                    self.verificar_timeouts()
                    continue
                try:
                    self._processar(evento)
                except Exception as e:
                    self.log(f"Profit: erro processando callback: {e}")

        self._consumidor = threading.Thread(
            target=_loop, daemon=True, name="profit-callbacks")
        self._consumidor.start()

    def parar_consumidor(self):
        self._parar.set()

    def processar_eventos(self):
        n = 0
        while True:
            try:
                evento = self._fila.get_nowait()
            except queue.Empty:
                break
            self._processar(evento)
            n += 1
        pendentes, self._pendentes = self._pendentes, []
        for evento in pendentes:
            if self._processar(evento, guardar_orfao=False):
                n += 1
            else:
                self._pendentes.append(evento)
        return n

    def enviar_intencao(self, intencao):
        with self._lock:
            existente = self.intencoes.get(intencao.id_interno)
            if existente is not None and existente.status != "intencao":
                self.log(
                    f"Profit: intencao {intencao.id_interno} ja existe "
                    f"({existente.status}); reenvio recusado")
                return existente
            ligado, faltas = pode_enviar_profit(
                self.cfg, self.plano_b3, self.dll_existe)
            if not ligado:
                raise EnvioProfitDesligado(
                    "Envio Profit bloqueado: " + "; ".join(faltas))
            if self.pausado_motivo:
                raise EnvioProfitBloqueado(
                    "Envio Profit pausado: " + self.pausado_motivo)
            erros = validar_intencao(self.cfg, intencao)
            if erros:
                raise EnvioProfitBloqueado(
                    "Intenção Profit recusada: " + "; ".join(erros))
            self._conferir_conta_transporte()
            if self.transporte is None:
                raise EnvioProfitBloqueado(
                    "transporte ProfitDLL não configurado")
            envio = normalizar_config_profit(self.cfg)
            tipo = ("market" if envio.get("tipo_entrada") == "market"
                    else "limit")
            pedido = PedidoProfit(
                papel="entrada", lado=intencao.lado, tipo=tipo,
                quantidade=int(intencao.quantidade),
                preco=(None if tipo == "market"
                       else float(intencao.entry)))
            intencao.entrada = pedido
            intencao.status = "enviando"
            intencao.registrar("enviando", intencao.ativo)
            self.intencoes[intencao.id_interno] = intencao
            self._registrar(intencao)
            self._despachar(intencao, pedido)
            intencao.sincronizar_da_entrada()
            self._registrar(intencao)
            self.processar_eventos()
            return intencao

    def _conferir_conta_transporte(self):
        envio = normalizar_config_profit(self.cfg)
        contas = []
        if self.transporte is not None and hasattr(self.transporte,
                                                   "contas"):
            try:
                contas = self.transporte.contas() or []
            except Exception as e:
                raise EnvioProfitBloqueado(
                    f"não conferiu contas de roteamento: {e}") from e
        if not contas:
            return
        alvo = (int(envio.get("broker_id") or 0),
                str(envio.get("account_id") or ""))
        if not any((int(c.get("broker_id") or 0),
                    str(c.get("account_id") or "")) == alvo
                   for c in contas):
            raise EnvioProfitBloqueado(
                "conta de roteamento divergente: config pede broker "
                f"{alvo[0]} conta final {alvo[1][-4:]}, DLL lista "
                "outra(s) conta(s); envio recusado, sem trocar de conta")

    def _despachar(self, intencao, pedido):
        pedido.status = "enviando"
        pedido.enviado_em = self.relogio()
        try:
            local = self.transporte.enviar_ordem({
                "ativo": intencao.ativo, "lado": pedido.lado,
                "lado_codigo": _LADO_CODIGO[pedido.lado],
                "tipo": pedido.tipo,
                "tipo_codigo": _TIPO_CODIGO[pedido.tipo],
                "preco": pedido.preco,
                "preco_disparo": pedido.preco_disparo,
                "quantidade": pedido.quantidade,
                "message_id": pedido.message_id,
            })
        except Exception as e:
            if type(e).__name__ == "EnvioRejeitadoSync":
                pedido.status = "rejeitada"
                pedido.registrar("rejeitada_sync", str(e))
                if pedido.papel == "entrada":
                    intencao.status = "rejeitada"
                else:
                    self._pausar(intencao,
                                 f"saida {pedido.papel} rejeitada: {e}")
                return pedido
            pedido.status = "resultado_desconhecido"
            pedido.resultado_desconhecido = True
            pedido.registrar("resultado_desconhecido", str(e))
            self._pausar(
                intencao,
                f"{pedido.papel} com resultado desconhecido; "
                "reconciliar por callback/MessageID, nunca reenviar")
            if pedido.papel == "entrada":
                intencao.status = "resultado_desconhecido"
            return pedido
        pedido.local_order_id = int(local)
        pedido.status = "enviada"
        pedido.registrar("enviada", f"LocalOrderID {local}")
        if pedido.papel == "entrada":
            intencao.status = "enviada"
        self.log(f"Profit: {pedido.papel} {pedido.lado} "
                 f"{pedido.quantidade} {intencao.ativo} enviada, "
                 f"LocalOrderID {local}")
        return pedido

    def _pausar(self, intencao, motivo):
        intencao.pausada_motivo = motivo
        self.pausado_motivo = motivo
        intencao.registrar("pausada", motivo)
        self.log(f"Profit PAUSADO: {motivo}")
        self._registrar(intencao)

    def retomar(self):
        self.pausado_motivo = ""
        for intencao in self.intencoes.values():
            intencao.pausada_motivo = ""

    def cancelar_pedido(self, intencao, pedido, motivo=""):
        if pedido.terminal or pedido.cancelamento_pedido_em:
            return pedido
        if not pedido.local_order_id and not pedido.cl_order_id:
            self._pausar(intencao,
                         f"cancelamento de {pedido.papel} sem ID "
                         "conhecido; aguardar callback")
            return pedido
        pedido.cancelamento_pedido_em = self.relogio()
        pedido.registrar("cancelamento_pedido", motivo)
        try:
            self.transporte.cancelar_ordem(
                pedido.local_order_id, pedido.cl_order_id,
                _novo_message_id())
        except Exception as e:
            if type(e).__name__ == "EnvioRejeitadoSync":
                pedido.cancelamento_pedido_em = None
                self._pausar(intencao,
                             f"cancelamento de {pedido.papel} "
                             f"rejeitado: {e}")
            else:
                pedido.resultado_desconhecido = True
                self._pausar(intencao,
                             f"cancelamento de {pedido.papel} com "
                             "resultado desconhecido; aguardar status "
                             "terminal, não presumir cancelada")
            self._registrar(intencao)
            return pedido
        if pedido.status not in ESTADOS_TERMINAIS:
            pedido.status = "cancelamento_pendente"
        self._registrar(intencao)
        return pedido

    def cancelar_entrada(self, id_interno, motivo="cancelamento manual"):
        intencao = self.intencoes[id_interno]
        if intencao.entrada and not intencao.entrada.terminal:
            self.cancelar_pedido(intencao, intencao.entrada, motivo)
        return intencao

    def _achar_pedido(self, local=None, cl=None, message_id=None):
        for intencao in self.intencoes.values():
            for pedido in intencao.pedidos():
                if local and pedido.local_order_id == int(local):
                    return intencao, pedido
                if cl and pedido.cl_order_id == str(cl):
                    return intencao, pedido
                if message_id and pedido.message_id == int(message_id):
                    return intencao, pedido
        return None, None

    def _processar(self, evento, guardar_orfao=True):
        tipo = evento[0]
        if tipo == "estado":
            self.log(f"ProfitDLL estado {evento[1]}={evento[2]}")
            return True
        if tipo == "conta":
            conta = evento[1]
            self.log("ProfitDLL conta de roteamento broker "
                     f"{conta.get('broker_id')} final "
                     f"{str(conta.get('account_id') or '')[-4:]}")
            return True
        if tipo == "posicao":
            return self._ao_posicao(evento[1])
        if tipo == "mensagem":
            return self._ao_mensagem(evento[1], guardar_orfao)
        if tipo == "ordem":
            return self._ao_ordem(evento[1], evento[2], guardar_orfao)
        return True

    def _ao_mensagem(self, msg, guardar_orfao=True):
        intencao, pedido = self._achar_pedido(
            msg.get("local_order_id"), msg.get("cl_order_id"),
            msg.get("message_id"))
        if pedido is None:
            if guardar_orfao:
                self._pendentes.append(("mensagem", msg))
            return False
        codigo = int(msg.get("result_code") or 0)
        if msg.get("cl_order_id"):
            pedido.cl_order_id = str(msg["cl_order_id"])
        if msg.get("local_order_id"):
            pedido.local_order_id = int(msg["local_order_id"])
        pedido.ultimo_callback_em = self.relogio()
        pedido.registrar("mensagem", f"codigo {codigo}")
        rejeitadas = (_dll.MENSAGEM_REJEITADA if _dll
                      else {1, 3, 5, 7, 9, 24})
        if codigo in rejeitadas:
            self._pausar(intencao,
                         f"mensagem de {pedido.papel} rejeitada "
                         f"(codigo {codigo}); reconciliando status")
            self._reconciliar_pedido(intencao, pedido)
        elif codigo == 200:
            pedido.resultado_desconhecido = True
            self._pausar(intencao,
                         f"resultado de mensagem desconhecido em "
                         f"{pedido.papel}; não reenviar")
        elif codigo == 10 and pedido.status in (
                "enviando", "enviada", "resultado_desconhecido"):
            pedido.status = "aceita"
            pedido.resultado_desconhecido = False
            if pedido.papel == "entrada":
                intencao.status = "aceita"
        intencao.sincronizar_da_entrada()
        self._registrar(intencao)
        return True

    def _ao_ordem(self, local, cl, guardar_orfao=True):
        intencao, pedido = self._achar_pedido(local, cl)
        if pedido is None:
            if guardar_orfao:
                self._pendentes.append(("ordem", local, cl))
            return False
        if cl:
            pedido.cl_order_id = str(cl)
        if local:
            pedido.local_order_id = int(local)
        self._reconciliar_pedido(intencao, pedido)
        return True

    def _ao_posicao(self, evento):
        ativo = evento.get("ativo")
        for intencao in list(self.intencoes.values()):
            if ativo and intencao.ativo != ativo:
                continue
            self.reconciliar_posicao(intencao)
        return True

    def _reconciliar_pedido(self, intencao, pedido):
        try:
            detalhes = self.transporte.detalhes_ordem(
                pedido.local_order_id, pedido.cl_order_id)
        except Exception as e:
            self._pausar(intencao,
                         f"GetOrderDetails de {pedido.papel} falhou: "
                         f"{e}; status não presumido")
            return pedido
        self._aplicar_detalhes(intencao, pedido, detalhes)
        return pedido

    def _aplicar_detalhes(self, intencao, pedido, d):
        envio = normalizar_config_profit(self.cfg)
        if d.get("account_id") and str(d["account_id"]) != str(
                envio.get("account_id") or ""):
            self._pausar(intencao,
                         "detalhes da ordem em conta divergente "
                         f"(final {str(d['account_id'])[-4:]}); "
                         "entradas pausadas")
        if d.get("ativo") and str(d["ativo"]).upper() != intencao.ativo:
            self._pausar(intencao,
                         f"detalhes da ordem em ativo divergente "
                         f"({d['ativo']} != {intencao.ativo})")
        if d.get("cl_order_id"):
            pedido.cl_order_id = str(d["cl_order_id"])
        if d.get("local_order_id"):
            pedido.local_order_id = int(d["local_order_id"])
        pedido.executado = int(d.get("executado") or 0)
        pedido.restante = (int(d["restante"])
                           if d.get("restante") is not None else None)
        pedido.preco_medio = d.get("preco_medio")
        pedido.status = str(d.get("status") or pedido.status)
        pedido.ultimo_callback_em = self.relogio()
        if pedido.status != "desconhecida":
            pedido.resultado_desconhecido = False
        pedido.registrar("callback", pedido.status)
        intencao.sincronizar_da_entrada()
        self._avancar_maquina(intencao, pedido)
        intencao.sincronizar_da_entrada()
        self._registrar(intencao)

    def _avancar_maquina(self, intencao, pedido):
        if pedido.papel == "entrada":
            if pedido.executado > 0:
                intencao.status = ("executada" if pedido.terminal
                                   else "parcial")
                self._garantir_bracket(intencao)
                if not pedido.terminal \
                        and pedido.executado < pedido.quantidade:
                    self.cancelar_pedido(
                        intencao, pedido,
                        "parcial executada; cancelar restante da entrada")
            elif pedido.terminal:
                intencao.status = pedido.status
            return
        for tranche in intencao.tranches:
            if pedido not in (tranche.alvo, tranche.stop):
                continue
            oposta = tranche.stop if pedido is tranche.alvo \
                else tranche.alvo
            if pedido.executado > 0 and oposta is not None \
                    and not oposta.terminal:
                tranche.estado = "fechando"
                self.cancelar_pedido(
                    intencao, oposta,
                    f"OCO: {pedido.papel} executou, cancelar oposta")
            if tranche.alvo and tranche.stop \
                    and tranche.alvo.terminal and tranche.stop.terminal:
                if tranche.fechado >= tranche.quantidade:
                    tranche.estado = "fechada"
                elif not tranche.reposicao_feita:
                    tranche.estado = "fechada"
                    tranche.reposicao_feita = True
                    restante = tranche.quantidade - tranche.fechado
                    if restante > 0:
                        self._nova_tranche(intencao, restante)
            if tranche.alvo and tranche.stop \
                    and tranche.alvo.executado > 0 \
                    and tranche.stop.executado > 0:
                self._pausar(
                    intencao,
                    "alvo e stop executaram na mesma tranche; "
                    "reconciliar posicao antes de qualquer ordem nova")
                self.reconciliar_posicao(intencao)
        if intencao.tranches and all(
                t.estado == "fechada" for t in intencao.tranches) \
                and intencao.posicao_esperada == 0 \
                and intencao.executado > 0:
            intencao.status = "encerrada"

    def _garantir_bracket(self, intencao):
        cobertos = sum(t.quantidade for t in intencao.tranches)
        delta = intencao.executado - cobertos
        if delta > 0:
            self._nova_tranche(intencao, delta)

    def _nova_tranche(self, intencao, quantidade):
        envio = normalizar_config_profit(self.cfg)
        offset = float(envio.get("stop_limit_offset_pontos") or 25)
        plano = bracket_apos_execucao(
            _IntencaoQtd(intencao, quantidade), offset)
        tranche = TrancheBracket(quantidade=int(quantidade))
        intencao.tranches.append(tranche)
        for papel in ("alvo", "stop"):
            spec = plano[papel]
            pedido = PedidoProfit(
                papel=papel, lado=spec["lado"], tipo=spec["tipo"],
                quantidade=int(spec["quantidade"]),
                preco=float(spec["preco"]),
                preco_disparo=(float(spec["disparo"])
                               if papel == "stop" else None))
            setattr(tranche, papel, pedido)
            self._registrar(intencao)
            self._despachar(intencao, pedido)
            self._registrar(intencao)
        intencao.sincronizar_da_entrada()
        return tranche

    def verificar_timeouts(self, agora=None):
        agora = self.relogio() if agora is None else agora
        envio = normalizar_config_profit(self.cfg)
        timeout_cb = float(envio.get("timeout_callback_seg") or 15)
        timeout_canc = float(envio.get("timeout_cancelamento_seg") or 15)
        for intencao in list(self.intencoes.values()):
            for pedido in intencao.pedidos():
                if pedido.terminal or pedido.enviado_em is None:
                    continue
                referência = (pedido.ultimo_callback_em
                              or pedido.enviado_em)
                if pedido.cancelamento_pedido_em and \
                        agora - pedido.cancelamento_pedido_em \
                        > timeout_canc and not pedido.terminal:
                    if not pedido.resultado_desconhecido:
                        pedido.resultado_desconhecido = True
                        self._pausar(
                            intencao,
                            f"cancelamento de {pedido.papel} sem "
                            "confirmação no prazo; status desconhecido, "
                            "não presumir cancelada")
                    self._reconciliar_pedido(intencao, pedido)
                elif agora - referência > timeout_cb and \
                        pedido.status in ("enviando", "enviada",
                                          "resultado_desconhecido"):
                    if not pedido.resultado_desconhecido:
                        pedido.resultado_desconhecido = True
                        pedido.status = "resultado_desconhecido"
                        self._pausar(
                            intencao,
                            f"{pedido.papel} sem callback em "
                            f"{timeout_cb:.0f}s; resultado desconhecido, "
                            "reconciliando por ID, nunca reenviando")
                    if pedido.local_order_id or pedido.cl_order_id:
                        self._reconciliar_pedido(intencao, pedido)
        return self.pausado_motivo

    def reconciliar(self, id_interno=None):
        intencoes = ([self.intencoes[id_interno]] if id_interno
                     else list(self.intencoes.values()))
        for intencao in intencoes:
            for pedido in intencao.pedidos():
                if not pedido.terminal and (
                        pedido.local_order_id or pedido.cl_order_id):
                    self._reconciliar_pedido(intencao, pedido)
            self.reconciliar_posicao(intencao)
        return intencoes

    def reconciliar_posicao(self, intencao):
        if self.transporte is None or not hasattr(self.transporte,
                                                  "posicao"):
            return None
        try:
            pos = self.transporte.posicao(intencao.ativo)
        except Exception as e:
            self._pausar(intencao, f"GetPositionV2 falhou: {e}")
            return None
        conhecida = int(pos.get("quantidade_assinada") or 0)
        intencao.posicao_conhecida = conhecida
        if intencao.executado > 0 \
                and conhecida != intencao.posicao_esperada:
            self._pausar(
                intencao,
                f"posicao divergente em {intencao.ativo}: DLL diz "
                f"{conhecida}, bracket espera "
                f"{intencao.posicao_esperada}; entradas pausadas")
        self._registrar(intencao)
        return pos


class _IntencaoQtd:
    def __init__(self, intencao, quantidade):
        self.lado = intencao.lado
        self.stop = intencao.stop
        self.alvo = intencao.alvo
        self.executado = int(quantidade)


def enviar_ordem_profit(cfg, plano_b3, intencao, transporte=None,
                        registro_path=None, log=None, dll_existe=None,
                        executor_boleta=None, boleta_estado=None,
                        rr_minimo=None):
    if rr_minimo is None:
        plano_rr = _plano_b3_da_config(cfg, plano_b3)
        try:
            rr_minimo = float(plano_rr.get("rr_minimo") or 0) or None
        except (TypeError, ValueError):
            rr_minimo = None
    envio = normalizar_config_profit(cfg)
    if envio.get("rota") == "boleta":
        # Rota alternativa à DLL, conta calibrada. O executor reconfere
        # a boleta por imagem imediatamente antes do único clique.
        if executor_boleta is None:
            raise EnvioProfitDesligado(
                "Rota boleta sem executor configurado (calibração, "
                "capturador, leitor OCR e clicador injetáveis): nenhum "
                "clique sem conferência por imagem.")
        if boleta_estado is None:
            if hasattr(executor_boleta, "conferir_conta"):
                _ok, _motivos, boleta_estado = \
                    executor_boleta.conferir_conta(
                        intencao.ativo, int(intencao.quantidade))
            else:
                ok, motivos = executor_boleta.conferir_simulador(
                    intencao.ativo, int(intencao.quantidade))
                boleta_estado = {"ok": ok, "motivos": motivos}
        ligado, faltas = pode_enviar_profit(
            cfg, plano_b3, dll_existe, boleta_estado)
        if not ligado:
            raise EnvioProfitDesligado(
                "Envio Profit bloqueado: " + "; ".join(faltas))
        erros = validar_intencao(cfg, intencao, rr_minimo=rr_minimo)
        if erros:
            raise EnvioProfitBloqueado(
                "Intenção Profit recusada: " + "; ".join(erros))
        return executor_boleta.enviar_intencao(intencao)
    ligado, faltas = pode_enviar_profit(cfg, plano_b3, dll_existe)
    if not ligado:
        raise EnvioProfitDesligado(
            "Envio Profit bloqueado: " + "; ".join(faltas))
    if transporte is None:
        raise EnvioProfitDesligado(
            "Portoes verdes, mas transporte ProfitDLL não conectado; "
            "nenhum envio sem DLL, login e callbacks provados.")
    gerenciador = GerenciadorEnvioProfit(
        cfg, plano_b3, transporte, log=log,
        registro_path=registro_path, dll_existe=dll_existe)
    return gerenciador.enviar_intencao(intencao)


def ensaio_boleta_preparada(cfg, plano_b3, intencao, executor_boleta=None,
                            boleta_estado=None, rr_minimo=None):
    """Ensaio ponta a ponta SEM enviar: portoes, intencao, OCO e
    boleta preparada conferida por imagem, nenhum clique.

    Devolve dict pronta/motivos/preparo. E a prova que faltava em
    28/12: a cadeia inteira (sessao fora daqui, botao, calibracao,
    conta, ativo, quantidade, estrategia, geometria OCO) chegando
    ao ponto do clique sem clicar. Motivo nomeado quando nao chega.
    """
    envio = normalizar_config_profit(cfg)
    if envio.get("rota") != "boleta":
        return {"pronta": False,
                "motivos": ["rota selecionada nao e boleta"]}
    if executor_boleta is None:
        return {"pronta": False, "motivos": [
            "rota boleta sem executor configurado"]}
    if boleta_estado is None and hasattr(executor_boleta,
                                         "conferir_conta"):
        _ok, _mot, boleta_estado = executor_boleta.conferir_conta(
            intencao.ativo, int(intencao.quantidade))
    ligado, faltas = pode_enviar_profit(cfg, plano_b3, None, boleta_estado)
    motivos = list(faltas)
    if not ligado and not motivos:
        motivos.append("botao Profit desligado")
    motivos += validar_intencao(cfg, intencao, rr_minimo=rr_minimo)
    preparo = None
    if hasattr(executor_boleta, "preparar_intencao"):
        preparo = executor_boleta.preparar_intencao(intencao)
        motivos += list(preparo.get("motivos") or [])
    else:
        motivos.append("executor sem preparar_intencao (ensaio)")
    # Sem duplicar motivo identico de portao e preparo.
    vistos, unicos = set(), []
    for m in motivos:
        if m not in vistos:
            vistos.add(m); unicos.append(m)
    return {"pronta": not unicos, "motivos": unicos,
            "preparo": preparo, "enviou": False}
