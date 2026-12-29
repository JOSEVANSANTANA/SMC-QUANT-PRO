"""Estações de análise multi-conta do SMC Quant Pro (28/12/2026).

Uma janela monitorada é uma estação vinculada a UMA conta. Cada ciclo
carrega um contexto imutável (estação, plataforma, conta, moeda, sessão,
plano congelado) e toda sugestão/diário/alerta/aprendizado nasce carimbado
com esse contexto. Análise de uma estação nunca dimensiona, registra ou
executa em outra conta: divergência vira estudo e aviso, nunca troca de
conta automática.

Módulo puro, sem interface e sem envio de ordem, para ser testável.
"""
from __future__ import annotations

import copy
import datetime
import re
import unicodedata
from dataclasses import dataclass, field

MOEDA_POR_PREFIXO = {
    "WIN": "BRL", "WDO": "BRL", "IND": "BRL", "DOL": "BRL",
    "PETR": "BRL", "VALE": "BRL", "ITUB": "BRL", "BBDC": "BRL",
    "MES": "USD", "ES": "USD", "MNQ": "USD", "NQ": "USD",
    "MYM": "USD", "YM": "USD", "M2K": "USD", "RTY": "USD",
    "MGC": "USD", "GC": "USD", "MCL": "USD", "CL": "USD",
}

# HORARIO GLOBAL UNICO (ordem de Josevan, 28/12/2026 18h10): o horario
# que ele programa nos campos da tela (hora_inicio/hora_fim do config)
# vale para TODOS os terminais, Profit e Tradovate, sem sessao por
# estacao imposta. conta["sessao"] e so espelho gravado do global para
# leitura na tela/log; a fonte unica do gate e hora_inicio/hora_fim.
HORARIO_GLOBAL_PADRAO = {"inicio": "19:55", "fim": "19:00",
                         "fuso": "America/Sao_Paulo"}
# Aliases de compatibilidade: nao impoem janela nenhuma.
SESSAO_B3 = dict(HORARIO_GLOBAL_PADRAO)
SESSAO_APEX_PADRAO = dict(HORARIO_GLOBAL_PADRAO)


def horario_global(cfg):
    """Fonte unica: hora_inicio/hora_fim programados por Josevan.

    Sem o topo no config (migracao antiga), o espelho sessao das
    contas ainda guarda o programado e vence o padrao: abrir nunca
    troca o horario dele pelo padrao da casa.
    """
    cfg = cfg or {}
    ini = str(cfg.get("hora_inicio") or "").strip()
    fim = str(cfg.get("hora_fim") or "").strip()
    if not ini or not fim:
        for conta in cfg.get("contas") or []:
            if not isinstance(conta, dict):
                continue
            sessao = conta.get("sessao") or {}
            ini = ini or str(sessao.get("inicio") or "").strip()
            fim = fim or str(sessao.get("fim") or "").strip()
            if ini and fim:
                break
    return {"inicio": ini or HORARIO_GLOBAL_PADRAO["inicio"],
            "fim": fim or HORARIO_GLOBAL_PADRAO["fim"],
            "fuso": "America/Sao_Paulo"}

# Campos que Josevan configura na conta B3. Zero = não configurado =
# não dimensiona. Nenhum valor é inventado como se fosse dele.
CAMPOS_PLANO_B3 = {
    "capital_referencia": 0,
    "margem_por_contrato": 0,
    "risco_max_reais": 0,
    "custo_por_contrato": 0,
    "max_contratos_b3": 0,
    "envio_profit_habilitado": False,
}


def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def moeda_do_ativo(ativo):
    simbolo = re.sub(r"[^A-Z]", "", str(ativo or "").upper())
    for prefixo in sorted(MOEDA_POR_PREFIXO, key=len, reverse=True):
        if simbolo.startswith(prefixo):
            return MOEDA_POR_PREFIXO[prefixo]
    return None


def detectar_plataforma(titulo):
    t = _norm(titulo)
    if "tradovate" in t:
        return "tradovate"
    if "profit" in t or "nelogica" in t:
        return "profit"
    if "tradingview" in t or "trading view" in t:
        return "tradingview"
    return "outra"


_TICKER_TITULO = re.compile(
    r"\b(MES|MNQ|MYM|M2K|MGC|MCL|MBT|ES|NQ|YM|RTY|GC|CL|WIN|WDO|IND|DOL)"
    r"([FGHJKMNQUVXZ]\d{1,2})\b")

