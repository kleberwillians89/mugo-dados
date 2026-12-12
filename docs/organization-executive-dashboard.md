# Dashboard Gerencial — carteira, rentabilidade e escopo

## Especificação aprovada em 10/12/2026

A gestão da organização mede a relação econômica e comercial da agência com
cada cliente. Não reproduz os dashboards operacionais individuais, nem
cria score de performance do cliente. O gestor decide se o contrato é
rentável, se a equipe está dimensionada, se a produção extrapola o escopo
e se o volume de refações sinaliza desgaste da relação.

- Consolidado mensal e comparação da carteira, com seleção de uma empresa
  para os boxes individuais; suportar dezenas de empresas sem multiplicar
  dashboards. Link para o dashboard operacional apenas se houver autorização
  operacional independente.
- Fee mensal, custo alocado de equipe, outros custos diretos, resultado
  direto e margem. Reutilizar competência mensal, alocações explícitas,
  FTE e histórico da #922. Não inferir dedicação a partir de acesso.
  Dados ausentes não são zero; não divulgar dados financeiros a quem não
  tiver autorização financeira expressa, inclusive administradores globais.
- Quantidade de pessoas, dedicação proporcional e custo por departamento
  quando a informação estiver disponível de forma autorizada. FTE é
  equivalente de dedicação, não contagem de funcionários.
- Investimento do cliente em mídia no período. Separado de fee e custo da
  agência. Reutilizar fontes de mídia existentes, respeitar moeda e
  cobertura; não somar moedas incompatíveis nem estimar gasto ausente.
- Escopo mensal opcional, configurado administrativamente, com competência
  histórica. Comparar trabalhos executados contra contratados quando houver
  um limite definido; não inferir escopo por histórico ou tarefas abertas.
- Trabalhos executados: unidades de trabalho concluídas no período, sem
  duplicar a peça e o cartão que a acompanha. Antes de substituir o
  indicador anterior, validar quais tipos de entregáveis representam uma
  unidade de trabalho, como tratar tarefas auxiliares e reaberturas.
- **Refações solicitadas pelo cliente**: contar o total de rodadas de pedidos
  de alteração de cliente no mês, e não o número de peças distintas.
  Cinco rodadas reais da mesma peça = cinco. Não contar refações internas,
  comentários, movimentos manuais ou simples edições. Não duplicar
  registros espelhados entre aprovação, calendário e Kanban. Verificar
  origem/ator e rastreabilidade em cada fluxo; quando não houver evidência
  confiável de equivalência ou autoria, indicar cobertura limitada.
  Validar explicitamente os eventos de links de aprovação, revisão final
  e de tarefas independentes, incluindo reenvio/idempotência.
- Não incluir alcance, engajamento, conversão, tarefas abertas, atrasos,
  aprovação interna ou outras métricas de gestão operacional no novo
  Dashboard Gerencial. As respectivas telas e serviços permanecem intactos.

## Navegação

Um seletor único apresenta somente os contextos recebidos do backend,
em grupos de organizações e empresas, preservando o seletor atual dos
usuários que não possuem contexto gerencial. Organização não é tenant
operacional; não altera a empresa ativa por inferência. A barra lateral
gerencial apresenta Dashboard e Configurações (Empresas e Cadastro);
Cadastro somente para administradores. Troca para uma empresa passa pelo
controle operacional já existente. O frontend nunca concede acesso.

## Entregas e dependências

Esta PR entrega a navegação e a entrada autorizada no dashboard individual.
Mantém o dashboard de tarefas anterior até a substituição por métricas
gerenciais validadas, sem representar tarefa concluída como trabalho
executado ou somar os eventos de alterações antigos como pedidos de
refação. A #922 continua draft e separada da publicação em produção.
A integração deverá preservar as restrições de acesso financeiro, a
privacidade, o histórico, a concorrência e as regras de dados ausentes.
Não habilitar flags financeiras ou operacionais sem o aceite correspondente.


## Integração em draft (#922)

