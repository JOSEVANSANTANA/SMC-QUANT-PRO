"""Camada preditiva do SMC Quant Pro (21/12/2026).

Desenho aprovado por Josevan apos o diagnostico de 21/12: prever onde o
preco pode ir, armar o cenario antes e so executar quando o gatilho
confirmar. Este modulo e PURO (sem GUI, sem rede, sem ordem): decide
estado, distancia, probabilidade calibrada e gatilho tatico a partir de
numeros que o motor ja tem. Quem envia continua sendo o caminho antigo,
com os gates daqui na frente.

Regras que este modulo impoe (todas nasceram de erro provado no log):
1. Uma decisao por ativo: CONTEXTO e 5M alimentam o MESMO cenario.
   Leitura contraria da outra janela vira contradicao registrada, nao
   uma segunda ordem.
2. Pullback longe nao vira ordem pendente: distancia maior que
   2 ATR (piso 8 pontos, teto 12 pontos, solto em 22/12 a pedido do
   Josevan) deixa o cenario ARMADO sem ordem. O teto antigo de 2-3
   pontos matava a entrada normal do MES; limite longe nao arrisca
   ate preencher e expira no prazo do plano.
3. Validade por invalidacao (preco cruza o stop estrutural), com teto
   de tempo de 45 min, nao por relogio de 7-10 min.
4. Probabilidade calibrada: bonus de aprendizado teto +3 (era ~+10),
   penalidade por distancia, contradicao e expiracoes recentes.
   Expiracao sem preenchimento e falha e entra na conta.
5. Ordem incerta congela novas entradas no ativo ate reconciliar.
6. Gatilho tatico deterministico na fita/CVD: sweep+reclaim,
   rompimento com CVD a favor, rejeicao na zona. Sem modelo de visao.
"""
import math
import time

try:
    from timeframe_grafico import validade_cenario_segundos, escala_distancia
except Exception:  # modulo puro irmao; fallback preserva o teto antigo
    def validade_cenario_segundos(tf, **_k):
        return VALIDADE_MAX_SEG
    def escala_distancia(tf):
        return 1.0

ESTADOS = ("SEM_CENARIO", "DESENHADO", "ARMADO", "GATILHO_CONFIRMADO",
           "ORDEM_ENVIADA", "POSICAO_ABERTA", "INVALIDADO",
           "EXPIRADO_INVALIDACAO", "INCERTO")

VALIDADE_MAX_SEG = 45 * 60
BONUS_APRENDIZADO_MAX = 3.0
PROBABILIDADE_TETO = 92.0


def _escala_tick(tick):
    """Escala da regua MES (tick 0,25) para o tick do ativo.

    28/12/2026, Profit: o teto de zona era 8 pontos fixos, regua do
    MES aplicada ao WIN (tick 5). Entrada a 35 pontos do preco (7
    ticks, colada) virava "cenario armado sem ordem" e o loop tatico
    vigiava uma fita que o Profit nao tem. A regua nasce em TICKS:
    8 pontos no MES sao 32 ticks; no WIN sao 160 pontos.
    """
    try:
        tick = float(tick or 0)
    except (TypeError, ValueError):
        tick = 0.0
    return (tick / 0.25) if tick > 0 else 1.0


def distancia_maxima_pullback(atr, timeframe_segundos=300, tick=0.25):
    """Distancia maxima (pontos) para a limite nascer pendente.

    Normalizada pelo ATR do PROPRIO timeframe, pela raiz do tempo e
    pelo TICK do ativo: a regua de 5m (piso 8, teto 12 pontos no MES,
    solta em 22/12) encolhe em 30s, cresce em 15m e vira 160/240
    pontos no WIN, em vez de o WIN herdar distancia de MES.
    """
    escala = escala_distancia(timeframe_segundos) * _escala_tick(tick)
    try:
        atr = float(atr or 0)
    except (TypeError, ValueError):
        atr = 0.0
    if atr <= 0:
        return round(8.0 * escala, 2)
    return round(max(8.0 * escala, min(12.0 * escala, 2.0 * atr)), 2)


