# Correções da homologação PACE

Base 07996a47 (main após #647). Preserva as mudanças da main e incorpora a recuperação de chunks da #609 exclusivamente nesta branch.

- Dashboard: atalho para /tarefas?atrasadas=1; filtro de servidor antes da paginação, mesmas etapas abertas e data de São Paulo dos indicadores; respeita escopo de leitura.
- Kanban: recarrega após evento de alteração de tarefas, inclusive decisão/submissão de Redação, conclusão de requisito e mudança de etapa de calendário. Não força conclusão nem altera histórico. A aprovação relatada não foi localizada na consulta de leitura às versões/eventos recentes da PACE; reproduzir autenticado com o identificador da tarefa.
- Matriz: criação explicitamente manual (sem provider/IA, pesquisa, placeholders ou cobrança), edição de células vazias, grade compacta, múltiplas oportunidades preservadas, período e direcionamento recolhíveis. Mantém pilares e canais do Perfil, formato por oportunidade e restrições de itens já exportados. Adicionar pauta abre editor de canal/pilar/formato; não cria linhas vazias persistentes sem pauta nem um novo modelo de dados. Mantém envio explícito ao Calendário, aprovação opcional e histórico.
- Calendário: remove a aba de funil duplicada, mantém mês/semana/dia, agrupa envio interno/final, decisão e ajuste conforme ações existentes. Mantém agendar, publicar, revisar e aprovação do cliente. Nenhuma mudança no serviço de publicação ou nos disparos.
- Navegação: #609 isola falhas de carregamento e limita recuperação automática; não recarrega automaticamente se há possível edição pendente. Teste de troca real de versão com conteúdo não salvo ainda é gate da homologação.
- Nenhuma migration ou alteração de dados remota, nenhuma modificação no iAgência, sem mudança de WhatsApp, serviços de e-mail ou publicação automática.
