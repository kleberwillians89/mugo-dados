# MCI — homologação interna temporária

Primeiro piloto vertical em leitura: contexto canônico e avisos persistidos →
prévia do MCI → seção Recomendações e alertas no Início da empresa ativa.
O painel existente de avisos e o Kanban permanecem intactos. Não há criação
de tarefas, registro de novas decisões, chamada a IA, integração Muse/MCP,
execução, disparos ou alterações de campanhas nesta etapa. A prévia pode
repetir um sinal do painel legado durante a homologação; ainda não o substitui.

## Ativação fechada por padrão

A variável MCI_INTERNAL_PILOT deve ser configurada somente no backend
(Render), por responsável autorizado. Ausente/vazia/inválida = desativado.
Exemplo **fictício**, não usar esses IDs:

```json
[
  {
    "user_id": "11111111-1111-4111-8111-111111111111",
    "client_id": "empresa-piloto",
    "scopes": ["brand_context", "calendar_work_history", "paid_media"]
  }
]
```

Cada entrada concede explicitamente a leitura interna dos registros
do monitor das fontes indicadas nessa empresa, somente no piloto.
Não usar curingas, e-mail como identidade, lista de usuários e empresas
independentes, usuários fictícios ou IDs de outra empresa. A configuração
não concede permissões nos demais módulos. Limite de 100 pares; escopos
permitidos: brand_context, calendar_work_history, paid_media,
email_marketing. A fonte precisa estar comercialmente disponível e não
ter negativa explícita dos respectivos códigos de leitura.

Além da lista, a API exige sessão validada diretamente no Supabase Auth,
empresa ativa e vínculo direto ativo como agency_admin ou account_manager.
Não usa autorização local de desenvolvimento, papel global ou fallback
de schema. Nem platform_admin sem vínculo direto, nem client_admin/viewer
são automaticamente liberados. Não alterar papéis reais apenas para
habilitar o piloto: se faltar vínculo, revisar e aprovar administrativamente.

A autorização temporária é deliberadamente mais estreita que a autorização
legada. Não é substituta da segurança multi-tenant definitiva. Confere
novamente sessão, lista, vínculo, status, direitos comerciais e negativas
depois da leitura, antes de retornar. As leituras usam tenant explícito;
não há cache de resultado compartilhado entre usuários.

## API e interface

POST /api/me/mci-preview?client_id=<id> é uma consulta sem escrita, usada
para não compartilhar o cache de requisições GET em trânsito entre sessões.
Cache-Control private,no-store; Vary Authorization. Sem acesso responde
enabled=false. A tela não aparece para usuários não habilitados.
O retorno browser é uma projeção fixa (título, explicação, tipo,
destino de revisão e horário); não inclui memória, contatos, conteúdo
bruto, prompts, IDs de registros, credenciais ou ações de execução.
A leitura parcial não vira conclusão de normalidade.
O usuário pode revisar o módulo existente e atualizar a prévia.

O inventário do piloto reaproveita o leitor de evidências persistidas
de source_capabilities, restrito às fontes aprovadas. Não confirma cobertura
completa de vendas ou conversões; não aciona os novos detectores comerciais
sem seus adaptadores. Os sinais são os do monitor atual; contexto editorial
já é lido e versionado internamente, mas ainda não interpretado por IA.
Não afirmar que houve análise contextual generativa ou recomendação
comercial nova. O monitor legado pode resolver avisos indevidamente
quando uma coleta falha; não usar lista vazia como prova de saúde.

## Checklist de homologação

1. Conferir CI, build, testes de escopo, pareamento e revogação; merge
   e publicação somente mediante autorização responsável.
2. Identificar empresa piloto e IDs reais dos operadores internos;
   validar vínculo ativo e fontes expressamente autorizadas.
3. Configurar variável apenas no backend e verificar que a versão
   frontend/backend correspondente está em execução.
4. Com sessão do operador, selecionar a empresa piloto e conferir
   a prévia no Início; alternar de empresa e usuário para checar isolamento.
   Conta não habilitada não deve receber conteúdo; acesso sem sessão e
   após revogação deve retornar enabled=false.
5. Retirar a variável para desativar sem tocar nas rotas legadas.
   Não divulgar contexto a modelos/MCP até autorização por finalidade
   e escopo do provedor.
6. Concluir autorização central, adaptadores e interpretação contextual
   antes de abrir a clientes ou automatizar decisões.

Testes locais são com respostas simuladas, não com os dados reais de Curavino.
Nenhuma configuração real, credencial, alteração de vínculo, migration ou
deploy é realizada por esta PR.
