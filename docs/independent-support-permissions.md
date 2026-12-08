# C3f — permissões contratuais pelo suporte global

Reutiliza o editor de permissões independentes para o administrador global Mugô ativo. A empresa deve estar explicitamente selecionada e declarada independente; a cerca pode estar ativa ou não. Não habilita gestor vinculado, usuário interno como alvo, administrador legado não regularizado, vínculo inativo, nem edição própria. A autorização é revalidada no banco sob locks NOWAIT.

Vínculo ordinário: somente códigos elegíveis dos módulos contratados, perfil personalizado, sem visão total. Os overrides antigos são substituídos pela seleção confirmada. O administrador local pleno e regularizado conserva papel e flags; somente seus quatro opt-ins explícitos são editáveis. Geração de relatórios com IA exige autorização individual e contrato reports, e visualização para vínculo ordinário. A interface pede confirmação de gravação e alerta de créditos. Não adiciona permissões por inferência; grupos amplos ainda não revisados continuam excluídos. O serviço usa o planejador e resolvedor canônicos; o SQL repete a lista revisada, os requisitos contratuais e as dependências.

A gravação é versionada, limitada ao vínculo local, auditada na mesma transação e usa a cerca privada 000211 quando ativa. Não altera Supabase Auth, outros vínculos, papéis globais, credenciais ou contratos. Sem mudança de dados na instalação. Não ativa empresa. A migration 000217 não depende da 000215 reservada à PR #846.

O editor local continua no fluxo existente. Troca de empresa não deve reaproveitar o formulário de outro cliente. A ativação exige ainda concluir recuperação de credenciais, vínculos de responsáveis, revisão das fontes/rotas e homologação autenticada; nenhuma funcionalidade adicional foi ativada nesta etapa.
