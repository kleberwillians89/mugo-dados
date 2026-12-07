# Relatório — autorização de geração independente

O Cadastro mantém os códigos existentes e separa o consumo da contribuição:
- social_report.view: visualizar, consultar e exportar relatórios já registrados.
- social_report.edit: comentários, decisões e captura de evidências sem geração nova.
- social_report.generate: preparar o Relatório Estratégico com IA, podendo reutilizar resultado salvo. Requer visualização, mas não edição.

A autorização de geração não vem com perfil, Ver tudo nem Acesso total do cliente. Somente um administrador com acesso total da empresa ou equipe Mugô concede ou retira. Usuários com gestão delegada não alteram essa autorização; seus saves preservam a linha do banco, inclusive se a leitura anterior estiver desatualizada. Um administrador de cliente pode autorizar/revogar sua própria geração pelo Cadastro, excepcionalmente: o backend verifica novamente o acesso ativo e exige que todos os demais códigos, flags e perfil permaneçam iguais. Outras alterações do próprio acesso continuam proibidas. A equipe Mugô mantém os papéis internos já existentes; gestora de conta só na empresa vinculada.

A rota POST strategic/prepare exige autorização explícita no servidor e verifica o acesso atual sem usar o cache curto de permissões. Falha de verificação não autoriza chamada ao provedor. O frontend não usa o papel administrativo como fallback para geração. A consulta, PDF, comentários e memória não dependem dessa autorização. O relatório social anterior (operações exclusivas da equipe Mugô), outros módulos e demais funcionalidades de IA permanecem com as regras anteriores.

A migration 000202 estende a constraint de client_member_permissions exclusivamente a social_report.generate; não concede permissões automaticamente e não modifica linhas, políticas, RLS, roles ou grants existentes. Aplicar apenas após autorização e conferir ausência de colisão na main e no histórico de migrations. Após merge/deploy, o administrador deve conceder explicitamente aos usuários responsáveis, inclusive a si quando desejar. O aviso de consumo e a confirmação permanecem.

Testar autorização e revogação, leitura sem gerar, geração sem edição, contribuição sem gerar, conta inativa, erro de banco, troca de empresa e acessos da equipe. O controle financeiro geral e limites por empresa ficam fora desta entrega.
