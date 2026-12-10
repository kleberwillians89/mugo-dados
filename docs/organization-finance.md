# Gestão financeira da carteira — fundação em revisão

## Experiência da Mugô e das agências

Preservar a navegação e a página de entrada operacional atuais, incluindo o cliente Mugô. O Dashboard Gerencial é uma visão adicional; não substitui nenhum Dashboard individual. A Mugô terá uma organização própria com carteira explicitamente validada, não uma conversão automática de todos os clientes da plataforma. A experiência das demais agências usa o mesmo modelo. Rede Shopping é a demonstração genérica de quatro unidades.

Os sócios Danilo, Júlia e Kleber terão acesso financeiro da organização Mugô após concessão explícita e conferência das identidades. Nenhum administrador técnico da plataforma herda acesso financeiro das agências licenciadas. A lista de usuários e empresas será validada antes de criar a organização Mugô; não associar automaticamente contas de teste, empresas independentes ou dados de outros licenciados.

## Dados e cálculo

- Cadastro existente: tipo de vínculo, remuneração mensal e custo total opcionais, alocação declarada por empresa (0–100%, total máximo 100%); sem timesheet obrigatório. Usuário de cliente não é integrante da equipe por ter login. Não inferir alocação das permissões.
- Empresa: fee, outros custos diretos e margem desejada opcionais. Centro de custo interno (Mugô) separado de contratos externos; não inventar fee para ele.
- Competência mensal e revisões preservadas; nenhuma alteração salarial atual recalcula automaticamente meses anteriores. Valor desconhecido não é zero. Remuneração sem custo total não prova custo completo.
- A margem é contribuição estimada após custos diretos, não lucro líquido. Exibir headcount, FTE equivalente, custo alocado e não alocado, cobertura de dados, fee, margem e desvios. Sem preencher roster ou custos, não apresentar margem definitiva.
- Dinheiro em centavos BRL, alocação em pontos-base; rateio por maiores restos preserva cada centavo. Nenhum dado real foi usado nos testes.

## Entregue nesta PR draft

Módulo de cálculo (12 testes), migration 000231 privada, API de competência mensal (5 testes) e interface integrada ao Cadastro organizacional e ao Dashboard Gerencial. A migration permanece não aplicada. As três tabelas privadas não concedem acesso direto ao browser ou service_role. As RPCs públicas invoker são executáveis exclusivamente pelo service_role e encaminham para funções privadas que exigem autoridade financeira explícita, organização ativa e perfil gerencial elegível, inclusive para administrador global. A API usa sessão verificada e duas allowlists independentes, ORGANIZATION_ADMIN_PILOT_IDS e ORGANIZATION_FINANCE_PILOT_IDS, vazias por padrão. Nenhuma variável ou grant foi ativado.

As revisões são append-only, com compare-and-swap e validação de escopo canônico dentro da transação. Cada revisão preserva nomes e IDs do universo autorizado da competência. No mês civil corrente (São Paulo), a revisão pode ser atualizada com a composição canônica atual, mantendo as entidades anteriormente elegíveis naquela competência identificadas como históricas, sem conferir acesso operacional. Uma alteração de composição invalida a confirmação da equipe até nova revisão. O token de escopo e a versão são verificados na mesma transação, impedindo a gravação de uma tela desatualizada. Nas competências anteriores cuja composição mudou, as revisões existentes continuam somente leitura; correções excepcionais dependem de política posterior. O histórico é gerencial da organização que o registrou e não transfere dados financeiros a outra organização. O conjunto de candidatos inclui membros organizacionais ativos e pessoas explicitamente incluídas em additional_workforce por operação administrativa aprovada, para suportar os vínculos legados da Mugô sem inferir equipe a partir de acessos. Seleção e alocação são manuais. Nenhum cliente é contado automaticamente como trabalhador.

O Cadastro possui seção financeira própria, por pessoa/empresa e competência, exibida apenas após consulta autorizada; o Dashboard apresenta receita, custos, margem, headcount/FTE, equipe por cliente e centros de custo internos. O editor não é parte do formulário de criação de senha/usuário; o cadastro financeiro é preenchido separadamente após a pessoa estar elegível. Erros de gravação removem os dados da tela e exigem nova leitura. O dashboard individual permanece intacto.

Evidência local: 17 testes de cálculo e rotas, 14 frontend focados (4 novos da seção financeira), typecheck e SQL de fundação, dashboard, autoridade financeira, revisões imutáveis, conflitos, isolamento e revogação passaram. Nenhum salário real foi cadastrado. Testes adicionais de reconciliação: preservação de revisão, unidades e pessoas históricas, inclusão de novos elegíveis e recusa de token de escopo anterior.

## Portão de liberação

Ainda requer revisão independente, homologação autenticada com duas organizações e sessões reais, múltiplas instâncias, reconciliação de composição com sessões reais, autoridade financeira e política de retenção/exclusão. Revisar também a separação de logs, telemetria, cache e exportações gerais. As concessões de autoridade e workforce são administrativas, não há interface delegada de gestão dessas concessões. Definir e auditar a carteira da Mugô e os usuários antes de qualquer vínculo real. Não aplicar 000231, habilitar pilotos ou conceder direitos em produção até concluir esses portões.

## Demonstração

A #921 incorporou apenas seed local validado (4 unidades, 64 rascunhos, 174 tarefas, 144 eventos); não está em produção. Preparar implantação separada com isolamento, nenhuma publicação/integração real, piloto gerencial explícito e validação no Render/Vercel. A autorização operacional das tarefas/aprovações e testes de Storage permanecem pendentes. Não contornar o guard do seed local para executar em produção. Render conectado: serviço mugo-dados, branch main, deploy automático; a publicação da #921 foi confirmada como live, sem as variáveis de piloto organizacional cadastradas no serviço. A ativação gerencial requer seed de implantação separado, revisão do escopo de visibilidade, autorização explícita e configuração de allowlist no backend e flag no build do frontend. Não habilitar operação, integrações ou publicação automática. Nenhum ambiente ou flag alterado nesta PR.
