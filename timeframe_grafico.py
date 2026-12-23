"""Timeframe real do grafico: parsing, rotulo, papel e validade.

Modulo puro. O defeito que ele corrige (21/12): o motor afirmava velas
de 5m porque a config manual dizia 5, com o grafico em 30s na tela.
Quem manda e o tempo detectado na aba interna da Tradovate; config
manual e so referencia nao confirmada.
"""
import datetime
import math
import re

TF_MIN_SEG = 15
TF_MAX_SEG = 3600
_RE_TF = re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*([smh])\b", re.I)


def _segundos(valor, unidade):
    try:
        v = float(str(valor).replace(",", "."))
    except (TypeError, ValueError):
        return None
    u = str(unidade or "").lower()
    mult = {"s": 1.0, "m": 60.0, "h": 3600.0}.get(u)
    if not mult or v <= 0:
        return None
    seg = v * mult
    if seg < TF_MIN_SEG or seg > TF_MAX_SEG:
        return None
    return int(round(seg))


def parse_timeframe_texto(texto):
    """Primeiro timeframe plausivel num texto curto, em segundos ou None.

    Aceita 30s, 2,5m, 2.5m, 5m, 15m, 1h. Faixa 15s a 60m: fora dela e
    outra coisa (contagem, preco, horario), nao tempo de vela.
    """
    for m in _RE_TF.finditer(str(texto or "")):
        seg = _segundos(m.group(1), m.group(2))
        if seg:
            return seg
    return None


def parse_timeframe_manual(texto):
    """Campo manual: '30s', '2,5', '2.5m', '5' (minutos). Segundos ou None."""
    t = str(texto or "").strip().lower().replace(" ", "")
    if not t:
        return None
    seg = parse_timeframe_texto(t)
    if seg:
        return seg
    try:
        minutos = float(t.replace(",", "."))
    except ValueError:
        return None
    return _segundos(minutos, "m")


def rotulo_timeframe(segundos):
    try:
        seg = int(round(float(segundos)))
    except (TypeError, ValueError):
        return "timeframe nao confirmado"
    if seg < 60:
        return f"{seg}s"
    minutos = seg / 60.0
    if minutos == int(minutos):
        return f"{int(minutos)}m"
    return f"{minutos:g}m".replace(".", ",")


def rotulos_timeframes(segundos_lista):
    vistos = []
    for s in segundos_lista or []:
        try:
            s = int(round(float(s)))
        except (TypeError, ValueError):
            continue
        if TF_MIN_SEG <= s <= TF_MAX_SEG and s not in vistos:
            vistos.append(s)
    return ", ".join(rotulo_timeframe(s) for s in sorted(vistos))


def texto_timeframe_detectado(segundos_lista, agora=None):
    """Frase do prompt afirmando o tempo REAL detectado da janela."""
    tempos = sorted({int(round(float(s))) for s in (segundos_lista or [])
                     if s and TF_MIN_SEG <= float(s) <= TF_MAX_SEG})
    if not tempos:
        return ("TIMEFRAME NAO CONFIRMADO: nao consegui ler o tempo das "
                "velas na aba do grafico. Nao assuma 5m nem qualquer outro "
                "tempo; leia a estrutura sem cravar duracao de vela e nao "
                "arme ordem nova a partir desta leitura.")
    agora = agora or datetime.datetime.now()
    gatilho = tempos[0]
    epoch = agora.timestamp()
    fechada_epoch = int(epoch // gatilho) * gatilho - gatilho
    fechada = datetime.datetime.fromtimestamp(fechada_epoch)
    if len(tempos) == 1:
        cabeca = f"O grafico opera em velas de {rotulo_timeframe(gatilho)}"
    else:
        cabeca = (f"O grafico mostra velas de {rotulos_timeframes(tempos)}; "
                  f"o menor tempo ({rotulo_timeframe(gatilho)}) e o gatilho "
                  f"e o maior ({rotulo_timeframe(tempos[-1])}) e contexto "
                  "de vies e invalidacao")
    return (f"{cabeca} (detectado na aba, nao configurado a mao). "
            f"Agora sao {agora.strftime('%H:%M:%S')}, entao a ultima vela "
            f"de {rotulo_timeframe(gatilho)} JA FECHADA comecou as "
            f"{fechada.strftime('%H:%M:%S')} — a seguinte ainda esta se "
            "formando. Estruture a leitura NESSE tempo grafico: tamanho "
            "de Order Block, distancia de stop e o que conta como quebra "
            "de estrutura mudam com o tempo da vela; ruido do tempo menor "
            "nao e estrutura do tempo maior.")


def papel_por_tempo(segundos_janela, segundos_todas):
    """Maior tempo = contexto (arma sem ordenar); menor = gatilho.

    Uma janela so, ou tempos iguais: gatilho. Janela com varios tempos
    internos: gatilho pelo menor, contexto pelo maior (papel misto).
    """
    try:
        meu = int(round(float(segundos_janela)))
    except (TypeError, ValueError):
        return "nao_confirmado"
    tempos = [int(round(float(s))) for s in (segundos_todas or [])
              if s and TF_MIN_SEG <= float(s) <= TF_MAX_SEG]
    if not tempos or meu <= min(tempos):
        return "gatilho"
    return "contexto"


def validade_cenario_segundos(timeframe_gatilho_seg, velas=9,
                              teto_seg=45 * 60, piso_seg=120):
    """Validade em numero de velas do gatilho, com teto absoluto.

    9 velas preserva o teto historico em 5m (45 min); em 30s da 4,5 min,
    em 2,5m da 22,5 min, em 15m o teto segura em 45 min.
    """
    try:
        tf = float(timeframe_gatilho_seg)
    except (TypeError, ValueError):
        tf = 300.0
    if tf < TF_MIN_SEG or tf > TF_MAX_SEG:
        tf = 300.0
    return int(max(piso_seg, min(teto_seg, velas * tf)))


def escala_distancia(timeframe_seg):
    """Fator de escala da regua de distancia vs 5m (raiz do tempo)."""
    try:
        tf = float(timeframe_seg)
    except (TypeError, ValueError):
        tf = 300.0
    if tf < TF_MIN_SEG or tf > TF_MAX_SEG:
        tf = 300.0
    return math.sqrt(tf / 300.0)


def chave_bucket_timeframe(timeframe_seg):
    try:
        seg = int(round(float(timeframe_seg)))
    except (TypeError, ValueError):
        return None
    if seg < TF_MIN_SEG or seg > TF_MAX_SEG:
        return None
    return f"tf{seg}s"
