# C3e — ciclo de vida pelo suporte global

Permite que o administrador global ativo Mugô (platform_admin ou agency_admin ativo) gerencie vínculos ordinários locais de empresa explicitamente declarada independente, antes ou depois da cerca administrativa. Não concede direito ao account_manager vinculado. Não administra identidades internas, o próprio ator, administradores locais ou viewers com acesso total. Administrador local ativo deve passar pelo fluxo existente de retirada de administração, com proteção do último administrador, antes de se tornar elegível.

- Desativar suspende somente o vínculo selecionado, conserva as permissões armazenadas e não toca na identidade.
- Reativar restaura somente o vínculo, em perfil personalizado sem permissões ou visão total. Overrides antigos, inclusive geração paga de IA, são removidos com confirmação explícita; a administração local concede os novos acessos. Áreas existentes são preservadas.
- Remover exclui apenas o vínculo escolhido, suas permissões e áreas locais (FK cascade da 000205), sem alterar a conta ou os demais vínculos.

O Cadastro reutiliza Desativar/Reativar/Remover. A confirmação compara empresa, usuário e status e usa uma revisão do snapshot atual; a função final verifica autoridade e snapshot sob locks NOWAIT. Auditoria transacional, escopo privado da 000211 em empresa protegida. Sem chamadas ao Auth. Instalação aditiva, sem modificar dados e sem ativação. Fluxo local anterior e operação agência preservados.

Migration 000216 independente da 000215 (a 000215 está em PR draft e não deve ser aplicada). Os testes PostgreSQL encadeiam até a 000214 e a 000216; A identidade exata da 000215 fica reservada no contrato de bootstrap, seguindo o precedente das PRs independentes; o teste recusa outro arquivo com esse número ou duplicidade. A sequência deve ser conciliada quando a 000215 for concluída. Não ativar nenhuma empresa até concluir a recuperação de credenciais, gestão de permissões global, responsáveis, revisão dos escritores legados e homologação autenticada.

Validação local: 41 testes backend da família independent, 20 testes frontend focados, TypeScript, PostgreSQL 17 com migrador NOSUPERUSER, inclusive isolamento de vínculo compartilhado, cascata local de áreas, perda de permissões antigas na reativação, escopo guardado e rollback de auditoria.
