#!/usr/bin/env python3
"""Pacote de correção 22/12/2026 — funções puras.

Nascido das auditorias de 18 a 22/12: regras Apex eram catálogo, o
drawdown interno media o dia no diário e não a conta, o Auto Trail saía
sem confirmação, a faixa de stop dinâmica nunca apertava, o trail
Blindagem ignorava o ruído, stop curto virava lote grande, virada
liquidava no pior ponto, contexto frágil era tratado como firme e o
diário tinha fantasma.

Regra de coerência de timeframe (Josevan, 22/12 22:35): análise, ATR,
faixa de stop, distância de trail, validade e tamanho na escala do
timeframe do gatilho. Contexto maior só filtra direção. Sem ATR fresco
do timeframe do gatilho, não dimensionar com ATR de outro timeframe.

Tudo aqui é puro e testável sem Chrome, sem corretora e sem mercado.
Quem chama decide o que fazer com o veredito; este módulo não envia,
não cancela e não toca em posição nenhuma.
"""
import math
import re
import time

try:
    from perfis_apex import obter_perfil_apex, risco_trade_usd
except Exception:  # pragma: no cover
    obter_perfil_apex = None
    risco_trade_usd = None

VALIDADE_FOLEGO_S = 600
VALIDADE_ATR_S = 600


def _f(v, padrao=None):
    try:
        if v is None or v == "":
            return padrao
        return float(v)
    except (TypeError, ValueError):
        return padrao


# ----------------------------------------------------------------------
# 2) Perfil Apex como TETO
# ----------------------------------------------------------------------
_RAIZES_MICRO = ("MES", "MNQ", "MYM", "M2K", "MGC", "MCL", "MBT")


def eh_micro(ativo):
    s = str(ativo or "").upper()
    return any(s.startswith(r) for r in _RAIZES_MICRO)


def tetos_do_perfil(plano, ativo=None):
    """Tetos duros do perfil Apex do plano, ou None sem perfil.

    Edição acima do teto não passa: quem dimensiona usa o MENOR entre
    plano e perfil em risco, contratos e limite diário.
    """
    pid = (plano or {}).get("perfil_apex")
    if not pid or obter_perfil_apex is None:
        return None
    perfil = obter_perfil_apex(pid)
    if not perfil:
        return None
    cons = None
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%", str(perfil.get("consistencia") or ""))
    if m:
        cons = float(m.group(1).replace(",", ".")) / 100.0
    return {
        "perfil_id": pid,
        "risco_trade_usd": float(risco_trade_usd(perfil)),
        "max_contratos": int(perfil["max_micro"] if eh_micro(ativo or "MES")
                             else perfil["max_mini"]),
        "limite_diario": _f(perfil.get("limite_diario")),
        "drawdown": _f(perfil.get("drawdown")),
        "capital": _f(perfil.get("capital")),
        "piso_inicial": _f(perfil.get("piso_inicial")),
        "consistencia_pct": cons,
    }


# ----------------------------------------------------------------------
# 1) Fôlego real da conta
# ----------------------------------------------------------------------
def folego_real(plano, agora=None):
    """Fôlego até o piso, de leitura confiável — ou (None, motivo).

    Fontes aceitas, nesta ordem:
    1. trailing_restante_plataforma (campo TR. REBAIXAMENTO lido da tela)
    2. capital_plataforma - piso_plataforma (piso lido ou digitado)
    3. capital_plataforma - (pico_plataforma - drawdown do perfil),
       com piso travado em capital + 100 nas PA
    Leitura com carimbo velho (>600s) não vale. Sem fonte, None:
    dimensionar sobre drawdown interno do dia é o defeito auditado.
    """
    plano = plano or {}
    agora = time.time() if agora is None else float(agora)
    ts = _f(plano.get("folego_ts"))
    if ts is not None and (agora - ts) > VALIDADE_FOLEGO_S:
        return None, "leitura de fôlego vencida (mais de 10 min)"
    trailing = _f(plano.get("trailing_restante_plataforma"))
    if trailing is not None and trailing >= 0:
        return trailing, "trailing restante lido da plataforma"
    capital = _f(plano.get("capital_plataforma"))
    piso = _f(plano.get("piso_plataforma"))
    if capital is not None and piso is not None:
        return max(0.0, capital - piso), "CAPITAL menos piso da plataforma"
    pico = _f(plano.get("pico_plataforma"))
    tetos = tetos_do_perfil(plano)
    dd = (tetos or {}).get("drawdown") or _f(plano.get("drawdown_maximo"))
    if capital is not None and pico is not None and dd:
        piso_calc = pico - dd
        cap = (tetos or {}).get("capital")
        if cap:
            piso_calc = min(piso_calc, cap + 100.0)
        return max(0.0, capital - piso_calc), "CAPITAL menos piso trailing calculado do pico"
    return None, ("sem leitura confiável de CAPITAL/piso/trailing da "
                  "plataforma — não dimensiono sobre drawdown interno do dia")



