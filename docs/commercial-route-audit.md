# B2.1 — inventário e autorização explícita

A etapa B1 continua desativada em produção. Não ativar `COMMERCIAL_ENFORCEMENT_TENANTS` para empresas reais. Esta entrega endurece o piloto; não conclui a comercialização independente.

## Inventário reproduzível
`PYTHONPATH=server python server/tests/check_commercial_route_inventory.py` gera JSON com método, caminho, operação, módulos candidatos e estado de revisão. Na base #785: 701 operações OpenAPI, 608 caminhos, 3 leituras na lista explícita de revisão, 698 pendentes. Contagem de operações publicadas no esquema, não de todas as rotas internas/ocultas ou jobs. A classificação de famílias anterior é apenas uma sugestão para auditoria, nunca autorização.

## Guarda
No piloto, após identidade, membership ativa e contrato, a guarda verifica método, caminho registrado e identidade do handler selecionado pelo roteador FastAPI. Não aceita herança por prefixo, nem rota inexistente, nem handler substituído com outro nome. Exige os códigos individuais da regra. A lista inicial é deliberadamente restrita a team/me, team/members e GA4/hourly, sem afirmar que as respectivas telas completas estão prontas. As rotas das telas ainda não homologadas permanecem ocultas no piloto. A API continua sendo a autoridade; UI pode usar estado anterior até atualizar. Teste real com APIRouter e middleware comprova a captura da rota registrada. Operações fora da guarda canônica não são automaticamente cobertas.

As consultas pessoais de tarefas e avisos atravessam empresas e não usam o resolvedor canônico. Enquanto suas fontes não estiverem classificadas, excluem os tenants independentes do piloto para usuários locais antes de ler as linhas; dispensar aviso desses tenants é negado. Empresas legadas e equipe preservam comportamento. Isso é contenção temporária, não liberação funcional.

## Prioridades de revisão
| Domínio | Achado | Condição para liberar |
|---|---|---|
| Relatório estratégico | `generate_analysis` usa snapshot amplo; `latest_for_period` pode reaproveitar análise antiga; `capture/read/pdf` preservam evidência e texto de fontes anteriores | Delimitar fontes antes de coletar ou chamar IA; persistir escopo de fontes no fingerprint e evidência; negar ou reprocessar versões incompatíveis com contrato atual; não reescrever histórico silenciosamente |
| Dashboard Central | `get_executive_summary` agrega Meta, Google, Shopify e comparações | Selecionar fontes antes de consultar; totais/deltas só de fontes autorizadas; dados indisponíveis não são zero |
| IA Mugoverso / inteligência | ferramentas e memória podem cruzar módulos | Filtrar ferramentas, fontes e histórico antes de uso, inclusive pesquisa e ações |
| Benchmark / GA4 | Benchmark inclui KPIs próprios de Meta, Google, Shopify e Instagram; GA4 pode enriquecer canais/campanhas com investimento | Separar indicadores próprios e cruzados; exigir origem permitida |
| CRM / relacionamento | Compartilha códigos com email e WhatsApp; origens e jornadas podem cruzar provedores | Validar domínio comercial e dependências por ação, antes de buscar dados |
| Tarefas / Biblioteca / Briefing | Anexos, referências, histórico de trabalho podem incluir outros módulos | Definir recursos básicos e regras de acesso aos artefatos vinculados |
| Cadastro | Departamentos por usuário são globais; delegação de opt-ins ainda limitada | Etapa C: isolamento dos departamentos e gestão local de módulos contratados |
| Integrações, OAuth, webhooks, jobs, links públicos, MCP | Nem toda operação passa pelo resolvedor HTTP | Revisar individualmente autenticação, vínculo, autorização por módulo e efeitos indiretos, inclusive execução programada |

A revisão pode ocorrer por blocos de domínio e contratos de fontes, com testes parametrizados; não pressupõe 698 alterações independentes. Qualquer nova rota continua não revisada até inclusão explícita. Não ativar o piloto antes da cobertura das rotas fora do resolvedor, tratamento dos dados compartilhados e homologação. Nenhuma migration necessária; nenhum acesso real alterado.
