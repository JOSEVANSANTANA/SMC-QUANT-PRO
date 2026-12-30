"""Boleta ProfitPRO por coordenada com conferência por imagem.

Rota escolhida por Josevan em 28/12/2026. A boleta do ProfitPRO não expõe
acessibilidade (zero controles UIA): é desenho em painel. Por isso esta rota
é coordenada RELATIVA ancorada em imagem, com conferência antes e depois do
clique, e nasce fail-closed:

- a conta é a que Josevan selecionar e calibrar, Simulador ou XP real;
  calibração separada por conta e rótulo com IGUALDADE EXATA ao calibrado:
  conta divergente, desconhecida ou truncada bloqueia, nunca se chuta.
  Isso é conferência de identidade, não trava de conta;
- OCR só do painel da boleta ancorado, nunca da tela inteira: o SuperDOM à
  direita é zona de exclusão e nenhum ponto de clique pode cair nela;
- cor não é semântica: status/conta vêm de TEXTO, conferidos com geometria
  (âncoras) e cor média apenas como reforço, nunca sozinha;
- captura fresca (<500 ms) reconferida imediatamente antes do clique,
  Profit em primeiro plano, snapshot prévio da grade e idempotência
  persistidos ANTES do clique, UM clique por intenção, sem retry;
- Zerar/Inverter/Cancel/presets de quantidade/SuperDOM são proibidos na v1:
  o executor recusa essas ações e, no bracket, perna oposta trabalhando gera
  pausa e alerta, nunca clique em Cancel;
- pós-clique em série de capturas casa a ordem nova por ativo+lado+qtd e
  Criação >= clique (ou linha ausente no snapshot prévio): linha antiga da
  grade não filtrada (ex. Cancelada CSMG3 qtd 100) nunca classifica o envio;
- resultado desconhecido pausa entradas, alerta Josevan e nunca reenvia.

Referência medida nas capturas profit-leituras (1920x1032): painel aprox.
x1138-1632, y660-925; C Mercado centro ~(1186,731); V Mercado ~(1362,731);
quantidade entre os dois; conta x1148-1370, y700-720 (truncada na captura
com conta real); estratégia x1405-1610. A boleta só aparece na captura das
12:38; ausente nas de 12:28/12:34, âncora ausente bloqueia. A de 12:38, com
conta XP real, só confere se aquela conta for a calibrada.

OCR: o projeto já tem motor local (plataforma.ler_texto_da_imagem:
Windows.Media.Ocr no Windows, Vision no Mac, Tesseract se houver). Este
módulo usa esse leitor sobre o RECORTE da boleta; sem OCR legível, bloqueia.
O rótulo exato da conta selecionada vem da calibração daquela conta:
desconhecido bloqueia, não se inventa leitura.

Clique, captura e leitura são injetáveis. Testes usam fakes: nenhum clique
real, nenhuma ordem.
"""
from __future__ import annotations

import json
import os
import re
import struct
import tempfile
import time
import unicodedata
import uuid
import zlib
from dataclasses import dataclass, field

# Referência 1920x1032 (captura 12:38). Só geometria de partida para
# calibrar; sem âncoras assinadas da conta selecionada, bloqueia.
REFERENCIA_1920X1032 = {
    "janela": (1920, 1032),
    "painel": (1138, 630, 1632, 925),          # x0, y0, x1, y1 aprox.
    "centros": {"compra_mercado": (1157, 690), "venda_mercado": (1355, 690),
                "campo_quantidade": (1245, 690)},
    "conta_rect": (1148, 655, 1370, 678),
    "estrategia_rect": (1405, 655, 1610, 678),
}

ACOES_PROIBIDAS_V1 = {"zerar", "inverter", "cancel", "cancelar",
                      "cancel_ord", "preset", "presets", "superdom"}
STATUS_CONHECIDOS = {"executada", "trabalhando", "cancelada", "rejeitada",
                     "parcial", "expirada"}
STATUS_TERMINAIS = {"executada", "cancelada", "rejeitada", "expirada"}
IDADE_MAX_CAPTURA_SEG = 0.5
TOLERANCIA_OFFSET_PX = 3        # escala 1.0; desvio maior = recalibrar
TOLERANCIA_TAMANHO_PX = 3       # DPI/escala diferente bloqueia


class BoletaBloqueada(RuntimeError):
    """Bloqueio fail-closed: nada foi clicado. `motivos` diz exatamente por quê."""

    def __init__(self, motivos):
        self.motivos = list(motivos)
        super().__init__("Boleta Profit bloqueada: " + "; ".join(self.motivos))


def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip().lower()


# --------------------------------------------------------------------------
# Imagem mínima (stdlib): RGB cru, PNG lê/escreve sem Pillow.
# --------------------------------------------------------------------------
@dataclass
class Imagem:
    largura: int
    altura: int
    pixels: bytes                       # RGB, linha a linha
    capturada_em: float | None = None   # relógio do capturador
    foreground_profit: bool | None = None

    def pixel(self, x, y):
        x = min(max(int(x), 0), self.largura - 1)
        y = min(max(int(y), 0), self.altura - 1)
        i = (y * self.largura + x) * 3
        return tuple(self.pixels[i:i + 3])

    def recorte(self, x0, y0, x1, y1):
        x0, y0 = max(0, int(x0)), max(0, int(y0))
        x1, y1 = min(self.largura, int(x1)), min(self.altura, int(y1))
        if x1 <= x0 or y1 <= y0:
            raise ValueError("recorte vazio")
        linhas = []
        for y in range(y0, y1):
            i = (y * self.largura + x0) * 3
            linhas.append(self.pixels[i:i + (x1 - x0) * 3])
        return Imagem(x1 - x0, y1 - y0, b"".join(linhas),
                      self.capturada_em, self.foreground_profit)

    def ampliar(self, fator):
        """Amplia com interpolação bilinear (stdlib, sem Pillow).

        O OCR do Windows ignora dígito isolado no tamanho original da
        boleta; a linha C/V Mercado ampliada 4x lê a quantidade, provado
        na tela real em 28/12/2026. Vizinho mais próximo não leu.
        """
        fator = int(fator)
        if fator <= 1:
            return self
        try:
            from PIL import Image as PILImage
            pil = PILImage.frombytes(
                "RGB", (self.largura, self.altura), self.pixels)
            pil = pil.resize((self.largura * fator, self.altura * fator),
                             PILImage.LANCZOS)
            return Imagem(pil.width, pil.height, pil.tobytes(),
                          self.capturada_em, self.foreground_profit)
        except Exception:
            pass
        larg, alt = self.largura * fator, self.altura * fator
        saida = bytearray(larg * alt * 3)
        for y in range(alt):
            fy = min(max((y + 0.5) / fator - 0.5, 0.0), self.altura - 1)
            y0 = int(fy)
            y1 = min(y0 + 1, self.altura - 1)
            ty = fy - y0
            for x in range(larg):
                fx = min(max((x + 0.5) / fator - 0.5, 0.0),
                         self.largura - 1)
                x0 = int(fx)
                x1 = min(x0 + 1, self.largura - 1)
                tx = fx - x0
                i = (y * larg + x) * 3
                for c in range(3):
                    p00 = self.pixels[(y0 * self.largura + x0) * 3 + c]
                    p10 = self.pixels[(y0 * self.largura + x1) * 3 + c]
                    p01 = self.pixels[(y1 * self.largura + x0) * 3 + c]
                    p11 = self.pixels[(y1 * self.largura + x1) * 3 + c]
                    saida[i + c] = int(round(
                        p00 * (1 - tx) * (1 - ty) + p10 * tx * (1 - ty)
                        + p01 * (1 - tx) * ty + p11 * tx * ty))
        return Imagem(larg, alt, bytes(saida), self.capturada_em,
                      self.foreground_profit)

    def para_png(self):
        def chunk(tipo, dados):
            c = struct.pack(">I", len(dados)) + tipo + dados
            return c + struct.pack(">I", zlib.crc32(tipo + dados) & 0xFFFFFFFF)
        bruto = b"".join(
            b"\x00" + self.pixels[y * self.largura * 3:(y + 1) * self.largura * 3]
            for y in range(self.altura))
        ihdr = struct.pack(">IIBBBBB", self.largura, self.altura, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                + chunk(b"IDAT", zlib.compress(bruto)) + chunk(b"IEND", b""))