def avaliar_distancia(acao, preco, entry, atr=None, timeframe_segundos=300,
                      tick=0.25):
    """Classifica a entrada: perto (ordem pode nascer), longe (arma sem
    ordem) ou preco ja passou da entrada (rompimento/reclaim)."""
    try:
        preco = float(preco); entry = float(entry)
    except (TypeError, ValueError):
        return {"modo": "invalido", "distancia": None, "pode_pendente": False,
                "motivo": "preco/entrada nao numericos"}
    if preco <= 0 or entry <= 0 or acao not in ("BUY", "SELL"):
        return {"modo": "invalido", "distancia": None, "pode_pendente": False,
                "motivo": "preco/entrada invalidos"}
    # Distancia assinada: positiva = preco ainda nao chegou na entrada
    # (pullback pendente), negativa = preco ja passou da entrada.
    distancia = (preco - entry) if acao == "BUY" else (entry - preco)
    teto = distancia_maxima_pullback(atr, timeframe_segundos, tick=tick)
    if distancia < -teto:
        return {"modo": "preco_passou", "distancia": round(distancia, 2),
                "teto": teto, "pode_pendente": False,
                "motivo": (f"preco ja passou {abs(distancia):.2f} pts da entrada; "
                           "limite atras do preco nao persegue, redesenha a zona")}
    if distancia <= teto:
        return {"modo": "pullback_perto", "distancia": round(distancia, 2),
                "teto": teto, "pode_pendente": True,
                "motivo": f"entrada a {distancia:.2f} pts do preco (teto {teto:.2f})"}
    return {"modo": "pullback_longe", "distancia": round(distancia, 2),
            "teto": teto, "pode_pendente": False,
            "motivo": (f"entrada a {distancia:.2f} pts do preco (teto {teto:.2f}); "
                       "cenario fica ARMADO sem ordem ate o preco chegar na zona")}


def instrucao_geometria_fresca(acao, preco, entry, atr=None,
                               timeframe_segundos=300, tick=0.25):
    """Instrucao deterministica apos entrada velha/longe barrada.

    Nao inventa nivel: manda redesenhar da estrutura ATUAL perto do preco,
    com teto de distancia e sem perseguir. Sem estrutura fresca, HOLD.
    """
    teto = distancia_maxima_pullback(atr, timeframe_segundos, tick=tick)
    perseguir = round(12.0 * _escala_tick(tick), 2)
    return (
        f"A entrada anterior {entry} ficou velha/longe do preco {preco} "
        f"e esse cenario morreu. Nao repita a mesma zona. Redesenhe do zero "
        f"a partir da estrutura ATUAL perto do preco: VWAP, Order Block "
        f"recente nao mitigado, FVG recente ou reteste de rompimento, com "
        f"entrada a no maximo {teto:.2f} pontos do preco atual e nunca "
        f"perseguindo alem de {perseguir:g} pontos. Stop atras da estrutura dentro da "
        f"faixa por ATR, R:R minimo 2 e probabilidade minima preservados. "
        f"Se nao houver estrutura fresca perto do preco, retorne HOLD. "
        f"Nunca invente entrada a mercado sem estrutura.")


def calibrar_probabilidade(probabilidade, bonus_aprendizado=0.0,
                           distancia=None, contradicao=False,
                           expiradas_recentes=0, modelo_reserva=False,
                           tick=0.25):
    """Probabilidade final honesta. Devolve (valor, detalhe)."""
    try:
        base = float(probabilidade or 0)
    except (TypeError, ValueError):
        base = 0.0
    detalhe = []
    bonus = max(0.0, min(BONUS_APRENDIZADO_MAX, float(bonus_aprendizado or 0)))
    if bonus:
        detalhe.append(f"aprendizado +{bonus:.1f} (teto {BONUS_APRENDIZADO_MAX:g})")
    valor = base + bonus
    if distancia is not None:
        # Limiares em ticks do ativo: 2/3/5 pontos sao regua do MES.
        # No WIN (tick 5) viram 40/60/100 pontos; entrada a 35 pontos
        # nao desconta 12 da probabilidade de um BUY de 74%.
        d = abs(float(distancia))
        esc = _escala_tick(tick)
        if d > 5 * esc:
            valor -= 12; detalhe.append(f"distancia >{5 * esc:g} pts -12")
        elif d > 3 * esc:
            valor -= 7; detalhe.append(f"distancia >{3 * esc:g} pts -7")
        elif d > 2 * esc:
            valor -= 3; detalhe.append(f"distancia >{2 * esc:g} pts -3")
    if contradicao:
        valor -= 10; detalhe.append("contradicao entre janelas -10")
    if expiradas_recentes:
        pen = min(10, 2 * int(expiradas_recentes))
        valor -= pen; detalhe.append(f"{expiradas_recentes} expirada(s) recente(s) -{pen}")
    if modelo_reserva:
        valor -= 3; detalhe.append("modelo de reserva -3")
    valor = max(0.0, min(PROBABILIDADE_TETO, valor))
    return round(valor, 1), "; ".join(detalhe) or "sem ajuste"


