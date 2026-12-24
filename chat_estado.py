#!/usr/bin/env python3
"""Chat de estado, dedupe de avisos e ordem natural (23/12/2026).

Nasceu do log de 22 a 23/12: pergunta simples caia no fallback generico
com a cota Gemini estourada, aviso repetido a cada minuto mudando so a
contagem, geometria identica reenviada horas depois e probabilidade sem
componentes. Tudo aqui e puro e testavel, sem API, sem corretora e sem
enviar ordem nenhuma. Quem chama decide; este modulo so classifica,
monta texto com dado real recebido e diz se um aviso e repeticao.
"""
import re
import time
import unicodedata


def _sem_acento(texto):
    t = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ----------------------------------------------------------------------
# Intencao deterministica de estado
# ----------------------------------------------------------------------
def intencao_estado(texto):
    """Pergunta de estado interno, ou None. Pergunta nao e comando:
    'o motor esta ligado?' nao liga nada, 'mantem ou encerra?' nao
    encerra nada."""
    t = _sem_acento(texto)
    if re.search(r"\bmant\w*\b.{0,30}\bou\b.{0,20}\b(encerr|fech|sai|zer)\w*", t) \
            or re.search(r"\b(encerr|fech)\w*\b.{0,20}\bou\b.{0,20}\bmant\w*", t):
        return "MANTEM_OU_ENCERRA"
    if re.search(r"\bmotor\b", t) and re.search(
            r"\b(esta|ta|ficou|continua|segue)\b.{0,20}\b(ligado|desligado|rodando|parado|ativo)\b"
            r"|\b(ligado|desligado)\b.{0,10}\?", t):
        return "ESTADO_MOTOR"
    if re.search(r"\b(estou|to|estamos)\b.{0,15}\b(posicionado|comprado|vendido|zerado|flat)\b", t) \
            or re.search(r"\b(minha|a) posicao\b.{0,20}\b(qual|como|esta|aberta)\b", t) \
            or re.search(r"\btem (posicao|ordem) (aberta|viva|pendente)\b", t):
        return "ESTADO_POSICAO"
    return None


def _linha_posicao(p, preco=None):
    partes = [f"{p.get('direcao')} {p.get('ativo')} {p.get('contratos')} ctr",
              f"entrada {p.get('entry')}", f"stop {p.get('stop')}",
              f"alvo {p.get('tp1')}"]
    if p.get("tp2"):
        partes.append(f"alvo 2 {p.get('tp2')}")
    pr = _f(preco)
    stop, tp1 = _f(p.get("stop")), _f(p.get("tp1"))
    if pr is not None and stop is not None:
        partes.append(f"preco lido {pr:g}, a {abs(pr - stop):g} pts do stop")
    if pr is not None and tp1 is not None:
        partes.append(f"a {abs(tp1 - pr):g} pts do alvo")
    return ", ".join(partes)


def responder_estado(intencao, estado):
    """Texto deterministico a partir do snapshot real da mesa.

    estado: motor (bool), conta, posicoes_abertas (lista), ordens_vivas
    (lista), ultima_leitura (dict com acao/ativo/preco/hora/probabilidade),
    resultado_hoje (float ou None). Sem dado, diz que nao tem, nao inventa.
    """
    estado = estado or {}
    motor = bool(estado.get("motor"))
    abertas = estado.get("posicoes_abertas") or []
    vivas = estado.get("ordens_vivas") or []
    leitura = estado.get("ultima_leitura") or {}
    preco = leitura.get("preco")
    linhas = []
    if intencao == "ESTADO_MOTOR":
        linhas.append("O motor esta LIGADO, analisando no ciclo dele."
                      if motor else
                      "O motor esta DESLIGADO. Para ligar, diga 'liga o motor'.")
    if abertas:
        for p in abertas:
            linhas.append("Posicao aberta: " + _linha_posicao(p, preco) + ".")
    else:
        linhas.append("Posicao zerada no diario, nenhuma posicao aberta.")
    if vivas:
        for p in vivas:
            linhas.append("Ordem viva aguardando entrada: "
                          + _linha_posicao(p, preco) + ".")
    else:
        linhas.append("Nenhuma ordem viva no diario.")
    if leitura.get("ativo"):
        linhas.append(
            f"Ultima leitura: {leitura.get('acao')} {leitura.get('ativo')} "
            f"a {leitura.get('preco')}"
            + (f", probabilidade {leitura.get('probabilidade')}%" 
               if leitura.get("probabilidade") is not None else "")
            + (f", as {leitura.get('hora')}" if leitura.get("hora") else "")
            + ".")
    res = estado.get("resultado_hoje")
    if res is not None:
        linhas.append(f"Resultado do diario neste pregao: US${float(res):+,.2f}.")
    if intencao == "MANTEM_OU_ENCERRA":
        if not abertas and not vivas:
            linhas.insert(0, "Esta zerado, nao ha posicao para manter nem "
                             "para encerrar.")
        elif abertas:
            p = abertas[0]
            pr, stop, tp1 = _f(preco), _f(p.get("stop")), _f(p.get("tp1"))
            compra = str(p.get("direcao")).upper() == "BUY"
            invalidou = pr is not None and stop is not None and (
                pr <= stop if compra else pr >= stop)
            bateu_alvo = pr is not None and tp1 is not None and (
                pr >= tp1 if compra else pr <= tp1)
            if invalidou:
                veredito = ("Veredito pela regra: o preco lido ja passou do "
                            "stop, a tese invalidou, encerrar e o que a regra "
                            "manda. Nao encerrei nada, a decisao e sua.")
            elif bateu_alvo:
                veredito = ("Veredito pela regra: o preco lido ja alcancou o "
                            "alvo 1, parcial ou encerramento e o que a regra "
                            "manda. Nao mexi em nada, a decisao e sua.")
            else:
                veredito = ("Veredito pela regra: mantem, o preco lido esta "
                            "entre o stop e o alvo e a tese nao invalidou. "
                            f"Invalidacao e o stop em {p.get('stop')}.")
            linhas.insert(0, veredito)
        else:
            linhas.insert(0, "Nao ha posicao aberta, ha ordem viva aguardando "
                             "entrada. Manter ou cancelar essa ordem e decisao "
                             "sua, nao mexi em nada.")
    return "\n".join(linhas)


