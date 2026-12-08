"""Trava de isolamento por empresa: consulta nova a tabela de cliente sem filtro de empresa quebra a CI.

Lê as migrations para saber quais tabelas têm `client_id` e varre `services/`, `routes/` e `mcp_readonly/`
procurando `sb_select`, `sb_update`, `sb_delete` e `sb_get_one_by` nessas tabelas cujo `filters` não traz
`client_id` (nem vem pronto de fora, por variável ou **kwargs).

Exceções legítimas ficam em ALLOWED com o motivo: jobs que varrem todas as empresas de propósito e depois
processam uma a uma, buscas por chave única secreta (token, id do provedor) e leituras do painel de plataforma.
Para liberar um caso novo, acrescente-o aqui com o motivo (a revisão da PR passa a ver a decisão).
"""
from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
MIGRATIONS = SERVER.parent / "supabase" / "migrations"
FUNCS = {"sb_select", "sb_update", "sb_delete", "sb_get_one_by"}
SCOPE_KEYS = {"client_id", "tenant_id"}

CRON = "job de todas as empresas: lê a fila e processa empresa por empresa"
TOKEN = "busca por chave única secreta/id do provedor; a empresa vem da própria linha"
PLATFORM = "painel de plataforma (administrador global)"
OWNED = "id já conferido como da empresa antes desta leitura"