class MaquinaCenario:
    """Um cenario ativo por ativo+conta. CONTEXTO = vies/invalidacao,
    5M = gatilho/entrada. Leitura contraria nao abre segundo cenario."""

    def __init__(self):
        self.cenarios = {}   # (conta, ativo) -> dict
        self.incertos = {}   # (conta, ativo) -> motivo

    def marcar_incerto(self, conta, ativo, motivo):
        self.incertos[(conta, ativo)] = motivo
        c = self.cenarios.get((conta, ativo))
        if c:
            c["estado"] = "INCERTO"

    def limpar_incerto(self, conta, ativo):
        self.incertos.pop((conta, ativo), None)

    def registrar_leitura(self, conta, ativo, acao, entry, stop, tp1, tp2,
                          preco, janela="", probabilidade=0.0, agora=None,
                          timeframe_segundos=None, papel=None,
                          timeframe_confirmado=True, tick=0.25, atr=None,
                          limiar_virada=None):
        """Funde a leitura no cenario unico. Devolve dict com estado e
        se esta leitura pode virar ordem (decisao unica)."""
        agora = time.time() if agora is None else agora
        chave = (conta, ativo)
        if chave in self.incertos:
            return {"estado": "INCERTO", "pode_ordem": False,
                    "motivo": f"ordem incerta congela entrada: {self.incertos[chave]}"}
        atual = self.cenarios.get(chave)
        if not timeframe_confirmado:
            # Sem tempo de vela confirmado nao se arma ordem nova por
            # esta leitura, e nunca se assume 5m (defeito de 21/12).
            return {"estado": atual["estado"] if atual else "SEM_CENARIO",
                    "pode_ordem": False, "timeframe_confirmado": False,
                    "motivo": ("timeframe nao confirmado na aba do grafico; "
                               "leitura nao arma ordem nova")}
        # Papel pelo TEMPO relativo, nao pelo nome da janela. O nome so
        # entra como compatibilidade de chamadas antigas sem timeframe.
        if papel in ("contexto", "gatilho"):
            eh_contexto = papel == "contexto"
        else:
            eh_contexto = "CONTEXTO" in str(janela).upper()
        if atual and atual["estado"] in ("ARMADO", "DESENHADO", "GATILHO_CONFIRMADO"):
            # Cenario armado SEM ORDEM nao congela o ativo: antes de
            # contradizer, ele passa pela validade com o preco DESTA
            # leitura (invalidacao, distancia na escala do tick e
            # teto de tempo). 28/12 17h41: BUY armado sem ordem (sem
            # ATR/zona) barrou o SELL de 72% do ciclo seguinte e o
            # loop tatico nunca o encerraria, porque o Profit nao tem
            # fita para vigiar. Morto o armado, a leitura nova decide.
            if preco:
                _val = self.verificar_validade(conta, ativo, preco,
                                               agora=agora)
                if not _val.get("valido"):
                    atual = None
            if atual and acao in ("BUY", "SELL") and acao != atual["acao"]:
                # Virada com qualidade sobre cenario ainda sem ordem
                # substitui o armado: uma decisao por ativo nao e uma
                # decisao congelada. A regua e a mesma de virar a mao
                # (piso + margem, passada por quem chama); leitura
                # contraria fraca continua contradicao registrada.
                if (limiar_virada is not None
                        and float(probabilidade or 0) >= float(limiar_virada)
                        and atual["estado"] in ("ARMADO", "DESENHADO")):
                    atual["estado"] = "INVALIDADO"
                    atual = None
                else:
                    atual["contradicao"] = True
                    atual["ultima_contradicao"] = agora
                    return {"estado": atual["estado"], "pode_ordem": False,
                            "contradicao": True,
                            "motivo": (f"leitura {acao} de '{janela}' contradiz o cenario "
                                       f"{atual['acao']} armado; uma decisao por ativo, "
                                       "sem segunda ordem")}
            if atual and acao == atual["acao"]:
                # Mesmo cenario: atualiza, nao redescobre. Contexto atualiza
                # vies/invalidacao; 5M atualiza zona/gatilho.
                if eh_contexto:
                    atual["vies_contexto"] = acao
                    if stop:
                        atual["invalidacao"] = float(stop)
                else:
                    if entry:
                        atual["entry"] = float(entry)
                    if stop:
                        atual["stop"] = float(stop)
                        atual["invalidacao"] = float(stop)
                    if tp1:
                        atual["tp1"] = float(tp1)
                    if tp2:
                        atual["tp2"] = float(tp2)
                atual["atualizado_em"] = agora
                atual["leituras"] = atual.get("leituras", 1) + 1
                return {"estado": atual["estado"], "pode_ordem": not eh_contexto,
                        "repetido": True,
                        "motivo": "mesmo cenario atualizado, sem nova chamada de decisao"}
        if acao not in ("BUY", "SELL"):
            return {"estado": atual["estado"] if atual else "SEM_CENARIO",
                    "pode_ordem": False, "motivo": "HOLD nao arma cenario"}
        cenario = {
            "conta": conta, "ativo": ativo, "acao": acao,
            "entry": float(entry or 0), "stop": float(stop or 0),
            "invalidacao": float(stop or 0),
            "tp1": float(tp1 or 0), "tp2": float(tp2 or 0),
            "estado": "ARMADO", "criado_em": agora, "atualizado_em": agora,
            "validade_ate": agora + validade_cenario_segundos(timeframe_segundos),
            "probabilidade": float(probabilidade or 0),
            "janela_origem": janela, "contradicao": False, "leituras": 1,
            "timeframe_segundos": timeframe_segundos,
            "tick": tick, "atr": atr,
            "papel": "contexto" if eh_contexto else "gatilho",
            "vies_contexto": acao if eh_contexto else None,
        }
        self.cenarios[chave] = cenario
        return {"estado": "ARMADO", "pode_ordem": not eh_contexto,
                "novo": True,
                "motivo": ("cenario armado pelo tempo maior (contexto); "
                           "ordem so pelo gatilho do tempo menor/fita"
                           if eh_contexto else "cenario armado")}

    def verificar_validade(self, conta, ativo, preco, agora=None):
        """Validade por invalidacao, nao por relogio curto."""
        agora = time.time() if agora is None else agora
        c = self.cenarios.get((conta, ativo))
        if not c or c["estado"] not in ("ARMADO", "DESENHADO", "GATILHO_CONFIRMADO"):
            return {"valido": False, "motivo": "sem cenario armado"}
        inv = c.get("invalidacao") or 0
        if preco and inv:
            if c["acao"] == "BUY" and preco <= inv:
                c["estado"] = "INVALIDADO"
                return {"valido": False, "motivo": f"preco {preco} cruzou invalidacao {inv}"}
            if c["acao"] == "SELL" and preco >= inv:
                c["estado"] = "INVALIDADO"
                return {"valido": False, "motivo": f"preco {preco} cruzou invalidacao {inv}"}
        # 24/12: preco afastou alem do teto, zona velha morre. Cenario
        # armado esperando pullback nao fica vivo ancorado longe enquanto
        # o mercado anda; nasce geometria nova da estrutura atual.
        _dist_frescor = avaliar_distancia(
            c["acao"], preco, c.get("entry"), atr=c.get("atr"),
            timeframe_segundos=c.get("timeframe_segundos") or 300,
            tick=c.get("tick") or 0.25)
        if _dist_frescor.get("modo") in ("pullback_longe", "preco_passou"):
            c["estado"] = "EXPIRADO_INVALIDACAO"
            return {"valido": False,
                    "motivo": ("zona velha morreu por distancia: "
                               + str(_dist_frescor.get("motivo") or "")
                               + "; redesenhar geometria fresca perto do preco")}
        if agora > c.get("validade_ate", 0):
            c["estado"] = "EXPIRADO_INVALIDACAO"
            return {"valido": False, "motivo": "teto de validade do cenario (9 velas do gatilho, max 45 min)"}
        return {"valido": True, "motivo": "cenario valido"}

    def encerrar(self, conta, ativo, estado="INVALIDADO"):
        c = self.cenarios.get((conta, ativo))
        if c:
            c["estado"] = estado
        return c


