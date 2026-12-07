# Mugô Dados — orientação de arquitetura

Antes de alterar serviços, consulte o último workflow bem-sucedido **Graphify architecture** em GitHub Actions e baixe o artefato `graphify-<sha>`. Compare `SOURCE_COMMIT.txt` com o commit em análise. Use `GRAPH_REPORT.md` para localizar dependências, depois confirme no código. Se o mapa estiver desatualizado ou indisponível, inspecione o código atual diretamente.

O mapa automático é estrutural, somente código, sem LLM ou credenciais de produção. Não comprova comportamento em produção. Não indexe segredos nem dados de clientes. Preserve isolamento por tenant, permissões e serviços existentes. Não introduza serviços duplicados sem justificar.

O workflow roda após pushes na main, diariamente às 03:00 de São Paulo (06:00 UTC), manualmente e em PRs que alteram o workflow. Os relatórios ficam em artefatos por 30 dias, sem commits automáticos ou deploys adicionais.
