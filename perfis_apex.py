#!/usr/bin/env python3
"""Perfis de conta Apex para o Plano de Trading do SMC Quant Pro.

Tabela de referência (valores oficiais da linha atual da Apex, conferidos
em 11/12/2026 com o print do 25K Intraday Trail e as fontes oficiais):
    workspace/your_files/apex-perfis-gestao-risco/perfis-apex-gestao-risco.xlsx

O QUE ISTO FAZ E O QUE NÃO FAZ
------------------------------
Isto é DADO + uma função pura. Selecionar a modalidade carrega os padrões
do perfil nos campos editáveis do plano (margem, meta, drawdown, risco por
trade, teto de contratos, pausa após stops, máximo de operações por dia) e
nada mais. Tudo continua editável na tela e só vira regra quando o trader
clica em "Salvar Plano".

Isto NÃO muda o motor de execução e NÃO envia ordem nenhuma. O perfil
NUNCA impõe o modo de execução: o modo é escolha do trader, por conta,
no campo "modo_execucao" do plano ("automatico" ou "sugestao"). Conta
em "sugestao" só sugere; em "automatico" o motor se comporta como
antes. Aplicar um perfil nunca muda o modo escolhido.

MAPEAMENTOS QUE PRECISAM ESTAR EXPLÍCITOS
------------------------------------------
1) `max_contratos` do plano conta CONTRATOS DO ATIVO OPERADO. A mesa opera
   micro (MES/MNQ), então o teto carregado é o teto MICRO do perfil. O teto
   mini fica guardado no perfil (`max_mini`) e aparece no rótulo da tela:
   se um dia operar mini (ES/NQ), ajuste o teto para o valor mini.
2) O plano NÃO tem campo próprio de "stop do dia": o freio do dia é o
   `drawdown_maximo` (ver `freio_de_sugestoes`). O `stop_dia_usd` do perfil
   (30% do drawdown, da aba Gestao_Risco) é SUGESTÃO informativa, mostrada
   no rótulo, e não vira trava nova. O mesmo vale para `alvo_diario_usd`
   (25% da meta): orientação de proteção, não trava.
3) `risco_pct` do plano é % DA MARGEM. O risco por trade da planilha é
   10% DO DRAWDOWN em US$, então o percentual carregado é
   (10% do drawdown / capital) * 100. Ex.: 25K -> US$100 / US$25.000 = 0,4%.
4) Na PA, os valores carregados são os do NÍVEL 1 da escala (o nível em que
   a conta começa). A aba Perfis_Apex da planilha traz, para a PA, o teto
   MÁXIMO da escala, e a aba PA_Escala traz o nível 1 — carregar o máximo
   estouraria o teto do primeiro dia. A escala completa fica em `niveis_pa`.
5) Taxas de ativação (levantamento no site oficial em 11/12/2026):
   Intraday Trail padrão US$115/119/139/155 (25K/50K/100K/150K);
   EOD Trail padrão US$149 em todos os tamanhos. Instant não tem taxa de
   ativação (conta direta) e PA já foi ativada (taxa 0).
"""

import unicodedata

# Padrões de gestão da aba Gestao_Risco da planilha (editáveis lá; aqui são
# os padrões que o perfil carrega — o trader pode mudar conta a conta).
RISCO_TRADE_PCT_DRAWDOWN = 0.10
STOP_DIA_PCT_DRAWDOWN = 0.30
ALVO_DIARIO_PCT_META = 0.25
PAUSA_MAX_STOPS_SEGUIDOS = 2
PAUSA_COOLDOWN_MIN = 30
MAX_OPERACOES_DIA = 6

SEM_PERFIL_APEX = "Sem perfil Apex"

