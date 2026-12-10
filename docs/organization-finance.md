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

Módulo puro de cálculo com validação dos escopos informados pelo servidor, 12 testes unitários e migration 000231 privada, ainda não aplicada. Tabelas vazias, RLS, nenhum grant de leitura/escrita ao browser ou service_role. Função privada de autorização exige grant financeiro explícito, organização ativa e perfil gerencial elegível (inclusive para administrador global); read/write separados. SQL valida negação por padrão, isolamento entre carteiras, revogação, papéis e ACL. Não há endpoint de leitura ou escrita financeiro nesta versão, nem tela financeira, nem dados de salários persistidos.

## Portão de liberação

Concluir operações transacionais de leitura/escrita com autorização fresca, histórico e controle de concorrência por versão; validar escopo na fonte canônica, inclusive membros operacionais preexistentes da Mugô. Separar payload financeiro dos rosters normais, logs, telemetria, cache e exportações gerais. Autorizar explicitamente administração das concessões e impedir autoelevação; revisar proteção de backups, exclusão e retenção, trilha de auditoria sem valores. Homologar casos de desvinculação, troca de sessão, outro tenant, valor ausente, mês fechado e múltiplas instâncias. Integrar campos ao Cadastro existente e rentabilidade ao Dashboard organizacional. Não aplicar migration ou conceder direitos em produção até a revisão completa.

## Demonstração

A #921 incorporou apenas seed local validado (4 unidades, 64 rascunhos, 174 tarefas, 144 eventos); não está em produção. Preparar implantação separada com isolamento, nenhuma publicação/integração real, piloto gerencial explícito e validação no Render/Vercel. A autorização operacional das tarefas/aprovações e testes de Storage permanecem pendentes. Não contornar o guard do seed local para executar em produção. Nenhum ambiente ou flag alterado nesta PR.
