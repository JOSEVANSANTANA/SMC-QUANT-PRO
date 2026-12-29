#!/usr/bin/env python3
"""Persistencia do ATR do gatilho entre reaberturas (23/12/2026).

O defeito: os candles da fita viviam so em memoria. Cada queda ou
restart zerava o aquecimento do ATR(14) de 5m, e o gate, certo em nao
dimensionar sem ATR fresco do timeframe do gatilho, bloqueava sugestao
boa por mais de uma hora mesmo com todos os outros gates livres.

Aqui o estado que sobrevive e o candle, nao so o numero: por ativo e
timeframe do gatilho guardamos os ultimos candles agregados da fita,
o ATR medido e o fim do ultimo candle fechado. Na reabertura os
candles persistidos sao mesclados com a semente das memorias de preco
preco-ciclo (preco real lido por ciclo) e com a fita ao vivo, que
assume assim que anda. Nunca ATR de outro timeframe convertido.

FRESCOR DECLARADO: o ATR persistido so vale se o ultimo candle
fechado terminou ha no maximo max(600s, 3 x timeframe) e, quando ha
preco atual para conferir, o preco nao se afastou mais de 3x ATR do
ultimo fechamento. Fora disso e ATR velho e nao libera ordem nova.
"""
import datetime
import json
import os
import re
import time

VALIDADE_BASE_S = 600
MAX_CANDLES_GUARDADOS = 60


def validade_para_tf(timeframe_segundos):
    try:
        tf = int(float(timeframe_segundos))
    except (TypeError, ValueError):
        return VALIDADE_BASE_S
    return max(VALIDADE_BASE_S, 3 * tf)


def chave_registro(ativo, timeframe_segundos):
    return "%s|%d" % (str(ativo or "").upper(), int(float(timeframe_segundos)))


def _f(v, padrao=None):
    try:
        if v is None or v == "":
            return padrao
        return float(v)
    except (TypeError, ValueError):
        return padrao


def _candle_valido(c):
    if not isinstance(c, dict):
        return None
    inicio = _f(c.get("inicio"))
    abertura = _f(c.get("abertura"))
    maxima = _f(c.get("maxima"))
    minima = _f(c.get("minima"))
    fechamento = _f(c.get("fechamento"))
    if None in (inicio, abertura, maxima, minima, fechamento):
        return None
    if min(abertura, maxima, minima, fechamento) <= 0 or maxima < minima:
        return None
    return {"inicio": inicio, "abertura": abertura, "maxima": maxima,
            "minima": minima, "fechamento": fechamento,
            "volume": _f(c.get("volume"), 0.0) or 0.0,
            "negocios": int(_f(c.get("negocios"), 0) or 0)}


def carregar_estado(caminho):
    try:
        with open(caminho, encoding="utf-8") as fh:
            dados = json.load(fh)
    except Exception:
        return {"registros": {}}
    if not isinstance(dados, dict) or not isinstance(dados.get("registros"), dict):
        return {"registros": {}}
    return dados


def salvar_estado(caminho, estado):
    """Escrita atomica: crash no meio nao apaga o estado anterior."""
    try:
        pasta = os.path.dirname(os.path.abspath(caminho))
        os.makedirs(pasta, exist_ok=True)
        tmp = caminho + ".tmp-%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(estado, fh, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, caminho)
        return True
    except Exception:
        return False


def ultimo_candle_fechado(candles, timeframe_segundos, agora=None):
    agora = time.time() if agora is None else float(agora)
    tf = float(timeframe_segundos)
    fechados = [c for c in (candles or [])
                if _candle_valido(c) and float(c["inicio"]) + tf <= agora]
    return fechados[-1] if fechados else None


def atualizar_registro(estado, ativo, timeframe_segundos, candles, atr,
                       agora=None, fonte="fita"):
    agora = time.time() if agora is None else float(agora)
    tf = int(float(timeframe_segundos))
    limpos = [c for c in (_candle_valido(x) for x in (candles or [])) if c]
    limpos.sort(key=lambda c: c["inicio"])
    limpos = limpos[-MAX_CANDLES_GUARDADOS:]
    fechado = ultimo_candle_fechado(limpos, tf, agora)
    reg = {
        "ativo": str(ativo or "").upper(),
        "timeframe_segundos": tf,
        "atr": _f(atr),
        "ts": agora,
        "ultimo_candle_fim": (float(fechado["inicio"]) + tf) if fechado else None,
        "ultimo_fechamento": float(fechado["fechamento"]) if fechado else None,
        "candles_fechados": len([c for c in limpos
                                 if float(c["inicio"]) + tf <= agora]),
        "fonte": fonte,
        "candles": limpos,
    }
    estado.setdefault("registros", {})[chave_registro(ativo, tf)] = reg
    return reg