A interface de carteira usa a competência única e a leitura financeira
autorizada, sem editor no Dashboard. O campo de escopo mensal opcional faz
parte da revisão financeira. Zero informado é distinto de campo ausente.
O RPC 000232 é aditivo, independente da leitura financeira, e entrega
somente contagens agregadas da carteira ativa. As fontes disponíveis não
permitem certificar cobertura integral: os entregáveis explícitos e cartões
de calendário concluídos são contados sem somar os requisitos associados ao
mesmo cartão; cartões legados sem classificação ficam fora do total. O
histórico de solicitações de calendário usa studio_team_events (ambas as
entradas de cliente), sem somar studio_approval_events ou seus espelhos no
Kanban. Tarefas independentes só contam eventos cliente, não internos.
Falhas de notificação, reenvios históricos sem idempotência, reaberturas,
exclusões e decisões de entregáveis ainda impedem afirmar que o total
representa todas as rodadas reais. Não há comparação automática com o escopo.
O valor de mídia permanece indisponível: não há consolidação comprovada de
moeda, conta e cobertura. Nenhum valor fictício substitui dados ausentes.
Esta entrega continua draft, não aplicar 000231/000232 nem habilitar
financeiro até a homologação; a cobertura desses indicadores precisa ser
resolvida antes do aceite comercial.


## Rede Shopping — demonstração exclusivamente sintética

Cenário determinístico de leitura por competência, identificado na interface como fictício.
Somente o UUID reservado da Rede Shopping com exatamente as duas unidades
ativas reservadas pode recebê-lo, e somente depois da autorização normal
do RPC gerencial. Nenhuma linha é gravada em cadastro financeiro, nenhuma
identidade real é usada, nenhum acesso é concedido, e nenhuma chamada de
mídia é efetuada. O cálculo usa a função financeira existente sobre oito
profissionais fictícios em memória, retornando agregados e detalhes sintéticos. A origem
fictícia nunca é aplicada a uma carteira real ou mista. Os valores reais
não preenchidos continuam ausentes; o financeiro real depende de sua
autorização explícita. O cenário demonstra a comparação do escopo
contratado e não certifica a cobertura dos indicadores operacionais reais.

## Visão Financeiro / Operacional — modelo aprovado

O comparativo apresenta uma métrica por vez, com barras horizontais,
ordenamento, busca por nome e detalhe individual. Valores negativos
aparecem à esquerda do zero; valores ausentes não são zero. A visualização
financeira depende da autorização financeira ou do cenário sintético
isolado já documentado. O dashboard permanece somente leitura.

O modelo gerencial é declarado no cadastro financeiro da competência
(`agency` ou `network`); não se presume um tipo para dados reais. O tipo
fica na revisão histórica, e não altera outras competências. A rede usa
centros internos, sem fee, comissão ou margem contratual; o escopo vira
planejamento opcional de entregas. A Rede Shopping demonstra esse modelo
com R$ 31 mil de custos diretos e R$ 90 mil de mídia, sem receita fictícia
de agência. Para agência, a remuneração adicional de mídia pode ser
inexistente, incluída no fee ou percentual sobre base contratual declarada.
O cálculo em centavos arredonda a remuneração uma única vez, e a margem
usa receita própria (fee + remuneração adicional), nunca a verba de mídia.
Termos desconhecidos não produzem receita ou margem definitiva. O
investimento declarado no mês é separado dos demais custos diretos; a
base da comissão é declarada separadamente, pois pode divergir do gasto.
Não inferir moeda, base de remuneração, cobertura ou percentual pelas
integrações. A automação das métricas reais continua pendente. Nenhuma
nova migration é necessária para os campos opcionais do snapshot JSON
versionado. Nenhuma alteração no fluxo operacional.

### Investimento observado nas integrações

