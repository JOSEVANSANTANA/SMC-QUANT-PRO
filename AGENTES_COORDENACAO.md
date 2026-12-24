# Coordenação entre agentes — SMC Quant Pro

> Este arquivo é a fonte de verdade sobre quem está mexendo em quê.
> Todo agente (Muse, Claude, Antigravity / GitHub Copilot) deve ler este
> arquivo antes de começar e atualizá-lo ao terminar um conjunto de alterações.

## Projeto

- Repositório: `JOSEVANSANTANA/SMC-QUANT-PRO`
- Versão atual: `2.86.0` (`versao.json`)
- Branch base compartilhada: `feature/update-v2-85`
- Pasta principal no Mac: `/Users/josevancerqueiradesantana/SMC_QUANT_PRO`

## Branches por agente

| Agente | Branch | Pasta local no Mac | Situação |
| --- | --- | --- | --- |
| Claude / Antigravity | `feature/update-v2-85` (branch base, trabalho histórico) | `SMC_QUANT_PRO` | Ativa — ver histórico de commits |
| Muse | `feature/update-v2-85` (branch base, na pasta principal) | `SMC_QUANT_PRO` | Desde 2026-12-08 trabalha somente dentro da pasta principal; a pasta separada `SMC_QUANT_PRO_MUSE` foi removida a pedido do Josevan (ver seção de consolidação abaixo) |

Não foi encontrada nenhuma branch separada para Claude ou Antigravity no
GitHub em 2026-12-03 — o trabalho deles estava direto na branch base.
Se eles passarem a usar branch própria, registrar aqui antes de começar.

## Regras de sincronização (obrigatórias)

1. Nunca commitar direto na branch de outro agente.
2. Antes de começar: `git fetch origin` e partir da branch base atualizada.
3. Depois de cada conjunto de alterações: commit com mensagem clara,
   push para a própria branch e atualizar a tabela "Última sincronização"
   abaixo.
4. Para levar uma correção de uma branch para a outra, usar merge da
   branch base — nunca copiar arquivo por fora do Git.
5. Não commitar: `.env`, `logs/`, `*.zip` de entrega, `__pycache__/`, `.venv/`.
6. Antes de qualquer mudança de comportamento crítico, dependência ou
   deploy, avisar o Josevan e deixar a decisão explícita (ver
   `AGENT_CONTEXT_SMC_QUANT_PRO.md`).
7. Não inventar dados, chaves, preços ou resultados de teste. Se um teste
   ou log não foi rodado, dizer isso — nunca afirmar que passou.

## Última sincronização

- 2026-12-03 — Local `feature/update-v2-85` enviado ao GitHub.
  Commit `a4fd041`: núcleo OpenRouter Visão compartilhado, imagem por
  caminho/None, backoff 429; calibração stop/TP sem stop sintético, faixa
  dinâmica por ATR e detecção de Account Id na Tradovate; testes 25-nov e 02-dez.
  Arquivos: `main_app.py`, `tiger_predictive.py`, `tradovate_auto.py`,
  `tests/test_cota_e_modelos.py`. Zips `v2.86.0` não commitados (artefato de entrega).
- 2026-12-03 — Branch Muse `agent/muse/v2-86-diagnostico` criada a partir
  de `a4fd041`, com clone separado em `SMC_QUANT_PRO_MUSE`.
- 2026-12-03 — Muse: diagnóstico da suíte concluído e 7 falhas corrigidas
  (ver seção Diagnóstico Muse acima). Arquivos: `main_app.py`,
  `tests/test_motor.py`, `tests/test_cota_e_modelos.py`,
  `tests/test_replay_nao_engole_sugestao.py`. Reteste dos 12 testes
  afetados: OK. Pasta principal (`SMC_QUANT_PRO`) NÃO foi tocada.

## Diagnóstico Muse (concluído 2026-12-03)

- Suíte completa rodada na pasta Muse (PID 63428, log `/tmp/muse_testes.log`):
  `Ran 2029 tests in 457.872s — FAILED (failures=5, errors=2)` (2022 OK).
