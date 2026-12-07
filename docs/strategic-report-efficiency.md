# Relatório Estratégico — Etapa 4E, eficiência (primeira entrega)

## Escopo
A otimização é determinística e restrita à preparação de Relatórios Estratégicos de períodos encerrados. A análise canônica, o contrato de saída, as validações numéricas/de fonte/temporalidade, BYOK, permissões, evidências congeladas, PDF e histórico permanecem. Não acrescenta chamadas à IA ou serviços.

- Serialização JSON sem espaços redundantes; tabelas compactas apenas nas listas conhecidas de métricas, fontes, campanhas, alterações e históricos mensais, quando reduzem tamanho. Campos comuns aparecem uma vez em columns; rows mantém os valores na mesma ordem e additional_fields mantém campos heterogêneos. IDs, valores, null, distinção entre campo ausente e nulo e atributos de procedência preservados.
- Remove a segunda cópia do histórico apenas se for idêntica à seção historical_context. Se houver divergência, conserva ambas. Nenhuma amostragem ou corte arbitrário de evidências nesta entrega.
- Em relatório fechado não solicita pesquisa externa atual; mantém as evidências de Clipping, Benchmark, comentários e memória já persistidas. Marca pesquisa atual como não solicitada, não como ausência de atividade. Outros fluxos mantêm o comportamento anterior.
- A identidade de cache estratégica cobre o pacote semântico integral e as evidências congeladas, inclusive métricas anteriores, contexto, proveniência e cobertura. Ignora timestamps de sincronização apenas se todas as fontes ativas possuem data de cobertura; quando a compatibilidade pode depender da atualização, mantém esses timestamps. Relatórios já existentes não são reescritos. Uma preparação após a mudança de versão pode gerar nova análise; consulta e exportação continuam sem IA.
- Registra somente tamanho em bytes antes/depois e por bloco; uso real por provedor permanece em ai_usage_events. Nenhum texto do prompt é gravado no log de compactação.
- STRATEGIC_REPORT_COMPACT_CONTEXT=0 desativa a compactação, a nova identidade e a dispensa de pesquisa externa para rollback operacional. Não foi alterada configuração de produção.

## Validação local
Fixture sintética: 27 métricas, 10 fontes, 5 campanhas, histórico mensal, comentários, clipping e contexto da marca. Pacote JSON: 24.449 bytes antes, 14.019 depois (42,66% de redução). Esse teste compara bytes do JSON, sem schema/instruções/overhead; não estima tokens reais nem comprova equivalência editorial de uma resposta de modelo.

Testes de round-trip sem perda dos dados, mesmo conjunto de números conhecidos, evidências intactas, cache muda quando mudam indicadores/período/cobertura/histórico/contexto/campanhas/evidências, e preserva quando só há sincronização sem alteração material e cobertura explícita. Regressões do motor e provedores.

## Homologação
Após CI e deploy, preparar uma vez o relatório da Roove de novembro, comparar o uso real (entrada/saída) com a tentativa anterior, verificar qualidade dos cinco capítulos e referências, e verificar que nova consulta/exportação e preparação com contexto idêntico não chamam a IA. Não duplicar gerações apenas para comparar qualidade; a tentativa anterior falhou e não constitui referência editorial válida. Meta inicial de 12 mil tokens de entrada continua aspiracional, não teto rígido. Se a compactação confundir a leitura do modelo, usar o rollback e refinar.

Pendências: medição real da economia por empresa, qualidade editorial com dados reais, relevância seletiva de evidências futuras, histórico de pesquisa externa persistido e contratos comerciais do Kleber. Não altera o escopo das novas integrações.