# ----------------------------------------------------------------------
# Dedupe de avisos repetidos
# ----------------------------------------------------------------------
def chave_sem_contagem(texto):
    """Assinatura do aviso sem os numeros que mudam sozinhos (contagem
    regressiva, leituras, minutos). 'pausa, faltam 12 min' e 'pausa,
    faltam 11 min' sao o MESMO evento."""
    t = _sem_acento(texto)
    t = re.sub(r"\d+(?:[.,]\d+)?", "#", t)
    return re.sub(r"\s+", " ", t).strip()


class DedupeAvisos:
    """Um aviso por evento, reaviso so em mudanca material ou apos o
    cooldown. Material = assinatura diferente sem a contagem."""

    def __init__(self):
        self._vistos = {}

    def deve_avisar(self, chave, assinatura, agora=None, cooldown_s=1800):
        agora = time.time() if agora is None else agora
        ass = chave_sem_contagem(assinatura)
        anterior = self._vistos.get(chave)
        if anterior and anterior[0] == ass and agora - anterior[1] < cooldown_s:
            return False
        self._vistos[chave] = (ass, agora)
        return True

    def limpar(self, chave):
        self._vistos.pop(chave, None)


def mensagem_cancelamento_simples(quais, contexto, motivo, nada_a_cancelar):
    """Uma frase simples: o que aconteceu com aquela ordem e o estado
    depois. Sem cabecalho confuso e sem repetir a mesma ordem."""
    if nada_a_cancelar:
        return (f"Conferi a plataforma por causa de {quais}"
                + (f" ({contexto})" if contexto else "")
                + ": nao havia ordem viva para cancelar, ela ja tinha saido "
                  "ou expirado, e a posicao esta zerada. Nada foi cancelado "
                  "agora porque nao havia o que cancelar.")
    return (f"Ordens canceladas na plataforma: {quais}"
            + (f" ({contexto})" if contexto else "")
            + f". {motivo or ''}").strip()


# ----------------------------------------------------------------------
# Geometria reciclada e probabilidade com componentes
# ----------------------------------------------------------------------
def geometria_identica_recente(nova, anteriores, agora=None, janela_h=12):
    """Registro anterior com a MESMA geometria na janela, ou None."""
    agora = time.time() if agora is None else agora
    for p in anteriores or []:
        ts = _f(p.get("ts_criacao"))
        if ts is None or agora - ts > janela_h * 3600:
            continue
        # 23/12 13:19: TP1 mudou 1 tick (7398.25 para 7398.5) e a igualdade
        # exata deixou a MESMA geometria executada rearmar. Tolerancia de
        # 2 ticks em cada nivel: e o mesmo setup com ruido de leitura.
        def _perto(a, b, tol=0.5):
            a, b = _f(a), _f(b)
            return a is not None and b is not None and abs(a - b) <= tol
        if (str(p.get("direcao")).upper() == str(nova.get("direcao")).upper()
                and str(p.get("ativo", "")).upper() == str(nova.get("ativo", "")).upper()
                and _perto(p.get("entry"), nova.get("entry"))
                and _perto(p.get("stop"), nova.get("stop"))
                and _perto(p.get("tp1"), nova.get("tp1"))):
            return p
    return None


