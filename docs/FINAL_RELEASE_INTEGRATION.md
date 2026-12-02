# Integração controlada Mugoverso

Base main 4283d6e. Consolida #639 (000182), #642 (BYOK/000184), #643 (arquivo/000185) e #644 (UX). #630 e #609 permanecem separadas. Nenhuma alteração remota de schema, deploy ou merge na main autorizado nesta fase.

- Mantém os arquivos SQL originais, uma única 000182, reserva 000183 sem incorporar a #630.
- Concilia o seletor BYOK, revogação sem fallback e proteção de troca de empresa com recuperação de leitura e apresentação da #644.
- Kanban: identifica vínculos do Calendário em todo o escopo autorizado, sem depender dos filtros ou da página; reaproveita a reconciliação idempotente antes de consultar a página. Limpar filtros também reinicia paginação.
- WhatsApp, publicações e e-mails: sem alterações nos seus módulos de execução. Validar regressões no CI e na homologação.
- Gate de produção: ledger e schema remotos, backup e dependências (000122/000178, 000181 e reservas), testes PostgreSQL isolados, CI combinado e homologação autenticada. Não usar db push indiscriminado. Aplicar somente migrations explicitamente autorizadas. Atualizar backend antes de permitir novos provedores e frontend.
- Homologação com credencial real separada; nenhuma chamada paga durante a integração. Não considerar a #630 ou #609 prontas para produção.
