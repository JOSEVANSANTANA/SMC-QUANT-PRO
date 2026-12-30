"""Ordem limitada pelo rodape do SuperDOM (Qtd, Preco, Compra/Venda, Zerar).

Pedido do Josevan em 29/12: no Profit so ordem limitada, sem ordem a
mercado. Os botoes sao localizados pela cor a cada captura, porque o
rodape muda de lugar com o tamanho da janela. Nada aqui clica sem antes
conferir conta, posicao e ordens abertas.
"""
import re
import time

import profit_boleta as pb

LARANJA = lambda r, g, b: r >= 225 and 140 <= g <= 210 and b <= 60
VERMELHO = lambda r, g, b: r >= 180 and g <= 80 and b <= 80
# deslocamentos medidos na tela real de 29/12 (1920x1032)
DY_QTD, DY_PRECO, DY_ESTRATEGIA = 47, 73, 99


def _caixas(imagem, cor, x_min, largura=(48, 74), altura=(8, 23)):
    """Retangulos preenchidos de uma cor, do tamanho dos botoes do DOM."""
    larg, px = imagem.largura, imagem.pixels
    alvo = set()
    for y in range(imagem.altura):
        base = y * larg * 3
        for x in range(x_min, larg):
            i = base + x * 3
            if cor(px[i], px[i + 1], px[i + 2]):
                alvo.add((x, y))
    caixas = []
    while alvo:
        pilha = [alvo.pop()]
        xs, ys = [], []
        while pilha:
            x, y = pilha.pop()
            xs.append(x)
            ys.append(y)
            for viz in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if viz in alvo:
                    alvo.remove(viz)
                    pilha.append(viz)
        w, h = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        if largura[0] <= w <= largura[1] and altura[0] <= h <= altura[1]:
            caixas.append((min(xs), min(ys), w, h))
    return caixas


def localizar_dom(imagem):
    """Pontos do rodape do SuperDOM. Exige exatamente um conjunto."""
    x_min = int(imagem.largura * 0.82)
    laranjas = _caixas(imagem, LARANJA, x_min)
    vermelhos = _caixas(imagem, VERMELHO, x_min)
    achados = []
    for compra in laranjas:
        for zerar in vermelhos:
            if abs(zerar[1] - compra[1]) <= 3 and 100 <= zerar[0] - compra[0] <= 170:
                achados.append((compra, zerar))
    if len(achados) != 1:
        raise pb.BoletaBloqueada(
            ["rodape do SuperDOM nao localizado (%d): deixe o SuperDOM "
             "inteiro visivel" % len(achados)])
    compra, zerar = achados[0]
    # a escada pode cobrir o topo dos botoes (29/12): a borda de baixo e
    # que nao muda; o clique vai no meio do que esta visivel
    cx, cy = compra[0] + compra[2] // 2, compra[1] + compra[3] - 9
    visivel = compra[1] + compra[3] // 2
    zx = zerar[0] + zerar[2] // 2
    meio = (cx + zx) // 2
    return {"compra": (cx, visivel), "venda": (zx, cy + 22),
            "zerar": (zx, visivel),
            "qtd": (meio, cy + DY_QTD), "preco": (meio, cy + DY_PRECO),
            # Qtd e Preco num recorte so: a caixinha sozinha o OCR nao le
            "rect_campos": (cx - 28, cy + DY_QTD - 11, zx + 8, cy + DY_QTD + 37),
            "rect_estrategia": (cx - 28, cy + DY_ESTRATEGIA - 12, zx + 30,
                                cy + DY_ESTRATEGIA + 12),
            "rect_conta": (cx - 28, 138, zx + 40, 164)}


def so_digitos(texto):
    return re.sub(r"\D", "", str(texto or ""))


