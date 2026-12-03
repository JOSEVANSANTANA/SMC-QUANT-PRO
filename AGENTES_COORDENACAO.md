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

## Diagnóstico Muse (em andamento)

- Ver `logs/` e rodar a suíte de testes antes de qualquer correção.
- Erros históricos registrados em `logs/last_issue.txt` (30 set 2026):
  `No module named 'numpy'`, `API key not valid`, `PermissionError`,
  `TimeoutError` — confirmar se ainda ocorrem na versão atual antes de
  tratar como bug ativo.

## Atenção — repositório público

Em 2026-12-03 o GitHub informava este repositório como **público**
(`private: false`). Se o código deve ficar privado, o Josevan precisa
mudar para privado em GitHub > Settings > Danger Zone > Change visibility.
Até lá, qualquer pessoa com o link pode ler o código.