def ler_png(dados):
    """PNG 8 bits não entrelaçado (cinza/RGB/RGBA/paleta) -> Imagem RGB."""
    if dados[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("não é PNG")
    pos, idat, paleta = 8, b"", None
    larg = alt = tipo_cor = None
    while pos < len(dados):
        tam = struct.unpack(">I", dados[pos:pos + 4])[0]
        tipo = dados[pos + 4:pos + 8]
        corpo = dados[pos + 8:pos + 8 + tam]
        pos += 12 + tam
        if tipo == b"IHDR":
            larg, alt, prof, tipo_cor, _, _, entrelace = struct.unpack(
                ">IIBBBBB", corpo)
            if prof != 8 or entrelace:
                raise ValueError(f"PNG não suportado: profundidade {prof}, "
                                 f"entrelace {entrelace}")
        elif tipo == b"PLTE":
            paleta = corpo
        elif tipo == b"IDAT":
            idat += corpo
        elif tipo == b"IEND":
            break
    canais = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[tipo_cor]
    bruto = zlib.decompress(idat)
    passo = larg * canais
    saida = bytearray()
    anterior = bytearray(passo)
    p = 0
    for _y in range(alt):
        filtro = bruto[p]; p += 1
        linha = bytearray(bruto[p:p + passo]); p += passo
        for i in range(passo):
            esq = linha[i - canais] if i >= canais else 0
            cima = anterior[i]
            diag = anterior[i - canais] if i >= canais else 0
            if filtro == 1:
                linha[i] = (linha[i] + esq) & 0xFF
            elif filtro == 2:
                linha[i] = (linha[i] + cima) & 0xFF
            elif filtro == 3:
                linha[i] = (linha[i] + (esq + cima) // 2) & 0xFF
            elif filtro == 4:
                pa, pb, pc = abs(cima - diag), abs(esq - diag), \
                    abs(esq + cima - 2 * diag)
                pred = esq if (pa <= pb and pa <= pc) else \
                    (cima if pb <= pc else diag)
                linha[i] = (linha[i] + pred) & 0xFF
            elif filtro != 0:
                raise ValueError(f"filtro PNG {filtro} desconhecido")
        anterior = linha
        if tipo_cor == 2:
            saida += linha
        elif tipo_cor == 6:
            for i in range(0, passo, 4):
                saida += linha[i:i + 3]
        elif tipo_cor == 0:
            for v in linha:
                saida += bytes((v, v, v))
        elif tipo_cor == 4:
            for i in range(0, passo, 2):
                saida += bytes((linha[i],) * 3)
        elif tipo_cor == 3:
            for idx in linha:
                saida += paleta[idx * 3:idx * 3 + 3]
    return Imagem(larg, alt, bytes(saida))


def imagem_sintetica(largura, altura, fundo=(240, 240, 240), retangulos=()):
    """Imagem de teste: fundo + retângulos (x0,y0,x1,y1,cor)."""
    px = bytearray(bytes(fundo) * largura * altura)
    for x0, y0, x1, y1, cor in retangulos:
        for y in range(max(0, y0), min(altura, y1)):
            for x in range(max(0, x0), min(largura, x1)):
                i = (y * largura + x) * 3
                px[i:i + 3] = bytes(cor)
    return Imagem(largura, altura, bytes(px))


# --------------------------------------------------------------------------
# Calibração: coordenadas relativas ao painel, âncoras assinadas.
# --------------------------------------------------------------------------
def _assinatura(imagem, x0, y0, x1, y1):
    """Hash perceptual 16x16 (luminância amostrada) + cor média.

    Amostragem determinística (até 3x3 pontos por célula): calibrar e
    conferir usam a mesma grade, comparável sem varrer cada pixel em cada
    offset. Grade fina o bastante para enxergar desvio de poucos pixels.
    """
    if x1 <= x0 or y1 <= y0:
        raise ValueError("âncora vazia")
    px, larg, alt = imagem.pixels, imagem.largura, imagem.altura
    celulas = []
    sr = sg = sb = n = 0
    for gy in range(16):
        cy0 = y0 + (y1 - y0) * gy // 16
        cy1 = max(cy0 + 1, y0 + (y1 - y0) * (gy + 1) // 16)
        passo_y = max(1, (cy1 - cy0) // 3)
        for gx in range(16):
            cx0 = x0 + (x1 - x0) * gx // 16
            cx1 = max(cx0 + 1, x0 + (x1 - x0) * (gx + 1) // 16)
            passo_x = max(1, (cx1 - cx0) // 3)
            tot = cnt = 0
            for y in range(cy0, min(cy1, alt), passo_y):
                base = y * larg * 3
                for x in range(cx0, min(cx1, larg), passo_x):
                    i = base + x * 3
                    r, g, b = px[i], px[i + 1], px[i + 2]
                    tot += (r * 299 + g * 587 + b * 114) // 1000
                    sr += r; sg += g; sb += b
                    cnt += 1; n += 1
            celulas.append(tot // max(cnt, 1))
    media = sum(celulas) / len(celulas)
    bits = 0
    for v in celulas:
        bits = (bits << 1) | (1 if v >= media else 0)
    cor = [round(sr / max(n, 1)), round(sg / max(n, 1)),
           round(sb / max(n, 1))]
    return f"{bits:064x}", cor


def _hamming(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count("1")


@dataclass
class CalibracaoBoleta:
    janela_largura: int
    janela_altura: int
    painel_rel: tuple                 # (x,y,w,h) frações da janela
    pontos_rel: dict                  # nome -> (rx,ry) frações do painel
    ancoras: list                     # {nome, rect_rel, hash, cor_media, tolerancia}
    rotulo_conta_exato: str = ""      # igualdade exata; vazio = não calibrado
    ambiente: str = ""                # "simulador" | "real"
    rotulo_simulador_exato: str = ""  # compatibilidade com calibração antiga
    estrategia_esperada: str = ""
    zona_exclusao_rel: tuple | None = None   # SuperDOM, frações da janela
    tolerancia_offset_px: int = TOLERANCIA_OFFSET_PX
    tolerancia_tamanho_px: int = TOLERANCIA_TAMANHO_PX
    tolerancia_cor: int = 24
    escala: float = 1.0
    criada_em: str = ""
    origem: str = ""

    def __post_init__(self):
        self.rotulo_conta_exato = str(
            self.rotulo_conta_exato or self.rotulo_simulador_exato or ""
        ).strip()
        ambiente = str(self.ambiente or "").strip().lower()
        if ambiente not in ("simulador", "real"):
            ambiente = classificar_conta(self.rotulo_conta_exato)
            if ambiente == "ilegivel":
                ambiente = "simulador" if self.rotulo_simulador_exato else ""
        self.ambiente = ambiente
        self.rotulo_simulador_exato = (
            self.rotulo_conta_exato if self.ambiente == "simulador" else "")

    def painel_px(self, largura=None, altura=None):
        larg = largura or self.janela_largura
        alt = altura or self.janela_altura
        x, y, w, h = self.painel_rel
        return (round(x * larg), round(y * alt),
                round((x + w) * larg), round((y + h) * alt))

    def ponto_px(self, nome, offset=(0, 0), largura=None, altura=None):
        if nome not in self.pontos_rel:
            raise BoletaBloqueada([f"ponto '{nome}' não calibrado"])
        x0, y0, x1, y1 = self.painel_px(largura, altura)
        rx, ry = self.pontos_rel[nome]
        return (round(x0 + rx * (x1 - x0)) + offset[0],
                round(y0 + ry * (y1 - y0)) + offset[1])

    def para_dict(self):
        return {"janela": [self.janela_largura, self.janela_altura],
                "painel_rel": list(self.painel_rel),
                "pontos_rel": {k: list(v) for k, v in self.pontos_rel.items()},
                "ancoras": self.ancoras,
                "rotulo_conta_exato": self.rotulo_conta_exato,
                "ambiente": self.ambiente,
                "rotulo_simulador_exato": self.rotulo_simulador_exato,
                "estrategia_esperada": self.estrategia_esperada,
                "zona_exclusao_rel": (list(self.zona_exclusao_rel)
                                      if self.zona_exclusao_rel else None),
                "tolerancia_offset_px": self.tolerancia_offset_px,
                "tolerancia_tamanho_px": self.tolerancia_tamanho_px,
                "tolerancia_cor": self.tolerancia_cor,
                "escala": self.escala, "criada_em": self.criada_em,
                "origem": self.origem}

    @classmethod
    def de_dict(cls, d):
        return cls(janela_largura=int(d["janela"][0]),
                   janela_altura=int(d["janela"][1]),
                   painel_rel=tuple(d["painel_rel"]),
                   pontos_rel={k: tuple(v)
                               for k, v in d["pontos_rel"].items()},
                   ancoras=list(d["ancoras"]),
                   rotulo_conta_exato=d.get(
                       "rotulo_conta_exato",
                       d.get("rotulo_simulador_exato", "")),
                   ambiente=d.get("ambiente", ""),
                   rotulo_simulador_exato=d.get("rotulo_simulador_exato", ""),
                   estrategia_esperada=d.get("estrategia_esperada", ""),
                   zona_exclusao_rel=(tuple(d["zona_exclusao_rel"])
                                      if d.get("zona_exclusao_rel") else None),
                   tolerancia_offset_px=int(d.get(
                       "tolerancia_offset_px", TOLERANCIA_OFFSET_PX)),
                   tolerancia_tamanho_px=int(d.get(
                       "tolerancia_tamanho_px", TOLERANCIA_TAMANHO_PX)),
                   tolerancia_cor=int(d.get("tolerancia_cor", 24)),
                   escala=float(d.get("escala", 1.0)),
                   criada_em=d.get("criada_em", ""),
                   origem=d.get("origem", ""))

    def salvar(self, caminho):
        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(self.para_dict(), f, ensure_ascii=False, indent=1)

    @classmethod
    def carregar(cls, caminho):
        with open(caminho, encoding="utf-8") as f:
            return cls.de_dict(json.load(f))


def calibrar(imagem, painel_px, pontos_rel, ancoras_rect_rel,
             rotulo_conta_exato=None, estrategia_esperada="",
             zona_exclusao_px=None, tolerancia_ancora=24, origem="",
             ambiente=None, rotulo_simulador_exato=None):
    """Assina âncoras da conta selecionada, simulador ou real.

    Calibração separada por conta; trocar de conta exige a calibração
    daquela conta. Coordenadas relativas.

    painel_px=(x0,y0,x1,y1) na janela; pontos_rel nome->(rx,ry) no painel;
    ancoras_rect_rel nome->(rx,ry,rw,rh) no painel. Ponto dentro da zona de
    exclusão (SuperDOM) invalida a calibração na hora.
    """
    larg, alt = imagem.largura, imagem.altura
    x0, y0, x1, y1 = painel_px
    rotulo = str(rotulo_conta_exato or rotulo_simulador_exato or "").strip()
    if not rotulo:
        raise BoletaBloqueada(
            ["rótulo exato da conta desconhecido: calibrar lendo o "
             "rótulo na boleta da conta selecionada, sem chutar"])
    ambiente = str(ambiente or "").strip().lower()
    classificado = classificar_conta(rotulo)
    if ambiente not in ("simulador", "real"):
        ambiente = classificado
    if ambiente not in ("simulador", "real"):
        raise BoletaBloqueada(
            ["ambiente da conta não identificado pelo rótulo: informar "
             "simulador ou real na calibração, sem chutar"])
    if classificado in ("simulador", "real") and classificado != ambiente:
        raise BoletaBloqueada(
            [f"rótulo '{rotulo[:40]}' é de conta {classificado}, mas a "
             f"calibração foi pedida como {ambiente}"])
    calib = CalibracaoBoleta(
        janela_largura=larg, janela_altura=alt,
        painel_rel=(x0 / larg, y0 / alt, (x1 - x0) / larg, (y1 - y0) / alt),
        pontos_rel=dict(pontos_rel), ancoras=[],
        rotulo_conta_exato=rotulo, ambiente=ambiente,
        estrategia_esperada=str(estrategia_esperada or "").strip(),
        zona_exclusao_rel=((zona_exclusao_px[0] / larg,
                            zona_exclusao_px[1] / alt,
                            (zona_exclusao_px[2] - zona_exclusao_px[0]) / larg,
                            (zona_exclusao_px[3] - zona_exclusao_px[1]) / alt)
                           if zona_exclusao_px else None),
        criada_em=time.strftime("%Y-%m-%d %H:%M:%S"), origem=origem)
    motivos = _validar_geometria(calib)
    if motivos:
        raise BoletaBloqueada(motivos)
    for nome, (rx, ry, rw, rh) in ancoras_rect_rel.items():
        ax0 = round(x0 + rx * (x1 - x0)); ay0 = round(y0 + ry * (y1 - y0))
        ax1 = round(x0 + (rx + rw) * (x1 - x0))
        ay1 = round(y0 + (ry + rh) * (y1 - y0))
        assinatura, cor = _assinatura(imagem, ax0, ay0, ax1, ay1)
        calib.ancoras.append({"nome": nome, "rect_rel": [rx, ry, rw, rh],
                              "hash": assinatura, "cor_media": cor,
                              "tolerancia": int(tolerancia_ancora)})
    if not calib.ancoras:
        raise BoletaBloqueada(["calibração sem âncora visual não vale"])
    return calib


def _validar_geometria(calib):
    motivos = []
    if calib.escala != 1.0:
        motivos.append(f"escala {calib.escala} != 1.0: recalibrar")
    for nome in calib.pontos_rel:
        if _norm(nome).replace(" ", "_") in ACOES_PROIBIDAS_V1:
            motivos.append(f"ponto '{nome}' é ação proibida na v1")
    if calib.zona_exclusao_rel:
        zx, zy, zw, zh = calib.zona_exclusao_rel
        for nome in calib.pontos_rel:
            px, py = calib.ponto_px(nome)
            rx, ry = px / calib.janela_largura, py / calib.janela_altura
            if zx <= rx <= zx + zw and zy <= ry <= zy + zh:
                motivos.append(
                    f"ponto '{nome}' cai na zona de exclusão (SuperDOM)")
    return motivos


def verificar_calibracao(imagem, calib):
    """(ok, motivos, offset). Âncora ausente/deslocada/ocluída bloqueia."""
    motivos = _validar_geometria(calib)
    if not calib.ancoras:
        motivos.append("calibração sem âncoras assinadas (referência de "
                       "geometria não basta): calibrar a conta selecionada")
    if not str(calib.rotulo_conta_exato or "").strip():
        motivos.append("rótulo exato da conta não calibrado")
    if calib.ambiente not in ("simulador", "real"):
        motivos.append("ambiente da calibração não identificado "
                       "(simulador ou real)")
    if (abs(imagem.largura - calib.janela_largura)
            > calib.tolerancia_tamanho_px
            or abs(imagem.altura - calib.janela_altura)
            > calib.tolerancia_tamanho_px):
        motivos.append(
            f"janela {imagem.largura}x{imagem.altura} != calibrada "
            f"{calib.janela_largura}x{calib.janela_altura}: escala/DPI "
            "mudou, recalibrar")
        return False, motivos, (0, 0)
    x0, y0, x1, y1 = calib.painel_px(imagem.largura, imagem.altura)
    offsets = []
    busca = calib.tolerancia_offset_px + 6   # enxerga o desvio para nomear
    for ancora in calib.ancoras:
        rx, ry, rw, rh = ancora["rect_rel"]
        ax0 = round(x0 + rx * (x1 - x0)); ay0 = round(y0 + ry * (y1 - y0))
        ax1 = round(x0 + (rx + rw) * (x1 - x0))
        ay1 = round(y0 + (ry + rh) * (y1 - y0))
        melhor = None
        candidatos = [(dx, dy)
                      for dy in range(-busca, busca + 1, 3)
                      for dx in range(-busca, busca + 1, 3)]
        for dx, dy in candidatos:
            assinatura, cor = _assinatura(
                imagem, ax0 + dx, ay0 + dy, ax1 + dx, ay1 + dy)
            dist = _hamming(assinatura, ancora["hash"])
            # Empate (textura periódica): vence o offset mais perto do
            # calibrado, nunca um alias distante.
            if melhor is None or (dist, abs(dx) + abs(dy)) < \
                    (melhor[0], abs(melhor[1]) + abs(melhor[2])):
                melhor = (dist, dx, dy, cor)
        _d, bx, by, _c = melhor
        for dy in range(by - 2, by + 3):
            for dx in range(bx - 2, bx + 3):
                if (dx, dy) in candidatos:
                    continue
                assinatura, cor = _assinatura(
                    imagem, ax0 + dx, ay0 + dy, ax1 + dx, ay1 + dy)
                dist = _hamming(assinatura, ancora["hash"])
                if (dist, abs(dx) + abs(dy)) < \
                        (melhor[0], abs(melhor[1]) + abs(melhor[2])):
                    melhor = (dist, dx, dy, cor)
        dist, dx, dy, cor = melhor
        if dist > int(ancora.get("tolerancia", 24)):
            motivos.append(
                f"âncora '{ancora['nome']}' ausente/ocluída/divergente "
                f"(distância {dist} > {ancora.get('tolerancia', 6)}): "
                "boleta não conferida, sem clique")
            continue
        if abs(dx) > calib.tolerancia_offset_px \
                or abs(dy) > calib.tolerancia_offset_px:
            motivos.append(
                f"âncora '{ancora['nome']}' deslocada ({dx:+d},{dy:+d})px "
                f"além de ±{calib.tolerancia_offset_px}px: recalibrar")
            continue
        if any(abs(cor[i] - ancora["cor_media"][i])
               > calib.tolerancia_cor for i in range(3)):
            motivos.append(
                f"âncora '{ancora['nome']}' com cor divergente "
                f"({cor} != {ancora['cor_media']}): tema/estado mudou")
            continue
        offsets.append((dx, dy))
    offset = (0, 0)
    if offsets:
        xs = sorted(o[0] for o in offsets); ys = sorted(o[1] for o in offsets)
        offset = (xs[len(xs) // 2], ys[len(ys) // 2])
        if any(abs(o[0] - offset[0]) > 1 or abs(o[1] - offset[1]) > 1
               for o in offsets):
            motivos.append(f"âncoras discordam do offset {offsets}: "
                           "painel deformado/ocluído, recalibrar")
    return (not motivos), motivos, offset


def calibracao_referencia():
    """Geometria de partida 1920x1032, SEM âncoras: verificar sempre bloqueia
    até calibrar a conta selecionada com o rótulo exato lido."""
    ref = REFERENCIA_1920X1032
    larg, alt = ref["janela"]
    x0, y0, x1, y1 = ref["painel"]
    pontos = {}
    for nome, (cx, cy) in ref["centros"].items():
        pontos[nome] = ((cx - x0) / (x1 - x0), (cy - y0) / (y1 - y0))
    return CalibracaoBoleta(
        janela_largura=larg, janela_altura=alt,
        painel_rel=(x0 / larg, y0 / alt, (x1 - x0) / larg, (y1 - y0) / alt),
        pontos_rel=pontos, ancoras=[], rotulo_conta_exato="", ambiente="",
        zona_exclusao_rel=(1632 / larg, 0.0, (larg - 1632) / larg, 1.0),
        origem="referencia profit-leituras 1920x1032, nao calibrada")


# --------------------------------------------------------------------------
# Leitura da boleta (OCR do recorte ou leitor injetável).
# --------------------------------------------------------------------------
@dataclass
class LeituraBoleta:
    conta_rotulo: str = ""        # rótulo lido no campo conta, como está
    ativo: str = ""
    quantidade: int | None = None
    preco: float | None = None
    estrategia: str = ""
    ordens: list = field(default_factory=list)   # grade: dicts
    posicao_qtd: int | None = None
    preco_medio: float | None = None
    dialogo_inesperado: bool = False
    texto_bruto: str = ""


_RE_CONTA_REAL = re.compile(
    r"\b(xp|btg|genial|clear|rico|inter|nuinvest|modal|terra|oramma|"
    r"corretora)\b[^\n]{0,20}\d{4,}", re.I)
_RE_ATIVO = re.compile(r"\b(WIN|WDO|IND|DOL)[A-Z]\d{2}\b")


def classificar_conta(texto):
    """'simulador' | 'real' | 'ilegivel', só para identificar a conta.

    Não decide permissão: quem decide é a igualdade exata com o rótulo
    calibrado da conta selecionada.
    """
    t = _norm(texto)
    if _RE_CONTA_REAL.search(str(texto or "")):
        return "real"
    if "simulador" in t or "simulacao" in t or re.match(r"^sim\b", t):
        return "simulador"
    return "ilegivel"


def _numero(texto):
    t = str(texto).strip().replace(".", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def quantidade_da_linha_mercado(texto):
    """Quantidade da caixinha sem rótulo entre C Mercado e V Mercado.

    É esse o campo de quantidade da boleta; o 'Qtd:' da direita é a
    POSIÇÃO, não a quantidade da ordem. O OCR lê a linha como
    'Mercado / 1 / V Mercado' (dígito em linha própria) ou tudo numa
    linha só. Sem os dois botões em volta do número, não chuta.
    """
    n = _norm(texto)
    m = re.search(r"\bmercado\s+(\d{1,3})\s+v\s+mercado\b", n)
    if m:
        return int(m.group(1))
    m = re.search(r"\bc\s+mercado\s+(\d{1,3})\b", n)
    if m and "v mercado" in n:
        return int(m.group(1))
    return None


def traco_de_posicao_zerada(painel):
    """O '-' do campo Qtd (posicao zerada) e curto demais para o OCR.

    So responde True quando o que ha de escuro no lugar do valor e um
    traco: baixo e estreito. Digito, vazio ou outra coisa: False.
    """
    x0, x1 = int(0.84 * painel.largura), int(0.975 * painel.largura)
    y0, y1 = int(0.29 * painel.altura), int(0.35 * painel.altura)
    escuros = [(x, y) for y in range(y0, y1) for x in range(x0, x1)
               if max(painel.pixel(x, y)) < 140]
    if not escuros:
        return False
    xs, ys = [p[0] for p in escuros], [p[1] for p in escuros]
    return max(ys) - min(ys) + 1 <= 3 and 2 <= max(xs) - min(xs) + 1 <= 12


def leitura_de_texto(texto):
    """Texto OCR do RECORTE da boleta -> leitura estruturada. Não inventa:
    campo não casado fica vazio/None e o pré-clique bloqueia."""
    leitura = LeituraBoleta(texto_bruto=str(texto or ""))
    leitura.quantidade = quantidade_da_linha_mercado(texto)
    linhas = [l.strip() for l in str(texto or "").splitlines() if l.strip()]
    for linha in linhas:
        n = _norm(linha)
        if _RE_CONTA_REAL.search(linha) or "simulador" in n \
                or "simulacao" in n or re.match(r"^sim\b", n):
            if not leitura.conta_rotulo:
                leitura.conta_rotulo = linha.strip()
        m = _RE_ATIVO.search(linha.upper())
        if m and not leitura.ativo:
            leitura.ativo = m.group(0)
        if "estrategia" in n or n.startswith("<nenhuma") or "smc" in n:
            if not leitura.estrategia:
                leitura.estrategia = linha.strip()
        # 'Qtd:' é posição (abaixo), nunca quantidade da ordem.
        m = re.search(r"\bpreco\s*[:=]?\s*([\d.,]+)", n)
        if m and leitura.preco is None:
            leitura.preco = _numero(m.group(1))
        m = re.search(r"\bqtd\.?\s*:\s*(-|\d+\s*[cv]?)", linha.lower())
        if m and leitura.posicao_qtd is None:
            valor = m.group(1).replace(" ", "")
            leitura.posicao_qtd = 0 if valor == "-" else (
                -int(valor[:-1]) if valor.endswith("v")
                else int(valor.rstrip("c")))
        if any(s in n for s in ("confirmar", "deseja", "senha",
                                "atencao", "erro")):
            leitura.dialogo_inesperado = True
        ordem = _ordem_de_linha(linha)
        if ordem:
            leitura.ordens.append(ordem)
    return leitura


def _ordem_de_linha(linha):
    n = _norm(linha)
    status = next((s for s in STATUS_CONHECIDOS if s in n), None)
    # o Profit escreve "Aberta" para a ordem que esta trabalhando
    if status is None and re.search(r"\baberta\b", n):
        status = "trabalhando"
    if status is None:
        return None
    m_ativo = _RE_ATIVO.search(linha.upper()) or re.search(
        r"\b[A-Z]{4}\d\b", linha.upper())
    numeros = re.findall(r"\d{1,3}(?:\.\d{3})*(?:,\d+)?|\d+", linha)
    criacao = None
    m_hora = re.search(r"(\d{1,2}):(\d{2}):(\d{2})", linha)
    if m_hora:
        criacao = (int(m_hora.group(1)) * 3600 + int(m_hora.group(2)) * 60
                   + int(m_hora.group(3)))
    lado = None
    if re.search(r"\bcompra\b|\bC\b", linha):
        lado = "compra"
    if re.search(r"\bvenda\b|\bV\b", linha):
        lado = "venda"
    return {"status": status,
            "ativo": m_ativo.group(0) if m_ativo else "",
            "lado": lado or "", "criacao_seg": criacao,
            "qtd": int(numeros[-1]) if numeros else None,
            "preco": _numero(numeros[-2]) if len(numeros) >= 2 else None,
            "linha": linha.strip()}


class LeitorOCRPlataforma:
    """OCR local do projeto (plataforma.ler_texto_da_imagem) sobre o recorte.

    Sem motor ou sem texto legível devolve leitura vazia: o pré-clique
    bloqueia como ilegível. Nunca lê a tela inteira: recebe só o recorte.
    """

    # Linha C Mercado | quantidade | V Mercado, relativa ao painel
    # ancorado (medida na captura real 1920x1032 de 28/12/2026).
    LINHA_MERCADO_REL = (0.0, 0.16, 0.52, 0.29)

    def _ocr(self, plataforma, imagem):
        caminho = None
        try:
            with tempfile.NamedTemporaryFile(
                    suffix=".png", delete=False) as f:
                f.write(imagem.para_png())
                caminho = f.name
            return plataforma.ler_texto_da_imagem(caminho) or ""
        except Exception:
            return ""
        finally:
            if caminho:
                try:
                    os.unlink(caminho)
                except OSError:
                    pass

    def __call__(self, recorte):
        try:
            import plataforma
        except Exception:
            return LeituraBoleta()
        texto = self._ocr(plataforma, recorte)
        leitura = leitura_de_texto(texto)
        if not leitura.ativo:
            # o OCR do painel inteiro perde a aba do ativo: recortes do
            # cabecalho ampliados, lidos na tela real de 29/12/2026
            for (a, b, c, d), zoom in (((0.0, 0.0, 0.45, 0.11), 2),
                                       ((0.02, 0.0, 0.21, 0.068), 2),
                                       ((0.045, 0.0, 0.247, 0.075), 2),
                                       ((0.02, 0.0, 0.21, 0.068), 3)):
                faixa = recorte.recorte(
                    int(a * recorte.largura), int(b * recorte.altura),
                    int(c * recorte.largura), int(d * recorte.altura))
                leitura.ativo = leitura_de_texto(
                    self._ocr(plataforma, faixa.ampliar(zoom))).ativo
                if leitura.ativo:
                    break
        if leitura.quantidade is None:
            # O OCR do painel inteiro perde a caixinha de quantidade
            # (dígito isolado, sem rótulo). Segunda passada só na linha
            # C/V Mercado, ampliada 4x com interpolação: provado na tela
            # real lendo 'Mercado / 1 / V Mercado'.
            rx0, ry0, rx1, ry1 = self.LINHA_MERCADO_REL
            linha = recorte.recorte(
                int(rx0 * recorte.largura), int(ry0 * recorte.altura),
                int(rx1 * recorte.largura), int(ry1 * recorte.altura))
            texto_linha = self._ocr(plataforma, linha.ampliar(4))
            qtd = quantidade_da_linha_mercado(texto_linha)
            if qtd is not None:
                leitura.quantidade = qtd
            if texto_linha:
                leitura.texto_bruto = (texto + "\n[linha mercado]\n"
                                       + texto_linha)
        if leitura.posicao_qtd is None and "qtd" in _norm(texto) \
                and traco_de_posicao_zerada(recorte):
            leitura.posicao_qtd = 0
        return leitura


class LeitorSomenteAncoras:
    """Sem OCR: confirma geometria, mas conta/ativo ficam ilegíveis e o
    pré-clique bloqueia. Existe para declarar o limite, não para enviar."""

    def __call__(self, recorte):
        return LeituraBoleta()


# --------------------------------------------------------------------------
# Conferências pré e pós-clique.
# --------------------------------------------------------------------------
def conferir_pre_clique(leitura, calib, ativo, quantidade, preco=None,
                        estrategia=None, max_contratos=None,
                        posicao_esperada=None):
    """Motivos de bloqueio (vazio = pode clicar).

    Simulador e conta real são aceitos quando são a conta calibrada. O
    bloqueio é só por divergência de conta, ativo, quantidade, preço,
    estratégia ou posição, ou leitura ilegível.
    """
    motivos = []
    if leitura.dialogo_inesperado:
        motivos.append("diálogo inesperado na boleta: parar, sem clicar")
    rotulo = str(leitura.conta_rotulo or "").strip()
    esperado = str(calib.rotulo_conta_exato or "").strip()
    if calib.ambiente not in ("simulador", "real"):
        motivos.append("ambiente da calibração não identificado "
                       "(simulador ou real): recalibrar a conta selecionada")
    if not esperado:
        motivos.append("rótulo exato da conta não calibrado")
    elif not rotulo:
        motivos.append("conta ilegível na boleta (OCR não leu o rótulo)")
    elif rotulo != esperado:
        motivos.append(f"conta divergente da calibrada: boleta "
                       f"'{rotulo[:40]}' != calibrada '{esperado}' "
                       "(igualdade exata; troca de conta exige a "
                       "calibração daquela conta)")
    classificado = classificar_conta(rotulo)
    if (classificado in ("simulador", "real")
            and calib.ambiente in ("simulador", "real")
            and classificado != calib.ambiente):
        motivos.append(f"ambiente divergente: boleta é {classificado}, "
                       f"calibração é {calib.ambiente}")
    if posicao_esperada == 0 and any(
            o.get("status") in ("trabalhando", "parcial")
            for o in (leitura.ordens or [])):
        # entrada por cima de ordem aberta passaria do maximo de contratos
        motivos.append("há ordem aberta na boleta: não entro por cima")
    if posicao_esperada is not None:
        if leitura.posicao_qtd is None:
            motivos.append("posição ilegível na boleta")
        elif int(leitura.posicao_qtd) != int(posicao_esperada):
            motivos.append(f"posição divergente: boleta "
                           f"{leitura.posicao_qtd}, esperada "
                           f"{posicao_esperada}")
    if not leitura.ativo:
        motivos.append("ativo ilegível na boleta")
    elif leitura.ativo.upper() != str(ativo).upper():
        motivos.append(f"ativo divergente: boleta {leitura.ativo}, "
                       f"intenção {ativo}")
    if leitura.quantidade is None:
        motivos.append("quantidade ilegível na boleta")
    elif int(leitura.quantidade) != int(quantidade):
        motivos.append(f"quantidade divergente: boleta "
                       f"{leitura.quantidade}, intenção {quantidade}")
    if max_contratos is not None and int(quantidade) > int(max_contratos):
        motivos.append(f"quantidade {quantidade} acima do teto "
                       f"{max_contratos} contratos")
    if preco is not None:
        if leitura.preco is None:
            motivos.append("preço ilegível na boleta")
        elif abs(float(leitura.preco) - float(preco)) > 0.01:
            motivos.append(f"preço divergente: boleta {leitura.preco}, "
                           f"intenção {preco}")
    estrategia_esperada = (estrategia if estrategia is not None
                           else calib.estrategia_esperada)
    if estrategia_esperada:
        if not leitura.estrategia:
            motivos.append("estratégia ilegível na boleta")
        elif leitura.estrategia.strip() != str(estrategia_esperada).strip():
            motivos.append(f"estratégia divergente: boleta "
                           f"'{leitura.estrategia[:40]}', esperada "
                           f"'{estrategia_esperada}'")
    return motivos


def _chave_ordem(ordem):
    return (ordem.get("ativo"), ordem.get("lado"), ordem.get("qtd"),
            ordem.get("preco"), ordem.get("criacao_seg"),
            ordem.get("status"))


def classificar_pos_clique(snapshot_pre, leitura_pos, ativo, lado,
                           quantidade, clique_seg_dia=None):
    """Casa a ordem NOVA da grade. Linha antiga nunca classifica.

    Devolve dict status/executado/preco_medio/motivo. Sem casamento único:
    'desconhecido' (pausar, alertar, nunca reenviar).
    """
    antes = {_chave_ordem(o) for o in (snapshot_pre or [])}
    candidatas = []
    for ordem in leitura_pos.ordens:
        if ordem.get("ativo", "").upper() != str(ativo).upper():
            continue
        if ordem.get("lado") and ordem["lado"] != lado:
            continue
        if ordem.get("qtd") is not None \
                and int(ordem["qtd"]) != int(quantidade):
            continue
        nova = _chave_ordem(ordem) not in antes
        recente = (clique_seg_dia is not None
                   and ordem.get("criacao_seg") is not None
                   and ordem["criacao_seg"] >= clique_seg_dia - 2)
        if nova or recente:
            candidatas.append(ordem)
    if not candidatas:
        return {"status": "desconhecido", "executado": 0,
                "preco_medio": None,
                "motivo": "nenhuma ordem nova casou ativo+lado+qtd na "
                          "grade pós-clique (linha antiga não classifica)"}
    if len(candidatas) > 1 and len({c["status"] for c in candidatas}) > 1:
        return {"status": "desconhecido", "executado": 0,
                "preco_medio": None,
                "motivo": f"{len(candidatas)} ordens novas ambíguas na grade"}
    ordem = candidatas[-1]
    status = ordem.get("status") or "desconhecido"
    executado = int(quantidade) if status == "executada" else 0
    if status == "parcial":
        executado = int(ordem.get("executado") or 0)
    return {"status": status, "executado": executado,
            "preco_medio": (leitura_pos.preco_medio
                            if leitura_pos.preco_medio is not None
                            else ordem.get("preco")),
            "motivo": "", "ordem": ordem}


# --------------------------------------------------------------------------
# Executor: um clique por intenção, idempotência persistida antes do clique.
# --------------------------------------------------------------------------
class ExecutorBoleta:
    """capturador() -> Imagem (com capturada_em e foreground_profit);
    leitor(recorte) -> LeituraBoleta; clicador.clicar(x, y, rotulo) e,
    opcional, clicador.digitar(texto) para preparar preço/qtd do bracket;
    alerta(mensagem) avisa Josevan. Tudo injetável; testes usam fakes.
    """

    def __init__(self, calibracao, capturador, leitor, clicador,
                 registro_path=None, alerta=None, log=None,
                 relogio=time.time, espera=lambda s: time.sleep(s),
                 capturas_pos=3, intervalo_pos_seg=1.0,
                 max_contratos=None):
        self.calib = calibracao
        self.capturador = capturador
        self.leitor = leitor
        self.clicador = clicador
        self.registro_path = registro_path
        self.alerta = alerta or (lambda _m: None)
        self.log = log or (lambda *_a: None)
        self.relogio = relogio
        self.espera = espera
        self.capturas_pos = max(1, int(capturas_pos))
        self.intervalo_pos_seg = float(intervalo_pos_seg)
        self.max_contratos = max_contratos
        self.pausado_motivo = ""
        self._ativo_preparo = None
        self._qtd_preparo = None
        self.registros = {}
        self._carregar_registro()

    # -- registro / idempotência -------------------------------------------
    def _carregar_registro(self):
        if not self.registro_path or not os.path.isfile(self.registro_path):
            return
        try:
            with open(self.registro_path, encoding="utf-8") as f:
                for linha in f:
                    try:
                        d = json.loads(linha)
                    except ValueError:
                        continue
                    if d.get("id_interno"):
                        self.registros[d["id_interno"]] = d
        except OSError:
            pass

    def _registrar(self, registro):
        self.registros[registro["id_interno"]] = registro
        if not self.registro_path:
            return
        os.makedirs(os.path.dirname(os.path.abspath(self.registro_path)),
                    exist_ok=True)
        with open(self.registro_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(registro, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def _pausar(self, registro, motivo):
        registro["status"] = "desconhecido"
        registro["motivo"] = motivo
        self.pausado_motivo = motivo
        self._registrar(registro)
        self.alerta(f"Profit boleta PAUSADO: {motivo}. Entradas pausadas, "
                    "nada reenviado. Conferir a boleta da conta calibrada.")
        self.log(f"Profit boleta PAUSADO: {motivo}")
        return registro

    def retomar(self):
        self.pausado_motivo = ""

    # -- captura + conferência ---------------------------------------------
    def _capturar_conferir(self, ativo, quantidade, preco, estrategia,
                           posicao_esperada=None, exigir_foreground=True):
        imagem = self.capturador()
        motivos = []
        if exigir_foreground and imagem.foreground_profit is not True:
            motivos.append("Profit não está em primeiro plano (ou não "
                           "confirmado): sem clique")
        if imagem.capturada_em is None:
            motivos.append("captura sem carimbo de tempo: frescor não provado")
        elif self.relogio() - imagem.capturada_em > IDADE_MAX_CAPTURA_SEG:
            motivos.append("captura velha (>500 ms): reconferir com captura "
                           "fresca antes de clicar")
        ok, motivos_calib, offset = verificar_calibracao(imagem, self.calib)
        motivos += motivos_calib
        x0, y0, x1, y1 = self.calib.painel_px(imagem.largura, imagem.altura)
        recorte = imagem.recorte(x0 + offset[0], y0 + offset[1],
                                 x1 + offset[0], y1 + offset[1])
        leitura = self.leitor(recorte)
        if not isinstance(leitura, LeituraBoleta):
            leitura = leitura_de_texto(str(leitura))
        motivos += conferir_pre_clique(
            leitura, self.calib, ativo, quantidade, preco, estrategia,
            self.max_contratos, posicao_esperada=posicao_esperada)
        return imagem, leitura, offset, motivos

    def conferir_conta(self, ativo="WING27", quantidade=1):
        """Portão de ligar: conta calibrada conferida por imagem.

        Não exige primeiro plano porque quem clica no botão é a janela do
        SMC e o Profit pode estar coberto atrás dele. Primeiro plano do
        Profit continua exigido antes de cada clique de ordem.
        """
        _img, leitura, _off, motivos = self._capturar_conferir(
            ativo, quantidade, None, None, exigir_foreground=False)
        # A quantidade e digitada pelo proprio envio e reconferida antes
        # do clique; aqui ela nao trava (29/12: boleta 1, ordem 3).
        if "campo_quantidade" in self.calib.pontos_rel:
            motivos = [m for m in motivos
                       if "quantidade divergente" not in m]
        estado = {"ok": not motivos, "motivos": motivos,
                  "ambiente": self.calib.ambiente,
                  "conta_rotulo": leitura.conta_rotulo,
                  "conta_calibrada": self.calib.rotulo_conta_exato}
        return (not motivos), motivos, estado

    def conferir_simulador(self, ativo="WING27", quantidade=1):
        """Compatibilidade: confere a conta calibrada, seja ela qual for."""
        ok, motivos, _estado = self.conferir_conta(ativo, quantidade)
        return ok, motivos

    # -- envio --------------------------------------------------------------
    def enviar(self, id_interno, ativo, lado, quantidade, tipo="mercado",
               preco=None, estrategia=None, papel="entrada",
               posicao_esperada=None):
        """Um clique. Bloqueio levanta BoletaBloqueada sem clicar; resultado
        desconhecido pausa e alerta, nunca reenvia."""
        acao = f"{lado}_{tipo}"
        if papel in ACOES_PROIBIDAS_V1 or acao in ACOES_PROIBIDAS_V1 \
                or _norm(papel).replace(" ", "_") in ACOES_PROIBIDAS_V1:
            raise BoletaBloqueada(
                [f"ação '{papel}' proibida na v1 (Zerar/Inverter/Cancel/"
                 "presets/SuperDOM nunca por coordenada)"])
        existente = self.registros.get(id_interno)
        if existente is not None and existente.get("status") != "intencao":
            self.log(f"Profit boleta: intenção {id_interno} já existe "
                     f"({existente.get('status')}); reenvio recusado")
            return existente
        if self.pausado_motivo:
            raise BoletaBloqueada(
                ["entradas pausadas: " + self.pausado_motivo])
        registro = {"id_interno": id_interno, "papel": papel,
                    "ativo": ativo, "lado": lado,
                    "quantidade": int(quantidade), "tipo": tipo,
                    "preco": preco, "status": "intencao",
                    "ambiente": self.calib.ambiente,
                    "conta_rotulo": self.calib.rotulo_conta_exato,
                    "ts": self.relogio()}
        if posicao_esperada is None and papel == "entrada":
            posicao_esperada = 0
        # 1ª conferência + snapshot prévio da grade.
        _img, leitura, _off, motivos = self._capturar_conferir(
            ativo, quantidade, preco if tipo != "mercado" else None,
            estrategia, posicao_esperada=posicao_esperada)
        if motivos:
            registro["status"] = "bloqueada"
            registro["motivo"] = "; ".join(motivos)
            self._registrar(registro)
            raise BoletaBloqueada(motivos)
        registro["snapshot_pre"] = leitura.ordens
        registro["status"] = "pre_clique_conferido"
        # Idempotência + snapshot persistidos ANTES do clique.
        self._registrar(registro)
        # Reconferência com captura fresca imediatamente antes do clique.
        _img2, leitura2, offset, motivos2 = self._capturar_conferir(
            ativo, quantidade, preco if tipo != "mercado" else None,
            estrategia, posicao_esperada=posicao_esperada)
        if motivos2:
            registro["status"] = "bloqueada"
            registro["motivo"] = "; ".join(motivos2)
            self._registrar(registro)
            raise BoletaBloqueada(motivos2)
        ponto_nome = acao if acao in self.calib.pontos_rel else \
            ("compra_mercado" if lado == "compra" else "venda_mercado")
        x, y = self.calib.ponto_px(ponto_nome, offset)
        clique_em = self.relogio()
        registro["status"] = "clicando"
        registro["clique_em"] = clique_em
        registro["ponto"] = [x, y]
        self._registrar(registro)
        try:
            self.clicador.clicar(x, y, f"{papel}:{acao}:{ativo}")
        except Exception as e:      # um clique só, sem retry
            return self._pausar(
                registro, f"clique de {papel} falhou ({e}); resultado "
                          "desconhecido, não repetir o clique")
        registro["status"] = "clicado"
        self._registrar(registro)
        return self._conferir_pos(registro, leitura2.ordens, clique_em,
                                  leitura2.posicao_qtd)

    def _conferir_pos(self, registro, snapshot_pre, clique_em,
                      posicao_pre=None):
        resultado = {"status": "desconhecido", "motivo": "sem captura pós"}
        for tentativa in range(self.capturas_pos):
            if tentativa:
                self.espera(self.intervalo_pos_seg)
            try:
                imagem = self.capturador()
                ok, _motivos, offset = verificar_calibracao(
                    imagem, self.calib)
                x0, y0, x1, y1 = self.calib.painel_px(
                    imagem.largura, imagem.altura)
                recorte = imagem.recorte(x0 + offset[0], y0 + offset[1],
                                         x1 + offset[0], y1 + offset[1])
                leitura = self.leitor(recorte)
                if not isinstance(leitura, LeituraBoleta):
                    leitura = leitura_de_texto(str(leitura))
            except Exception as e:
                resultado = {"status": "desconhecido",
                             "motivo": f"captura pós-clique falhou: {e}"}
                continue
            if leitura.dialogo_inesperado:
                resultado = {"status": "desconhecido",
                             "motivo": "diálogo inesperado após o clique"}
                break
            if str(leitura.conta_rotulo or "").strip() != \
                    self.calib.rotulo_conta_exato:
                resultado = {"status": "desconhecido",
                             "motivo": "conta divergente da calibrada "
                                       "após o clique"}
                break
            seg_dia = time.localtime(clique_em)
            clique_seg = (seg_dia.tm_hour * 3600 + seg_dia.tm_min * 60
                          + seg_dia.tm_sec)
            resultado = classificar_pos_clique(
                snapshot_pre, leitura, registro["ativo"], registro["lado"],
                registro["quantidade"], clique_seg)
            if resultado["status"] == "executada" \
                    and leitura.posicao_qtd is not None \
                    and posicao_pre is not None:
                sinal = 1 if registro["lado"] == "compra" else -1
                esperado_pos = int(posicao_pre) + sinal * int(
                    resultado.get("executado") or registro["quantidade"])
                if int(leitura.posicao_qtd) != esperado_pos:
                    resultado = {
                        "status": "desconhecido", "executado": 0,
                        "preco_medio": resultado.get("preco_medio"),
                        "motivo": f"posição pós-clique divergente: boleta "
                                  f"{leitura.posicao_qtd}, esperada "
                                  f"{esperado_pos}"}
            if resultado["status"] in STATUS_TERMINAIS:
                break
            if resultado["status"] == "trabalhando" \
                    and tentativa == self.capturas_pos - 1:
                break
        registro["status"] = resultado["status"]
        registro["executado"] = resultado.get("executado", 0)
        registro["preco_medio"] = resultado.get("preco_medio")
        registro["motivo"] = resultado.get("motivo", "")
        if resultado["status"] == "desconhecido" \
                or resultado["status"] == "parcial":
            return self._pausar(
                registro,
                f"{registro['papel']} {registro['ativo']} pós-clique "
                f"{resultado['status']}: {resultado.get('motivo', '')}")
        if resultado["status"] in ("cancelada", "rejeitada", "expirada"):
            self.alerta(f"Profit boleta: {registro['papel']} "
                        f"{registro['ativo']} {resultado['status']} na "
                        "conta calibrada. Nada reenviado.")
        self._registrar(registro)
        return registro

    # -- bracket: pernas separadas conferidas, sem clique em Cancel --------
    def enviar_bracket(self, id_base, ativo, lado_saida, quantidade,
                       preco_alvo, preco_stop, estrategia=None):
        """Alvo (limit) e stop como ordens separadas, cada uma com pré/pós
        conferência. Uma executada e a outra trabalhando: pausa e alerta,
        NUNCA clica Cancel (proibido na v1); Josevan cancela no app."""
        self._ativo_preparo = ativo
        self._qtd_preparo = int(quantidade)
        pernas = {}
        posicao = (-int(quantidade) if lado_saida == "compra"
                   else int(quantidade))
        for papel, preco in (("alvo", preco_alvo), ("stop", preco_stop)):
            self._preparar_campo("preco", preco)
            self._preparar_campo("quantidade", quantidade)
            pernas[papel] = self.enviar(
                f"{id_base}:{papel}", ativo, lado_saida, quantidade,
                tipo="limit", preco=preco, estrategia=estrategia,
                papel=papel, posicao_esperada=posicao)
            if pernas[papel]["status"] == "desconhecido":
                return pernas
            if pernas[papel]["status"] == "executada":
                sinal = 1 if lado_saida == "compra" else -1
                posicao += sinal * int(
                    pernas[papel].get("executado") or quantidade)
        return pernas

    def _conferir_conta_calib(self, ativo):
        """Foreground + captura fresca + âncoras + conta calibrada exata +
        ativo, sem exigir qtd/preço (preparo de campo do bracket)."""
        imagem = self.capturador()
        motivos = []
        if imagem.foreground_profit is not True:
            motivos.append("Profit não está em primeiro plano (ou não "
                           "confirmado): sem clique")
        if imagem.capturada_em is None or \
                self.relogio() - imagem.capturada_em > IDADE_MAX_CAPTURA_SEG:
            motivos.append("captura sem frescor provado (<500 ms)")
        _ok, motivos_calib, offset = verificar_calibracao(imagem, self.calib)
        motivos += motivos_calib
        x0, y0, x1, y1 = self.calib.painel_px(imagem.largura, imagem.altura)
        leitura = self.leitor(imagem.recorte(
            x0 + offset[0], y0 + offset[1], x1 + offset[0], y1 + offset[1]))
        if not isinstance(leitura, LeituraBoleta):
            leitura = leitura_de_texto(str(leitura))
        # qtd/preço ainda serão preparados: confere só conta/ativo/diálogo
        # reusando o pré-clique com a qtd lida (ou 0 se ilegível, que bloqueia
        # por divergência apenas se houver teto; conta divergente bloqueia).
        motivos += [m for m in conferir_pre_clique(
            leitura, self.calib, ativo,
            leitura.quantidade if leitura.quantidade is not None else 0)
            if "quantidade" not in m and "teto" not in m]
        if leitura.quantidade is None:
            motivos.append("quantidade ilegível antes do preparo do bracket")
        return offset, motivos

    def _preparar_campo(self, campo, valor):
        ponto = f"campo_{campo}"
        if ponto not in self.calib.pontos_rel:
            raise BoletaBloqueada(
                [f"campo '{campo}' não calibrado: bracket não prepara "
                 "preço/qtd às cegas"])
        if not hasattr(self.clicador, "digitar"):
            raise BoletaBloqueada(
                ["clicador sem digitar(): bracket bloqueado"])
        # Confere a conta calibrada antes de tocar em qualquer campo.
        offset, motivos = self._conferir_conta_calib(
            self._ativo_preparo or "WING27")
        if motivos:
            raise BoletaBloqueada(motivos)
        x, y = self.calib.ponto_px(ponto, offset)
        self.clicador.clicar(x, y, f"campo:{campo}")
        self.clicador.digitar(str(valor))

    def conferir_bracket(self, pernas):
        """Estado do bracket a partir dos registros das pernas."""
        estados = {p: r.get("status") for p, r in pernas.items()}
        executadas = [p for p, s in estados.items() if s == "executada"]
        trabalhando = [p for p, s in estados.items() if s == "trabalhando"]
        if executadas and trabalhando:
            motivo = (f"bracket: {executadas[0]} executada e "
                      f"{trabalhando[0]} ainda trabalhando; cancelar a "
                      "outra é manual no app (Cancel proibido na v1)")
            self.pausado_motivo = motivo
            self.alerta("Profit boleta PAUSADO: " + motivo)
            return {"estado": "pausado_outra_trabalhando",
                    "motivo": motivo, "pernas": estados}
        if len(executadas) == 1 and all(
                s in STATUS_TERMINAIS for s in estados.values()):
            return {"estado": "fechado", "motivo": "", "pernas": estados}
        if any(s == "desconhecido" for s in estados.values()):
            return {"estado": "desconhecido", "motivo": "perna desconhecida",
                    "pernas": estados}
        return {"estado": "aberto", "motivo": "", "pernas": estados}

    def preparar_intencao(self, intencao):
        """Ensaio sem enviar: confere a boleta e calcula o ponto do
        clique, SEM clicar e SEM digitar.

        Mesmas conferencias do pre-clique (conta calibrada exata,
        ativo, quantidade, estrategia, posicao esperada zero,
        ancoras), sem exigir primeiro plano: preparar nao toca na
        tela. Quantidade divergente nao bloqueia o ensaio se o campo
        de quantidade esta calibrado, porque o envio prepara e
        reconfere antes do clique; o ensaio diz isso no retorno.
        """
        ambiente = str(getattr(intencao, "ambiente", "") or "").lower()
        motivos = []
        if ambiente != self.calib.ambiente:
            motivos.append(
                f"ambiente divergente: intencao {ambiente or '-'}, "
                f"calibracao {self.calib.ambiente or '-'}")
        try:
            _img, leitura, offset, motivos_conf = self._capturar_conferir(
                intencao.ativo, int(intencao.quantidade), None,
                self.calib.estrategia_esperada or None,
                posicao_esperada=0, exigir_foreground=False)
        except Exception as e:
            return {"pronta": False, "motivos": motivos + [str(e)],
                    "enviou": False}
        qtd_preparavel = "campo_quantidade" in self.calib.pontos_rel
        for m in motivos_conf:
            if "quantidade" in m and qtd_preparavel \
                    and "ileg" not in m:
                continue
            motivos.append(m)
        acao = f"{intencao.lado}_mercado"
        ponto = None
        if acao in self.calib.pontos_rel:
            ponto = self.calib.ponto_px(acao, offset)
        else:
            motivos.append(f"ponto {acao} nao calibrado na boleta")
        return {
            "pronta": not motivos, "motivos": motivos, "enviou": False,
            "ativo": intencao.ativo, "lado": intencao.lado,
            "quantidade": int(intencao.quantidade),
            "quantidade_na_boleta": leitura.quantidade,
            "quantidade_preparavel": bool(qtd_preparavel),
            "conta_rotulo": leitura.conta_rotulo,
            "estrategia": leitura.estrategia,
            "posicao_qtd": leitura.posicao_qtd,
            "ponto_clique": ponto,
        }

    def enviar_intencao(self, intencao):
        """Envia com o Profit na frente e devolve a janela anterior."""
        trazer = getattr(self.capturador, "trazer_para_frente", None)
        anterior = trazer() if trazer else None
        try:
            return self._enviar_intencao(intencao)
        finally:
            if trazer:
                self.capturador.devolver(anterior)

    def _enviar_intencao(self, intencao):
        """Adaptador para profit_envio.IntencaoOrdemProfit.

        Simulador ou real: a intenção tem de ser do mesmo ambiente da
        calibração selecionada. Com estratégia OCO calibrada na boleta
        (ex. prova smc 100, parâmetros editáveis), o bracket nasce com a
        entrada e é conferido na grade, sem pernas separadas.
        """
        ambiente = str(getattr(intencao, "ambiente", "") or "").lower()
        if ambiente != self.calib.ambiente:
            raise BoletaBloqueada(
                [f"ambiente divergente: intenção {ambiente or '-'}, "
                 f"calibração {self.calib.ambiente or '-'}; selecionar a "
                 "calibração da conta antes de enviar"])
        self._ativo_preparo = intencao.ativo
        self._qtd_preparo = int(intencao.quantidade)
        # Quantidade da boleta é preparada e reconferida, não é trava:
        # divergência só bloqueia se não der para preparar com conferência.
        try:
            _img, leitura, _off, motivos = self._capturar_conferir(
                intencao.ativo, int(intencao.quantidade), None,
                self.calib.estrategia_esperada or None,
                posicao_esperada=0)
        except Exception:
            motivos = []
            leitura = None
        if motivos and leitura is not None and all(
                "quantidade" in m for m in motivos):
            self._preparar_campo("quantidade", int(intencao.quantidade))
        estrategia = self.calib.estrategia_esperada or None
        entrada = self.enviar(
            intencao.id_interno, intencao.ativo, intencao.lado,
            int(intencao.quantidade), tipo="mercado", papel="entrada",
            estrategia=estrategia)
        resultado = {"entrada": entrada}
        if entrada.get("status") == "executada" and estrategia:
            resultado["bracket"] = {
                "estrategia_oco": estrategia,
                "estado": "conferir_grade",
                "motivo": "bracket OCO da estratégia selecionada na boleta; "
                          "grade e posição conferidas no pós-clique"}
            resultado["bracket_estado"] = resultado["bracket"]
        elif entrada.get("status") == "executada":
            lado_saida = "venda" if intencao.lado == "compra" else "compra"
            pernas = self.enviar_bracket(
                intencao.id_interno, intencao.ativo, lado_saida,
                int(entrada.get("executado") or intencao.quantidade),
                float(intencao.alvo), float(intencao.stop))
            resultado["bracket"] = pernas
            resultado["bracket_estado"] = self.conferir_bracket(pernas)
        return resultado


# Nome antigo mantido para compatibilidade; não é mais só simulador.
ExecutorBoletaSimulador = ExecutorBoleta


def caminho_calibracao_conta(diretorio, ambiente):
    """Arquivo separado por conta: simulador e real nunca se misturam."""
    ambiente = str(ambiente or "").strip().lower()
    if ambiente not in ("simulador", "real"):
        raise BoletaBloqueada(
            ["ambiente inválido para calibração: simulador ou real"])
    return os.path.join(str(diretorio),
                        f"profit_boleta_calibracao_{ambiente}.json")


def _caixas_de_cor(imagem, cor, x_max):
    """Caixas (x, y, largura, altura) de uma cor, do tamanho de um botão."""
    larg, px = imagem.largura, imagem.pixels
    alvo = set()
    for y in range(imagem.altura):
        linha = px[y * larg * 3:(y * larg + x_max) * 3]
        for x, rgb in enumerate(zip(linha[0::3], linha[1::3], linha[2::3])):
            if cor(*rgb):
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
        if 70 <= w <= 95 and 16 <= h <= 24:
            caixas.append((min(xs), min(ys), w, h))
    return caixas


def localizar_boleta(imagem):
    """Acha a boleta pelos botões C Mercado (laranja) e V Mercado (verde).

    29/12/2026: a boleta desceu 17 px e a calibração gravou posições fixas,
    com o ponto de clique acima do botão. Sem o par único, não calibra.
    O SuperDOM (à direita) fica fora da busca.
    """
    x_max = min(imagem.largura, round(imagem.largura * 1632 / 1920))
    laranjas = _caixas_de_cor(
        imagem, lambda r, g, b: r >= 225 and 140 <= g <= 210 and b <= 60,
        x_max)
    verdes = _caixas_de_cor(
        imagem, lambda r, g, b: r <= 70 and 135 <= g <= 200 and 60 <= b <= 130,
        x_max)
    pares = [(c, v) for c in laranjas for v in verdes
             if abs(c[1] - v[1]) <= 3 and 150 <= v[0] - c[0] <= 200]
    if len(pares) != 1:
        raise BoletaBloqueada(
            ["botões C Mercado e V Mercado não localizados na boleta "
             f"({len(pares)} pares): deixe uma boleta inteira visível e "
             "calibre de novo"])
    compra, venda = pares[0]
    meio_y = compra[1] + compra[3] // 2
    x0, topo = compra[0], compra[1]
    return {
        "painel": (x0, topo - 56, min(x0 + 494, x_max), topo + 239),
        "centros": {
            "compra_mercado": (compra[0] + compra[2] // 2, meio_y),
            "venda_mercado": (venda[0] + venda[2] // 2, meio_y),
            "campo_quantidade": ((compra[0] + compra[2] + venda[0]) // 2,
                                 meio_y),
        },
        "botoes": {"botao_compra": compra, "botao_venda": venda},
    }


def calibrar_referencia(imagem, rotulo_conta_exato, ambiente,
                        estrategia_esperada="", origem="calibração na tela"):
    """Calibra onde a boleta está na imagem (escala 100%)."""
    achada = localizar_boleta(imagem)
    x0, y0, x1, y1 = achada["painel"]
    pontos = {nome: ((cx - x0) / (x1 - x0), (cy - y0) / (y1 - y0))
              for nome, (cx, cy) in achada["centros"].items()}
    ancoras = {nome: ((bx - x0) / (x1 - x0), (by - y0) / (y1 - y0),
                      bw / (x1 - x0), bh / (y1 - y0))
               for nome, (bx, by, bw, bh) in achada["botoes"].items()}
    ancoras["grade_cabecalho"] = (0.020, 0.620, 0.900, 0.055)
    return calibrar(
        imagem, achada["painel"], pontos, ancoras, rotulo_conta_exato,
        estrategia_esperada=estrategia_esperada,
        zona_exclusao_px=(x1, 0, imagem.largura, imagem.altura),
        origem=origem, ambiente=ambiente)


def novo_id_interno():
    return uuid.uuid4().hex


# --------------------------------------------------------------------------
# Capturador/clicador reais (Windows, sessão do usuário). Não usados em
# teste. Sem janela do Profit em primeiro plano, recusam.
# --------------------------------------------------------------------------
def borda_se_maximizada(hwnd):
    """Janela maximizada estoura a tela por uma borda em cada lado."""
    try:
        import ctypes
        import win32gui
        if win32gui.GetWindowPlacement(hwnd)[1] != 3:
            return 0
        metricas = ctypes.windll.user32.GetSystemMetrics
        return int(metricas(32)) + int(metricas(92))
    except Exception:
        return 0


def _focar(hwnd):
    """Troca o foco no Windows. O pedido simples e recusado quando outro
    programa esta na frente (29/12): liga-se a fila de entrada dele."""
    import ctypes
    import win32gui
    if win32gui.GetForegroundWindow() == hwnd:
        return
    usuario = ctypes.windll.user32
    eu = ctypes.windll.kernel32.GetCurrentThreadId()
    for _tentativa in range(2):
        dono = usuario.GetWindowThreadProcessId(
            win32gui.GetForegroundWindow(), None)
        usuario.AttachThreadInput(eu, dono, True)
        usuario.keybd_event(0x12, 0, 0, 0)
        usuario.keybd_event(0x12, 0, 2, 0)
        try:
            usuario.BringWindowToTop(hwnd)
            usuario.SetForegroundWindow(hwnd)
        finally:
            usuario.AttachThreadInput(eu, dono, False)
        time.sleep(0.4)
        if win32gui.GetForegroundWindow() == hwnd:
            return
        usuario.SwitchToThisWindow(hwnd, True)
        time.sleep(0.4)
        if win32gui.GetForegroundWindow() == hwnd:
            return


class CapturadorProfitWin32:
    """PrintWindow do ProfitPRO mesmo coberto, sem foco nem restaurar.

    Bitmap compatível com o DC da tela e PW_RENDERFULLCONTENT, rota provada
    em 28/12/2026 com o Profit atrás de outra janela. Minimizada bloqueia
    com aviso próprio; quadro preto com ícone é captura falhada.
    """

    def trazer_para_frente(self):
        """So no instante do envio: o clique exige o Profit na frente.
        Devolve a janela que estava na frente, para devolver depois."""
        import win32gui
        hwnd = self._janela()[0]
        anterior = win32gui.GetForegroundWindow()
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, 9)      # SW_RESTORE
        _focar(hwnd)
        return anterior if anterior != hwnd else None

    def restaurar_sem_foco(self):
        """Tira da bandeja sem roubar o foco, so para poder ler."""
        import win32gui
        hwnd = self._janela()[0]
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, 4)      # SW_SHOWNOACTIVATE
            time.sleep(0.8)

    def devolver(self, anterior):
        if anterior:
            try:
                _focar(anterior)
            except Exception:
                pass

    def _janela(self):
        import win32gui
        alvo = []
        def enum(hwnd, _extra):
            titulo = win32gui.GetWindowText(hwnd)
            if "ProfitPro" in titulo or "Profit" in titulo:
                rect = win32gui.GetWindowRect(hwnd)
                # minimizada tem 160x28: entra para o aviso certo
                if win32gui.IsIconic(hwnd) and "ProfitPro" in titulo \
                        or rect[2] - rect[0] > 400 and rect[3] - rect[1] > 300:
                    alvo.append((hwnd, titulo, rect))
        win32gui.EnumWindows(enum, None)
        if not alvo:
            raise BoletaBloqueada(["janela do Profit não encontrada"])
        return max(
            alvo, key=lambda a: (a[2][2] - a[2][0]) * (a[2][3] - a[2][1]))

    def __call__(self):
        import ctypes
        import win32gui
        import win32ui
        from PIL import Image as PILImage

        hwnd, _titulo, (x0, y0, x1, y1) = self._janela()
        if win32gui.IsIconic(hwnd):
            raise BoletaBloqueada(
                ["Profit está minimizado: janela coberta eu capturo sem "
                 "trazer para frente, minimizada o Windows não desenha"])
        larg, alt = x1 - x0, y1 - y0
        for flags in (2, 0, 3):
            tela_dc = win32gui.GetDC(0)
            mdc = win32ui.CreateDCFromHandle(tela_dc)
            compativel = mdc.CreateCompatibleDC()
            bitmap = win32ui.CreateBitmap()
            try:
                bitmap.CreateCompatibleBitmap(mdc, larg, alt)
                compativel.SelectObject(bitmap)
                ok = ctypes.windll.user32.PrintWindow(
                    hwnd, compativel.GetSafeHdc(), flags)
                if not ok:
                    continue
                info = bitmap.GetInfo()
                dados = bitmap.GetBitmapBits(True)
                imagem_pil = PILImage.frombuffer(
                    "RGB", (info["bmWidth"], info["bmHeight"]), dados, "raw",
                    "BGRX", 0, 1).copy()
                borda = borda_se_maximizada(hwnd)
                if borda:      # maximizada: mesma imagem da janela normal
                    imagem_pil = imagem_pil.crop(
                        (borda, borda, imagem_pil.width - borda,
                         imagem_pil.height - borda))
                cinza = imagem_pil.convert("L").resize((160, 90))
                pixels = list(cinza.getdata())
                pretos = sum(1 for v in pixels if v <= 12)
                claros = sum(1 for v in pixels if v >= 80)
                if pretos / len(pixels) >= 0.82 and \
                        claros / len(pixels) <= 0.08:
                    continue
                foreground = win32gui.GetForegroundWindow() == hwnd
                return Imagem(imagem_pil.width, imagem_pil.height,
                              imagem_pil.tobytes(), capturada_em=time.time(),
                              foreground_profit=foreground)
            finally:
                try:
                    win32gui.DeleteObject(bitmap.GetHandle())
                except Exception:
                    pass
                compativel.DeleteDC()
                mdc.DeleteDC()
                win32gui.ReleaseDC(0, tela_dc)
        raise BoletaBloqueada(
            ["PrintWindow do Profit devolveu quadro preto/sem conteúdo; "
             "janela coberta não precisa vir para frente, confira se não "
             "está minimizada"])


class ClicadorWin32:
    """Um clique físico por chamada, sem retry. Recusa se o Profit não
    estiver em primeiro plano. Coordenadas vêm da calibração ancorada."""

    def _liberar_ponto(self, hwnd, x, y):
        """Esconde aviso do proprio SMC que cubra a boleta; devolve o alvo."""
        import os
        import win32con
        import win32gui
        import win32process
        try:
            pid_profit = win32process.GetWindowThreadProcessId(hwnd)[1]
        except TypeError:        # janela simulada em teste
            return win32gui.WindowFromPoint((x, y))
        for _ in range(6):
            sob = win32gui.WindowFromPoint((x, y))
            raiz = win32gui.GetAncestor(sob, win32con.GA_ROOT)
            if not isinstance(raiz, int):      # janela simulada em teste
                return sob
            pid = win32process.GetWindowThreadProcessId(raiz)[1]
            if pid == pid_profit:
                return sob
            estilo = win32gui.GetWindowLong(raiz, win32con.GWL_STYLE)
            com_barra = estilo & win32con.WS_CAPTION == win32con.WS_CAPTION
            if pid != os.getpid() or com_barra:
                raise BoletaBloqueada([
                    "outra janela cobre a boleta: '%s'"
                    % win32gui.GetWindowText(raiz)[:40]])
            win32gui.ShowWindow(raiz, win32con.SW_HIDE)
            time.sleep(0.2)
        raise BoletaBloqueada(["avisos do SMC seguem cobrindo a boleta"])

    def clicar(self, x, y, rotulo=""):
        import ctypes
        import win32gui
        hwnd = win32gui.GetForegroundWindow()
        titulo = win32gui.GetWindowText(hwnd)
        if "Profit" not in titulo:
            raise BoletaBloqueada(
                [f"foreground não é o Profit ('{titulo[:40]}'): sem clique"])
        # os pontos sao da janela; o mouse anda na tela
        esquerda, topo = win32gui.GetWindowRect(hwnd)[:2]
        borda = borda_se_maximizada(hwnd)
        self._liberar_ponto(hwnd, int(x) + esquerda + borda,
                            int(y) + topo + borda)
        ctypes.windll.user32.SetCursorPos(int(x) + esquerda + borda,
                                          int(y) + topo + borda)
        ctypes.windll.user32.mouse_event(0x0002, 0, 0, 0, 0)   # LEFTDOWN
        ctypes.windll.user32.mouse_event(0x0004, 0, 0, 0, 0)   # LEFTUP

    def escrever(self, x, y, texto):
        """Escreve direto no campo sob o ponto, sem teclado nem foco. So em
        campo numerico ou de texto: em outra coisa, nao escreve."""
        import ctypes
        import win32gui
        hwnd = win32gui.GetForegroundWindow()
        if "Profit" not in win32gui.GetWindowText(hwnd):
            raise BoletaBloqueada(["foreground não é o Profit: não escrevo"])
        esquerda, topo = win32gui.GetWindowRect(hwnd)[:2]
        borda = borda_se_maximizada(hwnd)
        campo = self._liberar_ponto(hwnd, int(x) + esquerda + borda,
                                    int(y) + topo + borda)
        classe = win32gui.GetClassName(campo)
        if not any(p in classe for p in ("Spin", "Edit")):
            raise BoletaBloqueada([f"no ponto há '{classe}', não um campo"])
        enviar = ctypes.windll.user32.SendMessageW
        enviar(campo, 0x0100, 0x23, 0)                 # End
        for _ in range(12):
            enviar(campo, 0x0102, 8, 0)                # apaga
        for ch in str(texto):
            enviar(campo, 0x0102, ord(ch), 0)

    def digitar(self, texto):
        import ctypes
        tecla = ctypes.windll.user32.keybd_event
        # Seleciona o que esta no campo (Home, Shift+End) para substituir:
        # sem isto "1" + "3" virava "13" na boleta.
        for vk, flags in ((0x24, 1), (0x24, 3), (0x10, 0), (0x23, 1),
                          (0x23, 3), (0x10, 2)):
            tecla(vk, 0, flags, 0)
        for ch in str(texto):
            vk = ctypes.windll.user32.VkKeyScanW(ord(ch)) & 0xFF
            ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
            ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