# (arquivo relativo a server/, função, tabela) -> motivo
ALLOWED: dict[tuple[str, str, str], str] = {
    ("services/ai_usage.py", "report", "ai_usage_events"): PLATFORM,
    ("services/automation_triggers.py", "approval_reminders", "studio_approval_requests"): CRON,
    ("services/automations.py", "_finish", "automation_outbox"): OWNED,
    ("services/automations.py", "cancel_pending", "automation_outbox"): OWNED,
    ("services/automations.py", "usage_summary", "automation_outbox"): CRON,
    ("services/benchmark_prices.py", "add_product", "benchmark_products"): OWNED,
    ("services/benchmark_prices.py", "check_product", "benchmark_products"): OWNED,
    ("services/benchmark_prices.py", "run_all", "benchmark_competitors"): CRON,
    ("services/benchmark_prices.py", "run_all", "benchmark_products"): CRON,
    ("services/bootstrap.py", "bootstrap_meta_from_env", "meta_connections"): CRON,
    ("services/brand_health.py", "_raise", "brand_health_alerts"): OWNED,
    ("services/cart_recovery.py", "process_due", "abandoned_carts"): CRON,
    ("services/channels.py", "run_all", "integration_connections"): CRON,
    ("services/client_access.py", "_holds_global_role", "client_memberships"): PLATFORM,
    ("services/client_access.py", "is_shared_account", "client_memberships"): PLATFORM,
    ("services/client_access.py", "remove_client_access", "client_memberships"): PLATFORM,
    ("services/commercial_flows.py", "run_all", "commercial_flows"): CRON,
    ("services/cron_jobs.py", "run_fbits_sync_all", "integration_connections"): CRON,
    ("services/cron_jobs.py", "run_ga4_sync_all", "integration_connections"): CRON,
    ("services/cron_jobs.py", "run_google_ads_sync_all", "integration_connections"): CRON,
    ("services/email_marketing.py", "handle_event", "email_sends"): TOKEN,
    ("services/email_marketing.py", "process_due", "email_campaigns"): CRON,
    ("services/external_intel/admin.py", "overview", "intel_runs"): PLATFORM,
    ("services/external_intel/admin.py", "overview", "intel_tenant_settings"): PLATFORM,
    ("services/external_intel/admin.py", "overview", "intel_usage_ledger"): PLATFORM,
    ("services/generic_connections.py", "get_connection", "integration_connections"): OWNED,
    ("services/history_backfill.py", "restart_history_all", "cron_job_runs"): CRON,
    ("services/ig_direct.py", "process_all", "ig_dm_messages"): CRON,
    ("services/ig_engagement.py", "run_all", "ig_engagement_rules"): CRON,
    ("services/ig_engagement.py", "run_all", "meta_connections"): CRON,
    ("services/ig_supabase.py", "sb_get_active_instagram_connections", "meta_connections"): CRON,
    ("services/ig_supabase.py", "sb_get_client_id_for_user", "client_memberships"): PLATFORM,
    ("services/ig_supabase.py", "sb_get_client_memberships", "client_memberships"): PLATFORM,
    ("services/instagram_profile_history.py", "backfill_all", "meta_connections"): CRON,
    ("services/instagram_profile_history.py", "backfill_connection", "meta_connections"): OWNED,
    ("services/instagram_sync.py", "_mark_connection_error", "meta_connections"): OWNED,
    ("services/instagram_sync.py", "_mark_connection_success", "meta_connections"): OWNED,
    ("services/instagram_sync.py", "_resolve_connection_by_id", "meta_connections"): OWNED,
    ("services/instagram_sync.py", "_sync_instagram_connection", "meta_connections"): OWNED,
    ("services/instagram_sync.py", "discover_instagram_identity_for_connection", "meta_connections"): OWNED,
    ("services/integration_center.py", "_failures", "cron_job_runs"): CRON,
    ("services/integration_center.py", "_outbox", "automation_outbox"): CRON,
    ("services/invitations.py", "list_pending_invitations_for_email", "user_invitations"): TOKEN,
    ("services/job_runs.py", "get_job_run", "cron_job_runs"): PLATFORM,
    ("services/lead_capture.py", "_authenticate", "lead_capture_sources"): TOKEN,
    ("services/member_departments.py", "global_department_admin", "client_memberships"): PLATFORM,
    ("services/meta_backfill.py", "_update_job", "meta_ads_backfill_jobs"): OWNED,
    ("services/meta_backfill.py", "enqueue_backfill", "meta_ads_backfill_jobs"): OWNED,
    ("services/meta_backfill.py", "process_next_slice", "meta_ads_backfill_jobs"): CRON,
    ("services/meta_oauth.py", "_claim_handoff_for_finalization", "meta_oauth_handoffs"): TOKEN,
    ("services/meta_oauth.py", "_cleanup_handoffs", "meta_oauth_handoffs"): TOKEN,
    ("services/meta_oauth.py", "_load_handoff_row", "meta_oauth_handoffs"): TOKEN,
    ("services/meta_oauth.py", "save_connections", "meta_oauth_handoffs"): OWNED,
    ("services/meta_tokens.py", "_patch_connection", "meta_connections"): OWNED,
    ("services/meta_tokens.py", "get_connection_by_id", "meta_connections"): OWNED,
    ("services/meta_tokens.py", "upsert_meta_connection", "meta_connections"): OWNED,
    ("services/monthly_report.py", "public", "monthly_reports"): TOKEN,
    ("services/monthly_report.py", "share", "monthly_reports"): OWNED,
    ("services/oauth_state.py", "consume_oauth_state", "oauth_sessions"): TOKEN,
    ("services/platform_admin.py", "list_platform_companies", "user_invitations"): PLATFORM,
    ("services/saas.py", "admin_overview", "billing_invoices"): PLATFORM,
    ("services/saas.py", "admin_overview", "client_subscriptions"): PLATFORM,
    ("services/saas.py", "run_billing", "billing_invoices"): CRON,
    ("services/saas.py", "run_billing", "client_subscriptions"): CRON,
    ("services/shopify_app_credentials.py", "for_shop", "shopify_app_credentials"): TOKEN,
    ("services/shopify_app_credentials.py", "save", "shopify_app_credentials"): OWNED,
    ("services/shopify_oauth.py", "list_active_shopify_connections", "integration_connections"): CRON,
    ("services/shopify_oauth.py", "mark_store_uninstalled", "shopify_stores"): TOKEN,
    ("services/shopify_oauth.py", "resolve_store_by_domain", "shopify_stores"): TOKEN,
    ("services/shopify_oauth.py", "save_shopify_connection", "shopify_stores"): OWNED,
    ("services/shopify_webhooks.py", "_mark_shopify_webhook_status", "shopify_webhook_events"): TOKEN,
    ("services/shopify_webhooks.py", "mark_shopify_webhook_processing", "shopify_webhook_events"): TOKEN,
    ("services/studio_agents.py", "latest_run", "studio_agent_runs"): OWNED,
    ("services/studio_agents.py", "save", "studio_agent_runs"): OWNED,
    ("services/studio_agents.py", "start_next", "studio_agent_runs"): CRON,
    ("services/studio_approvals.py", "_open_request", "studio_approval_requests"): TOKEN,
    ("services/studio_approvals.py", "public_decide", "studio_approval_requests"): TOKEN,
    ("services/studio_brand_brain.py", "_active_clients", "studio_brand_profiles"): CRON,
    ("services/studio_clipping.py", "refresh_all", "studio_clipping_settings"): CRON,
    ("services/studio_messages.py", "handle_invite_reply", "studio_invites"): TOKEN,
    ("services/studio_team.py", "_send", "studio_team_events"): OWNED,
    ("services/studio_team.py", "retry_pending", "studio_team_events"): CRON,
    ("services/task_sync_outbox.py", "retry_pending", "studio_task_sync_outbox"): CRON,
    ("services/team_admin.py", "_internal_team_user_ids", "client_memberships"): PLATFORM,
    ("services/tenant_guard.py", "_all_terms", "meta_connections"): CRON,
    ("services/weekly_digest.py", "paid_clients", "integration_connections"): CRON,
    ("services/whatsapp_ai.py", "process_all", "whatsapp_threads"): CRON,
    ("services/whatsapp_campaign_send.py", "deliver", "whatsapp_campaign_sends"): OWNED,
    ("services/whatsapp_campaign_send.py", "process_due", "whatsapp_campaign_drafts"): CRON,
    ("services/whatsapp_native.py", "register_number", "whatsapp_numbers"): TOKEN,
}


