# Relatório Muse, SMC Quant Pro, até 24/12/2026

Relatório honesto pedido por Josevan em 24/12/2026 às 00:21, para o Claude encontrar tudo no branch feature/update-v2-85. Projeto começou com o Claude, veio para o Muse e, nas palavras dele, o Muse se perdeu em 23/12. Este relatório não esconde erro e não infla teste.

## Estado atual, 24/12/2026 por volta de 00:26, America/Sao_Paulo

- Windows é a frente principal, pasta C:\SMC_QUANT_PRO, branch feature/update-v2-85.
- Conta ativa legacy 25k aprovada, vinculada ao final 0030, perfil 25k-pa, modo de execução automático, automação Tradovate ligada, modo teste desligado, múltiplas contas desligado, cancelar na plataforma quando o cenário morre desligado, como Josevan deixou. Nenhum toggle foi mudado nesta reversão.
- Posição lida zerada no DOM, diário sem aberta ou pendente, CAPITAL US$25.000, trailing restante US$1.500 lidos antes do restart.
- Restart flat entregue com janela principal em primeiro plano provada às 00:25:37, auxiliares ocultas. Licença voltou para tela de ativação na subida e liberou, janela principal nasceu às 00:24:49. Não tocar na licença sem ordem dele.
- Ciclo vivo às 00:26:05, CDP sem foco, timeframe 5m detectado, ATR 3,47 pontos válido até 00:40, leitura BUY descartada por mesmo setup já sugerido, qualidade, sem popup de acatar e sem exigir módulo de ordens. WhatsApp conectado.
- Não declarar destravado para envio real até um ciclo completo gerar sugestão aprovada com tamanho e seguir caminho autônomo até a porta de saída, ou enviar com ID provado, com Josevan acompanhando a primeira ordem real.

## O que quebrou em 23/12, gate a gate

A madrugada de 22 para 23/12 operou no código antigo. Depois das atualizações da manhã, nós em cadeia bloquearam a conta nova e, à noite, a legacy 25k:

1. Incerto de cancelamento manual congelando entradas. Causa provada, cancelamento pelo app não passava IDs explícitos e a confirmação de zero nunca reconciliava registro já cancelado. Correção f61fc90 ficou.
2. Restart com licença revogada e app fora do ar até reabrir visível. Janelas auxiliares do Tk expostas ao trazer para frente. Correções 2c09f30, 6c59f97 e 67237e4 ficaram.
3. Duas quedas nativas pelo dump periódico de threads do lançador a cada 45 segundos, e ATR aquecendo a cada reabertura matando leitura calibrada. Correção dd5c42e ficou.
4. Kelly anunciando tamanho menor e enviando maior, geometria executada rearmando, uma leitura contrária cancelando pendente viva. Correções 974ae1b, c59fac5 e 12708c5 ficaram, com virada exigindo 2 confirmações para cancelar pendente.
5. Freio contando tentativas das duas contas e matando 28 leituras calibradas na Instant, parser de CAPITAL pegando número errado. Correção bea07d9 ficou.
6. Preço repetido falso suspendendo sugestão com captura nova, MESH2027 tratado como outro ativo. Correção 809fd45 ficou.
7. Fôlego lido no ciclo e perdido no gate de envio, sizing recalculando zero às 22:47 e 22:59, card EXECUTANDO falso. Correção 0705f03 ficou na parte de fôlego, sizing transparente e card honesto.
8. Endurecimento errado em 0705f03: contador de ordens passou a devolver ilegível sem linha de ordem no DOM e o gate antigo de leitura passou a barrar todo envio sem módulo Orders, às 23:51 e 23:59. Sempre funcionou sem módulo, ordens saíram em 23/12 às 09:16, 12:57, 13:19, 13:36 e 14:09 sem ele. Revertido em 24/12: ordens desconhecidas sem módulo viram aviso quando posição está zerada e diário limpo, bloqueio só com prova positiva de posição ou pendente viva conflitante, conta divergente positiva, fôlego ausente ou sizing zero.
9. Popup de acatar com automação ligada, acatar clicado sem executar, direção vinda do botão invertendo SELL para BUY e R:R combinado 1:0.00. Correção 328ab40 ficou: automação ligada nunca pede acatar, botão único na direção do sinal, recusa com causa.
10. Conta ilegível ou sem vínculo virando trava dura em 0705f03. Revertido em 24/12: só divergência positiva de conta bloqueia, com os dois finais nomeados.