def gatilho_tatico(acao, preco, entry, invalidacao, cvd_delta=None,
                   negocios=None, tick=0.25):
    """Loop tatico deterministico (1-5s, sem modelo): o preco chegou na
    zona e a fita confirma? negocios: lista de dicts com 'preco'/'price'
    e 'lado'/'side' opcional, mais recentes por ultimo."""
    try:
        preco = float(preco); entry = float(entry)
    except (TypeError, ValueError):
        return {"confirmado": False, "motivo": "sem preco"}
    if preco <= 0 or entry <= 0 or acao not in ("BUY", "SELL"):
        return {"confirmado": False, "motivo": "sem preco/entrada"}
    zona = max(2 * tick, 0.5)
    na_zona = abs(preco - entry) <= zona
    passou = (preco < entry - zona) if acao == "BUY" else (preco > entry + zona)
    cvd = None
    try:
        cvd = float(cvd_delta) if cvd_delta is not None else None
    except (TypeError, ValueError):
        cvd = None
    cvd_a_favor = None
    if cvd is not None:
        cvd_a_favor = cvd > 0 if acao == "BUY" else cvd < 0
    # Sweep + reclaim: a fita recente cruzou a entrada contra e voltou.
    reclaim = False
    if negocios:
        precos = []
        for n in negocios[-60:]:
            try:
                precos.append(float(n.get("preco", n.get("price"))))
            except (TypeError, ValueError, AttributeError):
                pass
        if precos:
            if acao == "BUY":
                reclaim = min(precos) < entry and preco >= entry
            else:
                reclaim = max(precos) > entry and preco <= entry
    if invalidacao:
        inv = float(invalidacao)
        if (acao == "BUY" and preco <= inv) or (acao == "SELL" and preco >= inv):
            return {"confirmado": False, "invalidado": True,
                    "motivo": f"preco cruzou invalidacao {inv}"}
    if reclaim and cvd_a_favor is not False:
        return {"confirmado": True, "modo": "sweep_reclaim",
                "motivo": "sweep da zona com reclaim e CVD nao contrario"}
    if na_zona and cvd_a_favor:
        return {"confirmado": True, "modo": "rejeicao_zona",
                "motivo": "preco na zona com CVD a favor"}
    if passou and cvd_a_favor:
        return {"confirmado": False, "modo": "rompimento_sem_reteste",
                "motivo": "preco passou da zona; espera reteste, nao persegue"}
    return {"confirmado": False,
            "motivo": ("fora da zona" if not na_zona else "na zona sem CVD a favor")}


