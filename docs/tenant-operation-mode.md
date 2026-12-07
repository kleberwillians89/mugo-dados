# Autonomia administrativa — Etapa A

A configuração de operação é um atributo da configuração comercial existente (`tenant_commercial_modules`). Não representa papel de usuário, direito de acesso ou autorização para consumir IA.

- agency_managed: operação Mugô. Ausência de configuração continua significando comportamento legado; nenhuma linha é criada automaticamente.
- independent: modelo de negócio declarado expressamente por administrador global Mugô. Nesta etapa não habilita autonomia operacional nem bloqueia módulos não contratados.
- Usa o catálogo comercial existente e o editor compartilhado em Empresas → Configuração comercial e Planos e cobrança → Módulos. Não há um segundo cadastro.
- Persiste modo e módulos juntos, com controle otimista de versão, mesmo lock por tenant da RPC anterior e auditoria append-only com estado anterior e posterior.
- A RPC anterior permanece compatível: alterações legadas de módulos não alteram o modelo de operação; campos de modo nulos na auditoria legada significam que o modo não foi alterado por aquela operação.
- Só platform_admin ou agency_admin ativo pode gravar pela nova RPC; cliente não acessa os endpoints comerciais administrativos. A RPC é security invoker e só service_role tem EXECUTE. RLS e grants anteriores permanecem.

## Publicação
Migration 000203 deve preceder o deploy da nova leitura da coluna. Não concede acesso nem muda permissões. Não selecionar empresas reais como independentes até a conclusão das etapas B–D e homologação E; a interface informa o caráter declarativo. O registro de módulos vazio é distinto de configuração ausente. Não preencher módulos em massa nem inferir contratos.

## Próximas etapas
B: enforcement comercial explícito no frontend e servidor, com compatibilidade legado e falha fechada para configuração independente. Mapear rotas/ações, incluindo permissões compartilhadas por mais de um módulo; preservar acesso administrativo Mugô.
C: delegação de Social Media/Aprovação Interna e permissões dos módulos contratados; proteção da gestão de usuários, contas compartilhadas e departamentos por tenant.
D: separar operador local de equipe Mugô nos fluxos de Calendário, produção, aprovação e integrações; preservar autoria e confidencialidade.
E: homologar com usuários de teste autorizados nos dois modelos e validar isolamento; não criar acessos globais nem consumir IA para homologar Cadastro.
