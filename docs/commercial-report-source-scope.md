# B2.2a — Relatório: fundação do escopo de fontes

O piloto comercial permanece desativado; nenhuma rota de relatório foi liberada na lista de endpoints revisados. A etapa entrega um caminho interno testável no motor canônico, não uma funcionalidade publicada para clientes independentes.

## Fontes e autorização
O escopo é derivado da interseção entre módulos contratados e códigos individuais de leitura, exigindo também reports/social_report.view. Geração ainda exige a guarda individual social_report.generate antes de qualquer chamada ao motor; o escopo não constitui autorização para usar IA. Somente um chamador interno confiável pode fornecer ReportScope. A integração futura com as rotas deve resolver o escopo no servidor após autenticação, tenant e contrato; não aceitar escopo do browser.

- Google: sessões GA4 e investimento Google Ads.
- Meta: investimento Meta.
- Comentários, Clipping e Benchmark: coletores existentes, chamados somente quando ambos os direitos existem.
- E-commerce, Instagram orgânico, CRM, mídia agregada, Radar histórico, contexto editorial livre e memória histórica ainda não entram no recorte. Não se presume que Shopify seja o provider atual; não se deriva retorno geral de uma fonte isolada.
- A projeção seleciona apenas colunas autorizadas em dashboard_daily_metrics e exige tenant correto. Cobertura diária integral é condição para um total; ausências/duplicatas/valores inválidos não são zeros. A cobertura observada não certifica completude da sincronização ou de contas de origem. Dados brutos de outras fontes, contexto amplo e pesquisa externa não são carregados.
- Reutiliza o motor de geração, validação e persistência canônicos, sem segunda chamada à IA. A memória de recomendações anteriores não é carregada no escopo inicial, por poder conter texto oriundo de fontes mais amplas.

## Histórico
O marcador versionado commercial_report_scope é persistido em data_quality, integra o fingerprint compacto e não compacto e exige igualdade exata para reuso. Uma alteração no conjunto de fontes invalida a compatibilidade. Consulta, captura e leitura internas com escopo recusam versões legadas ou incompatíveis; captura não tenta recompor evidência ausente e compara a evidência congelada. Leitura com escopo não entrega comentários humanos livres nesta fase. O histórico original não é reescrito. Fluxos legados sem escopo permanecem iguais.

## Antes de habilitar qualquer tenant real
1. Completar escopo comercial para as demais fontes, conferir semântica e cobertura dos provedores, projetar os indicadores cruzados e revisar a política de geração.
2. Conectar o escopo verificado às rotas de relatório, incluindo PDF, notas, memória, versões históricas, relatórios legados, links, IA e demais consumidores. Testar revogação e isolamento real. Preservar a contribuição humana com classificação/proveniência adequada; não apagar notas. Não liberar endpoints parcialmente tratados.
3. Endurecer a leitura direta do banco. A inspeção somente leitura em produção confirmou SELECT de authenticated e políticas de membership em dashboard_daily_metrics, dashboard_campaign_metrics, dashboard_product_metrics e dashboard_source_snapshots. Isso não constitui prova de exposição entre tenants, mas a restrição comercial da API não limita por si só a leitura direta de todas as colunas dessas tabelas por membros. ai_analyses e strategic_report_evidence não concedem SELECT a authenticated. Inventariar consumidores frontend, PostgREST, RPC, views e storage e projetar política compatível com legado e administração global antes de qualquer alteração. Nenhuma mudança de RLS ou grant foi feita.
4. Dashboard e IA: usar contratos de fontes equivalentes e separar dados históricos, cache, totais e ferramentas.
5. Homologação controlada com contas de teste; nenhuma ativação em produção nesta PR.

Validação local exclusivamente com mocks/fixtures. Sem chamada de IA, migration ou alteração de dados reais.