A consulta de leitura gerencial (000232, ainda não aplicada) separa
Meta Ads e Google Ads, usando os fatos diários da conexão/conta selecionada
com moeda BRL evidenciada nos metadados existentes. Exclui conexões
ambíguas e contas compartilhadas dentro da carteira. Não consulta
credenciais, não chama as plataformas e não soma gastos de moedas
diferentes. O resultado é explicitamente parcial: não prova cobertura
integral, nem ausência de gasto quando não há registros. A declaração
financeira mensal continua sendo a fonte do total de mídia e da base
contratual; não é substituída automaticamente. A evidência dos provedores
aparece separadamente no detalhe financeiro e no comparativo.

A leitura dos gastos reais exige a flag financeira e autorização financeira explícita revalidada no mesmo snapshot SQL; a função gerencial por padrão não retorna gastos.

## Aprofundamento gerencial — próxima revisão

Os cartões de equipe, outros custos e custos diretos abrem o Drawer
existente, com composição em gráfico de rosca e detalhamento por
categoria. O escopo do consolidado acompanha a competência financeira,
inclusive rótulos históricos. Um único setor de custo declarado por
profissional na competência evita distribuir o mesmo custo duas vezes;
não se inferem setores pelas permissões ou pelos departamentos operacionais.
A discriminação opcional das despesas deve reconciliar exatamente com o
total, e não inclui equipe nem verba de mídia. Os registros legados
agregados continuam válidos; ausência não é zero. Os campos opcionais
usam o snapshot JSON existente, sem nova migration.

A Rede Shopping recebe nomes fictícios e despesas discriminadas,
mantendo o isolamento reservado. A interface não expõe detalhamento
nominal real nesta revisão: a autorização financeira atual é integral,
não segregada por granularidade; o financeiro real continua desabilitado.
Antes de habilitá-lo será necessário implementar autorização efetiva no
backend para leitura agregada versus individual (inclusive considerar
inferência em setores de uma única pessoa). Esta entrega não promete
essa separação.

Simulador: próxima etapa, em memória, sobre cópia virtual da competência;
ações genéricas (Contratar, Desligar profissional, alterar custo,
redistribuir, alterar contrato/despesa etc.), parâmetros livres,
alterações combináveis, sem IA obrigatória ou gravação de operação.
Custos extraordinários e período devem ser explícitos; não inferir
produtividade, receita ou redução de qualidade de alterações de pessoal.
IA opcional deverá propor premissas revisáveis, com autorização financeira
e minimização de dados. Não implementado nesta revisão.

### Refinamento visual e atenção gerencial

Estilos restritos à visão organizacional. Um alerta de margem negativa
usa somente valores calculados e autorizados; alerta de excesso de
escopo permanece restrito à demonstração enquanto a cobertura real não
for certificada. A ação Analisar filtra a carteira e seleciona o indicador
e a empresa correspondente; Ver todas restaura a carteira.

Evolução financeira sob demanda, até seis competências, sem IA e sem
novo RPC. Reutiliza a leitura autenticada já existente, com cancelamento
ao fechar ou trocar contexto. Somente revisões reais registradas e de
mesmo modelo gerencial entram na série; lacunas não são preenchidas nem
interpoladas. A carteira pode mudar entre competências. Rede Shopping
usa uma série sintética determinística coerente com os totais mensais,
preservando a referência de dezembro. Nenhum registro histórico fictício
é gravado no banco. A série não significa previsão.


### Simulador de cenários — primeira fatia demonstrativa

Somente a Rede Shopping reservada, a partir da resposta sintética autorizada, tem acesso ao Drawer. O cálculo puro em centavos usa custos alocados da competência, nunca o cadastro de profissionais reais. Alterações combináveis de contratação/desligamento (valores informados, sem alterar pessoas ou FTE), aumento/redução de equipe, transferência entre unidades, outras despesas, mídia e custo extraordinário único. Horizonte explícito de 1 a 12 meses com repetição constante das premissas. Compara referência e cenário, inclusive custo direto por unidade, sem confundir mídia com custo direto. Valores ausentes não são zero; saldos negativos e transferências inválidas são rejeitados. Nenhum RPC adicional, persistência, IA ou efeitos operacionais. Fechar ou trocar competência/contexto descarta o cenário. Ações nominais, agência real, comparação entre dois cenários independentes e permissões financeiras granulares permanecem pendentes.

