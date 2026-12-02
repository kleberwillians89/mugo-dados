# Complemento do BYOK por tenant

O cadastro, catálogo de modelos, criptografia, autorização e consumo por tenant já estão incorporados na main. Esta entrega completa a revogação sem retorno automático à chave da plataforma, protege respostas de validação e representação do runtime contra exposição da chave e evita respostas atrasadas da configuração de outro tenant. Nenhuma chave existente foi consultada ou alterada.

- `studio_llm.py`: motor central, resolução em `ai_runtime.resolve`.
- `ai_summary.py`, `intelligence.py` e `web_research.py`: chamadas diretas existentes também passam pelo resolvedor e registram `credential_mode`. Resumo e inteligência passam a omitir `temperature` nos modelos de raciocínio usando a compatibilidade já existente no motor central.
- `intelligence.provider_configured()` permanece um diagnóstico legado da chave global; a execução efetiva resolve o tenant de forma assíncrona.
- Não foram adicionados provedores, serviços de geração, chamadas pagas de validação ou endpoints.

Ao revogar em BYOK, o modo permanece BYOK e a credencial anterior é removida. O schema 000122 exige NOT NULL nesse modo: a revogação grava texto vazio, tratado como ausência de credencial pelo resolvedor e pelo DTO público. Não há material secreto nesse valor e não é necessária migration. Voltar ao modo gerenciado exige ação explícita do administrador.

Configuração necessária: tabela e políticas da migration 000122, `TOKEN_ENCRYPTION_KEY` estável (ou o mecanismo de criptografia já configurado), backend com Supabase configurado e chave global somente para platform_managed. Não aplicar migrations históricas automaticamente; conferir schema/ledger antes de qualquer intervenção autorizada. Não alterar chaves de clientes nem configurações externas nesta entrega.

Validação com mocks: nenhuma chamada paga ou credencial real. Homologação de modelo/saldo com credenciais reais requer autorização separada; consulta de modelo prova acesso ao modelo, não disponibilidade de saldo. Interruptores globais e por empresa permanecem autoritativos.
