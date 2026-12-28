#!/usr/bin/env python3
"""TESTE DE FUMAÇA DA INTERFACE — abre o programa de verdade e mexe nele.

    python3 tests/fumaca_gui.py            # precisa de tela (ou Xvfb)
    xvfb-run -a python3 tests/fumaca_gui.py

POR QUE ISTO EXISTE
-------------------
A suíte do `run.py` testa LÓGICA sem abrir janela — é rápida e roda em
qualquer lugar. Mas há uma classe inteira de defeito que ela não alcança:
a janela abre, nenhum widget levanta exceção, e mesmo assim o trader não
consegue usar o programa.

Foi assim que se descobriu que 22 dos 101 rótulos da interface não declaravam
cor de texto e, com o CustomTkinter em modo "System" num sistema em MODO CLARO,
saíam quase pretos sobre o fundo escuro do próprio app — invisíveis. Nenhum
teste de lógica pegaria isso. Abrir e OLHAR pegou.

O que este arquivo faz: sobe a janela, percorre as três abas, aplica todas as
escalas de letra, recolhe e abre seções, dispara notificações, salva o plano e
grava um PNG da tela para conferência humana.

Ele NÃO substitui o `run.py` — é o complemento que exige tela.
"""

import os
import sys
import tempfile
import traceback

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

falhas = []


def esperar(app, ms=250):
    """Deixa o Tk escoar os `after()` pendentes antes de conferir a tela.

    Precisa existir por causa do `CTkTabview.set()`: ele agenda um
    `after(100, _grid_forget_all_tabs(exclude_name=...))` que só ESCONDE abas
    e nunca regride a atual. Vários `set()` em sequência deixam a fila cheia
    de limpezas antigas, e a última a disparar esconde a aba que acabou de
    ser escolhida. Não é defeito do app — o app nunca chama `set()`; quem
    troca de aba é o clique, que segue outro caminho. É defeito de um teste
    que pergunta 'está na tela?' antes de a tela ter assentado."""
    fim = [False]
    app.after(ms, lambda: fim.__setitem__(0, True))
    while not fim[0]:
        app.update_idletasks()
        app.update()


def passo(app, nome, fn):
    """Executa um passo e força o Tk a processar tudo antes de seguir."""
    try:
        fn()
        app.update_idletasks()
        app.update()
        print(f"  OK   {nome}")
    except Exception as e:
        falhas.append(f"{nome}: {type(e).__name__}: {e}")
        print(f"  FALHA {nome}: {type(e).__name__}: {e}")
        traceback.print_exc()