# Cada perfil: valores da aba Perfis_Apex (avaliação/Instant) ou do nível 1
# da aba PA_Escala (PA). "meta" None na PA: não há meta de aprovação.
PERFIS_APEX = {
    "25k-intraday": {
        "nome": "25K Intraday Trail", "fase": "avaliacao",
        "capital": 25000, "meta": 1500, "drawdown": 1000,
        "trailing": "intraday", "limite_diario": None,
        "max_mini": 4, "max_micro": 40, "dias_minimos": 1,
        "prazo": "30 dias, sem reset",
        "consistencia": "Sem consistência na avaliação",
        "taxa_ativacao": 115, "piso_inicial": 24000,
    },
    "50k-intraday": {
        "nome": "50K Intraday Trail", "fase": "avaliacao",
        "capital": 50000, "meta": 3000, "drawdown": 2000,
        "trailing": "intraday", "limite_diario": None,
        "max_mini": 6, "max_micro": 60, "dias_minimos": 1,
        "prazo": "30 dias, sem reset",
        "consistencia": "Sem consistência na avaliação",
        "taxa_ativacao": 119, "piso_inicial": 48000,
    },
    "100k-intraday": {
        "nome": "100K Intraday Trail", "fase": "avaliacao",
        "capital": 100000, "meta": 6000, "drawdown": 3000,
        "trailing": "intraday", "limite_diario": None,
        "max_mini": 8, "max_micro": 80, "dias_minimos": 1,
        "prazo": "30 dias, sem reset",
        "consistencia": "Sem consistência na avaliação",
        "taxa_ativacao": 139, "piso_inicial": 97000,
    },
    "150k-intraday": {
        "nome": "150K Intraday Trail", "fase": "avaliacao",
        "capital": 150000, "meta": 9000, "drawdown": 4000,
        "trailing": "intraday", "limite_diario": None,
        "max_mini": 12, "max_micro": 120, "dias_minimos": 1,
        "prazo": "30 dias, sem reset",
        "consistencia": "Sem consistência na avaliação",
        "taxa_ativacao": 155, "piso_inicial": 146000,
    },
    "25k-eod": {
        "nome": "25K EOD Trail", "fase": "avaliacao",
        "capital": 25000, "meta": 1500, "drawdown": 1000,
        "trailing": "eod", "limite_diario": 500,
        "max_mini": 4, "max_micro": 40, "dias_minimos": 1,
        "prazo": "30 dias, sem reset",
        "consistencia": "Sem consistência na avaliação",
        "taxa_ativacao": 149, "piso_inicial": 24000,
    },
    "50k-eod": {
        "nome": "50K EOD Trail", "fase": "avaliacao",
        "capital": 50000, "meta": 3000, "drawdown": 2000,
        "trailing": "eod", "limite_diario": 1000,
        "max_mini": 6, "max_micro": 60, "dias_minimos": 1,
        "prazo": "30 dias, sem reset",
        "consistencia": "Sem consistência na avaliação",
        "taxa_ativacao": 149, "piso_inicial": 48000,
    },
    "100k-eod": {
        "nome": "100K EOD Trail", "fase": "avaliacao",
        "capital": 100000, "meta": 6000, "drawdown": 3000,
        "trailing": "eod", "limite_diario": 1500,
        "max_mini": 8, "max_micro": 80, "dias_minimos": 1,
        "prazo": "30 dias, sem reset",
        "consistencia": "Sem consistência na avaliação",
        "taxa_ativacao": 149, "piso_inicial": 97000,
    },
    "150k-eod": {
        "nome": "150K EOD Trail", "fase": "avaliacao",
        "capital": 150000, "meta": 9000, "drawdown": 4000,
        "trailing": "eod", "limite_diario": 2000,
        "max_mini": 12, "max_micro": 120, "dias_minimos": 1,
        "prazo": "30 dias, sem reset",
        "consistencia": "Sem consistência na avaliação",
        "taxa_ativacao": 149, "piso_inicial": 146000,
    },
    "50k-instant": {
        "nome": "50K Instant Funding", "fase": "instant",
        "capital": 50000, "meta": 4500, "drawdown": 1500,
        "trailing": "intraday", "limite_diario": 1000,
        "max_mini": 3, "max_micro": 30, "dias_minimos": 2,
        "prazo": "Sem avaliação, tempo limitado",
        "consistencia": "55% (meta de US$4.500 antes do 1º saque, "
                         "US$3.000 entre saques; limite diário rígido)",
        "taxa_ativacao": None, "piso_inicial": 48500,
    },
    "25k-pa": {
        "nome": "25K PA", "fase": "pa",
        "capital": 25000, "meta": None, "drawdown": 1000,
        "trailing": "mesmo tipo da avaliação, trava em capital + 100",
        "limite_diario": 500,
        "max_mini": 1, "max_micro": 10, "dias_minimos": 5,
        "prazo": "Ativar em até 7 dias após passar",
        "consistencia": "50% (dia qualificado: US$100 ou mais; até 6 saques)",
        "taxa_ativacao": 0, "piso_inicial": 24000,
        "niveis_pa": [
            {"lucro_min": 0, "mini": 1, "dll": 500},
            {"lucro_min": 1000, "mini": 2, "dll": 500},
            {"lucro_min": 2000, "mini": 2, "dll": 1250},
        ],
    },
    "50k-pa": {
        "nome": "50K PA", "fase": "pa",
        "capital": 50000, "meta": None, "drawdown": 2000,
        "trailing": "mesmo tipo da avaliação, trava em capital + 100",
        "limite_diario": 1000,
        "max_mini": 2, "max_micro": 20, "dias_minimos": 5,
        "prazo": "Ativar em até 7 dias após passar",
        "consistencia": "50% (dia qualificado: US$250 no EOD, US$200 no "
                         "Intraday; até 6 saques)",
        "taxa_ativacao": 0, "piso_inicial": 48000,
        "niveis_pa": [
            {"lucro_min": 0, "mini": 2, "dll": 1000},
            {"lucro_min": 1500, "mini": 3, "dll": 1000},
            {"lucro_min": 3000, "mini": 4, "dll": 2000},
            {"lucro_min": 6000, "mini": 4, "dll": 3000},
        ],
    },
    "100k-pa": {
        "nome": "100K PA", "fase": "pa",
        "capital": 100000, "meta": None, "drawdown": 3000,
        "trailing": "mesmo tipo da avaliação, trava em capital + 100",
        "limite_diario": 1750,
        "max_mini": 3, "max_micro": 30, "dias_minimos": 5,
        "prazo": "Ativar em até 7 dias após passar",
        "consistencia": "50% (dia qualificado: US$300 no EOD, US$250 no "
                         "Intraday; até 6 saques)",
        "taxa_ativacao": 0, "piso_inicial": 97000,
        "niveis_pa": [
            {"lucro_min": 0, "mini": 3, "dll": 1750},
            {"lucro_min": 2000, "mini": 4, "dll": 1750},
            {"lucro_min": 3000, "mini": 5, "dll": 1750},
            {"lucro_min": 5000, "mini": 6, "dll": 2500},
            {"lucro_min": 10000, "mini": 6, "dll": 3500},
        ],
    },
    "150k-pa": {
        "nome": "150K PA", "fase": "pa",
        "capital": 150000, "meta": None, "drawdown": 4000,
        "trailing": "mesmo tipo da avaliação, trava em capital + 100",
        "limite_diario": 2500,
        "max_mini": 4, "max_micro": 40, "dias_minimos": 5,
        "prazo": "Ativar em até 7 dias após passar",
        "consistencia": "50% (dia qualificado: US$350 no EOD, US$300 no "
                         "Intraday; até 6 saques)",
        "taxa_ativacao": 0, "piso_inicial": 146000,
        "niveis_pa": [
            {"lucro_min": 0, "mini": 4, "dll": 2500},
            {"lucro_min": 2000, "mini": 5, "dll": 2500},
            {"lucro_min": 3000, "mini": 7, "dll": 2500},
            {"lucro_min": 5000, "mini": 10, "dll": 3000},
            {"lucro_min": 10000, "mini": 10, "dll": 4000},
        ],
    },
}

