# Organização licenciada — portões de liberação da PR #905

Estado: desenvolvimento em draft; não aprovado para implantação nem para contas reais.
Escopo: agência licenciada ou rede de empresas, gestor geral com leitura consolidada, administrador com Cadastro organizacional e funcionários com acessos individuais por empresa. Preservar Dashboard individual, BYOK, Mugô global e Cadastro direto existente. Nenhum nome ou dado da agência prospectada no código ou seeds.

## Entregue e validado em desenvolvimento

- Organização, associações, integrantes, papéis gerenciais separados da operação, versões e auditoria.
- Permissões operacionais explícitas no vínculo canônico; proveniência, proteção de vínculos diretos, revogação transacional e áreas locais por empresa.
- Seletor de organização separado do seletor operacional; Cadastro nominal e edição de permissões/áreas com revisão anterior.
- Convite opcional com reserva/aceite autenticado no servidor, entregue no aplicativo.
- Criação direta integrada ao Auth (reserva idempotente, retomada de resultado incerto), primeiro acesso verificado no servidor com encerramento comprovado de sessões, dispensa explícita para contas de teste da Mugô, cancelamento em quarentena, convite com entrega no app e aceite autenticado.
- Bloqueio de tomada de conta organizacional pelo Cadastro de empresa existente (senha e vínculo sem consentimento).
- Trava de instalação da 000228 quando o papel de migration não ignora RLS em `auth.users`.
- Homologação autenticada em ambiente descartável (Postgres 17 + GoTrue + PostgREST + backend): 78/78 originalmente; 80/80 na revisão independente, incluindo sessão paralela previamente autenticada.
- Revisão de isolamento da sessão: chamadas organizacionais não herdam X-Client-Id, sessão divergente e modo local são recusados, troca de identidade limpa contexto anterior, callback de editor desmontado não altera o novo contexto.
- Testes automatizados em fixtures isoladas e regressões de UI. Não equivalem à validação de navegador com Auth real.

## Portões obrigatórios ainda abertos

1. **Identidade e primeiro acesso — implementado e revisado em ambiente descartável; falta conferência no ambiente de homologação real.** Requisitos: Responsável técnico revisar e completar a integração do Cadastro direto com o Auth existente, inclusive recuperação de uma criação de resultado incerto. Usuário real externo inicia sem direitos operacionais; comprovar troca efetiva da senha inicial e invalidar sessões anteriores antes de habilitar o vínculo. Não aceitar uma confirmação exclusivamente do navegador, nem metadados editáveis como autoridade. Preservar o cadastro de teste pela Mugô conforme política explícita. Convite complementar, nunca obrigatório; vincular conta existente somente por consentimento autenticado. Não permitir que administrador local assuma conta já existente. Nenhuma senha ou segredo em logs, auditoria ou resposta de API. A revisão independente corrigiu cache de sessão para logins reservados, comprovação inequívoca de encerramento e preservação da senha original em retomadas.
2. **Revisão de autorização completa.** Confirmar no banco de homologação as ACLs e schema expostos, todas as políticas e funções RLS, storage/buckets, fluxos de Auth, writers legados, caminhos de agregação, jobs, IA, chat e acessos por IDs. Verificar que os direitos organizacionais não vazem para empresas externas, que a seleção comercial seja exigida nos caminhos operacionais e que a ausência da configuração falhe fechado. Não considerar o conjunto de testes parcial uma prova de cobertura integral. Validar também efeitos reais das áreas em tarefas e aprovações.
3. **Homologação da cadeia de migrations.** Base main atualizada; resolver conflitos sem reverter mudanças alheias. Confirmar ledger, dependências 000205–000211 e posteriores, compatibilidade da migration 000228 com schema real, privilégios do executor e schema cache. Executar cadeia em ambiente descartável com dados sintéticos e verificar isolamento e regressões. Não aplicar em produção. Ordem obrigatória: schema validado primeiro; todas as instâncias compatíveis depois; somente então habilitar flags restritas. Plano de reversão que não desproteja vínculos criados.
4. **Homologação autenticada.** Usar organizações fictícias A (quatro unidades) e B (ao menos uma), contas separadas, sem dados ou integrações reais. Testar cada papel, criação direta, primeiro acesso, convite opcional e revogação. Gestor A sem operação entra na carteira e não acessa módulos/IDs de unidades; administrador A gerencia apenas sua carteira; funcionário A com duas unidades opera somente as duas e os módulos autorizados; cliente/unidade A1 não vê A2 nem B; gestor/funcionário B não vê A; Mugô mantém acesso global conforme política. Testar mudança de sessão, reload, back/forward, URL, API, RLS, storage, operações simultâneas, tentativa de repetição e revogação com sessão já aberta. Provar preservação de acessos diretos de outra empresa e bloqueio de elevação de privilégios. Registrar resultado e evidência sem segredos.
5. **Liberação.** Só retirar draft após revisão de segurança independente, aprovação dos checks na árvore final e evidência dos portões anteriores. Não ativar piloto automaticamente. Dashboard consolidado de fluxo/resultados e demonstração Rede Shopping são entregas funcionais seguintes; não substituir o Dashboard existente por uma simples lista de empresas.

## Estado das configurações

Manter VITE_ORGANIZATION_PILOT, ORGANIZATION_ADMIN_PILOT_IDS e ORGANIZATION_OPERATIONAL_PILOT_IDS desabilitados/sem novos valores. Não modificar contratos comerciais existentes, COMMERCIAL_ENFORCEMENT_TENANTS, credenciais, permissões de produção ou integrações reais nesta revisão. Não converter empresa legada automaticamente.

## Evidência desta revisão

Versão anterior: quatro workflows GitHub concluídos com sucesso. Revisão adicional local: 41 testes focados de API/frontend e 60 testes de navegação/rotas públicas/authNavigation, typecheck aprovados. Não houve execução autenticada em ambiente publicado. O escopo desta revisão foi exclusivamente isolamento de contexto no frontend e documentação.


Revisão independente sobre d11109c: 4.142 testes de backend executados (1 ignorado, sem falhas); 1.485 testes de frontend aprovados; typecheck aprovado; 80/80 verificações autenticadas em stack descartável com dados sintéticos. A sessão paralela foi autenticada no backend antes da troca e recusada depois. Não houve staging remoto disponível, nem homologação de toda a cadeia ou de múltiplas instâncias. Os portões 2–5 permanecem abertos; não ativar o piloto.