- 7 falhas/erros, em 4 causas, todas corrigidas nesta branch e confirmadas
  com reteste dos 12 testes afetados: `Ran 12 tests in 32.592s — OK`
  (log `/tmp/muse_reteste.log`):
  1. `test_motor` (2 erros + 2 falhas): o teste isolava só
     `classificar_erro_modelo`, mas ela chama `erro_e_cota` e
     `erro_e_modelo_inexistente`, que o harness não traz junto — correção
     no teste (`_ns` passa a carregar as 3). A segunda passada EXISTIA no
     código (`time.sleep(20)` e `não insiste` estão a 6379/6520 caracteres
     do `for tentativa`), mas a janela do teste era de 6000 caracteres —
     janela ampliada para 7000 nos 2 testes. Nenhuma mudança de produção.
  2. `test_openrouter_visao_repesca_429` (1 falha): a repescagem de 429
     acontecia, mas `limpar_raciocinio_ia` chamava `_parece_raciocinio_interno`
     e `resposta_degenerada`, ausentes no namespace isolado — correção no
     teste (carregar as 2 funções). Nenhuma mudança de produção.
  3. `test_main_app_nao_usa_nenhum_nome_inexistente` (1 falha, BUG REAL):
     `main_app.py:27735` usava `RR_MINIMO` dentro de `_registrar_decisao`,
     mas ele só existia como variável local de `_loop_robo_quant` — com
     Tradovate ligada, acatar morria com `NameError` antes de enviar o
     bracket. Correção em `main_app.py`: ler `rr_minimo` do Plano da conta
     ativa (mesma fonte e padrão 2.0 do `_loop_robo_quant`).
  4. `test_lista_os_desequilibrios` (1 falha): 3 falsos positivos do mesmo
     padrão dos 2 já conhecidos (`acao` 17124, `aviso` 22248, `_msg_q`
     29693 — variável reatribuída antes da leitura posterior). Teto do
     teste atualizado de 2 para 3, com os 3 nomeados. Nenhuma mudança de
     produção.
- Erros históricos em `logs/last_issue.txt` da pasta principal (30 set 2026):
  `No module named numpy`, `API key not valid`, `PermissionError`,
  `TimeoutError` — NÃO se repetiram na suíte atual (numpy 2.5.3 presente
  no venv; nenhum teste de API/chave falhou). Tratar como histórico, não
  como bug ativo.
- Monitoramento em tempo real — CORRIGIDO em 2026-12-03: a causa era que
  `agent_monitor.py` nunca foi agendado (sem cron nem LaunchAgent) e só
  olhava arquivos *.log, que não existem; o app escreve estado em
  ~/Library/Application Support/SMC_Quant_Pro/. Correção em
  `agent_monitor.py`: Gemini passou a ser opcional (sem chave o monitor
  continua escrevendo heartbeat), verificação de frescor do estado do app
  (10 min), exclusão da própria saída do monitor do escaneamento de erros
  (falso positivo "error_signals") e limpeza de last_issue.txt quando está
  ok. LaunchAgent com.josevan.smcquantpro.monitor instalado, roda
  --once a cada 60 s na pasta principal. Heartbeat atualizado em
  2026-12-03 20:46:07, status healthy, processo 23603 vivo.

## Atenção — repositório público

Em 2026-12-03 o GitHub informava este repositório como **público**
(`private: false`). Se o código deve ficar privado, o Josevan precisa
mudar para privado em GitHub > Settings > Danger Zone > Change visibility.
Até lá, qualquer pessoa com o link pode ler o código.

## Atualização 2026-12-03 (Muse)
- Josevan autorizou de forma permanente: merge das correções da branch do Muse para a base `feature/update-v2-85` após cada conjunto de melhorias/correções, e reiniciar o app após a conclusão (verificado: sem posições abertas e heartbeat saudável após o restart).
- Merge 2026-12-03: `agent/muse/v2-86-diagnostico` (b4abda4 testes, 3d263d5 monitor) incorporado à base via fast-forward e enviado ao GitHub. App reiniciado: PID antigo 23603 → novo PID 66264, heartbeat healthy 20:53:32.
- Branches do Claude vistas no remoto em 2026-12-03 (não tocadas pelo Muse): `claude/correcoes-sobre-antigravity`, `claude/risco-por-operacao`, `claude/smc-quant-pro-context-009yzj`.

## Mitigação de stops + ACATAR — 2026-12-03 noite (Muse)

