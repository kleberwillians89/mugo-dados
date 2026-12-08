# C3a — bloqueio transacional dos escritores administrativos legados

A preparação comercial continua declarativa. A migration 000211 adiciona
membership_guard_enabled (false por padrão) à configuração comercial. A escolha
independent não ativa a trava. Não há botão, API pública ou ativação automática
nesta entrega. O piloto HTTP de empresa independente falha fechado se a trava
não estiver ativa. Nenhuma empresa existente recebe a trava na instalação.

Quando a trava estiver ativa, triggers impedem INSERT/UPDATE/DELETE legados em
client_memberships, client_member_permissions e user_invitations, inclusive
mudança de tenant, aceitação de convite legado e alterações indiretas pelo
trigger de confirmação do Auth. As cinco RPCs independentes previamente
revisadas registram um marcador interno de escopo (PID, transação, empresa e usuário)
numa tabela privada RLS e são as únicas vias de escrita de vínculos/permissões
admitidas nesse contexto, como service_role. O marcador é excluído antes do
retorno e revertido em qualquer falha. Não usa parâmetro GUC personalizado,
security definer nem privilégios elevados. Essas RPCs
também recusam gravações se a trava ainda não estiver habilitada. O marcador
não é uma credencial; o service_role é uma fronteira de confiança e nunca pode
ser exposto ao cliente. Não concede privilégios a anon/authenticated.

A mesma chave de advisory lock dos contratos serializa escritas comerciais e
administrativas por empresa. NOWAIT recusa disputas, sem gravar parcialmente
a instrução. A trava incide também nas operações legadas com actor global,
antes de gerar senhas/contas/convites pelas rotas antigas. Rotas antigas de
vínculo, permissão, status, senha, remoção, convite e link de ativação/exclusão
da empresa verificam a configuração, sem permitir contornar a trava pelo
papel de equipe. A exclusão direta da configuração protegida é recusada no
banco. A leitura e os fluxos de empresas sem trava preservam a semântica
existente; operações administrativas agora podem retornar conflito quando
disputam a trava comercial, ou 503 quando a configuração estiver indisponível.
Não é uma garantia de transação única para os escritores legados antigos
que continuam em uso em empresas não protegidas.

A futura ativação precisa ser deliberada: operação independente, pelo menos
um administrador pleno ativo local não interno, nenhum convite legado
pendente utilizável. A trava impede mudar o modo para agency_managed enquanto
estiver ativa. A mudança da flag não deve ser executada durante operações
legadas em andamento (especialmente Auth, que não compartilha a transação
do banco). Preparar uma transição auditada, interromper/drainar escritas
administrativas, revalidar vínculos/overrides e somente depois liberar a
empresa piloto. Não habilitar a trava agora.

Pendências antes da ativação: fluxo atômico específico de suporte Mugô,
provisionamento do primeiro admin e recuperação/convites verificados,
tratamento de inativos, revisão de papéis globais e alterações indiretas em
outras empresas que podem afetar a classificação interna, validação de
revogação de sessão, auditoria de todas as rotas/fontes/RLS, homologação
autenticada. Global admin não perde acesso de leitura ou acesso operacional
geral nesta entrega, mas suas antigas ações de escrita administrativa não
funcionarão em tenant protegido até existir fluxo revisado de suporte.
O piloto continua desativado. Não usar a trava como indicação de prontidão
comercial.

Testes: fixture PostgreSQL 17 com cinco RPCs permitidas, escritas legadas
recusadas, tenant não protegido preservado, proteção de convites e do último
admin na ativação, marcador excluído. Teste adicional local com dois
processos PostgreSQL: enquanto uma transação mantém o advisory lock da empresa,
escritas antiga e nova recebem conflito, sem alterar status/override; após
liberação, a RPC revisada funciona. Bateria backend completa e testes focados.
