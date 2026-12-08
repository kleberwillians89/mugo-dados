from __future__ import annotations

import argparse
import asyncio
import json
from typing import Any

from services.env_loader import ensure_env_loaded

ensure_env_loaded()

from services.error_monitoring import init_error_monitoring

init_error_monitoring("jobs")  # liga só com SENTRY_DSN

from services.ads_sync import sync_ads_for_client_period
from services.cron_jobs import (
    run_daily_instagram_sync,
    run_fbits_sync_all,
    run_hourly_ads_sync,
    run_media_analysis_jobs,
    run_ga4_sync_all,
    run_google_ads_sync_all,
    run_shopify_reconciliation,
    run_shopify_historical_reconciliation,
    run_token_refresh_job,
)
from services.fbits_reconciliation import collect_fbits_reconciliation
from services.fbits_reporting import resolve_fbits_period
from services.ga4_sync import sync_ga4_for_period
from services.meta_tokens import refresh_meta_token_for_connection
from services.meta_backfill import process_next_slice
from services.provider_history import backfill_provider_history
from services.provider_coverage import provider_coverage


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


async def _run(args: argparse.Namespace) -> Any:
    if args.command in {"provider-coverage", "provider-history"}:
        operation = provider_coverage if args.command == "provider-coverage" else backfill_provider_history
        try:
            return await operation(client_id=args.client_id, provider=args.provider, start_date=args.start_date,
                end_date=args.end_date, connection_id=args.connection_id,
                **({"resume": args.resume} if args.command == "provider-history" else {}))
        except Exception as exc:
            return {"ok": False, "provider": args.provider, "code": getattr(exc, "code", "PROVIDER_HISTORY_FAILED"),
                    "message": "Operação não concluída. Nenhuma completude certificada; verifique os checkpoints e tente retomar."}
    if args.command == "token-refresh":
        return await run_token_refresh_job()
    if args.command == "organic-sync":
        result = await run_daily_instagram_sync(
            limit=args.limit, process_thumbnails=not args.skip_thumbnails,
        )
        # Autocorreção: preenche os KPIs do perfil dos últimos 120 dias que faltarem (só os ausentes).
        try:
            from services.instagram_profile_history import backfill_all
            history = await backfill_all(days=120)  # 120 dias: dá base para comparar períodos de até ~2 meses
            if isinstance(result, dict):
                result = {**result, "profile_history": history}
        except Exception as exc:  # noqa: BLE001 — o sync do dia já foi gravado
            print(f"[ig_profile_history] stage=error error_type={exc.__class__.__name__}")
        return result
    if args.command == "instagram-profile-backfill":
        from services.instagram_profile_history import backfill_all
        return await backfill_all(days=args.days)
    if args.command == "media-monitoring":
        from services.media_monitoring import run_daily
        return await run_daily()
    if args.command == "media-analysis-worker":
        return await run_media_analysis_jobs()
    if args.command == "ads-sync-hourly":
        return await run_hourly_ads_sync(window_days=args.days)
    if args.command == "ads-backfill":
        return await sync_ads_for_client_period(
            client_id=args.client_id,
            connection_id=args.connection_id,
            since=args.since,
            until=args.until,
            job_name="meta_ads_manual_backfill",
            trigger_source="manual_cli",
            record_job_run=True,
        )
    if args.command == "ads-backfill-worker":
        return await process_next_slice()
    if args.command == "ga4-sync":
        return await sync_ga4_for_period(
            since=args.since,
            until=args.until,
            days=args.days,
            client_id=args.client_id,
            job_name="ga4_sync_cli",
            trigger_source="manual_cli",
            record_job_run=True,
        )
    if args.command == "ga4-sync-all":
        return await run_ga4_sync_all(window_days=args.days)
    if args.command == "google-ads-sync":
        return await run_google_ads_sync_all(window_days=args.days)
    if args.command == "refresh-token":
        return await refresh_meta_token_for_connection(args.connection_id)
    if args.command == "shopify-reconcile":
        return await run_shopify_reconciliation(fallback_days=args.fallback_days)
    if args.command == "shopify-historical-reconcile":
        return await run_shopify_historical_reconciliation(window_days=args.days)
    if args.command == "fbits-sync-all":
        return await run_fbits_sync_all(window_days=args.days)
    if args.command == "fbits-reconcile":
        report = await collect_fbits_reconciliation(
            client_id=args.client_id,
            period=resolve_fbits_period(start=args.start, end=args.end),
        )
        if not args.orders:
            report.pop("orders", None)
        return report
    if args.command == "fbits-origin-probe":
        from services.fbits_origin_probe import probe_fbits_order_origin
        return await probe_fbits_order_origin(
            args.client_id, order_id=args.order_id, days=args.days, limit=args.limit, detail_sample=args.detail,
        )
    if args.command == "history-request-all":
        from services.history_backfill import restart_history_all
        return await restart_history_all(args.start)
    if args.command == "history-backfill-worker":
        from services.history_backfill import run_history_worker
        return await run_history_worker(budget_seconds=max(60, args.budget_minutes * 60), client_id=args.client_id)
    if args.command == "studio-weekly-digest":
        from services.weekly_digest import run_weekly_digest
        return await run_weekly_digest(args.client_id)
    if args.command == "billing-cycle":
        from services.saas import run_billing
        return await run_billing()
    if args.command == "benchmark-collect":
        from services.benchmark_prices import run_all as bench_run
        return await bench_run()
    if args.command == "ai-actions":
        from services.ai_actions import run_all as actions_run
        return await actions_run()
    if args.command == "commercial-flows":
        from services.commercial_flows import run_all as flows_run
        return await flows_run()
    if args.command == "channels-sync":
        from services.channels import run_all as channels_run
        return await channels_run()
    if args.command == "cart-recovery":
        from services.cart_recovery import process_due as cart_due
        return await cart_due()
    if args.command == "email-campaigns":
        from services.email_marketing import process_due as email_due
        return await email_due()
    if args.command == "customer-journey":
        from services.customer_journey import run_all as journey_run
        return await journey_run()
    if args.command == "brand-health":
        from services.brand_health import run_all as brand_health_run
        return await brand_health_run()
    if args.command == "studio-clipping":
        from services.studio_clipping import refresh_all
        return await refresh_all()
    if args.command == "intel-quota-sync":
        from services.external_intel.config import engine_enabled
        if not engine_enabled():
            return {"skipped": "EXTERNAL_INTEL_ENGINE desligado"}
        from services.external_intel.engine import check_accounts
        from services.external_intel.store import sync_quotas
        return await sync_quotas(check_accounts)
    if args.command == "whatsapp-bulk-due":
        from services.whatsapp_campaign_send import process_due
        return await process_due()
    if args.command == "brand-learnings":
        from services.brand_learnings import run_all as learnings_run
        return await learnings_run()
    if args.command == "mugo-notices":
        from services.mugo_notices import run_all as notices_run
        return await notices_run()
    if args.command == "media-alerts":
        from services.media_alerts import run_all as alerts_run
        return await alerts_run()
    if args.command == "monthly-reports":
        from services.monthly_report import close_all
        return await close_all()
    if args.command == "media-strategies-monthly":
        from services.media_monthly import run_monthly as media_monthly
        return await media_monthly(args.client_id, args.month)
    if args.command == "brand-knowledge-retry":
        from services.brand_knowledge import retry_failed
        return await retry_failed(args.client_id)
    if args.command == "brand-learning-weekly":
        from services.brand_learning import run_weekly
        return await run_weekly(args.client_id)
    if args.command == "brand-profile-monthly":
        from services.studio_brand_brain import run_monthly
        return await run_monthly(args.client_id)
    if args.command == "business-context-prefill":
        from services.business_brain import prefill_all
        return await prefill_all(args.client_id)
    if args.command == "ig-publish-due":
        from services.ig_publish import publish_due
        return await publish_due()
    if args.command == "ig-engagement-run":
        from services.ig_direct import process_all
        from services.ig_engagement import run_all
        result = await run_all()
        try:  # Direct que o aviso do webhook não respondeu na hora
            result["direct"] = await process_all()
        except Exception as exc:  # noqa: BLE001 — o Direct não derruba os gatilhos
            result["direct"] = {"error": type(exc).__name__}
        try:  # WhatsApp com IA que o aviso do webhook não respondeu na hora
            from services.whatsapp_ai import process_all as whatsapp_ai_all
            result["whatsapp_ai"] = await whatsapp_ai_all()
        except Exception as exc:  # noqa: BLE001
            result["whatsapp_ai"] = {"error": type(exc).__name__}
        return result
    if args.command == "whatsapp-ai-run":
        from services.whatsapp_ai import process_all as whatsapp_ai_all
        return await whatsapp_ai_all()
    if args.command == "ig-ai-replies":
        from services.ig_engagement import run_all
        return await run_all(ai=True)
    if args.command == "studio-team-retry":
        from services.studio_team import retry_pending
        return await retry_pending()
    if args.command == "automations-process":
        from services.automations import process_due
        return await process_due(limit=args.limit)
    if args.command == "automations-catalog-sync":
        from services.automations import sync_catalog
        return await sync_catalog()
    if args.command == "automations-approval-reminders":
        from services.automation_triggers import approval_reminders
        return await approval_reminders()
    if args.command == "automations-publish-check":
        from services.automation_triggers import confirm_publications
        return await confirm_publications()
    if args.command == "calendar-sync":
        from services.google_calendar import CalendarError, renew_watch_if_needed, sync
        try:
            return {"sync": await sync(full=args.full), "watch": await renew_watch_if_needed()}
        except CalendarError as exc:
            # Conta desconectada ou autorização vencida: o aviso "reconectar" já está na tela de Automações.
            # Não adianta falhar a cada 15 min até alguém reconectar.
            if exc.code in ("REAUTH_REQUIRED", "NOT_CONNECTED", "CALENDAR_NOT_SELECTED"):
                return {"skipped": exc.code}
            raise
    if args.command == "attribution-backfill":
        from services.sales_by_origin import reprocess_unknown_origins
        return await reprocess_unknown_origins(args.client_id, dry_run=args.dry_run)
    raise RuntimeError(f"Comando não suportado: {args.command}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Executa jobs operacionais de Instagram, Meta Ads e GA4. Pode ser usado localmente ou como base de Cron Jobs no Render."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    history = sub.add_parser("provider-history", help="Histórico de 1 a 90 dias de UMA empresa; Meta reutiliza a fila existente.")
    history.add_argument("--client-id", required=True)
    history.add_argument("--provider", required=True, choices=["meta_ads", "google_ads", "ga4", "instagram_content"])
    history.add_argument("--start-date", required=True)
    history.add_argument("--end-date", required=True)
    history.add_argument("--connection-id", default=None)
    history.add_argument("--resume", action="store_true")

    request_all = sub.add_parser(
        "history-request-all",
        help="Pede o histórico desde --start para TODAS as empresas (refaz pedidos em andamento para incluir fontes novas).",
    )
    request_all.add_argument("--start", required=True, help="Data inicial AAAA-MM-DD (máx. 2 anos).")
    history_worker = sub.add_parser(
        "history-backfill-worker",
        help="Continua as buscas de histórico agendadas em Empresas (blocos pequenos, retomável).",
    )
    history_worker.add_argument("--budget-minutes", type=int, default=40)
    history_worker.add_argument("--client-id", default=None)

    coverage = sub.add_parser("provider-coverage", help="Cobertura persistida read-only de UMA empresa.")
    coverage.add_argument("--client-id", required=True)
    coverage.add_argument("--provider", required=True, choices=["meta_ads", "google_ads", "ga4", "instagram", "instagram_content"])
    coverage.add_argument("--start-date", required=True)
    coverage.add_argument("--end-date", required=True)
    coverage.add_argument("--connection-id", default=None)

    probe = sub.add_parser(
        "fbits-origin-probe",
        help="Somente leitura: mostra onde a FBITS/Wake informa a origem (UTM/canal) dos pedidos, sem dados de cliente.",
    )
    probe.add_argument("--client-id", required=True)
    probe.add_argument("--order-id", default=None, help="Um pedido específico (ex.: um que tenha UTM no painel da Wake).")
    probe.add_argument("--days", type=int, default=7, help="Dias recentes a ler (máx. 30).")
    probe.add_argument("--limit", type=int, default=20, help="Quantos pedidos recentes mostrar.")
    probe.add_argument("--detail", type=int, default=5, help="Quantos desses consultar também no detalhe do pedido.")

    attribution = sub.add_parser(
        "attribution-backfill",
        help="Preenche a origem (UTM/canal) dos pedidos Shopify já gravados, a partir do payload salvo. Sem chamar a Shopify.",
    )
    attribution.add_argument("--client-id", required=True)
    attribution.add_argument("--dry-run", action="store_true")

    sub.add_parser("token-refresh", help="Renova/valida tokens Meta ativos.")

    profile_backfill = sub.add_parser("instagram-profile-backfill",
                                      help="KPIs do perfil (alcance, visitas, interações) dos dias sem snapshot, todas as contas.")
    profile_backfill.add_argument("--days", type=int, default=30)
    organic_sync = sub.add_parser("organic-sync", help="Roda sync recorrente do Instagram orgânico.")
    organic_sync.add_argument("--limit", type=int, default=60, help="Limite de mídias recentes por conexão.")
    organic_sync.add_argument(
        "--skip-thumbnails", action="store_true",
        help="Persiste mídia e insights sem baixar thumbnails (sweep histórico).",
    )

    ads_sync = sub.add_parser("ads-sync-hourly", help="Roda sync recorrente de Ads na janela recente.")
    ads_sync.add_argument("--days", type=int, default=7, help="Janela recente em dias para resync seguro.")

    backfill = sub.add_parser("ads-backfill", help="Roda sync manual/backfill por cliente e período.")
    backfill.add_argument("--client-id", required=True, help="Client ID dono da conexão.")
    backfill.add_argument("--since", required=True, help="Data inicial no formato YYYY-MM-DD.")
    backfill.add_argument("--until", required=True, help="Data final no formato YYYY-MM-DD.")
    backfill.add_argument("--connection-id", default=None, help="Connection ID opcional para travar a execução.")

    sub.add_parser("media-monitoring", help="Avalia otimizações confirmadas.")
    sub.add_parser("media-analysis-worker", help="Processa análises persistentes de mídia.")

    sub.add_parser("ads-backfill-worker", help="Consome atomicamente um slice da fila durável de backfill Meta Ads.")

    ga4_sync = sub.add_parser("ga4-sync", help="Roda ingestão manual do GA4.")
    ga4_sync.add_argument("--client-id", default=None, help="Client ID obrigatório em produção.")
    ga4_sync.add_argument("--since", default=None, help="Data inicial no formato YYYY-MM-DD.")
    ga4_sync.add_argument("--until", default=None, help="Data final no formato YYYY-MM-DD.")
    ga4_sync.add_argument("--days", type=int, default=30, help="Janela padrão em dias quando since/until não forem informados.")

    ga4_all = sub.add_parser("ga4-sync-all", help="Sincroniza todas as conexões GA4 ativas.")
    ga4_all.add_argument("--days", type=int, default=3, help="Janela móvel em dias.")

    google_ads = sub.add_parser("google-ads-sync", help="Sincroniza todas as conexões Google Ads operacionais.")
    google_ads.add_argument("--days", type=int, default=7, help="Janela móvel em dias.")

    refresh = sub.add_parser("refresh-token", help="Força refresh manual de uma conexão específica.")
    refresh.add_argument("--connection-id", required=True, help="Connection ID a ser renovado.")

    shopify_reconcile = sub.add_parser(
        "shopify-reconcile",
        help="Reconciliação periódica leve de todas as lojas Shopify conectadas (webhooks continuam sendo a fonte em tempo real).",
    )
    shopify_reconcile.add_argument(
        "--fallback-days", type=int, default=30,
        help="Janela em dias quando ainda não houve sync anterior registrado.",
    )

    shopify_historical = sub.add_parser(
        "shopify-historical-reconcile",
        help="Reconciliação histórica diária e limitada de todas as lojas Shopify conectadas.",
    )
    shopify_historical.add_argument(
        "--days", type=int, default=14, help="Janela móvel limitada de reconciliação.",
    )

    fbits_sync = sub.add_parser(
        "fbits-sync-all",
        help="Sincroniza os dados analíticos de todas as conexões FBITS ativas (os KPIs oficiais vêm da própria FBITS).",
    )
    fbits_sync.add_argument(
        "--days", type=int, default=1,
        help="Janela nominal; o incremental real usa o marcador persistido da conexão.",
    )

    weekly = sub.add_parser(
        "studio-weekly-digest",
        help="Sexta: grava o aprendizado semanal de cada campanha e envia o resumo no WhatsApp (MugôZap) de cada cliente.",
    )
    weekly.add_argument("--client-id", default=None, help="Rodar só para uma empresa (teste).")
    sub.add_parser("billing-cycle", help="Planos: fim de teste, fatura do mês, vencidas e assinaturas atrasadas.")
    sub.add_parser("benchmark-collect", help="Benchmarking: preços públicos dos produtos monitorados e Instagram dos concorrentes.")
    sub.add_parser("ai-actions", help="Ações da IA: gera propostas (nada é executado sem aprovação).")
    sub.add_parser("commercial-flows", help="Fluxos comerciais: boas-vindas, pós-venda, segunda compra e reativação.")
    sub.add_parser("channels-sync", help="TikTok Ads, TikTok orgânico, Pinterest e Clarity de todas as empresas conectadas.")
    sub.add_parser("cart-recovery", help="Recuperação de carrinho: envia o próximo passo (e-mail/WhatsApp) dos carrinhos que venceram.")
    sub.add_parser("email-campaigns", help="E-mail marketing: envia campanhas agendadas pelo Resend (lotes de 100).")
    sub.add_parser("customer-journey", help="Jornada do cliente: une pedidos e conversas por pessoa (cadastro, e-mail, telefone).")
    sub.add_parser("brand-health", help="Saúde da marca: sentimento de comentários/Direct pela IA e alertas de termos sensíveis.")
    sub.add_parser("intel-quota-sync", help="Inteligência externa: lê saldo/franquia de cada fornecedor (sem gastar busca).")
    sub.add_parser("studio-clipping", help="Busca diária de notícias (Google Notícias) das marcas com clipping configurado.")
    sub.add_parser("whatsapp-bulk-due", help="Disparo em massa: envia as campanhas da fila (agora ou agendadas) e retoma as que pararam.")
    sub.add_parser("brand-learnings", help="Ciclo fechado da IA: o que cada post e anúncio rendeu contra a média vira aprendizado.")
    sub.add_parser("mugo-notices", help="A Mugô IA notou: alertas do Início por regra fixa; urgentes também por WhatsApp.")
    sub.add_parser("media-alerts", help="Alertas da Mídia On: reprovada, sem entrega, custo alto, fim próximo (vira tarefa).")
    sub.add_parser("monthly-reports", help="Relatório mensal: fecha o mês anterior como rascunho para a equipe liberar.")
    media_monthly = sub.add_parser(
        "media-strategies-monthly",
        help="Mídia On: gera, no começo do mês, uma estratégia por objetivo para cada empresa (não duplica).",
    )
    media_monthly.add_argument("--client-id", default=None, help="Rodar só para uma empresa (teste).")
    media_monthly.add_argument("--month", default=None, help="Mês AAAA-MM (padrão: o atual, horário de São Paulo).")
    knowledge_retry = sub.add_parser(
        "brand-knowledge-retry",
        help="Tenta de novo a IA nos materiais da marca que falharam ou ficaram pendentes (memória sempre em dia).",
    )
    knowledge_retry.add_argument("--client-id", default=None, help="Rodar só para uma empresa (teste).")
    weekly_learning = sub.add_parser(
        "brand-learning-weekly",
        help="Segunda: a IA junta os sinais da semana de cada marca e deixa os aprendizados pendentes de revisão.",
    )
    weekly_learning.add_argument("--client-id", default=None, help="Rodar só para uma empresa (teste).")
    monthly = sub.add_parser(
        "brand-profile-monthly",
        help="Dia 1: gera a sugestão do perfil da marca (IA avançada) de cada marca ativa, pendente de revisão da equipe.",
    )
    monthly.add_argument("--client-id", default=None, help="Rodar só para uma empresa (teste).")
    prefill = sub.add_parser(
        "business-context-prefill",
        help="Preenche com IA os campos VAZIOS do contexto de negócio de cada marca ativa (os preenchidos ficam).",
    )
    prefill.add_argument("--client-id", default=None, help="Rodar só para uma empresa (teste).")
    sub.add_parser("ig-publish-due", help="Publica no Instagram os posts aprovados com agendamento validado (simula sem IG_PUBLISH_ENABLED=true).")
    sub.add_parser(
        "ig-engagement-run",
        help="Gatilhos do Instagram (comentário com palavra-chave → resposta e Direct). Sem IG_AUTOREPLY_ENABLED=true, só simula.",
    )
    sub.add_parser(
        "whatsapp-ai-run",
        help="Atendente de IA do WhatsApp: responde (ou sugere) as conversas pendentes das marcas com a IA ligada.",
    )
    sub.add_parser(
        "ig-ai-replies",
        help="16h (SP): a IA responde os comentários sem resposta das marcas com o botão ligado (sem IG_AUTOREPLY_ENABLED=true, só simula).",
    )
    sub.add_parser(
        "studio-team-retry",
        help="Reenvia ao CRM os avisos ao time (cliente aprovou/pediu ajuste/editou) que ficaram pendentes.",
    )
    process = sub.add_parser(
        "automations-process",
        help="Processa a fila da Central de Automações (sem AUTOMATIONS_SEND_ENABLED=true, só simula).",
    )
    process.add_argument("--limit", type=int, default=50)
    sub.add_parser("automations-catalog-sync", help="Lê os templates do WhatsApp Business na Meta (somente leitura).")
    sub.add_parser("automations-approval-reminders", help="Enfileira lembretes de conteúdos aguardando aprovação.")
    sub.add_parser("automations-publish-check", help="Confirma no Instagram as publicações e enfileira o aviso ao cliente.")
    calendar = sub.add_parser("calendar-sync", help="Sincroniza o Google Calendar da Mugô e renova o webhook.")
    calendar.add_argument("--full", action="store_true", help="Ressincroniza do zero (30 dias para trás).")


    fbits_reconcile = sub.add_parser(
        "fbits-reconcile",
        help="Diagnóstico somente leitura: compara FBITS oficial, API /pedidos e o dashboard do Mugô.",
    )
    fbits_reconcile.add_argument("--client-id", required=True, help="Client ID da empresa FBITS.")
    fbits_reconcile.add_argument("--start", required=True, help="Data inicial YYYY-MM-DD.")
    fbits_reconcile.add_argument("--end", required=True, help="Data final YYYY-MM-DD.")
    fbits_reconcile.add_argument("--orders", action="store_true", help="Inclui a tabela pedido a pedido (sem dados pessoais).")

    return parser


def provider_sync_failed(result: Any) -> bool:
    """Falha real de alguma conta (pula as que só estavam travadas ou sem propriedade escolhida)."""
    if not isinstance(result, dict):
        return False
    return any(not r.get("ok") and not r.get("skipped") for r in result.get("results") or [] if isinstance(r, dict))


google_sync_failed = provider_sync_failed  # nome antigo, mantido para quem já importa


def _report_job_failure(command: str, result: Any) -> None:
    """Job que terminou com conta falhando vira um aviso no Sentry (sem dado pessoal: só o comando e as contagens)."""
    try:
        import sentry_sdk
        failed = [r for r in (result or {}).get("results") or [] if isinstance(r, dict) and not r.get("ok") and not r.get("skipped")]
        with sentry_sdk.new_scope() as scope:
            scope.set_tag("job", command)
            scope.set_extra("contas_com_falha", len(failed))
            scope.fingerprint = ["job-falhou", command]
            sentry_sdk.capture_message(f"Job {command}: {len(failed)} conta(s) com falha", level="error")
        sentry_sdk.flush(timeout=5)
    except Exception:  # noqa: BLE001
        pass


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()
    result = asyncio.run(_run(args))
    _print_json(result)
    if args.command in {"provider-history", "provider-coverage"} and result.get("ok") is False:
        raise SystemExit(1)
    # Google (GA4 e Ads): conta que falhou (ex.: autorização vencida) faz o job falhar e o GitHub abrir o alerta.
    # Antes saía "ok" mesmo com todas as contas falhando, e o GA4 ficou parado dias sem ninguém saber.
    if args.command in {"ga4-sync-all", "google-ads-sync"} and provider_sync_failed(result):
        _report_job_failure(args.command, result)
        raise SystemExit(1)
    # Meta Ads: mesma regra. Antes a falha de uma conta virava só uma linha no resultado e o job saía "ok"
    # (Curavino ficou sem Meta de 07/11 em diante sem alerta). Conta travada por outro job não conta.
    if args.command == "ads-sync-hourly" and provider_sync_failed(result):
        _report_job_failure(args.command, result)
        raise SystemExit(1)
    # IA dos comentários: se alguma marca ficou sem resposta por falha, o job falha e o GitHub abre o alerta.
    if args.command == "ig-ai-replies" and isinstance(result, dict) and result.get("ai_brands_failed"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