def ativo_do_titulo(titulo):
    """Ticker completo no titulo da janela, ou None. Nunca inventa."""
    m = _TICKER_TITULO.search(str(titulo or "").upper())
    return (m.group(1) + m.group(2)) if m else None

def raiz_ativo(ativo):
    m = re.match(r"^([A-Z]+?)(?:[FGHJKMNQUVXZ]\d{1,2})?$",
                 str(ativo or "").upper())
    return m.group(1) if m else None

def _final_conta(conta):
    conta = conta or {}
    ident = conta.get("identidade_tela") or {}
    final = ident.get("final_conta") or (
        conta.get("plano_trading") or {}).get("conta_plataforma_final")
    final = re.sub(r"\D", "", str(final or ""))
    return final or None

def final_conta(conta):
    """Final de conta de plataforma gravado (identidade), ou None."""
    return _final_conta(conta)


def definir_final_conta(cfg, conta_id, final):
    """Grava/limpa o final de conta ONDE O GATE LE.

    28/12 22h56 (print do Josevan): o aviso de final duplicado
    (000030 nas duas estacoes Tradovate) era so texto, sem campo
    para corrigir nem opcao de limpar: identificacao travada.
    Agora o campo da aba Plataformas chama isto: grava nos DOIS
    lugares que _final_conta le (identidade_tela.final_conta e
    plano_trading.conta_plataforma_final), vazio limpa os dois, e
    devolve a config migrada, com conflito_identidade recalculado:
    corrigiu o final, o conflito some; limpou, some tambem.
    """
    texto = str(final or "").strip()
    digitos = re.sub(r"\D", "", texto)
    if texto and digitos != texto.replace(" ", ""):
        return cfg, False, ("final de conta recusado: digite so os "
                            "digitos do final, ex. 000030, ou deixe "
                            "vazio para limpar")
    if digitos and not (3 <= len(digitos) <= 12):
        return cfg, False, ("final de conta recusado: entre 3 e 12 "
                            "digitos, ou vazio para limpar")
    novo = migrar_config(cfg)
    conta = next((c for c in novo["contas"]
                  if c.get("id") == conta_id), None)
    if conta is None:
        return cfg, False, "conta inexistente; final nao gravado"
    ident = dict(conta.get("identidade_tela") or {})
    ident["final_conta"] = digitos or None
    conta["identidade_tela"] = ident
    plano = dict(conta.get("plano_trading") or {})
    plano["conta_plataforma_final"] = digitos or None
    conta["plano_trading"] = plano
    novo = migrar_config(novo)
    if digitos:
        return novo, True, (f"final de conta {digitos} gravado em "
                            f"{conta.get('nome')}; vale do proximo ciclo")
    return novo, True, (f"final de conta limpo em {conta.get('nome')}; "
                        "identidade nao configurada ate gravar outro")


def limpar_vinculo_estacao(cfg, estacao_id, pendencias=0):
    """Desseleciona a conta da estacao (sem vinculo), sem reamarra.

    A migracao NAO pode re-vincular sozinha na primeira conta da
    plataforma: vinculo_limpo marca a escolha de Josevan, a estacao
    fica inativa nomeando o motivo ate ele escolher outra conta.
    """
    if pendencias:
        return cfg, False, ("limpar vinculo bloqueado: ha sugestao/"
                            "posicao/ordem pendente nesta estacao")
    novo = migrar_config(cfg)
    estacao = next((e for e in novo["estacoes"]
                    if e.get("id") == estacao_id), None)
    if estacao is None:
        return cfg, False, "estacao inexistente"
    estacao["conta_id"] = None
    estacao["vinculo_limpo"] = True
    estacao["ativa"] = False
    novo = migrar_config(novo)
    return novo, True, ("vinculo limpo; estacao inativa ate escolher "
                        "uma conta na aba Plataformas")


def conta_b3_padrao(sessao_global=None):
    """Conta B3 editável, segura: sem capital/risco, somente análise."""
    plano = {
        "margem": 0, "meta_alvo": 0, "drawdown_maximo": 0,
        "risco_pct": 0, "risco_max_pct": 0, "max_contratos": 0,
        "max_operacoes_dia": 0, "max_stops_seguidos": 2,
        "cooldown_stop_min": 30, "modo_execucao": "sugestao",
        "perfil_apex": None,
    }
    plano.update(copy.deepcopy(CAMPOS_PLANO_B3))
    return {
        "id": "conta_b3_profit",
        "nome": "B3 Profit (configurar)",
        "plataforma": "profit",
        "moeda": "BRL",
        "sessao": dict(sessao_global or HORARIO_GLOBAL_PADRAO),
        "identidade_tela": {"final_conta": None,
                            "rotulo_esperado": "Simulador"},
        "plano_trading": plano,
    }