def main():
    # Pasta de dados limpa: o teste NUNCA toca no diário real do trader.
    os.environ["HOME"] = tempfile.mkdtemp(prefix="smc_fumaca_")
    # Windows: a pasta de dados vem do APPDATA, nao do HOME. Sem
    # isolar os dois, o teste de fumaca gravava horario e diario
    # no config REAL de Josevan.
    os.environ["APPDATA"] = tempfile.mkdtemp(prefix="smc_fumaca_appdata_")
    os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(
        prefix="smc_fumaca_local_")

    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "main_app", os.path.join(RAIZ, "main_app.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["main_app"] = mod
    spec.loader.exec_module(mod)
    print(f"import OK — v{mod.VERSAO_ATUAL}")

    import customtkinter as ctk
    modo = ctk.get_appearance_mode()
    print(f"modo de aparência: {modo}")
    if modo != "Dark":
        falhas.append(
            f"modo de aparência é '{modo}', não 'Dark' — os rótulos que não "
            "declaram cor de texto ficam invisíveis sobre o fundo escuro do app")

    # LIÇÕES ENVENENADAS, gravadas ANTES de a janela abrir — é assim que elas
    # existem na máquina dele. A lista real de 13/08 tinha uma PERGUNTA na
    # posição 6 ("o que aconteceu com HAPV3 HOJE?"), gravada antes de a trava
    # existir, e ela entrava em toda análise porque as lições vão inteiras
    # para dentro do prompt.
    # As DUAS do WhatsApp (14/08, 10:57 e 10:58) estão gravadas na máquina
    # dele agora: ele mandou a mesma coisa duas vezes porque desconfiou que
    # não tinha pego, e ouviu "aprendido" nas duas. Nunca ia funcionar — o
    # WhatsApp daqui só ENVIA. Elas entram aqui para a faxina ser provada com
    # o app de verdade aberto, e não só na função pura.
    import json as _json
    with open(mod.LICOES_FILE, "w", encoding="utf-8") as f:
        _json.dump(["nunca invente numeros, nunca alucine",
                    "o que aconteceu com HAPV3 HOJE?",
                    "toda vez que eu enviar STATUS pelo whatsapp, por favor, "
                    "envie o status para mim!",
                    "acompanhe o motor,  toda vez que eu enviar STATUS pelo "
                    "whatsapp, por favor, envie o status para mim!",
                    "tira um print e olha o preco atual, nunca forneca "
                    "recomendacoes sem olhar o preco atual"],
                   f, ensure_ascii=False)

    app = mod.SmcQuantApp()
    app.update_idletasks()
    app.update()
    print(f"janela criada — {app.winfo_geometry()}")

    print("\n[faxina das lições que não ensinam nada]")
    restantes = mod.carregar_licoes()
    print(f"       sobraram: {restantes}")
    if any("HAPV3" in l for l in restantes):
        falhas.append("faxina: a pergunta gravada como lição continua lá, "
                      "entrando em toda análise")
        print("  FALHA a pergunta continua gravada como lição")
    elif any("whatsapp" in l.lower() for l in restantes):
        falhas.append("faxina: a lição do WhatsApp continua gravada — ela "
                      "promete um recurso que não existe e entra em toda análise")
        print("  FALHA a lição do WhatsApp continua gravada")
    elif len(restantes) != 2:
        falhas.append(f"faxina: levou lição boa junto — sobrou {restantes}")
        print("  FALHA levou lição boa junto")
    else:
        print("  OK   tirou a pergunta e as duas do WhatsApp, manteve as regras")

    print("\n[widgets que a refatoração da aba Motor precisa ter criado]")
    for attr in ("btn_ligar", "api_entry", "janela_dropdown", "console",
                 "sec_whatsapp", "_var_escala_motor", "txt_chat",
                 "entrada_chat", "entry_max_ctr", "entry_min_ticks",
                 "lbl_escala_ia", "entry_margem", "opt_com_posicao"):
        existe = getattr(app, attr, None) is not None
        print(f"  {'OK  ' if existe else 'FALTA'} {attr}")
        if not existe:
            falhas.append(f"widget ausente: {attr}")

    # AS QUATRO ABAS. Pedido dele em 14/08: "o que for possível e considerado
    # configuração, organize em uma opção chamada Configurações". Se a aba
    # não nascer, tudo o que foi movido para dentro dela some da tela — e
    # some CALADO, sem exceção nenhuma.
    print("\n[abas]")
    abas = list(app.tabview._name_list)
    print(f"       {abas}")
    for esperada in ("⚙️ Motor & WhatsApp", "📊 Plano de Trading", "🐯 TIGER",
                     "🎛️ Configurações", "🧭 Plataformas"):
        if esperada in abas:
            print(f"  OK   {esperada}")
        else:
            falhas.append(f"aba ausente: {esperada}")
            print(f"  FALHA aba ausente: {esperada}")
    for aba in abas:
        passo(app, f"abrir a aba {aba}", lambda a=aba: app.tabview.set(a))
        esperar(app)          # escoa a limpeza atrasada antes da próxima troca

    # O SLIDER DA VELOCIDADE DA FALA PRECISA ESTAR *NA TELA*.
    # Ele existia, com o comando ligado e o valor certo, e nunca apareceu: o
    # `.set()` estava encadeado na construção, `.set()` devolve None, e o
    # `.pack()` nunca aconteceu. Ele escreveu "a velocidade da voz não está
    # disponível para alterar" e estava certo. `winfo_ismapped()` é a única
    # pergunta que separa "o widget existe" de "o widget está na tela".
    print("\n[controles que precisam APARECER, não só existir]")
    app.tabview.set("🎛️ Configurações")
    esperar(app)
    passo(app, "abrir a seção VOZ DA TIGER", app.sec_voz_conteudo.abrir_secao)
    esperar(app)
    for attr, quem in (("sld_vel_voz", "slider da velocidade da fala"),
                       ("lbl_vel_voz", "rótulo do ritmo da fala")):
        w = getattr(app, attr, None)
        if w is None:
            falhas.append(f"widget ausente: {attr} ({quem})")
            print(f"  FALHA {attr} nem existe")
        elif not w.winfo_ismapped():
            falhas.append(f"{attr} existe mas NÃO está na tela ({quem}) — "
                          "faltou pack/grid")
            print(f"  FALHA {attr} existe e não está na tela")
        else:
            print(f"  OK   {quem} visível ({w.winfo_width()}x{w.winfo_height()}px)")
    app.tabview.set("⚙️ Motor & WhatsApp")

    print("\n[tamanho da letra — todas as escalas, ao vivo]")
    for nome, valor in mod.ESCALAS_LETRA.items():
        passo(app, f"escala {nome} ({valor}×)",
              lambda v=valor: app._aplicar_escala_letra(v, avisar=False))
        print(f"       terminal={app.txt_chat.cget('font')} "
              f"console={app.console.cget('font')} "
              f"rótulo={app.lbl_escala_ia.cget('text')!r}")
    passo(app, "botão A＋", lambda: app._escala_por_passo(+1))
    passo(app, "botão A－", lambda: app._escala_por_passo(-1))
    app._aplicar_escala_letra(1.0, avisar=False)

    print("\n[seções recolhíveis]")
    passo(app, "recolher a seção do WhatsApp", app.sec_whatsapp.alternar_secao)
    passo(app, "abrir (é o que o QR code faz)", app.sec_whatsapp.abrir_secao)
    passo(app, "abrir de novo — tem de ser idempotente",
          app.sec_whatsapp.abrir_secao)

    print("\n[notificações na tela]")
    app.notif_var.set(True)
    passo(app, "aviso simples",
          lambda: app._notificar_desktop("Teste", ["linha 1", "linha 2"]))
    passo(app, "aviso com ACATAR / NÃO OPEREI",
          lambda: app._notificar_desktop("Sugestão", ["BUY MESU6"],
                                         sinal_id=123, direcao="BUY"))
    abertas = len([w for w in app._notif_abertas if w.winfo_exists()])
    print(f"       janelas de aviso abertas: {abertas}")
    passo(app, "fechar todas", app._fechar_todas_notificacoes)

    print("\n[plano de trading e dashboard]")
    passo(app, "salvar plano", app.salvar_plano_trading)
    passo(app, "atualizar dashboard", app._atualizar_dashboard)

    # A CONTA DA META, COM O APP DE VERDADE ABERTO.
    # 13/08, 16:01: "o dia encerra às 17:59, como estamos de probabilidade de
    # bater a meta de hoje até lá?" → "não tenho dados suficientes para
    # prever". Tinha todos os dados. Aqui o caminho inteiro é percorrido —
    # plano, diário e horário do pregão — para provar que ele responde em vez
    # de estourar ou devolver vazio.
    print("\n[a conta da meta de hoje]")
    # SEM META CONFIGURADA ele não pode dizer "meta batida". Foi este passo
    # que pegou a afirmação falsa e simpática numa instalação nova.
    sem_meta = app._texto_da_meta_de_hoje()
    if "batida" in sem_meta.lower() and "não configurou" not in sem_meta:
        falhas.append("meta: sem meta configurada, ele disse que a meta foi "
                      f"batida — {sem_meta[:120]}")
        print("  FALHA disse 'meta batida' sem meta configurada")
    else:
        print("  OK   sem meta configurada, ele diz isso em vez de inventar")

    # AGORA COM META E COM DIÁRIO. Aqui a aritmética é exercitada de verdade:
    # meta de US$400 em 2 dias (US$200/dia), duas operações fechadas hoje —
    # uma de +100 e uma de -50 — e o pregão ainda aberto.
    app.plano["meta_alvo"] = 400.0
    app.plano["dias_meta"] = 2
    app.plano["data_inicio"] = mod.datetime.date.today().isoformat()
    app.plano["max_operacoes_dia"] = 10
    # PREGÃO ABERTO DE PROPÓSITO. Com o horário padrão, este teste rodaria de
    # madrugada com o pregão fechado e nunca exercitaria a conta da chance —
    # passaria verde sem ter testado a parte que importa.
    agora = mod.datetime.datetime.now()
    # A JANELA É RELATIVA A AGORA, e não "00:01 até agora+3h". Rodando às 23h,
    # agora+3h vira 02:12 do dia seguinte: com início fixo em 00:01 isso vira
    # um pregão 00:01→02:12 que JÁ FECHOU, e o teste da chance passava batido
    # sem nunca ter exercitado a conta. Abre uma hora atrás, fecha em três.
    abre = (agora - mod.datetime.timedelta(hours=1)).strftime("%H:%M")
    fecha = (agora + mod.datetime.timedelta(hours=3)).strftime("%H:%M")
    mod.salvar_config({"hora_inicio": abre, "hora_fim": fecha},
                      permitir_horario=True)
    print(f"       pregão do teste: {abre} → {fecha} (aberto agora)")
    carimbo = (agora - mod.datetime.timedelta(hours=2)).strftime('%d/%m/%Y %H:%M')
    fim = agora.strftime('%d/%m/%Y %H:%M')
    # conta_id e data_criacao são obrigatórios: sem eles a posição não passa
    # pelos filtros de conta e de ciclo, e o diário sairia vazio — o teste
    # passaria sem ter testado nada.
    conta = mod.conta_ativa_id()
    posicoes = [
        {"id": 901, "conta_id": conta, "status": "FECHADA", "direcao": "BUY",
         "ativo": "MESU6", "contratos": 2, "entry": 7800.0, "pnl_final": 100.0,
         "data_criacao": carimbo, "data_abertura": carimbo,
         "data_fechamento": fim},
        {"id": 902, "conta_id": conta, "status": "FECHADA", "direcao": "SELL",
         "ativo": "MESU6", "contratos": 2, "entry": 7810.0, "pnl_final": -50.0,
         "data_criacao": carimbo, "data_abertura": carimbo,
         "data_fechamento": fim},
    ]
    passo(app, "gravar duas operações fechadas no diário",
          lambda: mod.salvar_posicoes(posicoes))
    fechadas_hoje = len(mod.operacoes_fechadas_hoje())
    print(f"       o diário enxergou {fechadas_hoje} operação(ões) de hoje")
    if fechadas_hoje != 2:
        falhas.append("meta: o diário não enxergou as duas operações gravadas "
                      f"({fechadas_hoje}) — a conta seria feita sobre o vazio")

    texto_meta = app._texto_da_meta_de_hoje()
    if "CHANCE:" not in texto_meta:
        falhas.append("meta: com pregão aberto, meta configurada e duas "
                      "operações fechadas, a conta da chance NÃO saiu — "
                      f"veio: {texto_meta[:200]}")
        print("  FALHA a conta da chance não saiu")
    else:
        print("  OK   a conta da chance saiu")

    for nome, fn in (("texto na tela", app._texto_da_meta_de_hoje),
                     ("versão falada", app._meta_falada),
                     ("números crus", app._numeros_da_meta_de_hoje)):
        try:
            saida = fn()
            if not saida:
                falhas.append(f"meta: {nome} veio vazio")
                print(f"  FALHA {nome} veio vazio")
            else:
                print(f"  OK   {nome}")
                if isinstance(saida, str):
                    for linha in saida.splitlines():
                        print(f"       {linha}")
        except Exception as e:
            falhas.append(f"meta ({nome}): {type(e).__name__}: {e}")
            print(f"  FALHA {nome}: {type(e).__name__}: {e}")
            traceback.print_exc()

    # A TRILHA VEM DEPOIS DA META DE PROPÓSITO: ela configura meta,
    # prazo e diário para exercitar os quadradinhos, e o bloco da meta
    # precisa rodar com o plano VIRGEM para provar que, sem meta
    # configurada, a ferramenta diz isso em vez de inventar 'meta batida'.
    # A TRILHA DOS DIAS PRECISA SER CLICÁVEL — pedido dele em 17/08.
    # "e se eu quiser ficar um dia sem operar? e se for feriado ou final de
    # semana? ajuste isso para que eu consiga clicar ali no quadradinho dos
    # dias e escolher". Antes era texto dentro de um rótulo: não havia onde
    # clicar. Aqui os botões são criados, clicados e conferidos de verdade.
    print("\n[trilha dos dias — tem de dar para CLICAR]")
    app.plano["meta_alvo"] = 3200.0
    app.plano["dias_meta"] = 8
    app.plano["data_inicio"] = (mod.datetime.date.today()
                                - mod.datetime.timedelta(days=3)).isoformat()
    app.plano["dia_ciclo_ancora"] = None
    mod.salvar_plano_da_conta(app.plano)
    # forcar=True: a assinatura do painel não olha o arquivo do plano, então
    # sem isto o desenho é pulado e o teste mediria a tela anterior.
    passo(app, "desenhar a trilha",
          lambda: app._atualizar_dashboard(forcar=True))
    botoes = getattr(app, "_botoes_trilha", [])
    print(f"       quadradinhos na tela: {len(botoes)}")
    if len(botoes) != 8:
        falhas.append(f"trilha: esperava 8 quadradinhos, vieram {len(botoes)}")
    elif not botoes[0].winfo_ismapped():
        falhas.append("trilha: os quadradinhos existem e NÃO estão na tela")
        print("  FALHA os quadradinhos não estão na tela")
    else:
        print(f"  OK   clicáveis e visíveis "
              f"({botoes[0].winfo_width()}x{botoes[0].winfo_height()}px)")

    # O RESULTADO DO DIA, LANÇADO NO DIA CERTO.
    # 17/08, 19:59: "hoje encerrou às 17:59, abriu às 19h, mas antes de fechar
    # eu fiz 54 dólares e incluí no diário, e não está contabilizando". O
    # lançamento tinha caído no pregão da véspera, calado. Aqui o caminho
    # inteiro é percorrido: dia do ciclo -> data -> carimbo -> diário.
    print("\n[lançar o resultado de UM dia — os 54 dólares que sumiram]")
    dia_alvo = 2
    data_alvo = mod.data_do_dia_do_ciclo(app.plano, dia_alvo)
    print(f"       o dia {dia_alvo} do ciclo cai em {data_alvo}")
    if data_alvo is None:
        falhas.append("resultado do dia: não descobri a data do dia 2")
    else:
        alvo_txt = data_alvo.strftime("%d/%m/%Y")
        antes_dia2 = dict(mod.resultados_por_dia()).get(alvo_txt, 0.0)
        passo(app, "lançar US$ +54 no dia 2",
              lambda: mod.lancar_resultado_do_dia(alvo_txt, 54.0))
        depois_dia2 = dict(mod.resultados_por_dia()).get(alvo_txt)
        print(f"       diário do dia {alvo_txt}: {antes_dia2} → {depois_dia2}")
        if depois_dia2 is None or abs(depois_dia2 - (antes_dia2 + 54.0)) > 0.01:
            falhas.append(
                f"resultado do dia: lancei +54 em {alvo_txt} e o diário desse "
                f"pregão ficou {depois_dia2} (era {antes_dia2}) — é o defeito "
                "dos 54 dólares que sumiram")
            print("  FALHA o valor não entrou no pregão pedido")
        else:
            print("  OK   os 54 dólares entraram NO DIA PEDIDO")
        # E precisa APARECER na trilha, senão ele continua sem ver.
        app._atualizar_dashboard(forcar=True)
        esperar(app)
        txt_d2 = app._botoes_trilha[dia_alvo - 1].cget("text")
        print(f"       quadradinho do dia {dia_alvo}: {txt_d2!r}")
        # O ESPERADO É O TOTAL DO DIA, não os 54. O dia 2 é hoje e já carrega
        # as duas operações que o bloco da meta gravou — procurar "54" no
        # texto era a asserção errada, não a conta.
        esperado = f"{(antes_dia2 + 54.0):+,.0f}"
        if esperado not in txt_d2:
            falhas.append(f"trilha: o dia {dia_alvo} não mostra o resultado do "
                          f"dia ({esperado}) — veio {txt_d2!r}")
            print(f"  FALHA o quadradinho não mostra {esperado}")
        else:
            print("  OK   o quadradinho mostra o resultado do dia")

    # O VALOR LANÇADO PRECISA APARECER NO RESULTADO DO DIA.
    # 17/08, 21:29: "lancei, mas não está atualizando lá no relatório, no
    # resultado do dia!!". O lançamento estava no disco e o menu do dia o
    # mostrava; só o dashboard não via, porque data_criacao nascia ANTES do
    # início do ciclo. Este passo percorre o caminho que ele percorreu.
    print("\n[o lançamento tem de chegar no RESULTADO DO DIA]")
    hoje_pregao = mod.data_do_pregao()
    dia_de_hoje = app._computar_stats_plano().get("dia_atual", 1)
    antes_kpi = app._computar_stats_plano().get("resultado_hoje", 0.0)
    _lancado = []
    passo(app, f"lançar US$ +446.89 no dia de HOJE (dia {dia_de_hoje})",
          lambda: _lancado.append(
              mod.lancar_resultado_do_dia(hoje_pregao, 446.89)))
    depois_kpi = app._computar_stats_plano().get("resultado_hoje", 0.0)
    print(f"       Resultado do dia: {antes_kpi:+.2f} → {depois_kpi:+.2f}")
    if abs(depois_kpi - (antes_kpi + 446.89)) > 0.01:
        falhas.append(
            f"RESULTADO DO DIA não subiu com o lançamento: {antes_kpi} → "
            f"{depois_kpi}. É o defeito de 17/08 — o dinheiro fica no disco e "
            "some do relatório.")
        print("  FALHA o KPI do dia não viu o lançamento")
    else:
        print("  OK   o lançamento chegou no Resultado do dia")
    # E precisa estar DENTRO DO CICLO, que é onde ele sumia.
    no_ciclo = [p for p in mod.posicoes_do_ciclo()
                if p.get("origem") == "RESULTADO_DIA"]
    if not no_ciclo:
        falhas.append("o lançamento ficou FORA do ciclo — data_criacao "
                      "nasceu antes do início do ciclo, o defeito de novo")
        print("  FALHA o lançamento está fora do ciclo")
    else:
        print(f"  OK   está dentro do ciclo ({len(no_ciclo)} lançamento(s))")
    # Limpa SÓ o que este passo criou. Apagar todos os lançamentos do dia
    # levaria junto os do bloco anterior quando "hoje" for o mesmo dia — foi
    # exatamente o que quebrou a conferência seguinte na primeira tentativa.
    if _lancado:
        mod.apagar_lancamentos_do_dia(hoje_pregao,
                                      ids=[_lancado[0]["id"]])

    # E O RESGATE DO QUE JÁ ESTAVA QUEBRADO NO DISCO. Consertar o código não
    # devolve o dinheiro que a versão anterior já escondeu.
    print("\n[resgatar lançamento gravado fora do próprio ciclo]")
    conta_id = mod.conta_ativa_id()
    carimbo_velho = mod.carimbo_para_o_pregao(hoje_pregao)
    quebrado = {"id": 424242, "conta_id": conta_id, "origem": "RESULTADO_DIA",
                "direcao": "BUY", "ativo": "LANCAMENTO", "entry": None,
                "stop": None, "tp1": None, "tp2": None, "contratos": 1,
                "vpp": None, "status": "FECHADA", "execucao": "CONFIRMADA",
                "confirmacoes_entrada": 0, "preco_atual": None,
                "pnl_atual": 0.0, "pnl_final": 446.89,
                # A ASSINATURA DO DEFEITO: as três datas iguais ao carimbo.
                "data_criacao": carimbo_velho,
                "data_abertura": carimbo_velho,
                "data_fechamento": carimbo_velho}
    # Ciclo começando DEPOIS do carimbo — foi assim na máquina dele.
    # GUARDA E DEVOLVE o início original: empurrar o ciclo para agora jogaria
    # para fora TODOS os lançamentos feitos nos passos anteriores, e os testes
    # seguintes falhariam por causa do cenário, não por causa do app.
    _ciclo_original = app.plano.get("ciclo_inicio")
    app.plano["ciclo_inicio"] = (mod.datetime.datetime.now()
                                 ).isoformat(timespec="seconds")
    mod.salvar_plano_da_conta(app.plano)
    mod.salvar_posicoes(mod.carregar_posicoes() + [quebrado])
    sumido = dict(mod.resultados_por_dia()).get(hoje_pregao, 0.0)
    print(f"       antes do resgate, o diário de hoje: {sumido}")
    passo(app, "rodar o resgate da abertura",
          app._resgatar_lancamentos_fora_do_ciclo)
    voltou = dict(mod.resultados_por_dia()).get(hoje_pregao, 0.0)
    print(f"       depois do resgate: {voltou}")
    if abs(voltou - (sumido + 446.89)) > 0.01:
        falhas.append(f"resgate: o lançamento escondido não voltou "
                      f"({sumido} → {voltou})")
        print("  FALHA o lançamento escondido não voltou")
    else:
        print("  OK   o dinheiro escondido voltou para o relatório")
    if mod.consertar_lancamentos_fora_do_ciclo():
        falhas.append("resgate: rodar de novo mexeu em algo — não é idempotente")
        print("  FALHA não é idempotente")
    else:
        print("  OK   rodar de novo não mexe em mais nada")
    mod.apagar_lancamentos_do_dia(hoje_pregao, ids=[424242])
    app.plano["ciclo_inicio"] = _ciclo_original
    mod.salvar_plano_da_conta(app.plano)

    # APAGAR O QUE FOI LANÇADO — pedido de 17/08, 21:29: "não tem a opção de
    # desfazer (apagar), adicione por favor". Um valor lançado errado entra na
    # média/dia, no ritmo exigido e na projeção do ciclo inteiro.
    print("\n[apagar o valor lançado — o desfazer que faltava]")
    if data_alvo is not None:
        alvo_txt = data_alvo.strftime("%d/%m/%Y")
        # Segundo lançamento, errado de propósito: é o caso real de errar o
        # valor e querer tirar SÓ ele.
        passo(app, "lançar US$ +900 por engano no mesmo dia",
              lambda: mod.lancar_resultado_do_dia(alvo_txt, 900.0))
        lancados = mod.lancamentos_do_dia(data_alvo)
        print(f"       lançamentos no dia: "
              f"{[p['pnl_final'] for p in lancados]}")
        if len(lancados) != 2:
            falhas.append(f"apagar: esperava 2 lançamentos, vi {len(lancados)}")
        # Apaga SÓ O ÚLTIMO (os +900).
        passo(app, "apagar só o último lançamento",
              lambda: mod.apagar_lancamentos_do_dia(
                  data_alvo, ids=[lancados[-1]["id"]]))
        sobrou = mod.lancamentos_do_dia(data_alvo)
        print(f"       sobrou: {[p['pnl_final'] for p in sobrou]}")
        if [p["pnl_final"] for p in sobrou] != [54.0]:
            falhas.append(f"apagar: apagar o último tirou a coisa errada — "
                          f"sobrou {[p['pnl_final'] for p in sobrou]}")
            print("  FALHA apagou o lançamento errado")
        else:
            print("  OK   apagou só o último e manteve os 54")

        # E O DIÁRIO PRECISA REFLETIR. Apagar da lista e deixar o número na
        # tela seria trocar um defeito por outro.
        no_diario = dict(mod.resultados_por_dia()).get(alvo_txt)
        print(f"       diário do dia depois do apagar: {no_diario}")
        if no_diario is None or abs(no_diario - (antes_dia2 + 54.0)) > 0.01:
            falhas.append(f"apagar: o diário do dia ficou {no_diario} depois "
                          f"de apagar os +900")
            print("  FALHA o diário não voltou")
        else:
            print("  OK   o diário voltou ao valor certo")

        # A TRAVA QUE MAIS IMPORTA: operação REAL não pode ser apagada por um
        # desfazer de lançamento. Sem isto, um clique errado apagaria histórico.
        conta = mod.conta_ativa_id()
        carimbo_real = mod.carimbo_para_o_pregao(alvo_txt)
        real = {"id": 987654321, "conta_id": conta, "origem": "ROBO",
                "status": "FECHADA", "direcao": "BUY", "ativo": "MESU6",
                "contratos": 2, "entry": 7800.0, "pnl_final": 33.0,
                "data_criacao": carimbo_real, "data_abertura": carimbo_real,
                "data_fechamento": carimbo_real}
        todas = mod.carregar_posicoes() + [real]
        mod.salvar_posicoes(todas)
        passo(app, "apagar TODOS os lançamentos do dia",
              lambda: mod.apagar_lancamentos_do_dia(data_alvo))
        sobrevivente = [p for p in mod.carregar_posicoes()
                        if p.get("id") == 987654321]
        if not sobrevivente:
            falhas.append("apagar: o desfazer APAGOU UMA OPERAÇÃO REAL do "
                          "diário — isso é pior que não ter desfazer")
            print("  FALHA apagou operação real do robô")
        elif mod.lancamentos_do_dia(data_alvo):
            falhas.append("apagar: sobrou lançamento depois de apagar todos")
            print("  FALHA não apagou tudo")
        else:
            print("  OK   apagou os lançamentos e NÃO tocou na operação real")

    # PREENCHER UM NÃO PODE APAGAR O OUTRO — 18/08, 14:56.
    # "se preencher um, apaga o outro, tá uma bagunça, parece que um está
    # ligado ao outro". Estava: dizer "hoje é o dia N" reposiciona todo o
    # calendário, e os lançamentos ficavam presos à DATA. Aqui o caminho é
    # percorrido com o app aberto — lança no D1, muda o dia, confere o D1.
    print("\n[mudar o dia do ciclo NÃO pode mexer no que já foi lançado]")
    app.plano["dia_ciclo_ancora"] = None
    mod.salvar_plano_da_conta(app.plano)
    app._atualizar_dashboard(forcar=True)
    d_um = mod.data_do_dia_do_ciclo(app.plano, 1)
    _p1 = []
    passo(app, "lançar US$ +433 no D1",
          lambda: _p1.append(mod.lancar_resultado_do_dia(
              d_um.strftime("%d/%m/%Y"), 433.0)))

    def _valor_do_dia(n):
        d = mod.data_do_dia_do_ciclo(app.plano, n)
        return dict(mod.resultados_por_dia()).get(d.strftime("%d/%m/%Y")) if d else None

    antes_d1 = _valor_do_dia(1)
    dia_agora = app._computar_stats_plano().get("dia_atual", 1)
    novo_dia = dia_agora + 1 if dia_agora < 6 else dia_agora - 1
    print(f"       D1 antes: {antes_d1} · hoje era o dia {dia_agora}")
    passo(app, f"dizer que HOJE é o dia {novo_dia}",
          lambda: app._escolher_dia_do_ciclo(novo_dia))
    depois_d1 = _valor_do_dia(1)
    print(f"       D1 depois: {depois_d1}")
    if depois_d1 != antes_d1:
        falhas.append(
            f"o valor do D1 mudou ao trocar o dia do ciclo ({antes_d1} → "
            f"{depois_d1}) — é o 'preencheu um, apagou o outro' de volta")
        print("  FALHA o lançamento não acompanhou o número do dia")
    else:
        print("  OK   o que estava no D1 continua no D1")
    txt_d1 = app._botoes_trilha[0].cget("text")
    print(f"       quadradinho D1: {txt_d1!r}")
    if "/" not in txt_d1:
        falhas.append(f"o quadradinho não mostra a data — veio {txt_d1!r}")
        print("  FALHA sem a data no quadradinho")
    else:
        print("  OK   o quadradinho mostra a data do dia")
    if _p1:
        mod.apagar_lancamentos_do_dia(
            mod.data_do_dia_do_ciclo(app.plano, 1), ids=[_p1[0]["id"]])
    app.plano["dia_ciclo_ancora"] = None
    mod.salvar_plano_da_conta(app.plano)

    # MARCAR O DIA COMO CONCLUÍDO / NÃO OPEREI — o outro pedido de 17/08.
    print("\n[marcar o dia como concluído ou não operado]")
    passo(app, "marcar o dia 1 como CONCLUÍDO",
          lambda: app._marcar_dia(1, "concluido"))
    if (mod.plano_da_conta_ativa() or {}).get("dias_marcados", {}).get("1") != "concluido":
        falhas.append("marca do dia: 'concluído' não foi gravado em disco")
        print("  FALHA não gravou em disco")
    elif "✅" not in app._botoes_trilha[0].cget("text"):
        falhas.append("marca do dia: marquei concluído e o quadradinho não "
                      f"mostra ✅ — veio {app._botoes_trilha[0].cget('text')!r}")
        print("  FALHA o quadradinho não mudou")
    else:
        print("  OK   marcou, gravou e apareceu na tela")
    passo(app, "marcar o dia 4 como NÃO OPEREI",
          lambda: app._marcar_dia(4, "nao_operei"))
    if "🚪" not in app._botoes_trilha[3].cget("text"):
        falhas.append("marca do dia: 'não operei' não apareceu no quadradinho")
        print("  FALHA 'não operei' não apareceu")
    else:
        print("  OK   'não operei' aparece com marca própria")
    passo(app, "desmarcar o dia 1", lambda: app._marcar_dia(1, None))
    if (mod.plano_da_conta_ativa() or {}).get("dias_marcados", {}).get("1"):
        falhas.append("marca do dia: desmarcar não apagou a marca")
        print("  FALHA desmarcar não funcionou")
    else:
        print("  OK   desmarcar volta o dia para o automático")

    # CLICA NUM DIA DIFERENTE DO ATUAL. Clicar no dia que já está aceso não
    # provaria nada: passaria verde sem o clique ter feito efeito nenhum.
    antes_dia = app._computar_stats_plano().get("dia_atual")
    alvo = 5 if antes_dia != 5 else 3
    passo(app, f"clicar no D{alvo} (hoje estava no D{antes_dia})",
          lambda: app._escolher_dia_do_ciclo(alvo))
    depois = app._computar_stats_plano()
    print(f"       dia antes do clique: {antes_dia} · depois: {depois.get('dia_atual')}")
    if depois.get("dia_atual") != alvo:
        falhas.append(f"trilha: cliquei em D{alvo} e o dia ficou "
                      f"{depois.get('dia_atual')}")
        print("  FALHA o clique não mudou o dia")
    elif not depois.get("dia_manual"):
        falhas.append("trilha: o dia mudou mas não ficou marcado como escolha dele")
    else:
        print("  OK   o clique mandou, e a escolha ficou registrada como dele")

    # GRAVOU EM DISCO? Escolha que morre ao fechar o programa não serve.
    if (mod.plano_da_conta_ativa() or {}).get("dia_ciclo_ancora"):
        print("  OK   a escolha foi gravada no plano em disco")
    else:
        falhas.append("trilha: a escolha do dia não foi gravada em disco")
        print("  FALHA a escolha não foi gravada")

    # CLICAR NO MESMO DIA DESFAZ. Sem isso, um clique errado seria permanente.
    passo(app, f"clicar de novo no D{alvo} (desfazer)",
          lambda: app._escolher_dia_do_ciclo(alvo))
    if app._computar_stats_plano().get("dia_manual"):
        falhas.append("trilha: clicar no dia aceso não voltou ao automático")
        print("  FALHA não voltou para a contagem automática")
    else:
        print("  OK   clicar no dia aceso volta para a contagem automática")


    # ---- MODO AUTÔNOMO: ela acata sozinha, com o app de verdade aberto ----
    # Este é o caminho que manda ordem para a plataforma sem ninguém olhando.
    # Testar só as funções puras não bastaria: o que já quebrou aqui antes foi
    # sempre a costura — `after` na thread errada, dashboard que não redesenha,
    # decisão que não chega ao disco. Roda em MODO TESTE (tv_dry_var), então
    # nada sai para lugar nenhum.
    print("\n[modo autônomo — acatar sem ninguém clicar]")
    app.tv_auto_var.set(True)
    app.tv_dry_var.set(True)
    if not app._modo_autonomo():
        falhas.append("modo autônomo não liga nem com a automação marcada")
        print("  FALHA _modo_autonomo() continua False")
    else:
        print("  OK   automação ligada = modo autônomo ligado")

    sid = mod.registrar_novo_sinal_log("BUY", 7732.50, 7722.50, 7752.50,
                                       7762.50, "MESU6")
    antes_pos = len(mod.carregar_posicoes())
    passo(app, "acatar sozinha (2 contratos)",
          lambda: app._acatar_sozinha(sid, "BUY", "MESU6", 2))
    esperar(app, 600)
    depois = mod.carregar_posicoes()
    nova = [p for p in depois if p.get("sinal_id") == sid]
    if len(depois) != antes_pos + 1 or not nova:
        falhas.append("o modo autônomo não abriu a posição no diário")
        print(f"  FALHA posições: {antes_pos} -> {len(depois)}")
    else:
        print(f"  OK   posição registrada: {nova[0]['direcao']} "
              f"{nova[0]['ativo']} @ {nova[0]['entry']} ({nova[0]['status']})")
    decisao = next((s.get("decisao") for s in mod.carregar_sinais_log()
                    if s["id"] == sid), None)
    if decisao != "ACATOU_COMPRA":
        falhas.append(f"a decisão do sinal ficou {decisao!r}, não ACATOU_COMPRA")
        print(f"  FALHA decisão gravada: {decisao!r}")
    else:
        print("  OK   a decisão ACATOU_COMPRA foi gravada sozinha")

    # ZERO CONTRATO É "HOJE NÃO" — nunca "envia um".
    sid2 = mod.registrar_novo_sinal_log("SELL", 7732.50, 7742.50, 7712.50,
                                        7702.50, "MESU6")
    antes2 = len(mod.carregar_posicoes())
    passo(app, "tentar acatar com ZERO contrato",
          lambda: app._acatar_sozinha(sid2, "SELL", "MESU6", 0,
                                      "drawdown do dia consumido"))
    esperar(app, 400)
    if len(mod.carregar_posicoes()) != antes2:
        falhas.append("abriu posição com zero contrato dimensionado")
        print("  FALHA operou com 0 contrato")
    else:
        print("  OK   zero contrato não virou ordem")

    # DESLIGAR A AUTOMAÇÃO VOLTA A ESPERAR O ACATAR.
    app.tv_auto_var.set(False)
    sid3 = mod.registrar_novo_sinal_log("BUY", 7732.50, 7722.50, 7752.50,
                                        7762.50, "MESU6")
    antes3 = len(mod.carregar_posicoes())
    passo(app, "com a automação desligada, não acatar sozinha",
          lambda: app._acatar_sozinha(sid3, "BUY", "MESU6", 2))
    esperar(app, 400)
    if len(mod.carregar_posicoes()) != antes3:
        falhas.append("operou sozinha com a automação DESLIGADA")
        print("  FALHA operou com a automação desligada")
    else:
        print("  OK   automação desligada = ninguém opera sozinho")

    destino = os.path.join(tempfile.gettempdir(), "smc_fumaca.png")
    try:
        from PIL import ImageGrab
        tela = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
        tela.save(destino)
        print(f"\nprint da tela: {destino}  (abra e confira se dá para LER tudo)")
    except Exception as e:
        print(f"\n(print da tela não saiu: {e})")

    app.destroy()

    print("\n" + "=" * 60)
    if falhas:
        print(f"FALHOU — {len(falhas)} problema(s):")
        for f in falhas:
            print(f"  • {f}")
        return 1
    print("TUDO OK — a interface abriu, respondeu e fechou.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        print("\nSem tela? Rode com:  xvfb-run -a python3 tests/fumaca_gui.py")
        sys.exit(1)
