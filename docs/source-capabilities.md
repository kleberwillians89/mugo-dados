# Contrato do inventário de fontes v1

Consumidores internos usam `await services.source_capabilities.inventory(client_id, authorization, start=..., end=...)`.
O identificador deve ser explícito. A autenticação e o escopo são os do usuário que
solicitou a leitura, com as guardas e as permissões de módulo existentes. Fontes
fora da visibilidade efetiva são omitidas. Usar o resultado apenas no contexto
daquela empresa, usuário e período. Não compartilhar cache entre esses recortes.

| Campo | Semântica |
|---|---|
| commercial | Disponibilidade declarada no cadastro comercial, incluindo compatibilidade legada, módulo sem oferta própria ou leitura indisponível. Não é uma decisão de acesso. |
| integration | Configuração e estado operacional conhecidos. As fontes medidas por conexão trazem detalhes por provedor. Cadastro ativo do WhatsApp não certifica entrega. Domínio de e-mail não é consultado externamente. |
| data.datasets | Evidência de existência e último registro consultado. Em fontes internas, a presença é histórica. Em fontes sincronizadas, a cobertura e atualização seguem o período solicitado e o serviço de saúde. |
| data.quality e sufficiency | A primeira versão não certifica qualidade geral. A suficiência depende do indicador e da janela que o consumidor exige. |
| permissions | Acesso de leitura e código efetivo de edição do módulo. Restrições da operação específica são conferidas pelo executor que já existe. |
| consult | Fonte no escopo de leitura do usuário. |
| recommend | Candidata se houver evidência observada. O consumidor valida qualidade, atualização, cobertura e os demais requisitos antes de recomendar. |
| execute | Família de operação e triagem informativa. A própria rota de execução continua aplicando autorização, estado da conexão e aprovação quando necessária. |

`not_observed` significa que a consulta não encontrou registros. `unknown` significa
que não há evidência persistida suficiente ou que a consulta falhou. Nenhum deles
representa zero atividade. Um indicador persistido com valor numérico zero ainda
é dado observado. O Radar pode depender de busca ou cálculo em tempo real e
permanece indeterminado quando não há evidência persistida.

Shopify e Wake são fontes independentes de e-commerce. Atribuição pode combinar
pedidos e GA4 quando existir vínculo da transação. CRM pode fornecer segmentação,
inatividade e recompra sem funcionar como pré-requisito de mídia ou loja. Mídia e
orgânico leem evidências distintas. WhatsApp e e-mail podem informar cadência e
respostas sem presumir que o mesmo contato tenha comprado. Cruzamentos por vendas,
leads ou campanhas requerem vínculo explícito, escopo comum e janelas compatíveis.
Um consumidor pode avaliar qualquer fonte isoladamente.

A primeira entrega é um serviço compartilhado, sem rota pública. Não dispara
sincronização, não acessa provedores externos e não gera recomendações.