def normalizar_conta(conta, sessao_padrao=None):
    c = copy.deepcopy(conta or {})
    plataforma = c.get("plataforma") or "tradovate"
    c["plataforma"] = plataforma
    c.setdefault("moeda", "BRL" if plataforma == "profit" else "USD")
    # Espelho do horario global unico; nunca fonte propria.
    c["sessao"] = dict(sessao_padrao or HORARIO_GLOBAL_PADRAO)
    if not isinstance(c.get("identidade_tela"), dict):
        plano = c.get("plano_trading") or {}
        c["identidade_tela"] = {
            "final_conta": plano.get("conta_plataforma_final"),
            "rotulo_esperado": "Simulador" if plataforma == "profit" else None,
        }
    plano = dict(c.get("plano_trading") or {})
    if plataforma == "profit":
        for chave, valor in CAMPOS_PLANO_B3.items():
            plano.setdefault(chave, copy.deepcopy(valor))
    c["plano_trading"] = plano
    return c


def _id_estacao(titulo, existentes):
    base = "est_" + re.sub(r"[^a-z0-9]+", "_", _norm(titulo)).strip("_")[:48]
    base = base or "est_janela"
    candidato, n = base, 2
    while candidato in existentes:
        candidato = f"{base}_{n}"
        n += 1
    return candidato


def normalizar_estacao(estacao, contas_por_id, existentes=(),
                       rota_profit="profitdll"):
    e = copy.deepcopy(estacao or {})
    titulo = str(e.get("titulo_janela") or "").strip()
    plataforma = e.get("plataforma") or detectar_plataforma(titulo)
    e["titulo_janela"] = titulo
    e["plataforma"] = plataforma
    e.setdefault("padrao_titulo", "ProfitPro" if plataforma == "profit"
                 else titulo)
    e.setdefault("id", _id_estacao(titulo, set(existentes)))
    e.setdefault("ativo_esperado",
                 "WING27" if plataforma == "profit" else None)
    # Capacidade, nao preferencia: Tradovate envia por CDP; Profit envia
    # pela rota que Josevan configurou em profit_envio (boleta por
    # coordenada+imagem ou ProfitDLL externa), quando o botao dele
    # estiver ligado e todos os portoes provados. Capacidade nao e
    # autorizacao: Profit nasce desligado e sem portao nao liga.
    # 28/12/2026: a estacao dizia automatica_profitdll mesmo com a rota
    # boleta configurada e calibrada; o rotulo tem que seguir a rota.
    if plataforma == "tradovate":
        e["execucao"] = "automatica_cdp"
    elif plataforma == "profit":
        e["execucao"] = ("automatica_boleta" if rota_profit == "boleta"
                         else "automatica_profitdll")
    else:
        e["execucao"] = "somente_analise"
    e.setdefault("ativa", True)
    conta = contas_por_id.get(e.get("conta_id"))
    e["vinculo_valido"] = bool(conta) and conta.get("plataforma") == plataforma
    if e.get("vinculo_limpo") and not e.get("conta_id"):
        # Escolha de Josevan (desselecionar): nunca reamarra sozinho.
        e["ativa"] = False
        e["motivo_inativa"] = ("vinculo limpo por Josevan; escolha uma "
                               "conta na aba Plataformas")
    elif not e["vinculo_valido"]:
        e["ativa"] = False
        e["motivo_inativa"] = (
            "conta inexistente ou de outra plataforma; vínculo recusado")
    return e