# Ordem do menu: avaliação Intraday, avaliação EOD, Instant, PA.
ORDEM_PERFIS = [
    "25k-intraday", "50k-intraday", "100k-intraday", "150k-intraday",
    "25k-eod", "50k-eod", "100k-eod", "150k-eod",
    "50k-instant",
    "25k-pa", "50k-pa", "100k-pa", "150k-pa",
]


def listar_perfis_apex():
    """[(id, nome)] na ordem do menu, para o OptionMenu do Plano."""
    return [(pid, PERFIS_APEX[pid]["nome"]) for pid in ORDEM_PERFIS]


def obter_perfil_apex(perfil_id):
    """Cópia do perfil, ou None se o id não existir. Nunca devolve o original."""
    perfil = PERFIS_APEX.get(perfil_id or "")
    if perfil is None:
        return None
    copia = dict(perfil)
    if "niveis_pa" in copia:
        copia["niveis_pa"] = [dict(n) for n in copia["niveis_pa"]]
    return copia


def risco_trade_usd(perfil):
    """Risco máximo por trade do perfil: 10% do drawdown (aba Gestao_Risco)."""
    return round(RISCO_TRADE_PCT_DRAWDOWN * float(perfil["drawdown"]))


def stop_dia_usd(perfil):
    """Stop do dia SUGERIDO: 30% do drawdown. Informativo, não é trava nova."""
    return round(STOP_DIA_PCT_DRAWDOWN * float(perfil["drawdown"]))


