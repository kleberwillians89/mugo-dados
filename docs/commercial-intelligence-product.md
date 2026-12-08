# Mugoverso — inteligência na medida do negócio

Diretriz de produto aprovada: a autonomia do usuário não depende de conhecer ou reproduzir o processo de uma agência. Briefing, Planejamento estratégico, Kanban e aprovações intermediárias são recursos opcionais; não podem ser pré-requisitos de criação direta nos módulos autorizados. Preservar o fluxo completo da Mugô e das equipes estruturadas. Não duplicar telas, motores ou cadastros.

## Modelo comercial

Quatro dimensões independentes, que não ampliam automaticamente as demais:

- Módulos contratados: superfícies e operações adquiridas pela empresa.
- Capacidades incluídas: projeções específicas de inteligência disponibilizadas dentro do módulo, sem liberar o módulo de origem.
- Franquias de utilização: orçamento e quantidade de operações com custo, por empresa e categoria; não são permissões de acesso.
- Permissões individuais: identidade, vínculo ativo, direitos efetivos e autorização de cada ação. Nenhuma franquia ou benefício concede acesso a outro tenant, a dados brutos, ou execução externa.

A inteligência essencial (Perfil da Marca e Contexto Estratégico, fornecidos e revisados pela empresa) faz parte da base do produto. A inteligência aplicada acompanha cada módulo autorizado, de forma proporcional à sua finalidade. A inteligência estratégica completa (cruzamentos amplos, Relatório Estratégico, aprofundamento de Radar/Benchmark/Clipping) é expansão contratável. A base compartilhada não equivale à autorização para abrir toda a tela Brand AI ou seus dados históricos mistos.

## Primeiro produto de entrada: Social Media

Preservar o agrupamento canônico atual social_media + redacao. A pessoa pode criar diretamente uma pauta, texto ou roteiro, organizar calendário e usar Matriz Tática sem criar Briefing ou contratar Planejamento. O planejamento editorial inerente à criação não exige o módulo de Planejamento estratégico.

Benefícios propostos e aprovados como direção comercial (a implementação e os limites continuam sujeitos a revisão):

| Capacidade | Entrega | Controle de custo e segurança |
| --- | --- | --- |
| Conhecimento da marca | Contexto essencial validado pelo usuário | Reutilizar Perfil da Marca e Contexto Estratégico; não incorporar históricos de módulos não autorizados |
| Oportunidades e datas | Ideias de conteúdo relacionadas ao segmento e à época | Base editorial reaproveitável, sem dados privados de outros clientes |
| Radar essencial | Seleção básica de tendências do segmento | Pesquisa pública compartilhada e curada; sem abrir o módulo Radar/Clipping completo |
| Horários de publicação | Sugestão quando dados autorizados e cobertura suficientes | Agregado mínimo explicitamente autorizado; não liberar painel Meta nem consultas brutas |
| Desempenho social resumido | Indicadores observados e orientação simples | Cálculos determinísticos; requer conexão e projeção revisada; sem deduzir resultados ausentes |
| Recomendações semanais | Pequena seleção contextualizada com ação de criação direta | Resultado persistido por empresa, escopo e período; frequência e custo limitados |
| Criação assistida e Mugoverso IA | Textos, pautas, roteiros e assistência dentro do escopo | Franquia mensal, limites de entrada/saída, modelos adequados e autorização por operação |

Não oferecer IA ilimitada. Imagem e vídeo podem ter franquias ou créditos separados; não presumir que esses recursos estejam implementados. Se a franquia acabar, preservar edição, consulta, organização e criação manual autorizadas. Não gerar novamente por simples leitura, refresh ou abertura de página. Pesquisa compartilhada nunca incorpora informações privadas, métricas, prompts, memórias ou documentos de tenants.

## Governança antes da implementação

Reutilizar catálogo comercial, permissões, inventário de fontes e runtime de IA existentes. Definir capacidades versionadas por finalidade, campos, fonte, autorização, cobertura, validade, custo e destino permitido. Não substituir a allowlist exata por autorização de família ou prefixo. O backend resolve contrato e direitos antes de coletar dados, usar cache ou chamar a IA; ausência de configuração, erro, revogação ou escopo desconhecido não autorizam fallback amplo. Não compartilhar caches privados entre usuários com escopos incompatíveis; chavear por empresa, finalidade, versão do escopo efetivo e período. Sem acesso ao módulo de origem, uma capacidade incluída só poderá usar sua projeção revisada; não significa conceder o código de leitura do módulo.

O motor atual build_content_intelligence coleta muitos domínios e mantém cache por empresa/dias. Não utilizá-lo integralmente para operação independente. Primeiro criar recorte mínimo de criação direta (pedido e contexto essencial autorizado), sem depender de Briefing, Planejamento, dados de vendas, documentos, históricos ou recomendações amplas. Ampliar fontes somente por contratos de capacidade revisados e testes. Preservar o caminho legado. Sem mudar permissões em produção, sem ativar empresas reais.

Franquias: antes de qualquer execução paga do piloto, conferir mecanismo atual de orçamento e BYOK; definir contabilização, reserva concorrente e idempotência, tratamento de falhas e limites por classe de operação. Não duplicar contabilização existente. Não conceder créditos pagos automaticamente. Preços, quantidade de gerações e frequência definitiva serão decididos após medir custo e uso. O resumo semanal é proposta de cadência máxima inicial, não autorização para iniciar um job.

## Sequência técnica revisada

1. Inteligência de conteúdo compartilhada com escopo mínimo e autorização por finalidade; inventariar chamadores, inclusive jobs e cache. Implementar testes de isolamento, ausência de dados, revogação, falha e regressão legado.
2. Criação direta no Social Media/Redação com contexto essencial. Não exigir Briefing ou Planejamento; manter ambos opcionais. Validar gravações, dados compartilhados, fontes, aprovações/publicação e consumo antes de liberar tela.
3. Capacidades complementares de baixo custo: oportunidades editoriais públicas e agregados autorizados; depois recomendações contextuais com orçamento.
4. Fluxos de equipe opcionais: Briefing, planejamento, tarefas, aprovações, sem bloquear criação direta. Preservar processo Mugô.
5. Homologação com identidades e empresas fictícias, depois piloto assistido limitado, sujeito às pendências de segurança e credenciais. Nenhuma ativação comercial pública nesta etapa.

## Validação comercial no piloto

Medir por empresa: operações iniciadas/concluídas, custo real por classe (incluindo falhas, retries, pesquisas e processamento), cache hits, tempo de resposta, créditos, uso manual após limite, autonomia e solicitações de suporte. Registrar adesão às recomendações, uso de criação direta sem Briefing/Planejamento, valor percebido e propensão à contratação adicional. Não confundir utilização com resultado comercial comprovado. Teste de carga controlado conforme plano existente; simular provedores pagos.

Critérios de aceite: uma empresa Social Media-only consegue criar e editar sem contratar outros módulos; não consegue acessar rotas, dados ou ações de módulos não autorizados; benefícios incluídos usam projeções minimizadas; dados privados não atravessam tenants; ausência de fonte não vira zero; consumo está limitado; cliente legado conserva fluxo atual. Antes de empresas reais: concluir governança de rotas e fontes, #846, homologação autenticada e visual, revisão de custos e capacidade. Esta diretriz não altera código, banco, configuração comercial, franquias ou preços.
