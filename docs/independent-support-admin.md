# C3b — suporte global de administração local

A equipe global ativa Mugô (platform_admin ou agency_admin ativo) pode preparar
o primeiro administrador local a partir de um vínculo existente ativo, regularizar
um perfil administrativo legado, ou retirar sua administração, desde que reste
outro administrador local pleno ativo. O escopo é a empresa explicitamente
selecionada e declarada independente; a operação funciona tanto antes como
depois da trava administrativa. Não cria conta, não aceita convite, não altera
senha, status, outro vínculo ou papel global. Gestora vinculada e administradores
locais não adquirem autoridade global. O alvo não pode ser interno ou o ator.

O mesmo Cadastro de Usuários mostra os controles de suporte apenas à equipe
global autorizada; a consulta de configuração é explícita e falha fechada nas
mutações legadas da equipe se indisponível. Quando protegida, a empresa não
oferece as antigas ações de vínculo, senha, status, criação e permissões.
Áreas continuam no fluxo já revisado. Não há novo menu. Antes da confirmação
a tela lê o snapshot versionado; mudar de empresa, contrato ou permissões
impede usar uma confirmação obsoleta. A confirmação avisa que os overrides
anteriores do alvo serão removidos, inclusive geração paga de IA; não há
concessão automática de opt-ins. A redefinição de um administrador existente
é deliberada e igualmente auditada.

Migration 000212: duas funções service-only, security invoker; guarda global
revalidada no banco, locks NOWAIT, snapshot exato, escopo privado da 000211
quando protegido. Alteração e auditoria em plataforma na mesma transação,
inclusive rollback da alteração se auditoria falhar. Nenhum registro alterado
durante a instalação. Nenhum tenant ativado.

Limites: a entrega não conclui toda a administração de suporte; ainda faltam
provisionamento sem vínculo existente, recuperação de credenciais, gestão de
usuários inativos, edição de permissões e ciclo de vida pelo suporte global,
vínculo/desvínculo de responsáveis Mugô, auditoria de alterações de papéis
globais noutras empresas e transição protegida com escritores legados drenados.
Antes de ativar, validar todos os módulos/fontes, RLS e fluxo autenticado.