- Autorização do Josevan (22:24): "Fazer os dois: mitigação e ACATAR".
- Commit `7c28c3c` na branch Muse, merge `0f8a3aa` na base (fast-forward) e push ao GitHub.
- Tarefa 1 — mitigação: `validar_coerencia_sinal_ia` passou a bloquear BUY/SELL cuja tese contradiz a direção (vocabulário real usado em 03/12: "pressão vendedora/compradora", "estrutura de baixa/alta", "busca de liquidez inferior/superior" etc.); pausa após virada de direção — no ciclo da virada não há auto-execução, a sugestão continua para acatar manual marcada como virada; a mensagem do WhatsApp anuncia o que vai acontecer (`_autonomo` calculado antes dela).
- Tarefa 2 — ACATAR: `_ler_saida_motor` persiste o stdout do motor em `motor.log` (rotação 2 MB); o poller avisa no WhatsApp quando um ACATAR/DISPENSAR chega obsoleto, em vez de descartar em silêncio; `motor/index.js` (MOTOR_BUILD seguro-v8) registra todo comando reconhecido em `comandos.log`.
- Testes: 9 novos (coerência, virada, acatar); suíte completa 2038 testes OK (521 s). Antes: 2029 testes com 5 falhas + 2 erros.
- Restart 23:02: PID 66264 → 77044 (0 posições ABERTA em 47; heartbeat healthy 23:02:53). Motor reiniciado às 23:06 com o código novo (PID 77416, MOTOR_BUILD seguro-v8, `motor.log` criado); ponte CONECTADO, sem quedas desde o restart.
- Pendente: teste STATUS pelo Josevan no grupo (enviar STATUS e confirmar que o app responde). `comandos.log` só é criado no primeiro comando reconhecido após o restart.
- Observação: a ponte Baileys registrou quedas "sessão corrompida" às 21:43 e 22:33 e uma queda (428) às 22:44 de 03/12 — antes das correções; o `motor.log` agora permite investigar a próxima.

### 2026-12-08 (Muse) — teto de contratos no auto (provado por testes) + log de preço por ciclo

- Aprovação do Josevan às 00:17: "Aplicar teto de 5 no auto + log de preço por ciclo", com merge e restart autorizados.
- Correção 1 — teto `max_contratos` no dimensionamento AUTOMÁTICO: a auditoria provou que o teto JÁ existia e funciona. `calcular_contratos` corta em `max_contratos` (código desde 30/09, commit `de51273`) e `dimensionar_pelo_plano` repassa o teto do plano; todos os caminhos automáticos de ordem passam por aí (loop do robô, re-dimensionamento ao registrar decisão, perna paper, multi-conta). Prova executada com o plano real apex100k (máx. 5, risco 20%, margem 3000): entrada 26415 / stop 26395 dimensiona 5 contratos ("limitado pelo teto de 5"); com teto 0 dimensiona 15 — ou seja, quem cortou foi o teto. Nenhuma mudança de produção foi necessária; entraram testes que travam esse caminho (`test_dimensionamento.TestTetoDoPlanoViaDimensionarPeloPlano`, 2 testes). Leitura dos sizings de 07/12: os de 15 contratos da tarde são anteriores ao salvamento do teto=5 na config (arquivo salvo às 19:05); o de 20:15 já dimensionou 5. Envios manuais do Josevan continuam SEM limite (decisão dele). Dois usos diretos de `calcular_contratos` sem `max_contratos` são cálculos contábeis/hipotéticos (não enviam ordem) — mantidos fora do escopo, registrados aqui.
- Correção 2 — log de preço por ciclo: `registrar_preco_do_ciclo(simbolo, preco_atual)` grava `{ts, simbolo, preco_atual}` (via `linha_de_evento("preco_ciclo")`) em arquivo diário separado `diario_tecnico/preco-ciclo-YYYY-MM-DD.jsonl`, chamado uma vez por ciclo em `_loop_robo_quant` logo após a leitura do preço. try/except total: falha de log nunca quebra o ciclo; preço ausente/inválido não grava; guarda de 20 MB igual à do diário do motor; `limpar_diario_tecnico` apaga `motor-*` com mais de 30 dias, mas NUNCA apaga `preco-ciclo-*`: as memórias de preço têm retenção permanente (decisão do Josevan em 2026-12-08). Testes: `test_diario_tecnico.TestLogDePrecoPorCiclo` (4 testes) + teste de fonte do gancho no ciclo (1).
- Testes: focados 63 OK; suíte completa 2050 testes OK (473 s) — 2043 anteriores + 7 novos, zero regressões.
- Nada além disso foi alterado: distância de stop, drawdown diário, coerência, pausa pós-virada e risco/operação seguem pendentes de decisão do Josevan.

### 2026-12-08 (Muse) — consolidação na pasta principal + memórias de preço permanentes

- O Josevan esclareceu que nunca pediu a pasta separada
  `SMC_QUANT_PRO_MUSE`: a ideia sempre foi fazer tudo, todas as
  atualizações, dentro da pasta que já existia (`SMC_QUANT_PRO`).
- Verificado antes de remover: clone limpo (sem uncommitted, sem stash,
  sem commits não pushados; HEAD `e2644a3` já estava em
  `origin/feature/update-v2-85`). Pasta `SMC_QUANT_PRO_MUSE` apagada em
  2026-12-08 (17 MB liberados) e ausência confirmada.
