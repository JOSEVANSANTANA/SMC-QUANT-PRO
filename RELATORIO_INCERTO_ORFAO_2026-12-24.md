# Correcao incerto orfao de ordem vencida, 2026-12-24

Defeito provado: ordem autonoma BUY MESH7 4 limite 7445 enviada 00:27,
nunca executou, venceu as 00:38:43, saiu do diario sem cancelar na
Tradovate porque o toggle cancelar na plataforma estava desmarcado,
registro incerto congelou 119 ciclos e a madrugada ficou sem operacao.

Correcao commit 62b5297 na branch feature/update-v2-85:
- Vencimento de ordem ja enviada e ciclo de vida: cancela na plataforma
  pela rota Sair em Mkt & Cxl mesmo com toggle de cenario desmarcado,
  com autonomo ligado, modo real e posicao zerada lida. Autonomo
  desligado, modo teste, posicao aberta ou ilegivel seguem avisando.
- Incerto orfao: varredura a cada ciclo, novas tentativas de
  cancelamento limitadas a 3 espacadas de 5 minutos, ordens conhecidas
  em zero reconciliam na hora, incerto velho com tentativas esgotadas,
  posicao zerada e barra ausente expira reconciliado com limite nomeado.
  Cobre orfao ja existente na subida.
- Writeback conta tentativas de reconciliacao por registro.

Provas:
- Posicao 0 lida as 06:12 e 06:19, preco 7454.13 e 7456.13, conta
  final 0030, CAPITAL US$25.000, trailing US$1.500.
- Clique Sair em Mkt & Cxl as 06:12 com exigir zerado, posicao 0 antes
  e depois, ordens desconhecidas sem modulo e sem barra legivel, nao e
  prova de zero na corretora.
- Registro 1798082841244 reconciliado com backup
  positions_db.json.bak-2026-12-24-incerto-orfao-vencimento.
- Testes novos 8 OK, cancelamento manual e painel sem modulo 15 OK,
  cancelamento na corretora 39 de 40, falha preexistente de string de
  anuncio ja ausente no backup anterior a correcao. Suite completa nao
  concluida.
- Restart com flat provado as 06:19, primeira subida caiu nativa sem
  traceback apos log de motor autonomo ligado e WhatsApp conectado,
  segunda subida pela tarefa da sessao parou na tela de ativacao de
  licenca, trazida para primeiro plano e provada as 06:26. Ciclo vivo
  pos restart pendente da reativacao da licenca por Josevan.