def migrar_config(cfg):
    """Migração idempotente. Preserva contas/planos e janelas legadas.

    Contas existentes viram Tradovate/USD com a sessão global atual.
    Janelas monitoradas viram estações da conta ativa. Nasce a conta B3
    editável e uma estação Profit inativa se ainda não houver, para
    Josevan vincular/ativar na aba Estações. Nada é ativado sozinho.
    """
    novo = copy.deepcopy(cfg or {})
    sessao_global = horario_global(novo)
    novo["hora_inicio"] = sessao_global["inicio"]
    novo["hora_fim"] = sessao_global["fim"]
    contas = [normalizar_conta(c, sessao_global)
              for c in (novo.get("contas") or []) if isinstance(c, dict)]
    if not any(c.get("id") == "conta_b3_profit" for c in contas):
        contas.append(conta_b3_padrao(sessao_global))
    novo["contas"] = contas
    por_id = {c["id"]: c for c in contas if c.get("id")}
    conta_ativa = novo.get("conta_ativa")
    if conta_ativa not in por_id:
        conta_ativa = next((c["id"] for c in contas
                            if c.get("plataforma") == "tradovate"),
                           contas[0]["id"] if contas else None)
        novo["conta_ativa"] = conta_ativa

    estacoes_brutas = novo.get("estacoes")
    if not isinstance(estacoes_brutas, list):
        estacoes_brutas = []
    estacoes_brutas = [dict(e) for e in estacoes_brutas
                       if isinstance(e, dict)]
    # RECONCILIACAO 28/12 22h32: janela monitorada acrescentada DEPOIS
    # (segunda Tradovate MNQH7) nunca ganhava estacao porque a criacao
    # so rodava com a lista de estacoes vazia. Sem estacao, o ciclo
    # caia no plano da conta em EDICAO (copia teto 4) em vez da conta
    # da janela (teto 3), e diario/trava liam contas diferentes.
    # Agora toda janela monitorada sem estacao exata ganha a sua,
    # vinculada a conta da plataforma ainda SEM estacao ativa (a copia
    # que Josevan criou para a segunda conta), nunca a ja vinculada.
    _titulos_com_estacao = {_norm(e.get("titulo_janela"))
                            for e in estacoes_brutas}
    _contas_vinculadas = {e.get("conta_id") for e in estacoes_brutas
                          if e.get("ativa", True)}
    for titulo in (novo.get("janelas_monitoradas") or []):
        titulo = str(titulo or "").strip()
        if not titulo or _norm(titulo) in ("configuracoes", "configurações"):
            continue
        if _norm(titulo) in _titulos_com_estacao:
            continue
        plataforma = detectar_plataforma(titulo)
        candidatas = [c for c in contas
                      if c.get("plataforma") == plataforma]
        livres = [c for c in candidatas
                  if c["id"] not in _contas_vinculadas]
        editor = novo.get("conta_editor_plano")
        escolhida = next((c for c in livres if c["id"] == editor),
                         livres[0] if livres else
                         (candidatas[0] if candidatas else None))
        conta_id = (escolhida["id"] if escolhida else
                    "conta_b3_profit" if plataforma == "profit"
                    else conta_ativa)
        estacoes_brutas.append({
            "titulo_janela": titulo, "plataforma": plataforma,
            "conta_id": conta_id, "ativa": plataforma == "tradovate",
            "ativo_esperado": ativo_do_titulo(titulo),
        })
        _titulos_com_estacao.add(_norm(titulo))
        _contas_vinculadas.add(conta_id)
    _rota_raw = str((novo.get("profit_envio") or {}).get("rota")
                    or "").strip().lower()
    rota_profit = ("boleta" if _rota_raw in ("boleta", "boleta_simulador")
                   else "profitdll")
    ids = set()
    estacoes = []
    for bruta in estacoes_brutas:
        # Reparo de vinculo cruzado ja gravado: conta de outra
        # plataforma nunca e a conta da janela; reamarra na primeira
        # conta da plataforma da janela.
        _plat = bruta.get("plataforma") or detectar_plataforma(
            bruta.get("titulo_janela"))
        _conta_bruta = por_id.get(bruta.get("conta_id"))
        if bruta.get("vinculo_limpo") and not bruta.get("conta_id"):
            pass  # desselecionado por Josevan: nao reamarra
        elif _conta_bruta is None or _conta_bruta.get("plataforma") != _plat:
            _certa = next((c["id"] for c in contas
                           if c.get("plataforma") == _plat), None)
            if _certa:
                bruta = dict(bruta, conta_id=_certa)
        e = normalizar_estacao(bruta, por_id, ids, rota_profit=rota_profit)
        ids.add(e["id"])
        estacoes.append(e)
    if not any(e.get("plataforma") == "profit" for e in estacoes):
        e = normalizar_estacao({
            "id": "est_profit_win",
            "titulo_janela": "ProfitPro - Registrado",
            "padrao_titulo": "ProfitPro",
            "plataforma": "profit",
            "conta_id": "conta_b3_profit",
            "ativo_esperado": "WING27",
            "ativa": False,
        }, por_id, ids, rota_profit=rota_profit)
        e["motivo_inativa"] = "aguardando Josevan ativar na aba Estações"
        estacoes.append(e)
    # IDENTIDADE DUPLICADA: duas estacoes ativas da mesma plataforma
    # vinculadas a contas SMC diferentes mas com o MESMO final de
    # conta na plataforma (copia final 000030) nao sao duas contas de
    # plataforma provadas: dimensionar as duas contaria a mesma margem
    # duas vezes e a ordem da segunda janela cairia na conta da
    # primeira. Analise segue, dimensionamento executavel nao, ate
    # Josevan vincular conta de plataforma distinta (final diferente).
    _finais = {}
    for e in estacoes:
        if not e.get("ativa"):
            continue
        _final = _final_conta(por_id.get(e.get("conta_id")))
        if _final:
            _finais.setdefault((e.get("plataforma"), _final),
                               []).append(e)
    for (_plat_c, _final_c), _grupo in _finais.items():
        _contas_grupo = {e.get("conta_id") for e in _grupo}
        for e in _grupo:
            if len(_contas_grupo) > 1:
                e["conflito_identidade"] = (
                    f"final de conta {_final_c} repetido em "
                    f"{len(_contas_grupo)} contas {_plat_c} vinculadas; "
                    "conta de plataforma distinta nao provada")
            else:
                e.pop("conflito_identidade", None)
    for e in estacoes:
        if e.get("id") not in {x.get("id") for g in _finais.values()
                               for x in g}:
            e.pop("conflito_identidade", None)
    novo["estacoes"] = estacoes
    # MULTICONTAS COERENTE: o interruptor espelha a montagem real.
    # Duas estacoes Tradovate ativas em contas distintas = multicontas
    # ligado; uma so = desligado. Replicacao de ordem entre abas nao
    # alcanca janela que ja tem estacao propria (main_app), senao a
    # ordem do MES cairia tambem na conta do MNQ.
    _tv_contas = {e.get("conta_id") for e in estacoes
                  if e.get("ativa") and e.get("plataforma") == "tradovate"}
    _tv_cfg = dict(novo.get("tradovate") or {})
    _tv_cfg["multicontas_simultaneas"] = len(_tv_contas) >= 2
    novo["tradovate"] = _tv_cfg
    # 28/12/2026 (print do Josevan): o seletor do Plano de Trading NAO
    # seleciona conta ativa do motor. Ele so escolhe qual plano esta
    # sendo EDITADO. Conta ativa do motor = conta vinculada a cada
    # estacao ativa (podem ser duas ao mesmo tempo). conta_ativa fica
    # como legado de migracao; quem manda no ciclo e o vinculo.
    if novo.get("conta_editor_plano") not in por_id:
        novo["conta_editor_plano"] = conta_ativa
    # Envio automatico POR PLATAFORMA, estado persistido e separado:
    # Tradovate espelha o interruptor historico tradovate.auto_ativo;
    # Profit nasce DESLIGADO e so liga com os portoes de profit_envio.
    try:
        import profit_envio as _pe
        envio = _pe.normalizar_config_profit(novo)
    except Exception:
        envio = dict(novo.get("profit_envio") or {})
        envio.setdefault("habilitado", False)
    novo["profit_envio"] = envio
    botoes = dict(novo.get("envio_plataformas") or {})
    tv = dict(botoes.get("tradovate") or {})
    tv.setdefault("envio_automatico", bool(
        (novo.get("tradovate") or {}).get("auto_ativo")))
    botoes["tradovate"] = tv
    pf = dict(botoes.get("profit") or {})
    pf["envio_automatico"] = bool(envio.get("habilitado"))
    botoes["profit"] = pf
    novo["envio_plataformas"] = botoes
    return novo


