# Propostas versionadas do Mídia On

## Contrato

A proposta é um modo do rascunho existente em `studio_ad_drafts`. Os campos de
campanha são os normalizados pelos publicadores atuais. A empresa, plataforma,
conexão, conta, destino e orçamento fazem parte do mesmo conteúdo aprovado.
O orçamento total planejado é informado quando o tipo de orçamento e o período
permitem calculá-lo. Não é previsão de vendas nem garantia de gasto.

Para cada prefixo existente (`/api/clients/{client_id}/studio/ads` e
`/api/clients/{client_id}/studio/google-ads`):

1. Editar e salvar pelos endpoints de rascunho já existentes.
2. `POST /{draft_id}/proposal/preview` com o contexto opcional da proposta.
   O endpoint inscreve o rascunho no fluxo versionado e devolve conteúdo, versão e
   prontidão. Uma proposta pode ser revisada sem uma conta pronta para aprovação.
3. `POST /{draft_id}/proposal/approve` com `{version, context}`. O contexto tem os
   mesmos campos da prévia: `rationale`, `sources`, `measurement`,
   `success_metrics`, `assumptions` e `brand_context_version`.
4. `POST /{draft_id}/publish` com `{version}`. A operação cria objetos pausados.
   A ativação e as operações manuais em campanhas existentes seguem os fluxos atuais.

O futuro Motor Central pode fornecer esse contexto usando os identificadores de fonte
do inventário #724. A revisão confirma a visibilidade das fontes. A publicação
consulta novamente o escopo de mídia e das fontes e usa as guardas de escrita
dos dois publicadores. O conteúdo contextual é fornecido pelo chamador.
A etapa não acrescenta uma chamada de IA ou um motor de recomendações.

## Concorrência e falhas

A aprovação guarda o conteúdo integral, usuário, horário e versão em uma coluna
privada do rascunho. O controle de concorrência compara a revisão persistida e o
estado antes de inscrever, aprovar, editar ou reivindicar a publicação. Qualquer
edição salva exige nova revisão. O publicador recalcula a configuração e confere
a conta antes de reivindicar uma execução. Com a campanha publicada, uma repetição
da mesma versão retorna o resultado local.

Meta continua guardando identificadores após cada criação. O fluxo versionado
mantém a reivindicação se falhar depois de iniciada a operação, até conferência
do provedor. Google mantém sua validação prévia e a mutação atômica existente,
com bloqueio de novas tentativas se o retorno da mutação for incerto.
O fluxo não promete idempotência nativa do provedor e não tenta reconciliar
automaticamente uma solicitação que pode ter sido executada. IDs conhecidos e
erros ficam no rascunho para conferência. Públicos externos vinculados por ID
podem mudar no provedor. O conteúdo aprovado referencia esses IDs, sem copiar a
composição das listas de pessoas para o rascunho.

## Interface e implantação

Os painéis atuais ganham a revisão, aprovação e criação pausada sem nova página.
O editor e o caminho manual continuam disponíveis para rascunhos legados não
inscritos. Uma vez inscrito, o rascunho exige a versão aprovada também quando a
rota legada for chamada. Rascunhos com estrutura externa pré-existente ficam
no fluxo atual de operação manual.

A migration aditiva `20270202000100_000195_media_proposal_reviews.sql` acrescenta
apenas a coluna anulável `proposal_reviews` à tabela privada existente. Aplicar
antes de habilitar o fluxo. Coordenar a publicação do código. Em caso de rollback
para um backend anterior, pausar o fluxo de publicação dos rascunhos inscritos
até restabelecer a proteção da versão. A etapa não aplica a migration em produção.


## Revisão complementar — moeda, persistência e recuperação

- Os editores existentes são denominados em reais. No fluxo versionado, a
  moeda da conta selecionada é lida do próprio provedor antes da aprovação e
  novamente antes da criação. Moeda desconhecida ou diferente de BRL bloqueia
  a aprovação/publicação; não há conversão implícita. A moeda integra o
  snapshot aprovado. O fluxo manual legado não é modificado por esta regra.
- O total para orçamento diário é uma projeção aritmética do período e não um
  teto garantido pelo provedor. Sem data final, não apresentar total.
- Para uma publicação versionada, o retorno de sucesso exige o registro final
  persistido com o mesmo tenant, rascunho, estado e IDs externos. Falha ou
  retorno vazio/inconsistente da persistência final é resultado incerto.
  Não se deve reenviar a operação automaticamente.

### Conferência operacional de estado incerto

1. Não editar, duplicar para nova publicação, remover ou desbloquear o
   rascunho. Não ativar campanhas. Registrar tenant, plataforma, conta,
   rascunho, versão aprovada, horário, erro e IDs intermediários já persistidos.
2. Confirmar que a operação original terminou (incluindo timeouts e workers).
   Um operador autorizado deve consultar em leitura a conta exata no provedor.
   No Google, o nome de campanha inclui o sufixo do rascunho; no Meta, usar os
   IDs intermediários, quando disponíveis. Nome, por si só, não prova identidade.
3. Conferir campanha, grupos/conjuntos, anúncios, estado pausado, conta,
   datas, orçamento e criativos com o snapshot aprovado. Se houver duplicidade,
   dados divergentes, ativos ausentes, resultado parcial ou identidade incerta,
   manter o bloqueio. Não criar novos objetos automaticamente.
4. Somente após comprovação de todos os objetos correspondentes, registrar
   evidências e solicitar reconciliação local autorizada e auditada, usando
   os IDs confirmados, sem operação externa de criação ou ativação. A ausência
   de resultado na consulta não é prova de que nada foi criado.
5. Esta etapa não inclui endpoint de desbloqueio/reconciliação automática:
   nenhum operador deve editar diretamente o banco para liberar retry.
   Uma ação de reconciliação verificada e auditada continua sendo requisito
   de homologação operacional. Não habilitar o fluxo em produção sem ela.

### Sequência e rollback

A revisão da main 404fa21 possui a migration 000194 como última da cadeia
e não possui 000195. Revalidar a sequência e eventuais PRs concorrentes
imediatamente antes de aplicar. Em ambiente isolado, testar a migration,
o schema do PostgREST, rascunhos legados e novos rascunhos. Depois homologar
autorização efetiva de mídia, fontes e conta com perfis restritos.

Antes da implantação, garantir capacidade operacional de bloquear os endpoints
de publicação Meta e Google em todos os backends/replicas. Aplicar a migration
aditiva antes do código que inscreve rascunhos; verificar a coluna e atualizar
o schema; implantar backend compatível antes do frontend. Em rollback para
backend que desconheça proposal_reviews, bloquear as rotas de publicação
antes do rollback e mantê-las bloqueadas até restaurar uma versão protegida.
Não remover a coluna nem descartar histórico de aprovação. O procedimento de
bloqueio operacional não foi executado nem comprovado neste ambiente.