def alvo_diario_usd(perfil):
    """Alvo diário de proteção: 25% da meta. None na PA (sem meta)."""
    if perfil.get("meta") is None:
        return None
    return round(ALVO_DIARIO_PCT_META * float(perfil["meta"]))


def modo_execucao_e_sugestao(plano):
    """A conta está em modo 'Sugestão'? Só o trader decide, por conta.

    O perfil Apex NÃO entra aqui: aplicar um perfil nunca muda o modo de
    execução. Padrão (campo ausente) é "automatico", o comportamento de
    antes da modalidade Apex. Aceita "Sugestão" com acento (texto do menu)
    e "sugestao" sem acento (valor gravado).
    """
    valor = str((plano or {}).get("modo_execucao", "automatico")).strip().lower()
    valor = "".join(c for c in unicodedata.normalize("NFKD", valor)
                    if not unicodedata.combining(c))
    return valor == "sugestao"


def aplicar_perfil_apex(plano, perfil_id):
    """Devolve um NOVO plano com os padrões do perfil carregados.

    Não altera o plano recebido. Campos que o perfil NÃO toca (R:R mínimo,
    probabilidade mínima, timeframe, perseguir meta, etc.) ficam exatamente
    como estavam — editar depois continua valendo, o perfil só preenche os
    padrões. Perfil desconhecido devolve cópia inalterada.
    """
    novo = dict(plano or {})
    perfil = obter_perfil_apex(perfil_id)
    if perfil is None:
        return novo
    novo["perfil_apex"] = perfil_id
    novo["margem"] = perfil["capital"]
    novo["meta_alvo"] = perfil["meta"] if perfil["meta"] is not None else 0
    novo["drawdown_maximo"] = perfil["drawdown"]
    # risco_pct é % da margem: (10% do drawdown / capital) * 100.
    novo["risco_pct"] = round(
        100.0 * risco_trade_usd(perfil) / float(perfil["capital"]), 4)
    # Teto em MICRO: o plano conta contratos do ativo operado e a mesa opera
    # micro (MES/MNQ). O teto mini fica no perfil e no rótulo da tela.
    novo["max_contratos"] = perfil["max_micro"]
    novo["max_stops_seguidos"] = PAUSA_MAX_STOPS_SEGUIDOS
    novo["cooldown_stop_min"] = PAUSA_COOLDOWN_MIN
    novo["max_operacoes_dia"] = MAX_OPERACOES_DIA
    return novo


def rotulo_perfil_apex(perfil_id):
    """Texto de uma linha para a tela: limites do perfil."""
    perfil = obter_perfil_apex(perfil_id)
    if perfil is None:
        return "Sem perfil Apex — execução conforme o interruptor da Tradovate."
    meta = (f"US$ {perfil['meta']:,.0f}" if perfil["meta"] is not None
            else "sem meta (PA)")
    dll = (f"US$ {perfil['limite_diario']:,.0f}" if perfil["limite_diario"]
           else "sem limite diário da Apex")
    return (
        f"{perfil['nome']}: capital US$ {perfil['capital']:,.0f} · meta {meta} · "
        f"drawdown US$ {perfil['drawdown']:,.0f} · {dll} · "
        f"teto {perfil['max_mini']} mini / {perfil['max_micro']} micro · "
        f"risco/trade US$ {risco_trade_usd(perfil):,.0f} · "
        f"stop do dia sugerido US$ {stop_dia_usd(perfil):,.0f} · "
        f"modo de execução: escolha do trader no Plano de Trading"
    )
