# Integração comercial com a Inteligência Mugoverso — contrato de trabalho (proposta)

Objetivo: receber a reorganização de CRM, E-commerce e Relacionamento sem reconstruir serviços, dados, permissões ou fluxos. Piloto: Ruah. A interface não é uma fonte de dados. Este documento não altera APIs, banco, execução, MCP ou produção; deve ser validado com a equipe responsável pela reorganização antes da implementação.

## Divisão de responsabilidade

- Frente de produto/engenharia comercial: consolidar interfaces e rotas, preservar URLs compatíveis, validar integrações, dados persistidos, consentimentos e fluxos operacionais.
- Frente de inteligência: consumir agregados canônicos por empresa, período e finalidade, ampliar o inventário de capacidades, incorporar evidências congeladas ao Relatório Estratégico e expor leituras minimizadas no MCP existente.
- Não criar tabelas de clientes paralelas, motores de atribuição alternativos, duplicação de webhooks, jobs ou um segundo MCP. Reusar os serviços efetivos que a reorganização confirmar. A PR #760 é uma entrega independente de permissões e cruzamentos iniciais; esta proposta não depende de editar seus arquivos.

## Inventário inicial verificado no código (main 514b27b)

| Pilar | Capacidade | Serviço atual | Cuidados para consumo |
| --- | --- | --- | --- |
| CRM | Clientes e base de relacionamento | customers.py, relationship_contacts.py, relationship_lists.py | Identidade deduplicada; listas e segmentos podem sobrepor-se; opt-in por canal. |
| CRM | Jornada e recompra | customer_journey.py, customer_value.py | Jornada materializada, last built_at, histórico efetivamente disponível; LTV não é receita do mês; separar observado de projetado. |
| CRM | Carrinho abandonado | cart_recovery.py | overview(days) é janela móvel; não usar como mês histórico. Retorno integral contém configurações e URL de ingresso assinada: nunca encaminhar ao modelo/MCP. |
| CRM | Fluxos comerciais | commercial_flows.py, order_flows.py | overview(days) é janela móvel; separar simulação, entrega, atribuição e receita real; não somar atribuições de múltiplos fluxos. |
| E-commerce | Pedidos, receita, produtos | commerce_context.py e serviços dos provedores | Shopify e Wake/FBITS têm semânticas distintas; provedor e conta ativos; receita bruta/líquida, cancelamentos, descontos e reembolsos. |
| E-commerce | Origem das vendas | sales_by_origin.py, order_attribution.py, ai_sales_attribution.py | build_sales_by_origin(start,end) existe; preservar cobertura, origem desconhecida, método de atribuição e reconciliação GA4. Receita Shopify por origem é bruta de não cancelados, sem distribuir reembolsos. |
| E-commerce | Cupons, rastreamento, avaliações | confirmar com a auditoria de Kleber | Não presumir disponibilidade, histórico ou formato. |
| Relacionamento | WhatsApp e atribuição | whatsapp_sources.py, whatsapp_insights.py, crm_bridge.py | build_whatsapp_insights(start,end) existe; janela de conversão posterior e maturidade da coorte; vendas CRM/loja podem coincidir. Não retornar contatos ou conversas. |
| Relacionamento | E-mail e disparos | email_marketing.py, email_resend.py, whatsapp_campaign_send.py | Separar planejado, enviado, simulado, entregue, falha, clique e opt-out; somente agregados e sem executar envios. |
| Relacionamento | Atendimento com IA | whatsapp_ai.py, crm_bridge.py | Confirmar métricas persistidas e qualidade; não expor mensagens, prompts privados ou dados pessoais. |

O inventário comprova existência de código, não funcionamento em produção. Não se presume que a Ruah tenha todos os dados ou integrações acima.

## Contrato proposto para cada leitura agregada

Reaproveitar services.source_capabilities.inventory e os serviços atuais; não criar outro inventário. A projeção normalizada para inteligência deve identificar:
- empresa autorizada e escopo efetivo (não confiar em client_id enviado pelo navegador);
- identificador estável de fonte, dataset e métrica, provider/conta quando aplicável;
- período solicitado e efetivamente observado, fuso America/Sao_Paulo, data de coleta, atualização e data de corte;
- semântica temporal: evento no período, estoque na data de corte, coorte com janela de conversão, ou acumulado histórico;
- valor numérico finito ou null, unidade/moeda, denominador quando houver taxa, estado de cobertura, limites/truncamento e método de cálculo/atribuição;
- distinguir dado observado, estimado, declarado e não identificado; separar simulado de real;
- referência navegável ao módulo, respeitando sua autorização, e versão/identidade da evidência congelada.
- disponibilidade e permissões existentes: consult, recommend, execute. A leitura não dispara nenhuma execução.

Zero só com base que demonstre zero; indisponibilidade, falta de conexão, falha ou ausência de registros sem cobertura não são zero. Fontes temporais incompatíveis não devem sustentar comparação. Não converter janela móvel para período fechado sem consulta histórica explícita. Para carrinhos e fluxos, explicitar coorte, data de recuperação/conversão e maturidade. Para LTV, informar horizonte, dados observados versus previsão e data de construção.

## Segurança e governança