CAMPOS_FOLEGO_PLATAFORMA = (
    "capital_plataforma", "piso_plataforma",
    "trailing_restante_plataforma", "folego_ts",
)


def mesclar_folego_no_plano(plano, leitura):
    # A leitura da plataforma vive fora da config salva. Quem dimensiona
    # recebe uma copia do plano com CAPITAL/trailing e carimbo; sem esta
    # mescla, o ciclo lia o folego, anunciava tamanho e o recalc do envio
    # carregava plano fresco sem folego e devolvia zero (23/12 22:47).
    novo = dict(plano or {})
    leitura = leitura or {}
    for campo in CAMPOS_FOLEGO_PLATAFORMA:
        if leitura.get(campo) is not None:
            novo[campo] = leitura[campo]
    if leitura.get("folego_motivo"):
        novo["folego_motivo"] = leitura["folego_motivo"]
    return novo


def anuncio_execucao_permitido(autonomo, contratos, gate_ok=True):
    # Card, WhatsApp e chat so dizem EXECUTANDO/Mandando quando ha tamanho
    # maior que zero e o gate de envio ja passou na mesma leitura.
    try:
        n = int(contratos or 0)
    except (TypeError, ValueError):
        n = 0
    return bool(autonomo and gate_ok and n > 0)


def limite_diario_restante(tetos, realizado_dia, aberto=0.0):
    if not tetos or tetos.get("limite_diario") is None:
        return None
    perda = -min(0.0, (_f(realizado_dia, 0.0) or 0.0) + (_f(aberto, 0.0) or 0.0))
    return max(0.0, tetos["limite_diario"] - perda)


def consistencia_ok(lucros_por_dia, pct):
    """Melhor dia não pode passar de pct do lucro do ciclo."""
    if not pct:
        return True, None
    dias = [float(x) for x in (lucros_por_dia or [])]
    total = sum(dias)
    if total <= 0 or not dias:
        return True, None
    melhor = max(dias)
    if melhor > pct * total:
        return False, (f"consistência: melhor dia US${melhor:,.2f} é "
                       f"{melhor/total:.0%} do lucro do ciclo "
                       f"(US${total:,.2f}), acima dos {pct:.0%} do perfil")
    return True, None


# ----------------------------------------------------------------------
# 5/6) Volatilidade: faixa simétrica, múltiplo no gate, fator de risco
# ----------------------------------------------------------------------
def faixa_stop_simetrica(fixa, atr_pts, tick):
    """Faixa (mín,máx) em ticks adaptada dos DOIS lados ao ATR do gatilho.

    Piso = máx(fixo, 0,8×ATR) com teto de 75% do máximo fixo.
    Teto desce com ATR baixo: mín(máximo fixo, 2,5×ATR), nunca abaixo
    de 30 ticks (ou do máximo fixo, se ele for menor). ATR alto pode
    alargar o teto até 2× o fixo. Sem ATR, devolve a fixa.
    """
    if not fixa:
        return None
    lo_fix, hi_fix = int(fixa[0]), int(fixa[1])
    atr = _f(atr_pts)
    tick = _f(tick)
    if not atr or atr <= 0 or not tick or tick <= 0:
        return (lo_fix, hi_fix)
    atr_ticks = atr / tick
    if atr_ticks > hi_fix * 3.0:  # fita misturada, não mercado
        return (lo_fix, hi_fix)
    piso = max(lo_fix, min(int(math.ceil(0.8 * atr_ticks)),
                           int(round(hi_fix * 0.75))))
    teto_atr = int(math.floor(2.5 * atr_ticks))
    if teto_atr <= hi_fix:
        teto = max(min(30, hi_fix), teto_atr)
    else:
        teto = min(hi_fix * 2, teto_atr)
    teto = max(teto, piso + 1)
    return (piso, teto)