def _conta_do_registro(p, conta_legada="conta_1"):
    """Conta dona do registro. Sem conta_id, registro antigo da legada."""
    return p.get("conta_id") or conta_legada


def tentativas_do_dia(posicoes, hoje_prefixo, conta_id=None,
                      conta_legada="conta_1"):
    """Tentativa enviada conta no teto, inclusive expirada/cancelada.
    Em 21/12 foram 34 envios em pernas e o freio so contou 6.

    23/12: com conta_id, conta SO a conta ativa. Sem filtro, as 17
    tentativas da legacy1 matavam a sugestao da Instant com teto 6
    antes de ela nascer. Registro sem conta_id e da legada, nunca da
    conta nova, para nao liberar a conta errada nem travar a certa.
    """
    n = 0
    for p in posicoes or []:
        if not isinstance(p, dict):
            continue
        if conta_id and _conta_do_registro(p, conta_legada) != conta_id:
            continue
        if not str(p.get("data_criacao", "")).startswith(hoje_prefixo):
            continue
        if p.get("enviada_plataforma") or p.get("status") in (
                "PENDENTE", "ABERTA", "FECHADA", "CANCELADA"):
            # Historico importado, replay e registro retirado do relatorio
            # nao sao tentativas novas do motor live e nao consomem o teto.
            if (p.get("origem") == "EXTRATO"
                    or str(p.get("ambiente") or "").lower() == "replay"
                    or p.get("status") in ("EXCLUIDA", "SUBSTITUIDA")):
                continue
            n += 1
    return n


def expiradas_recentes_conta(posicoes, hoje_prefixo, conta_id=None,
                             conta_legada="conta_1"):
    """Canceladas de hoje da conta ativa, para a calibracao.

    Mesma regra do freio: expirada da outra conta nao desconta
    probabilidade nesta. Sem conta_id no registro, e da legada.
    """
    n = 0
    for p in posicoes or []:
        if not isinstance(p, dict):
            continue
        if conta_id and _conta_do_registro(p, conta_legada) != conta_id:
            continue
        if p.get("status") == "CANCELADA" and str(
                p.get("data_criacao", "")).startswith(hoje_prefixo):
            n += 1
    return n


# ---------------------------------------------------------------------
# HIBRIDO DETERMINISTICO (21/12/2026, ordem de Josevan: "faca valer")
#
# Vigia deterministico (fita/CVD, loop tatico) emite EVENTO CANDIDATO.
# IA local classifica curto, Gemini confirma raro e fresco, motor valida
# tudo e so ele dispara. Este trecho continua PURO: validade, fila de
# tamanho um, debounce/cooldown, orcamento Gemini e leitura da resposta
# curta da local. Quem chama modelo e quem envia ordem e o main_app.
# ---------------------------------------------------------------------
import hashlib
import json as _json

EVENTO_VALIDADE_SEG = 30.0
EVENTO_MAX_DESLOCAMENTO_PTS = 1.0
EVENTO_COOLDOWN_ZONA_SEG = 180.0
GEMINI_EVENTO_MAX_HORA = 4
GEMINI_EVENTO_MAX_DIA = 20
LOCAL_EVENTO_CONFIANCA_MINIMA = 60.0


def chave_evento(conta, ativo, acao, entry):
    """Anti-duplicidade por conta, ativo, direcao e zona (entry arredondado
    ao ponto: a mesma zona redesenhada a 0,25 nao vira evento novo)."""
    try:
        zona = round(float(entry or 0))
    except (TypeError, ValueError):
        zona = 0
    return (str(conta or ""), str(ativo or "").upper(),
            str(acao or "").upper(), zona)


def criar_evento_candidato(conta, ativo, acao, entry, stop, tp1, tp2,
                           preco, motivo="", modo="", cvd_delta=None,
                           probabilidade=0.0, agora=None):
    """Evento candidato com validade curta em tempo E preco. Devolve None
    se a geometria minima nao existe: candidato sem zona nao nasce."""
    agora = time.time() if agora is None else float(agora)
    try:
        entry = float(entry or 0); preco = float(preco or 0)
        stop = float(stop or 0)
    except (TypeError, ValueError):
        return None
    if acao not in ("BUY", "SELL") or entry <= 0 or preco <= 0 or stop <= 0:
        return None
    if acao == "BUY" and stop >= entry:
        return None
    if acao == "SELL" and stop <= entry:
        return None
    chave = chave_evento(conta, ativo, acao, entry)
    bruto = f"{chave}|{agora:.3f}|{preco:g}"
    return {
        "id": hashlib.sha1(bruto.encode("utf-8")).hexdigest()[:12],
        "chave": chave, "conta": conta, "ativo": str(ativo or "").upper(),
        "acao": acao, "entry": entry, "stop": stop,
        "tp1": float(tp1 or 0), "tp2": float(tp2 or 0),
        "preco_evento": preco, "motivo": str(motivo or ""),
        "modo": str(modo or ""), "cvd_delta": cvd_delta,
        "probabilidade": float(probabilidade or 0),
        "criado_em": agora, "valido_ate": agora + EVENTO_VALIDADE_SEG,
        "estado": "CANDIDATO",
    }