def pode_rearmar_geometria(nova, anteriores, preco_atual, gatilho_novo=False,
                           agora=None, leitura_fresca=False):
    """Geometria identica so rearma com gatilho novo de fita/CVD ou com o
    preco de volta a zona da entrada com leitura fresca. Longe da zona e
    sem gatilho, e cenario reciclado. Devolve (pode, motivo)."""
    anterior = geometria_identica_recente(nova, anteriores, agora=agora)
    if anterior is None:
        return True, ""
    entrada, stop, preco = _f(nova.get("entry")), _f(nova.get("stop")), _f(preco_atual)
    risco = abs(entrada - stop) if entrada is not None and stop is not None else None
    na_zona = bool(preco is not None and risco
                   and abs(preco - entrada) <= risco * 0.5)
    # 23/12: setup que JA EXECUTOU E FECHOU (BUY 7385, +US$368.60 as 13:03)
    # rearmou as 13:19 so porque a anti-repeticao de 20 min venceu e o preco
    # estava a 2.75 pts da entrada. Executada e fechada exige as DUAS
    # coisas: retorno a zona E gatilho novo de fita/CVD. Uma so nao basta.
    executada = (str(anterior.get("status") or "").upper() == "FECHADA"
                 or str(anterior.get("execucao") or "").upper() == "CONFIRMADA"
                 or bool(anterior.get("data_abertura")))
    if executada:
        if gatilho_novo and na_zona:
            return True, ("geometria ja executada rearmando com retorno a "
                          "zona e gatilho novo de fita/CVD")
        return False, (f"geometria de {anterior.get('data_criacao') or 'antes'} "
                       f"ja executou e fechou ({nova.get('direcao')} "
                       f"{nova.get('ativo')} entrada {nova.get('entry')}, stop "
                       f"{nova.get('stop')}, alvo {nova.get('tp1')}); sem retorno "
                       "a zona com gatilho novo de fita/CVD nao rearma, "
                       "cenario reciclado")
    # 24/12: geometria CANCELADA ou VENCIDA sem executar nao e cenario
    # reciclado eterno. Com gatilho novo de fita/CVD ou leitura fresca
    # calibrada deste ciclo, rearma. A distancia da entrada continua
    # julgada depois: rearmar nao autoriza entrada velha longe do preco.
    _status_ant = str(anterior.get("status") or "").upper()
    _desfecho_ant = str(anterior.get("desfecho") or anterior.get("resultado")
                        or "").upper()
    cancelada_sem_executar = (
        _status_ant in ("CANCELADA", "EXPIRADA", "CANCELADA_NAO_EXECUTOU")
        or "NAO_EXECUTOU" in _desfecho_ant or "NÃO_EXECUTOU" in _desfecho_ant)
    if cancelada_sem_executar and not anterior.get("execucao_incerta"):
        if gatilho_novo:
            return True, ("geometria cancelada sem executar rearmando com "
                          "gatilho novo de fita/CVD")
        if leitura_fresca:
            return True, ("geometria cancelada sem executar rearmando com "
                          "leitura fresca calibrada")
    if gatilho_novo:
        return True, "geometria repetida com gatilho novo de fita/CVD"
    if na_zona:
        return True, "preco de volta a zona da entrada com leitura fresca"
    return False, (f"geometria identica a de {anterior.get('data_criacao') or 'antes'} "
                   f"({nova.get('direcao')} {nova.get('ativo')} entrada "
                   f"{nova.get('entry')}, stop {nova.get('stop')}, alvo "
                   f"{nova.get('tp1')}) sem gatilho novo e com o preco fora da "
                   "zona, cenario reciclado nao rearma")


def texto_probabilidade_componentes(base, delta_aplicado, final, porques=None,
                                   modelo=None):
    """Probabilidade com os componentes, nunca um numero solto. O delta
    mostrado e o APLICADO, nao o bruto que o teto cortou."""
    partes = [f"leitura {float(base):.0f}%"]
    if delta_aplicado:
        partes.append(f"aprendizado {float(delta_aplicado):+.1f} pts aplicado")
    if modelo:
        partes.append(f"modelo {modelo}")
    txt = f"probabilidade {float(final):.0f}% (" + ", ".join(partes) + ")"
    if porques:
        txt += ", " + " · ".join(str(p) for p in porques[:3])
    return txt