### Comparação de alternativas — segunda fatia demonstrativa

Modo opcional de comparação no mesmo Drawer, sem página nova. A e B começam na mesma referência mensal e compartilham horizonte de 1 a 12 meses. As listas de alterações são independentes: criar, remover ou reiniciar uma alternativa não altera a outra. A opção de cenário único preserva A; B fica em memória enquanto o Drawer estiver aberto. A comparação mostra os dois custos diretos projetados, a diferença de cada alternativa perante a referência e B menos A, no consolidado e por unidade; mídia é mantida separada. O custo extraordinário incide uma única vez. Se uma alternativa ficar inválida (inclusive por retirada de alteração anterior), a comparação é suspensa até revisão; valores desconhecidos não viram zero. Menor custo não equivale automaticamente a melhor decisão. Sem IA, persistência, novo endpoint ou alteração de operação.

Permanece restrito à Rede Shopping fictícia. As permissões granulares já têm fundação técnica na migration 000233, ainda não implantada; não há liberação de dados reais, alteração de contrato/receita de agência, concessão pelo Cadastro, previsão de produtividade nem consulta à IA nesta etapa. Fechar ou trocar competência/contexto descarta A e B.

### Consulta gerencial opcional à Mugô IA — terceira fatia demonstrativa

A consulta aparece no mesmo Drawer somente após uma hipótese válida e a capacidade explícita retornada pela API. A lista ORGANIZATION_SCENARIO_AI_DEMO_ACTOR_IDS é vazia por padrão e independente do piloto organizacional. Só permite os atores verificados e a organização reservada Rede Shopping; o POST revalida o escopo exato de duas unidades ativas a cada consulta. Nenhuma configuração ou concessão real foi ativada. Consentimento booleano obrigatório e aviso de possível consumo de créditos antes de cada tentativa. O formulário não envia texto livre, nomes, identidade do usuário, dados de pessoal, referência financeira ou resultado do browser. O backend reconstrói a referência sintética, valida alterações tipadas e recalcula cada alternativa independentemente. Envia ao provedor somente valores em centavos, hipóteses, horizonte e rótulos genéricos de unidades.

Reutiliza a camada central de credenciais/modelo, controles de habilitação da IA e contabilização de uso da unidade demonstrativa reservada 1 (não um cliente real ou o X-Client-Id enviado pelo navegador). Uma chamada estruturada, limite solicitado de 1800 tokens e timeout de 45 segundos, sem contexto de marcas, histórico de conversas, pesquisa externa, ferramentas, ações ou nova persistência de cenários. Não usa o fluxo de auditoria de marca que adicionaria nomes de outros clientes ao prompt. A saída textual é validada, exibida sem HTML e limitada a leitura, riscos, premissas e próximos passos. Os valores calculados pelo simulador prevalecem. Não há presunção de receita, produtividade, capacidade ou execução de decisões. O usuário deve revisar a saída. Alterações ou fechamento invalidam a consulta local; abortar a requisição no browser não garante cancelamento do consumo já iniciado no servidor/provedor. Repetição requer nova autorização. Rate limit atual é local por processo, não uma franquia distribuída; antes de ativação, definir orçamento do piloto e limites globais de uso. A unidade de cobrança deve ser conferida e aprovada expressamente.

Testes locais com provedor mockado (nenhuma chamada real de IA): validação de consentimento estrito, autoridade e escopo, referência regenerada, minimização, cálculo independente, erro sanitizado, ausência de consulta automática e descarte de resposta obsoleta. 47 testes backend focados, 34 frontend em 6 arquivos e TypeScript aprovados. Todos os checks GitHub do commit 7761fbc5 aprovados. Homologação do provedor, custo, visual e autenticação real ainda pendente. Não publicar automaticamente nem aplicar migrations em produção. O modo de agência real, permissões pelo Cadastro e ações nominais permanecem fora do piloto.

### Acabamento da visão executiva