def validar_evento(evento, preco_atual=None, agora=None):
    """Validade do candidato: 30s, preco andou no maximo 1 ponto desde o
    evento, nao saiu da zona (entry +- 1 ponto) e nao cruzou invalidacao.
    O que vier primeiro mata o candidato. Nunca persegue."""
    if not isinstance(evento, dict):
        return {"valido": False, "motivo": "sem evento"}
    agora = time.time() if agora is None else float(agora)
    if agora > float(evento.get("valido_ate") or 0):
        return {"valido": False,
                "motivo": f"validade de {EVENTO_VALIDADE_SEG:g}s vencida "
                          f"({agora - float(evento.get('criado_em') or agora):.0f}s)"}
    if preco_atual is not None:
        try:
            preco = float(preco_atual)
        except (TypeError, ValueError):
            return {"valido": False, "motivo": "preco atual nao numerico"}
        if preco <= 0:
            return {"valido": False, "motivo": "sem preco atual"}
        desloc = abs(preco - float(evento.get("preco_evento") or preco))
        if desloc > EVENTO_MAX_DESLOCAMENTO_PTS:
            return {"valido": False,
                    "motivo": f"preco andou {desloc:.2f} pts desde o evento "
                              f"(teto {EVENTO_MAX_DESLOCAMENTO_PTS:g}); nao persegue"}
        if abs(preco - float(evento.get("entry") or preco)) > EVENTO_MAX_DESLOCAMENTO_PTS:
            return {"valido": False,
                    "motivo": "preco saiu da zona do evento"}
        stop = float(evento.get("stop") or 0)
        if stop and ((evento.get("acao") == "BUY" and preco <= stop) or
                     (evento.get("acao") == "SELL" and preco >= stop)):
            return {"valido": False, "motivo": "preco cruzou a invalidacao"}
    return {"valido": True, "motivo": "evento dentro da validade"}


class FilaEventoUnico:
    """Fila de tamanho UM com debounce/cooldown por zona.

    Candidato novo substitui o velho ainda nao processado (nunca enfileira
    passado). Depois de processado, a mesma zona fica em cooldown: o vigia
    nao chama a IA local de novo pelo mesmo gatilho a cada 2 segundos."""

    def __init__(self, cooldown_seg=EVENTO_COOLDOWN_ZONA_SEG):
        self.cooldown_seg = float(cooldown_seg)
        self.pendente = None
        self._ultimo_por_chave = {}

    def oferecer(self, evento, agora=None):
        agora = time.time() if agora is None else float(agora)
        if not isinstance(evento, dict):
            return {"aceito": False, "motivo": "evento invalido"}
        chave = evento.get("chave") or chave_evento(
            evento.get("conta"), evento.get("ativo"),
            evento.get("acao"), evento.get("entry"))
        ultimo = self._ultimo_por_chave.get(chave)
        if ultimo is not None and agora - ultimo < self.cooldown_seg:
            return {"aceito": False,
                    "motivo": f"cooldown da zona ({self.cooldown_seg:g}s), "
                              f"faltam {self.cooldown_seg - (agora - ultimo):.0f}s"}
        substituido = self.pendente is not None
        self.pendente = evento
        return {"aceito": True, "substituido": substituido,
                "motivo": "candidato na fila unica" +
                          (" (substituiu o anterior)" if substituido else "")}

    def retirar(self, agora=None):
        agora = time.time() if agora is None else float(agora)
        evento, self.pendente = self.pendente, None
        if evento is not None:
            chave = evento.get("chave") or chave_evento(
                evento.get("conta"), evento.get("ativo"),
                evento.get("acao"), evento.get("entry"))
            self._ultimo_por_chave[chave] = agora
        return evento