- A partir de 2026-12-08, o Muse trabalha SOMENTE dentro da pasta
  principal `SMC_QUANT_PRO`, na branch base `feature/update-v2-85`,
  seguindo este arquivo (fetch antes, status limpo ou parar e reportar
  se houver mudanças de outro agente, commit + push após cada conjunto,
  nunca `.env`/`logs/`/`*.zip`/`__pycache__/`/`.venv/`).
- Memórias de preço: `limpar_diario_tecnico` não apaga mais
  `preco-ciclo-*.jsonl` (retenção permanente, decisão do Josevan:
  "precisa manter memorias dos precos"). A limpeza dos `motor-*` com
  mais de 30 dias continua igual. Teste:
  `test_diario_tecnico.TestLogDePrecoPorCiclo.test_limpeza_NUNCA_apaga_memoria_de_preco`.
### 2026-12-08 (Muse) — camadas institucionais (risco/execução/pesquisa/governança)

- Autorização do Josevan: 17:40 "Por mim pode implementar tudo" e 18:00
  "Autorizo processar, executar e testar o SMC Quant Pro para concluir".
  Auditoria prévia: a mesa de risco JÁ existia e era substancial; o trabalho
  foi completar lacunas, sem duplicar controles nem inventar parâmetros.
- Risco: gate duro em `_acatar_sozinha` revalida `freio_de_sugestoes`,
  sizing recalculado, operações comprometidas (fechadas+pendentes+abertas)
  e drawdown restante fail-closed antes do envio AUTOMÁTICO; envio manual
  não passa pelo gate. Freio por `conta_id` usa dia de pregão/ordenação
  (`_fechadas_no_pregao`). Kill switch (`kill_switch_automatico`) e tetos
  brutos (`max_posicoes_simultaneas`, `max_contratos_expostos`) só atuam se
  configurados no plano; `fator_correlacao` é só snapshot até o Josevan
  definir valor/uso. Nenhum threshold novo foi inventado.
- Execução: eventos honestos `ordem_tentativa_envio`/`ordem_resultado_envio`;
  `ordem_enviada` só após ok confirmado. Falha de conexão pré-clique desfaz
  carimbo e registra resultado. Incerto/exposto marca `execucao_incerta` sem
  PnL zero. `reconciliar_execucoes_extrato` consome IDs da plataforma uma
  única vez, trata partial fills, slippage numérico e resolve incertos com
  evidência; sem evidência, PnL fica `None`. Writeback de cancelamento na
  corretora. Multicontas: abas extras passam pelo freio e geram eventos por
  aba (plano ainda é o da conta ativa — pendente); contas cadastradas geram
  registro próprio por conta. `positions_db.json` com escrita atômica+lock.
- Pesquisa/governança: probabilidade/confluências/setup, `origem_decisao`,
  ambiente (live/replay/paper/dry_run), `versao_app` e
  `snapshot_parametros` persistem em sinal/posição. Funções puras testadas:
  `mae_mfe_amostral`, `scorecard_operacoes` (amostra mínima 20),
  calibração de probabilidade, `resumo_bloqueios`,
  `comparar_champion_challenger`. Exportação técnica inclui memórias de
  preço `preco-ciclo-*.jsonl`, contexto e decisões censuradas.
- Pendente exato: valores de kill switch/tetos brutos/fator de correlação
  (decisão do Josevan); plano próprio por aba extra e registro por aba;
  captura imediata de ID da plataforma pós-clique (hoje via reconciliação
  do extrato); timestamps completos tentativa/clique/confirmação/fill;
  ligar MAE/MFE/scorecard/calibração/champion-challenger à interface;
  atribuição de variante/shadow na criação do sinal; ledger append-only
  dedicado de decisões além dos eventos/exportação atuais.



## Regra de aceitacao de entrega, 2026-12-23

Nenhuma entrega e declarada destravada, funcionando ou testada de ponta a ponta sem ciclo vivo completo na conta ativa gerando sugestao ou caindo so por qualidade declarada, com todos os gates provados no mesmo ciclo: CDP conectado, timeframe detectado no DOM, ATR fresco com valor e validade, freio da conta ativa contando so ela, folego lido ou declarado, tamanho dentro do risco do plano, zero incerto congelando e posicao real declarada. Teste de unidade e ensaio sem enviar provam a funcao isolada, nao provam a sugestao nascendo na conta. Se qualquer gate falhar, a entrega nomeia o gate que falhou e nao usa a palavra destravado.