def validar_vinculo(estacao, conta):
    if not estacao or not conta:
        return False, "estação ou conta inexistente"
    if estacao.get("plataforma") != conta.get("plataforma"):
        return False, (f"conta {conta.get('nome')} é "
                       f"{conta.get('plataforma')}, estação é "
                       f"{estacao.get('plataforma')}; vínculo recusado")
    return True, "vínculo válido"


def _hora(texto):
    try:
        h, m = str(texto).split(":")[:2]
        return datetime.time(int(h), int(m))
    except Exception:
        return None


def _agora_na_sessao(sessao, agora=None):
    """Agora no fuso da sessao. Naive = hora local da maquina (SP)."""
    if agora is None:
        try:
            from zoneinfo import ZoneInfo
            return datetime.datetime.now(
                ZoneInfo(sessao.get("fuso") or "America/Sao_Paulo"))
        except Exception:
            return datetime.datetime.now()
    if isinstance(agora, datetime.datetime) and agora.tzinfo is not None:
        try:
            from zoneinfo import ZoneInfo
            return agora.astimezone(
                ZoneInfo(sessao.get("fuso") or "America/Sao_Paulo"))
        except Exception:
            return agora
    return agora


def sessao_ok(conta, agora=None):
    """Gate do HORARIO GLOBAL unico programado por Josevan.

    Aceita a sessao espelhada da conta ou o dict do horario global;
    ambos nascem de hora_inicio/hora_fim. Vale igual para Profit e
    Tradovate, sem janela por estacao e sem trava de dia util.
    """
    sessao = (conta or {}).get("sessao") or conta or {}
    ini, fim = _hora(sessao.get("inicio")), _hora(sessao.get("fim"))
    if ini is None or fim is None:
        return True
    agora = _agora_na_sessao(sessao, agora)
    hora = agora.time() if isinstance(agora, datetime.datetime) else agora
    if ini <= fim:
        return ini <= hora <= fim
    return hora >= ini or hora <= fim


