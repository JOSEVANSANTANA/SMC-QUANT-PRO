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
| Muse | `agent/muse/v2-86-diagnostico` | `SMC_QUANT_PRO_MUSE` | Criada em 2026-12-03 a partir de `a4fd041` |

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