def mesclar_candles(*listas):
    """Mescla candles por inicio. Listas posteriores tem prioridade de
    abertura/fechamento (fita ao vivo manda), maxima/minima sao o
    extremo real observado em qualquer fonte."""
    por_inicio = {}
    for rank, lista in enumerate(listas):
        for bruto in lista or []:
            c = _candle_valido(bruto)
            if not c:
                continue
            atual = por_inicio.get(c["inicio"])
            if atual is None:
                c["_rank"] = rank
                por_inicio[c["inicio"]] = c
                continue
            atual["maxima"] = max(atual["maxima"], c["maxima"])
            atual["minima"] = min(atual["minima"], c["minima"])
            atual["volume"] = max(atual["volume"], c["volume"])
            atual["negocios"] = max(atual["negocios"], c["negocios"])
            if rank >= atual.get("_rank", 0):
                atual["abertura"] = c["abertura"]
                atual["fechamento"] = c["fechamento"]
                atual["_rank"] = rank
    saida = []
    for inicio in sorted(por_inicio):
        c = dict(por_inicio[inicio])
        c.pop("_rank", None)
        saida.append(c)
    return saida


def _ts_ponto(ponto):
    ts = ponto.get("ts") if isinstance(ponto, dict) else None
    if isinstance(ts, (int, float)):
        return float(ts)
    if isinstance(ts, str):
        try:
            return float(ts)
        except ValueError:
            try:
                return datetime.datetime.fromisoformat(ts).timestamp()
            except ValueError:
                return None
    return None