class OrcamentoGeminiEvento:
    """Orcamento duro de confirmacoes Gemini por evento: hora e dia.
    Confirmacao por evento e rara por construcao; sem orcamento, o
    candidato morre. Nunca dispara so com a IA local."""

    def __init__(self, max_hora=GEMINI_EVENTO_MAX_HORA,
                 max_dia=GEMINI_EVENTO_MAX_DIA):
        self.max_hora = int(max_hora)
        self.max_dia = int(max_dia)
        self._carimbos = []

    def _podar(self, agora):
        self._carimbos = [t for t in self._carimbos if agora - t < 86400]

    def pode(self, agora=None):
        agora = time.time() if agora is None else float(agora)
        self._podar(agora)
        na_hora = sum(1 for t in self._carimbos if agora - t < 3600)
        if na_hora >= self.max_hora:
            return {"pode": False,
                    "motivo": f"orcamento Gemini de evento: {na_hora}/"
                              f"{self.max_hora} na ultima hora"}
        if len(self._carimbos) >= self.max_dia:
            return {"pode": False,
                    "motivo": f"orcamento Gemini de evento: "
                              f"{len(self._carimbos)}/{self.max_dia} em 24h"}
        return {"pode": True,
                "motivo": f"orcamento Gemini de evento livre "
                          f"({na_hora}/{self.max_hora}h, "
                          f"{len(self._carimbos)}/{self.max_dia}dia)"}

    def reservar(self, agora=None):
        agora = time.time() if agora is None else float(agora)
        veredito = self.pode(agora)
        if veredito["pode"]:
            self._carimbos.append(agora)
        return veredito


def prompt_curto_evento(evento):
    """Prompt curto de classificacao para a IA local: pergunta fechada,
    saida curta. Nao e o prompt completo de decisao do ciclo."""
    return (
        "Voce e a observadora local do SMC Quant Pro. O vigia deterministico "
        "de fita/CVD detectou um gatilho. Classifique SOMENTE se o grafico "
        "confirma o cenario armado. Nao invente preco, nao sugira contratos "
        "nem risco. Responda apenas JSON curto: "
        '{"candidato": true|false, "direcao": "BUY"|"SELL"|"HOLD", '
        '"confianca": 0-100, "motivo": "ate 12 palavras"}\n'
        f"Ativo {evento.get('ativo')} | cenario {evento.get('acao')} | "
        f"entrada {evento.get('entry'):g} | stop/invalidacao "
        f"{evento.get('stop'):g} | alvos {evento.get('tp1'):g}/"
        f"{evento.get('tp2'):g} | preco do evento "
        f"{evento.get('preco_evento'):g} | gatilho {evento.get('modo')} | "
        f"{evento.get('motivo')} | CVD delta {evento.get('cvd_delta')}"
    )


def interpretar_resposta_local_evento(texto, evento):
    """Le a classificacao curta da local. Direcao contraria, HOLD,
    confianca baixa ou JSON quebrado = candidato morto. A local sugere,
    nunca dispara."""
    try:
        dados = _json.loads(str(texto or "").strip())
    except Exception:
        return {"aprovado": False, "motivo": "resposta local fora do JSON curto"}
    if not isinstance(dados, dict):
        return {"aprovado": False, "motivo": "resposta local nao e objeto"}
    direcao = str(dados.get("direcao") or "").upper()
    try:
        confianca = float(dados.get("confianca") or 0)
    except (TypeError, ValueError):
        confianca = 0.0
    motivo = str(dados.get("motivo") or "")[:120]
    if not dados.get("candidato"):
        return {"aprovado": False, "confianca": confianca,
                "motivo": f"local recusou o candidato: {motivo}"}
    if direcao != evento.get("acao"):
        return {"aprovado": False, "confianca": confianca,
                "motivo": f"local leu {direcao or 'nada'} contra o cenario "
                          f"{evento.get('acao')}; candidato morto"}
    if confianca < LOCAL_EVENTO_CONFIANCA_MINIMA:
        return {"aprovado": False, "confianca": confianca,
                "motivo": f"confianca local {confianca:g} abaixo de "
                          f"{LOCAL_EVENTO_CONFIANCA_MINIMA:g}"}
    return {"aprovado": True, "confianca": confianca,
            "motivo": motivo or "local confirmou o cenario"}


def incertos_que_congelam(posicoes, conta_id=None, ativo=None):
    """Incertos LIVE da conta/ativo que podem congelar entrada nova.

    Replay, extrato importado e registro excluido/substituido sao
    historico: nao podem travar o motor live para sempre. Em 21/12,
    13 incertos de replay somavam aos 34 live e o gate contava 47.
    """
    raiz = str(ativo or "").upper()
    saida = []
    for p in posicoes or []:
        if not isinstance(p, dict):
            continue
        if not (p.get("execucao_incerta") or p.get("desfecho_incerto")):
            continue
        if conta_id is not None and p.get("conta_id") not in (None, conta_id):
            continue
        if str(p.get("ambiente") or "").lower() == "replay":
            continue
        if p.get("origem") == "EXTRATO":
            continue
        if p.get("status") in ("EXCLUIDA", "SUBSTITUIDA"):
            continue
        if raiz and str(p.get("ativo") or "").upper() != raiz:
            continue
        saida.append(p)
    return saida