def rotulo_sessao(conta):
    sessao = (conta or {}).get("sessao") or conta or {}
    return (f"horario global {sessao.get('inicio', '?')}-"
            f"{sessao.get('fim', '?')} "
            f"{sessao.get('fuso') or 'America/Sao_Paulo'}")


@dataclass(frozen=True)
class ContextoCiclo:
    estacao_id: str
    titulo_janela: str
    plataforma: str
    conta_id: str
    conta_nome: str
    moeda: str
    plano: dict = field(default_factory=dict)
    ativo_esperado: str | None = None
    execucao: str = "somente_analise"
    ativa: bool = True
    em_sessao: bool = True
    sessao: dict = field(default_factory=dict)
    vinculo_valido: bool = True
    identidade_esperada: dict = field(default_factory=dict)
    motivo: str = ""
    conflito_identidade: str = ""

    @property
    def somente_analise(self):
        return self.execucao not in ("automatica_cdp",
                                     "automatica_profitdll",
                                     "automatica_boleta") \
            or not self.vinculo_valido or bool(self.conflito_identidade)

    def carimbo(self):
        return {
            "estacao_id": self.estacao_id,
            "titulo_janela": self.titulo_janela,
            "plataforma": self.plataforma,
            "conta_id": self.conta_id,
            "conta_nome": self.conta_nome,
            "moeda": self.moeda,
            "execucao_estacao": self.execucao,
            "somente_analise": self.somente_analise,
        }

    def rotulo_sessao(self):
        return rotulo_sessao({"sessao": self.sessao,
                              "plataforma": self.plataforma})

    def prefixo_alerta(self):
        rotulo = "Profit WIN" if self.plataforma == "profit" else (
            "Tradovate" if self.plataforma == "tradovate"
            else self.plataforma)
        return f"{rotulo}, conta {self.conta_nome} ({self.moeda})"

    def chave_aprendizado(self, ativo=None):
        return f"{self.plataforma}|{self.conta_id}|{str(ativo or self.ativo_esperado or '').upper()}"


def contexto_da_estacao(cfg, titulo_janela, agora=None):
    """Resolve a estação da janela. Sem estação, devolve None (legado)."""
    cfg = migrar_config(cfg)
    titulo_norm = _norm(titulo_janela)
    estacao = None
    for e in cfg.get("estacoes") or []:
        if _norm(e.get("titulo_janela")) == titulo_norm:
            estacao = e
            break
    if estacao is None:
        # Padrao generico ("tradovate") casaria as DUAS janelas: so
        # resolve por padrao quando o casamento e unico.
        _casam = [e for e in cfg.get("estacoes") or []
                  if _norm(e.get("padrao_titulo"))
                  and _norm(e.get("padrao_titulo")) in titulo_norm]
        if len(_casam) == 1:
            estacao = _casam[0]
    if estacao is None:
        return None
    conta = next((c for c in cfg["contas"]
                  if c.get("id") == estacao.get("conta_id")), None)
    valido, motivo = validar_vinculo(estacao, conta)
    conta = conta or {}
    return ContextoCiclo(
        estacao_id=estacao.get("id") or "",
        titulo_janela=titulo_janela,
        plataforma=estacao.get("plataforma") or "outra",
        conta_id=estacao.get("conta_id") or "",
        conta_nome=conta.get("nome") or "conta não encontrada",
        moeda=conta.get("moeda") or "USD",
        plano=copy.deepcopy(conta.get("plano_trading") or {}),
        ativo_esperado=estacao.get("ativo_esperado"),
        execucao=estacao.get("execucao") or "somente_analise",
        ativa=bool(estacao.get("ativa")),
        em_sessao=sessao_ok(conta, agora),
        sessao=copy.deepcopy(conta.get("sessao") or {}),
        vinculo_valido=valido,
        identidade_esperada=copy.deepcopy(
            conta.get("identidade_tela") or {}),
        motivo="" if valido else motivo,
        conflito_identidade=str(estacao.get("conflito_identidade") or ""),
    )