def multiplo_atr_ok(stop_ticks, atr_pts, tick, minimo=0.8, maximo=2.5):
    """Gate de múltiplo: stop entre 0,8 e 2,5× o ATR do gatilho."""
    atr = _f(atr_pts)
    tick = _f(tick)
    stop = _f(stop_ticks)
    if not atr or atr <= 0 or not tick or tick <= 0 or stop is None:
        return None, None  # sem ATR do gatilho, quem chama decide (não chuta)
    mult = stop / (atr / tick)
    return (minimo <= mult <= maximo), round(mult, 2)


def fator_volatilidade(atr_pts, atr_referencia_pts):
    """ATR alto reduz risco em dólar: fator entre 0,5 e 1,0."""
    atr, ref = _f(atr_pts), _f(atr_referencia_pts)
    if not atr or atr <= 0 or not ref or ref <= 0:
        return 1.0
    return max(0.5, min(1.0, ref / atr))


def atr_do_gatilho(atr_por_ativo_tf, chave, timeframe_segundos, agora=None):
    """ATR fresco SO do timeframe do gatilho. Outro timeframe nao serve.

    Frescor (23/12): a idade conta do fim do ultimo candle fechado,
    quando o registro o traz, com validade de max(600s, 3 candles do
    gatilho). E a regra que permite o ATR persistido atravessar uma
    queda e reabertura sem virar numero velho: 5m vale ate 15 min
    depois do ultimo candle fechado, nem um segundo alem. Registro
    sem ultimo_candle_fim usa o carimbo da medicao, como antes.
    """
    if not timeframe_segundos:
        return None
    reg = (atr_por_ativo_tf or {}).get((chave, timeframe_segundos))
    if not isinstance(reg, dict):
        return None
    tf_reg = _f(reg.get("timeframe_segundos"))
    if tf_reg is not None and int(tf_reg) != int(float(timeframe_segundos)):
        return None
    atr = _f(reg.get("atr"))
    referencia = _f(reg.get("ultimo_candle_fim")) or _f(reg.get("ts"))
    agora = time.time() if agora is None else float(agora)
    validade = max(VALIDADE_ATR_S, 3 * int(float(timeframe_segundos)))
    if not atr or atr <= 0 or not referencia:
        return None
    idade = agora - referencia
    if idade < -float(timeframe_segundos) or idade > validade:
        return None
    return atr


# ----------------------------------------------------------------------
# 4) Trail com piso de ruído
# ----------------------------------------------------------------------
def distancia_trail_com_ruido(distancia_ticks, ruido_ticks):
    """Distância do trail nunca menor que 0,8× o ruído (ATR do gatilho)."""
    dist = int(distancia_ticks or 0)
    ruido = _f(ruido_ticks)
    if ruido and ruido > 0:
        dist = max(dist, int(math.ceil(0.8 * ruido)))
    return dist


# ----------------------------------------------------------------------
# 7) Custo para virada liquidar posição
# ----------------------------------------------------------------------
def virada_pode_liquidar(probabilidade, prob_minima, margem,
                         confirmacoes=0, fechamento_candle=False,
                         pnl_aberto_r=None):
    """Liquidar posição por virada exige mais que trocar sugestão.

    Probabilidade pelo menos piso+margem+10, fechamento de candle do
    timeframe do gatilho e 2 confirmações seguidas — ou posição já a
    -0,8R ou pior, onde sair é gestão de stop, não virada fraca.
    """
    p, base, m = _f(probabilidade, 0) or 0, _f(prob_minima, 0) or 0, _f(margem, 0) or 0
    if pnl_aberto_r is not None and float(pnl_aberto_r) <= -0.8:
        return True, "posição a -0,8R ou pior: sair é gestão, não virada"
    if p < base + m + 10:
        return False, (f"virada fraca ({p:.0f}% < {base + m + 10:.0f}%): "
                       "não liquida posição no pior ponto")
    if not fechamento_candle:
        return False, "virada sem fechamento de candle do gatilho: não liquida"
    if int(confirmacoes or 0) < 2:
        return False, "virada com menos de 2 confirmações seguidas: não liquida"
    return True, "virada forte confirmada"


