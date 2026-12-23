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