Financeiro e operacional convivem na mesma página, sem alternância obrigatória. O primeiro somente aparece quando o financeiro já foi autorizado; as medidas e os detalhamentos continuam sujeitos ao nível de acesso. Cada dimensão possui seus próprios filtros, seleção, ordenação decrescente e atenção gerencial. A carteira mostra aproximadamente cinco linhas em uma área rolável (altura responsiva, nomes longos podem ocupar mais espaço), com expansão no próprio box e sem truncar o universo do ranking. Valores desconhecidos continuam ao fim, inclusive na ordem crescente.

Evolução financeira em três cartões na página, reutilizando uma única série de até seis competências para os cartões e seu detalhamento. Histórico real continua sujeito às autorizações e modelo gerencial de cada competência; não se interpolam lacunas. A consulta é iniciada ao exibir a visão financeira, sem IA, sem novos endpoints e sem duplicar buscas ao abrir um gráfico. Formulário do simulador tem contorno suave, abas agrupadas e botão de adição em linha própria.

A implantação da carteira real da Mugô é uma etapa separada. Identificar os oito cadastros existentes (Mugo, Curavino, Doctor Face, Latinas, M2, Mila, Ruah Parfums, Ta chegando app), confirmar IDs e vínculos ativos, separar a própria Mugô dos contratos externos e verificar permissões antes de cadastrar dados financeiros ou habilitar a IA. Não criar tenants duplicados, mudar acessos operacionais ou importar valores fictícios.

### Carteira real da Mugô: autorização gerencial explícita (000234)

Organizações existentes preservam a política legada por padrão. A modalidade explicit_management exige membership ativo de gestor ou administrador, mesmo de administradores globais; a descoberta e o acesso direto ao overview, dashboard, executivo, financeiro e roster são revalidados. O backend aplica a barreira a todas as rotas organizacionais; a modalidade explícita não utiliza os escritores legados de acesso operacional ou convites. O financeiro continua independente e a revogação gerencial também desativa eventual autorização financeira para evitar reativação latente. O Cadastro permite ao administrador explícito conceder Visão Geral a uma conta existente, confirmada, identificada por e-mail exato, e revogar um gestor com versão atual; não cria usuários nem modifica memberships operacionais. A auditoria registra mudanças sem e-mails. A administração inicial é separada da leitura de gestor.

Os oito cadastros reais encontrados na consulta de dezembro estão em invitation_pending: a associação ativa da organização explícita permite sua leitura gerencial sem aceitar convites nem mudar status cadastral. Inativos não entram nos indicadores. Os dados operacionais continuam parciais, sem números fictícios. O financeiro deve permanecer desabilitado até confirmação das autoridades, migrações e competência real; nenhuma receita ou despesa presumida.

Ordem de implantação: confirmar 000233 no banco (a consulta inicial encontrou somente read_month antigo), aplicar 000233 se ausente, aplicar 000234, publicar backend/frontend desta PR e validar as duas modalidades autenticadas. Somente então habilitar o UUID da Mugô na allowlist administrativa, preservando os IDs existentes. Inicialização transacional e auditada da organização explícita e dos oito vínculos, com somente Danilo administrador e Julia/Kleber gestores. Nenhum acesso financeiro/IA concedido por essa inicialização. Não alterar status/convites, permissões preexistentes ou administradores globais. A aprovação da CI e a homologação autenticada são portões de ativação.

### Indicadores de inteligência operacional — demonstração e cobertura

Sem novo módulo financeiro, lançamento de caixa ou cadastro adicional. Na Rede Shopping reservada, os comparativos e detalhes exibem custo direto por entrega (centavos do custo direto alocado sem mídia / entregas) e solicitações por 100 entregas (eventos de solicitação no mês / entregas no mês × 100; não taxa de peças refeitas nem coorte). Denominador zero ou valores desconhecidos produzem ausência de indicador, não zero. A relação é demonstrativa, não uma medição individual da peça.