# ----------------------------------------------------------------------
# 8) Selo de qualidade de contexto
# ----------------------------------------------------------------------
def virada_cancela_pendente(confirmacoes):
    """Cancelar ordem PENDENTE viva por virada exige 2 leituras contrarias
    seguidas com qualidade. 23/12 13:21: uma unica leitura SELL de 72%
    cancelou a pendente BUY enviada 2 min antes, enquanto liquidar posicao
    ja exigia 2 confirmacoes. Invalidar cenario armado e cancelar ordem
    viva sao decisoes diferentes; a segunda e a cara."""
    try:
        return int(confirmacoes or 0) >= 2
    except (TypeError, ValueError):
        return False


def selo_qualidade_contexto(timeframe_confirmado=True, obstrucao=False,
                            janela_minimizada=False, modelo_local=False,
                            modelo_degradado=False, probabilidade=None,
                            probabilidade_calibrada=False):
    """(pode_ordem, probabilidade_ajustada, motivos).

    Obstrução, janela minimizada ou timeframe não confirmado: leitura
    não operável. Modelo local/degradado rebaixa a probabilidade para
    no máximo 70. Sem calibração, teto de 85 — probabilidade de 98%
    em série era enfeite, não medida.
    """
    motivos = []
    pode = True
    if not timeframe_confirmado:
        pode = False
        motivos.append("timeframe não confirmado")
    if obstrucao:
        pode = False
        motivos.append("obstrução visual sobre o gráfico")
    if janela_minimizada:
        pode = False
        motivos.append("janela minimizada, leitura não renderiza")
    prob = _f(probabilidade)
    if prob is not None:
        if modelo_local or modelo_degradado:
            if prob > 70:
                motivos.append("modelo local/degradado: probabilidade rebaixada a 70%")
            prob = min(prob, 70.0)
        if not probabilidade_calibrada and prob > 85:
            motivos.append("probabilidade sem calibração: teto de 85%")
            prob = 85.0
    return pode, prob, motivos


# ----------------------------------------------------------------------
# 9) Reconciliação por extrato/IDs, diário sem fantasma
# ----------------------------------------------------------------------
def reconciliar_por_ids(posicoes, execucoes):
    """Casa diário com extrato pelo ID da ordem.

    Devolve (posicoes_marcadas, divergencias). Fechada no diário sem
    execução correspondente no extrato vira divergente e o pnl deixa
    de contar como fato (pnl_final=None, desfecho_incerto=True) —
    fantasma de 18/12 (+US$4.015 sem ordem executada) não se repete.
    Execução do extrato sem registro no diário entra como divergência
    para conferência, nunca como lucro inventado.
    """
    ids_extrato = {}
    for e in execucoes or []:
        oid = str(e.get("id") or "").lstrip("#")
        if oid:
            ids_extrato[oid] = e
    divergencias = []
    marcadas = []
    ids_diario = set()
    for pos in posicoes or []:
        p = dict(pos)
        oid = str(p.get("ordem_id") or p.get("id_ordem") or "").lstrip("#")
        if oid:
            ids_diario.add(oid)
        if p.get("status") == "FECHADA" and p.get("enviada_plataforma"):
            if not oid or oid not in ids_extrato:
                p["divergente_extrato"] = True
                p["desfecho_incerto"] = True
                p["pnl_final"] = None
                divergencias.append(
                    f"diário fechou {p.get('ativo')} sem execução no "
                    f"extrato (id {oid or 'ausente'}): pnl anulado")
            elif ids_extrato[oid].get("estado") == "rejeitada":
                p["divergente_extrato"] = True
                p["desfecho_incerto"] = True
                p["pnl_final"] = None
                divergencias.append(
                    f"ordem {oid} rejeitada na plataforma mas fechada "
                    "no diário: pnl anulado")
        marcadas.append(p)
    for oid, e in ids_extrato.items():
        if oid not in ids_diario and e.get("estado") == "executada":
            divergencias.append(
                f"execução {oid} no extrato sem registro no diário: conferir")
    return marcadas, divergencias