def tenant_tables() -> set[str]:
    tables: set[str] = set()
    pattern = re.compile(r"create table if not exists (?:public\.)?([a-z0-9_]+)\s*\((.*?)\n\);", re.S | re.I)
    for sql in MIGRATIONS.glob("*.sql"):
        text = sql.read_text(errors="ignore")
        for name, body in pattern.findall(text):
            if re.search(r"^\s*client_id\s", body, re.M):
                tables.add(name)
        for name in re.findall(r"alter table (?:if exists )?(?:public\.)?([a-z0-9_]+)\s+add column if not exists client_id", text, re.I):
            tables.add(name)
    return tables


def _enclosing(tree: ast.AST):
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    def name_of(node):
        while node in parents:
            node = parents[node]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return node.name
        return "<módulo>"
    return name_of


def unscoped_calls(tables: set[str]) -> list[tuple[str, str, str, int]]:
    found = []
    files = [*SERVER.glob("services/**/*.py"), *SERVER.glob("routes/**/*.py"), *SERVER.glob("mcp_readonly/*.py")]
    for path in files:
        tree = ast.parse(path.read_text())
        consts = {n.targets[0].id: n.value.value for n in ast.walk(tree)
                  if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                  and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)}
        enclosing = _enclosing(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            if func not in FUNCS or not node.args:
                continue
            arg = node.args[0]
            table = arg.value if isinstance(arg, ast.Constant) else consts.get(getattr(arg, "id", ""))
            if table not in tables:
                continue
            if any(k.arg is None for k in node.keywords):
                continue  # **kwargs: filtros montados fora (checados onde são montados)
            filters = next((k.value for k in node.keywords if k.arg == "filters"), None)
            if filters is not None and not isinstance(filters, ast.Dict):
                continue  # variável: montada fora
            if isinstance(filters, ast.Dict):
                keys = [k.value if isinstance(k, ast.Constant) else None for k in filters.keys]
                if None in keys or SCOPE_KEYS & set(keys):
                    continue  # {**base, ...} ou client_id explícito
            found.append((str(path.relative_to(SERVER)), enclosing(node), table, node.lineno))
    return found


class TenantScopeGuardTests(unittest.TestCase):
    def test_migrations_were_read(self):
        tables = tenant_tables()
        for table in ("whatsapp_threads", "studio_tasks", "email_campaigns", "shopify_orders"):
            self.assertIn(table, tables)

    def test_every_tenant_table_query_is_scoped_or_explained(self):
        missing = [f"{f}:{line} {fn}() → {table}" for f, fn, table, line in unscoped_calls(tenant_tables())
                   if (f, fn, table) not in ALLOWED]
        self.assertEqual(missing, [], "Consulta sem filtro de empresa. Acrescente client_id ao filtro ou explique em ALLOWED:\n"
                         + "\n".join(missing))

    def test_allowlist_has_no_stale_entries(self):
        current = {(f, fn, table) for f, fn, table, _ in unscoped_calls(tenant_tables())}
        stale = sorted(key for key in ALLOWED if key not in current)
        self.assertEqual(stale, [], "Exceção que não existe mais no código; remova de ALLOWED.")


if __name__ == "__main__":
    unittest.main()
