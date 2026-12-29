"""Ordem limitada pelo rodape do SuperDOM (Qtd, Preco, Compra/Venda, Zerar).

Pedido do Josevan em 29/12: no Profit so ordem limitada, sem ordem a
mercado. Os botoes sao localizados pela cor a cada captura, porque o
rodape muda de lugar com o tamanho da janela. Nada aqui clica sem antes
conferir conta, posicao e ordens abertas.
"""
import re

import profit_boleta as pb

LARANJA = lambda r, g, b: r >= 225 and 140 <= g <= 210 and b <= 60
VERMELHO = lambda r, g, b: r >= 180 and g <= 80 and b <= 80
# deslocamentos medidos na tela real de 29/12 (1920x1032)
DY_QTD, DY_PRECO, DY_ESTRATEGIA = 47, 73, 99


def _caixas(imagem, cor, x_min, largura=(48, 74), altura=(13, 23)):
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
    cx, cy = compra[0] + compra[2] // 2, compra[1] + compra[3] // 2
    zx = zerar[0] + zerar[2] // 2
    meio = (cx + zx) // 2
    return {"compra": (cx, cy), "venda": (zx, cy + 22), "zerar": (zx, cy),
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
    if estrategia.lower() not in str(texto_estrategia or "").lower():
        motivos.append("estrategia '%s' nao aparece no SuperDOM: sem stop e "
                       "alvo confirmados, nao envio" % estrategia)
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