Nas organizações reais, o cartão e comparativo de cartões concluídos sem classificação de entregável mostram uma lacuna já identificada pelo RPC executivo, sem somar esses cartões às entregas. Os dois índices derivados permanecem restritos à demonstração até validar cobertura, unidade contratual e comparabilidade das entregas e custos; não se presume percentual de refação, prazo ou produtividade. Não há alterações de API, permissões, banco, IA, ou novos campos de preenchimento.

### Demanda estimada por departamento e empresa — demonstração

O painel de demanda usa somente o exemplo reservado da Rede Shopping em dezembro/2026, com 50 e 45 trabalhos planejados respectivamente, distribuídos por tipo, e referências de duração e capacidade inteiramente fictícias. Filtros de departamento e empresa, demanda total, ocupação estimada, déficit/capacidade remanescente, participação por unidade e amostras ilustrativas são calculados localmente. As horas por departamento não são horas efetivamente trabalhadas. Não somar os volumes de departamentos como entregas distintas. O mínimo ilustrativo de 10 amostras por tipo impede o cálculo com dados insuficientes; não é um limiar estatístico homologado.

Auditoria agregada e somente leitura da carteira real da Mugô, em 12/12/2026: 39 cartões, 18 vinculados ao calendário ou origem calendar, 3 cartões com início explícito por evento manual/reabertura, nenhum com envio interno posterior na mesma trilha e 5 sem categoria. A consulta não reconstrói todos os fluxos de Social Media e não certifica cobertura do histórico. Portanto a estimativa real permanece indisponível. Próxima fase: validar fonte canônica, pareamento de transições, sobreposição, tempos de espera, classificação por tipo e departamento, histórico e disponibilidade operacional. Sem dados nominais adicionais, API, persistência, IA, alterações financeiras ou novos campos.

Ajuste da demonstração: o filtro oferece Social Media (substitui Criação nesta visão), Redação, Atendimento, Planejamento, Produção e Mídia. Os três novos setores têm tipos de trabalho, volumes, amostras e capacidade fictícios próprios; os 95 trabalhos do planejamento de conteúdo não são automaticamente replicados neles. Nenhum departamento real é criado, renomeado ou alterado no Cadastro.

### Dashboard gerencial exclusivamente operacional — revisão

A Visão Geral não consulta mais o endpoint de finanças real, nem monta Indicadores financeiros, Carteira financeira, Evolução financeira ou detalhamentos de custos. Os cinco gráficos operacionais coexistem em grade responsiva (utilização do escopo/planejamento, entregas, solicitações, solicitações por 100 entregas, FTE); em carteiras reais há também cartões sem classificação. Ordenação aplica a direção a cada série independentemente; busca e seleção por clique são compartilhadas entre gráficos, com escalas mantidas e retorno a toda a carteira. Seleção também atualiza o filtro inicial da demanda. FTE, utilização e intensidade de solicitações reais permanecem indisponíveis até fonte operacional e metodologia homologadas, sem recorrer aos registros financeiros. O simulador anterior continua restrito ao exemplo fictício, sem acionamento de IA a partir desta tela.

Redação tem referências fictícias próprias (roteiros, textos publicitários/institucionais e revisão); Atendimento também tem trabalho próprio, Produção inclui organização de evento, e Relacionamento inclui monitoramento, respostas, ocorrências e relatórios. A demonstração de dezembro não lê tempos reais do Kanban. A futura fonte precisa distinguir tarefas por departamento, classificar tipo, parear eventos, validar cobertura e evitar duplicidade. O Cadastro financeiro, APIs, persistência, permissões e dados existentes ainda não foram migrados nesta etapa; a retirada dos campos/gravação financeiros e o novo simulador exclusivamente local são pendências explícitas. Nenhum novo registro real é criado.

### Cadastro operacional e retirada da persistência monetária

Migration 000235 (aplicar antes do deploy do backend, depois de revisão e checks) recusa qualquer revisão financeira existente, sem apagar dados. Auditoria somente leitura em 12/12/2026 constatou zero revisões, dois profissionais adicionais ativos e três autoridades financeiras ativas. O novo schema privado preserva a elegibilidade adicional e retira as autoridades financeiras; as funções antigas não são executáveis pelo service_role e a tabela de revisões monetárias fica vazia, com constraint que impede inserções. As rotas GET/PATCH financeiras retornam 410, inclusive para abas antigas. Não interfere em faturamento comercial, integrações, mídia ou orçamentos de produção.