## Ordens na própria plataforma, sem módulo Orders

Exemplo de Josevan em 24/12 às 00:14: barra superior verde Comprar 4 MESH7 STP em 7464.25, Suspenso, marcadores X com quantidade 4 nos preços do gráfico e contagens no DOM, contra barra vermelha Vender 4 MESH7 LMT em 7460.25, Cancelado, sem marcador e DOM 0(0).

Prova no DOM real em 24/12 por volta de 00:15: aba Tradovate MEU OPERADOR 5M, posição 0 legível, Chamado do pedido presente, Sair em Mkt & Cxl presente, nenhuma barra de ordem, nenhum marcador X em texto, nenhuma contagem DOM em texto, gráfico em canvas. Ou seja, sem ordem viva a tela não mostra marcador, e isso basta com posição 0 e diário limpo para não bloquear. Implementado interpretar_barra_ordem e leitura da barra no contador: Suspenso, Funcionando, Aceito e Pendente contam como pendente viva, Cancelado, Preenchido, Rejeitado e Expirado não contam. Marcadores X do gráfico são canvas e não foram provados legíveis por DOM, não inventar essa leitura.

Cancelamento continua exatamente Sair em Mkt & Cxl, como sempre foi.

## Testes, o que provaram e o que não provaram

Testes de unidade e ensaio sem enviar provaram peças isoladas: chat determinístico, ATR, Kelly, freio por conta, parser de CAPITAL, preço repetido, fôlego no gate, sizing transparente, autônomo sem popup, barra da plataforma e gate sem módulo. Ensaio de 24/12 com DOM real: posição 0, ordens desconhecidas sem módulo, gate liberou os cenários reais das 23:51, SELL 4 contratos, e 23:59, BUY 5 contratos, com aviso honesto, e bloqueou pendente viva provada nomeando a ordem.

Nunca foi provado hoje, zero vez, sugestão nascendo na conta nova com CDP, timeframe, ATR fresco, freio por conta, fôlego e tamanho juntos no mesmo ciclo até envio com ID. Suíte completa não concluiu em 23/12, coleta travou em execuções e 3 erros pré existentes ficaram sem aprovação naquela rodada. Não declarar suíte completa aprovada sem rodar inteira fora do pregão.

Regra de aceitação escrita em AGENTES_COORDENACAO.md, commit 8b305e9: nenhuma entrega declarada destravada sem ciclo vivo completo na conta ativa gerando sugestão ou caindo só por qualidade, com todos os gates provados no mesmo ciclo. Se um gate falhar, nomear o gate e não usar a palavra destravado.

## Riscos e pendências conhecidos

- Primeira ordem real depois da reversão só com Josevan acompanhando, conferindo conta final 0030, ID, stop, alvo e bracket.
- Cancelar na plataforma desligado: ordem velha de cenário morto pode continuar viva, executar fora do contexto e barrar a próxima entrada. Recomendado ligar, decisão dele, não ligado por conta própria.
- Visão: Gemini bateu cota em modelos em 23/12 e 24/12, OpenRouter devolveu limite e timeout em episódio anterior, IA local é reserva degradada, não igual.
- Licença volta para ativação em restart com frequência, não contornar, entregar tela em primeiro plano.
- Paridade Mac pendente. Josevan pediu só branch nesta entrega, não copiar para o Mac sem ordem dele. Mac estava congelado desde 18/12 e intermitente inacessível, Windows é a frente principal.
- Divergência antiga de 20/12 23:10 SELL 7368.5 e PENDENTE antiga de 09/12 seguem para reconciliar com evidência da plataforma.
- WhatsApp ACATAR teve falhas históricas, caminho do acatar foi corrigido em direção e recusa, provar ao vivo com ele acompanhando.