def reconciliar_cancelamento_confirmado(posicoes, ids, confirmado_zero,
                                        posicao_viva=False, motivo=""):
    """Cancelamento manual confirmado reconcilia SO os IDs dele.

    23/12: Josevan percebeu que toda vez que cancela pelo app o SMC
    fica travado. O clique marcava incerto e o writeback da plataforma
    nunca casava o registro, ja CANCELADA e sem ID explicito.
    Sem confirmacao de zero, ou com posicao viva, nada e limpo:
    incerto sem prova continua congelando, isso e protecao.
    Devolve quantos registros foram reconciliados.
    """
    if not confirmado_zero or posicao_viva:
        return 0
    alvo = {str(i) for i in (ids or []) if i is not None}
    if not alvo:
        return 0
    n = 0
    for p in posicoes or []:
        if not isinstance(p, dict) or str(p.get("id")) not in alvo:
            continue
        if p.get("status") not in ("PENDENTE", "CANCELADA"):
            continue
        if not p.get("enviada_plataforma"):
            continue
        if p.get("origem") not in (None, "ROBO"):
            continue
        p["cancelada_na_corretora"] = True
        p["execucao_incerta"] = False
        p["desfecho_incerto"] = False
        if p.get("pnl_final") is None:
            p["pnl_final"] = 0.0
        p["desfecho_por"] = "plataforma_confirmou_zero"
        p["motivo_desfecho"] = motivo or (
            "plataforma confirmou zero ordem viva e posicao zerada")
        n += 1
    return n


def _idade_incerto_seg(pos, agora):
    for campo in ("ts_incerto", "ts_fechamento"):
        try:
            return float(agora) - float(pos.get(campo))
        except (TypeError, ValueError):
            pass
    # Registro antigo sem ts_incerto: data_fechamento dd/mm/aaaa hh:mm.
    import datetime as _dt
    try:
        quando = _dt.datetime.strptime(
            str(pos.get("data_fechamento") or "").strip(), "%d/%m/%Y %H:%M")
        return float(agora) - quando.timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def incerto_orfao_expirado(pos, agora, posicao_zero=False,
                           barra_ausente=False, idade_minima_seg=0,
                           tentativas_minimas=3):
    """Incerto orfao pode expirar sem congelar o motor para sempre?

    24/12: ordem vencida nao cancelada pelo toggle gerou incerto que
    congelou 119 ciclos. Expirar exige tudo junto: tentativas de
    cancelamento esgotadas, posicao zerada LIDA e barra ausente. Sem
    qualquer um, continua congelando, isso e protecao.

    24/12 11:52, ordem de Josevan: sem espera de idade. A idade minima
    de 30 minutos congelou 15 ciclos de BUY com confluencia depois das
    tentativas ja esgotadas. Esgotou tentativa, posicao zerada lida e
    barra ausente, expira logo, com o limite nomeado de que sem modulo
    de ordens isso nao prova zero na corretora. Posicao aberta ou
    ilegivel e barra viva presente continuam bloqueando, porque quem
    chama so passa posicao_zero e barra_ausente com leitura positiva."""
    if not posicao_zero or not barra_ausente:
        return False
    if int((pos or {}).get("tentativas_reconciliacao") or 0) < tentativas_minimas:
        return False
    if idade_minima_seg and idade_minima_seg > 0:
        idade = _idade_incerto_seg(pos or {}, agora)
        return idade is not None and idade >= idade_minima_seg
    return True


def reconciliar_incerto_expirado(posicoes, ids, posicao_zero=False,
                                 barra_ausente=False, agora=None):
    """Reconcilia SO os IDs expirados, nomeando o limite da leitura."""
    agora = time.time() if agora is None else agora
    alvo = {str(i) for i in (ids or []) if i is not None}
    n = 0
    for p in posicoes or []:
        if not isinstance(p, dict) or str(p.get("id")) not in alvo:
            continue
        if not incerto_orfao_expirado(p, agora, posicao_zero=posicao_zero,
                                      barra_ausente=barra_ausente):
            continue
        if p.get("status") not in ("PENDENTE", "CANCELADA"):
            continue
        if not p.get("enviada_plataforma"):
            continue
        if p.get("origem") not in (None, "ROBO"):
            continue
        p["execucao_incerta"] = False
        p["desfecho_incerto"] = False
        if p.get("pnl_final") is None:
            p["pnl_final"] = 0.0
        p["desfecho_por"] = "incerto_expirado_posicao_zero_barra_ausente"
        p["motivo_desfecho"] = (
            "incerto expirado apos tentativas de cancelamento, posicao "
            "zerada lida e barra ausente, sem modulo de ordens nao e "
            "prova de zero na corretora")
        n += 1
    return n


def sincronizar_incerto(maquina, conta, ativo, posicoes):
    """Maquina de cenario acompanha o diario: sem incerto live que
    congele, o estado em memoria limpa na mesma sessao, sem restart.
    Com incerto live, marca e continua congelando. Devolve a lista."""
    incertos = incertos_que_congelam(posicoes, conta_id=conta, ativo=ativo)
    if incertos:
        maquina.marcar_incerto(
            conta, ativo,
            f"{len(incertos)} registro(s) incerto(s) sem reconciliar")
    else:
        maquina.limpar_incerto(conta, ativo)
    return incertos