def candles_de_precos(pontos, timeframe_segundos):
    """Candles OHLC dos precos reais lidos por ciclo (preco-ciclo).

    Cada ponto e um preco observado, nao um negocio da fita: a
    amplitude pode sair menor que a da fita, nunca inventada. Serve
    de semente para o aquecimento nao zerar a cada reabertura.
    """
    tf = float(timeframe_segundos)
    if tf <= 0:
        return []
    baldes = {}
    for ponto in pontos or []:
        if not isinstance(ponto, dict):
            continue
        preco = _f(ponto.get("preco_atual", ponto.get("preco")))
        ts = _ts_ponto(ponto)
        if not preco or preco <= 0 or not ts:
            continue
        inicio = int(ts // tf) * tf
        c = baldes.get(inicio)
        if c is None:
            baldes[inicio] = {"inicio": float(inicio), "abertura": preco,
                              "maxima": preco, "minima": preco,
                              "fechamento": preco, "volume": 0.0,
                              "negocios": 1}
        else:
            c["maxima"] = max(c["maxima"], preco)
            c["minima"] = min(c["minima"], preco)
            c["fechamento"] = preco
            c["negocios"] += 1
    return [baldes[k] for k in sorted(baldes)]


def registro_fresco(reg, ativo, timeframe_segundos, agora=None,
                    preco_atual=None):
    """(ok, motivo). Identidade, idade e distancia do preco."""
    if not isinstance(reg, dict):
        return False, "sem registro persistido"
    tf = int(float(timeframe_segundos))
    if str(reg.get("ativo") or "").upper() != str(ativo or "").upper():
        return False, "registro de outro ativo"
    if int(_f(reg.get("timeframe_segundos"), -1)) != tf:
        return False, "registro de outro timeframe"
    atr = _f(reg.get("atr"))
    if not atr or atr <= 0:
        return False, "sem ATR medido"
    fim = _f(reg.get("ultimo_candle_fim"))
    if not fim:
        return False, "sem candle fechado"
    agora = time.time() if agora is None else float(agora)
    idade = agora - fim
    if idade < -tf:
        return False, "candle fechado no futuro"
    if idade > validade_para_tf(tf):
        return False, ("ultimo candle fechado ha %.0fs, validade de %ds"
                       % (idade, validade_para_tf(tf)))
    preco = _f(preco_atual)
    fechamento = _f(reg.get("ultimo_fechamento"))
    if preco and fechamento and abs(preco - fechamento) > 3.0 * atr:
        return False, "preco afastou mais de 3x ATR do ultimo fechamento"
    return True, "fresco"


def atr_persistido_valido(estado, ativo, timeframe_segundos, agora=None,
                          preco_atual=None):
    reg = (estado or {}).get("registros", {}).get(
        chave_registro(ativo, timeframe_segundos))
    ok, _motivo = registro_fresco(reg, ativo, timeframe_segundos,
                                  agora=agora, preco_atual=preco_atual)
    return float(reg["atr"]) if ok else None


# ----------------------------------------------------------------------
# ATR da estacao sem fita (Profit/WIN, 28/12/2026)
#
# O defeito das 17h40: BUY WING27 74% nao dimensionou sem ATR fresco.
# A semente preco-ciclo misturava escalas da MESMA cotacao (168.905 e
# 169605, ponto de milhar pt-BR lido como decimal) e o balde inteiro
# era descartado como "fita misturada". Alem disso a semente era
# filtrada so pela raiz (WIN), sem plataforma, sem contrato completo
# e sem timeframe: memoria de outro contrato ou de outra janela
# entrava como se fosse leitura da estacao Profit.
#
# Regra daqui: ATR do WIN nasce SO de leituras carimbadas da estacao
# Profit do contrato atual (ex.: WING27), separadas por contrato e
# timeframe, com validade fresca. Sem ATR(14) completo (15 candles
# fechados consecutivos do timeframe), fallback deterministico =
# amplitude recente (max-min) das leituras da estacao na janela de
# 3 timeframes, com minimo de leituras e de abrangencia. Sem base
# suficiente, devolve None: numero sem base nao se inventa.
# ----------------------------------------------------------------------

_RAIZES_ESCALA_MILHAR = ("WIN", "IND")


def contrato_completo(simbolo):
    """'wing27' -> 'WING27'. Nao abrevia ano: WING7 e ambiguo."""
    return re.sub(r"[^A-Z0-9]", "", str(simbolo or "").strip().upper())


def normalizar_preco_leitura(ativo, preco):
    """Preco de leitura na escala de pontos do contrato, ou None.

    WIN/IND cotam em dezenas de milhares de pontos e a tela pt-BR
    escreve 169.520: a leitura as vezes devolve 169.52 ou 168.905
    (ponto de milhar como decimal). Valor entre 50 e 1000 nesses
    ativos e a forma em milhares, x1000. Valor entre 1000 e 10000 e
    truncado/ambiguo: None, nao se chuta. Outros ativos intactos.
    """
    p = _f(preco)
    if p is None or p <= 0:
        return None
    simbolo = contrato_completo(ativo)
    if simbolo.startswith(_RAIZES_ESCALA_MILHAR):
        if 50.0 <= p < 1000.0:
            return p * 1000.0
        if p < 10000.0:
            return None
    return p


# Leitura de preco por imagem as vezes erra um digito (29/12 08:55:
# 186510 no meio de 169600) e um unico ponto inflava o ATR do WIN.
DESVIO_MAX_DA_VIZINHANCA = 0.03


def descartar_leituras_absurdas(pontos, vizinhos=5):
    """Tira o ponto que foge mais de 3% da mediana dos vizinhos.

    So em memoria: o registro de precos no disco fica intacto.
    """
    bons = []
    for i, ponto in enumerate(pontos):
        janela = sorted(p["preco"] for p in
                        pontos[max(0, i - vizinhos):i + vizinhos + 1])
        meio = janela[len(janela) // 2]
        if len(janela) < 3 or \
                abs(ponto["preco"] - meio) <= DESVIO_MAX_DA_VIZINHANCA * meio:
            bons.append(ponto)
    return bons


def filtrar_pontos_estacao(pontos, contrato, plataforma="profit",
                           agora=None):
    """So leituras carimbadas da estacao daquele contrato.

    Exige plataforma igual, contrato completo igual (campo `contrato`
    gravado na leitura; simbolo abreviado legado, sem carimbo, nao
    prova contrato nem estacao e fica fora), preco normalizavel e
    carimbo nao futuro. Devolve [{ts, preco, contrato, plataforma,
    estacao_id, timeframe_segundos}] ordenado.
    """
    alvo = contrato_completo(contrato)
    plat = str(plataforma or "").strip().lower()
    agora = time.time() if agora is None else float(agora)
    saida = []
    for ponto in pontos or []:
        if not isinstance(ponto, dict):
            continue
        if str(ponto.get("plataforma") or "").strip().lower() != plat:
            continue
        if contrato_completo(ponto.get("contrato")) != alvo or not alvo:
            continue
        ts = _ts_ponto(ponto)
        preco = normalizar_preco_leitura(
            alvo, ponto.get("preco_atual", ponto.get("preco")))
        if ts is None or preco is None or ts > agora + 60:
            continue
        saida.append({
            "ts": ts, "preco": preco, "preco_atual": preco,
            "contrato": alvo, "plataforma": plat,
            "estacao_id": ponto.get("estacao_id"),
            "timeframe_segundos": ponto.get("timeframe_segundos"),
        })
    saida.sort(key=lambda p: p["ts"])
    return descartar_leituras_absurdas(saida)


def _true_ranges(candles):
    trs = []
    anterior = None
    for c in candles or []:
        if anterior is None:
            trs.append(float(c["maxima"]) - float(c["minima"]))
        else:
            trs.append(max(float(c["maxima"]) - float(c["minima"]),
                           abs(float(c["maxima"]) - anterior),
                           abs(float(c["minima"]) - anterior)))
        anterior = float(c["fechamento"])
    return trs


def atr_estacao(pontos_brutos, contrato, timeframe_segundos, agora=None,
                plataforma="profit"):
    """ATR/fallback das leituras da estacao, ou None sem base fresca.

    Devolve dict com atr, fonte (texto pronto para log), contrato,
    timeframe_segundos, ultimo_candle_fim, ultimo_fechamento,
    n_leituras e n_candles_fechados. Separado por contrato+timeframe
    por construcao: quem chama guarda em (contrato, tf).
    """
    agora = time.time() if agora is None else float(agora)
    tf = int(float(timeframe_segundos))
    if tf <= 0:
        return None
    pontos = filtrar_pontos_estacao(pontos_brutos, contrato,
                                    plataforma=plataforma, agora=agora)
    if not pontos:
        return None
    validade = validade_para_tf(tf)
    ultimo = pontos[-1]
    if agora - ultimo["ts"] > validade:
        return None
    candles = candles_de_precos(pontos, tf)
    fechados = [c for c in candles if float(c["inicio"]) + tf <= agora]
    # ATR(14) de verdade: 15 candles fechados CONSECUTIVOS do tf.
    consecutivos = []
    for c in reversed(fechados):
        if consecutivos and abs(float(consecutivos[0]["inicio"])
                                - float(c["inicio"]) - tf) > 1:
            break
        consecutivos.insert(0, c)
    if len(consecutivos) >= 15:
        ultimos = consecutivos[-15:]
        fim = float(ultimos[-1]["inicio"]) + tf
        if agora - fim <= validade:
            trs = _true_ranges(ultimos)
            atr = sum(trs[1:]) / 14.0
            if atr > 0 and abs(ultimo["preco"]
                               - float(ultimos[-1]["fechamento"])) <= 3.0 * atr:
                return {
                    "atr": float(atr),
                    "fonte": ("leituras da estacao %s %s (ATR14, %d candles "
                              "fechados de %ds)"
                              % (plataforma, contrato_completo(contrato),
                                 len(ultimos), tf)),
                    "contrato": contrato_completo(contrato),
                    "timeframe_segundos": tf,
                    "ultimo_candle_fim": fim,
                    "ultimo_fechamento": float(ultimos[-1]["fechamento"]),
                    "n_leituras": len(pontos),
                    "n_candles_fechados": len(fechados),
                    "fallback": False,
                }
    # Fallback deterministico: amplitude recente das leituras da
    # estacao na janela de 3 timeframes. Minimo de 5 leituras
    # abrangendo pelo menos 1 timeframe; amplitude zero nao serve.
    janela = 3 * tf
    recentes = [p for p in pontos if p["ts"] >= agora - janela]
    if len(recentes) < 5:
        return None
    abrangencia = recentes[-1]["ts"] - recentes[0]["ts"]
    if abrangencia < tf:
        return None
    precos = [p["preco"] for p in recentes]
    amplitude = max(precos) - min(precos)
    if amplitude <= 0:
        return None
    fim = (float(fechados[-1]["inicio"]) + tf) if fechados else ultimo["ts"]
    return {
        "atr": float(amplitude),
        "fonte": ("amplitude recente das leituras da estacao %s %s "
                  "(fallback sem ATR14: max-min de %d leituras em %ds)"
                  % (plataforma, contrato_completo(contrato),
                     len(recentes), janela)),
        "contrato": contrato_completo(contrato),
        "timeframe_segundos": tf,
        "ultimo_candle_fim": fim,
        "ultimo_fechamento": ultimo["preco"],
        "n_leituras": len(recentes),
        "n_candles_fechados": len(fechados),
        "fallback": True,
    }