def identidade_confere(ctx, texto_tela):
    """Confere final/rótulo esperado no texto lido da tela.

    Sem identidade configurada ou sem texto: não confere (estudo).
    """
    if ctx is None:
        return False, "sem contexto de estação"
    esperado = ctx.identidade_esperada or {}
    alvo = esperado.get("final_conta") or esperado.get("rotulo_esperado")
    if not alvo:
        return False, "identidade da conta não configurada"
    if not texto_tela:
        return False, "identidade não lida na tela"
    if _norm(alvo) in _norm(texto_tela):
        return True, f"identidade confere: {alvo}"
    return False, (f"identidade divergente: esperado '{alvo}' na estação "
                   f"{ctx.estacao_id}, conta {ctx.conta_nome}")


def pode_dimensionar(ctx, ativo, texto_tela=None, exigir_identidade=True):
    """Portão determinístico antes de dimensionar como executável/estudo."""
    if ctx is None:
        return False, "sem contexto de estação; não dimensiona"
    if not ctx.vinculo_valido:
        return False, ctx.motivo or "vínculo inválido"
    if not ctx.ativa:
        return False, "estação inativa"
    if not ctx.em_sessao:
        return False, "fora do horario global programado"
    if ctx.conflito_identidade:
        return False, (ctx.conflito_identidade
                       + "; analise segue como estudo, sem dimensionar "
                       "executavel ate vincular conta de plataforma "
                       "distinta")
    _esperado = raiz_ativo(ctx.ativo_esperado)
    _lido = raiz_ativo(ativo)
    if _esperado and _lido and _esperado != _lido:
        return False, (f"ativo divergente da estacao: janela vinculada "
                       f"a {ctx.ativo_esperado}, leitura de {ativo}; "
                       "dimensionamento recusado")
    moeda_ativo = moeda_do_ativo(ativo)
    if moeda_ativo and moeda_ativo != ctx.moeda:
        return False, (f"moeda divergente: ativo {ativo} é {moeda_ativo}, "
                       f"conta {ctx.conta_nome} é {ctx.moeda}; "
                       "dimensionamento recusado, sem conversão")
    if ctx.plataforma == "profit":
        plano = ctx.plano or {}
        faltando = []
        if not (plano.get("margem") or plano.get("capital_referencia")):
            faltando.append("capital/margem")
        if not (plano.get("risco_pct") or plano.get("risco_max_reais")):
            faltando.append("risco por operação")
        if not plano.get("drawdown_maximo"):
            faltando.append("drawdown do dia")
        if not (plano.get("max_contratos_b3")
                or plano.get("max_contratos")):
            faltando.append("máximo de contratos WIN")
        if faltando:
            return False, ("conta B3 sem configurar: "
                           + ", ".join(faltando)
                           + "; análise segue como estudo sem tamanho")
    if exigir_identidade:
        ok, motivo = identidade_confere(ctx, texto_tela)
        if not ok:
            return False, motivo + "; segue como estudo"
    return True, "pode dimensionar na conta da estação"


def carimbar(registro, ctx):
    if ctx is None:
        return registro
    registro.update(ctx.carimbo())
    registro["chave_aprendizado"] = ctx.chave_aprendizado(
        registro.get("ativo"))
    return registro