def ler_campos(texto):
    """'Qtd 1 / Preco 169.445' -> ('1', '169445'); '' no que nao leu."""
    t = str(texto or "").lower()
    q = re.search(r"qtd\D{0,3}(\d+)", t)
    p = re.search(r"pre\S*\s*([\d.]+)", t)
    return (q.group(1) if q else "", so_digitos(p.group(1)) if p else "")


class LeitorDom:
    """OCR local dos campos do rodape e da conta do SuperDOM."""

    def __init__(self, ocr=None):
        self._ocr = ocr

    def texto(self, imagem, rect, zoom=3):
        recorte = imagem.recorte(*rect).ampliar(zoom)
        if self._ocr:
            return self._ocr(recorte)
        import plataforma
        return pb.LeitorOCRPlataforma()._ocr(plataforma, recorte)


def motivos_para_nao_enviar(texto_conta, boleta, conta_esperada, estrategia,
                            texto_estrategia):
    """Vazio = pode enviar. FUNCAO PURA.

    A ordem sai pela conta do SUPERDOM; a posicao e as ordens sao lidas na
    boleta. As duas precisam ser a conta esperada.
    """
    motivos = []
    if conta_esperada not in so_digitos(texto_conta):
        motivos.append("SuperDOM nao esta na conta %s (li '%s')"
                       % (conta_esperada, str(texto_conta).strip()[:40]))
    if conta_esperada not in so_digitos(boleta.conta_rotulo):
        motivos.append("boleta nao esta na conta %s" % conta_esperada)
    if boleta.posicao_qtd != 0:
        motivos.append("posicao nao esta zerada ou e ilegivel")
    abertas = [o for o in (boleta.ordens or [])
               if o.get("status") in ("trabalhando", "parcial")]
    if abertas:
        motivos.append("ja existe ordem aberta")
    # Josevan 29/12: a linha nao precisa estar visivel; ele mantem a
    # estrategia selecionada. So barra quando se le que nao ha nenhuma.
    if "nenhuma" in str(texto_estrategia or "").lower():
        motivos.append("SuperDOM sem estrategia selecionada: a ordem entraria "
                       "sem stop; selecione '%s'" % estrategia)
    return motivos


def ordens_abertas(boleta):
    return [o for o in (boleta.ordens or [])
            if o.get("status") in ("trabalhando", "parcial")]


def pode_zerar(boleta, conta_esperada, texto_conta):
    """Zerar fecha posicao e apaga tudo: so com posicao zerada e uma unica
    ordem aberta, na conta esperada. FUNCAO PURA."""
    return (conta_esperada in so_digitos(texto_conta)
            and conta_esperada in so_digitos(boleta.conta_rotulo)
            and boleta.posicao_qtd == 0
            and len(ordens_abertas(boleta)) == 1)


