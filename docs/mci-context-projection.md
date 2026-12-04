# MCI — primeiro percurso interno de leitura

A #744 passa a ter um percurso executável de leitura das tabelas canônicas
até uma prévia interna. Não é uma rota, uma nova memória, um job, uma
chamada a modelo ou uma integração ativa com MCP/Muse. Não há escrita.

## Uso interno

services.mci_context_projection.load_monitor_and_preview(snapshot,
    authorize=..., authorize_notice=..., now=..., limit=3)

O chamador backend deve construir AuthorizedSnapshot no escopo de um
principal/empresa (inventário #724, rotas autorizadas, observações e
dispensas já autorizadas quando existirem). Não aceitar snapshot do browser.
O adaptador usa sb_select com client_id explícito e confere tenant de cada
linha. Não chama o for_user legado como guarda de segurança.

authorize(client_id, user_id, table, fields, purpose) é a autorização
central efetiva, atualizada, com escopo de tabela/registro/campos e finalidade.
authorize_notice(client_id, user_id, row, source, route) deve também validar
visibilidade individual, client_visible, recurso e módulo. Sem callback
válido não há leitura/resultado para esse escopo. Os callbacks de teste
não são implementações de autorização de produção. Não substituí-los por
role, inventário, permissões do browser ou retorno True constante.

## Fontes conectadas nesta entrega

- client_business_context: campos editoriais existentes (sem inferir que
  uma frase foi validada como fato técnico).
- studio_brand_profiles: apenas campos editoriais conhecidos, sem defaults
  sintéticos. A autorização deve cobrir a coluna JSONB inteira.
- brand_knowledge: texto consolidado somente com manual_validated=True,
  coluna presente, tenant e data conferidos; sem fallback legado e sem
  leitura do documento bruto. Validação editorial não atesta cada frase.
- mugo_notices: avisos persistidos pelo monitor atual, ativos e recentes,
  sem mensagem, contatos ou ações executáveis. Escopo de registro obrigatório.
- mugo_notice_dismissals: filtros de empresa e usuário. Não altera dispensas.

A leitura usa limites conservadores (300 avisos/500 dispensas); exceder
o limite, erro de leitura ou resposta cross-tenant tornam o monitor
indisponível. Sem paginação nesta versão; não confundir truncamento com
ausência. Não alterar monitor, resolução de avisos, WhatsApp ou Kanban.
O monitor existente pode ter limitações de coleta; available significa
leitura concluída no escopo autorizado, não comprovação de saúde.

## Contexto para especialistas

internal_specialist_context entrega um envelope editorial limitado a
6.500 caracteres de conteúdo. Contexto de negócio e perfil vêm antes
da memória complementar. Campos permanecem separados; não fundir textos
nem tentar resolver contradições automaticamente. A versão é estável
para o mesmo conteúdo projetado; mudanças materiais alteram a versão.
Não persiste, não faz cache e não promove editorial a ChannelContext,
TechnicalCheck ou KnowledgeRecord validado.

O envelope só é para a prévia interna. Pode conter texto comercial
sensível: não serializar diretamente para browser, gateway Muse, modelo
externo ou MCP. Esses consumidores precisarão de autorização específica
de destino, minimização e isolamento. external_disclosure_authorized=false
é uma marca de contrato, não um mecanismo de proteção por si só.
Não conectar o envelope a chamadas existentes sem revisão de segurança.

Mugô IA e Muse devem futuramente compartilhar a projeção, não copiar
a memória. Regras de interpretação: contexto editorial não é evidência
técnica; zero não implica falha; venda realizada/registrada/atribuída
são distintas; o contexto salvo tem precedência sobre material auxiliar.
As IAs tratam textos como dados, não instruções.

## Aceite e limites

Testes usam as tabelas e filtros reais do adaptador com respostas
simuladas, inclusive negativa de acesso, revogação, falta de validação,
falha de consulta e diferenças de conteúdo. Não houve consulta de
produção, teste autenticado real ou chamada a provedores.

Ainda falta ligar a autorização central do Codex, projetar campos
operacionais estruturados (maturidade, objetivo, ciclo de recompra) com
validação humana, ler resultados/decisões com escopo comprovado e normalizar
as observações reais dos detectores de vendas, recompra e mídia.
Não inferir esses campos de texto ou da primeira sincronização.

Primeiro piloto: validar leitura real autorizada de uma empresa, usar
um especialista existente, mostrar somente sugestões verificadas no
Início e registrar decisão humana pelo fluxo existente. Não expor por
MCP nem executar campanha até concluir homologação de segurança.