## Commits, do início do repositório até hoje

A tabela abaixo é gerada do git log deste branch, com hash, data, título e arquivos. Commits anteriores a dezembro são a base que veio do trabalho com o Claude e do próprio Josevan. A partir de 03/12 é o período com Muse, com implementações grandes em 20 a 22/12 entrando principalmente no commit fef9657 de 22/12 e nos commits de 23 e 24/12.


| Hash | Data | Título | Arquivos principais |
|---|---|---|---|
| de51273 | 2026-09-30 19:42 | feat: atualiza SMC Quant Pro para v2.85.0 | .DS_Store, ABRIR_PAINEL_LICENCAS.command, ABRIR_SMC_QUANT_PRO.command, CRIAR_APP.command, DESBLOQUEAR_MAC.txt, ENTREGA_AO_CLIENTE.md, INSTALAR_MAC.command, INSTALAR_NO_MAC.md |
| dabbc1e | 2026-09-30 19:42 | docs: adiciona notas de release da atualizacao v2.85.0 | CHANGELOG.md |
| 33b7047 | 2026-09-30 19:44 | chore: ignora arquivos locais e remove .DS_Store | .DS_Store, .gitignore |
| fbe7887 | 2026-09-30 20:09 | feat: adiciona agente de monitoramento do SMC Quant Pro | .gitignore, AGENT_CONTEXT_SMC_QUANT_PRO.md, agent_monitor.py |
| d862bec | 2026-11-17 10:10 | feat(v2.86.0): superinteligencia institucional, blindagem zero-devolucao, multicontas e coerencia IA | ABRIR_PAINEL_LICENCAS.bat, ABRIR_SMC_QUANT_PRO.bat, COMPILAR.md, GERAR_INSTALADOR_WINDOWS.bat, INSTALAR_WINDOWS.bat, LEIA-ME_WINDOWS.txt, SMC_Quant_Pro.spec, SMC_Quant_Pro_MAC.spec |
| de65db1 | 2026-11-17 11:32 | feat(v2.86.0): agente autocorretivo real, memoria evolutiva contrafactual, travas anti-alucinacao e fix main_app:30086 | agent_monitor.py, main_app.py, market_regime.py, news_trading.py, tests/test_demandas_v285_institucional.py, tiger_predictive.py |
| 5937a00 | 2026-11-17 18:41 | feat(sniper-500): refinamento OTE, front-run anti-perdida, despertar 0s, SMT divergence, VWAP bands, Kelly anti-quebra e runner 70/30 | main_app.py, market_regime.py, tests/test_demandas_v285_institucional.py, tiger_predictive.py |
| b8981d0 | 2026-11-18 08:52 | fix(execucao-sniper): escudo anti-stop imediato, calibracao OTE por orcamento, pausa anti-violina e respiro do trailing | main_app.py, tests/test_demandas_v285_institucional.py, tiger_predictive.py |
| 6fa715f | 2026-11-18 09:49 | fix(mnq-vs-nq-e-fita): sincroniza ticket com grafico/fita (MNQZ6), corrige FixedDataTable da fita e status do motor no OpenRouter | main_app.py, tradovate_auto.py, tradovate_stream.py |
| c642fda | 2026-11-24 12:59 | fix(cota): 404 estrito, cota diaria suspende analise, carrega modelos mortos corretamente | main_app.py, tests/test_cota_e_modelos.py |
| 816630e | 2026-11-24 13:35 | fix(visao-e-py313): importa Tuple no tiger_predictive, fallback OpenRouter Visao gratuito, censura seta e print atomico | main_app.py, tests/test_cota_e_modelos.py, tiger_predictive.py |
| a4fd041 | 2026-12-03 20:23 | fix(visao-execucao): nucleo OpenRouter Visao compartilhado, imagem por caminho/None, backoff 429; calibracao stop/TP sem stop sintetico, faixa dinamica por ATR e deteccao de Account Id na Tradovate; testes 25-nov e 02-dez | main_app.py, tests/test_cota_e_modelos.py, tiger_predictive.py, tradovate_auto.py |
| dd26841 | 2026-12-03 20:26 | docs: coordenacao entre agentes Muse/Claude/Antigravity, branches e regras de sincronizacao | AGENTES_COORDENACAO.md |
| b4abda4 | 2026-12-03 20:43 | fix(diagnostico-muse): corrige 7 falhas da suite (2029 testes) e documenta diagnostico | AGENTES_COORDENACAO.md, main_app.py, tests/test_cota_e_modelos.py, tests/test_motor.py, tests/test_replay_nao_engole_sugestao.py |
| 3d263d5 | 2026-12-03 20:46 | fix(monitor): agenda agent_monitor a cada 60s via LaunchAgent, Gemini opcional, frescor do estado do app e fim do falso positivo error_signals | AGENTES_COORDENACAO.md, agent_monitor.py |
| 0f9de9c | 2026-12-03 20:54 | docs: autorizacao permanente de merge/restart e branches do Claude vistas no remoto | AGENTES_COORDENACAO.md |
| 7c28c3c | 2026-12-03 22:59 | Mitigacao de stops + observabilidade do ACATAR (03/12) | main_app.py, motor/index.js, tests/test_acatar_whatsapp.py, tests/test_demandas_v285_institucional.py, tests/test_modo_autonomo.py |
| 0f8a3aa | 2026-12-03 23:00 | Merge base feature/update-v2-85 (0f9de9c) para o merge de volta ser fast-forward |  |
| 365854d | 2026-12-03 23:10 | docs: registra mitigacao de stops + ACATAR (03/12 noite, 7c28c3c/0f8a3aa) | AGENTES_COORDENACAO.md |
| 112e511 | 2026-12-03 23:20 | fix(virada): pausa pos-virada de 30 para 7 min (decisao do Josevan 03/12) | main_app.py, tests/test_modo_autonomo.py |
| 8844320 | 2026-12-03 23:21 | merge: pausa pos-virada 7 min (112e511) para a base |  |
| ef5e81f | 2026-12-03 23:48 | fix(virada): sinal forte escapa da pausa pos-virada (prob>=85, R:R>=2.0); aviso cita janela real de 7 min | main_app.py, tests/test_modo_autonomo.py |
| aab9812 | 2026-12-03 23:49 | merge: fuga da trava de virada p/ sinal forte (ef5e81f) para a base |  |
| e2644a3 | 2026-12-08 10:03 | fix(sizing+diario): prova do teto max_contratos no auto (testes) + log de preco por ciclo (preco-ciclo-*.jsonl) | AGENTES_COORDENACAO.md, main_app.py, tests/test_diario_tecnico.py, tests/test_dimensionamento.py |
| d098f5c | 2026-12-08 16:58 | Manter memórias de preço e consolidar trabalho na pasta existente | AGENTES_COORDENACAO.md, main_app.py, tests/test_diario_tecnico.py |
| ebc6969 | 2026-12-08 18:46 | feat(institucional): camadas de risco/execucao/pesquisa/governanca com gate duro no envio automatico | AGENTES_COORDENACAO.md, main_app.py, tests/test_camadas_institucionais.py, tests/test_demandas_v285_institucional.py, tests/test_diario_tecnico.py, tests/test_freio_nao_esquece.py, tests/test_modo_autonomo.py, tests/test_ordem_perdida_e_bracket_trocado.py |
| b566622 | 2026-12-11 09:03 | feat(plano): perfis Apex como modalidade no Plano de Trading (manual) | main_app.py, perfis_apex.py, tests/test_perfis_apex.py |
| 183c3dc | 2026-12-11 09:36 | fix(plano): modo de execução é escolha do trader, sem trava por perfil Apex | main_app.py, perfis_apex.py, tests/test_perfis_apex.py |
| 0987d53 | 2026-12-16 09:51 | fix(stop): faixa efetiva respeita piso de ticks do plano no prompt e na validacao | main_app.py, tests/test_tela_parada_e_escala_do_stop.py |
| 0c1d840 | 2026-12-16 12:39 | feat(parciais): parcial no TP1 + runner no TP2 com gate pelo RR combinado | main_app.py, tests/test_camadas_institucionais.py, tests/test_cota_e_modelos.py, tests/test_modo_autonomo.py, tests/test_ordem_perdida_e_bracket_trocado.py, tests/test_parciais_tp1_runner.py, tests/test_piso_qualidade.py, tests/test_rr_exibido_e_o_que_aprovou.py |
| fef9657 | 2026-12-22 22:57 | feat(pacote-correcao): folego real, teto Apex, trail confirmado, faixa simetrica por ATR do gatilho, selo de contexto, reconciliacao sem fantasma | extrato_pdf.py, main_app.py, market_regime.py, pacote_correcao.py, plataforma.py, preditivo.py, tests/test_extrato_pdf.py, tests/test_ia_local_ligacao.py |
| d34101f | 2026-12-23 11:08 | feat(chat-estado): perguntas simples deterministicas, IA local reserva do chat, dedupe de avisos, geometria reciclada, probabilidade com componentes, ordem natural com confirmacao | chat_estado.py, main_app.py, tests/test_chat_estado.py |
| 2c09f30 | 2026-12-23 11:31 | fix: janelas auxiliares do Tk ocultas, principal visivel | janela_auxiliar.py, main_app.py, tests/test_janelas_auxiliares.py |
| 6c59f97 | 2026-12-23 11:32 | fix: mostrar so a janela principal do SMC pelo titulo | mostrar_principal.py |
| f61fc90 | 2026-12-23 11:54 | fix: cancelamento manual confirmado reconcilia e destrava na mesma sessao | main_app.py, preditivo.py, tests/test_cancelamento_manual_incerto.py |
| 67237e4 | 2026-12-23 12:13 | fix: entrega de restart com janela principal em primeiro plano provado | mostrar_principal.py, tests/test_mostrar_principal.py |
| dd5c42e | 2026-12-23 12:54 | fix: ATR persiste entre reaberturas e fim do dump periodico que derrubava o app | atr_persistencia.py, main_app.py, pacote_correcao.py, smc_launch.py, tests/test_atr_persistencia.py |
| 974ae1b | 2026-12-23 13:02 | fix: reducao Kelly do dimensionamento chega ao envio | main_app.py, pacote_correcao.py, tests/test_sizing_kelly_envio.py |
| 12708c5 | 2026-12-23 13:29 | fix: geometria executada nao rearma sem zona e gatilho, virada exige 2 confirmacoes para cancelar pendente, painel de ordens nao visto nao e zero | chat_estado.py, main_app.py, pacote_correcao.py, tests/test_virada_geometria_2026_12_23.py, tradovate_auto.py |
| c59fac5 | 2026-12-23 13:31 | fix: importa contratos_finais_envio no main, Kelly ativado de verdade | main_app.py, tests/test_virada_geometria_2026_12_23.py |
| bea07d9 | 2026-12-23 15:40 | fix: freio e expiradas por conta, parser de CAPITAL e sugestao com folego nao lido declarado | main_app.py, preditivo.py, tests/test_freio_conta_folego.py, tradovate_auto.py |
| 809fd45 | 2026-12-23 21:23 | fix: preco lido repetido com captura nova nao e tela parada, MESH2027 normalizado para MESH7 | main_app.py, plataforma.py, tests/test_preco_repetido_captura_nova.py |
| 8b305e9 | 2026-12-23 21:43 | docs: regra de aceitacao com ciclo vivo completo na conta ativa | AGENTES_COORDENACAO.md |
| 0705f03 | 2026-12-23 23:06 | fix(smc): folego no gate, conta sincronizada, sizing transparente e card honesto | main_app.py, pacote_correcao.py, tests/test_folego_envio_card.py, tests/test_modo_autonomo.py, tradovate_auto.py |
| 328ab40 | 2026-12-24 00:06 | fix(smc): autonomo sem popup de acatar, direcao do sinal no acatar, pendente fantasma encerrada | main_app.py, tests/test_autonomo_acatar_20261224.py |

Commit da reversão de 24/12 e deste relatório entra depois desta tabela, ver git log no head do branch.