def ponto_cancelar(botoes):
    """"Cancel Ord." da boleta: coluna do V Mercado, linha do Zerar. O Zerar
    nao cancela ordem pendente com a posicao zerada (provado em 29/12)."""
    vx, _vy, vw, _vh = botoes["botao_venda"]
    _cx, cy, _cw, ch = botoes["botao_compra"]
    return (vx + vw // 2, cy + ch // 2 + 109)


def preco_permite_limitada(lado, ultimo, entrada, stop):
    """Limitada no preco da zona, sem virar ordem a mercado. FUNCAO PURA."""
    try:
        ultimo, entrada, stop = float(ultimo), float(entrada), float(stop)
    except (TypeError, ValueError):
        return False, "sem preco lido para conferir a entrada"
    compra = str(lado).upper() in ("BUY", "COMPRA")
    if ultimo <= 0:
        return False, "sem preco lido para conferir a entrada"
    if (ultimo <= stop) if compra else (ultimo >= stop):
        return False, "preco %g ja passou do stop %g" % (ultimo, stop)
    if (entrada > ultimo) if compra else (entrada < ultimo):
        return False, ("limitada a %g executaria na hora (preco %g): seria "
                       "ordem a mercado" % (entrada, ultimo))
    return True, None


class ExecutorDom:
    """Um envio limitado pelo SuperDOM e o cancelamento dele pela boleta."""

    def __init__(self, capturador, leitor_boleta, conta, estrategia,
                 leitor_dom=None, clicador=None, espera=time.sleep):
        self.capturador = capturador
        self.leitor_boleta = leitor_boleta
        self.leitor_dom = leitor_dom or LeitorDom()
        self.clicador = clicador or pb.ClicadorWin32()
        self.conta = str(conta)
        self.estrategia = str(estrategia)
        self.espera = espera

    def _boleta(self):
        img = self.capturador()
        achado = pb.localizar_boleta(img)
        leitura = self.leitor_boleta(img.recorte(*achado["painel"]))
        return img, achado["botoes"], leitura

    def _tudo(self):
        img, botoes, leitura = self._boleta()
        pontos = localizar_dom(img)
        conta = self.leitor_dom.texto(img, pontos["rect_conta"])
        estrategia = self.leitor_dom.texto(img, pontos["rect_estrategia"])
        campos = ler_campos(self.leitor_dom.texto(img, pontos["rect_campos"]))
        motivos = motivos_para_nao_enviar(
            conta, leitura, self.conta, self.estrategia, estrategia)
        return pontos, leitura, campos, motivos

    def situacao(self):
        """So leitura, sem foco: o que a boleta mostra agora."""
        # minimizado o Windows nao desenha e o vigia ficava cego (29/12)
        restaurar = getattr(self.capturador, "restaurar_sem_foco", None)
        if restaurar:
            restaurar()
        _img, _botoes, leitura = self._boleta()
        return {"conta_ok": self.conta in so_digitos(leitura.conta_rotulo),
                "posicao": leitura.posicao_qtd,
                "abertas": len(ordens_abertas(leitura))}

    def enviar(self, lado, preco, quantidade):
        preco = str(int(round(float(preco) / 5.0) * 5))
        quantidade = str(int(quantidade))
        compra = str(lado).upper() in ("BUY", "COMPRA")
        anterior = self.capturador.trazer_para_frente()
        try:
            pontos, _leitura, _campos, motivos = self._tudo()
            if motivos:
                raise pb.BoletaBloqueada(motivos)
            self.clicador.escrever(*pontos["qtd"], quantidade)
            self.clicador.escrever(*pontos["preco"], preco)
            self.espera(0.8)
            pontos, _leitura, campos, motivos = self._tudo()
            if motivos or campos != (quantidade, preco):
                raise pb.BoletaBloqueada(motivos or [
                    "campos nao conferem: li %s, queria %s x %s"
                    % (campos, quantidade, preco)])
            self.clicador.clicar(*pontos["compra" if compra else "venda"])
            self.espera(2.0)
            try:
                situacao = self.situacao()
            except Exception:      # ja cliquei: resultado desconhecido
                situacao = {"posicao": None, "abertas": 0}
            if situacao["posicao"] not in (0, None):
                status = "executada"
            elif situacao["abertas"] >= 1:
                status = "trabalhando"
            else:
                status = "desconhecido"
            return {"status": status, "rota": "dom", "preco": float(preco),
                    "quantidade": int(quantidade)}
        finally:
            self.capturador.devolver(anterior)

    def cancelar(self):
        """True se a ordem saiu da lista. So com posicao zerada, conta certa e
        uma unica ordem aberta: o botao apaga tambem ordens manuais."""
        anterior = self.capturador.trazer_para_frente()
        try:
            _img, botoes, leitura = self._boleta()
            if not (self.conta in so_digitos(leitura.conta_rotulo)
                    and leitura.posicao_qtd == 0
                    and len(ordens_abertas(leitura)) == 1):
                return False
            self.clicador.clicar(*ponto_cancelar(botoes))
            self.espera(3.0)
            return self.situacao()["abertas"] == 0
        finally:
            self.capturador.devolver(anterior)