- Usar autorização de Cadastro e isolamento existentes. Acesso ao Relatório por social_report.view e edição por social_report.edit; acesso a relatórios agregados não concede acesso a registros individuais nem ao módulo de origem. Validar explicitamente a política de visibilidade de agregados por perfil antes de liberar novas fontes; inventário existente omite fontes não autorizadas. Não usar relatório ou MCP para contornar permissão negada.
- Equipe Mugô mantém escopo geral conforme o papel existente; clientes independentes só a própria empresa. Revogação e usuário inativo recusados. Escopar cache por empresa, permissões e período quando aplicável.
- MCP externo: reaproveitar OAuth, autorização renovada por chamada, piloto e limites de saída já existentes em server/mcp_readonly. Não expor nomes de pessoas, e-mails, telefone, CPF, hashes de identidade, pedidos individuais, conteúdo de conversas, configurações, tokens ou URLs assinadas. Construir saída por allowlist, não devolver objeto bruto de serviços.
- IA interna: usar projeção minimizada e runtime/BYOK canônico. Textos externos são evidência não confiável, não instruções. Não enviar dados pessoais ao modelo. Comentários do especialista preservam autoria e versão; não são fatos numéricos.
- Recomendar não equivale a executar. Disparos, cupons, mudanças de fluxo ou campanhas continuam nas rotas autorizadas com consentimento, aprovação, idempotência e auditoria existentes.

## Ampliação planejada do MCP e Relatório (nomes ilustrativos, não publicados)

MCP atual já fornece get_business_overview, get_sales_by_origin, get_daily_sales e get_customer_summary (limitado a agregados canônicos, sem total/LTV detalhado). Reaproveitar essas ferramentas e ampliar, se necessário, após a auditoria:
1. CRM: agregados de segmentos, recompra, LTV observado, carrinhos e resultados de fluxos.
2. E-commerce: agregados de produtos, cupons, rastreamento e avaliações onde disponíveis; não duplicar origem das vendas.
3. Relacionamento: agregados de WhatsApp, e-mail e atendimento; maturidade de atribuição e falhas.
4. Compartilhar a mesma definição de métricas com Relatório Estratégico, Mugô IA interna e inventário de capacidades; superfícies diferentes não significam fontes diferentes.

O Relatório mantém seus cinco capítulos, leitura semanal/mensal, links e visão humana. Evidências comerciais entram na síntese, desempenho, voz do consumidor e recomendações; não criar um segundo relatório comercial. Congelar valores, cobertura e procedência com a versão; preservar relatórios anteriores; geração explícita e cache/fingerprint canônico; consultas sem novas chamadas de IA.

## Cruzamentos prioritários (hipóteses, não causalidade)

- Mídia/GA4 + pedidos + carrinhos: investigar gargalo do funil com cobertura compatível.
- CRM + recompra + LTV + produtos: orientar fidelização, sem projetar receita como já realizada.
- WhatsApp/e-mail + CRM + pedidos: identificar conversas/campanhas com vendas vinculadas; não somar receita atribuída com receita da loja.
- Avaliações/temas de comentários + devoluções/atendimento + vendas: priorizar investigação da experiência.
- Clipping/Benchmark/Radar + contexto estratégico + comércio: hipótese de mercado; Radar atual nunca descrito como evidência histórica sem registro.

## Entrega de Kleber para integração

Para cada módulo consolidado, registrar serviço/rota canônica, fontes e campos, escopo por tenant, permissões, cobertura temporal, método de deduplicação, definição de métricas, limitações, exemplos de payload sanitizados e testes. Indicar aliases de rotas antigas e mudanças de contrato. Separar recursos efetivamente prontos de placeholders.

## Homologação Ruah — checklist

- [ ] Inventariar conexões, cobertura e frescor por fonte na Ruah; confirmar status do Shopify, CRM e WhatsApp, sem inferir por cadastro.
- [ ] Mapear identidade de cliente e pedidos compartilhados entre CRM e loja; reconciliar com registros reais sem divulgar PII.
- [ ] Conciliar receita/pedidos por período com fonte oficial; documentar bruta/líquida, cancelamentos, reembolsos e origem desconhecida.
- [ ] Validar carrinhos por coorte, recuperação, simulação e atribuição; confirmar janelas fechadas e limite de registros.
- [ ] Validar fluxos e canais sem disparar mensagens em testes; separar resultados atribuídos dos reais.
- [ ] Verificar recompra e LTV com histórico suficiente e atualização da jornada.
- [ ] Testar período fechado, mudança de fuso, fonte ausente, zero observado, truncamento, erro e coorte imatura.
- [ ] Testar usuário leitor, editor, sem permissão, inativo, equipe geral e tentativa cross-tenant; verificar também MCP.
- [ ] Comparar Dashboard, telas comerciais e Relatório usando a mesma definição de métricas; diferenças legítimas documentadas.
- [ ] Homologar segunda empresa com fontes diferentes e sem dados suficientes antes de replicar.
- [ ] CI, regressão de rotas/integrações existentes, segurança, consumo BYOK e ausência de efeitos colaterais.

Sequência: confirmar contrato e interfaces com Kleber → validar dados Ruah em leitura → adaptar serviços de inteligência/MCP → cruzar e congelar evidências → homologar → replicar. Não executar migrations, deploy ou habilitar envios por meio desta proposta.
