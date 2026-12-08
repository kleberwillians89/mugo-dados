"""Situações de uma consulta externa (compartilhadas por engine e store sem um importar o outro)."""
STATUS_OK = "ok"
STATUS_NO_RESULTS = "no_results"
STATUS_DISABLED = "disabled"
STATUS_INVALID = "invalid_query"
STATUS_BLOCKED = "blocked"          # sem crédito disponível/limite desconhecido em todos os fornecedores
STATUS_UNAVAILABLE = "unavailable"  # todos falharam ou nenhum fornecedor ativo para a necessidade
