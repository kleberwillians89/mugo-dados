# BYOK por tenant — OpenAI, Claude e Gemini

Reutiliza `client_ai_settings`, criptografia, `ai_runtime.resolve`, consumo e motor `studio_llm`. Não cria outro agente ou base de credenciais. Uma empresa possui um provedor/modelo e uma credencial própria por vez. Sem configuração explícita, permanece `platform_managed` OpenAI. Esse modo usa apenas a chave da plataforma; Anthropic e Google são oferecidos somente em BYOK.

## Operações e catálogo

- OpenAI: catálogo e operação existentes preservados.
- Anthropic: `claude-sonnet-5-5` e `claude-haiku-5-5`, Messages API com ferramenta de retorno estruturado.
- Google: `gemini-3.6-flash` e `gemini-3.5-flash-lite`, generateContent com JSON Schema.
- Texto/JSON estruturado e imagens inline são encaminhados aos provedores selecionados pelo Studio, resumo e inteligência. As respostas são validadas contra o schema original; truncamento, recusa e saída inválida são rejeitados. Os limites existentes por operação continuam aplicados.
- A pesquisa web existente usa ferramentas OpenAI. Para outro provedor ela não executa nem usa a chave global; essa limitação aparece na configuração. Não há implementação nova de pesquisa, publicação ou disparos.

Os modelos foram conferidos nos catálogos oficiais: [Claude](https://platform.claude.com/docs/en/models/overview) e [Gemini](https://ai.google.dev/gemini-api/docs/models). Contratos: [Messages/tools](https://platform.claude.com/docs/en/build-with-claude/tool-use/overview), [generateContent](https://ai.google.dev/api/generate-content) e [JSON Schema Gemini](https://ai.google.dev/gemini-api/docs/structured-output). A validação de cadastro consulta somente o modelo, sem geração; saldo real não é comprovado por essa consulta.

## Segurança e consumo

Trocar de provedor exige outra chave: a credencial anterior não é reutilizada. Revogar mantém o modo BYOK e bloqueia novas chamadas. O texto vazio de revogação preserva a constraint NOT NULL da 000122 sem guardar segredo; não existe retorno automático à Mugô. A troca para modo gerenciado é uma ação explícita. A API nunca devolve a chave/cifra; erros de validação e repr omitem segredos. A UI descarta respostas de configurações de outro tenant, incluindo A→B→A.

Interruptores globais e por empresa permanecem autoritativos. Os adaptadores registram client_id, modelo, recurso, tokens e credential_mode no consumo existente. Tokens de cache Claude e raciocínio Gemini são normalizados; BYOK não é faturado como custo da Mugô. Não há retry automático do adaptador nem chamadas pagas nos testes.

## Implantação controlada (não executada)

1. Conferir schema/ledger e reservas. A 000184 (`20270201001200`) depende da 000122 existente e amplia apenas constraints; não reaplicar migrations históricas ou as 000182–183 da PR #630. O contrato de sequência permite somente ausência integral desse bloco reservado e continua recusando colisões e presença parcial.
2. Validar/aplicar exclusivamente a 000184 após autorização e com backup/procedimento aprovado. Ela preserva linhas, criptografia, RLS e grants. O teste em PostgreSQL 17 descartável também roda no CI.
3. Atualizar todo o backend antes de permitir salvar Anthropic/Google. Não misturar workers antigos com novas configurações: o runtime antigo só implementa OpenAI. Depois, publicar o frontend compatível. Não voltar ao backend antigo com tenants em novos provedores sem intervenção controlada e escolha explícita de modo compatível.
4. Conferir `TOKEN_ENCRYPTION_KEY` estável (ou mecanismo seguro já configurado), tabela/políticas 000122 e interruptores. Homologação com chaves reais é uma etapa autorizada separadamente. Nenhuma credencial existente ou configuração externa foi alterada.