def razao_curta_sugestao(timeframe_rotulo=None, confluencias=None, cvd=None,
                         preco_atual=None, entrada=None, stop=None,
                         validade_min=None):
    """Porque curto e especifico, so com dado que existe."""
    partes = []
    if timeframe_rotulo:
        partes.append(f"gatilho {timeframe_rotulo}")
    conf = [str(c) for c in (confluencias or []) if c][:3]
    if conf:
        partes.append(", ".join(conf))
    if cvd is not None:
        partes.append(f"CVD {float(cvd):+.0f}")
    pr, en = _f(preco_atual), _f(entrada)
    if pr is not None and en is not None:
        partes.append(f"preco a {abs(pr - en):g} pts da entrada")
    if stop is not None:
        partes.append(f"invalidacao no stop {stop}")
    if validade_min:
        partes.append(f"validade {validade_min} min")
    return "Por que: " + ", ".join(partes) + "." if partes else ""


# ----------------------------------------------------------------------
# Ordem em linguagem natural, com confirmacao obrigatoria
# ----------------------------------------------------------------------
def interpretar_ordem_natural(texto, preco_referencia=None):
    """'venda 10 contrato no 73622' vira pedido estruturado AMBIGUO, nunca
    ordem. Devolve dict ou None se nao parece ordem manual."""
    t = _sem_acento(texto)
    m_lado = re.search(r"\b(vende|venda|vender|sell|short)\b", t)
    m_compra = re.search(r"\b(compra|comprar|compre|buy|long)\b", t)
    if not m_lado and not m_compra:
        return None
    if re.search(r"\b(o que|como|por ?que|quando|devo|acha)\b", t) and "?" in str(texto):
        return None
    m_qtd = re.search(r"(\d+)\s*(contratos?|ctr|ct)\b", t) or \
        re.search(r"\b(?:venda|vende|compra|compre)\s+(\d+)\b", t)
    if not m_qtd:
        return None
    resto = t[m_qtd.end():]
    m_preco = re.search(r"(?:no|em|a|@|preco|entrada)?\s*(\d{3,6}(?:[.,]\d{1,2})?)\b", resto)
    if not m_preco:
        return None
    bruto = m_preco.group(1)
    preco = _f(bruto.replace(",", "."))
    ambiguo = False
    interpretado = preco
    ref = _f(preco_referencia)
    # Preco sem decimal longe da referencia: 73622 com mercado a 7357 e
    # quase certamente 7362,25 digitado sem virgula, mas QUEM confirma e
    # ele, nunca o programa.
    if ref and preco and abs(preco - ref) > ref * 0.2:
        candidatos = []
        for divisor in (10, 100):
            cand = preco / divisor
            if abs(cand - ref) < ref * 0.05:
                # encaixa no tick de 0,25 mais proximo
                candidatos.append(round(cand * 4) / 4)
        if candidatos:
            ambiguo = True
            interpretado = candidatos[0]
    def _nivel(padrao):
        m = re.search(padrao + r"\s*(?:em|no|a|@)?\s*(\d{3,6}(?:[.,]\d{1,2})?)", t)
        return _f(m.group(1).replace(",", ".")) if m else None
    return {
        "direcao": "SELL" if m_lado else "BUY",
        "contratos": int(m_qtd.group(1)),
        "preco_digitado": bruto,
        "preco": interpretado,
        "ambiguo": ambiguo,
        "stop": _nivel(r"\bstop\b"),
        "alvo": _nivel(r"\b(?:alvo|tp|objetivo)\b"),
    }


def texto_confirmacao_ordem(ordem, ativo):
    linhas = [f"Entendi ordem manual: {ordem['direcao']} {ativo} "
              f"{ordem['contratos']} ctr a {ordem['preco']:g}."]
    if ordem.get("ambiguo"):
        linhas.append(f"Voce digitou {ordem['preco_digitado']}, interpretei "
                      f"como {ordem['preco']:g}. Confirme esse preco exato, "
                      "preco ambiguo nunca vira ordem sem a sua confirmacao.")
    if ordem.get("stop") is not None:
        linhas.append(f"Stop {ordem['stop']:g}.")
    if ordem.get("alvo") is not None:
        linhas.append(f"Alvo {ordem['alvo']:g}.")
    faltam = [n for n in ("stop", "alvo") if ordem.get(n) is None]
    if faltam:
        linhas.append("Falta " + " e ".join(faltam) + ": me diga o valor, "
                      "ordem manual sem stop e alvo nao sai.")
    else:
        linhas.append("Nada foi enviado. Responda CONFIRMA ORDEM para enviar "
                      "exatamente assim, ou corrija o que estiver errado.")
    return "\n".join(linhas)