def performance_sem_fantasma(registros):
    """Performance só conta registro com execução provada.

    Registro sem ordem_id e sem flag de execução confirmada é
    hipotético: fica fora do resultado real.
    """
    reais, hipoteticos = [], []
    for r in registros or []:
        if r.get("ordem_id") or r.get("execucao_confirmada"):
            reais.append(r)
        else:
            hipoteticos.append(r)
    return reais, hipoteticos


def contratos_finais_envio(contratos_base, contratos_dimensionados=None):
    """Tamanho que vai para a plataforma: nunca acima do dimensionado.

    23/12 12:57: a sugestao dimensionou 19, o escudo Kelly reduziu
    para 12 e o log anunciou 12, mas o registro da decisao recalculou
    a base e enviou 19. Reducao de risco que nao chega ao envio nao e
    reducao, e enfeite no relatorio. Com tamanho dimensionado
    informado, o envio usa o MENOR entre base recalculada e ele.
    """
    try:
        base = int(contratos_base)
    except (TypeError, ValueError):
        return 0
    if contratos_dimensionados is None:
        return base
    try:
        dim = int(contratos_dimensionados)
    except (TypeError, ValueError):
        return base
    if dim <= 0:
        return 0
    return min(base, dim)


def conferir_conta_plataforma(plano, leitura):
    """(ok, motivo, esperado_final, lido_final).

    A conta do SMC e um rotulo do Josevan, a conta da Tradovate e um ID.
    Sem vinculo salvo (conta_plataforma_final no plano) nao ha prova de
    que sao a mesma conta, e envio automatico nao sai no escuro. Com
    vinculo, divergencia bloqueia com os dois finais nomeados."""
    plano = plano or {}
    leitura = leitura or {}
    esperado = str(plano.get("conta_plataforma_final") or "").strip()
    lido = str(leitura.get("conta_plataforma_final")
               or leitura.get("conta_final") or "").strip()
    if not lido:
        return False, ("nao consegui ler a conta selecionada na Tradovate "
                       "pelo DOM, envio automatico bloqueado"), esperado, lido
    if not esperado:
        return False, (f"conta da Tradovate termina em {lido}, mas o plano "
                       "desta conta do SMC ainda nao tem o vinculo "
                       "conta_plataforma_final salvo, envio automatico "
                       "bloqueado ate vincular"), esperado, lido
    if not lido.endswith(esperado) and not esperado.endswith(lido):
        return False, (f"conta divergente: plano vinculado ao final "
                       f"{esperado}, Tradovate selecionada termina em "
                       f"{lido}, nenhuma ordem enviada"), esperado, lido
    return True, "", esperado, lido


def resumo_sizing(sizing):
    """Uma linha com a conta inteira do sizing, para tela, log e recusa."""
    z = sizing or {}
    def usd(v):
        try: return f"US${float(v):,.2f}"
        except (TypeError, ValueError): return "US$?"
    ticks = z.get("ticks_risco")
    ticks_txt = f"{float(ticks):g} ticks" if isinstance(ticks,(int,float)) else "ticks ?"
    teto = z.get("teto_que_cortou") or z.get("motivo_limite") or "orcamento do plano"
    return (f"Sizing: orcamento {usd(z.get('orcamento_usd', z.get('risco_usd')))}, "
            f"stop {ticks_txt}, {usd(z.get('risco_por_contrato'))} por contrato, "
            f"{int(z.get('contratos') or 0)} contrato(s), risco real "
            f"{usd(z.get('risco_real_usd'))}, teto que mandou: {teto}.")