Cadastro operacional usa autorização canônica de Cadastro, revisão por competência e controle de versão/composição. Registra modelo, departamento gerencial principal explicitamente selecionado, disponibilidade produtiva semanal opcional, dedicação por empresa e quantidade contratada/planejada opcional. Nenhum campo monetário é aceito no API ou RPC. Capacidade semanal por departamento e dedicação equivalente são projetadas somente em agregado após revisão e escopo atual confirmado; os gestores não recebem alocações individuais via executivo. FTE no gráfico significa equivalentes de dedicação por alocação, não jornada padrão. A utilização real do escopo permanece indisponível até homologar comparabilidade das entregas; a demanda em horas também permanece pendente. O simulador antigo fictício permanece inalterado; novo simulador privado exige aprovação de UX e lógica.

### Simulador conversacional privado (piloto)

O ambiente abre a partir do Dashboard das duas organizações explicitamente permitidas pelo servidor, com autorização administrativa canônica. A conta de cobrança da IA é mapeada no servidor à empresa de referência da própria organização (Mugo Agencia ou Shopping 1 fictício). Exige BYOK válido, sem fallback à chave da plataforma ou a outra empresa vinculada. A sessão recebe contexto operacional autorizado (Cadastro revisado, entregas, solicitações e evidência de planejamento quando disponível). Para a Mugô, demanda em horas não homologada permanece desconhecida; o gestor pode indicar premissas no chat ou nos campos locais. Não presume produtividade, jornada, margem ou receita. Na Rede Shopping, referências e exemplos são explicitamente fictícios.

A conversa envia somente as mensagens e hipóteses em discussão ao provedor escolhido, mediante consentimento; os campos locais de premissas e resultados calculados não são automaticamente enviados. Salários ou fees espontaneamente incluídos no diálogo são transmitidos ao servidor e ao provedor, com políticas próprias de retenção. A API OpenAI usa store=false; não equivale a retenção zero. Outros provedores reutilizam transporte estruturado com supressão de mensagem de erro do provedor. Registra apenas metadados de utilização da IA, não o conteúdo. Rotas privadas sem cache, sem histórico persistente, sem chamadas de mutação operacional. Erros genéricos e exclusão das rotas da exportação de erros/transações; monitoramento do navegador suspenso durante a sessão. Valores sensíveis não devem ser usados na homologação até validação de rede, logs, monitoramento e políticas contratuais do provedor.

Motor TypeScript calcula cenários em memória, com centavos inteiros, alocações conservadas, custos não alocados, custo único separado, dados desconhecidos como nulos. As hipóteses retornadas pela IA são validadas; premissas de referência extraídas do chat exigem confirmação. Cenários são independentes, podem ser fixados, duplicados e excluídos; fechar/trocar competência desmonta a sessão e aborta a requisição local. Não executa contratações, desligamentos ou mudanças de cadastro. Escopo inicial: uma competência mensal, até 12 alternativas, 20 ações por cenário, 24 mensagens/40 mil caracteres; sem fluxo de caixa ou automatização de RH. Limites de chamadas e tokens da integração existente. Não pressupõe equivalência entre profissionais; ocupação depende de hipóteses explícitas comparáveis.

Publicação: ORG IDs exatos em ORGANIZATION_PRIVATE_SCENARIO_IDS, inicialmente ausente/fechado. 000235 necessária para a referência real; 000236 adiciona evidência Kanban quando publicada. A conversa não funciona enquanto a empresa de referência não tiver credencial BYOK válida. Em 12/12/2026 ambas as referências não tinham configuração BYOK. Não usar credencial de cliente da Mugô. Testes com provedor simulado, não geração paga. Homologação visual, credencial real e inspeção de tráfego/monitoramento pendentes.