def trocar_conta_estacao(cfg, estacao_id, nova_conta_id, pendencias=0):
    """Troca vínculo só sem pendência e só mesma plataforma."""
    if pendencias:
        return cfg, False, ("troca bloqueada: há sugestão/posição/ordem "
                            "pendente nesta estação")
    novo = migrar_config(cfg)
    estacao = next((e for e in novo["estacoes"]
                    if e.get("id") == estacao_id), None)
    conta = next((c for c in novo["contas"]
                  if c.get("id") == nova_conta_id), None)
    ok, motivo = validar_vinculo(estacao, conta)
    if not ok:
        return cfg, False, motivo
    estacao["conta_id"] = nova_conta_id
    estacao.pop("vinculo_limpo", None)
    estacao["vinculo_valido"] = True
    novo = migrar_config(novo)
    return novo, True, "vínculo trocado; vale do próximo ciclo"



def vinculos_ativos(cfg):
    """(janela, conta, moeda) de cada estacao ativa: as contas do motor."""
    cfg = migrar_config(cfg)
    por_id = {c["id"]: c for c in cfg["contas"]}
    out = []
    for est in cfg.get("estacoes") or []:
        if not est.get("ativa"):
            continue
        conta = por_id.get(est.get("conta_id")) or {}
        out.append({"estacao_id": est.get("id"),
                    "titulo_janela": est.get("titulo_janela"),
                    "plataforma": est.get("plataforma"),
                    "conta_id": est.get("conta_id"),
                    "conta_nome": conta.get("nome"),
                    "moeda": conta.get("moeda")})
    return out


def contexto_por_ids(cfg, estacao_id=None, conta_id=None, agora=None):
    """Contexto da estacao/conta carimbadas numa sugestao (acatar).

    O acatar roda fora do ciclo que leu a janela; sem isto ele herdava
    o contexto global da ultima janela lida (Profit/B3) e recusava
    SELL MESH7 por moeda divergente (print 28/12 15:26).
    """
    cfg = migrar_config(cfg)
    estacao = next((x for x in cfg.get("estacoes") or []
                    if x.get("id") == estacao_id), None)
    if estacao is None and conta_id:
        estacao = next((x for x in cfg.get("estacoes") or []
                        if x.get("conta_id") == conta_id), None)
    if estacao is None:
        return None
    return contexto_da_estacao(cfg, estacao.get("titulo_janela"),
                               agora=agora)


LEGENDA_PROFIT_MEU_OPERADOR = (
    "ESTAÇÃO PROFIT MEU OPERADOR WIN: gráfico 5 minutos à esquerda "
    "(execução) e 30 minutos ao lado (contexto), mesmo ativo WIN. "
    "Leia nos dois: VWAP, Volume Profile lateral com POC (linha do "
    "maior volume), volume, EMA 9 e EMA 21, RSI 9 (IFR) e MACD. "
    "TR - Saldo Acumulado de Agressão é o DELTA ACUMULADO do dia "
    "(agressão compradora menos vendedora); TR - Histograma de "
    "Agressão é o DELTA POR CANDLE. Times & Trades mostra o agressor "
    "de cada negócio e o SuperDOM mostra ofertas e escoras. "
    "Preço WIN em pontos com milhar em ponto (168.650 = 168650). "
    "Tick de 5 pontos, R$ 0,20 por ponto por contrato. "
    "Confira no ticket qual conta está selecionada (Simulador ou real) "
    "e a posição; se divergir da conta esperada da estação, declare a "
    "divergência. O horario de funcionamento e o global programado por "
    "Josevan, igual para todos os terminais."
)


def janelas_em_sessao(cfg, titulos, agora=None):
    """Gate do ciclo pelo HORARIO GLOBAL unico: (rodam, puladas).

    Fora da janela programada (hora_inicio/hora_fim), TODOS os
    terminais pulam, Profit e Tradovate. Dentro dela, todos rodam.
    Estacao inativa pula pelo vinculo, nunca por sessao propria.
    """
    global_cfg = horario_global(cfg)
    dentro = sessao_ok(global_cfg, agora)
    rodam, puladas = [], []
    for titulo in titulos or []:
        ctx = contexto_da_estacao(cfg, titulo, agora=agora)
        if ctx is not None and not ctx.ativa:
            puladas.append((titulo, f"estacao {ctx.estacao_id} inativa"))
        elif not dentro:
            nome = ctx.prefixo_alerta() if ctx is not None else titulo
            puladas.append((titulo,
                            f"{nome} fora do horario global programado "
                            f"({rotulo_sessao(global_cfg)})"))
        else:
            rodam.append(titulo)
    return rodam, puladas
